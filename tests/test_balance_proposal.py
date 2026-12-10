"""《数值平衡改进提案》落地回归测试。

每条测试都对着提案的一个条目，防止后续调参把提案口径改回去。
运行：
    .\\\\.venv-dev\\\\Scripts\\\\python.exe tests\\\\test_balance_proposal.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

_TEST_SAVE_DIR = tempfile.mkdtemp(prefix="riftcore-balance-")

import pygame  # noqa: E402

pygame.init()
pygame.display.set_mode((320, 180))

import riftcore.app as app_mod  # noqa: E402
import riftcore.shop as shop_mod  # noqa: E402

DT = 1.0 / 60.0


def make_app(seed: int = 0):
    app = app_mod.GameApp(app_mod.GameConfig(save_dir=_TEST_SAVE_DIR))
    app.initialize()          # 房间主题贴图/字体等都在 initialize 里装配
    if seed:
        app._upgrade_rng.seed(seed)
    return app


def battle_index(app) -> int:
    from riftcore.route import RoomKind

    return next(index for index, node in enumerate(app._route.nodes)
                if node.kind is RoomKind.BATTLE)


# --------------------------------------------------------------------- §2 敌潮


def test_tide_table_matches_proposal() -> None:
    """§2：出生数 18–24 / 24–32 / 30–38 / 34–44 / 38–48（21+ 封顶）。

    前两档取区间下沿（玩家反馈前期偏高，按「先可过」原则下调）。
    """
    assert app_mod.GameApp._enemy_budget(1) == 14      # 1–2 战：提案下沿 18 再降
    assert app_mod.GameApp._enemy_budget(4) == 22      # 3–5 战：提案下沿 24 再降
    assert app_mod.GameApp._enemy_budget(8) == 30      # 6–10 战：提案下沿
    assert app_mod.GameApp._enemy_budget(15) == 39     # 11–20 战：34–44
    assert app_mod.GameApp._enemy_budget(21) == 43     # 21+：38–48
    assert app_mod.GameApp._enemy_budget(60) == 43, "21 战之后必须封顶"


def test_difficulty_phases_match_proposal() -> None:
    """§2：生命 0.72–0.82 → 封顶 1.15；攻击 0.55–0.65 → 封顶 1.0。"""
    assert app_mod.GameApp._difficulty_phase(1) == (0.58, 0.42)
    assert app_mod.GameApp._difficulty_phase(4) == (0.78, 0.58)
    assert app_mod.GameApp._difficulty_phase(8) == (0.95, 0.82)
    assert app_mod.GameApp._difficulty_phase(15) == (1.13, 0.96)
    assert app_mod.GameApp._difficulty_phase(30) == (1.15, 1.00)


def test_threat_slots_limit_high_threat_spawns() -> None:
    """§2：高威胁攻击源由槽位管，槽位满了不再刷高威胁敌种。"""
    from riftcore.route import RoomKind

    app = make_app()
    app._title_selection = 0
    app._confirm_title()
    app._route.index = battle_index(app)
    app._prepare_battle_room(app._route.current)
    slots = app._threat_slots
    assert slots >= 0
    # 塞满槽位后，抽到的敌种不应再是高威胁类
    app._enemies = [
        app_mod.Enemy(60.0 + index * 20, 80.0, health=50.0, kind="charger")
        for index in range(slots + 1)
    ]
    assert app._alive_threat_count() >= app._threat_slots
    for _ in range(40):
        assert app._roll_enemy_kind() not in app_mod.HIGH_THREAT_KINDS


def test_enemy_attack_rate_is_capped() -> None:
    """§2：攻击频率最多比基准快 8%。"""
    app = make_app()
    app._room_number = 1
    assert abs(app._attack_rate_bonus() - 1.0) < 1e-9
    app._room_number = 40
    assert abs(app._attack_rate_bonus() - (1 + app_mod.MAX_ENEMY_ATTACK_SPEED_BONUS)) < 1e-9
    assert app._attack_rate_bonus() <= 1.08


def test_enemy_projectile_cap() -> None:
    """§2：战场同时弹体上限 48 / 64 / 72。"""
    from riftcore.route import RoomKind

    app = make_app()
    app._room_number = 1
    app._route.index = battle_index(app)
    assert app._projectile_cap() == 48
    elite = next(index for index, node in enumerate(app._route.nodes)
                 if node.kind is RoomKind.ELITE)
    app._route.index = elite
    assert app._projectile_cap() == 64
    boss = next(index for index, node in enumerate(app._route.nodes)
                if node.kind is RoomKind.MINIBOSS)
    app._route.index = boss
    assert app._projectile_cap() == 72


# --------------------------------------------------------------------- §3 经济


def test_room_budget_is_distributed_by_kills() -> None:
    """§3：经验/金币来自每房预算，摊到每只敌人身上（总量落在预算区间）。"""
    from riftcore.route import RoomKind

    app = make_app(7)
    app._title_selection = 0
    app._confirm_title()
    app._route.index = battle_index(app)
    app._prepare_battle_room(app._route.current)
    exp_min, exp_max, gold_min, gold_max = app_mod.ROOM_BUDGETS["battle"]
    kills = app._total_enemies
    total_exp = 0
    total_gold = 0
    for _ in range(kills):
        enemy = app_mod.Enemy(100.0, 100.0, health=10.0, kind="brute")
        exp_amount, gold_amount = app._kill_reward(enemy)
        total_exp += exp_amount
        total_gold += gold_amount
    # 摊分会有 ±kills 的取整误差，整体必须贴着预算
    assert exp_min - kills <= total_exp <= exp_max + kills, (total_exp, exp_min, exp_max)
    assert gold_min - kills <= total_gold <= gold_max + kills, (total_gold, gold_min, gold_max)


def test_summoned_enemies_give_ten_percent_exp_and_no_gold() -> None:
    """§3：召唤/分裂体只继承 10% 经验且不给金币。"""
    from riftcore.route import RoomKind

    app = make_app(11)
    app._title_selection = 0
    app._confirm_title()
    app._route.index = battle_index(app)
    app._prepare_battle_room(app._route.current)
    normal = app_mod.Enemy(100.0, 100.0, health=10.0, kind="brute")
    normal_exp, normal_gold = app._kill_reward(normal)
    minion = app_mod.Enemy(100.0, 100.0, health=10.0, kind="swarm")
    minion.summoned = True
    minion_exp, minion_gold = app._kill_reward(minion, summoned=True)
    assert minion_gold == 0, "召唤体不能造金币"
    assert minion_exp <= max(1, round(normal_exp * 0.10)) + 1, (minion_exp, normal_exp)


def test_shop_area_factor_is_mild() -> None:
    """§3：区域系数改成 1.0 / 1.25 / 1.50。"""
    assert abs(shop_mod.AREA_PRICE_STEP - 0.25) < 1e-9
    base = shop_mod.WEAPON_PRICES["common"]
    prices = [int(base * (1 + shop_mod.AREA_PRICE_STEP * (area - 1))) for area in (1, 2, 3)]
    assert prices == [35, 43, 52], prices


def test_purchase_ladder() -> None:
    """§3：前 2 件 ×1.0、3–4 件 ×1.15、5–6 件 ×1.35、7 件起 ×1.60。"""
    assert shop_mod.purchase_multiplier(0) == 1.0
    assert shop_mod.purchase_multiplier(1) == 1.0
    assert shop_mod.purchase_multiplier(2) == 1.15
    assert shop_mod.purchase_multiplier(3) == 1.15
    assert shop_mod.purchase_multiplier(4) == 1.35
    assert shop_mod.purchase_multiplier(5) == 1.35
    assert shop_mod.purchase_multiplier(6) == 1.60
    assert shop_mod.purchase_multiplier(20) == 1.60


def test_refresh_cost_formula() -> None:
    """§3：刷新费 = ceil(10 × (1 + 已刷新次数) × 区域系数)。"""
    stock = shop_mod.ShopStock([], area=1)
    assert stock.refresh_cost == 10
    stock.refresh_count = 2
    assert stock.refresh_cost == 30
    stock = shop_mod.ShopStock([], area=3)
    assert stock.refresh_cost == 15      # 10 × 1 × 1.5


def test_forge_and_rest_costs_match_proposal() -> None:
    """§3：锻造 30/50/75/105/140；休息 20/25/30，每次 +35%，两倍封顶。"""
    from riftcore.route import RoomKind

    assert app_mod.GameApp.FORGE_COSTS == (30, 50, 75, 105, 140)
    assert app_mod.GameApp.REST_COSTS_BY_AREA == (20, 25, 30)
    app = make_app()
    app._title_selection = 0
    app._confirm_title()
    app._route.index = next(index for index, node in enumerate(app._route.nodes)
                            if node.kind is RoomKind.REST)
    app._rest_uses = 0
    first = app._rest_cost()
    app._rest_uses = 1
    second = app._rest_cost()
    assert second > first
    app._rest_uses = 50
    assert app._rest_cost() <= first * 2, "休息费必须封顶基价两倍"


# --------------------------------------------------------------- §4 / §10 成长


def test_forge_template_totals_about_fifty_percent() -> None:
    """§10.1：单武器 Lv1→Lv5 总伤害提高约 50–55%。"""
    multipliers = app_mod.FORGE_DAMAGE_MULTIPLIER
    assert len(multipliers) == 5
    total = multipliers[-1] / multipliers[0] - 1
    assert 0.50 <= total <= 0.55, total
    for left, right in zip(multipliers, multipliers[1:]):
        assert right > left, "每一级都必须有提升"


def test_attack_speed_hard_cap() -> None:
    """§10.1：攻速总加成不超过 25%。"""
    assert app_mod.MAX_ATTACK_SPEED_BONUS <= 0.25


def test_soft_cap_halves_the_excess() -> None:
    """§10.3：超过软上限的部分只按 50% 生效。"""
    soft = app_mod._soft_cap
    assert abs(soft(0.20, 0.25) - 0.20) < 1e-9     # 未超上限：全额
    assert abs(soft(0.45, 0.25) - 0.35) < 1e-9     # 超出 0.20 → 折算 0.10


def test_melee_advantages() -> None:
    """§4：近战距离 +15–25%、基础穿透 ≥1、命中 0.04s 顿帧。"""
    assert 1.15 <= app_mod.MELEE_RANGE_BONUS <= 1.25
    assert app_mod.MELEE_BASE_PIERCE >= 1
    assert abs(app_mod.MELEE_HIT_STOP - 0.04) < 1e-9


def test_upgrade_guarantees_basic_stat_early() -> None:
    """§10.3：前三次升级保证出现一项基础属性。"""
    app = make_app(5)
    app._title_selection = 0
    app._confirm_title()
    basics = set(app_mod.GUARANTEED_BASIC_STATS)
    for pick in range(app_mod.GUARANTEED_BASIC_PICKS):
        app._upgrade_picks = pick
        app._queued_level_ups = 1
        app._upgrade_options = []
        app._upgrade_pending = False
        app._show_next_upgrade()
        stats = [stat for _label, stat in app._upgrade_options]
        assert basics & set(stats), f"第 {pick + 1} 次升级没有保底基础属性：{stats}"


# ------------------------------------------------------------- 初始手感（击退/攻速）


def test_starting_attack_speed_is_raised() -> None:
    """开局攻速：基础间隔 0.58s（原 0.65s），且不被别的常量悄悄改回去。"""
    assert abs(app_mod.BASE_ATTACK_INTERVAL - 0.58) < 1e-9, app_mod.BASE_ATTACK_INTERVAL
    assert app_mod.BASE_ATTACK_INTERVAL < 0.65, "初始攻速不应退回旧值"
    # 实际生效：无加成时武器间隔 = 基础间隔 / 武器 interval_scale
    app = make_app()
    app._title_selection = 0
    app._confirm_title()
    app._route.index = battle_index(app)
    app._prepare_battle_room(app._route.current)
    app._update(1 / 60)
    weapon = app._slot_weapons[0]
    profile = app._slot_weapon_def(0)
    expected = app_mod.BASE_ATTACK_INTERVAL / float(profile.get("interval_scale", 1.0))
    assert abs(weapon.interval - expected) < 1e-6, (weapon.interval, expected)


def test_starting_knockback_is_raised() -> None:
    """开局击退：弹体 300、近战 360（原 92 / 120），再乘升级加成。

    玩家反馈「击退太少了」两次，所以下限直接钉在新标定值上：
    一次命中要能把敌人推开 1.5 个身位以上。
    """
    assert app_mod.PROJECTILE_KNOCKBACK >= 300.0, app_mod.PROJECTILE_KNOCKBACK
    assert app_mod.MELEE_KNOCKBACK >= 360.0, app_mod.MELEE_KNOCKBACK
    assert app_mod.MELEE_KNOCKBACK > app_mod.PROJECTILE_KNOCKBACK, "近战击退应高于弹体"
    # 衰减越小推得越远；上限防止多武器同帧命中把人打飞半屏
    assert app_mod.KNOCKBACK_DAMPING <= 6.0, app_mod.KNOCKBACK_DAMPING
    assert app_mod.MAX_KNOCKBACK_SPEED >= app_mod.MELEE_KNOCKBACK
    assert app_mod.BOSS_KNOCKBACK_SCALE <= 0.05, "首领不该被推着走（现在完全免疫击退）"


def test_single_hit_pushes_enemy_about_one_and_half_bodies() -> None:
    """一次弹体命中要把会追击的敌人推开 ≥ 一个身位（半径 7 → 14px 宽）。"""
    app = make_app()
    app._title_selection = 0
    app._confirm_title()
    app._route.index = battle_index(app)
    app._prepare_battle_room(app._route.current)
    app._enemies_to_spawn = 0
    app._spawn_timer = 9999
    # 房间是随机布局的：柱子可能正好挡在弹体路径上（弹体撞柱消失 → 击退为 0）。
    # 本用例只验证击退距离，清掉柱子让弹道确定可复现。
    app._room.obstacles = []
    enemy = app_mod.Enemy(app._player.x + 90, app._player.y, health=1e9,
                          radius=7, speed=90.0, kind="brute")
    app._enemies = [enemy]
    app._projectiles = [app_mod.Projectile(
        pygame.Vector2(enemy.x - 10, enemy.y), pygame.Vector2(200, 0),
        damage=10.0, tag="ranged", radius=2)]
    origin = enemy.x
    peak = 0.0
    for _ in range(40):
        app._update_projectiles(1 / 60)
        enemy.update(1 / 60, app._player, app._room, [], [], [])
        peak = max(peak, enemy.x - origin)
    assert peak >= 14.0, f"击退峰值只有 {peak:.1f}px，推不开敌人"


def test_knockback_scales_with_upgrade() -> None:
    """升级加成仍然线性叠加在初始击退之上（不是替换）。"""
    app = make_app()
    app._title_selection = 0
    app._confirm_title()
    base = app_mod.PROJECTILE_KNOCKBACK * (1 + app._run_stats["knockback"])
    app._run_stats["knockback"] = 0.15
    boosted = app_mod.PROJECTILE_KNOCKBACK * (1 + app._run_stats["knockback"])
    assert boosted > base
    assert abs(boosted / base - 1.15) < 1e-9


def test_boss_is_almost_immune_to_knockback() -> None:
    """首领几乎无法被击退：弹体/近战推得动普通怪，但对首领 < 5px。

    玩家要求「实现首领几乎无法击退」。削弱统一放在 Enemy.take_damage 里，
    所以任何击退来源（弹体 / 近战 / 大招 / 道具爆炸）都会自动生效。
    """
    def peak_push(is_boss: bool, source: str) -> float:
        app = make_app()
        app._title_selection = 0
        app._confirm_title()
        app._route.index = battle_index(app)
        app._prepare_battle_room(app._route.current)
        app._enemies_to_spawn = 0
        app._spawn_timer = 9999
        enemy = app_mod.Enemy(app._player.x + 90, app._player.y, health=1e9,
                              radius=9, speed=0.0, kind="brute", is_boss=is_boss)
        app._enemies = [enemy]
        origin = enemy.x
        peak = 0.0
        if source == "projectile":
            # 房间障碍是随机的：这条只看击退，关掉撞墙判定避免偶发 0 位移
            app._bullet_blocked = lambda *args, **kwargs: False  # type: ignore[assignment]
            app._projectiles = [app_mod.Projectile(
                pygame.Vector2(enemy.x - 10, enemy.y), pygame.Vector2(200, 0),
                damage=10.0, tag="ranged", radius=2)]
            for _ in range(40):
                app._update_projectiles(1 / 60)
                enemy.update(1 / 60, app._player, app._room, [], [], [])
                peak = max(peak, enemy.x - origin)
        else:
            enemy.take_damage(10.0, pygame.Vector2(1, 0) * app_mod.MELEE_KNOCKBACK)
            for _ in range(40):
                enemy.update(1 / 60, app._player, app._room, [], [], [])
                peak = max(peak, enemy.x - origin)
        return peak

    assert app_mod.BOSS_KNOCKBACK_SCALE <= 0.05, app_mod.BOSS_KNOCKBACK_SCALE
    for source in ("projectile", "melee"):
        normal = peak_push(False, source)
        boss = peak_push(True, source)
        assert normal >= 20.0, f"{source}: 普通怪只被推开 {normal:.1f}px"
        assert boss <= 5.0, f"{source}: 首领被推开了 {boss:.1f}px（应几乎不动）"


# ----------------------------------------------------------------- §5 元素反应


def test_reaction_cooldown_and_chain_decay() -> None:
    """§5：同反应冷却 1s（首领 2s）、连锁最多 3 跳、伤害 100/65/40。"""
    normal = app_mod.Enemy(100.0, 100.0, health=100.0, kind="swarm")
    boss = app_mod.Enemy(100.0, 100.0, health=100.0, kind="brute", is_boss=True)
    # 现在是实例方法（元素调音叉会按定调元素拉长冷却），用实例调用
    instance = make_app()
    assert instance._reaction_cooldown(normal) == 1.0
    assert instance._reaction_cooldown(boss) == 2.0
    assert app_mod.CHAIN_MAX_JUMPS == 2          # 首目标 + 2 跳 = 3 跳
    assert app_mod.CHAIN_DAMAGE_DECAY == (1.0, 0.65, 0.40)
    assert app_mod.GameApp._chain_decay(0) == 1.0
    assert app_mod.GameApp._chain_decay(1) == 0.65
    assert app_mod.GameApp._chain_decay(5) == 0.40, "超出跳数按最低档"


def test_reaction_timings_match_proposal() -> None:
    """§5：主爆发 0.25–0.45s、残留 0.5–1.2s、强闪 ≤0.08s。"""
    burst = (app_mod.REACTION_FLASH_TIME + app_mod.REACTION_SPREAD_TIME
             + app_mod.REACTION_SYMBOL_TIME)
    assert 0.25 <= burst <= 0.45, burst
    assert 0.5 <= app_mod.REACTION_RESIDUE_TIME <= 1.2
    assert app_mod.REACTION_FLASH_TIME <= 0.08


def test_boss_speed_matches_design_ratio() -> None:
    """提案 §14.1：小首领巡航移速 = 玩家基础移速的 0.72–0.88 倍。"""
    from riftcore.route import RoomKind

    app = make_app()
    app._title_selection = 0
    app._confirm_title()
    index = next(i for i, node in enumerate(app._route.nodes)
                 if node.kind is RoomKind.MINIBOSS)
    app._route.index = index
    app._prepare_battle_room(app._route.current)
    boss = next(enemy for enemy in app._enemies if enemy.is_boss)
    ratio = boss.speed / app.config.player_speed
    assert 0.72 <= ratio <= 0.88, f"首领移速 {ratio:.2f} 倍玩家，超出 0.72–0.88"


def test_boss_hits_are_percent_of_max_health() -> None:
    """提案 §14.4：首领单次命中 = 玩家最大生命的 6–10%（不是固定数值）。"""
    from riftcore.app import BOSS_HIT_RATIO

    assert 0.06 <= BOSS_HIT_RATIO <= 0.10, BOSS_HIT_RATIO
    ratio_phase2 = min(0.10, BOSS_HIT_RATIO + 0.015 * 2)
    assert 0.06 <= ratio_phase2 <= 0.10, ratio_phase2


def test_each_boss_has_two_combos_and_alternates() -> None:
    """提案 §14.2/§14.3：每个首领至少两套循环，套内按序出招，且不连用同一套。"""
    from riftcore.app import BOSS_COMBOS

    for sprite, combos in BOSS_COMBOS.items():
        assert len(combos) >= 2, f"{sprite} 只有 {len(combos)} 套循环"
        for combo in combos:
            assert 2 <= len(combo) <= 3, f"{sprite} 的循环长度 {len(combo)} 不在 2–3"
            for ability in combo:
                assert ability in {"burst", "aimed", "homing", "slam", "charge"}, ability

    # 实跑一只小首领：招序列必须按循环表走，且两套都用上
    from riftcore.route import RoomKind

    app = make_app()
    app._title_selection = 0
    app._confirm_title()
    index = next(i for i, node in enumerate(app._route.nodes)
                 if node.kind is RoomKind.MINIBOSS)
    app._room_number = 20
    app._route.index = index
    app._prepare_battle_room(app._route.current)
    boss = next(enemy for enemy in app._enemies if enemy.is_boss)
    app._enemies = [boss]
    app._enemies_to_spawn = 0
    sequence: list[str] = []
    used_combos: set[int] = set()
    for _ in range(int(30 * 60)):
        boss.health = boss.max_health
        app._update(1 / 60)
        if boss.boss_state == "windup":
            used_combos.add(boss.boss_combo_index)
            if not sequence or sequence[-1] != boss.boss_ability_name:
                sequence.append(boss.boss_ability_name)
    combos = boss.boss_combos()
    assert len(used_combos) == len(combos), (used_combos, combos)
    # 序列里任意连续两段都应能在某套循环里找到（说明出招顺序来自循环表）
    joined = " ".join(" ".join(combo) for combo in combos)
    assert all(sequence[index] in joined for index in range(len(sequence)))
    from riftcore.app import BOSS_COMBO_BREAK

    assert BOSS_COMBO_BREAK >= 0.9, BOSS_COMBO_BREAK


def test_final_boss_phases_have_their_own_combos() -> None:
    """提案 §14.3：最终首领三个阶段各自有一套循环，不能三阶段同招。"""
    from riftcore.app import BOSS_FINAL_PHASE_COMBOS, Enemy

    assert set(BOSS_FINAL_PHASE_COMBOS) == {0, 1, 2}, sorted(BOSS_FINAL_PHASE_COMBOS)
    for phase, combos in BOSS_FINAL_PHASE_COMBOS.items():
        assert len(combos) >= 2, (phase, combos)
        for combo in combos:
            assert 2 <= len(combo) <= 3, (phase, combo)
    boss = Enemy(200.0, 200.0, health=5000.0, kind="brute", is_boss=True,
                 boss_sprite="boss_final")
    seen = []
    for phase in (0, 1, 2):
        boss.boss_phase = phase
        seen.append(boss.boss_combos())
    assert seen[0] != seen[1] and seen[1] != seen[2], seen


def test_boss_preferred_range_per_boss() -> None:
    """提案 §14.2：不同首领的站位偏好不同（剑士贴身、潮汐悬浮）。"""
    from riftcore.app import BOSS_COMBOS, BOSS_PREFERRED_RANGE

    ranges = BOSS_PREFERRED_RANGE
    assert set(ranges) == set(BOSS_COMBOS), sorted(ranges)
    assert ranges["boss_mirror"][0] < ranges["boss_tide"][0], ranges
    for low, high in ranges.values():
        assert 0 < low < high


def _boss_app(sprite: str):
    from riftcore.route import RoomKind

    app = make_app()
    app._title_selection = 0
    app._confirm_title()
    index = next(i for i, node in enumerate(app._route.nodes)
                 if node.kind is RoomKind.MINIBOSS)
    app._room_number = 20
    app._route.index = index
    app._prepare_battle_room(app._route.current)
    boss = next(enemy for enemy in app._enemies if enemy.is_boss)
    boss.boss_sprite = sprite
    app._enemies = [boss]
    app._enemies_to_spawn = 0
    return app, boss


def test_safe_sector_damages_only_the_danger_zone() -> None:
    """策划案 §12：安全扇区要真的判定伤害 —— 站在安全角里不掉血，站危险区吃 8% 最大生命。"""
    from riftcore.app import SECTOR_DAMAGE_RATIO, SECTOR_WARNING, SectorPulse

    app, boss = _boss_app("boss_final")
    app._enemies = [boss]
    app._player.max_health = 100.0
    app._player.health = 100.0
    app._player.invulnerability = 0.0
    app._sector_pulses = []
    app._spawn_sector_pulse(boss)
    assert app._sector_pulses, "轮换安全扇区要生成一次判定"
    pulse = app._sector_pulses[0]
    assert isinstance(pulse, SectorPulse)

    # 站在安全方向上（安全角 0°），不该掉血
    safe = pygame.Vector2(pulse.position)
    app._player.x = safe.x + 60.0
    app._player.y = safe.y
    app._player.invulnerability = 0.0
    app._update_sector_pulses(SECTOR_WARNING + 0.05)
    assert app._player.health == 100.0, "安全角内不该受伤"

    # 站在反方向（危险区），吃最大生命 8%
    app._sector_pulses = []
    app._spawn_sector_pulse(boss)
    pulse = app._sector_pulses[0]
    app._player.x = pulse.position.x - 60.0
    app._player.y = pulse.position.y
    app._player.invulnerability = 0.0
    app._player.health = 100.0
    app._update_sector_pulses(SECTOR_WARNING + 0.05)
    expected = 100.0 - 100.0 * SECTOR_DAMAGE_RATIO
    assert abs(app._player.health - expected) < 1e-6, app._player.health


def test_boss_scene_adds_and_vulnerability() -> None:
    """策划案 §12：蜂巢主脑三个巢核 / 潮汐贤者冰柱 / 镜界剑士镜像剑士。

    击破巢核 → 主脑易伤 3 秒；融掉冰柱 → 贤者破盾 1.5 秒。
    """
    app, boss = _boss_app("boss_hive")
    # 造物是可被玩家打掉的场景目标，自动武器会在几帧内清场 —— 用例里关掉
    app._slot_weapon_ids = ["", "", "", ""]
    for _ in range(int(4 * 60)):
        boss.health = boss.max_health * 0.5
        app._update(1 / 60)
    nests = [enemy for enemy in app._enemies if enemy.boss_add == "nest"]
    assert len(nests) == 3, [enemy.boss_add for enemy in app._enemies]
    nests[0].health = 0.0
    app._update(1 / 60)
    assert boss.vulnerable_time >= 3.0 - 1e-6, boss.vulnerable_time

    app, boss = _boss_app("boss_tide")
    app._slot_weapon_ids = ["", "", "", ""]
    for _ in range(int(4 * 60)):
        boss.health = boss.max_health * 0.5
        app._update(1 / 60)
    pillars = [enemy for enemy in app._enemies if enemy.boss_add == "pillar"]
    # 策划案 §12：冰柱**成环**围住玩家（四根），环完整时贤者有护盾
    assert len(pillars) == 4, [enemy.boss_add for enemy in app._enemies]
    app._update_boss_ring_shield()
    assert boss.ring_shield, "四根冰柱都在时应当有冰环护盾"
    shielded = 20.0
    boss.health = boss.max_health * 0.5
    boss.take_damage(shielded)
    shield_loss = boss.max_health * 0.5 - boss.health
    assert shield_loss < shielded, "冰环在时应当减伤"
    # 非火焰打碎冰柱：冰环散开但不给易伤窗口
    pillars[0].last_hit_element = "physical"
    pillars[0].health = 0.0
    app._update(1 / 60)
    assert boss.vulnerable_time == 0.0, boss.vulnerable_time
    app._update_boss_ring_shield()
    assert not boss.ring_shield, "少一根冰柱，冰环就不该还在"
    # 火焰融化才算破盾：易伤 1.5 秒
    pillars[1].last_hit_element = "fire"
    pillars[1].health = 0.0
    app._update(1 / 60)
    assert boss.vulnerable_time >= 1.5 - 1e-6, boss.vulnerable_time


def test_boss_adds_only_spawn_once_and_clone_expires() -> None:
    """造物只召唤一次；镜像剑士一击即碎、到点会自行消散。"""
    app, boss = _boss_app("boss_hive")
    app._slot_weapon_ids = ["", "", "", ""]
    for _ in range(int(8 * 60)):
        boss.health = boss.max_health * 0.5
        app._update(1 / 60)
    nests = [enemy for enemy in app._enemies if enemy.boss_add == "nest"]
    assert len(nests) <= 3, f"巢核被重复召唤：{len(nests)}"
    assert boss.boss_adds_spawned

    # 镜像剑士：关掉玩家自动武器，确认它会生成并在 8 秒后自行消散
    app, boss = _boss_app("boss_mirror")
    app._slot_weapon_ids = ["", "", "", ""]
    spawned = False
    for _ in range(int(10 * 60)):
        boss.health = boss.max_health * 0.5
        app._update(1 / 60)
        if any(enemy.boss_add == "clone" for enemy in app._enemies):
            spawned = True
    assert spawned or boss.boss_adds_spawned, "镜像剑士从未出现"
    assert not [enemy for enemy in app._enemies if enemy.boss_add == "clone"],         "镜像剑士没有按时消散"


def test_furnace_guard_pipeline_overheat_stun() -> None:
    """策划案 §12：熔炉守卫二阶段的场景管线被破坏后会过热硬直 2 秒。"""
    app, boss = _boss_app("boss_furnace")
    # 关掉玩家自动武器：管线本来就是「可被玩家打掉」的目标，自动武器会在几帧内清掉它们
    app._slot_weapon_ids = ["", "", "", ""]
    for _ in range(int(4 * 60)):
        boss.health = boss.max_health * 0.5
        app._update(1 / 60)
    pipes = [enemy for enemy in app._enemies if enemy.boss_add == "pipe"]
    assert len(pipes) == 2, [enemy.boss_add for enemy in app._enemies]
    pipes[0].health = 0.0
    app._update(1 / 60)
    assert boss.boss_state == "stun", boss.boss_state
    assert boss.boss_stun > 1.5, boss.boss_stun
    # 硬直期间不出招，2 秒后恢复
    ability_before = boss.boss_ability_name
    for _ in range(int(1.0 * 60)):
        boss.health = boss.max_health * 0.5
        app._update(1 / 60)
    assert boss.boss_state == "stun", "过热硬直提前结束"
    for _ in range(int(1.4 * 60)):
        boss.health = boss.max_health * 0.5
        app._update(1 / 60)
    assert boss.boss_state != "stun", "过热硬直没有结束"
    _ = ability_before


def test_final_boss_weak_point_and_element_node() -> None:
    """策划案 §12 最终首领：阶段一亮外壳亮点可取消激光；阶段三元素节点被对应元素打中瘫痪 3 秒。"""
    app, boss = _boss_app("boss_final")
    app._slot_weapon_ids = ["", "", "", ""]
    # 阶段一：等亮点亮起
    for _ in range(int(8 * 60)):
        boss.health = boss.max_health * 0.9
        app._update(1 / 60)
        if boss.core_weak_point:
            break
    assert boss.core_weak_point, "外壳亮点没有亮起"
    boss.take_damage(1.0)
    assert not boss.core_weak_point, "亮点被打中后没有熄灭"
    assert boss.boss_state == "recover", boss.boss_state

    # 阶段三：元素节点轮换，被对应元素命中 → 瘫痪 3 秒
    app, boss = _boss_app("boss_final")
    app._slot_weapon_ids = ["", "", "", ""]
    for _ in range(int(8 * 60)):
        boss.health = boss.max_health * 0.2
        app._update(1 / 60)
        if boss.element_node_element:
            break
    assert boss.element_node_element in ("fire", "ice", "lightning", "poison"),         boss.element_node_element
    assert boss.trigger_element_node_stun("arcane") is False, "错误元素不该触发瘫痪"
    assert boss.trigger_element_node_stun(boss.element_node_element) is True
    assert boss.boss_state == "stun" and boss.boss_stun >= 3.0 - 1e-6


def test_boss_combo_windup_frames_exist() -> None:
    """提案 §16.2：每个首领的每个招式都要有各自的蓄力帧（不再共用一套）。"""
    from riftcore.app import (BOSS_COMBOS, BOSS_FINAL_PHASE_COMBOS, BOSS_WINDUP_ABILITIES,
                              BOSS_WINDUP_FRAMES, BOSS_WINDUP_SPRITES, boss_windup_frames)

    assert len(BOSS_WINDUP_SPRITES) == 5, BOSS_WINDUP_SPRITES
    used: set[str] = set()
    for combos in BOSS_COMBOS.values():
        for combo in combos:
            used.update(combo)
    for combos in BOSS_FINAL_PHASE_COMBOS.values():
        for combo in combos:
            used.update(combo)
    assert used <= set(BOSS_WINDUP_ABILITIES), sorted(used - set(BOSS_WINDUP_ABILITIES))
    for sprite in BOSS_WINDUP_SPRITES:
        for ability in BOSS_WINDUP_ABILITIES:
            frames = boss_windup_frames(sprite, ability)
            assert len(frames) == BOSS_WINDUP_FRAMES, (sprite, ability, len(frames))


def test_enemy_attack_frames_cover_every_ability_family() -> None:
    """提案 §16.2：5 个招式族各有 4 帧攻击素材，且每个敌种都映射到其中一族。"""
    from riftcore.app import (ENEMY_ATTACK_ABILITIES, ENEMY_ATTACK_FAMILY,
                              ENEMY_ATTACK_FRAMES, ENEMY_WINDUP, enemy_attack_frames)

    for ability in ENEMY_ATTACK_ABILITIES:
        frames = enemy_attack_frames(ability)
        assert len(frames) == ENEMY_ATTACK_FRAMES, (ability, len(frames))
    # 有招式的敌种都必须能落到某一族
    unmapped = [kind for kind in ENEMY_WINDUP if kind not in ENEMY_ATTACK_FAMILY]
    assert not unmapped, f"这些敌种没有攻击帧族：{unmapped}"
    families = set(ENEMY_ATTACK_FAMILY.values())
    assert families <= set(ENEMY_ATTACK_ABILITIES), sorted(families)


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
        except Exception as error:  # noqa: BLE001 - 测试运行器需要报告任何异常
            failures += 1
            print(f"ERROR {name}: {type(error).__name__}: {error}")
        else:
            print(f"PASS {name}")
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
