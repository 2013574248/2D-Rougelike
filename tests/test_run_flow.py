"""第 10 步：路线驱动的单局流程回归（无窗口）。

跑法是绕过战斗：直接把房间标记为已清，按 E 的等价调用推进路线，
检查功能房结算、面板开关与“奖励只结算一次”等流程约束不卡死。

运行：
    .\\.venv-dev\\Scripts\\python.exe tests\\test_run_flow.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

# 测试用临时存档目录，避免读到真实存档、也避免测试之间互相污染。
_TEST_SAVE_DIR = tempfile.mkdtemp(prefix="riftcore-test-")

import pygame  # noqa: E402

from riftcore.app import GameConfig, Enemy, GameApp  # noqa: E402
from riftcore.route import BATTLE_KINDS, RoomKind  # noqa: E402


class FakeKeys:
    def __getitem__(self, key: int) -> bool:
        return False


def make_app(seed: int = 20261107) -> GameApp:
    pygame.key.get_pressed = lambda: FakeKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=_TEST_SAVE_DIR))
    app._run_seed = seed
    app._route = type(app._route).from_seed(seed, app._route_tuning)
    app.initialize()
    return app


def clear_and_advance(app: GameApp) -> None:
    """等价于玩家清场后按 E：先关功能房面板，再推进路线。"""
    if app._room_panel_pending:
        app._title_open = False  # 测试直接从局内开始，跳过开始界面
    app._close_room_panel()
    app._enemies.clear()
    app._enemies_to_spawn = 0
    app._room_cleared = True
    app._enter_next_room()


def test_run_walks_whole_route_to_final_boss() -> None:
    app = make_app()
    steps = 0
    while not app._route.finished and not app._run_defeat and steps < 400:
        clear_and_advance(app)
        steps += 1
    assert steps < 400, "流程推进超过 400 步，疑似卡死"
    assert app._route.finished, "没有走到路线终点"
    assert app._route.current.kind is RoomKind.FINAL_BOSS


def test_functional_rooms_never_softlock() -> None:
    """功能房必须能靠按 E 关面板继续，不允许卡在面板里。"""
    for seed in (3, 11, 42, 759):
        app = make_app(seed)
        for _ in range(200):
            if app._route.finished:
                break
            if app._room_panel_pending:
                app._close_room_panel()
                assert not app._room_panel_pending
            clear_and_advance(app)
        assert app._route.finished or app._run_defeat


def test_reward_room_settles_once() -> None:
    """奖励房：实体台子各放一件候选，领取一次后不能重复领。"""
    app = make_app(1)
    for index, node in enumerate(app._route.nodes):
        if node.kind is RoomKind.REWARD:
            app._route.index = index - 1
            app._route.current.cleared = False
            break
    else:
        return  # 该种子没有奖励房，跳过

    before_items = sum(app._items.values())
    before_gold = app._player.currency
    app._enter_next_room()
    # 实体房间：每个候选项一个台子，进房不弹面板
    assert app._stations, "奖励房应有实体台子"
    assert len(app._stations) == len(app._reward_options), "每个候选项一个台子"
    assert not app._room_panel_pending, "进房不应直接弹全屏面板"
    assert sum(app._items.values()) == before_items, "未交互不应发奖"
    assert app._player.currency == before_gold, "未交互不应发金币"

    # 领取第一个台子
    first = app._stations[0]
    app._use_station_at(first)
    assert first["done"], "领取后台子应标记完成"
    gained_once = (sum(app._items.values()) - before_items,
                   app._player.currency - before_gold)
    assert gained_once != (0, 0), "领取后应有收益"

    # 同一个台子不能再领
    app._use_station_at(first)
    assert (sum(app._items.values()) - before_items,
            app._player.currency - before_gold) == gained_once, "同一台子不能重复领取"


def test_rest_room_heals_or_shields() -> None:
    app = make_app(5)
    for index, node in enumerate(app._route.nodes):
        if node.kind is RoomKind.REST:
            app._route.index = index - 1
            break
    else:
        return
    app._player.health = app._player.max_health * 0.4
    app._player.currency = 100
    app._enter_next_room()
    # 休息房现在是实体房间：进房只摆台子，走过去按 E 才回血（且要花钱）
    assert app._room_station == "rest" and app._stations, "休息房应有实体台子"
    station = app._stations[0]
    before_gold = app._player.currency
    app._use_station_at(station)
    assert app._player.health > app._player.max_health * 0.4, "使用休息台应回血"
    assert app._player.currency < before_gold, "休息应扣金币"
    assert station["done"], "台子应标记已使用"


def test_forge_room_raises_slot_level() -> None:
    app = make_app(5)
    for index, node in enumerate(app._route.nodes):
        if node.kind is RoomKind.FORGE:
            app._route.index = index - 1
            break
    else:
        return
    before = app._forged_levels[2]
    app._enter_next_room()
    # 锻造房现在是独立房间：进房只是放置交互台，需要玩家走过去自己选
    assert app._room_station == "forge", "锻造房应有交互台"
    assert app._forged_levels[2] == before, "进房不应自动升级"
    app._player.currency = 200
    app._use_station_at(app._stations[0])
    # 锻造现在是图形界面（不再是文字面板）
    assert app._forge_open, "应打开图形化锻造界面"
    assert not app._room_panel_pending, "不应再弹文字面板"
    app._forge_choose(2)
    assert app._forged_levels[2] == before + 1, "选择后应提升该槽等级"
    assert app._player.currency < 200, "锻造应扣金币"


def test_boss_rooms_spawn_boss_enemy() -> None:
    app = make_app(20261107)
    for index, node in enumerate(app._route.nodes):
        if node.kind in (RoomKind.MINIBOSS, RoomKind.FINAL_BOSS):
            app._route.index = index - 1
            break
    else:
        return
    app._enter_next_room()
    assert any(enemy.is_boss for enemy in app._enemies), "首领房必须生成 is_boss 敌人"


def test_defeat_sets_result_flag() -> None:
    app = make_app(3)
    app._player.health = 1.0
    app._player.invulnerability = 0.0
    app._damage_player(50.0)
    assert app._player.health == 0.0
    assert app._run_defeat, "生命归零应标记本局失败"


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