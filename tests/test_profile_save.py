"""局外成长与存档回归测试（第 11 步）。

运行：
    .\\.venv-dev\\Scripts\\python.exe tests\\test_profile_save.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from riftcore.profile import (  # noqa: E402
    INITIAL_POINTS,
    META_STATS,
    MILESTONE_BATTLES,
    MILESTONE_POINTS,
    PERMANENT_POINT_POOL,
    MetaProfile,
)
from riftcore.save import (  # noqa: E402
    SAVE_FILE_NAME,
    SAVE_VERSION,
    SaveSnapshot,
    SaveStore,
    compute_checksum,
)


# --------------------------------------------------------------- 局外成长


def test_pool_and_initial_points() -> None:
    profile = MetaProfile()
    assert profile.earned_points == INITIAL_POINTS
    assert profile.available_points == INITIAL_POINTS
    assert PERMANENT_POINT_POOL == 60
    assert MILESTONE_POINTS == 48
    assert len(MILESTONE_BATTLES) >= MILESTONE_POINTS


def test_allocate_and_reset() -> None:
    profile = MetaProfile()
    assert profile.allocate("max_health", 3)
    assert profile.spent_points == 3
    assert profile.available_points == INITIAL_POINTS - 3
    assert profile.bonus("max_health") == 3 * META_STATS["max_health"].per_point
    profile.reset_allocation()
    assert profile.spent_points == 0
    assert profile.bonus("max_health") == 0.0


def test_cannot_exceed_cap_or_points() -> None:
    profile = MetaProfile()
    cap = META_STATS["move_speed"].cap
    assert profile.allocate("move_speed", cap)
    assert not profile.allocate("move_speed", 1), "不能超过属性上限"
    # 点数用尽后不能再分配
    remaining = profile.available_points
    profile.allocate("crit_chance", remaining)
    assert profile.available_points == 0
    assert not profile.allocate("luck", 1)


def test_milestones_capped_at_pool() -> None:
    profile = MetaProfile()
    profile.record_battles(10_000)
    assert profile.earned_points == PERMANENT_POINT_POOL
    # 继续打也不再涨
    profile.record_battles(10_000)
    assert profile.earned_points == PERMANENT_POINT_POOL


def test_milestone_steps_are_monotonic() -> None:
    """累计场数越多，点数只能不减。"""
    profile = MetaProfile()
    last = profile.earned_points
    for battles in range(0, 400, 7):
        profile.total_battles = battles
        gained = profile.claim_milestones()
        assert gained >= 0
        assert profile.earned_points >= last
        last = profile.earned_points


def test_profile_roundtrip() -> None:
    profile = MetaProfile()
    profile.total_battles = 100
    profile.record_battles(0)
    profile.allocate("attack_speed", 4)
    profile.unlocked_weapons.add("iron_cleaver")
    profile.best_area = 2
    restored = MetaProfile.from_dict(profile.to_dict())
    assert restored.earned_points == profile.earned_points
    assert restored.allocation == profile.allocation
    assert restored.total_battles == profile.total_battles
    assert "iron_cleaver" in restored.unlocked_weapons
    assert restored.best_area == 2


def test_bad_profile_data_falls_back() -> None:
    """坏档字段不能抛异常，也不能给出超模点数。"""
    for payload in (None, {}, {"allocation": "nope"}, {"earned_points": -5},
                    {"allocation": {"max_health": 999}, "earned_points": 12},
                    {"allocation": {"unknown_key": 3}}):
        profile = MetaProfile.from_dict(payload)
        assert profile.earned_points >= 0
        assert profile.spent_points <= max(0, min(profile.earned_points, PERMANENT_POINT_POOL))


# --------------------------------------------------------------- 存档


def test_save_and_load_roundtrip() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        store = SaveStore(Path(tmp))
        snapshot = SaveSnapshot(meta={"earned_points": 20, "allocation": {"luck": 2}})
        store.save(snapshot)
        loaded = store.load()
        assert loaded is not None
        assert loaded.meta["earned_points"] == 20
        assert loaded.version == SAVE_VERSION


def test_checksum_detects_corruption() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        store = SaveStore(Path(tmp))
        store.save(SaveSnapshot(meta={"earned_points": 15}))
        path = Path(tmp) / SAVE_FILE_NAME
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["meta"]["earned_points"] = 60  # 手改档
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        # 校验和不符 → 当前档不可用，且没有备份时返回 None
        assert store.load() is None


def test_backup_used_when_current_file_broken() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        store = SaveStore(Path(tmp))
        store.save(SaveSnapshot(meta={"earned_points": 13}))
        good = (Path(tmp) / SAVE_FILE_NAME).read_text(encoding="utf-8")
        store.save(SaveSnapshot(meta={"earned_points": 21}))  # 旧档成为备份
        (Path(tmp) / SAVE_FILE_NAME).write_text("{ broken json", encoding="utf-8")
        loaded = store.load()
        assert loaded is not None, "当前档损坏时应回退备份"
        assert loaded.meta["earned_points"] == 13, good[:40]


def test_future_version_is_rejected() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        store = SaveStore(Path(tmp))
        payload = {"version": SAVE_VERSION + 1, "meta": {"earned_points": 60}, "run": None}
        payload["checksum"] = compute_checksum(payload)
        (Path(tmp) / SAVE_FILE_NAME).write_text(json.dumps(payload), encoding="utf-8")
        assert store.load() is None, "未来版本不应被强行读取"


def test_delete_removes_files() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        store = SaveStore(Path(tmp))
        store.save(SaveSnapshot(meta={"earned_points": 12}))
        store.delete()
        assert store.load() is None


def test_snapshot_has_version_and_checksum() -> None:
    payload = SaveSnapshot(meta={"x": 1}).to_payload()
    assert payload["version"] == SAVE_VERSION
    assert isinstance(payload["checksum"], str) and len(payload["checksum"]) == 64


# --------------------------------------------------------------- 单局中断恢复


def run_snapshot_roundtrip():
    """恢复到「当前房间开始前」，且本房奖励不重复结算。"""
    import os
    import shutil
    import pygame

    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    pygame.key.get_pressed = lambda: _QuietKeys()  # type: ignore[assignment]
    from riftcore.app import GameApp
    from riftcore.route import RoomKind

    work_dir = Path(__file__).resolve().parents[1]
    saves = work_dir / "saves"
    shutil.rmtree(saves, ignore_errors=True)
    try:
        app = GameApp()
        app.initialize()
        app._player.currency = 77
        # 推进到一个奖励房之前，再进入它（会先落盘再结算）。
        for index, node in enumerate(app._route.nodes):
            if node.kind is RoomKind.REWARD:
                app._route.index = index - 1
                break
        else:
            return  # 该种子没有奖励房，跳过
        app._enemies.clear()
        app._enemies_to_spawn = 0
        app._room_cleared = True
        before_items = sum(app._items.values())
        app._enter_next_room()
        room_number = app._room_number
        route_index = app._route.index
        after_items = sum(app._items.values())
        # 奖励房是四选一：推进到该房时会弹出选择，但领取前不发奖。
        assert app._reward_pending, "奖励房应弹出四选一"
        assert sum(app._items.values()) == before_items, "未领取前不应发奖"

        restored = GameApp()
        restored.initialize()
        assert restored._room_number == room_number, "应恢复到同一房间"
        assert restored._route.index == route_index, "应恢复到同一路线节点"
        assert restored._player.currency == 77, "金币应一致"
        # 关键：恢复后回到「本房开始前」，仍然只有一次领取机会（不会叠加成两次）。
        assert restored._reward_pending, "恢复后应重新呈现本房选择"
        restored._take_reward(0)
        claimed_once = (sum(restored._items.values()) + restored._player.currency
                        - before_items - 77)
        restored._take_reward(1)
        claimed_twice = (sum(restored._items.values()) + restored._player.currency
                         - before_items - 77)
        assert claimed_once == claimed_twice, "中断恢复不得重复发奖"
    finally:
        shutil.rmtree(saves, ignore_errors=True)


def test_run_restores_to_room_start_without_dup_reward() -> None:
    run_snapshot_roundtrip()


def test_finished_run_clears_snapshot() -> None:
    """一局结束后清掉局内快照，重启不会恢复已结束的局。"""
    import os
    import shutil
    import pygame

    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    pygame.key.get_pressed = lambda: _QuietKeys()  # type: ignore[assignment]
    from riftcore.app import GameApp

    saves = Path(__file__).resolve().parents[1] / "saves"
    shutil.rmtree(saves, ignore_errors=True)
    try:
        app = GameApp()
        app.initialize()
        app._has_run_snapshot = True
        app._finish_run(victory=True)
        loaded = app._save_store.load()
        assert loaded is not None
        assert loaded.run is None, "结束后不应留下局内快照"
    finally:
        shutil.rmtree(saves, ignore_errors=True)


def test_corrupt_run_snapshot_is_ignored() -> None:
    """局内快照损坏时不能崩，退回正常开局。"""
    store_dir = Path(tempfile.mkdtemp())
    try:
        store = SaveStore(store_dir)
        store.save(SaveSnapshot(meta={"earned_points": 12}, run={"route_index": 9999}))
        loaded = store.load()
        assert loaded is not None and isinstance(loaded.run, dict)
        # 交给 _apply_run_snapshot 时越界索引应被拒绝。
        from riftcore.app import GameApp
        import os
        import pygame

        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        pygame.key.get_pressed = lambda: _QuietKeys()  # type: ignore[assignment]
        app = GameApp()
        app._save_store = store
        app._save_dir = store_dir
        assert app._apply_run_snapshot(loaded.run) is False
    finally:
        import shutil
        shutil.rmtree(store_dir, ignore_errors=True)


class _QuietKeys:
    def __getitem__(self, key: int) -> bool:
        return False


def test_v1_save_is_migrated() -> None:
    """旧版本（v1）存档能升级读取，缺失字段补默认值。"""
    with tempfile.TemporaryDirectory() as tmp:
        store = SaveStore(Path(tmp))
        payload = {"version": 1, "meta": {"earned_points": 18}}
        payload["checksum"] = compute_checksum(payload)
        (Path(tmp) / SAVE_FILE_NAME).write_text(json.dumps(payload), encoding="utf-8")
        loaded = store.load()
        assert loaded is not None, "v1 档应能读取"
        assert loaded.meta["earned_points"] == 18, "已有值不能丢"
        assert loaded.meta["allocation"] == {}, "缺失字段应补默认"
        assert loaded.meta["total_battles"] == 0
        assert loaded.run is None, "v1 没有局内快照"
        assert loaded.version == SAVE_VERSION


def test_migration_keeps_existing_values() -> None:
    """迁移不得覆盖已有字段。"""
    from riftcore.save import migrate_payload

    payload = {"version": 1, "meta": {"earned_points": 30, "total_battles": 44,
                                      "allocation": {"luck": 3}}}
    migrated = migrate_payload(payload, 1)
    assert migrated["meta"]["earned_points"] == 30
    assert migrated["meta"]["total_battles"] == 44
    assert migrated["meta"]["allocation"] == {"luck": 3}


def main() -> int:
    tests = [(name, value) for name, value in sorted(globals().items())
             if name.startswith("test_") and callable(value)]
    failures = 0
    for name, test in tests:
        try:
            test()
        except AssertionError as error:
            failures += 1
            print(f"FAIL {name}: {error}")
        except Exception as error:  # noqa: BLE001
            failures += 1
            print(f"ERROR {name}: {type(error).__name__}: {error}")
        else:
            print(f"PASS {name}")
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())