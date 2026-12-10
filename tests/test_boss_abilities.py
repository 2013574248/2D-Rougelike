"""首领招式回归：每一招都必须能真的放出来（不许抛异常 / 不许什么都不生成）。

背景：`_boss_release` 的追踪弹分支曾经引用了一个不存在的 `base_damage`，
只有真跑到那一招才会 `NameError` 崩掉——演示录制时才暴露出来。
这里把每一招都调一遍，把「没跑过就不知道坏没坏」补上。

运行：
    .\.venv-dev\Scripts\python.exe tests\test_boss_abilities.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

_TEST_SAVE_DIR = tempfile.mkdtemp(prefix="riftcore-boss-")

import pygame  # noqa: E402

pygame.init()

from riftcore.app import Enemy, GameApp, GameConfig  # noqa: E402
from riftcore.route import RoomKind  # noqa: E402

# 每种招式至少要产出一样东西（弹体 / 地面预警 / 冲锋状态 / 召唤）
SHOT_ABILITIES = ("burst", "aimed", "homing", "slam")
ALL_ABILITIES = SHOT_ABILITIES + ("charge",)


class QuietKeys:
    def __getitem__(self, _index: int) -> bool:
        return False


def make_app() -> GameApp:
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=7))
    app.initialize()
    app._title_open = False
    app._close_room_panel()
    app._start_new_run()
    index = next(index for index, node in enumerate(app._route.nodes)
                 if node.kind in (RoomKind.BATTLE,))
    app._route.index = index
    app._prepare_current_route_room()
    app._enemies = []
    app._enemies_to_spawn = 0
    return app


def make_boss(app: GameApp) -> Enemy:
    bounds = app._room.bounds
    boss = Enemy(bounds.centerx, bounds.top + 60, health=3800.0, radius=14, speed=40,
                 kind="brute", is_boss=True,
                 boss_sprite=app._pick_boss_sprite(RoomKind.FINAL_BOSS))
    app._enemies = [boss]
    return boss


def test_every_boss_ability_releases() -> None:
    app = make_app()
    boss = make_boss(app)
    player_position = pygame.Vector2(app._player.x, app._player.y)
    for ability in ALL_ABILITIES:
        projectiles: list = []
        strikes: list = []
        boss.boss_ability_name = ability
        boss.boss_charge = False
        boss._boss_release(player_position, projectiles, strikes)
        if ability in SHOT_ABILITIES:
            assert projectiles or strikes, f"{ability} 什么都没生成"
        if ability == "charge":
            assert boss.boss_charge, "冲锋招式必须置位 boss_charge"


def test_homing_projectiles_carry_damage_ratio() -> None:
    """追踪弹以前拿的是不存在的 base_damage：这里确认它有正经的伤害口径。"""
    app = make_app()
    boss = make_boss(app)
    projectiles: list = []
    strikes: list = []
    # 招式名走 boss_ability_name（boss_ability 只是下标，用于挑预警图形）
    boss.boss_ability_name = "homing"
    boss._boss_release(pygame.Vector2(app._player.x, app._player.y), projectiles, strikes)
    homing = [shot for shot in projectiles if getattr(shot, "homing", 0) > 0]
    assert homing, "应当放出追踪弹"
    for shot in homing:
        assert float(getattr(shot, "ratio", 0.0)) > 0, "追踪弹必须带伤害比例"
        assert shot.homing > 0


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
