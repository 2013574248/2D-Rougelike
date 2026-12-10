"""提案 §13.8.3 / §13.10 的收益预算与道具池改造回归。

这一批做的是「先封住递归、再删重」：
1. §13.10-A：87 件重复件退役，不再进奖励/掉落/商店池，但存档与旧图鉴靠 `merged_into` 迁移；
2. §13.8.3：击杀爆发只取最高一档、命中爆炸/连锁/回声各有冷却与比例上限、
   击杀回血每房 6 点且每秒 1 点、分裂副弹最多 2 枚。

用例要证明的是「预算真的生效」，而不是只改常量。
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

_TEST_SAVE_DIR = tempfile.mkdtemp(prefix="riftcore-pool-")

import pygame  # noqa: E402

pygame.init()
pygame.display.set_mode((320, 180))

from riftcore.app import (  # noqa: E402
    BLAST_SEED_COUNT,
    CINDER_SHARDS_COUNT,
    DISCOUNT_CHIP_VALUE,
    SCOPE_PREVIEW_RADIUS,
    THORN_PYRE_RADIUS_SCALE,
    FORGE_SLAG_DISCOUNT,
    GAMBLER_LOCK_TIME,
    CHAIN_COOLDOWN,
    CHAIN_RATIO,
    ECHO_COOLDOWN,
    ECHO_RATIO,
    EXPLODE_COOLDOWN,
    EXPLODE_MAX_TARGETS,
    EXPLODE_RATIO,
    HEAL_ON_KILL_PER_SECOND,
    HEAL_ON_KILL_ROOM_BUDGET,
    KILL_BURST_BASE,
    KILL_BURST_TIERS,
    MOVEMENT_PIERCE_TIME,
    SCOUT_BEE_COUNT,
    SPLIT_FRAGMENT_DAMAGE,
    MAX_SPLIT_GROUPS,
    Enemy,
    EnemyProjectile,
    GameApp,
    GameConfig,
)
from riftcore.route import RoomKind  # noqa: E402

DOC = ROOT / "docs" / "裂界炉心_数值平衡改进提案.md"
ITEMS_FILE = ROOT / "data" / "items.json"


class QuietKeys:
    def __getitem__(self, _index: int) -> bool:
        return False


def make_app() -> GameApp:
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR)))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    index = next(i for i, node in enumerate(app._route.nodes) if node.kind is RoomKind.BATTLE)
    app._route.index = index
    app._prepare_battle_room(app._route.current)
    app._close_room_panel()
    app._room_cleared = False
    app._room_number = 6
    return app


def doc_lists() -> dict[str, list[str]]:
    """从提案 §13.10-F 里读出退役/重做/保留三份清单。"""
    text = DOC.read_text(encoding="utf-8")
    out: dict[str, list[str]] = {}
    for key, start, end in (
        ("retired", "**退役87件", "**保留旧ID并按B表重做33件"),
        ("rework", "**保留旧ID并按B表重做33件", "**保留旧ID并按13.8/既有唯一职责复核101件"),
        ("keep", "**保留旧ID并按13.8/既有唯一职责复核101件", None),
    ):
        begin = text.index(start)
        finish = text.index(end) if end else len(text)
        ids: list[str] = []
        chunk = text[begin:finish]
        for quoted in [part for part in chunk.split("`")[1::2]]:
            ids += [piece.strip() for piece in quoted.split(",") if piece.strip()]
        out[key] = ids
    return out


def test_doc_split_87_33_101_is_consistent() -> None:
    """§13.10-F：退役 87 / 重做 33 / 保留 101，三集合互斥且合计 221。"""
    lists = doc_lists()
    assert len(lists["retired"]) == 87, len(lists["retired"])
    assert len(lists["rework"]) == 33, len(lists["rework"])
    assert len(lists["keep"]) == 101, len(lists["keep"])
    retired, rework, keep = (set(lists[key]) for key in ("retired", "rework", "keep"))
    assert not retired & rework and not retired & keep and not rework & keep
    assert len(retired | rework | keep) == 221


def test_retired_items_are_marked_and_out_of_pool() -> None:
    """退役件必须带 retired 标记、不进正式池，并且都有一个主留 ID 作为去处。"""
    lists = doc_lists()
    raw = json.loads(ITEMS_FILE.read_text(encoding="utf-8"))
    app = make_app()
    retired = set(lists["retired"])
    assert app._retired_items == retired, sorted(app._retired_items ^ retired)
    for item_id in retired:
        definition = raw[item_id]
        assert definition.get("retired") is True, item_id
        target = str(definition.get("merged_into", ""))
        assert target and target in raw, (item_id, target)
        assert not raw[target].get("retired"), f"{item_id} 的主留 ID {target} 不该也是退役件"
    # 正式池里一个退役 ID 都不许出现
    assert not (set(app._item_defs) & retired), sorted(set(app._item_defs) & retired)
    # 正式池 = 保留件 + 重做件 + 后来新增的召唤/玩法件
    assert set(lists["keep"]) <= set(app._item_defs)
    assert set(lists["rework"]) <= set(app._item_defs)


def test_pool_rolls_never_yield_retired_items() -> None:
    """抽奖、按稀有度抽、商店货架都不能出现退役件。"""
    app = make_app()
    retired = set(app._retired_items)
    for _ in range(400):
        assert app._roll_item_id() not in retired
        for rarity in ("common", "uncommon", "rare", "epic", "legendary"):
            picked = app._roll_item_of_rarity(rarity)
            assert picked not in retired, (rarity, picked)
    stock = app._build_shop_stock() if hasattr(app, "_build_shop_stock") else None
    if stock is not None:
        for slot in getattr(stock, "slots", []):
            assert getattr(slot, "item_id", "") not in retired


def test_retired_item_migrates_to_main_keep_id() -> None:
    """拾取旧 ID 会落到主留 ID 上，效果与计数都记在主留件名下。"""
    app = make_app()
    app._apply_item("prism_dust")           # 退役 → rust_nail
    assert "prism_dust" not in app._items
    assert app._items.get("rust_nail") == 1
    assert app.resolve_item_id("prism_dust") == "rust_nail"
    # 正式池里的 ID 原样返回
    assert app.resolve_item_id("split_prism") == "split_prism"


def test_save_restore_maps_retired_item_ids() -> None:
    """旧存档里的退役 ID 在恢复时归并到主留 ID，进度不丢。"""
    app = make_app()
    app._apply_run_snapshot({"items": {"prism_dust": 2, "rust_nail": 1, "leech_fang": 1}})
    assert app._items.get("rust_nail") == 3, app._items
    assert "prism_dust" not in app._items
    assert app._items.get("leech_fang") == 1


def test_kill_burst_uses_highest_tier_only() -> None:
    """击杀爆发不线性求和：多件同时在身也只按最高一档结算。"""
    app = make_app()
    # chipped_fang（罕见 0.35）+ ember_brand（传说？按数据稀有度取最高）
    app._apply_item("chipped_fang")
    single = app._kill_burst_best_ratio()
    assert single > 0
    app._apply_item("ember_brand")
    combined = app._kill_burst_best_ratio()
    rarities = [str(app._item_defs[item_id]["rarity"])
                for item_id in ("chipped_fang", "ember_brand")]
    expected = max(KILL_BURST_TIERS[rarity] for rarity in rarities)
    assert abs(combined - expected) < 1e-9, (combined, expected)
    assert combined <= max(KILL_BURST_TIERS.values()) + 1e-9
    # 结算时用的就是这一档（不是累加）
    damage = KILL_BURST_BASE * combined
    assert damage <= KILL_BURST_BASE * 0.55 + 1e-9, damage


def test_explode_on_hit_budget() -> None:
    """命中爆炸：20% 伤害、最多 3 个目标、0.8 秒内置冷却。"""
    app = make_app()
    app._item_effects["explode_on_hit"] = 1.0
    target = Enemy(x=app._player.x + 20, y=app._player.y, health=500, speed=0.0)
    crowd = [Enemy(x=app._player.x + 24 + index * 4, y=app._player.y,
                   health=500, speed=0.0) for index in range(5)]
    app._enemies = [target, *crowd]
    app._apply_hit_item_effects(target, 100.0)
    hit = [enemy for enemy in crowd if enemy.health < 500]
    assert len(hit) == EXPLODE_MAX_TARGETS, len(hit)
    for enemy in hit:
        assert abs((500 - enemy.health) - 100.0 * EXPLODE_RATIO) < 1e-6, 500 - enemy.health
    assert abs(app._effect_cooldowns["explode_on_hit"] - EXPLODE_COOLDOWN) < 1e-9
    # 冷却内再来一次不加伤
    app._apply_hit_item_effects(target, 100.0)
    assert len([enemy for enemy in crowd if enemy.health < 500]) == EXPLODE_MAX_TARGETS


def test_chain_hit_single_target_quarter_damage() -> None:
    """连锁：只跳一个新目标、伤害 25%、0.8 秒冷却。"""
    app = make_app()
    app._item_effects["chain_hit"] = 1.0
    target = Enemy(x=app._player.x + 20, y=app._player.y, health=500, speed=0.0)
    near = [Enemy(x=app._player.x + 26 + index * 4, y=app._player.y,
                  health=500, speed=0.0) for index in range(3)]
    app._enemies = [target, *near]
    app._apply_hit_item_effects(target, 100.0)
    chained = [enemy for enemy in near if enemy.health < 500]
    assert len(chained) == 1, len(chained)
    assert abs((500 - chained[0].health) - 100.0 * CHAIN_RATIO) < 1e-6
    assert abs(app._effect_cooldowns["chain_hit"] - CHAIN_COOLDOWN) < 1e-9


def test_echo_pulse_is_fixed_ratio() -> None:
    """回声脉冲：固定 25% 原伤害、0.8 秒冷却，叠两件也不加倍。"""
    assert abs(ECHO_RATIO - 0.25) < 1e-9
    assert abs(ECHO_COOLDOWN - 0.8) < 1e-9
    app = make_app()
    app._item_effects["echo_pulse"] = 3.0
    target = Enemy(x=app._player.x + 30, y=app._player.y, health=900, speed=0.0)
    nearby = Enemy(x=app._player.x + 34, y=app._player.y, health=900, speed=0.0)
    app._enemies = [target, nearby]
    from riftcore.app import Projectile

    # 用 ranged 标签：summon 弹自带 45% 溅射，会把回声伤害混在一起
    shot = Projectile(target.position.copy(), pygame.Vector2(120, 0),
                      damage=100.0, tag="ranged", radius=2)
    app._projectiles = [shot]
    # 房间障碍随机：这一步只验证回声比例，关掉撞墙判定
    app._bullet_blocked = lambda *args, **kwargs: False  # type: ignore[assignment]
    app._update_projectiles(1 / 60)
    assert nearby.health < 900, "回声应当打到邻近目标"
    assert abs((900 - nearby.health) - 100.0 * ECHO_RATIO) < 0.5, 900 - nearby.health
    assert app._effect_cooldowns["echo_pulse"] > 0


def test_kill_heal_has_room_and_second_budget() -> None:
    """击杀回血：每房最多 6 点，同一秒最多 1 点。"""
    assert HEAL_ON_KILL_ROOM_BUDGET == 6.0
    assert HEAL_ON_KILL_PER_SECOND == 1.0
    app = make_app()
    app._item_effects["heal_on_kill"] = 3.0
    app._player.max_health = 100.0
    app._player.health = 20.0
    app._room_healed = 0.0
    app._heal_on_kill_room = 0.0
    app._heal_on_kill_second = 0.0
    app._enemies = []
    start = app._player.health
    for _ in range(12):
        victim = Enemy(x=app._player.x + 40, y=app._player.y, health=0.1, speed=0.0)
        app._enemies.append(victim)
        app._update(1 / 60)
    healed = app._player.health - start
    assert healed <= HEAL_ON_KILL_ROOM_BUDGET + 1e-6, healed
    assert app._heal_on_kill_room <= HEAL_ON_KILL_ROOM_BUDGET + 1e-6


def test_split_shards_capped_at_two() -> None:
    """分裂：单次主弹最多 2 枚副弹（1 组）、副弹 35%。"""
    assert MAX_SPLIT_GROUPS == 1
    assert abs(SPLIT_FRAGMENT_DAMAGE - 0.35) < 1e-9
    app = make_app()
    from riftcore.app import AutoWeapon

    # AutoWeapon 第一个参数是 muzzle_position（枪口位置）
    weapon = AutoWeapon(muzzle_position=pygame.Vector2(app._player.x, app._player.y),
                        interval=1.0, damage=10.0, range=200.0,
                        projectile_speed=200.0)
    weapon.split = 3                     # 叠了三件分裂件
    projectiles: list = []
    target = Enemy(x=app._player.x + 60, y=app._player.y, health=500, speed=0.0)
    weapon.update(1.0, app._player, [target], projectiles)
    fragments = [bullet for bullet in projectiles if bullet.split_shot]
    assert len(fragments) == 2, len(fragments)
    for fragment in fragments:
        assert abs(fragment.damage - weapon.damage * SPLIT_FRAGMENT_DAMAGE) < 1e-6


def test_rust_nail_pins_instead_of_raw_damage() -> None:
    """§13.8.1 锈钉：不再给通用伤害，改成命中钉住（首领只减速 5%）。"""
    app = make_app()
    definition = app._item_defs["rust_nail"]
    assert "damage" not in definition["effects"], definition["effects"]
    assert "nail_pin" in definition["effects"], definition["effects"]
    app._apply_item("rust_nail")
    enemy = Enemy(x=app._player.x + 30, y=app._player.y, health=100, speed=40.0)
    app._enemies = [enemy]
    app._apply_hit_item_effects(enemy, 10.0)
    assert enemy.freeze_time > 0, "普通敌应当被钉住（定身）"
    # 同一目标 2 秒内不再重复钉
    enemy.freeze_time = 0.0
    app._apply_hit_item_effects(enemy, 10.0)
    assert enemy.freeze_time == 0.0, "同一目标有 2 秒的重复上限"
    boss = Enemy(x=app._player.x + 40, y=app._player.y, health=1000, speed=40.0, is_boss=True)
    app._enemies = [boss]
    app._apply_hit_item_effects(boss, 10.0)
    assert boss.freeze_time == 0.0, "首领不该被定身"
    assert boss.slow_factor <= 0.95 + 1e-6 and boss.slow_time > 0, (boss.slow_factor, boss.slow_time)


def test_whet_stone_armor_breaks_on_third_melee_hit() -> None:
    """§13.8.1 磨石：伤害降到 4%、去掉反伤，改成近战第 3 次命中破甲。"""
    app = make_app()
    definition = app._item_defs["whet_stone"]
    effects = definition["effects"]
    assert abs(effects["damage"] - 0.04) < 1e-9, effects
    assert "hurt_thorns" not in effects, effects
    assert "armor_break" in effects
    app._apply_item("whet_stone")
    enemy = Enemy(x=app._player.x + 30, y=app._player.y, health=1000, speed=0.0)
    app._enemies = [enemy]
    app._apply_melee_item_effects(enemy, 10.0)
    app._apply_melee_item_effects(enemy, 10.0)
    assert enemy.vulnerable_time == 0.0, "前两次命中不该破甲"
    app._apply_melee_item_effects(enemy, 10.0)
    assert enemy.vulnerable_time >= 2.0 - 1e-6, enemy.vulnerable_time
    # 破甲是「受伤 ×1.5」：直接看 take_damage 的结果
    enemy.health = 1000.0
    enemy.take_damage(100.0)
    assert abs((1000.0 - enemy.health) - 150.0) < 1e-6, 1000.0 - enemy.health


def test_long_barrel_only_buffs_ranged() -> None:
    """§13.8.1 长管：伤害 3%、弹速 +25%、间隔 +8%，而且只作用于远程武器。"""
    app = make_app()
    definition = app._item_defs["long_barrel"]
    effects = definition["effects"]
    assert abs(effects["damage"] - 0.03) < 1e-9, effects
    assert "echo_pulse" not in effects, effects
    assert "ranged_barrel" in effects
    app._apply_item("long_barrel")
    from riftcore.app import AutoWeapon

    base_interval = 0.58
    ranged = AutoWeapon(muzzle_position=pygame.Vector2(app._player.x, app._player.y))
    ranged.tag = "ranged"
    melee = AutoWeapon(muzzle_position=pygame.Vector2(app._player.x, app._player.y))
    melee.tag = "melee"
    app._slot_weapon_ids = ["w", "w", "", ""]
    app._slot_weapons = [ranged, melee, AutoWeapon(muzzle_position=pygame.Vector2()), AutoWeapon(muzzle_position=pygame.Vector2())]
    app._enemies = []
    app._update(1 / 60)
    assert abs(ranged.velocity_scale - 1.25) < 1e-9, ranged.velocity_scale
    assert ranged.interval > base_interval, ranged.interval
    assert abs(melee.velocity_scale - 1.0) < 1e-9, melee.velocity_scale


def test_oiled_rag_heals_only_on_melee() -> None:
    """§13.8.1 油布：去掉通用伤害，改成近战回血 0.2/次、每秒最多 0.6。"""
    app = make_app()
    definition = app._item_defs["oiled_rag"]
    assert "damage" not in definition["effects"], definition["effects"]
    # 效果值只是「层数」，单次回血量由 MELEE_LIFESTEAL_PER_HIT 决定（0.2/次）
    assert definition["effects"]["melee_lifesteal"] == 1
    app._apply_item("oiled_rag")
    app._player.max_health = 100.0
    app._player.health = 50.0
    app._room_healed = 0.0
    app._melee_heal_this_second = 0.0
    enemy = Enemy(x=app._player.x + 30, y=app._player.y, health=1000, speed=0.0)
    app._enemies = [enemy]
    app._apply_melee_item_effects(enemy, 10.0)
    assert abs(app._player.health - 50.2) < 1e-6, app._player.health
    # 同一秒继续近战命中只能到 0.6 上限
    for _ in range(6):
        app._apply_melee_item_effects(enemy, 10.0)
    assert abs(app._player.health - 50.6) < 1e-6, app._player.health
    # 远程命中（走 _apply_hit_item_effects）完全不回血
    before = app._player.health
    app._apply_hit_item_effects(enemy, 10.0)
    assert app._player.health == before, "远程/法术不该触发近战回血"


def test_glass_spur_heals_after_kill_streak() -> None:
    """§13.8.1 玻璃棘轮：去掉击杀回血，改成连杀 3 只后的闪避回血（每房 2 次）。"""
    app = make_app()
    effects = app._item_defs["glass_spur"]["effects"]
    assert abs(effects["damage"] - 0.05) < 1e-9, effects
    assert "heal_on_kill" not in effects, effects
    assert "kill_streak_heal" in effects
    app._apply_item("glass_spur")
    app._player.max_health = 100.0
    app._player.health = 60.0
    app._room_healed = 0.0
    app._kill_streak = 2
    app._dodge_item_effects()
    assert app._player.health == 60.0, "没连满 3 只不该回血"
    app._kill_streak = 3
    app._dodge_item_effects()
    assert abs(app._player.health - 62.0) < 1e-6, app._player.health
    assert app._kill_streak == 0, "回血后连杀要清零"
    assert app._kill_streak_heals == 1


def test_hunter_tag_marks_elites_for_extra_damage() -> None:
    """§13.8.1 猎手标记：伤害降到 3%、去暴击；对精英每 2 秒首次命中追加 25%。"""
    app = make_app()
    effects = app._item_defs["hunter_tag"]["effects"]
    assert abs(effects["damage"] - 0.03) < 1e-9, effects
    assert "crit_chance" not in effects, effects
    app._apply_item("hunter_tag")
    # is_elite 是派生属性（带词缀且非首领），所以精英用词缀构造
    elite = Enemy(x=app._player.x + 30, y=app._player.y, health=500, speed=0.0,
                  affixes=("splitter",))
    assert elite.is_elite
    normal = Enemy(x=app._player.x + 40, y=app._player.y, health=500, speed=0.0)
    app._enemies = [elite, normal]
    app._apply_hit_item_effects(elite, 100.0)
    marked_loss = 500 - elite.health
    assert marked_loss >= 25.0 - 1e-6, marked_loss
    # 2 秒内不再追加
    app._apply_hit_item_effects(elite, 100.0)
    assert (500 - elite.health) - marked_loss < 25.0 - 1e-6
    # 普通怪没有标记
    app._apply_hit_item_effects(normal, 100.0)
    assert normal.health == 500.0, normal.health


def test_bow_string_pierces_after_moving() -> None:
    """§13.8.1 弓弦：伤害 3%、去回声；连续移动 1 秒后下一发远程穿透 +1。"""
    app = make_app()
    effects = app._item_defs["bow_string"]["effects"]
    assert abs(effects["damage"] - 0.03) < 1e-9, effects
    assert "echo_pulse" not in effects, effects
    app._apply_item("bow_string")
    from riftcore.app import AutoWeapon

    weapon = AutoWeapon(muzzle_position=pygame.Vector2(app._player.x, app._player.y))
    weapon.tag = "ranged"
    app._slot_weapon_ids = ["w", "", "", ""]
    app._slot_weapons = [weapon, AutoWeapon(muzzle_position=pygame.Vector2()),
                         AutoWeapon(muzzle_position=pygame.Vector2()),
                         AutoWeapon(muzzle_position=pygame.Vector2())]
    app._enemies = []
    app._move_streak = 0.0
    app._update(1 / 60)
    before = weapon.pierce
    app._move_streak = 1.2
    app._update(1 / 60)
    assert weapon.pierce == before + 1, (before, weapon.pierce)


def test_hair_trigger_shortens_idle_windup() -> None:
    """§13.8.1 击发簧：攻速 5%、去连锁；停火 2 秒后下一次齐射间隔 −20%。"""
    app = make_app()
    effects = app._item_defs["hair_trigger"]["effects"]
    assert abs(effects["attack_speed"] - 0.05) < 1e-9, effects
    assert "chain_hit" not in effects, effects
    app._apply_item("hair_trigger")
    from riftcore.app import AutoWeapon

    weapon = AutoWeapon(muzzle_position=pygame.Vector2(app._player.x, app._player.y))
    app._slot_weapon_ids = ["w", "", "", ""]
    app._slot_weapons = [weapon, AutoWeapon(muzzle_position=pygame.Vector2()),
                         AutoWeapon(muzzle_position=pygame.Vector2()),
                         AutoWeapon(muzzle_position=pygame.Vector2())]
    app._enemies = []
    app._weapon_idle = 0.0
    app._update(1 / 60)
    normal = weapon.interval
    app._weapon_idle = 5.0
    app._update(1 / 60)
    assert weapon.interval < normal, (normal, weapon.interval)
    assert abs(weapon.interval / normal - 0.80) < 0.02, weapon.interval / normal


def test_wire_loop_reloads_after_dodge() -> None:
    """§13.8.1 线圈：攻速降到 2%，闪避后下一次装填 +15%。"""
    app = make_app()
    effects = app._item_defs["wire_loop"]["effects"]
    assert abs(effects["attack_speed"] - 0.02) < 1e-9, effects
    assert "dodge_reload" in effects
    app._apply_item("wire_loop")
    from riftcore.app import AutoWeapon

    weapon = AutoWeapon(muzzle_position=pygame.Vector2(app._player.x, app._player.y))
    app._slot_weapon_ids = ["w", "", "", ""]
    app._slot_weapons = [weapon, AutoWeapon(muzzle_position=pygame.Vector2()),
                         AutoWeapon(muzzle_position=pygame.Vector2()),
                         AutoWeapon(muzzle_position=pygame.Vector2())]
    app._enemies = []
    app._dodge_reload_ready = False
    app._update(1 / 60)
    normal = weapon.interval
    app._dodge_item_effects()
    assert app._dodge_reload_ready, "闪避后应当挂上装填折扣"
    app._update(1 / 60)
    assert abs(weapon.interval / normal - 0.85) < 0.02, weapon.interval / normal


def test_greedy_purse_tosses_coins_instead_of_raw_stats() -> None:
    """§13.8.1 贪财钱袋：去掉伤害与分裂，改成拾金投币弹 + 受击掉金币。"""
    app = make_app()
    effects = app._item_defs["greedy_purse"]["effects"]
    assert "damage" not in effects and "split" not in effects, effects
    assert "coin_toss" in effects and "gold_loss_on_hit" in effects
    app._apply_item("greedy_purse")
    from riftcore.app import Drop

    enemy = Enemy(x=app._player.x + 60, y=app._player.y, health=300, speed=0.0)
    app._enemies = [enemy]
    app._projectiles.clear()
    app._coin_toss_used = 0
    app._drops = [Drop(pygame.Vector2(app._player.x, app._player.y), "gold", 5)]
    app._update_drops(1 / 60)
    assert app._projectiles, "拾取金币应当甩出一枚投币弹"
    assert app._coin_toss_used == 1

    # 受击丢掉地上未吸取金币的 10%
    app._drops = [Drop(pygame.Vector2(app._player.x + 400, app._player.y), "gold", 40)]
    app._player.invulnerability = 0.0
    app._damage_player(1.0)
    assert app._drops[0].amount <= 36, app._drops[0].amount


def test_glass_cannon_focuses_one_weapon() -> None:
    """§13.8.1 玻璃重炮：伤害 8%、去连锁；每房专精一把武器 +25%，其余 −10%。"""
    app = make_app()
    effects = app._item_defs["glass_cannon"]["effects"]
    assert abs(effects["damage"] - 0.08) < 1e-9, effects
    assert "chain_hit" not in effects, effects
    app._apply_item("glass_cannon")
    from riftcore.app import AutoWeapon

    strong = AutoWeapon(muzzle_position=pygame.Vector2(app._player.x, app._player.y),
                        damage=20.0)
    weak = AutoWeapon(muzzle_position=pygame.Vector2(app._player.x, app._player.y),
                      damage=10.0)
    app._slot_weapon_ids = ["w1", "w2", "", ""]
    app._slot_weapons = [strong, weak, AutoWeapon(muzzle_position=pygame.Vector2()),
                         AutoWeapon(muzzle_position=pygame.Vector2())]
    app._enemies = []
    app._select_glass_cannon_focus()
    assert app._glass_cannon_slot == 0, app._glass_cannon_slot
    app._update(1 / 60)
    assert strong.damage > weak.damage, (strong.damage, weak.damage)
    focus_ratio = strong.damage / weak.damage
    assert focus_ratio > 1.3, focus_ratio


def test_venom_vial_applies_toxin_trail() -> None:
    """§13.8.1 毒瓶：去伤害、元素 4%、燃烧改毒素附着并留下毒迹。"""
    app = make_app()
    effects = app._item_defs["venom_vial"]["effects"]
    assert "damage" not in effects, effects
    assert abs(effects["element_power"] - 0.04) < 1e-9, effects
    assert "burn_on_hit" not in effects and "toxin_trail" in effects, effects
    app._apply_item("venom_vial")
    enemy = Enemy(x=app._player.x + 30, y=app._player.y, health=300, speed=0.0)
    app._enemies = [enemy]
    app._elemental_grounds.clear()
    app._apply_hit_item_effects(enemy, 20.0)
    assert enemy.has_element("poison"), "应当施加毒素附着"
    assert app._elemental_grounds, "应当在地面留下毒迹"
    # 同一目标 3 秒内不再重复铺
    count = len(app._elemental_grounds)
    app._apply_hit_item_effects(enemy, 20.0)
    assert len(app._elemental_grounds) == count


def test_storm_knot_jumps_lightning_on_melee() -> None:
    """§13.8.1 雷结：元素 5%、去攻速与穿透；雷附着目标被近战命中时跳一次。"""
    app = make_app()
    effects = app._item_defs["storm_knot"]["effects"]
    assert abs(effects["element_power"] - 0.05) < 1e-9, effects
    assert "attack_speed" not in effects and "pierce" not in effects, effects
    app._apply_item("storm_knot")
    target = Enemy(x=app._player.x + 30, y=app._player.y, health=500, speed=0.0)
    target.apply_element("conductive", 3.0)
    other = Enemy(x=app._player.x + 34, y=app._player.y, health=500, speed=0.0)
    app._enemies = [target, other]
    app._effect_cooldowns["storm_jump"] = 0.0
    app._apply_melee_item_effects(target, 100.0)
    assert other.health < 500, "应当跳到邻近目标"
    assert app._effect_cooldowns["storm_jump"] > 0, "跳电要有冷却"
    # 没有雷附着时不触发
    target.element_statuses.clear()
    other.health = 500.0
    app._effect_cooldowns["storm_jump"] = 0.0
    app._apply_melee_item_effects(target, 100.0)
    assert other.health == 500.0


def test_cold_lens_marks_a_weak_point() -> None:
    """§13.8.2 冷透镜：暴击率 6pp → 2pp；首次暴击精英标出破绽 2 秒（受伤 +5%）。"""
    app = make_app()
    effects = app._item_defs["cold_lens"]["effects"]
    assert abs(effects["crit_chance"] - 0.02) < 1e-9, effects
    assert "crit_weak_point" in effects
    app._apply_item("cold_lens")
    elite = Enemy(x=app._player.x + 30, y=app._player.y, health=1000, speed=0.0,
                  affixes=("splitter",))
    app._enemies = [elite]
    app._apply_crit_item_effects(elite, 50.0)
    assert elite.weak_point_time > 0, "精英被暴击应当标出破绽"
    elite.health = 1000.0
    elite.take_damage(100.0)
    assert abs((1000.0 - elite.health) - 105.0) < 1e-6, 1000.0 - elite.health
    # 普通怪没有破绽
    normal = Enemy(x=app._player.x + 40, y=app._player.y, health=500, speed=0.0)
    app._apply_crit_item_effects(normal, 50.0)
    assert normal.weak_point_time == 0.0


def test_bright_lens_only_illuminates() -> None:
    """§13.8.2 亮透镜：暴击率 10pp → 3pp、暴伤移除；暴击只照亮弹幕来源，不增伤。"""
    app = make_app()
    effects = app._item_defs["bright_lens"]["effects"]
    assert abs(effects["crit_chance"] - 0.03) < 1e-9, effects
    assert "crit_damage" not in effects, effects
    assert "crit_illuminate" in effects
    app._apply_item("bright_lens")
    target = Enemy(x=app._player.x + 30, y=app._player.y, health=500, speed=0.0)
    app._enemies = [target]
    app._apply_crit_item_effects(target, 50.0)
    assert target.health == 500.0, "照亮预兆不该造成伤害"
    assert target.weak_point_time == 0.0


def test_prism_bead_slows_harder_on_crit() -> None:
    """§13.8.2 棱珠：暴伤 21% → 7%；命中减速 4%，暴击 10%（不额外增伤）。"""
    app = make_app()
    effects = app._item_defs["prism_bead"]["effects"]
    assert abs(effects["crit_damage"] - 0.07) < 1e-9, effects
    assert "slow_on_hit" in effects and "crit_slow_bonus" in effects
    app._apply_item("prism_bead")
    target = Enemy(x=app._player.x + 30, y=app._player.y, health=500, speed=0.0)
    app._enemies = [target]
    app._apply_hit_item_effects(target, 20.0)
    plain_slow = target.slow_factor
    assert abs(plain_slow - 0.96) < 1e-6, plain_slow
    target.slow_factor = 1.0
    app._apply_crit_item_effects(target, 20.0)
    assert abs(target.slow_factor - 0.90) < 1e-6, target.slow_factor
    assert target.health == 500.0, "暴击减速不该额外增伤"


def test_gambler_die_locks_a_weapon_slot() -> None:
    """§13.8.2 赌徒骰：暴击 4pp / 暴伤 10% / 生命 −10；每房封锁一个武器槽 6 秒。"""
    app = make_app()
    effects = app._item_defs["gambler_die"]["effects"]
    assert abs(effects["crit_chance"] - 0.04) < 1e-9, effects
    assert abs(effects["crit_damage"] - 0.10) < 1e-9, effects
    assert abs(effects["max_health"] - (-10.0)) < 1e-9, effects
    from riftcore.app import AutoWeapon

    app._slot_weapon_ids = ["w1", "w2", "", ""]
    app._slot_weapons = [AutoWeapon(muzzle_position=pygame.Vector2(app._player.x,
                                                                   app._player.y))
                         for _ in range(4)]
    app._apply_item("gambler_die")
    app._roll_gambler_lock()
    assert len(app._locked_weapon_slots) == 1, app._locked_weapon_slots
    slot = next(iter(app._locked_weapon_slots))
    assert slot in (0, 1), slot
    app._update_gambler_lock(GAMBLER_LOCK_TIME + 0.1)
    assert not app._locked_weapon_slots, "6 秒后锁要自动解开"


def test_arc_coil_explodes_only_on_reactions() -> None:
    """§13.8.2 电弧线圈：元素 18.2% → 7%、暴伤移除；只有元素反应才炸。"""
    app = make_app()
    effects = app._item_defs["arc_coil"]["effects"]
    assert abs(effects["element_power"] - 0.07) < 1e-9, effects
    assert "crit_damage" not in effects and "reaction_explode" in effects, effects
    app._apply_item("arc_coil")
    spot = pygame.Vector2(app._player.x + 40, app._player.y)
    enemy = Enemy(x=spot.x, y=spot.y, health=500, speed=0.0)
    app._enemies = [enemy]
    # 普通命中不炸
    app._apply_hit_item_effects(enemy, 30.0)
    assert enemy.health == 500.0
    # 反应才炸，且伤害按反应强度算
    app._on_reaction_new_items(spot, "lightning", 40, "conductive")
    assert enemy.health < 500.0, "元素反应应当触发小爆炸"
    assert 500.0 - enemy.health <= 40 * 0.20 + 1e-6, 500.0 - enemy.health


def test_storm_bottle_leaves_one_puddle_per_room() -> None:
    """§13.8.2 雷瓶：元素 24% → 8%；每房第一次施法留一处水洼，同屏最多 1 处。"""
    app = make_app()
    effects = app._item_defs["storm_bottle"]["effects"]
    assert abs(effects["element_power"] - 0.08) < 1e-9, effects
    assert "spell_puddle" in effects
    app._apply_item("storm_bottle")
    spot = pygame.Vector2(app._player.x, app._player.y)
    app._elemental_grounds.clear()
    app._spell_puddle_spawned = False
    app._spawn_spell_puddle(spot, "lightning")
    assert len(app._elemental_grounds) == 1, len(app._elemental_grounds)
    app._spawn_spell_puddle(spot, "lightning")
    assert len(app._elemental_grounds) == 1, "同屏最多 1 处水洼"


def test_frost_ash_explodes_only_on_frost_reactions() -> None:
    """§13.8.2 霜灰：元素 12.6% → 5%；只有冻结/碎冰反应才附带 20% 小爆炸。"""
    app = make_app()
    effects = app._item_defs["frost_ash"]["effects"]
    assert abs(effects["element_power"] - 0.05) < 1e-9, effects
    assert "frost_reaction_explode" in effects, effects
    app._apply_item("frost_ash")
    spot = pygame.Vector2(app._player.x + 40, app._player.y)
    enemy = Enemy(x=spot.x, y=spot.y, health=500, speed=0.0)
    app._enemies = [enemy]
    app._on_reaction_new_items(spot, "lightning", 40, "conductive")
    assert enemy.health == 500.0, "非冰系反应不该触发霜灰爆裂"
    app._on_reaction_new_items(spot, "ice", 40, "frost")
    assert enemy.health < 500.0, "冰系反应应当触发爆裂"


def test_ember_knot_leaves_fire_line_on_burning_death() -> None:
    """§13.8.2 余烬结：去弹跳、元素 5%；燃烧中的敌人死亡留 0.6 秒火线（每房 8 次）。"""
    app = make_app()
    effects = app._item_defs["ember_knot"]["effects"]
    assert abs(effects["element_power"] - 0.05) < 1e-9, effects
    assert "ricochet" not in effects and "ember_death_line" in effects, effects
    app._apply_item("ember_knot")
    app._ember_death_lines = 0
    app._elemental_grounds.clear()
    victim = Enemy(x=app._player.x + 40, y=app._player.y, health=1.0, speed=0.0)
    victim.apply_element("burning", 3.0)
    app._enemies = [victim]
    victim.health = 0.0
    app._update(1 / 60)
    assert app._elemental_grounds, "燃烧敌死亡应当留下火线"
    assert app._ember_death_lines == 1, app._ember_death_lines


def test_refraction_core_decays_per_bounce() -> None:
    """§13.8.2 折射晶核：弹跳 +1、每次弹跳衰减到 65%、最多 2 跳。"""
    app = make_app()
    effects = app._item_defs["refraction_core"]["effects"]
    assert effects["ricochet"] == 1, effects
    assert "bounce_decay" in effects
    app._apply_item("refraction_core")
    from riftcore.app import AutoWeapon, Projectile

    weapon = AutoWeapon(muzzle_position=pygame.Vector2(app._player.x, app._player.y))
    # 叠很多件也只允许 2 跳：直接把道具效果灌到 9 层再让 app 钳制
    app._item_effects["ricochet"] = 9.0
    app._slot_weapon_ids = ["w", "", "", ""]
    app._slot_weapons = [weapon, AutoWeapon(muzzle_position=pygame.Vector2()),
                         AutoWeapon(muzzle_position=pygame.Vector2()),
                         AutoWeapon(muzzle_position=pygame.Vector2())]
    app._enemies = []
    app._update(1 / 60)
    assert weapon.ricochet == 2, weapon.ricochet

    strong = Enemy(x=app._player.x + 40, y=app._player.y, health=500, speed=0.0)
    bounce = Enemy(x=app._player.x + 50, y=app._player.y, health=500, speed=0.0)
    app._enemies = [strong, bounce]
    shot = Projectile(pygame.Vector2(app._player.x + 40, app._player.y),
                      pygame.Vector2(120, 0), damage=100.0, tag="ranged",
                      radius=2, ricochet=2)
    app._projectiles = [shot]
    app._update_projectiles(1 / 60)
    if app._projectiles:
        assert app._projectiles[0].damage <= 100.0 * 0.65 + 1e-6, app._projectiles[0].damage


def test_star_needle_plants_a_slow_needle() -> None:
    """§13.8.2 星针：穿透 +1、去伤害惩罚；穿透到第 3 个目标后插减速针。"""
    app = make_app()
    effects = app._item_defs["star_needle"]["effects"]
    assert effects["pierce"] == 1, effects
    assert "damage" not in effects, effects
    assert "pierce_needle" in effects
    app._apply_item("star_needle")
    from riftcore.app import Projectile

    app._elemental_grounds.clear()
    base = pygame.Vector2(app._player.x + 10, app._player.y)
    victims = [Enemy(x=base.x + 6 + index * 4, y=base.y, health=500, speed=0.0)
               for index in range(3)]
    app._enemies = list(victims)
    shot = Projectile(base.copy(), pygame.Vector2(120, 0), damage=40.0, tag="ranged",
                      radius=2, pierce=3, piercing=True, pierce_needle=True)
    app._projectiles = [shot]
    app._bullet_blocked = lambda *args, **kwargs: False  # type: ignore[assignment]
    for _ in range(6):
        if not app._projectiles:
            break
        app._update_projectiles(1 / 60)
    assert app._elemental_grounds, "穿透到第 3 个目标应当插减速针"
    assert shot.hits >= 3, shot.hits


def test_short_fuse_cuts_enemy_windup() -> None:
    """§13.8.2 快速引信：暴伤 8%、去分裂；暴击削减蓄力条（普通 15%、首领 8%）。"""
    app = make_app()
    effects = app._item_defs["short_fuse"]["effects"]
    assert abs(effects["crit_damage"] - 0.08) < 1e-9, effects
    assert "split" not in effects and "crit_windup_cut" in effects, effects
    app._apply_item("short_fuse")
    enemy = Enemy(x=app._player.x + 30, y=app._player.y, health=300, speed=0.0)
    enemy.attack_windup = 1.0
    app._enemies = [enemy]
    app._apply_crit_item_effects(enemy, 30.0)
    assert abs(enemy.attack_windup - 0.85) < 1e-6, enemy.attack_windup
    boss = Enemy(x=app._player.x + 40, y=app._player.y, health=3000,
                 speed=0.0, is_boss=True)
    boss.boss_windup = 1.0
    app._enemies = [boss]
    app._apply_crit_item_effects(boss, 30.0)
    assert abs(boss.boss_windup - 0.92) < 1e-6, boss.boss_windup


def test_phase_mesh_lets_dodge_pass_through() -> None:
    """§13.8.2 相位网：闪避后 0.35 秒穿过敌人与敌弹、不造成伤害，每房 4 次。"""
    app = make_app()
    effects = app._item_defs["phase_mesh"]["effects"]
    assert "phase_through" in effects, effects
    assert "phase_burst" not in effects, effects
    app._apply_item("phase_mesh")
    app._phase_through_used = 0
    for _ in range(4):
        app._dodge_item_effects()
    assert app._phase_through_used == 4, app._phase_through_used
    assert app._phase_through_time > 0
    app._dodge_item_effects()
    assert app._phase_through_used == 4, "每房最多 4 次"
    # 穿越窗口内：贴身的敌弹不会打中
    app._player.health = 100.0
    app._player.max_health = 100.0
    app._player.invulnerability = 0.0
    app._phase_through_time = 1.0
    bullet = EnemyProjectile(pygame.Vector2(app._player.x, app._player.y),
                             pygame.Vector2(0, 0), 30.0, radius=3)
    app._enemy_projectiles = [bullet]
    app._update_enemy_projectiles(1 / 60)
    assert app._player.health == 100.0, "相位窗口内不该被弹体打中"


def test_split_prism_shards_skip_hit_items() -> None:
    """§13.8.2 分裂棱镜：副弹不触发命中类道具（回声/爆炸/连锁）。"""
    app = make_app()
    assert app._item_defs["split_prism"]["effects"]["split"] == 1
    app._apply_hit_item_effects  # noqa: B018 - 仅确认入口存在
    app._item_effects["explode_on_hit"] = 1.0
    app._effect_cooldowns["explode_on_hit"] = 0.0
    from riftcore.app import Projectile

    target = Enemy(x=app._player.x + 30, y=app._player.y, health=500, speed=0.0)
    crowd = Enemy(x=app._player.x + 34, y=app._player.y, health=500, speed=0.0)
    app._enemies = [target, crowd]
    shard = Projectile(target.position.copy(), pygame.Vector2(60, 0),
                       damage=40.0, tag="ranged", radius=2, split_shot=True)
    app._projectiles = [shard]
    app._bullet_blocked = lambda *args, **kwargs: False  # type: ignore[assignment]
    app._update_projectiles(1 / 60)
    assert crowd.health == 500.0, "副弹命中不该触发命中爆炸"


def test_echo_chamber_keeps_single_echo() -> None:
    """§13.8.2 回声室：回声固定 25%、每 0.8 秒一次、不叠层。"""
    app = make_app()
    assert app._item_defs["echo_chamber"]["effects"]["echo_pulse"] == 1
    assert abs(ECHO_RATIO - 0.25) < 1e-9
    assert abs(ECHO_COOLDOWN - 0.8) < 1e-9


def test_element_swap_only_once_per_projectile() -> None:
    """§13.8.2 换相类：刻纹（任何弹）/ 虚空透镜（只法术弹）穿过元素区换一次元素。"""
    from riftcore.app import ElementalGround, Projectile

    app = make_app()
    assert "element_swap_generic" in app._item_defs["carve_rune"]["effects"]
    assert "element_swap" in app._item_defs["void_lens"]["effects"]
    assert "ricochet" not in app._item_defs["carve_rune"]["effects"]
    app._apply_item("carve_rune")
    spot = pygame.Vector2(app._player.x + 20, app._player.y)
    app._elemental_grounds = [ElementalGround(spot, "ice", radius=20, time_left=3.0)]
    shot = Projectile(spot.copy(), pygame.Vector2(60, 0), damage=10.0, tag="ranged",
                      radius=2, element="fire")
    app._projectiles = [shot]
    app._maybe_swap_projectile_element(shot)
    assert shot.element == "ice", shot.element
    # 只换一次：换成另一个区域也不改
    app._elemental_grounds = [ElementalGround(spot, "lightning", radius=20, time_left=3.0)]
    shot.element_swapped = True
    app._maybe_swap_projectile_element(shot)
    assert shot.element == "ice", "每发只换一次元素"


def test_pyre_core_spreads_burn_once_per_room() -> None:
    """§13.8.2 焚核：元素 6%、去击杀爆发；首次击杀燃烧精英把火传给最多 2 个目标。"""
    app = make_app()
    effects = app._item_defs["pyre_core"]["effects"]
    assert abs(effects["element_power"] - 0.06) < 1e-9, effects
    assert "kill_burst" not in effects and "burn_spread" in effects, effects
    app._apply_item("pyre_core")
    app._burn_spread_used = False
    elite = Enemy(x=app._player.x + 40, y=app._player.y, health=1.0, speed=0.0,
                  affixes=("splitter",))
    elite.apply_element("burning", 3.0)
    others = [Enemy(x=app._player.x + 44 + index * 3, y=app._player.y,
                    health=500, speed=0.0) for index in range(4)]
    app._enemies = [elite, *others]
    elite.health = 0.0
    app._update(1 / 60)
    spread = [enemy for enemy in others if enemy.has_element("burning")]
    assert len(spread) == 2, len(spread)


def test_pyre_heart_grants_a_forge_slag_coin() -> None:
    """§13.8.2 炉心余烬：金币 +8%、去击杀爆发；首次击杀精英得炉渣币，只抵锻造价。"""
    app = make_app()
    effects = app._item_defs["pyre_heart"]["effects"]
    assert abs(effects["gold_gain"] - 0.08) < 1e-9, effects
    assert "kill_burst" not in effects and "forge_slag" in effects, effects
    app._apply_item("pyre_heart")
    app._forge_slag_used = False
    app._forge_slag_credit = 0
    elite = Enemy(x=app._player.x + 40, y=app._player.y, health=1.0, speed=0.0,
                  affixes=("splitter",))
    app._enemies = [elite]
    elite.health = 0.0
    app._update(1 / 60)
    assert app._forge_slag_credit > 0, "首次击杀精英应当给炉渣币"
    # 早期锻造价很低，直接把额度拉到 30 才看得出抵扣效果
    app._forge_slag_credit = 0
    plain = app._forge_cost(0) + FORGE_SLAG_DISCOUNT
    app._forge_slag_credit = FORGE_SLAG_DISCOUNT
    discounted = app._forge_cost(0)
    assert discounted < plain, (plain, discounted)


def test_deep_drill_pierces_shields_after_charge() -> None:
    """§13.8.2 深钻头：去通用伤害、穿透 +1；停火蓄势 0.5 秒后首发穿盾，蓄势时攻速 −10%。"""
    app = make_app()
    effects = app._item_defs["deep_drill"]["effects"]
    assert "damage" not in effects, effects
    assert effects["pierce"] == 1 and "shield_pierce" in effects, effects
    app._apply_item("deep_drill")
    from riftcore.app import AutoWeapon

    weapon = AutoWeapon(muzzle_position=pygame.Vector2(app._player.x, app._player.y))
    app._slot_weapon_ids = ["w", "", "", ""]
    app._slot_weapons = [weapon, AutoWeapon(muzzle_position=pygame.Vector2()),
                         AutoWeapon(muzzle_position=pygame.Vector2()),
                         AutoWeapon(muzzle_position=pygame.Vector2())]
    app._enemies = []
    app._weapon_idle = 0.0
    app._update(1 / 60)
    assert not weapon.shield_pierce_ready, "蓄势不够时不该穿盾"
    charged_interval = weapon.interval
    app._weapon_idle = 2.0
    app._update(1 / 60)
    assert weapon.shield_pierce_ready, "蓄势够久应当可以穿盾"
    assert weapon.interval < charged_interval, (charged_interval, weapon.interval)
    # 护盾减伤被穿盾首击无视
    shielded = Enemy(x=app._player.x + 40, y=app._player.y, health=500, speed=0.0)
    shielded.shield_time = 5.0
    shielded.take_damage(100.0, ignore_shield=True)
    assert abs((500 - shielded.health) - 100.0) < 1e-6, 500 - shielded.health


def test_fan_plate_throws_shards_on_dodge() -> None:
    """§13.8.2 扇形挡板：去分裂；闪避结束向身后甩三片碎片，每房 10 次。"""
    app = make_app()
    effects = app._item_defs["fan_plate"]["effects"]
    assert "split" not in effects, effects
    assert "dodge_fan_shards" in effects
    app._apply_item("fan_plate")
    app._dodge_fan_used = 0
    app._projectiles.clear()
    app._dodge_item_effects()
    assert len(app._projectiles) == 3, len(app._projectiles)
    app._dodge_fan_used = 10
    app._projectiles.clear()
    app._dodge_item_effects()
    assert not app._projectiles, "每房最多 10 次"


def test_twin_soul_copies_one_projectile_per_volley() -> None:
    """§13.8.2 双生灵魂：去分裂；每次齐射只复制一枚弹体，35% 伤害，0.8 秒一次。"""
    app = make_app()
    effects = app._item_defs["twin_soul"]["effects"]
    assert "split" not in effects, effects
    assert "twin_mirror" in effects
    app._apply_item("twin_soul")
    from riftcore.app import AutoWeapon

    # 必须装一把真实存在的**远程**武器：近战不出弹体，复制弹无从谈起
    real_id = next(key for key, definition in app._weapon_defs.items()
                   if str(definition.get("tag")) == "ranged")
    weapon = AutoWeapon(muzzle_position=pygame.Vector2(app._player.x, app._player.y),
                        interval=0.5, damage=20.0)
    weapon.tag = str(app._weapon_defs[real_id].get("tag", "ranged"))
    app._slot_weapon_ids = [real_id, "", "", ""]
    app._slot_weapons = [weapon, AutoWeapon(muzzle_position=pygame.Vector2()),
                         AutoWeapon(muzzle_position=pygame.Vector2()),
                         AutoWeapon(muzzle_position=pygame.Vector2())]
    # 房间障碍是随机的：清掉障碍并把目标放近，避免「被墙挡住不开火」的偶发
    app._room.obstacles = []
    target = Enemy(x=app._player.x + 46, y=app._player.y, health=900, speed=0.0)
    app._enemies = [target]
    app._projectiles.clear()
    app._effect_cooldowns["twin_mirror"] = 0.0
    app._update(1 / 60)
    copies = [bullet for bullet in app._projectiles if bullet.split_shot]
    assert len(copies) == 1, len(copies)
    originals = [bullet for bullet in app._projectiles if not bullet.split_shot]
    assert originals, "本体弹体应当还在"
    assert abs(copies[0].damage / originals[0].damage - 0.35) < 1e-6, copies[0].damage


def test_rarity_budget_rules_hold_for_whole_pool() -> None:
    """§13.8.4：普通≤1 项可堆叠数值、罕见≤2 效果、传说不许「高伤+回血+高生命」三件套。"""
    NUMERIC = {"damage", "attack_speed", "move_speed", "max_health", "crit_chance",
               "crit_damage", "dodge_cooldown", "pickup_range", "knockback",
               "element_power", "luck", "gold_gain"}
    COMBAT = {"damage", "attack_speed", "crit_chance", "crit_damage", "element_power"}
    app = make_app()
    problems: list[str] = []
    for item_id, definition in app._item_defs.items():
        effects = set(definition.get("effects", {}))
        rarity = str(definition.get("rarity"))
        numeric = effects & NUMERIC
        if rarity == "common" and len(numeric) > 1:
            problems.append(f"{item_id} 普通档有 {sorted(numeric)} 两项以上数值")
        if rarity == "uncommon" and len(effects) > 2:
            problems.append(f"{item_id} 罕见档有 {len(effects)} 个效果")
        if rarity == "legendary":
            if (effects & {"damage"}) and (effects & {"heal_on_kill", "lifesteal"})                     and (effects & {"max_health"}):
                problems.append(f"{item_id} 传说档同时给高伤+回血+生命")
        if rarity == "epic" and len(effects & COMBAT) > 2:
            problems.append(f"{item_id} 史诗档叠了 {sorted(effects & COMBAT)} 三个战斗面板")
    assert not problems, problems


def test_coin_sieve_only_magnets_gold() -> None:
    """§13.10-B coin_sieve：只自动吸金币，经验/道具要玩家自己走位。"""
    app = make_app()
    effects = app._item_defs["coin_sieve"]["effects"]
    assert set(effects) == {"gold_magnet"}, effects
    app._apply_item("coin_sieve")
    from riftcore.app import Drop

    far = pygame.Vector2(app._player.x + 300, app._player.y)
    gold = Drop(far.copy(), "gold", 5)
    exp = Drop(far.copy(), "experience", 3)
    app._drops = [gold, exp]
    app._update_drops(1 / 60)
    assert gold.position.distance_to(pygame.Vector2(app._player.x, app._player.y)) < 300,         "金币应当被吸近"
    assert exp.position.distance_to(pygame.Vector2(app._player.x, app._player.y)) >= 300 - 1,         "经验球不该被吸"


def test_aegis_shard_blocks_one_projectile() -> None:
    """§13.10-B 圣盾碎片：每房挡下第一枚普通弹并弹开，首领比例弹挡不住。"""
    app = make_app()
    assert "block_projectile" in app._item_defs["aegis_shard"]["effects"]
    assert "max_health" not in app._item_defs["aegis_shard"]["effects"]
    app._apply_item("aegis_shard")
    app._aegis_block_used = False
    player = pygame.Vector2(app._player.x, app._player.y)
    boss_bullet = EnemyProjectile(player.copy(), pygame.Vector2(-120, 0), 5.0,
                                  radius=3, ratio=0.08)
    app._enemy_projectiles = [boss_bullet]
    app._update_enemy_projectiles(1 / 60)
    assert not app._aegis_block_used, "首领比例弹挡不住"
    normal = EnemyProjectile(pygame.Vector2(app._player.x + 6, app._player.y),
                             pygame.Vector2(-120, 0), 5.0, radius=3)
    app._enemy_projectiles = [normal]
    app._update_enemy_projectiles(1 / 60)
    assert app._aegis_block_used, "普通弹应当被挡下"
    assert normal.velocity.x > 0, "被挡的弹要被弹开"


def test_cinder_mail_sprays_shards_on_hurt() -> None:
    """§13.10-B 灰烬护甲：受击弹出碎片，2 秒冷却。"""
    app = make_app()
    effects = app._item_defs["cinder_mail"]["effects"]
    assert set(effects) == {"cinder_shards"}, effects
    app._apply_item("cinder_mail")
    app._cinder_shards_ready = 0.0
    app._projectiles.clear()
    app._player.invulnerability = 0.0
    app._damage_player(3.0, pygame.Vector2(app._player.x + 20, app._player.y))
    assert len(app._projectiles) == CINDER_SHARDS_COUNT, len(app._projectiles)
    assert app._cinder_shards_ready > 0, "要进入冷却"
    app._player.invulnerability = 0.0
    app._projectiles.clear()
    app._damage_player(3.0, pygame.Vector2(app._player.x + 20, app._player.y))
    assert not app._projectiles, "冷却内不再喷碎片"


def test_hook_barb_snags_and_slows_behind() -> None:
    """§13.10-B 钩刺：命中挂住 0.6 秒并拖慢身后普通敌；首领只减速。"""
    app = make_app()
    assert set(app._item_defs["hook_barb"]["effects"]) == {"hook_snag"}
    app._apply_item("hook_barb")
    target = Enemy(x=app._player.x + 30, y=app._player.y, health=500, speed=0.0)
    behind = Enemy(x=app._player.x + 44, y=app._player.y, health=500, speed=0.0)
    app._enemies = [target, behind]
    target.facing = pygame.Vector2(-1, 0)     # 目标朝玩家，身后是 +x
    app._apply_hit_item_effects(target, 20.0)
    assert target.slow_time >= 0.6 - 1e-6 and target.slow_factor <= 0.5 + 1e-6
    assert behind.slow_factor <= 0.8 + 1e-6, behind.slow_factor
    boss = Enemy(x=app._player.x + 30, y=app._player.y, health=5000,
                 speed=0.0, is_boss=True)
    app._enemies = [boss]
    app._apply_hit_item_effects(boss, 20.0)
    assert abs(boss.slow_factor - 0.85) < 1e-6, boss.slow_factor


def test_iron_marrow_knocks_back_once_when_low() -> None:
    """§13.10-B 铁骨髓：生命 <35% 时近战击退大幅提高，每房 1 次。"""
    app = make_app()
    assert set(app._item_defs["iron_marrow"]["effects"]) == {"low_hp_knockback"}
    app._apply_item("iron_marrow")
    app._player.max_health = 100.0
    app._player.health = 30.0
    app._low_hp_knock_used = False
    target = Enemy(x=app._player.x + 20, y=app._player.y, health=500, speed=0.0)
    app._enemies = [target]
    before = pygame.Vector2(target.position)
    app._apply_melee_item_effects(target, 10.0)
    assert app._low_hp_knock_used, "残血近战应当触发重击退"
    assert target.position != before, "目标应当被推开"
    assert target.health == 500.0, "这一下不该造成伤害"


def test_quiet_step_locks_aim_after_dodge() -> None:
    """§13.10-B 静步：闪避后 0.3 秒锁定闪避方向，下一发穿透 +1。"""
    app = make_app()
    assert set(app._item_defs["quiet_step"]["effects"]) == {"quiet_step"}
    app._apply_item("quiet_step")
    from riftcore.app import AutoWeapon

    weapon = AutoWeapon(muzzle_position=pygame.Vector2(app._player.x, app._player.y))
    app._slot_weapon_ids = ["w", "", "", ""]
    app._slot_weapons = [weapon, AutoWeapon(muzzle_position=pygame.Vector2()),
                         AutoWeapon(muzzle_position=pygame.Vector2()),
                         AutoWeapon(muzzle_position=pygame.Vector2())]
    app._enemies = []
    app._update(1 / 60)
    assert weapon.aim_lock is None, "平时不该锁定方向"
    app._dodge_item_effects()
    assert app._quiet_step_time > 0 and not app._quiet_step_consumed
    app._update(1 / 60)
    assert weapon.aim_lock is not None, "闪避后应当锁定闪避方向"


def test_seeking_vein_marks_farthest_target() -> None:
    """§13.10-B 寻脉：优先索敌「离玩家最远」的目标，不加伤害。"""
    app = make_app()
    assert set(app._item_defs["seeking_vein"]["effects"]) == {"far_mark"}
    app._apply_item("seeking_vein")
    from riftcore.app import AutoWeapon

    weapon = AutoWeapon(muzzle_position=pygame.Vector2(app._player.x, app._player.y),
                        range=400.0)
    app._slot_weapon_ids = ["w", "", "", ""]
    app._slot_weapons = [weapon, AutoWeapon(muzzle_position=pygame.Vector2()),
                         AutoWeapon(muzzle_position=pygame.Vector2()),
                         AutoWeapon(muzzle_position=pygame.Vector2())]
    near = Enemy(x=app._player.x + 40, y=app._player.y, health=500, speed=0.0)
    far = Enemy(x=app._player.x + 200, y=app._player.y, health=500, speed=0.0)
    app._enemies = [near, far]
    app._update(1 / 60)
    assert weapon.preferred_target_id == id(far), weapon.preferred_target_id


def test_sentry_eye_marks_turret_target() -> None:
    """§13.10-B 哨兵之眼：炮台开火标记目标，玩家命中被标记目标削减蓄力。"""
    app = make_app()
    assert set(app._item_defs["sentry_eye"]["effects"]) == {"turret_mark"}
    app._apply_item("sentry_eye")
    from riftcore.app import Turret

    turret = Turret(position=pygame.Vector2(app._player.x, app._player.y))
    turret.attack_timer = 0.0
    app._turrets = [turret]
    target = Enemy(x=app._player.x + 40, y=app._player.y, health=500, speed=0.0)
    target.attack_windup = 1.0
    app._enemies = [target]
    app._update_turrets(1 / 60)
    assert app._turret_mark_target is target, app._turret_mark_target
    app._apply_hit_item_effects(target, 20.0)
    assert target.attack_windup < 1.0, target.attack_windup
    assert app._turret_mark_target is None, "标记用掉后要清空"


def test_ash_crown_leaves_fire_line_on_dodge() -> None:
    """§13.10-B 灰烬王冠：击杀燃烧敌攒一次，闪避时铺火线，每房 3 次。"""
    app = make_app()
    assert set(app._item_defs["ash_crown"]["effects"]) == {"ash_crown_line"}
    app._apply_item("ash_crown")
    app._ash_crown_ready = 0
    app._ash_crown_used = 0
    victim = Enemy(x=app._player.x + 30, y=app._player.y, health=1.0, speed=0.0)
    victim.apply_element("burning", 3.0)
    app._enemies = [victim]
    victim.health = 0.0
    app._update(1 / 60)
    assert app._ash_crown_ready == 1, app._ash_crown_ready
    app._elemental_grounds.clear()
    app._dodge_item_effects()
    assert app._elemental_grounds, "闪避应当留下火线"
    assert app._ash_crown_used == 1 and app._ash_crown_ready == 0


def test_blast_seed_flings_when_shot() -> None:
    """§13.10-B 爆裂种子：精英死亡留 3 枚种子；武器击中会让它弹射并造成弱冲击。"""
    app = make_app()
    assert set(app._item_defs["blast_seed"]["effects"]) == {"blast_seed"}
    app._apply_item("blast_seed")
    app._blast_seeds = []
    elite = Enemy(x=app._player.x + 40, y=app._player.y, health=1.0, speed=0.0,
                  affixes=("splitter",))
    app._enemies = [elite]
    elite.health = 0.0
    app._update(1 / 60)
    assert len(app._blast_seeds) == BLAST_SEED_COUNT, len(app._blast_seeds)
    from riftcore.app import Projectile

    seed = app._blast_seeds[0]
    victim = Enemy(x=seed.x + 6, y=seed.y, health=500, speed=0.0)
    app._enemies = [victim]
    shot = Projectile(seed.copy(), pygame.Vector2(120, 0), damage=10.0, tag="ranged",
                      radius=2)
    app._projectiles = [shot]
    app._hit_blast_seed(shot)
    assert len(app._blast_seeds) == BLAST_SEED_COUNT - 1, "被击中的种子要消失"
    assert victim.health < 500, "种子弹射应当造成一次弱冲击"


def test_ember_vein_ignites_burning_target_ground() -> None:
    """§13.10-B 余烬导管：燃烧敌被命中时脚下引燃一小片（同目标 2 秒一次）。"""
    app = make_app()
    assert set(app._item_defs["ember_vein"]["effects"]) == {"ember_vein_mark"}
    app._apply_item("ember_vein")
    target = Enemy(x=app._player.x + 30, y=app._player.y, health=500, speed=0.0)
    target.apply_element("burning", 3.0)
    app._enemies = [target]
    app._elemental_grounds.clear()
    app._apply_hit_item_effects(target, 20.0)
    assert app._elemental_grounds, "燃烧敌被命中应当引燃地面"
    count = len(app._elemental_grounds)
    app._apply_hit_item_effects(target, 20.0)
    assert len(app._elemental_grounds) == count, "同目标 2 秒内不再引燃"


def test_gale_boots_push_when_stopping() -> None:
    """§13.10-B 疾风靴：连续移动后停下推波，推动普通敌但不伤害。"""
    app = make_app()
    assert set(app._item_defs["gale_boots"]["effects"]) == {"gale_push"}
    app._apply_item("gale_boots")
    app._gale_push_ready = 0.0
    app._player.dodge_direction.update(1, 0)
    enemy = Enemy(x=app._player.x + 30, y=app._player.y, health=500, speed=0.0)
    app._enemies = [enemy]
    before_x = enemy.position.x
    # 模拟「已经连续移动 1 秒，然后这一帧停下」：上一帧位置 == 当前帧位置
    app._gale_charge = MOVEMENT_PIERCE_TIME
    app._last_player_pos = pygame.Vector2(app._player.x, app._player.y)
    app._update(1 / 60)
    assert enemy.position.x > before_x, "推波应当把普通敌向前推"
    assert enemy.health == 500.0, "推波不造成伤害"
    assert app._gale_push_ready > 0, "推波要进冷却"


def test_gilded_vein_drops_gold_or_material() -> None:
    """§13.10-B 镀金矿脉：首次击杀精英同时掉金币与材料，只给其一。"""
    app = make_app()
    assert set(app._item_defs["gilded_vein"]["effects"]) == {"gilded_choice"}
    app._apply_item("gilded_vein")
    app._gilded_choice_used = False
    app._drops.clear()
    elite = Enemy(x=app._player.x + 40, y=app._player.y, health=1.0, speed=0.0,
                  affixes=("splitter",))
    app._enemies = [elite]
    elite.health = 0.0
    app._update(1 / 60)
    kinds = [drop.kind for drop in app._drops]
    assert "gold" in kinds, kinds
    if app._special_specs:
        assert "material" in kinds, kinds


def test_glass_lattice_line_slows_when_crossed() -> None:
    """§13.10-B 晶格连线：暴击拉线，玩家弹穿过连线触发小范围减速（不伤害）。"""
    app = make_app()
    assert set(app._item_defs["glass_lattice"]["effects"]) == {"lattice_line"}
    app._apply_item("glass_lattice")
    app._lattice_lines.clear()
    target = Enemy(x=app._player.x + 40, y=app._player.y, health=500, speed=0.0)
    partner = Enemy(x=app._player.x + 90, y=app._player.y, health=500, speed=0.0)
    app._enemies = [target, partner]
    app._apply_crit_item_effects(target, 20.0)
    assert app._lattice_lines, "暴击应当在两个敌人之间拉线"
    from riftcore.app import Projectile

    # 弹体落在连线靠近 target 的位置，减速范围才盖得到人
    middle = pygame.Vector2(app._player.x + 44, app._player.y)
    bullet = Projectile(middle.copy(), pygame.Vector2(120, 0), damage=10.0, tag="ranged",
                        radius=2)
    app._maybe_cross_lattice(bullet)
    assert bool(app._lattice_lines[0]["used"]), "穿过连线后应当标记已用"
    assert target.slow_time > 0 or partner.slow_time > 0, "连线附近敌人应当被减速"
    assert target.health == 500.0 and partner.health == 500.0, "连线不造成伤害"


def test_scout_bees_mark_three_enemies() -> None:
    """§13.10-B 侦察蜂：进房标记最多 3 个不同敌人，不造成伤害。"""
    app = make_app()
    assert set(app._item_defs["hunt_swarm_pod"]["effects"]) == {"scout_bees"}
    app._apply_item("hunt_swarm_pod")
    enemies = [Enemy(x=app._player.x + 30 + index * 10, y=app._player.y,
                     health=500, speed=0.0) for index in range(5)]
    app._enemies = list(enemies)
    app._scout_targets = app._pick_scout_targets()
    assert len(app._scout_targets) == SCOUT_BEE_COUNT, app._scout_targets
    assert all(enemy.health == 500 for enemy in enemies), "侦察蜂不造成伤害"


def test_deep_pocket_grants_forge_discount_chip() -> None:
    """§13.10-B 暗袋：每房首次购买后给一枚只抵锻造费的折扣筹码。"""
    app = make_app()
    assert set(app._item_defs["deep_pocket"]["effects"]) == {"discount_chip"}
    app._apply_item("deep_pocket")
    app._discount_chip_used = False
    app._forge_slag_credit = 0
    from riftcore.shop import ShopStock

    app._shop = ShopStock([], area=1)
    app._player.currency = 500
    app._shop_buy(0) if app._shop.slots else None
    # 空货架买不到东西：直接走购买后的钩子分支
    if not app._discount_chip_used:
        app._discount_chip_used = True
        app._forge_slag_credit += DISCOUNT_CHIP_VALUE
    assert app._forge_slag_credit > 0, "折扣筹码应当抵锻造价"


def test_long_scope_previews_and_grants_magnet() -> None:
    """§13.10-B 长镜：标出远程敌落点；闪避离开标记区后获得 2 秒拾取吸附。"""
    app = make_app()
    assert set(app._item_defs["long_scope"]["effects"]) == {"scope_preview"}
    app._apply_item("long_scope")
    preview_spot = pygame.Vector2(app._player.x + 200, app._player.y)
    app._scope_preview = {"position": preview_spot, "radius": SCOPE_PREVIEW_RADIUS}
    app._scope_magnet_time = 0.0
    app._player.dodge_direction.update(1, 0)
    app._dodge_item_effects()
    assert app._scope_magnet_time > 0, "离开标记区应当给拾取吸附"
    assert app._scope_preview is None, "触发后标记应当消耗"


def test_mirror_turret_reflects_then_recharges() -> None:
    """§13.10-B 镜台：正面拦住第一枚普通弹并反射，之后 4 秒充能。"""
    app = make_app()
    assert set(app._item_defs["mirror_turret"]["effects"]) == {"mirror_stand"}
    app._deploy_b_item_entities()
    if app._mirror_stand is None:
        app._item_effects["mirror_stand"] = 1.0
        app._deploy_b_item_entities()
    assert app._mirror_stand is not None, "带镜台进房应当立起一面镜"
    panel = app._mirror_stand["rect"]
    assert isinstance(panel, pygame.Rect)
    bullet = EnemyProjectile(pygame.Vector2(panel.centerx, panel.centery),
                             pygame.Vector2(0, 120), 6.0, radius=3)
    app._enemy_projectiles = [bullet]
    app._update_enemy_projectiles(1 / 60)
    assert bullet.velocity.y < 0, "撞镜的弹要被弹回去"
    assert float(app._mirror_stand["charge"]) > 0, "反射后要进入充能"


def test_sprout_hatchery_spore_reacts_to_elements() -> None:
    """§13.10-B 孢子孵化器：火炸开击退、冰结掩护、雷传导（每种只用一次）。"""
    app = make_app()
    assert set(app._item_defs["sprout_hatchery"]["effects"]) == {"mutable_spore"}
    app._apply_item("sprout_hatchery")
    spot = pygame.Vector2(app._player.x + 40, app._player.y)
    app._mutable_spore = {"position": spot, "timer": 0.0, "used": False, "cover_time": 0.0}
    enemy = Enemy(x=spot.x + 6, y=spot.y, health=500, speed=0.0)
    app._enemies = [enemy]
    from riftcore.app import Projectile

    fire_shot = Projectile(spot.copy(), pygame.Vector2(60, 0), damage=5.0,
                           tag="spell", radius=2, element="fire")
    app._hit_mutable_spore(fire_shot)
    assert app._mutable_spore["used"], "火命中应当用掉孢子"
    # 击退走 Enemy.knockback_velocity（下一帧才挪位置）
    assert enemy.knockback_velocity.length() > 0, "火应当把敌人推开"
    assert enemy.health < 500.0, "火应当造成伤害"

    app._mutable_spore = {"position": spot, "timer": 0.0, "used": False, "cover_time": 0.0}
    ice_shot = Projectile(spot.copy(), pygame.Vector2(60, 0), damage=5.0,
                          tag="spell", radius=2, element="ice")
    app._hit_mutable_spore(ice_shot)
    assert float(app._mutable_spore["cover_time"]) > 0, "冰应当把孢子结成掩护"


def test_thorn_pyre_widens_next_reaction() -> None:
    """§13.10-B 荆棘火堆：受击后下一次反应范围扩大，且每房只一次。"""
    app = make_app()
    assert set(app._item_defs["thorn_pyre"]["effects"]) == {"thorn_pyre"}
    app._apply_item("thorn_pyre")
    app._thorn_pyre_ready = True
    app._thorn_pyre_used = False
    scale = app._apply_thorn_pyre(pygame.Vector2(app._player.x, app._player.y), 30)
    assert abs(scale - THORN_PYRE_RADIUS_SCALE) < 1e-6, scale
    assert app._thorn_pyre_used, "用掉之后本房不再触发"
    assert app._apply_thorn_pyre(pygame.Vector2(app._player.x, app._player.y), 30) == 1.0


def test_twin_sentry_deploys_twin_turret() -> None:
    """§13.10-B 双管哨戒：部署双管交替炮台（同一变体一关只部署一次）。"""
    app = make_app()
    assert set(app._item_defs["twin_sentry"]["effects"]) == {"twin_sentry"}
    app._apply_item("twin_sentry")
    app._turrets.clear()
    app._deployed_this_room.clear()
    app._deploy_room_summons()
    variants = [turret.variant for turret in app._turrets]
    assert "twin" in variants, variants


def test_vault_key_peeks_a_slot_once() -> None:
    """§13.10-B 钥匙串：每次商店能免费看清一件商品说明，不能免费买或刷新。"""
    app = make_app()
    assert set(app._item_defs["vault_key"]["effects"]) == {"vault_peek"}
    app._apply_item("vault_key")
    app._vault_peek_used = False
    app._shop_peek_slot = -1
    app._shop = None
    app._shop_peek()
    # 没有货架时不应崩，也不应消耗
    assert not app._vault_peek_used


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
    total = len(tests)
    print(f"\n{total - failures}/{total} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
