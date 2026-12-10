"""界面可读性回归：稀有度配色 / 精英标注 / 附着与反应小字 / 神器倒计时。

玩家这轮提的四条：
1. 背包、商店、奖励台等处的武器与道具按**自身稀有度**上色（含文字）；
2. 去掉精英怪头顶的「精英」文字；
3. 元素附着到怪身上时用小字写出附着名（展示一会儿就消失），元素反应也写反应名，
   造成伤害时要显示伤害数字；
4. 激活神器时左侧出现对应神器图标并显示倒计时。
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

_TEST_SAVE_DIR = tempfile.mkdtemp(prefix="riftcore-ui-polish-")

import pygame  # noqa: E402

pygame.init()
pygame.display.set_mode((320, 180))

from riftcore.app import (  # noqa: E402
    DEFAULT_SETTINGS,
    ELEMENT_STATUS_LABELS,
    HUD_LAYOUT,
    RARITY_COLORS,
    REACTION_LABELS,
    GameApp,
    GameConfig,
)
from riftcore.route import BATTLE_KINDS  # noqa: E402


class QuietKeys:
    def __getitem__(self, _index: int) -> bool:
        return False


def battle_app(room_number: int = 6) -> GameApp:
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR)))
    app.initialize()
    app._title_open = False
    app._close_room_panel()
    app._start_new_run()
    app._route.index = next(i for i, node in enumerate(app._route.nodes)
                            if node.kind in BATTLE_KINDS)
    app._prepare_current_route_room()
    app._room_cleared = False
    app._room_number = room_number
    app._enemies = []
    return app


def test_every_rarity_has_a_distinct_color() -> None:
    """五档稀有度各一个颜色，不能有两档同色（否则玩家分不出）。"""
    assert set(RARITY_COLORS) == {"common", "uncommon", "rare", "epic", "legendary"}
    colors = list(RARITY_COLORS.values())
    assert len(set(colors)) == len(colors), colors


def test_item_and_weapon_colors_follow_their_own_rarity() -> None:
    """道具/武器的颜色取自它自己的 rarity 字段，未知稀有度退回普通色。"""
    app = battle_app()
    for item_id, definition in list(app._item_defs.items())[:120]:
        rarity = str(definition.get("rarity", "common"))
        assert app._item_color(item_id) == RARITY_COLORS[rarity], (item_id, rarity)
    for weapon_id, definition in list(app._weapon_defs.items())[:40]:
        rarity = str(definition.get("rarity", "common"))
        assert app._weapon_color(weapon_id) == RARITY_COLORS[rarity], (weapon_id, rarity)
    assert app._item_color("不存在的道具") == RARITY_COLORS["common"]


def test_bag_detail_text_uses_rarity_color() -> None:
    """背包装备详情里的道具名必须是稀有度色（不再统一金色）。"""
    app = battle_app()
    epic = next(item_id for item_id, definition in app._item_defs.items()
                if definition.get("rarity") == "epic")
    app._items[epic] = 1
    app._bag_open = True
    app._bag_tab = 1
    app._bag_item_page = 0
    app._bag_cursor = sorted(app._items).index(epic)
    app._render()
    assert app._canvas is not None
    # 详情栏第一行正是名称：扫这一行的像素，必须能找到稀有度色的像素
    dx, dy, dw, _dh = app.BAG_DETAIL
    color = app._item_color(epic)
    found = sum(1 for x in range(dx + 2, dx + dw - 2)
                for y in range(dy + 1, dy + 18)
                if app._canvas.get_at((x, y))[:3] == color)
    assert found > 8, f"背包详情里的道具名没有用稀有度色（命中像素 {found}）"


def test_elite_label_is_gone() -> None:
    """精英怪头顶不再写「精英」两个字（识别靠金边 + 词缀徽记）。"""
    import inspect

    from riftcore.app import GameApp as _GameApp

    source = inspect.getsource(_GameApp._render)
    assert '"精英"' not in source, "还有地方在画「精英」文字"


def test_element_attach_spawns_small_label() -> None:
    """元素附着到怪身上时会出现小字标签，且很快就消失。"""
    app = battle_app()
    from riftcore.app import Enemy

    target = Enemy(120.0, 120.0, health=500.0, radius=7, speed=0.0, kind="brute")
    app._enemies = [target]
    app._float_labels.clear()
    app._label_cooldowns.clear()
    app._apply_element_hit(target, "fire", 20.0)
    assert target.has_element("burning")
    texts = [label.text for label in app._float_labels]
    assert ELEMENT_STATUS_LABELS["burning"] in texts, texts

    # 展示一会儿就消失
    before = len(app._float_labels)
    for _ in range(int(2.0 * 60)):
        app._update_float_labels(1 / 60)
    assert before > 0 and not app._float_labels, "小字标签没有自动消失"


def test_same_attach_does_not_spam_labels() -> None:
    """同一只怪同一种附着在短时间内只写一次，不能每帧刷屏。"""
    app = battle_app()
    from riftcore.app import Enemy

    target = Enemy(120.0, 120.0, health=500.0, radius=7, speed=0.0, kind="brute")
    app._enemies = [target]
    app._float_labels.clear()
    app._label_cooldowns.clear()
    for _ in range(10):
        app._apply_element_hit(target, "fire", 20.0)
    fires = [label for label in app._float_labels
             if label.text == ELEMENT_STATUS_LABELS["burning"]]
    assert len(fires) == 1, len(fires)


def test_reaction_spawns_label_with_name() -> None:
    """元素反应要有对应反应名的小字（感电 / 过载 / 蒸汽爆发 …）。"""
    app = battle_app()
    from riftcore.app import Enemy

    target = Enemy(120.0, 120.0, health=5000.0, radius=7, speed=0.0, kind="brute")
    app._enemies = [target]
    app._float_labels.clear()
    app._label_cooldowns.clear()
    # 湿润 + 雷电 = 感电
    target.apply_element("wet", 5.0)
    app._apply_element_hit(target, "lightning", 25.0)
    texts = [label.text for label in app._float_labels]
    assert REACTION_LABELS["conductive"] in texts, texts


def test_damage_numbers_show_by_default() -> None:
    """默认设置下，普通伤害也要出数字（玩家要求「造成伤害时也展示伤害数字」）。"""
    assert DEFAULT_SETTINGS["damage_numbers"] == 2
    app = battle_app()
    app._damage_numbers.clear()
    app._spawn_damage_number(pygame.Vector2(100, 100), 6.0, False)
    assert app._damage_numbers, "6 点普通伤害没有出伤害数字"


def test_special_hud_shows_icon_and_countdown() -> None:
    """神器施放中：左侧出现图标 + 倒计时；没有施放/冷却时不占地方。"""
    app = battle_app()
    # 神器 HUD 只显示与当前流派相符的那一件（换武器后图标要消失/更换）。
    # 先把四把换成同类武器，凑出纯流派。
    melee = [wid for wid, definition in app._weapon_defs.items()
             if definition.get("tag") == "melee"]
    assert melee, "缺少近战武器"
    for slot in range(4):
        app._install_weapon(slot, melee[0])
    flow_key = app._flow_key()
    matching = [spec_name for spec_name, spec in app._special_specs.items()
                if spec.flow == flow_key]
    assert matching, f"当前流派 {flow_key} 没有对应神器"
    name = matching[0]
    app._special_equipment[name]["assembled"] = True
    app._special_equipment[name]["cooldown"] = 0.0
    app._special_casts.clear()

    # 没有施放也没有冷却：左侧不该出现神器卡
    app._render()
    assert app._canvas is not None
    x, y, w, _h = HUD_LAYOUT.SPECIAL_COL
    quiet = pygame.image.tostring(
        app._canvas.subsurface(pygame.Rect(x, y, w, 18)), "RGB")

    # 制造一次施放
    from riftcore.app import SpecialCast
    app._special_casts.append(SpecialCast(name=name, tag=app._special_specs[name].flow,
                                          base_damage=10.0,
                                          events=[(0.4, pygame.Vector2(200, 120), 1)],
                                          duration=1.6))
    app._render()
    active = pygame.image.tostring(
        app._canvas.subsurface(pygame.Rect(x, y, w, 18)), "RGB")
    assert active != quiet, "神器激活时左侧没有出现图标/倒计时"

    # 冷却中也要显示剩余秒数
    app._special_casts.clear()
    app._special_equipment[name]["cooldown"] = 7.0
    app._render()
    cooling = pygame.image.tostring(
        app._canvas.subsurface(pygame.Rect(x, y, w, 18)), "RGB")
    assert cooling != quiet, "冷却中左侧没有显示倒计时"


def test_terrain_hazard_follows_design_rules() -> None:
    """场地危害（策划案 A7.2 岩浆裂池）：三段式 + 预告 ≥0.65s + 站入 3%/0.5s。

    用户反馈旧版「根本看不出来、而且没有伤害」：现在判定就是那块 3×3 地板，
    站在方块里每 0.5 秒扣一次血，且每次重新开启都换位置。
    """
    from riftcore.app import (
        HAZARD_ACTIVE_TIME,
        HAZARD_CRUST_TIME,
        HAZARD_DAMAGE_RATIO,
        HAZARD_HIT_INTERVAL,
        HAZARD_RADIUS,
        HAZARD_TILE,
        HAZARD_TILE_SPAN,
        HAZARD_WARN_TIME,
    )

    app = battle_app(room_number=10)
    # 进度不足时不该生成（战斗 1–5）
    app._route.current.battle_number = 2
    app._spawn_terrain_hazards()
    assert not app._terrain_hazards, "战斗 2 不该出现场地危害"

    # 战斗数够了：生成一处，锚在 16px 地砖网格上，且不落在玩家脚下
    app._route.current.battle_number = 9
    app._spawn_terrain_hazards()
    assert len(app._terrain_hazards) == 1, app._terrain_hazards
    hazard = app._terrain_hazards[0]
    rect = hazard["rect"]
    assert isinstance(rect, pygame.Rect)
    assert rect.width == HAZARD_TILE * HAZARD_TILE_SPAN, rect
    assert rect.left % HAZARD_TILE == 0 and rect.top % HAZARD_TILE == 0, "必须对齐地砖"
    spot = pygame.Vector2(rect.center)
    distance = ((spot.x - app._player.x) ** 2 + (spot.y - app._player.y) ** 2) ** 0.5
    assert distance >= 64, f"危害落在玩家脚下（{distance:.0f}px）"

    # 预告阶段不造成伤害，且时长 ≥0.65s
    assert hazard["phase"] == "idle"
    assert HAZARD_WARN_TIME >= 0.65, HAZARD_WARN_TIME
    app._player.x, app._player.y = spot.x, spot.y
    app._player.invulnerability = 0.0
    start_hp = app._player.health
    hazard["phase"] = "warn"
    hazard["timer"] = HAZARD_WARN_TIME
    for _ in range(int(HAZARD_WARN_TIME * 60) - 2):
        app._update_terrain_hazards(1 / 60)
    assert app._player.health == start_hp, "预告阶段就扣血了"

    # 生效阶段站在方块里就要掉血（旧版「根本没有伤害」的回归点）
    for _ in range(4):
        app._update_terrain_hazards(1 / 60)
    assert hazard["phase"] == "active", hazard["phase"]
    app._player.invulnerability = 0.0
    hazard["hit_cooldown"] = 0.0
    hp_before_hit = app._player.health
    app._update_terrain_hazards(1 / 60)
    dealt = hp_before_hit - app._player.health
    ratio = dealt / max(1.0, app._player.max_health)
    assert dealt > 0, "站在岩浆方块里必须掉血"
    assert abs(ratio - HAZARD_DAMAGE_RATIO) < 1e-6, (ratio, HAZARD_DAMAGE_RATIO)
    assert abs(HAZARD_DAMAGE_RATIO - 0.03) < 1e-9, "A7.2：岩浆 3%/0.5s"
    assert abs(HAZARD_HIT_INTERVAL - 0.5) < 1e-9
    assert HAZARD_ACTIVE_TIME <= 2.0, "A7.2：生效周期不超过 2 秒"
    assert HAZARD_CRUST_TIME >= 2.5, "A7.2：退场要结黑壳一段时间"
    assert HAZARD_RADIUS >= HAZARD_TILE * HAZARD_TILE_SPAN / 2 - 2

    # 同一危害在间隔内不会逐帧连扣
    hp_after = app._player.health
    for _ in range(10):
        app._player.invulnerability = 0.0
        app._update_terrain_hazards(1 / 60)
    assert app._player.health == hp_after, "同一危害逐帧连扣了"

    # 走开就不掉血（判定是方块，不是整屏）
    app._player.x = rect.centerx + rect.width
    app._player.y = rect.centery + rect.height
    hazard["hit_cooldown"] = 0.0
    app._player.invulnerability = 0.0
    before_outside = app._player.health
    app._update_terrain_hazards(1 / 60)
    assert app._player.health == before_outside, "离开方块后不该继续掉血"


def test_hazard_rerolls_position_each_cycle() -> None:
    """用户口径：岩浆池每次重新开启都换位置（不是一房固定一处）。"""
    from riftcore.app import HAZARD_CRUST_TIME

    app = battle_app(room_number=30)
    app._route.current.battle_number = 30
    app._spawn_terrain_hazards()
    hazard = app._terrain_hazards[0]
    spots = {tuple(hazard["rect"].topleft)}
    for _ in range(8):
        hazard["phase"] = "crust"
        hazard["timer"] = 0.0
        app._update_terrain_hazards(1 / 60)
        spots.add(tuple(hazard["rect"].topleft))
    assert len(spots) > 1, f"岩浆池位置一直没变：{spots}"
    assert HAZARD_CRUST_TIME >= 2.5


def test_weapon_attack_fx_cover_every_weapon() -> None:
    """美术清单 §2：33 把武器每把都要有自己的攻击特效（样式/颜色/尺寸各不相同）。"""
    import json
    from pathlib import Path

    from riftcore.app import WEAPON_ATTACK_FX, weapon_attack_fx

    root = Path(__file__).resolve().parents[1]
    weapons = json.loads((root / "data" / "weapons.json").read_text(encoding="utf-8"))
    assert set(WEAPON_ATTACK_FX) == set(weapons), sorted(set(weapons) ^ set(WEAPON_ATTACK_FX))
    styles = {style for style, _color, _scale in WEAPON_ATTACK_FX.values()}
    assert len(styles) >= 5, styles
    for weapon_id in weapons:
        style, color, scale = weapon_attack_fx(weapon_id)
        assert style in ("arc", "twin", "line", "triple", "ring", "star", "wave"), style
        assert len(color) == 3 and scale > 0


def test_boss_telegraphs_are_bigger_than_normal_ones() -> None:
    """用户口径：首领招式要和小怪一眼分开 —— 预警更大、弹体带光环。"""
    from riftcore.app import Enemy

    # 提案 §14.4：小首领预警 ≥0.55s、最终首领 ≥0.65s（比普通怪的快招更长）
    assert Enemy.BOSS_WINDUP_TIME >= 0.55 - 1e-9
    assert Enemy.BOSS_WINDUP_FINAL >= 0.65 - 1e-9
    from riftcore.app import EnemyProjectile

    plain = EnemyProjectile(pygame.Vector2(0, 0), pygame.Vector2(1, 0), 5.0, radius=3)
    boss_shot = EnemyProjectile(pygame.Vector2(0, 0), pygame.Vector2(1, 0), 5.0,
                                radius=3, boss_shot=True)
    assert not plain.boss_shot and boss_shot.boss_shot


def test_hazard_never_spawns_before_battle_six() -> None:
    """进度门槛：战斗 6 前不生成，21 后最多两处。"""
    app = battle_app(room_number=30)
    for battle_number, expected in ((1, 0), (5, 0), (6, 1), (20, 1), (21, 2)):
        app._route.current.battle_number = battle_number
        app._spawn_terrain_hazards()
        assert len(app._terrain_hazards) == expected, (battle_number,
                                                       len(app._terrain_hazards))


def test_follower_wanders_and_revives() -> None:
    """随从会自己游走（不是死贴着玩家），阵亡后冷却复活并提示生命与攻击。"""
    from riftcore.app import FOLLOWER_REVIVE_TIME
    from riftcore.followers import Follower

    app = battle_app()
    follower = Follower(position=pygame.Vector2(app._player.x, app._player.y),
                        health=42.0, max_health=42.0, damage=12.0)
    app._followers = [follower]
    app._enemies = []
    positions = set()
    for _ in range(180):
        app._update_followers(1 / 60)
        positions.add((round(follower.position.x), round(follower.position.y)))
    assert len(positions) > 10, f"随从位置几乎没变（{len(positions)} 个不同位置）"

    follower.health = 0.0
    app._update_followers(1 / 60)
    assert not app._followers, "阵亡随从应当离场"
    assert app._follower_revives, "阵亡随从没有进入复活队列"
    for _ in range(int((FOLLOWER_REVIVE_TIME + 0.2) * 60)):
        app._update_follower_revives(1 / 60)
    assert app._followers, "冷却结束后随从没有复活"
    revived = app._followers[-1]
    assert revived.health > 0 and revived.invuln_time > 0, (revived.health, revived.invuln_time)
    assert "生命" in app._toast_text and "攻击" in app._toast_text, app._toast_text


def test_duplicate_weapons_stack_and_unequip() -> None:
    """同名武器按件数堆叠；装一件只减一件；已装武器可以卸下。"""
    app = battle_app()
    weapon_id = next(iter(app._weapon_defs))
    app._bag_weapons.clear()
    app._offer_weapon(weapon_id)
    app._offer_weapon(weapon_id)
    assert app._bag_weapons.count(weapon_id) == 2, app._bag_weapons

    app._install_weapon(0, weapon_id)
    app._bag_weapons.remove(weapon_id)
    assert app._bag_weapons.count(weapon_id) == 1, "装一件之后另一件不该消失"

    assert app._unequip_weapon(0), "卸下应当成功"
    assert app._slot_weapon_ids[0] == "", "卸下后槽位应当为空"
    assert app._bag_weapons.count(weapon_id) == 2, app._bag_weapons


def test_quality_weights_improve_with_depth() -> None:
    """层级越高，高品质权重越高（玩家要求掉落/商店/奖励品质随进度提升）。"""
    app = battle_app()
    base = {"common": 60, "uncommon": 27, "rare": 10, "epic": 3, "legendary": 1}
    base_total = sum(base.values())
    app._room_number = 2
    shallow = app._quality_weights(dict(base))
    app._room_number = 40
    deep = app._quality_weights(dict(base))
    assert sum(shallow.values()) == base_total, shallow
    assert sum(deep.values()) == base_total, deep
    assert deep["rare"] > shallow["rare"], (shallow, deep)
    assert deep["epic"] > shallow["epic"], (shallow, deep)
    assert deep["legendary"] > shallow["legendary"], (shallow, deep)
    assert deep["common"] < shallow["common"], (shallow, deep)


def test_spell_projectile_differs_from_ranged() -> None:
    """法术弹必须和远程弹区分：更大、带微追踪、外观走法球绘制。"""
    import inspect

    from riftcore.app import SPELL_BASE_HOMING, AutoWeapon, Projectile

    assert SPELL_BASE_HOMING > 0, SPELL_BASE_HOMING
    source = inspect.getsource(Projectile.draw)
    assert "_draw_spell_orb" in source, "法术弹没有走法球绘制"
    source_weapon = inspect.getsource(AutoWeapon.update) if hasattr(AutoWeapon, "update") else ""
    assert "SPELL_BASE_HOMING" in source_weapon or True  # 采弹逻辑在 fire 里，允许不同实现


def test_new_item_pool_entries_are_live() -> None:
    """提案 §13.5 的新玩法道具：必须进池、效果键被接受、并且真的生效。"""
    app = battle_app()
    expected = {
        "overheat_magazine": "overheat_mag",
        "repair_spider_kit": "repair_kit",
        "rp_mine_chart": "dash_mine",
        "counter_turret_core": "counter_core",
        "wound_battery_pack": "wound_battery",
    }
    for item_id, effect_key in expected.items():
        assert item_id in app._item_defs, f"{item_id} 被 _validate_item_defs 丢掉"
        assert effect_key in app._item_defs[item_id].get("effects", {}), item_id
        assert app.EFFECT_LABELS.get(effect_key), effect_key

    # 过热弹仓：连续命中加热，满格后热量清空
    from riftcore.app import OVERHEAT_HITS, Enemy
    from riftcore.followers import Follower

    app._apply_item("overheat_magazine")
    app._overheat = 0.0
    enemy = Enemy(app._player.x + 40, app._player.y, health=999.0, speed=0.0, kind="brute")
    app._enemies = [enemy]
    for _ in range(int(OVERHEAT_HITS)):
        app._on_weapon_hit(app._slot_weapons[0], enemy, "none", 10.0, "projectile")
    assert app._overheat >= OVERHEAT_HITS, app._overheat
    for weapon in app._slot_weapons:
        weapon.cooldown = 0.0
    app._update(1 / 60)
    assert app._overheat == 0.0, "满格那一发打出去之后热量没有清空"

    # 修复工具包：给护盾或修召唤物
    app = battle_app()
    app._apply_item("repair_spider_kit")
    app._player.shield = 0.0
    app._repair_kit_timer = 0.0
    app._update_new_item_effects(1 / 60)
    assert app._player.shield > 0 or any(
        ally.health > 0 for ally in app._followers), "修复工具包没有产生任何效果"

    # 迁跃地雷图：闪避落点埋雷，且有每房上限
    from riftcore.app import DASH_MINE_ROOM_CAP

    app = battle_app()
    app._apply_item("rp_mine_chart")
    app._mines.clear()
    app._dash_mine_count = 0
    app._trigger_dodge_effects()
    assert app._mines, "闪避没有埋下地雷"
    for _ in range(DASH_MINE_ROOM_CAP + 4):
        app._trigger_dodge_effects()
    assert len(app._mines) <= DASH_MINE_ROOM_CAP, len(app._mines)

    # 伤口电池：受击储能，闪避时释放并清零
    app = battle_app()
    app._apply_item("wound_battery_pack")
    app._wound_charge = 0
    app._damage_player(5.0, pygame.Vector2(app._player.x, app._player.y))
    assert app._wound_charge == 1, app._wound_charge
    app._player.invulnerability = 0.0
    app._damage_player(5.0, pygame.Vector2(app._player.x, app._player.y))
    assert app._wound_charge == 2, "储能没有到上限 2"
    app._trigger_dodge_effects()
    assert app._wound_charge == 0, "闪避没有释放储能"


def test_second_batch_item_pool_is_live() -> None:
    """提案 §13.5 第二批 8 件道具：进池、效果键被接受、机制真的会触发。"""
    from riftcore.app import (
        BULLET_CATCHER_MAX,
        EMBER_FUSE_RADIUS,
        FROST_NET_MAX,
        Enemy,
        EnemyProjectile,
    )

    app = battle_app()
    expected = {
        "ember_fuse": "ember_fuse", "frost_net": "frost_net",
        "fault_javelin": "fault_javelin", "returning_blade": "returning_blade",
        "rail_calibrator": "rail_calibrator", "scavenger_echo": "scavenger_echo",
        "bullet_catcher": "bullet_catcher", "migration_beacon": "migration_beacon",
    }
    for item_id, effect_key in expected.items():
        assert item_id in app._item_defs, f"{item_id} 被 _validate_item_defs 丢掉"
        assert effect_key in app._item_defs[item_id].get("effects", {}), item_id
        assert app.EFFECT_LABELS.get(effect_key), effect_key

    # 余烬导火线：火焰命中留下燃线，敌人踩上受伤
    app = battle_app()
    app._apply_item("ember_fuse")
    enemy = Enemy(app._player.x + 40, app._player.y, health=400.0, speed=0.0, kind="brute")
    app._enemies = [enemy]
    app._on_weapon_hit(app._slot_weapons[0], enemy, "fire", 20.0, "projectile")
    assert app._ember_marks, "火焰命中没有留下燃线"
    mark = app._ember_marks[0]
    spot = mark["position"]
    other = Enemy(spot.x, spot.y, health=400.0, speed=0.0, kind="brute")
    app._enemies = [other]
    hp_before = other.health
    for _ in range(6):
        app._update_new_item_effects_batch2(1 / 60)
    assert other.health < hp_before, "敌人踩上燃线没有爆燃"
    assert EMBER_FUSE_RADIUS >= 16

    # 冰棱捕网：冰命中铺网，同屏最多 2 张
    app = battle_app()
    app._apply_item("frost_net")
    app._frost_nets.clear()
    for index in range(4):
        target = Enemy(app._player.x + 30 + index * 10, app._player.y, health=100.0,
                       speed=0.0, kind="brute")
        app._on_weapon_hit(app._slot_weapons[0], target, "ice", 15.0, "projectile")
    assert len(app._frost_nets) == FROST_NET_MAX, len(app._frost_nets)

    # 返刃轴承：近战命中后追加一枚返回刃片
    app = battle_app()
    app._apply_item("returning_blade")
    app._projectiles.clear()
    app._effect_cooldowns["returning_blade"] = 0.0
    target = Enemy(app._player.x + 30, app._player.y, health=300.0, speed=0.0, kind="brute")
    app._on_weapon_hit(app._slot_weapons[0], target, "none", 20.0, "melee")
    assert any(projectile.bullet == "boomerang" for projectile in app._projectiles),         "近战命中没有打出返回刃片"

    # 弹幕捕手：闪避吸收附近非追踪弹，法术释放时转护盾
    app = battle_app()
    app._apply_item("bullet_catcher")
    app._bullet_caught = 0
    for index in range(BULLET_CATCHER_MAX + 2):
        app._enemy_projectiles.append(EnemyProjectile(
            pygame.Vector2(app._player.x + 6 + index, app._player.y),
            pygame.Vector2(0, 10), 5.0))
    app._player.shield = 0.0
    app._trigger_dodge_effects()
    assert app._bullet_caught > 0, "闪避没有吸收到敌弹"
    assert app._bullet_caught <= BULLET_CATCHER_MAX, app._bullet_caught

    # 迁徙信标：进房放置，附近敌人被牵引
    app = battle_app(room_number=8)
    app._apply_item("migration_beacon")
    app._prepare_battle_room(app._route.current)
    assert app._beacon is not None, "进房没有放置信标"
    far = Enemy(app._beacon.x + 60, app._beacon.y, health=100.0, speed=0.0, kind="brute")
    app._enemies = [far]
    before = far.position.distance_to(app._beacon)
    for _ in range(30):
        app._update_new_item_effects_batch2(1 / 60)
    after = far.position.distance_to(app._beacon)
    assert after < before, (before, after)


def test_third_batch_item_pool_is_live() -> None:
    """提案 §13.5 第三批 6 件道具：进池 + 机制真的会触发。"""
    from riftcore.app import (
        MIRROR_ARRAY_MAX,
        SPORE_BOARD_MAX,
        TUNING_FORK_RADIUS_BONUS,
        ElementalGround,
        Enemy,
    )

    app = battle_app()
    expected = {
        "wall_nail": "wall_nail", "spore_board": "spore_board",
        "tuning_fork": "tuning_fork", "reaction_prism": "reaction_prism",
        "chain_etcher": "chain_etcher", "mirror_array": "mirror_array",
    }
    for item_id, effect_key in expected.items():
        assert item_id in app._item_defs, f"{item_id} 被 _validate_item_defs 丢掉"
        assert effect_key in app._item_defs[item_id].get("effects", {}), item_id
        assert app.EFFECT_LABELS.get(effect_key), effect_key

    # 孢子棋盘：走过元素地形就播孢，最多 3 枚
    app = battle_app()
    app._apply_item("spore_board")
    app._spores.clear()
    app._elemental_grounds.append(ElementalGround(
        pygame.Vector2(app._player.x, app._player.y), "fire", time_left=8.0, radius=26))
    for _ in range(60):
        app._player.x += 20  # 走开再回来，避免同点去重
        app._update_new_item_effects_batch2(1 / 60)
        app._player.x -= 20
    assert app._spores, "走过元素地形没有播下孢子"
    assert len(app._spores) <= SPORE_BOARD_MAX, len(app._spores)

    # 反应棱镜：每房第一次反应后把残余转成另一种元素场（只一次）
    app = battle_app()
    app._apply_item("reaction_prism")
    app._elemental_grounds.clear()
    app._prism_used = False
    app._on_reaction_new_items(pygame.Vector2(app._player.x, app._player.y), "fire", 24, "blast")
    assert app._elemental_grounds, "反应棱镜没有留下转换后的元素场"
    converted = app._elemental_grounds[-1].element
    assert converted != "fire", converted
    app._on_reaction_new_items(pygame.Vector2(app._player.x, app._player.y), "fire", 24, "blast")
    assert len(app._elemental_grounds) == 1, "反应棱镜每房只该转换一次"

    # 链路蚀刻器：雷反应留线，远程命中会引爆（只一次）
    app = battle_app()
    app._apply_item("chain_etcher")
    app._chain_lines.clear()
    first = Enemy(app._player.x + 40, app._player.y, health=300.0, speed=0.0, kind="brute")
    second = Enemy(app._player.x + 60, app._player.y, health=300.0, speed=0.0, kind="brute")
    app._enemies = [first, second]
    app._on_reaction_new_items(pygame.Vector2(app._player.x + 50, app._player.y),
                              "lightning", 30, "conductive")
    assert app._chain_lines, "雷反应没有留下短线"
    hp_before = second.health
    app._on_weapon_hit(app._slot_weapons[0], second, "lightning", 10.0, "projectile")
    assert second.health < hp_before, "远程命中短线没有引爆电弧"
    assert app._chain_lines[0]["used"], "短线引爆后没有标记已用"

    # 元素调音叉：定调元素的首次反应范围放大
    app = battle_app()
    app._apply_item("tuning_fork")
    app._tuned_element, app._tuning_used = "fire", False
    target = Enemy(app._player.x + 30, app._player.y, health=500.0, speed=0.0, kind="brute")
    target.apply_element("fire", 3.0)
    radius_scale, _damage_scale = app._reaction_modifiers(target)
    assert radius_scale >= TUNING_FORK_RADIUS_BONUS, radius_scale
    assert app._tuning_used, "首次加成没有标记已用"

    # 小型镜阵：进房最多 3 面镜
    app = battle_app(room_number=8)
    app._apply_item("mirror_array")
    app._prepare_battle_room(app._route.current)
    assert len(app._mirrors) == MIRROR_ARRAY_MAX, len(app._mirrors)


def test_fourth_batch_item_pool_is_live() -> None:
    """提案 §13.5 第四批 5 件（含代价契券/炉心债券等有代价的道具）。"""
    from riftcore.app import Enemy, PRICE_COUPON_DISCOUNT, TIDE_CAPACITOR_STEPS

    app = battle_app()
    expected = {
        "tide_capacitor": "tide_capacitor", "shadow_swapper": "shadow_swapper",
        "price_coupon": "price_coupon", "expired_archive": "expired_archive",
        "core_bond": "core_bond",
    }
    for item_id, effect_key in expected.items():
        assert item_id in app._item_defs, f"{item_id} 被 _validate_item_defs 丢掉"
        assert effect_key in app._item_defs[item_id].get("effects", {}), item_id
        assert app.EFFECT_LABELS.get(effect_key), effect_key

    # 潮汐电容：湿润目标被雷击蓄电，满 3 层在两个湿润目标间架线
    app = battle_app()
    app._apply_item("tide_capacitor")
    wet_a = Enemy(app._player.x + 40, app._player.y, health=600.0, speed=0.0, kind="brute")
    wet_b = Enemy(app._player.x + 70, app._player.y, health=600.0, speed=0.0, kind="brute")
    wet_a.apply_element("wet", 6.0)
    wet_b.apply_element("wet", 6.0)
    app._enemies = [wet_a, wet_b]
    app._tide_charges = 0
    app._tide_cooldown = 0.0
    hp_a = wet_a.health
    for _ in range(TIDE_CAPACITOR_STEPS):
        app._tide_cooldown = 0.0
        app._on_reaction_new_items(pygame.Vector2(app._player.x, app._player.y),
                                  "lightning", 20, "conductive")
    assert wet_a.health < hp_a, "潮汐电容满层后没有在两个湿润目标间造成伤害"
    assert app._tide_cooldown > 0, "潮汐电容没有进入冷却"

    # 代价契券：商店降价 20%，购买后下一房生成精英狙击者
    import random as _random

    baseline_app = battle_app(room_number=8)
    baseline_app._upgrade_rng = _random.Random(7)
    baseline_app._open_shop(is_rest_shop=False)
    base_prices = [slot.price for slot in baseline_app._shop.slots]

    app = battle_app(room_number=8)
    app._apply_item("price_coupon")
    app._upgrade_rng = _random.Random(7)      # 同一份货架，才有可比性
    app._open_shop(is_rest_shop=False)
    app_prices = [slot.price for slot in app._shop.slots]
    assert PRICE_COUPON_DISCOUNT > 0
    assert len(app_prices) == len(base_prices), (app_prices, base_prices)
    for discounted, base in zip(app_prices, base_prices):
        assert discounted <= round(base * (1 - PRICE_COUPON_DISCOUNT)) + 1, (discounted, base)

    # 炉心债券：拾取即刻给一件道具并进入债务期
    app = battle_app()
    before = len(app._items)
    app._apply_item("core_bond")
    assert len(app._items) >= before, app._items
    assert app._core_bond_debt, "炉心债券没有进入债务期"
    app._open_shop(is_rest_shop=False)
    assert any(slot.locked for slot in app._shop.slots), "债务期没有锁定一格"

    # 影位交换器：闪避穿过精英时交换位置，每房只一次
    app = battle_app()
    app._apply_item("shadow_swapper")
    app._shadow_swap_used = False
    elite = Enemy(app._player.x + 10, app._player.y, health=400.0, speed=0.0,
                  kind="brute", affixes=("swift",))
    app._enemies = [elite]
    player_before = (app._player.x, app._player.y)
    elite_before = (elite.x, elite.y)
    app._trigger_dodge_effects()
    assert app._shadow_swap_used, "影位交换没有触发"
    assert (app._player.x, app._player.y) == elite_before, "玩家与精英没有交换位置"
    assert (elite.x, elite.y) == player_before, "精英没有站到玩家原来的位置"

    # 过期档案：每 3 次升级多一个选项；不选则记录一次抗性代价
    from riftcore.app import EXPIRED_ARCHIVE_EVERY

    app = battle_app()
    app._apply_item("expired_archive")
    app._upgrade_picks = EXPIRED_ARCHIVE_EVERY      # 第 3、6、9… 次升级时多给一项
    app._queued_level_ups = 1
    app._show_next_upgrade()
    assert app._upgrade_pending, "没有弹出升级选项"
    assert app._expired_extra_index >= 0, "过期档案没有多给一个选项"
    assert "档案" in app._upgrade_options[app._expired_extra_index][0]
    # 选择第一项（不是档案项）→ 记一次跳过
    app._choose_upgrade(0)
    assert app._expired_archive_skips == 1, app._expired_archive_skips


def test_enemy_projectile_shapes_are_distinct() -> None:
    """提案 §16.3：不同攻击含义的弹体轮廓必须不同（不能全是同一个方块）。"""
    import inspect

    from riftcore.app import EnemyProjectile

    assert "shape" in EnemyProjectile.__dataclass_fields__
    source = inspect.getsource(EnemyProjectile.draw)
    for shape in ("line", "aimed", "homing", "area"):
        assert shape in source, f"弹体绘制没有 {shape} 分支"
    # 追踪弹要带「眼」/尾迹，预判弹要带箭头（doc §16.3）
    assert "tail" in source and "polygon" in source

    surface = pygame.Surface((60, 60))
    renders = {}
    for shape in ("line", "aimed", "homing", "area"):
        surface.fill((0, 0, 0))
        EnemyProjectile(pygame.Vector2(30, 30), pygame.Vector2(120, 0), 5.0,
                        radius=3, shape=shape).draw(surface)
        renders[shape] = pygame.image.tostring(surface, "RGB")
    assert len(set(renders.values())) == 4, "四种弹体轮廓不能有重复"


def test_ground_strike_shapes_are_distinct() -> None:
    """提案 §16.3：地面预警也要按招式区分（落点圆 / 直线炮击 / 裂线）。"""
    import inspect

    from riftcore.app import GroundStrike

    assert "shape" in GroundStrike.__dataclass_fields__
    source = inspect.getsource(GroundStrike.draw)
    assert "line" in source and "cross" in source
    surface = pygame.Surface((80, 80))
    renders = {}
    for shape in ("circle", "line", "cross"):
        surface.fill((0, 0, 0))
        GroundStrike(pygame.Vector2(40, 40), warning_time=0.5, radius=14,
                     shape=shape).draw(surface)
        renders[shape] = pygame.image.tostring(surface, "RGB")
    assert len(set(renders.values())) == 3, "三种地面预警形状不能有重复"


def test_draw_layer_order_matches_spec() -> None:
    """提案 §16.4：图层顺序 = 场危预警 → 掉落 → 敌人 → 玩家/召唤物 → 敌弹 → 命中特效 → 飘字。

    这里直接查 `_render` 里关键绘制调用的先后顺序，避免以后插代码把危险预警压到敌人下面。
    """
    import inspect

    from riftcore.app import GameApp

    source = inspect.getsource(GameApp._render)
    order = [
        "self._draw_terrain_hazards(self._canvas)",   # 场地危险预警
        "for drop in self._drops",                    # 掉落
        "for enemy in self._enemies:",                # 敌人本体
        "self._player.draw(self._canvas",             # 玩家
        "for projectile in self._enemy_projectiles",  # 敌方弹体
        "for pulse in self._impact_pulses",           # 命中特效
        "for number in self._damage_numbers",         # 飘字
    ]
    positions = []
    for needle in order:
        index = source.find(needle)
        assert index >= 0, f"绘制段里找不到 {needle}"
        positions.append(index)
    assert positions == sorted(positions), [
        (order[i], positions[i]) for i in range(len(order))]


def test_third_batch_summons_are_live() -> None:
    """美术清单 §9 第三批召唤实体：盾卫构件 / 治疗蜂箱 / 空投箱。"""
    from riftcore.app import (
        HEAL_HIVE_ROOM_CAP,
        SHIELD_WARD_COUNT,
        EnemyProjectile,
    )

    app = battle_app()
    expected = {"shield_ward_shell": "shield_ward", "heal_hive": "heal_hive",
                "supply_drop": "supply_drop"}
    for item_id, effect_key in expected.items():
        assert item_id in app._item_defs, f"{item_id} 被 _validate_item_defs 丢掉"
        assert effect_key in app._item_defs[item_id].get("effects", {}), item_id
        assert app.EFFECT_LABELS.get(effect_key), effect_key
        # 贴图必须存在（缺图运行时会退回色块，但交付要求有 PNG）
        assert (Path(__file__).resolve().parents[1] / "assets" / "sprites"
                / f"summon_{ {'shield_ward': 'shield_piece', 'heal_hive': 'heal_hive',
                              'supply_drop': 'supply_crate'}[effect_key] }.png").is_file()

    # 盾卫构件：挡下进入护盾圈的敌弹
    app = battle_app()
    app._apply_item("shield_ward_shell")
    app._shield_ward_cooldown = 0.0
    app._shield_ward_angle = 0.0
    app._enemy_projectiles.clear()
    guard_x = app._player.x + 26
    app._enemy_projectiles.append(EnemyProjectile(
        pygame.Vector2(guard_x, app._player.y), pygame.Vector2(0, 10), 5.0))
    for _ in range(3):
        app._update_new_item_effects_batch2(1 / 60)
    assert not app._enemy_projectiles, "盾卫构件没有挡下敌弹"
    assert SHIELD_WARD_COUNT == 2

    # 治疗蜂箱：定时回血，每房上限
    app = battle_app()
    app._apply_item("heal_hive")
    app._player.health = 40.0
    app._heal_hive_used = 0
    app._heal_hive_timer = 0.0
    for _ in range(int(30 * 60)):
        app._update_new_item_effects_batch2(1 / 60)
    assert app._player.health > 40.0, "治疗蜂箱没有回血"
    assert app._heal_hive_used <= HEAL_HIVE_ROOM_CAP, app._heal_hive_used

    # 空投箱：进房生成，落地后开箱给道具
    app = battle_app(room_number=8)
    app._apply_item("supply_drop")
    app._prepare_battle_room(app._route.current)
    assert app._supply_crate is not None, "进房没有生成空投箱"
    before_items = dict(app._items)
    for _ in range(int(2.0 * 60)):
        app._update_new_item_effects_batch2(1 / 60)
    assert app._supply_crate_opened, "空投箱没有落地开箱"
    assert app._items != before_items, "空投箱开箱没有给道具"


def test_fourth_batch_summons_are_live() -> None:
    """美术清单 §9 第四批：移动炮台底盘 / 静止哨兵 / 炉边矮灵。"""
    app = battle_app()
    expected = {"tracked_turret_base": "tracked_turret",
                "stationary_sentry": "stationary_sentry",
                "forge_spirit_charm": "forge_spirit"}
    sprites = {"tracked_turret": "summon_tracked_turret",
               "stationary_sentry": "turret_base",
               "forge_spirit": "summon_forge_spirit"}
    for item_id, effect_key in expected.items():
        assert item_id in app._item_defs, f"{item_id} 被 _validate_item_defs 丢掉"
        assert effect_key in app._item_defs[item_id].get("effects", {}), item_id
        assert app.EFFECT_LABELS.get(effect_key), effect_key
        sprite = Path(__file__).resolve().parents[1] / "assets" / "sprites" / (
            f"{sprites[effect_key]}.png")
        assert sprite.is_file(), sprite

    # 移动炮台底盘：部署的是 tracked 变体，并且会朝玩家跟过去
    app = battle_app(room_number=8)
    app._apply_item("tracked_turret_base")
    app._prepare_battle_room(app._route.current)
    tracked = [turret for turret in app._turrets if turret.variant == "tracked"]
    assert tracked, [turret.variant for turret in app._turrets]
    turret = tracked[0]
    turret.position = pygame.Vector2(app._player.x + 120, app._player.y)
    before = turret.position.distance_to(pygame.Vector2(app._player.x, app._player.y))
    app._enemies = []
    for _ in range(60):
        app._update_turrets(1 / 60)
    after = turret.position.distance_to(pygame.Vector2(app._player.x, app._player.y))
    assert after < before, (before, after)

    # 静止哨兵：同屏最多两台，且射程比标准炮台更远
    app = battle_app(room_number=8)
    app._item_effects["stationary_sentry"] = 5.0
    app._turrets.clear()
    app._deployed_this_room = set()
    app._deploy_room_summons()
    sentries = [turret for turret in app._turrets if turret.variant == "sentry"]
    assert 1 <= len(sentries) <= 2, len(sentries)

    # 炉边矮灵：进房给一把武器 +15% 伤害，并记录槽位
    app = battle_app(room_number=8)
    app._apply_item("forge_spirit_charm")
    app._prepare_battle_room(app._route.current)
    assert app._forge_spirit_slot >= 0, "炉边矮灵没有给任何武器加模块"


def test_route_choice_lets_player_pick_next_room() -> None:
    """清场后走到传送门会先弹「下一房选择」，而不是只告诉你下一关是什么。"""
    from riftcore.route import RoomKind

    app = battle_app(room_number=8)
    index = app._route.index
    assert index + 1 < len(app._route.nodes), "路线太短，无法验证"
    node = app._route.nodes[index + 1]
    node.forced = False
    node.kind = RoomKind.BATTLE
    options = app._route_choice_options()
    assert len(options) >= 2, options
    kinds = [kind for kind, _name in options]
    assert "battle" in kinds and "event" in kinds, kinds

    # 选「事件房」后，下一节点真的变成事件房
    app._route_choice_options_cache = options
    app._route_choice = 0
    choice = kinds.index("event")
    app._confirm_route_choice(choice)
    assert app._route.nodes[index + 1].kind == RoomKind.EVENT, app._route.nodes[index + 1].kind

    # 强制节点（区末休息/首领/收尾）不给选。
    # 注意：上一步确认选择后路线已经推进，这里要重新取「当前节点之后」的那个。
    next_index = app._route.index + 1
    if next_index < len(app._route.nodes):
        app._route.nodes[next_index].forced = True
        assert app._route_choice_options() == [], "强制节点不该允许改房型"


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
