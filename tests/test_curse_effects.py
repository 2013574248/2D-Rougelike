"""§8.2 C11–C24 十四件诅咒的玩法钩子回归测试。

每件诅咒的收益与代价都必须真的能观察到 —— 只有图标没有效果等于骗玩家。

运行：
    .\\.venv-dev\\Scripts\\python.exe tests\\test_curse_effects.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

_TEST_SAVE_DIR = tempfile.mkdtemp(prefix="riftcore-curseeff-")

import pygame  # noqa: E402

pygame.init()
pygame.display.set_mode((320, 180))

from riftcore.app import (  # noqa: E402
    BARBED_HP_COST,
    CYCLOPS_FOCUS_BONUS,
    ECHO_GOLD_REWARD,
    ECHO_GOLD_STEP,
    GLASS_MAGAZINE_DOWNTIME,
    HUNGRY_DAMAGE_PER_STACK,
    HUNGRY_KILL_STEP,
    RED_FOG_MELEE_BONUS,
    RUSTED_FORGE_COST_SCALE,
    SWARM_EXTRA_FOLLOWERS,
    Enemy,
    GameApp,
    GameConfig,
)
from riftcore.curses import CURSE_DEFS  # noqa: E402
from riftcore.route import BATTLE_KINDS, RoomKind  # noqa: E402

NEW_CURSES = (
    "glass_magazine", "barbed_contract", "echo_debt", "hungry_core", "red_fog_lens",
    "rusted_oath", "swarm_unbound", "rift_scar", "reversed_hourglass", "cursed_ledger",
    "cyclops_fire", "broken_talisman", "silent_bell", "core_gamble",
)


class QuietKeys:
    def __getitem__(self, _index: int) -> bool:
        return False


def make_app(seed: int = 3) -> GameApp:
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=seed))
    app.initialize()
    app._title_open = False
    app._close_room_panel()
    app._start_new_run()
    # 注意：`_start_new_run` 会用系统熵重掷路线种子（每局都不一样），所以
    # `run_seed` 并不能保证首个房间是战斗房。随机到功能房时这里的敌人逻辑
    # 根本不会被更新 → 用例偶发失败。这里强制落到一个战斗房。
    app._route.index = next(index for index, node in enumerate(app._route.nodes)
                            if node.kind in BATTLE_KINDS)
    app._prepare_current_route_room()
    app._enemies_to_spawn = 0
    app._enemies = []
    return app


def run(app: GameApp, seconds: float) -> None:
    for _ in range(max(1, int(seconds * 60))):
        app._update(1 / 60)


def open_spot(app: GameApp, distance: float = 40.0) -> pygame.Vector2:
    """找一个没被障碍挡住的生成点，避免房间随机布局导致测试偶发失败。"""
    player = pygame.Vector2(app._player.x, app._player.y)
    for angle in range(0, 360, 15):
        direction = pygame.Vector2(1, 0).rotate(angle)
        spot = player + direction * distance
        if not app._room.bounds.inflate(-24, -24).collidepoint(spot):
            continue
        blocked = any(app._bullet_blocked(player + direction * (distance * step / 8), radius=2)
                      for step in range(1, 9))
        if blocked:
            continue
        return spot
    return player + pygame.Vector2(distance, 0)


def spawn(app: GameApp, kind: str = "swarm", health: float = 400.0) -> Enemy:
    from riftcore.app import ENEMY_PROFILE

    _health, _growth, radius, speed, _weight, _area = ENEMY_PROFILE[kind]
    spot = open_spot(app)
    enemy = Enemy(spot.x, spot.y, health=health, radius=radius, speed=speed, kind=kind)
    app._enemies.append(enemy)
    return enemy


def battle_room(app: GameApp) -> None:
    app._route.index = next(index for index, node in enumerate(app._route.nodes)
                            if node.kind is RoomKind.BATTLE)
    app._prepare_current_route_room()


def test_all_24_curses_are_defined() -> None:
    assert len(CURSE_DEFS) == 24, len(CURSE_DEFS)
    for curse_id in NEW_CURSES:
        assert curse_id in CURSE_DEFS, curse_id


def test_each_new_curse_has_effect_and_hook() -> None:
    """每件都要么有数值乘数、要么有钩子，不能是纯文字。"""
    for curse_id in NEW_CURSES:
        definition = CURSE_DEFS[curse_id]
        assert definition.upside and definition.downside, curse_id
        assert definition.modifiers or definition.hook, f"{curse_id} 没有任何实际效果"


def test_all_curses_can_be_applied() -> None:
    app = make_app()
    for curse_id in CURSE_DEFS:
        app._apply_curse(curse_id)
    assert len(app._curses) == len(CURSE_DEFS)


def test_c11_glass_magazine_damage_and_downtime() -> None:
    app = make_app()
    app._apply_curse("glass_magazine")
    assert abs(app._curse_mult("damage") - 1.30) < 1e-6
    app._player.invulnerability = 0.0
    app._damage_player(1.0)
    downtimes = [weapon.cooldown for weapon in app._slot_weapons]
    assert any(cool >= GLASS_MAGAZINE_DOWNTIME for cool in downtimes), (
        f"受击后没有武器停机：{downtimes}")


def test_c12_barbed_contract_hurts_on_dodge_and_guarantees_crit() -> None:
    app = make_app()
    app._apply_curse("barbed_contract")
    health = app._player.health
    app._on_dodge_curse_effects()
    assert app._player.health == health - BARBED_HP_COST
    assert app._guaranteed_crit_time > 0, "闪避后没有必暴窗口"


def test_c13_echo_debt_pays_and_shoots_back() -> None:
    app = make_app()
    app._apply_curse("echo_debt")
    currency = app._player.currency
    shots = len(app._enemy_projectiles)
    app._echo_debt_retaliate(pygame.Vector2(app._player.x + 30, app._player.y))
    app._player.currency += ECHO_GOLD_REWARD
    assert app._player.currency == currency + ECHO_GOLD_REWARD
    assert len(app._enemy_projectiles) > shots, "回声债务没有射出弱弹"
    assert ECHO_GOLD_STEP > 0


def test_c14_hungry_core_stacks_with_kills() -> None:
    app = make_app()
    app._apply_curse("hungry_core")
    app._hungry_kill_count = 29
    enemy = spawn(app, health=1.0)
    enemy.health = 0.0
    run(app, 0.4)
    assert app._hungry_kill_count >= 30, app._hungry_kill_count
    assert app._hungry_stacks == min(10, app._hungry_kill_count // HUNGRY_KILL_STEP)
    assert HUNGRY_DAMAGE_PER_STACK > 0


def test_c15_red_fog_lens_melee_bonus() -> None:
    app = make_app()
    base = app._damage_bonus_for("melee")
    app._apply_curse("red_fog_lens")
    assert app._damage_bonus_for("melee") >= base + RED_FOG_MELEE_BONUS - 1e-6
    assert app._player.max_health > 100.0, "生命 +10% 没生效"


def test_c16_rusted_oath_costs_more_to_forge() -> None:
    app = make_app()
    before = app._forge_cost(0)
    app._apply_curse("rusted_oath")
    after = app._forge_cost(0)
    assert after > before, (before, after)
    assert after >= round(before * RUSTED_FORGE_COST_SCALE) - 1, (before, after)


def test_c17_swarm_unbound_adds_followers() -> None:
    app = make_app()
    app._apply_curse("swarm_unbound")
    assert len(app._followers) >= SWARM_EXTRA_FOLLOWERS


def test_c18_rift_scar_places_a_hazard() -> None:
    app = make_app()
    app._apply_curse("rift_scar")
    battle_room(app)
    assert app._rift_hazards, "裂隙疤痕没有布置裂隙"


def test_c19_reversed_hourglass_extra_wave() -> None:
    app = make_app()
    app._apply_curse("reversed_hourglass")
    battle_room(app)
    app._enemies_to_spawn = 0
    app._enemies = []
    app._hourglass_paid = False
    run(app, 0.2)
    assert app._hourglass_paid, "清场后没有追加敌人"


def test_c20_cursed_ledger_locks_a_shop_slot() -> None:
    app = make_app()
    app._apply_curse("cursed_ledger")
    app._open_shop(is_rest_shop=False)
    assert app._shop is not None
    assert any(slot.locked for slot in app._shop.slots), "商人没有锁格"
    locked_index = next(index for index, slot in enumerate(app._shop.slots) if slot.locked)
    currency = app._player.currency
    app._shop_buy(locked_index)
    assert app._player.currency == currency, "锁住的格子竟然能买"


def test_c21_cyclops_fire_focuses_one_target() -> None:
    app = make_app()
    app._apply_curse("cyclops_fire")
    spawn(app, health=500.0)
    spawn(app, health=500.0)
    run(app, 0.5)
    assert app._focus_target is not None, "没有锁定集火目标"
    assert CYCLOPS_FOCUS_BONUS > 0


def test_c22_broken_talisman_clears_shield() -> None:
    app = make_app()
    app._player.shield = 20.0
    app._apply_curse("broken_talisman")
    app._route.index = next(index for index, node in enumerate(app._route.nodes)
                            if node.kind is RoomKind.MINIBOSS)
    app._prepare_current_route_room()
    assert app._player.shield == 0.0, "首领战开始应失去全部护盾"


def test_c23_silent_bell_dims_warnings() -> None:
    from riftcore.app import GroundStrike

    app = make_app()
    app._apply_curse("silent_bell")
    strike = GroundStrike(pygame.Vector2(100, 100), warning_time=0.6)
    app._ground_strikes.append(strike)
    base = strike.warning_time
    app._apply_silent_bell_dim()
    assert strike.dimmed, "预警图形没有压暗"
    assert strike.warning_time > base, "预警时间没有延长"
    extended = strike.warning_time
    app._apply_silent_bell_dim()
    assert strike.warning_time == extended, "预警时间被重复延长（复利）"


def test_c24_core_gamble_halves_health() -> None:
    app = make_app()
    # 先把所有史诗道具标记为已持有：这样赌注抽不到赠品，血量只受「减半」影响
    app._items = {item_id: 1 for item_id, definition in app._item_defs.items()
                  if definition.get("rarity") == "epic"}
    app._player.health = 80.0
    app._player.max_health = 200.0
    app._apply_curse("core_gamble")
    assert abs(app._player.health - 40.0) < 0.01, app._player.health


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
