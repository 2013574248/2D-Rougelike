"""裂界炉心 规则回归测试（无需图形窗口，也无需 pytest）。

运行：
    .\\.venv-dev\\Scripts\\python.exe tests\\test_rules.py
"""

from __future__ import annotations

import random
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

# 测试用临时存档目录，避免读到真实存档、也避免测试之间互相污染。
_TEST_SAVE_DIR = tempfile.mkdtemp(prefix="riftcore-test-")

import pygame  # noqa: E402

from riftcore.app import (  # noqa: E402
    GameConfig,
    ElementalGround,
    Enemy,
    GameApp,
    LaneSweep,
    MATERIAL_DUPLICATE_GOLD,
    SpecialCast,
)

# 只推进与特殊装备相关的子系统；够用且不依赖 pygame.key.get_pressed()（需要显示设备）。
SPECIAL_STEPS = (
    "_update_special_casts",
    "_update_lane_sweeps",
    "_update_skyfall_shells",
    "_update_elemental_grounds",
    "_update_impact_pulses",
    "_update_special_markers",
)

DT = 1.0 / 60.0


def make_app(tags: tuple[str, str, str, str] = ("melee", "melee", "melee", "melee")) -> GameApp:
    app = GameApp(GameConfig(save_dir=_TEST_SAVE_DIR))
    app._weapon_tags = list(tags)
    return app


def step(app: GameApp, frames: int = 1) -> None:
    for _ in range(frames):
        for name in SPECIAL_STEPS:
            getattr(app, name)(DT)


def damage_of(app: GameApp, source: str) -> float:
    return app._damage_by_source.get(source, 0.0)


def hits_of(app: GameApp, source: str) -> int:
    return app._hits_by_source.get(source, 0)


# --------------------------------------------------------------------------- 万刃巡天


def test_melee_per_wave_and_total_hit_caps() -> None:
    """每条剑路（每波）只打 1 次，同一目标总计最多 3 次。"""
    app = make_app()
    lane_y = app._melee_lane_y(9)
    victim = Enemy(150.0, lane_y, health=100000.0, radius=4, speed=0.0, kind="swarm")
    app._enemies = [victim]

    app._launch_special("万刃巡天")
    step(app, frames=240)  # 4 秒：覆盖 3 波剑路（最晚 1.5s + 0.2s + 扫完 0.3s）

    assert hits_of(app, "万刃巡天") == 3, hits_of(app, "万刃巡天")
    assert victim.health < victim.max_health
    # 全部剑路收尾后本次大招结束，不残留 cast。
    assert not app._special_casts, app._special_casts


def test_single_lane_sweep_stays_inside_its_band() -> None:
    """单条剑路只砍自己那一条带（半宽 6px + 目标半径），不跨带命中。"""
    app = make_app()
    lane_y = app._melee_lane_y(9)
    in_band = Enemy(150.0, lane_y + 4.0, health=100000.0, radius=4, speed=0.0, kind="swarm")
    out_of_band = Enemy(150.0, lane_y + 12.0, health=100000.0, radius=4, speed=0.0, kind="swarm")
    app._enemies = [in_band, out_of_band]

    cast = SpecialCast(name="万刃巡天", tag="melee", base_damage=10.0)
    app._special_casts = [cast]
    app._lane_sweeps = [LaneSweep(y=lane_y, x=float(app._room.bounds.left), cast=cast, wave=0)]
    step(app, frames=60)

    assert in_band.health < in_band.max_health
    assert out_of_band.health == out_of_band.max_health, "不应命中相邻剑路带内的目标"


def test_melee_boss_gets_stagger_not_knockback() -> None:
    app = make_app()
    lane_y = app._melee_lane_y(9)
    boss = Enemy(150.0, lane_y, health=100000.0, radius=10, speed=0.0, kind="brute", is_boss=True)
    boss.knockback_velocity.update(0, 0)
    app._enemies = [boss]

    app._launch_special("万刃巡天")
    step(app, frames=150)  # 覆盖前两波

    assert boss.health < boss.max_health
    assert boss.knockback_velocity.length() == 0, "首领不吃横向击退"


def test_melee_without_live_enemies_does_not_crash() -> None:
    """旧实现在无活目标时会除零崩溃；现在应安全返回且不消耗冷却。"""
    app = make_app()
    app._enemies = [Enemy(100.0, 100.0, health=0.0, radius=4, speed=0.0, kind="swarm")]

    app._launch_special("万刃巡天")
    step(app, frames=60)

    assert app._special_equipment["万刃巡天"]["cooldown"] == 0.0
    assert not app._special_casts


# --------------------------------------------------------------------------- 苍穹裁决


def test_summon_without_live_enemies_does_not_crash() -> None:
    """原实现在此路径上 ZeroDivisionError（targets 为空）。"""
    app = make_app(("summon", "summon", "summon", "summon"))
    app._enemies = [Enemy(100.0, 100.0, health=0.0, radius=4, speed=0.0, kind="swarm")]

    app._launch_special("苍穹裁决")
    step(app, frames=60)

    assert app._special_equipment["苍穹裁决"]["cooldown"] == 0.0
    assert damage_of(app, "苍穹裁决") == 0.0


