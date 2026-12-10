"""掉落与吸血的削弱回归测试（玩家反馈：初始幸运太高、吸血过强）。

运行：
    .\.venv-dev\Scripts\python.exe tests\test_drop_and_lifesteal.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

_TEST_SAVE_DIR = tempfile.mkdtemp(prefix="riftcore-drop-")

import pygame  # noqa: E402

pygame.init()
pygame.display.set_mode((320, 180))

import riftcore.app as app_mod  # noqa: E402


def make_app():
    app = app_mod.GameApp(app_mod.GameConfig(save_dir=_TEST_SAVE_DIR))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    return app


def item_chance(luck: float) -> float:
    return min(app_mod.LUCK_DROP_CHANCE_CAP,
               app_mod.ITEM_DROP_BASE_CHANCE * (1 + 1.5 * luck))


def room_drop_chance(luck: float, kills: int = 40) -> float:
    return 1.0 - (1.0 - item_chance(luck)) ** kills


def test_item_drop_is_rare_per_room() -> None:
    """打完一关都很难掉一件道具：基础幸运下 40 杀一房 ≤ 20%。"""
    assert app_mod.ITEM_DROP_BASE_CHANCE <= 0.005, app_mod.ITEM_DROP_BASE_CHANCE
    assert room_drop_chance(0.0) <= 0.20, room_drop_chance(0.0)
    # 起局幸运为 0（不再自带幸运）
    app = make_app()
    assert app._run_stats["luck"] == 0.0, app._run_stats["luck"]


def test_even_max_luck_keeps_drops_rare() -> None:
    """堆满幸运也不能变成"必掉"：一房仍在 25% 以内。"""
    max_run_luck = 0.20        # 升级卡 5 层 × 4%
    max_meta_luck = 0.12       # 局外 8 点 × 1.5%
    assert room_drop_chance(max_run_luck + max_meta_luck) <= 0.25
    assert app_mod.LUCK_DROP_CHANCE_CAP <= 0.10, app_mod.LUCK_DROP_CHANCE_CAP


def test_luck_still_helps() -> None:
    """削弱不等于废掉：更高幸运仍然提高掉率。"""
    assert item_chance(0.20) > item_chance(0.0)


def test_lifesteal_caps_are_lowered() -> None:
    """吸血总量 8%、单次 1.2、每秒 6% 最大生命。"""
    assert app_mod.LIFESTEAL_CAP <= 0.08, app_mod.LIFESTEAL_CAP
    assert app_mod.LIFESTEAL_PER_HIT_CAP <= 1.2, app_mod.LIFESTEAL_PER_HIT_CAP
    assert app_mod.LIFESTEAL_PER_SECOND_CAP <= 0.06, app_mod.LIFESTEAL_PER_SECOND_CAP


def test_lifesteal_per_second_budget_blocks_burst() -> None:
    """多把武器同帧命中也不会瞬间回满：每秒回血有硬预算。"""
    app = make_app()
    app._item_effects["lifesteal"] = app_mod.LIFESTEAL_CAP
    app._player.health = 20.0
    enemy = app_mod.Enemy(100.0, 100.0, health=100000.0, kind="brute")
    app._enemies = [enemy]
    healed = 0.0
    for _ in range(60):
        before = app._player.health
        app._apply_hit_item_effects(enemy, 400.0)
        healed += app._player.health - before
    budget = app._player.max_health * app_mod.LIFESTEAL_PER_SECOND_CAP
    assert healed <= budget + 1e-6, f"1 秒内回了 {healed:.1f}，预算 {budget:.1f}"


def test_lifesteal_regen_resumes_next_second() -> None:
    """预算是"每秒"而不是"每房"：过了一秒还能继续回。"""
    app = make_app()
    app._item_effects["lifesteal"] = app_mod.LIFESTEAL_CAP
    app._player.health = 10.0
    enemy = app_mod.Enemy(100.0, 100.0, health=100000.0, kind="brute")
    app._enemies = [enemy]
    for _ in range(30):
        app._apply_hit_item_effects(enemy, 400.0)
    app._update_lifesteal_window(1.05)
    before = app._player.health
    app._apply_hit_item_effects(enemy, 400.0)
    assert app._player.health > before, "新的一秒应恢复吸血"


def test_room_heal_cap_limits_total_healing() -> None:
    """每房战斗回血上限：一房之内从战斗效果里最多回 30% 最大生命。"""
    app = make_app()
    from riftcore.route import RoomKind

    index = next(i for i, node in enumerate(app._route.nodes) if node.kind is RoomKind.BATTLE)
    app._room_number = 12
    app._route.index = index
    app._prepare_battle_room(app._route.current)
    app._player.health = 1.0
    budget = app._player.max_health * app_mod.ROOM_HEAL_CAP_RATIO
    healed = 0.0
    for _ in range(200):
        healed += app._heal_player(5.0)
    assert healed <= budget + 1e-6, f"一房回了 {healed:.1f}，上限 {budget:.1f}"
    assert healed >= budget - 1e-6, f"上限内的回复被误伤：{healed:.1f}"


def test_room_heal_cap_resets_next_room() -> None:
    """回血上限是「每房」而不是「每局」：下一房重新有额度。"""
    app = make_app()
    from riftcore.route import RoomKind

    index = next(i for i, node in enumerate(app._route.nodes) if node.kind is RoomKind.BATTLE)
    app._room_number = 12
    app._route.index = index
    app._prepare_battle_room(app._route.current)
    app._player.health = 1.0
    for _ in range(200):
        app._heal_player(5.0)
    first = app._player.health
    # 再进一房
    app._prepare_battle_room(app._route.current)
    gained = app._heal_player(5.0)
    assert gained > 0, "新的一房应恢复回血额度"
    assert app._player.health > first


def test_material_drops_are_rare() -> None:
    """神器碎片（材料）掉率已下调：精英职责敌种 2.5%、小首领 12%。"""
    assert app_mod.MATERIAL_BASE_DROP_CHANCE <= 0.03, app_mod.MATERIAL_BASE_DROP_CHANCE
    assert app_mod.MATERIAL_MINIBOSS_CHANCE <= 0.15, app_mod.MATERIAL_MINIBOSS_CHANCE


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