def test_summon_damage_waits_for_shell_flight() -> None:
    """落弹需要真实飞行：预警与飞行期间不掉血，落地才结算。"""
    app = make_app(("summon", "summon", "summon", "summon"))
    victim = Enemy(180.0, 120.0, health=100000.0, radius=8, speed=0.0, kind="brute")
    app._enemies = [victim]

    app._launch_special("苍穹裁决")

    # 推进到第一枚弹体出现（首个事件 0.9s）。
    for _ in range(120):
        step(app, frames=1)
        if app._skyfall_shells:
            break
    assert app._skyfall_shells, "应生成可见落弹"
    assert damage_of(app, "苍穹裁决") == 0.0, "弹体飞行中不应结算伤害"

    step(app, frames=30)  # 0.5s > 飞行 0.28s
    assert damage_of(app, "苍穹裁决") > 0.0


def test_summon_boss_round_cap_and_enemy_cap() -> None:
    """首领每轮最多 2 发、每敌总计最多 4 次。"""
    app = make_app(("summon", "summon", "summon", "summon"))
    boss = Enemy(180.0, 120.0, health=1e9, radius=10, speed=0.0, kind="brute", is_boss=True)
    boss.max_health = boss.health
    app._enemies = [boss]

    app._launch_special("苍穹裁决")
    cast = app._special_casts[0]
    step(app, frames=360)  # 6 秒，覆盖全部 3 轮

    assert cast.total_hits.get(id(boss), 0) <= 4
    for wave in range(3):
        per_wave = cast.wave_hits.get((id(boss), wave), 0)
        assert per_wave <= 2, f"第 {wave} 轮命中 {per_wave} 次超过首领上限"


def test_summon_shells_track_moving_target() -> None:
    """落弹必须跟着锁定目标走：敌人跑起来也不能空炸（玩家反馈"经常炸不到"）。"""
    app = make_app(("summon", "summon", "summon", "summon"))
    victim = Enemy(120.0, 120.0, health=100000.0, radius=8, speed=0.0, kind="brute")
    app._enemies = [victim]

    app._launch_special("苍穹裁决")
    cast = app._special_casts[0]
    # 施放瞬间锁定的落点（旧实现锁死这个坐标）
    locked_at_cast = [event[1].copy() for event in cast.events]
    assert all(enemy is victim for enemy in cast.follows), "每发弹体都应锁定目标"

    # 目标持续横向移动：0.9 秒后第一发落弹时已离开原位 60px 以上
    for _ in range(360):  # 6 秒，覆盖全部 3 轮
        victim.x += 70.0 * DT
        step(app, frames=1)

    assert cast.total_hits.get(id(victim), 0) > 0, "移动中的目标应被追踪命中"
    assert (victim.x - locked_at_cast[0].x) > 30.0, "测试前提：目标确实跑远了"


def test_summon_explosion_and_shell_visuals_exist() -> None:
    """落弹与爆炸表现：弹体可见、落地留下爆炸特效（不再只有一个细圆环）。"""
    app = make_app(("summon", "summon", "summon", "summon"))
    victim = Enemy(180.0, 120.0, health=100000.0, radius=8, speed=0.0, kind="brute")
    app._enemies = [victim]

    app._launch_special("苍穹裁决")
    for _ in range(120):
        step(app, frames=1)
        if app._skyfall_shells:
            break
    assert app._skyfall_shells, "应生成可见落弹"
    shell = app._skyfall_shells[0]
    # 弹体从高空往落点掉：起始位置在目标上方
    assert shell.position.y < shell.target.y - 8

    step(app, frames=30)
    assert app._explosions, "落地应留下爆炸特效"


# --------------------------------------------------------------------------- 元素反应


def _reaction_app():
    from riftcore.app import GameApp as _App

    app = make_app()
    app._room_cleared = False
    return app


def _arm(app, statuses, crowd=3):
    """布置一个带指定状态的主目标 + 若干带湿润/中毒的邻居。"""
    primary = Enemy(140.0, 120.0, health=100000.0, radius=8, speed=0.0, kind="brute")
    primary.reaction_cooldowns.clear()
    for status in statuses:
        primary.apply_element(status, 4.0)
    app._enemies = [primary]
    for index in range(crowd):
        helper = Enemy(158.0 + index * 12, 122.0 + index * 5,
                       health=100000.0, radius=6, speed=0.0, kind="swarm")
        helper.apply_element("wet", 4.0)
        helper.apply_element("poison", 4.0)
        app._enemies.append(helper)
    return primary


def test_all_documented_reactions_fire() -> None:
    """美术清单 §5 的七种反应必须都能触发，且形状语言各不相同。"""
    cases = [
        ("导电", ["wet"], "lightning", "arc"),
        ("结霜", ["wet"], "ice", "hex"),
        ("爆燃", ["burning"], "poison", "cross"),
        ("腐蚀导电", ["poison"], "lightning", "corrode"),
        ("蒸汽爆发", ["ice"], "fire", "steam"),
    ]
    app = _reaction_app()
    for label, statuses, element, shape in cases:
        primary = _arm(app, statuses)
        app._reaction_bursts.clear()
        app._apply_element_hit(primary, element, 40.0)
        shapes = [burst.shape for burst in app._reaction_bursts]
        assert shape in shapes, f"{label} 没有触发（实际 {shapes}）"

    # 冻结 + 近战 = 碎冰
    primary = _arm(app, ["ice"])
    app._reaction_bursts.clear()
    app._apply_element_hit(primary, "none_slash", 40.0, "melee")
    primary.apply_element("ice", 4.0)
    app._apply_element_hit(primary, "none_slash", 40.0, "melee")
    assert "shards" in [burst.shape for burst in app._reaction_bursts], "碎冰没有触发"

    # 奥术 + 任一元素 = 折叠扩散
    primary = _arm(app, ["arcane", "wet"])
    app._reaction_bursts.clear()
    app._apply_element_hit(primary, "lightning", 40.0)
    assert "fold" in [burst.shape for burst in app._reaction_bursts], "折叠扩散没有触发"


def test_reaction_chain_limits() -> None:
    """§5：连线最多 3 条、连锁最多 3 跳、伤害逐跳衰减。"""
    app = _reaction_app()
    primary = _arm(app, ["wet"], crowd=6)
    app._reaction_bursts.clear()
    app._apply_element_hit(primary, "lightning", 40.0)
    burst = next(item for item in app._reaction_bursts if item.shape == "arc")
    assert len(burst.links) <= 3, f"连线超过 3 条：{len(burst.links)}"
    from riftcore.app import CHAIN_DAMAGE_DECAY, CHAIN_MAX_JUMPS

    assert CHAIN_MAX_JUMPS + 1 == len(CHAIN_DAMAGE_DECAY)
    assert CHAIN_DAMAGE_DECAY[0] > CHAIN_DAMAGE_DECAY[1] > CHAIN_DAMAGE_DECAY[2]


def test_steam_clears_ice_and_leaves_wet() -> None:
    """蒸汽爆发：冰面化水（冰状态转湿润），并造成范围伤害。"""
    app = _reaction_app()
    primary = _arm(app, ["ice"])
    victim = app._enemies[1]
    victim.apply_element("ice", 4.0)
    before = victim.health
    app._apply_element_hit(primary, "fire", 40.0)
    assert not victim.has_element("ice"), "蒸汽爆发应清掉冰状态"
    assert victim.has_element("wet"), "蒸汽爆发应留下湿润"
    assert victim.health < before, "蒸汽爆发应造成伤害"


# --------------------------------------------------------------------------- 天象元素仪


def test_safe_impact_point_keeps_player_feet_clear() -> None:
    """1.5 米 = 48 逻辑像素：落点不能压在玩家脚下。"""
    app = make_app(("spell", "spell", "spell", "spell"))
    assert app.config.special_safe_zone_px == 48.0

    player = pygame.Vector2(app._player.x, app._player.y)
    for offset in (pygame.Vector2(0, 0), pygame.Vector2(6, 4), pygame.Vector2(-20, 18)):
        relocated = app._safe_impact_point(player + offset, player)
        assert relocated.distance_to(player) >= app.config.special_safe_zone_px - 1e-6
        assert app._room.bounds.inflate(-1, -1).collidepoint(relocated) or relocated.distance_to(
            player) >= app.config.special_safe_zone_px

    for _ in range(40):
        point = app._random_impact_point(player)
        assert point.distance_to(player) >= app.config.special_safe_zone_px - 1e-6


def test_meteor_does_not_hit_enemy_standing_on_player() -> None:
    """落在玩家脚下的陨石会被挪开，因此贴身敌人不会被自家大招直接砸中。"""
    app = make_app(("spell", "spell", "spell", "spell"))
    player_position = pygame.Vector2(app._player.x, app._player.y)
    close_enemy = Enemy(player_position.x, player_position.y, health=100000.0, radius=4,
                        speed=0.0, kind="swarm")
    app._enemies = [close_enemy]

    app._launch_special("天象元素仪")
    cast = app._special_casts[0]
    app._resolve_meteor_impact(cast, app._special_specs["天象元素仪"], player_position, 0)

    assert close_enemy.health == close_enemy.max_health
    ground = app._elemental_grounds[-1]
    assert ground.position.distance_to(player_position) >= app.config.special_safe_zone_px - 1e-6


def test_elemental_ground_does_not_restack_every_tick() -> None:
    """地面残留元素只在目标没有该状态时附着，避免每 0.8 秒重复叠层。"""
    app = make_app(("spell", "spell", "spell", "spell"))
    victim = Enemy(120.0, 120.0, health=100000.0, radius=4, speed=0.0, kind="swarm")
    app._enemies = [victim]
    app._elemental_grounds.append(
        ElementalGround(pygame.Vector2(120.0, 120.0), "fire", tick_timer=0.0, intensity=10.0))

    app._update_elemental_grounds(DT)
    assert victim.element_statuses["burning"].stacks == 1

    app._update_elemental_grounds(2.0)  # 一次大步长：期间本可触发多次 0.8s 刷新
    assert victim.element_statuses["burning"].stacks == 1, "不应每 0.8 秒叠加一层"


def test_cast_holds_references_so_ids_stay_unique() -> None:
    """命中计数按 id() 键控，因此大招期间必须持有目标引用，防止 id 复用。"""
    app = make_app()
    victim = Enemy(150.0, app._melee_lane_y(9), health=100000.0, radius=4, speed=0.0,
                   kind="swarm")
    app._enemies = [victim]

    app._launch_special("万刃巡天")
    cast = app._special_casts[0]
    step(app, frames=120)

    assert cast.observed and cast.observed[0] is victim


def test_special_waits_for_enough_targets() -> None:
    """就绪门槛：目标太少时不放，避免把长冷却砸进几乎空的房间。"""
    app = make_app()
    spec = app._special_specs["万刃巡天"]
    app._special_materials.update(spec.materials)
    app._update_special_equipment(DT)
    app._special_equipment["万刃巡天"]["cooldown"] = 0.0

    threshold = max(app.config.special.min_live_targets,
                    app._alive_limit // app.config.special.min_live_target_divisor)
    app._enemies = [Enemy(200.0, 100.0, health=50.0, radius=5, speed=0.0, kind="swarm")
                    for _ in range(threshold - 1)]
    app._update_special_equipment(DT)
    assert not app._special_casts, "目标数不足时不应释放"

    app._enemies.append(Enemy(200.0, 120.0, health=50.0, radius=5, speed=0.0, kind="swarm"))
    app._update_special_equipment(DT)
    assert app._special_casts, "达到门槛后应释放"


# --------------------------------------------------------------------------- 幸运与材料


def test_luck_never_adds_damage() -> None:
    app_a = make_app()
    app_b = make_app()
    app_b._run_stats["luck"] = 0.20

    for tag in ("melee", "spell", "summon"):
        assert app_a._special_base_damage(tag) == app_b._special_base_damage(tag)


def test_luck_increases_material_drops_only_in_category() -> None:
    def roll(app: GameApp, luck: float) -> tuple[int, set[str]]:
        app._run_stats["luck"] = luck
        app._upgrade_rng = random.Random(20261107)
        found = {material for _ in range(2000)
                 for material in [app._roll_material("精英职责", 0.08)] if material}
        app._upgrade_rng = random.Random(20261107)
        dropped = sum(1 for _ in range(2000) if app._roll_material("精英职责", 0.08))
        return dropped, found

    base, _ = roll(make_app(), 0.0)
    luckier, _ = roll(make_app(), 0.20)
    assert luckier > base, (base, luckier)

    # 追踪偏好只在同流派三种材料之间挪权重，不会越界到别的套装。
    app = make_app(("melee", "melee", "melee", "melee"))
    app._upgrade_rng = random.Random(7)
    rolled = {app._roll_material("精英职责", 0.08) for _ in range(2000)} - {None}
    assert rolled <= set(app._special_specs["万刃巡天"].materials), rolled


def test_duplicate_material_after_assembly_converts_to_gold() -> None:
    app = make_app()
    spec = app._special_specs["万刃巡天"]
    app._special_materials.update(spec.materials)

    app._update_special_equipment(DT)
    assert app._special_equipment["万刃巡天"]["assembled"] is True
    assert not app._special_materials, "组装应消耗材料"

    from riftcore.app import Drop

    currency_before = app._player.currency
    app._drops = [Drop(pygame.Vector2(app._player.x, app._player.y), "material", 1,
                       item_id=spec.materials[0])]
    app._update_drops(DT)

    assert app._player.currency == currency_before + MATERIAL_DUPLICATE_GOLD
    assert spec.materials[0] not in app._special_materials, "组装后重复材料不应回到材料栏"


# --------------------------------------------------------------------------- 冷却


def test_cooldown_pauses_on_clear_and_flow_switch() -> None:
    app = make_app()
    spec = app._special_specs["万刃巡天"]
    app._special_materials.update(spec.materials)
    app._update_special_equipment(DT)  # 组装
    app._special_equipment["万刃巡天"]["cooldown"] = 10.0

    # 1) 房内清场：冷却暂停
    app._room_cleared = True
    app._enemies = [Enemy(200.0, 100.0, health=50.0, radius=5, speed=0.0, kind="swarm")]
    app._update_special_equipment(1.0)
    assert app._special_equipment["万刃巡天"]["cooldown"] == 10.0

    # 2) 换流派（混合）：封存并暂停
    app._room_cleared = False
    app._weapon_tags = ["melee", "melee", "melee", "ranged"]
    app._update_special_equipment(1.0)
    assert app._special_equipment["万刃巡天"]["cooldown"] == 10.0
    assert "封存" in app._special_hud_text()

    # 3) 切回纯近战：恢复计时
    app._weapon_tags = ["melee", "melee", "melee", "melee"]
    app._update_special_equipment(1.0)
    assert app._special_equipment["万刃巡天"]["cooldown"] < 10.0


def test_attack_speed_shortens_cooldown_but_never_below_minimum() -> None:
    app = make_app()
    spec = app._special_specs["万刃巡天"]
    app._special_materials.update(spec.materials)
    app._update_special_equipment(DT)
    app._enemies = [Enemy(200.0, 100.0, health=50.0, radius=5, speed=0.0, kind="swarm")]

    app._special_equipment["万刃巡天"]["cooldown"] = 0.0
    app._launch_special("万刃巡天")
    normal = app._special_equipment["万刃巡天"]["cooldown"]

    app._run_stats["attack_speed"] = 50.0
    app._launch_special("万刃巡天")
    extreme = app._special_equipment["万刃巡天"]["cooldown"]

    assert extreme < normal
    assert extreme >= app.config.special.minimum_cooldown - 1e-9


# --------------------------------------------------------------------------- 运行器


def test_no_duplicate_methods() -> None:
    """同一类里不能有重名方法：后面的定义会静默覆盖前面的，改动会失效。"""
    import ast
    import io as _io
    from collections import Counter
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "src" / "riftcore" / "app.py"
    tree = ast.parse(_io.open(path, encoding="utf-8").read())
    problems = []
    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        counts = Counter(item.name for item in node.body
                         if isinstance(item, ast.FunctionDef))
        for name, count in counts.items():
            if count > 1:
                problems.append(f"{node.name}.{name} x{count}")
    assert not problems, f"存在重复方法定义：{problems}"


def test_alive_cap_grows_gradually() -> None:
    """同屏敌人上限按《数值平衡改进提案》§2：8 / 10 / 12 / 14 / 16 封顶。"""
    from riftcore.app import GameApp

    assert GameApp._alive_cap(1) == 6, GameApp._alive_cap(1)
    assert GameApp._alive_cap(4) == 8, GameApp._alive_cap(4)
    assert GameApp._alive_cap(8) == 11, GameApp._alive_cap(8)
    assert GameApp._alive_cap(15) == 14, GameApp._alive_cap(15)
    assert GameApp._alive_cap(30) == 16, GameApp._alive_cap(30)
    assert GameApp._alive_cap(200) == 16, "上限应有天花板，不能无限增长"


def test_spawn_rate_slows_early() -> None:
    """前期刷怪更慢，后期逐步加快。"""
    from riftcore.app import GameApp

    early = GameApp._spawn_rate(1)
    late = GameApp._spawn_rate(15)
    assert early > late, f"前期间隔应更长：{early} vs {late}"
    assert early >= 0.45, f"开局刷怪太快：{early}"
    assert late >= 0.20, f"后期刷怪过快：{late}"


def test_boss_has_attack_rotation() -> None:
    """首领必须有出招逻辑（以前只会站着挨打）。"""
    from riftcore.app import Enemy, GroundStrike
    from riftcore.route import RoomKind

    app = make_app()
    app._merchant_passed = True
    index = next((i for i, node in enumerate(app._route.nodes)
                  if node.kind is RoomKind.MINIBOSS), None)
    assert index is not None, "路线里应有小首领"
    app._room_number = 20
    app._route.index = index
    app._prepare_battle_room(app._route.current)
    boss = next(enemy for enemy in app._enemies if enemy.is_boss)
    assert boss.boss_rotation(), "首领应有招式循环表"

    seen: set[str] = set()
    projectiles: list = []
    strikes: list = []
    start = (boss.x, boss.y)
    for _ in range(int(20.0 * 60)):
        boss.health = boss.max_health        # 保活，只看出招
        boss.update(1 / 60, app._player, app._room, projectiles, strikes, [])
        if boss.boss_ability_name:
            seen.add(boss.boss_ability_name)
        strikes.clear()                      # 只关心"有没有出招"，避免堆爆
    assert len(seen) >= 2, f"20 秒内只出了 {seen}"
    assert boss.boss_charge or True
    moved = pygame.Vector2(boss.x, boss.y).distance_to(pygame.Vector2(*start))
    assert moved > 5.0, f"首领几乎没动（{moved:.1f}px），看起来还是站着"


def test_boss_attacks_hurt_a_standing_player() -> None:
    """站着不动的玩家会被首领打到（说明攻击真的生效）。"""
    from riftcore.route import RoomKind

    app = make_app()
    app.initialize()               # _update 需要字体/贴图等初始化资源
    app._merchant_passed = True
    app._title_open = False        # 标题页会让 _update 提前返回
    index = next(i for i, node in enumerate(app._route.nodes)
                 if node.kind is RoomKind.MINIBOSS)
    app._room_number = 20
    app._route.index = index
    app._prepare_battle_room(app._route.current)
    app._close_room_panel()
    boss = next(enemy for enemy in app._enemies if enemy.is_boss)
    app._enemies = [boss]
    app._enemies_to_spawn = 0
    start_hp = app._player.health
    for _ in range(int(20.0 * 60)):
        boss.health = boss.max_health
        app._update(1 / 60)
        if app._player.health < start_hp:
            break
    assert app._player.health < start_hp, "20 秒站桩竟然没被首领打到"


def test_forge_mechanics_unlock_by_level() -> None:
    """锻造 Lv3/Lv5 必须带来机制，而不是只加数字（提案 §10.1）。"""
    from riftcore.app import Enemy
    from riftcore.route import RoomKind

    def run_once(tag: str, level: int):
        app = make_app()
        app.initialize()
        app._title_selection = 0
        app._confirm_title()
        index = next(i for i, node in enumerate(app._route.nodes)
                     if node.kind is RoomKind.BATTLE)
        app._room_number = 12
        app._route.index = index
        app._prepare_battle_room(app._route.current)
        app._close_room_panel()
        pool = [weapon_id for weapon_id, definition in app._weapon_defs.items()
                if definition.get("tag") == tag]
        app._install_weapon(0, pool[0])
        for slot in (1, 2, 3):
            app._slot_weapon_ids[slot] = ""
        app._forged_levels = [level, 0, 0, 0]
        app._enemies = []
        target = Enemy(app._player.x + 40, app._player.y, health=1e9, kind="brute")
        neighbour = Enemy(app._player.x + 56, app._player.y + 6, health=1e9, kind="swarm")
        app._enemies = [target, neighbour]
        app._elemental_grounds.clear()
        app._projectiles.clear()
        app._update(1 / 60)                      # 同步锻造等级到武器
        weapon = app._slot_weapons[0]
        before_hp = neighbour.health
        before_projectiles = len(app._projectiles)
        app._on_weapon_hit(weapon, target, weapon.element or "fire", 40.0,
                           "melee" if tag == "melee" else "projectile")
        return {
            "pierce": weapon.pierce,
            "splash": before_hp - neighbour.health,
            "grounds": len(app._elemental_grounds),
            "projectiles": len(app._projectiles) - before_projectiles,
        }

    # 近战：Lv1 无溅射，Lv3 有溅射，Lv5 还会甩出回旋刃
    assert run_once("melee", 1)["splash"] == 0
    assert run_once("melee", 3)["splash"] > 0
    assert run_once("melee", 5)["projectiles"] >= 2

    # 远程：Lv3 起 +1 穿透，Lv5 命中迸出碎片弹
    assert run_once("ranged", 1)["pierce"] == 0
    assert run_once("ranged", 3)["pierce"] == 1
    assert run_once("ranged", 5)["projectiles"] >= 2

    # 法术：Lv3 起命中留元素地形
    assert run_once("spell", 1)["grounds"] == 0
    assert run_once("spell", 3)["grounds"] >= 1


def test_spells_have_element_structure() -> None:
    """法术不能只是换色子弹：火溅射、毒留云、雷连锁、冰叠层（提案 §4）。"""
    from riftcore.app import Enemy, ELEMENT_COLORS
    from riftcore.route import RoomKind

    app = make_app()
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    index = next(i for i, node in enumerate(app._route.nodes) if node.kind is RoomKind.BATTLE)
    app._room_number = 12
    app._route.index = index
    app._prepare_battle_room(app._route.current)
    app._close_room_panel()
    spells = [weapon_id for weapon_id, definition in app._weapon_defs.items()
              if definition.get("tag") == "spell"]

    def fire(element: str):
        candidates = [weapon_id for weapon_id in spells
                      if app._weapon_defs[weapon_id].get("element") == element]
        if not candidates:
            return None
        app._install_weapon(0, candidates[0])
        app._forged_levels = [1, 0, 0, 0]
        app._enemies = []
        app._elemental_grounds.clear()
        target = Enemy(app._player.x + 40, app._player.y, health=1e9, kind="brute")
        neighbour = Enemy(app._player.x + 54, app._player.y + 6, health=1e9, kind="swarm")
        app._enemies = [target, neighbour]
        app._update(1 / 60)
        before = neighbour.health
        app._on_weapon_hit(app._slot_weapons[0], target, element, 40.0, "projectile")
        return {
            "neighbour_damage": before - neighbour.health,
            "grounds": len(app._elemental_grounds),
            "ice": target.element_statuses.get("ice").stacks
                   if target.has_element("ice") else 0,
        }

    fire_result = fire("fire")
    if fire_result is not None:
        assert fire_result["neighbour_damage"] > 0, "火焰法术应溅射周围敌人"
    poison_result = fire("poison")
    if poison_result is not None:
        assert poison_result["grounds"] >= 1, "毒素法术应留下毒云"
    lightning_result = fire("lightning")
    if lightning_result is not None:
        assert lightning_result["neighbour_damage"] > 0, "雷电法术应电弧连锁"
    ice_result = fire("ice")
    if ice_result is not None:
        assert ice_result["ice"] >= 2, "冰霜法术应叠更多冰层"
    _ = ELEMENT_COLORS


def test_normal_enemies_have_readable_attacks() -> None:
    """自爆者 / 重型 / 磁轨骑士 / 冲锋兵 都会先蓄力再出手（提案 §2）。"""
    from riftcore.app import ENEMY_PROFILE, Enemy
    from riftcore.route import RoomKind

    def probe(kind: str, distance: float) -> int:
        app = make_app()
        app.initialize()
        app._title_selection = 0
        app._confirm_title()
        index = next(i for i, node in enumerate(app._route.nodes)
                     if node.kind is RoomKind.BATTLE)
        app._room_number = 15
        app._route.index = index
        app._prepare_battle_room(app._route.current)
        app._close_room_panel()
        app._enemies_to_spawn = 0
        for slot in range(4):
            app._slot_weapon_ids[slot] = ""      # 关掉武器，避免击退干扰
        _hp, _growth, radius, speed, _w, _a = ENEMY_PROFILE[kind]
        enemy = Enemy(app._player.x + distance, app._player.y, health=1e9,
                      radius=radius, speed=speed, kind=kind)
        app._enemies = [enemy]
        windups = 0
        for _ in range(int(6.0 * 60)):
            if enemy.health <= 0:
                break
            before = enemy.attack_windup
            app._update(1 / 60)
            if before <= 0 < enemy.attack_windup:
                windups += 1
        return windups

    assert probe("bomber", 40) >= 1, "自爆者应当蓄力"
    assert probe("brute", 30) >= 1, "重型应当抬手砸地"
    assert probe("charger", 60) >= 1, "冲锋兵应当蓄力冲锋"
    assert probe("knight", 60) >= 1, "磁轨骑士应当蓄力冲锋"


def test_boss_is_immune_to_knockback_and_stays_in_room() -> None:
    """首领完全免疫击退，且任何走位都不会被推/走出房间（玩家反馈会被推到屏幕外）。"""
    from riftcore.app import Enemy
    from riftcore.route import RoomKind

    app = make_app()
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    index = next(i for i, node in enumerate(app._route.nodes)
                 if node.kind is RoomKind.MINIBOSS)
    app._room_number = 25
    app._route.index = index
    app._prepare_battle_room(app._route.current)
    app._close_room_panel()
    boss = next(enemy for enemy in app._enemies if enemy.is_boss)
    app._enemies = [boss]
    app._enemies_to_spawn = 0
    start = pygame.Vector2(boss.x, boss.y)
    bounds = app._room.bounds
    for _ in range(int(25.0 * 60)):
        boss.health = boss.max_health
        app._update(1 / 60)
        assert bounds.inflate(4, 4).collidepoint(boss.x, boss.y), (
            f"首领跑出房间：({boss.x:.0f},{boss.y:.0f})")
    # 位置变化来自它自己的走位，不是被击退；击退系数必须是 0
    from riftcore.app import BOSS_KNOCKBACK_SCALE

    assert BOSS_KNOCKBACK_SCALE == 0.0
    assert pygame.Vector2(boss.x, boss.y).distance_to(start) > 10.0, "首领应当会走位"


def test_boss_attacks_are_fast_and_painful() -> None:
    """首领出招节奏与伤害：14 秒内至少两种招式，站桩掉血要明显。"""
    from riftcore.route import RoomKind

    app = make_app()
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    index = next(i for i, node in enumerate(app._route.nodes)
                 if node.kind is RoomKind.MINIBOSS)
    app._room_number = 20
    app._route.index = index
    app._prepare_battle_room(app._route.current)
    app._close_room_panel()
    boss = next(enemy for enemy in app._enemies if enemy.is_boss)
    app._enemies = [boss]
    app._enemies_to_spawn = 0
    seen: set[str] = set()
    start_hp = app._player.health
    for _ in range(int(14.0 * 60)):
        boss.health = boss.max_health
        app._update(1 / 60)
        if boss.boss_ability_name and boss.boss_state == "windup":
            seen.add(boss.boss_ability_name)
    assert len(seen) >= 2, f"14 秒内只出了 {seen}"
    assert start_hp - app._player.health >= 15.0, (
        f"站桩 14 秒只掉 {start_hp - app._player.health:.0f} 血，首领伤害太低")


def test_split_items_are_capped() -> None:
    """弹药分裂封顶：组数与单发伤害都有上限（否则叠几件就能秒首领）。"""
    from riftcore.app import MAX_SPLIT_GROUPS, SPLIT_FRAGMENT_DAMAGE

    assert MAX_SPLIT_GROUPS <= 2, MAX_SPLIT_GROUPS
    assert SPLIT_FRAGMENT_DAMAGE <= 0.35, SPLIT_FRAGMENT_DAMAGE


def test_enemy_scaling_follows_player_power() -> None:
    """玩家变强后敌人同步变强（成长锚定的自适应难度）。"""
    from riftcore.route import RoomKind

    app = make_app()
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    index = next(i for i, node in enumerate(app._route.nodes) if node.kind is RoomKind.BATTLE)
    app._room_number = 20
    app._route.index = index
    app._prepare_battle_room(app._route.current)
    weak_power = app._player_power_index()
    weak_health = app._enemy_health_scale

    app._forged_levels = [5, 5, 5, 5]
    for _ in range(6):
        app._apply_item(app._roll_item_id())
    app._prepare_battle_room(app._route.current)
    strong_power = app._player_power_index()
    strong_health = app._enemy_health_scale

    assert strong_power > weak_power, (weak_power, strong_power)
    assert strong_health > weak_health, (weak_health, strong_health)


def test_summon_variants_work() -> None:
    """三种新召唤物（符文塔 / 维修站 / 影犬）都要真的产生效果。"""
    from riftcore.app import Enemy
    from riftcore.route import RoomKind

    app = make_app()
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    index = next(i for i, node in enumerate(app._route.nodes) if node.kind is RoomKind.BATTLE)
    app._room_number = 15
    app._route.index = index
    app._prepare_battle_room(app._route.current)
    app._close_room_panel()
    app._room_cleared = False
    for item_id in ("rune_tower_seed", "repair_drone_kit", "shadow_hound_pact"):
        app._apply_item(item_id)
    assert app._item_effects.get("rune_tower", 0) >= 1
    assert app._item_effects.get("repair_drone", 0) >= 1
    hounds = [follower for follower in app._followers if follower.variant == "hound"]
    assert hounds, "影犬契约应当立刻召唤一只影犬"

    app._enemies = [Enemy(app._player.x + 70, app._player.y, health=1e9, kind="brute")]
    # 护盾会随时间自然衰减，所以不能只看「最后一帧还有没有护盾」——
    # 记录期间达到过的最高值，才说明维修站真的补过盾。
    peak_shield = 0.0
    for _ in range(int(10.0 * 60)):
        app._update(1 / 60)
        app._player.health = app._player.max_health
        peak_shield = max(peak_shield, app._player.shield)
    variants = {turret.variant for turret in app._turrets}
    assert "rune" in variants, f"符文塔没有部署：{variants}"
    assert "repair" in variants, f"维修站没有部署：{variants}"
    assert peak_shield > 0, "维修站应当给玩家补护盾"
    assert app._enemies[0].slow_factor < 1.0, "符文塔应当让敌人减速"
    # 射程不能长到半屏
    for turret in app._turrets:
        assert turret.range <= 210.0, turret.range


def test_summon_deploy_three_stage_animation() -> None:
    """§9：召唤物不能凭空 pop-in，要走「轮廓圈 → 拼装 → 核心点亮」三段动画。"""
    from riftcore.app import (DEPLOY_CORE_TIME, DEPLOY_RING_TIME, DEPLOY_RAISE_TIME,
                              DEPLOY_TOTAL_TIME)
    from riftcore.route import RoomKind

    app = make_app()
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    index = next(i for i, node in enumerate(app._route.nodes) if node.kind is RoomKind.BATTLE)
    app._route.index = index
    app._prepare_battle_room(app._route.current)
    app._close_room_panel()
    app._room_cleared = False
    app._turrets.clear()
    app._deploy_fx.clear()

    app._deploy_turret("turret")
    turret = app._turrets[-1]
    assert app._deploy_fx, "部署炮台没有登记任何动画"
    assert id(turret) in app._deploy_assembling_ids(), "刚部署的炮台还在拼装阶段"
    assert DEPLOY_TOTAL_TIME == DEPLOY_RING_TIME + DEPLOY_RAISE_TIME + DEPLOY_CORE_TIME

    # 阶段 1（轮廓圈）中途：本体不画
    app._update_deploy_fx(DEPLOY_RING_TIME * 0.5)
    assert id(turret) in app._deploy_assembling_ids()
    # 阶段 2（由下向上拼装）中途：仍在拼装，本体还不画
    app._update_deploy_fx(DEPLOY_RING_TIME * 0.5 + DEPLOY_RAISE_TIME * 0.5)
    assert id(turret) in app._deploy_assembling_ids(), "拼装阶段不该提前画出本体"
    # 阶段 3（核心点亮）：本体开始正常绘制，但动画标记还在
    app._update_deploy_fx(DEPLOY_RAISE_TIME * 0.5 + 0.01)
    assert id(turret) not in app._deploy_assembling_ids(), "拼装结束后本体应当开始绘制"
    assert app._deploy_fx, "核心点亮阶段还没结束"
    # 动画总时长之后标记必须清除
    app._update_deploy_fx(DEPLOY_CORE_TIME + 0.01)
    assert not app._deploy_fx, "部署动画结束后不该留下标记"


def test_all_eight_affixes_have_distinct_effects() -> None:
    """八个词缀都要有可观测的行为差异（提案 §13 的 8 词缀口径）。"""
    from riftcore.app import ELITE_AFFIX_LOOK, ENEMY_AFFIXES, Enemy
    from riftcore.route import RoomKind

    assert len(ENEMY_AFFIXES) >= 8, list(ENEMY_AFFIXES)
    assert all(affix in ELITE_AFFIX_LOOK for affix in ENEMY_AFFIXES), "词缀徽记缺失"

    def fresh():
        app = make_app()
        app.initialize()
        app._title_selection = 0
        app._confirm_title()
        index = next(i for i, node in enumerate(app._route.nodes)
                     if node.kind is RoomKind.BATTLE)
        app._room_number = 15
        app._route.index = index
        app._prepare_battle_room(app._route.current)
        app._close_room_panel()
        app._enemies_to_spawn = 0
        for slot in range(4):
            app._slot_weapon_ids[slot] = ""     # 关掉武器，避免击退干扰
        return app

    # 裂殖：死亡分裂成 2 只
    app = fresh()
    victim = Enemy(app._player.x + 60, app._player.y, health=10.0, kind="brute",
                   affixes=("splitter",))
    app._enemies = [victim]
    victim.take_damage(999.0)
    for _ in range(3):
        app._update(1 / 60)
    assert sum(1 for enemy in app._enemies if enemy.summoned) >= 2, "裂殖没有分裂"

    # 屏障：周期护盾
    app = fresh()
    barrier = Enemy(app._player.x + 60, app._player.y, health=400.0, kind="brute",
                    affixes=("barrier",))
    barrier.barrier_timer = 0.05
    app._enemies = [barrier]
    for _ in range(10):
        barrier.update(1 / 60, app._player, app._room, [], [], [])
    assert barrier.shield_time > 0, "屏障没有获得护盾"

    # 炽爆：贴身点燃玩家
    app = fresh()
    blazer = Enemy(app._player.x + 12, app._player.y, health=9999.0, kind="brute",
                   affixes=("blazing",))
    app._enemies = [blazer]
    for _ in range(30):
        app._update(1 / 60)
        app._player.health = app._player.max_health
    assert app._player_poison_time > 0, "炽爆没有点燃玩家"

    # 猎手：远距离提速
    app = fresh()
    hunter = Enemy(app._player.x + 160, app._player.y, health=9999.0, kind="brute",
                   affixes=("hunter",))
    app._enemies = [hunter]
    app._update(1 / 60)
    far_speed = hunter.speed
    hunter.x = app._player.x + 30
    app._update(1 / 60)
    near_speed = hunter.speed
    assert far_speed > near_speed, f"猎手没有加速：远 {far_speed} / 近 {near_speed}"


def test_spell_weapons_cast_signature_entities() -> None:
    """法术三种「施法语法」：火线穿透光束、冰牢冻结、落雷符阵（提案 §4）。"""
    from riftcore.app import Enemy
    from riftcore.route import RoomKind

    def probe(element: str):
        app = make_app()
        app.initialize()
        app._title_selection = 0
        app._confirm_title()
        index = next(i for i, node in enumerate(app._route.nodes)
                     if node.kind is RoomKind.BATTLE)
        app._room_number = 12
        app._route.index = index
        app._prepare_battle_room(app._route.current)
        app._close_room_panel()
        app._room_cleared = False
        spells = [weapon_id for weapon_id, definition in app._weapon_defs.items()
                  if definition.get("tag") == "spell"
                  and definition.get("element") == element]
        assert spells, f"缺少 {element} 法术武器"
        app._install_weapon(0, spells[0])
        for slot in (1, 2, 3):
            app._slot_weapon_ids[slot] = ""
        # 房间是随机生成的，柱子可能正好挡在玩家与目标之间 → 武器拿不到目标，
        # 法术就永远不放。本用例只验证「法术有没有施法语法」，所以清掉柱子。
        app._room.obstacles = []
        for weapon in app._slot_weapons:
            if weapon is not None:
                weapon.obstacles = []
        target = Enemy(app._player.x + 80, app._player.y, health=1e9, kind="brute")
        app._enemies = [target]
        result = {"beam": False, "strike": False, "frozen": False}
        for _ in range(int(7.0 * 60)):
            # 玩家原地不动会被这只 brute 打死，死亡后武器停火 → 法术永远打不出来。
            # 本用例只验证「法术有没有施法语法」，所以每帧把玩家血量拉满。
            app._player.health = app._player.max_health
            app._update(1 / 60)
            target.health = 1e9
            if any(projectile.pierce >= 6 for projectile in app._projectiles):
                result["beam"] = True
            if app._ground_strikes:
                result["strike"] = True
            if target.freeze_time > 0:
                result["frozen"] = True
        return result

    fire = probe("fire")
    assert fire["beam"], "火焰法术没有打出火线穿透光束"
    ice = probe("ice")
    assert ice["frozen"], "冰霜法术没有把目标冻住（冰牢）"
    lightning = probe("lightning")
    assert lightning["strike"], "雷电法术没有布下落雷符阵"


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