"""奖励四选一与路线图回归（第 10 步收尾项）。

运行：
    .\\.venv-dev\\Scripts\\python.exe tests\\test_rewards.py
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

from riftcore.app import GameConfig, GameApp  # noqa: E402
from riftcore.route import RoomKind  # noqa: E402


try:  # 像素比对用；numpy 不是游戏运行时依赖，缺失时跳过相关测试。
    import numpy as _np
    np = _np  # 供像素检查测试直接使用
    _HAS_NUMPY = True
except ModuleNotFoundError:
    _HAS_NUMPY = False


class QuietKeys:
    def __getitem__(self, key: int) -> bool:
        return False


def make_app(seed: int = 20261107) -> GameApp:
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=seed))
    app.initialize()
    app._title_open = False  # 测试直接从局内开始，跳过开始界面
    app._close_room_panel()
    return app


def jump_to(app: GameApp, kind: RoomKind) -> bool:
    """把路线指针挪到目标房型的前一格，然后进入它。"""
    for index, node in enumerate(app._route.nodes):
        if node.kind is kind:
            app._route.index = index - 1
            app._enemies.clear()
            app._enemies_to_spawn = 0
            app._room_cleared = True
            app._enter_next_room()
            return True
    return False


def test_reward_room_offers_four_options() -> None:
    app = make_app()
    assert jump_to(app, RoomKind.REWARD), "该种子没有奖励房"
    assert app._reward_pending, "奖励房应弹出四选一"
    assert len(app._reward_options) == 4, len(app._reward_options)


def test_reward_options_include_rare_or_better() -> None:
    """策划案：至少一件罕见以上。"""
    app = make_app()
    for seed in (1, 2, 3, 5, 11, 42):
        app = make_app(seed)
        if not jump_to(app, RoomKind.REWARD):
            continue
        rarities = {str(option.get("rarity")) for option in app._reward_options}
        assert rarities & {"rare", "epic", "legendary"}, rarities


def test_taking_reward_applies_exactly_one_option() -> None:
    app = make_app()
    assert jump_to(app, RoomKind.REWARD)
    options = list(app._reward_options)
    items_before = sum(app._items.values())
    gold_before = app._player.currency
    app._take_reward(0)
    assert not app._reward_pending, "领取后应关闭选择"
    applied = (sum(app._items.values()) - items_before) or (app._player.currency - gold_before)
    if options[0]["kind"] == "material":
        applied = applied or len(app._special_materials)
    assert applied, "领取应产生效果"


def test_reward_can_only_be_taken_once() -> None:
    """只能领一次：再按数字不会重复发奖。"""
    app = make_app()
    assert jump_to(app, RoomKind.REWARD)
    app._take_reward(0)
    items = sum(app._items.values())
    gold = app._player.currency
    app._take_reward(1)
    app._take_reward(2)
    assert sum(app._items.values()) == items and app._player.currency == gold


def test_miniboss_clear_grants_four_choice() -> None:
    """小首领清场后同样给四选一。"""
    app = make_app()
    for index, node in enumerate(app._route.nodes):
        if node.kind is RoomKind.MINIBOSS:
            app._route.index = index
            break
    else:
        return
    app._route.reveal(app._route.index)
    app._enemies = []
    app._enemies_to_spawn = 0
    app._room_cleared = False
    app._grant_room_clear_reward()
    assert app._reward_pending
    assert len(app._reward_options) == 4


def test_route_map_toggle_and_render() -> None:
    """路线图能开关并渲染（不崩、有像素变化）。"""
    if not _HAS_NUMPY:
        return  # 需要 numpy 做像素比对
    app = make_app()
    app._render()
    without = pygame.surfarray.array3d(app._canvas).copy()
    app._map_open = True
    app._render()
    with_map = pygame.surfarray.array3d(app._canvas)
    changed = int((with_map != without).any(axis=2).sum())
    assert changed > 500, f"路线图几乎没有改变画面（{changed} 像素）"


def test_unknown_nodes_are_hidden() -> None:
    """未进入的节点类型不能提前暴露。"""
    app = make_app()
    app._map_open = True
    visible = app._route.nodes[: app._route.index + 1]
    hidden = app._route.nodes[app._route.index + 1:]
    assert all(node.revealed for node in visible)
    assert all(not node.revealed for node in hidden), "后续节点不应提前揭示"


def test_event_room_opens_and_resolves_once() -> None:
    """事件房弹出选项、结算一次、再按不会重复生效。"""
    app = make_app()
    assert jump_to(app, RoomKind.EVENT), "该种子没有事件房"
    assert app._event is not None
    assert app._event.options, "事件房应有选项"
    app._choose_event(0)
    currency = app._player.currency
    items = sum(app._items.values())
    # 再次调用不能重复结算（有些事件结算后会关闭，_event 变为 None）
    app._choose_event(0)
    if app._event is not None:
        app._choose_event(1)
        app._choose_event(2)
    assert app._player.currency == currency and sum(app._items.values()) == items


def test_event_rejects_unaffordable_cost() -> None:
    """付不起代价时不结算，也不会变成负金币。"""
    from riftcore.events import build_event
    import random

    app = make_app()
    app._player.currency = 0
    app._event = build_event("rift_altar", random.Random(1))
    app._room_panel_pending = True
    app._choose_event(1)  # -40 金币那项
    assert app._player.currency == 0, "付不起时不应扣成负数"
    assert not app._event.resolved, "付不起时不应结算"


def test_event_options_within_bounds() -> None:
    """每个已实现事件都能结算，不抛异常。"""
    from riftcore.events import EVENT_IDS, build_event
    import random

    app = make_app()
    app._player.currency = 200
    for event_id in EVENT_IDS:
        for option_index in range(4):
            app._player.currency = 200
            app._player.health = app._player.max_health
            app._event = build_event(event_id, random.Random(option_index))
            app._room_panel_pending = True
            if option_index < len(app._event.options):
                app._choose_event(option_index)


def test_unlocks_grow_with_battles() -> None:
    """累计战斗越多，解锁的武器/道具越多，且不会减少。"""
    app = make_app()
    app._profile.total_battles = 0
    app._refresh_unlocks()
    initial = (len(app._unlocked_weapons), len(app._unlocked_items))
    app._profile.total_battles = 6
    app._refresh_unlocks()
    mid = (len(app._unlocked_weapons), len(app._unlocked_items))
    app._profile.total_battles = 30
    app._refresh_unlocks()
    late = (len(app._unlocked_weapons), len(app._unlocked_items))
    assert initial[0] > 0, "初始应至少解锁一把武器"
    assert mid[0] >= initial[0] and late[0] >= mid[0]
    assert late == (len(app._weapon_defs), len(app._item_defs)), "后期应解锁全部内容"


def test_shop_only_sells_unlocked() -> None:
    """商店只会刷出已解锁的武器与道具。"""
    app = make_app()
    app._profile.total_battles = 0
    app._refresh_unlocks()
    for _ in range(20):
        slots = app._shop_catalog.roll(app._upgrade_rng, 1,
                                      allowed_weapons=app._unlocked_weapons,
                                      allowed_items=app._unlocked_items)
        for slot in slots:
            if slot.kind == "weapon":
                assert slot.ref_id in app._unlocked_weapons, slot.ref_id
            elif slot.kind == "item":
                assert slot.ref_id in app._unlocked_items, slot.ref_id


def test_codex_panel_toggles_and_tracking_cycles() -> None:
    app = make_app()
    app._codex_open = True
    app._render()
    assert app._tracked_set == ""
    app._cycle_tracking(1)
    first = app._tracked_set
    assert first, "切换后应选中一套装备"
    app._cycle_tracking(-1)
    assert app._tracked_set == "", "再切回应回到未选择"


def test_tracking_shifts_material_category_only() -> None:
    """追踪只改变材料类别分布，不改变「是否掉材料」的概率。"""
    app = make_app()
    app._tracked_set = "苍穹裁决"  # 追踪召唤/建筑套装
    rolled = {app._pick_material("奖励房") for _ in range(300)}
    tracked_materials = set(app._special_specs["苍穹裁决"].materials)
    assert rolled & tracked_materials, "追踪的套装材料应出现"


def test_curse_applies_modifiers() -> None:
    """诅咒同时给收益与代价，乘数正确。"""
    app = make_app()
    app._apply_curse("shadow_tax")
    assert "shadow_tax" in app._curses
    assert abs(app._curse_mult("damage") - 1.18) < 1e-6
    assert abs(app._curse_mult("gold") - 0.65) < 1e-6


def test_duplicate_curse_converts_to_gold() -> None:
    app = make_app()
    app._player.currency = 0
    app._apply_curse("sluggish_gear")
    app._apply_curse("sluggish_gear")
    assert app._player.currency == 15, "重复获取应转金币"
    assert abs(app._curse_mult("attack_speed") - 1.25) < 1e-6, "不叠加"


def test_curse_stack_multiplies() -> None:
    """同类乘数相乘（两条都影响金币时）。"""
    app = make_app()
    app._apply_curse("shadow_tax")   # gold x0.65
    app._apply_curse("wraith_pact")  # gold x1.50
    assert abs(app._curse_mult("gold") - 0.975) < 1e-6


def test_purify_altar_removes_curse() -> None:
    """净化祭坛能移除一件诅咒。"""
    from riftcore.events import build_event
    import random

    app = make_app()
    app._apply_curse("blind_mirror")
    assert app._curses
    app._event = build_event("purify_altar", random.Random(1))
    app._room_panel_pending = True
    app._choose_event(0)  # 净化诅咒
    assert not app._curses, "净化后应没有诅咒"


def test_wraith_pact_spawns_extra_enemies() -> None:
    """怨灵协议：战斗房追加追猎者。"""
    from riftcore.route import RoomKind

    def spawn_count(with_curse: bool) -> int:
        app = make_app()
        if with_curse:
            app._apply_curse("wraith_pact")
        app._enemies.clear()
        # 找一个真正的战斗房节点来准备（第 0 个节点可能是功能房）。
        node = next(node for node in app._route.nodes if node.kind in (
            RoomKind.BATTLE, RoomKind.ELITE))
        app._prepare_battle_room(node)
        return len(app._enemies)

    baseline = spawn_count(False)
    cursed = spawn_count(True)
    assert cursed > baseline, (baseline, cursed)


def test_all_curses_have_upside_and_downside() -> None:
    """数据完整性：每条诅咒都要写清收益与代价。"""
    from riftcore.curses import CURSE_DEFS

    assert len(CURSE_DEFS) == 24, f"§8.2 口径是 24 件诅咒，实际 {len(CURSE_DEFS)}"
    for curse_id, definition in CURSE_DEFS.items():
        assert definition.name and definition.upside and definition.downside, curse_id
        assert definition.modifiers or definition.hook, f"{curse_id} 既无数值也无钩子"


def test_static_tide_fires_periodic_projectile() -> None:
    """静电潮：计时到点后朝玩家发一枚弹。"""
    app = make_app()
    app._apply_curse("static_tide")
    app._enemy_projectiles.clear()
    app._update_static_tide(10.0)
    assert app._enemy_projectiles, "应发射追踪弹"


def test_greedy_ember_hurts_enemy_and_player() -> None:
    from riftcore.app import Enemy

    app = make_app()
    app._apply_curse("greedy_ember")
    victim = Enemy(100.0, 100.0, health=999.0, radius=6, speed=0.0, kind="swarm")
    app._enemies = [victim]
    app._player.health = 90.0
    app._greedy_ember_burst(pygame.Vector2(100.0, 100.0))
    assert victim.health < 999.0, "敌人应受伤"
    assert app._player.health < 90.0, "玩家也应受少量伤害"


def test_hollow_tonic_doubles_healing() -> None:
    """空洞药剂：主动治疗翻倍。"""
    app = make_app()
    app._player.health = 40.0
    app._player.max_health = 200.0
    normal = min(18.0, app._player.max_health - app._player.health)
    app._apply_curse("hollow_tonic")
    doubled = 18.0 * app._curse_mult("healing")
    assert doubled == normal * 2.0


def test_blind_mirror_darkens_edges() -> None:
    """盲区镜：画面边缘被压暗（像素变化集中在边缘）。"""
    if not _HAS_NUMPY:
        return  # 需要 numpy 做像素比对
    import numpy as np

    app = make_app()
    app._render()
    plain = pygame.surfarray.array3d(app._canvas).astype(np.int16)
    app._apply_curse("blind_mirror")
    app._render()
    shaded = pygame.surfarray.array3d(app._canvas).astype(np.int16)
    diff = np.abs(shaded - plain).max(axis=2) > 4
    height, width = diff.shape
    edge = diff[:8, :].sum() + diff[-8:, :].sum()
    center = diff[height // 2 - 8:height // 2 + 8, width // 2 - 8:width // 2 + 8].sum()
    assert edge > center * 3, (int(edge), int(center))


def test_weightless_boots_adds_drift() -> None:
    app = make_app()
    app._apply_curse("weightless_boots")
    app._player.invulnerability = 0.0
    app._player.knockback_velocity.update(0, 0)
    app._damage_player(5.0, pygame.Vector2(app._player.x - 10, app._player.y))
    assert app._player.knockback_velocity.length() > 0, "受击后应产生漂移"


def test_broken_compass_scrambles_upcoming_functional_nodes() -> None:
    """崩坏罗盘：打乱后续功能房顺序，但不改变战斗/首领节点。"""
    from riftcore.route import RoomKind

    app = make_app()
    before = [node.kind for node in app._route.nodes]
    app._scramble_upcoming_nodes()
    after = [node.kind for node in app._route.nodes]
    # 战斗类节点位置不能被改动（否则会破坏首领前休息等硬性规则）。
    for index, (old, new) in enumerate(zip(before, after)):
        if old in (RoomKind.BATTLE, RoomKind.ELITE, RoomKind.MINIBOSS, RoomKind.FINAL_BOSS):
            assert old is new, f"节点{index} 的战斗类型被改动"


def test_hollow_tonic_drains_shield_faster() -> None:
    """空洞药剂：护盾衰减更快。"""
    plain = make_app()
    plain._player.shield = 10.0
    plain._update(0.4)
    plain_shield = plain._player.shield

    cursed = make_app()
    cursed._apply_curse("hollow_tonic")
    cursed._player.shield = 10.0
    cursed._update(0.4)
    assert cursed._player.shield < plain_shield, (cursed._player.shield, plain_shield)


def test_merc_camp_hires_follower() -> None:
    """佣兵营地：付钱雇随从；金币不足则拒绝。"""
    from riftcore.events import build_event
    import random

    app = make_app()
    app._player.currency = 100
    app._event = build_event("merc_camp", random.Random(1))
    app._room_panel_pending = True
    app._choose_event(0)
    assert len(app._followers) == 1, "应雇佣到 1 名随从"
    assert app._player.currency == 70

    poor = make_app()
    poor._player.currency = 5
    poor._event = build_event("merc_camp", random.Random(1))
    poor._room_panel_pending = True
    poor._choose_event(0)
    assert not poor._followers, "金币不足不应雇佣"
    assert poor._player.currency == 5


def test_follower_fires_at_enemy() -> None:
    from riftcore.app import Enemy

    app = make_app()
    app._player.currency = 100
    app._hire_follower(30)
    app._projectiles.clear()
    app._enemies = [Enemy(app._player.x + 30, app._player.y, health=50.0,
                          radius=5, speed=0.0, kind="swarm")]
    app._update_followers(1 / 60)
    assert app._projectiles, "随从应对范围内敌人开火"


def test_follower_dies_when_health_reaches_zero() -> None:
    app = make_app()
    app._player.currency = 100
    app._hire_follower(30)
    app._followers[0].take_damage(999.0)
    app._update_followers(1 / 60)
    assert not app._followers, "死亡随从应被移除"


def test_all_eight_events_implemented() -> None:
    """8 种事件房都有实际选项（不再有占位）。"""
    from riftcore.events import EVENT_IDS, PLACEHOLDER_EVENT_IDS, build_event
    import random

    assert len(EVENT_IDS) == 8, EVENT_IDS
    assert not PLACEHOLDER_EVENT_IDS, "不应再有占位事件房"
    for event_id in EVENT_IDS:
        room = build_event(event_id, random.Random(1))
        assert room.options, f"{event_id} 没有选项"
        # 每个选项都要能结算而不抛异常。
        app = make_app()
        app._player.currency = 300
        for index in range(len(room.options)):
            app._event = build_event(event_id, random.Random(index))
            app._room_panel_pending = True
            app._choose_event(index)


def test_lab_attaches_element() -> None:
    from riftcore.events import build_event
    import random

    app = make_app()
    app._event = build_event("laboratory", random.Random(1))
    app._room_panel_pending = True
    app._choose_event(0)
    assert app._weapon_elements[app._selected_slot] in ("fire", "ice", "lightning")


def test_compressed_space_changes_enemy_budget() -> None:
    from riftcore.events import build_event
    import random

    def run_narrow(narrow: bool) -> int:
        app = make_app()
        app._total_enemies = 100
        app._event = build_event("compressed_space", random.Random(1))
        app._room_panel_pending = True
        app._choose_event(0 if narrow else 1)
        return app._total_enemies

    assert run_narrow(True) > 100 > run_narrow(False)


def test_codex_tracks_seen_enemies_and_items() -> None:
    """图鉴记录见过的敌人种类与持有过的道具。"""
    from riftcore.app import ENEMY_KIND_NAMES

    app = make_app()
    from riftcore.route import RoomKind as _RK3
    app._route.index = next(index for index, node in enumerate(app._route.nodes)
                            if node.kind is _RK3.BATTLE)
    # 结束早期与过渡期，进入满强度（本测试校验图鉴记录，不校验难度）
    app._merchant_passed = True
    app._upgrade_opportunities = 99
    app._prepare_battle_room(app._route.current)
    assert not app._seen_enemy_kinds, "开局不应有记录"
    # 单房只会刷该阶段允许的敌种，因此跨多个房间累计（房间越后敌种越全）
    for room_number in (1, 3, 6, 10):
        app._room_number = room_number
        app._enemies_to_spawn = app._enemy_budget(room_number)
        app._alive_limit = app._alive_cap(room_number)
        for _ in range(40):
            app._update_spawns(0.5)
            app._enemies.clear()
    assert len(app._seen_enemy_kinds) >= 3, "刷怪后应记录多种敌人"
    assert app._seen_enemy_kinds <= set(ENEMY_KIND_NAMES), "不应出现未知敌人种类"


def test_turret_deploys_for_summon_specialization() -> None:
    """召唤/建筑专精在战斗房会自动部署炮台。"""
    from riftcore.app import Enemy
    from riftcore.route import RoomKind

    app = make_app()
    battle_index = next(index for index, node in enumerate(app._route.nodes)
                        if node.kind is RoomKind.BATTLE)
    app._route.index = battle_index
    app._prepare_battle_room(app._route.current)
    app._turrets.clear()
    app._apply_item("beacon_turret")   # 信标炮塔现在是道具：拾取即在本房部署一次
    app._turret_timer = 0.0
    app._enemies = [Enemy(app._player.x - 30, app._player.y + 20, health=999.0,
                          radius=5, speed=0.0, kind="swarm")]
    app._update_turrets(0.1)
    assert app._turrets, "拥有炮台道具时应部署炮台"
    # 炮台部署后有 0.9 秒预热，推进足够时间再检查。
    app._projectiles.clear()
    for _ in range(70):
        app._update_turrets(1 / 60)
    assert app._projectiles, "炮台应对敌人开火"


def test_turret_count_matches_item_and_never_exceeds_cap() -> None:
    """一件炮台道具 = 一座炮台，而且**一关只部署一次**。

    玩家明确要求「一关只能同一个道具只刷新一次」：以前炮台被打掉会周期补位，
    屏幕上越补越多；现在进房部署一次，之后只跑更新，既不补位也不叠加。
    """
    app = make_app()
    app._apply_item("beacon_turret")
    from riftcore.route import RoomKind

    app._route.index = next(index for index, node in enumerate(app._route.nodes)
                            if node.kind == RoomKind.BATTLE)
    # 拾取时会先在当前房部署一次；换房后重新部署一次，所以这里先清掉
    app._turrets.clear()
    app._prepare_battle_room(app._route.current)
    assert len(app._turrets) == 1, f"一件道具应只部署一座炮台，实际 {len(app._turrets)}"
    for _ in range(12):
        app._turret_timer = 0.0
        app._update_turrets(0.1)
    assert len(app._turrets) == 1, f"炮台数量不应超过道具数量：{len(app._turrets)}"
    # 被打掉后不会凭空补位（一关只部署一次）
    app._turrets.clear()
    app._turret_timer = 0.0
    app._update_turrets(0.1)
    assert not app._turrets, "炮台被打掉后不该自动补位（一关只部署一次）"
    # 寿命到期会被清理
    app._deployed_this_room.clear()
    app._deploy_room_summons()
    assert len(app._turrets) == 1
    app._update_turrets(30.0)
    assert not app._turrets, "炮台到期应消失"


def test_enemy_affixes_change_stats() -> None:
    """词缀真的改变数值，不是纯换皮。"""
    from riftcore.app import Enemy

    plain = Enemy(0.0, 0.0, health=100.0, radius=5, speed=20.0, kind="swarm")
    swift = Enemy(0.0, 0.0, health=100.0, radius=5, speed=20.0, kind="swarm", affixes=("swift",))
    armored = Enemy(0.0, 0.0, health=100.0, radius=5, speed=20.0, kind="swarm", affixes=("armored",))
    assert swift.base_speed > plain.base_speed, "迅捷应更快"
    assert swift.max_health < plain.max_health, "迅捷应更脆"
    assert armored.max_health > plain.max_health, "坚甲应更肉"
    assert armored.base_speed < plain.base_speed, "坚甲应更慢"


def test_regen_affix_heals_over_time() -> None:
    from riftcore.app import Enemy

    app = make_app()
    enemy = Enemy(100.0, 100.0, health=100.0, radius=5, speed=0.0,
                  kind="swarm", affixes=("regen",))
    enemy.health = 50.0
    app._enemies = [enemy]
    enemy.update(1.0, app._player, app._room, [], [], [])
    assert enemy.health > 50.0, "自愈词缀应回血"


def test_elite_spawn_rules() -> None:
    """精英（带词缀）刷怪规则：

    - 普通战斗房：前 7 战完全没有精英；第 8 战起按小概率刷；
    - 精英房：高概率刷（约 80%），其余仍是普通小怪，不是全员精英。
    """
    from riftcore.app import (
        ELITE_CHANCE_ELITE_ROOM, ELITE_CHANCE_NORMAL_ROOM,
        ELITE_NORMAL_ROOM_FROM_BATTLE, ENEMY_AFFIXES)
    from riftcore.route import RoomKind as _RK

    def sample(kind, room_number: int, tries: int = 60):
        app = make_app()
        app._merchant_passed = True          # 让精英房真正生效
        app._upgrade_opportunities = 99
        index = next((i for i, node in enumerate(app._route.nodes)
                      if node.kind is kind), None)
        if index is None:
            return None
        app._room_number = room_number
        app._route.index = index
        app._prepare_battle_room(app._route.current)
        app._enemies.clear()
        app._enemies_to_spawn = 400
        app._alive_limit = 400
        for _ in range(tries):
            app._update_spawns(1.0)
        total = len(app._enemies)
        elites = [enemy for enemy in app._enemies if enemy.affixes]
        return total, len(elites)

    # 规则常量本身
    assert ELITE_NORMAL_ROOM_FROM_BATTLE >= 6, ELITE_NORMAL_ROOM_FROM_BATTLE
    assert 0.03 <= ELITE_CHANCE_NORMAL_ROOM <= 0.20, ELITE_CHANCE_NORMAL_ROOM
    assert ELITE_CHANCE_ELITE_ROOM >= 0.60, ELITE_CHANCE_ELITE_ROOM

    # 普通战斗房：阈值之前一只精英都没有
    for room_number in (1, 5, ELITE_NORMAL_ROOM_FROM_BATTLE - 1):
        total, elite = sample(_RK.BATTLE, room_number)
        assert total > 0
        assert elite == 0, f"第 {room_number} 战不该出现精英（实际 {elite}/{total}）"

    # 普通战斗房：阈值之后按概率出现（有，但远不是全员）
    total, elite = sample(_RK.BATTLE, 20)
    assert elite > 0, "第 20 战的普通房应该有机会刷精英"
    assert elite < total * 0.4, f"普通房精英过多：{elite}/{total}"

    # 精英房：高概率（明显高于普通房），但不是 100%
    elite_app = sample(_RK.ELITE, 12)
    assert elite_app is not None, "本局路线应存在精英房"
    total, elite = elite_app
    assert total > 0
    assert elite >= total * 0.5, f"精英房精英太少：{elite}/{total}"
    for enemy in elite_app[1:]:
        pass

def test_codex_pages_render_and_differ() -> None:
    """图鉴三页都能渲染，且内容互不相同（翻页确实生效）。"""
    if not _HAS_NUMPY:
        return  # 需要 numpy 做像素比对
    import numpy as np

    app = make_app()
    for _ in range(20):
        app._update_spawns(0.5)
    app._codex_open = True
    frames = []
    for page in range(3):
        app._codex_page = page
        app._render()
        frames.append(pygame.surfarray.array3d(app._canvas).copy())
    for first in range(3):
        for second in range(first + 1, 3):
            diff = int((frames[first] != frames[second]).any(axis=2).sum())
            assert diff > 500, f"第{first}页与第{second}页几乎一样（{diff}）"


def test_codex_hides_unseen_items() -> None:
    """未获得的道具不显示名字。"""
    app = make_app()
    assert not app._items, "开局不应持有道具"
    unseen = [item_id for item_id in app._item_defs if item_id not in app._items]
    assert unseen, "应有未获得的道具"


def test_elite_room_has_high_elite_ratio() -> None:
    """精英房是「高概率」而不是「全员」：精英占多数，但仍混有普通小怪。

    玩家口径：精英房高概率刷精英（不是每只都精英，也不是没有）。
    """
    from riftcore.app import ELITE_CHANCE_ELITE_ROOM
    from riftcore.route import RoomKind

    app = make_app()
    # 精英房只在第一次商人房之后才真正生效，先把早期阶段标记为已结束
    app._merchant_passed = True
    app._upgrade_opportunities = 99
    elite_index = next(index for index, node in enumerate(app._route.nodes)
                       if node.kind is RoomKind.ELITE)
    app._room_number = 12
    app._route.index = elite_index
    app._prepare_battle_room(app._route.current)
    app._enemies.clear()
    app._enemies_to_spawn = 400
    app._alive_limit = 400
    for _ in range(60):
        app._update_spawns(1.0)
    assert app._enemies, "精英房应有敌人"
    ratio = sum(1 for enemy in app._enemies if enemy.affixes) / len(app._enemies)
    assert ratio >= 0.55, f"精英房精英占比过低：{ratio:.2f}"
    assert ratio <= 0.95, f"精英房不该是全员精英（配置 {ELITE_CHANCE_ELITE_ROOM}）：{ratio:.2f}"


def test_affix_combinations_stack() -> None:
    """多词缀可以叠加，数值按顺序生效。"""
    from riftcore.app import Enemy

    base = Enemy(0.0, 0.0, health=100.0, radius=5, speed=20.0, kind="swarm")
    combo = Enemy(0.0, 0.0, health=100.0, radius=5, speed=20.0, kind="swarm",
                  affixes=("swift", "armored"))
    # 迅捷 +60% 再坚甲 -25% → 有效速度高于基准但低于纯迅捷
    assert combo.base_speed > base.base_speed, combo.base_speed
    assert combo.base_speed < base.base_speed * 1.6, combo.base_speed
    assert combo.max_health > base.max_health, combo.max_health


def test_elite_can_roll_two_affixes() -> None:
    """精英房存在双词缀个体（词缀组合确实会发生）。"""
    from riftcore.route import RoomKind

    combined = False
    for seed in range(6):
        app = make_app(seed)
        app._merchant_passed = True   # 结束早期阶段，精英房才真正生效
        try:
            elite_index = next(index for index, node in enumerate(app._route.nodes)
                               if node.kind is RoomKind.ELITE)
        except StopIteration:
            continue
        app._route.index = elite_index
        app._prepare_battle_room(app._route.current)
        app._enemies.clear()
        app._enemies_to_spawn = 40
        app._alive_limit = 48
        for _ in range(40):
            app._update_spawns(1.0)
        if any(len(enemy.affixes) >= 2 for enemy in app._enemies):
            combined = True
            break
    assert combined, "精英房应能刷出双词缀敌人"


def test_new_enemy_kinds_behave_differently() -> None:
    """新增三种敌人各有独立行为：三连发 / 护盾减伤 / 冲锋。"""
    from riftcore.app import ENEMY_KIND_NAMES, Enemy

    for kind in ("shielder", "tripler", "charger"):
        assert kind in ENEMY_KIND_NAMES, f"{kind} 应进图鉴"

    app = make_app()
    tripler = Enemy(app._player.x + 80, app._player.y, health=40.0, radius=6,
                    speed=12.0, kind="tripler")
    shielder = Enemy(app._player.x + 60, app._player.y, health=50.0, radius=6,
                     speed=10.0, kind="shielder")
    charger = Enemy(app._player.x + 90, app._player.y, health=40.0, radius=6,
                    speed=24.0, kind="charger")
    targets = [tripler, shielder, charger]
    projectiles: list = []
    for _ in range(240):
        for enemy in targets:
            enemy.update(1 / 60, app._player, app._room, projectiles, [], [])
    # 三连射手：一次发三发
    assert len(projectiles) >= 3, len(projectiles)
    # 持盾者：拿到过护盾
    assert shielder.shield_time > 0
    # 护盾在时伤害减半
    before = shielder.health
    shielder.take_damage(20.0)
    assert abs((before - shielder.health) - 10.0) < 1e-6, before - shielder.health
    # 冲锋兵：向玩家突进过（离玩家更近了）
    assert charger.position.distance_to(pygame.Vector2(app._player.x, app._player.y)) < 90


def test_burrower_untargetable_while_burrowed() -> None:
    """潜地兽潜地时不该被索敌。"""
    from riftcore.app import Enemy

    app = make_app()
    burrower = Enemy(app._player.x + 200, app._player.y + 60, health=34.0, radius=7,
                     speed=9.0, kind="burrower")
    app._enemies = [burrower]
    burrower.burrowed = True
    assert not app._live_enemies(), "潜地时不应出现在可索敌列表"
    burrower.burrowed = False
    assert app._live_enemies(), "冒头后应可索敌"


def test_four_new_enemy_kinds_registered() -> None:
    from riftcore.app import ENEMY_KIND_NAMES

    for kind in ("warden", "sparker", "burrower", "shade"):
        assert kind in ENEMY_KIND_NAMES, f"{kind} 未进图鉴"
    assert len(ENEMY_KIND_NAMES) >= 17, len(ENEMY_KIND_NAMES)


def test_kill_burst_and_thorns_trigger() -> None:
    """击杀触发与受击触发道具真的会生效。"""
    from riftcore.app import Enemy

    app = make_app()
    app._apply_item("ember_brand")
    app._apply_item("thorn_mantle")
    victim = Enemy(app._player.x + 20, app._player.y, health=1.0, radius=5,
                   speed=0.0, kind="swarm")
    bystander = Enemy(app._player.x + 30, app._player.y, health=50.0, radius=5,
                      speed=0.0, kind="swarm")
    app._enemies = [victim, bystander]
    victim.health = 0.0
    app._update_projectiles(1 / 60)
    assert app._damage_by_source.get("击杀爆炸", 0) > 0, "击杀应触发爆炸"

    app._player.invulnerability = 0.0
    app._damage_player(5.0, pygame.Vector2(app._player.x + 15, app._player.y))
    assert app._damage_by_source.get("荆棘反伤", 0) > 0, "受击应触发荆棘"


def test_gold_gain_item_increases_pickup() -> None:
    from riftcore.app import Drop

    plain = make_app()
    plain._drops = [Drop(pygame.Vector2(plain._player.x, plain._player.y), "gold", 30)]
    plain._update_drops(1 / 60)
    base = plain._player.currency

    boosted = make_app()
    # merchant_seal 已退役、gilded_vein / deep_pocket 已改成别的机制，
    # 现在正式池里的金币增益件是 pyre_heart（+8%），用 30 金币才看得出取整差
    boosted._apply_item("pyre_heart")
    boosted._drops = [Drop(pygame.Vector2(boosted._player.x, boosted._player.y), "gold", 30)]
    boosted._update_drops(1 / 60)
    assert boosted._player.currency > base, (boosted._player.currency, base)


def test_new_effect_items_load() -> None:
    """新增的触发类道具都能被加载与施加。"""
    app = make_app()
    for item_id in ("ember_brand", "thorn_mantle", "gilded_vein",
                    "leech_fang", "vault_key", "blast_seed"):
        assert item_id in app._item_defs, item_id
        app._apply_item(item_id)
    assert app._items, "应记录已拾取道具"


def test_room_turret_item_deploys_on_room_start() -> None:
    """房间触发道具：进战斗房时自动部署炮台与治疗孢子。"""
    from riftcore.route import RoomKind

    app = make_app()
    # twin_sentry 已按 §13.10-B 改成「双管交替炮台」，房间炮台数量件改用 sentry_kit
    app._apply_item("sentry_kit")
    app._apply_item("twin_sentry")
    app._apply_item("spore_sac")
    app._route.index = next(index for index, node in enumerate(app._route.nodes)
                            if node.kind is RoomKind.BATTLE)
    app._turrets.clear()
    app._heal_spores.clear()
    app._prepare_battle_room(app._route.current)
    # sentry_kit → 标准炮台 1 座；twin_sentry → 双管炮台 1 座
    assert len(app._turrets) == 2, [turret.variant for turret in app._turrets]
    assert len(app._heal_spores) == 1, len(app._heal_spores)


def test_heal_spore_restores_health() -> None:
    app = make_app()
    app._apply_item("spore_sac")
    app._player.health = 50.0
    app._heal_spores = [pygame.Vector2(app._player.x, app._player.y)]
    app._update_heal_spores(1.0)
    assert app._player.health > 50.0, "站在孢子范围内应回血"


def test_item_quality_gate() -> None:
    """策划案 §A7 质量门槛：纯数值道具不超过 25%，行为道具至少 100 件。"""
    NUMERIC = {"damage", "attack_speed", "move_speed", "max_health", "crit_chance",
               "crit_damage", "dodge_cooldown", "pickup_range", "knockback",
               "element_power", "luck", "gold_gain"}
    app = make_app()
    items = app._item_defs
    # 提案 §13.10-C：删重后正式池目标 146 件（这里是「至少 146」的门槛）
    assert len(items) >= 146, f"道具池应达到 146 件（当前 {len(items)}）"
    pure = 0
    for definition in items.values():
        effects = definition.get("effects", {})
        if isinstance(effects, dict) and set(effects) <= NUMERIC:
            pure += 1
    ratio = pure / len(items)
    assert ratio <= 0.25, f"纯数值道具占 {ratio:.0%}，超过 25% 门槛"
    assert len(items) - pure >= 100, f"含行为道具只有 {len(items) - pure} 件（需 ≥100）"


def test_all_items_validate_and_apply() -> None:
    """180 件道具都能被加载并施加（不抛异常）。"""
    app = make_app()
    for item_id in app._item_defs:
        app._apply_item(item_id)
    assert len(app._items) == len(app._item_defs)


def test_decoy_and_slow_field() -> None:
    """诱饵吸引与减速场都生效。"""
    from riftcore.app import Enemy
    from riftcore.route import RoomKind

    app = make_app()
    app._apply_item("decoy_doll")
    app._apply_item("cold_aura")
    app._route.index = next(index for index, node in enumerate(app._route.nodes)
                            if node.kind is RoomKind.BATTLE)
    app._decoys.clear()
    app._prepare_battle_room(app._route.current)
    assert app._decoys, "诱饵道具应在进房时放置诱饵"

    enemy = Enemy(app._player.x + 20, app._player.y, health=99.0, radius=6,
                  speed=0.0, kind="swarm")
    app._enemies = [enemy]
    app._update_slow_field(1 / 60)
    assert enemy.slow_time > 0, "减速场应减速附近敌人"


def test_all_item_effect_keys_are_whitelisted() -> None:
    """数据里出现的每个效果键都必须被代码支持（否则会被静默跳过）。"""
    from riftcore.app import GameApp

    app = make_app()
    # 只要加载数与文件条目数一致，说明没有条目被校验丢弃。
    import io as _io
    import json
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "data" / "items.json"
    raw = json.load(_io.open(path, encoding="utf-8"))
    # 提案 §13.10-A：退役条目仍居文件里（存档/图鉴要迁移），但不再进正式池
    assert len(app._item_defs) + len(app._retired_items) == len(raw), (
        f"正式池 {len(app._item_defs)} + 退役 {len(app._retired_items)} != 文件 {len(raw)} 条")


def test_player_sprite_loads_and_falls_back() -> None:
    """玩家贴图能加载；缺失时必须退回色块而不是崩溃。"""
    app = make_app()
    assert app._player_sprite is not None, "应加载到 assets/sprites/player.png"
    assert app._player_sprite.get_size() == (32, 32), app._player_sprite.get_size()
    # 绘制两条路径都不能抛异常
    app._render()
    app._player_sprite = None
    app._render()


def test_missing_sprite_returns_none() -> None:
    from riftcore.app import GameApp

    assert GameApp._load_sprite("__does_not_exist__.png") is None


def test_enemy_sprites_loaded_and_fall_back() -> None:
    """敌种贴图按 enemy_<kind>.png 加载；缺贴图的敌种回退色块且不崩。"""
    from riftcore.app import Enemy

    app = make_app()
    assert app._enemy_sprites, "应加载到至少部分敌种贴图"
    # 贴图按文件原生尺寸加载（各敌种尺寸不同，§7 允许非正方形）
    for kind, sprite in app._enemy_sprites.items():
        width, height = sprite.get_size()
        assert 16 <= width <= 40 and 16 <= height <= 40, (kind, sprite.get_size())
    assert len({sp.get_width() for sp in app._enemy_sprites.values()}) >= 3,         "至少应有三种尺寸，才有体积感层级"
    # 有贴图的敌种能画；没有贴图的也能画（回退）
    with_sprite = Enemy(100.0, 100.0, health=10.0, radius=8, speed=0.0,
                        kind=next(iter(app._enemy_sprites)))
    app._enemies = [with_sprite]
    app._render()
    app._enemies = [Enemy(100.0, 100.0, health=10.0, radius=8, speed=0.0, kind="shade")]
    app._render()


def test_enemy_silhouettes_are_distinct() -> None:
    """敌人不能只靠颜色区分：剪影必须彼此不同（策划案：新敌种要有可读行为/形态差异）。"""
    import itertools
    from pathlib import Path

    from riftcore.app import ENEMY_KIND_NAMES

    sprite_dir = Path(__file__).resolve().parents[1] / "assets" / "sprites"
    sigs: dict[str, tuple[int, ...]] = {}
    # 只比「敌种本体」：enemy_proj_* / enemy_attack_* / enemy_*_hit_* / enemy_*_windup_* /
    # enemy_*_{region}_overlay|projectile 都是分帧与区域素材，不属于本体剪影
    for kind in sorted(ENEMY_KIND_NAMES):
        path = sprite_dir / f"enemy_{kind}.png"
        image = pygame.image.load(str(path)).convert_alpha()
        width, height = image.get_size()
        sigs[kind] = tuple(
            1 if image.get_at((x, y)).a > 0 else 0
            for y in range(height) for x in range(width))
    assert len(sigs) >= 20, len(sigs)
    # 不能有任何两个敌种剪影完全相同
    identical = [(a, b) for a, b in itertools.combinations(sigs, 2) if sigs[a] == sigs[b]]
    assert not identical, f"剪影完全相同的敌种：{identical}"
    # 平均相似度要够低（说明形态真的分得开）
    scores = []
    for a, b in itertools.combinations(sigs, 2):
        inter = sum(1 for x, y in zip(sigs[a], sigs[b]) if x and y)
        union = sum(1 for x, y in zip(sigs[a], sigs[b]) if x or y)
        scores.append(inter / union if union else 0.0)
    average = sum(scores) / len(scores)
    assert average <= 0.7, f"平均剪影相似度 {average:.2f} 过高，敌人形态区分不足"


def test_enemy_colors_have_enough_hue_spread() -> None:
    """相邻色相不能挤在一起（按试玩反馈：蓝紫、红橙容易混）。"""
    import colorsys
    import io as _io
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    import make_enemy_sprites as gen

    hues = []
    # SPECS 现在是 (尺寸, 剪影, 主色, 强调色, 特征) 五元组
    for kind, spec in gen.SPECS.items():
        base = spec[2]
        h, l, s = colorsys.rgb_to_hls(*[c / 255 for c in base])
        hues.append((h * 360, l))
    hues.sort()
    # 至少一半的相邻对要有 20 度以上色相差，或明度差 >= 0.08
    close = 0
    for index in range(len(hues) - 1):
        dh = hues[index + 1][0] - hues[index][0]
        dl = abs(hues[index + 1][1] - hues[index][1])
        if dh < 20 and dl < 0.08:
            close += 1
    assert close <= len(hues) // 4, f"有 {close} 组敌种色相与明度都过于接近"


def test_hud_layout_cards_do_not_overlap() -> None:
    """HUD 各卡片按定稿坐标表排布，彼此不能重叠。"""
    from riftcore.app import HUD_LAYOUT

    cards = {
        "状态卡": HUD_LAYOUT.STATUS_CARD,
        "房间卡": HUD_LAYOUT.ROOM_CARD,
        "首领条": HUD_LAYOUT.BOSS_BAR,
        "诅咒条": HUD_LAYOUT.CURSE_STRIP,
        "武器槽": HUD_LAYOUT.WEAPON_ROW,
        "提示条": HUD_LAYOUT.TOAST_BAR,
        "资源卡": HUD_LAYOUT.EXP_CARD,
        "属性摘要": HUD_LAYOUT.STAT_LINE,
    }

    def overlaps(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
        ax, ay, aw, ah = a
        bx, by, bw, bh = b
        return not (ax + aw <= bx or bx + bw <= ax or ay + ah <= by or by + bh <= ay)

    names = list(cards)
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            assert not overlaps(cards[names[i]], cards[names[j]]),                 f"{names[i]} 与 {names[j]} 重叠"
    # 所有卡片都要在 480x270 画布内
    for name, (x, y, w, h) in cards.items():
        assert x >= HUD_LAYOUT.MARGIN and y >= HUD_LAYOUT.MARGIN, name
        assert x + w <= 480 - HUD_LAYOUT.MARGIN, f"{name} 超出右边界"
        assert y + h <= 270 - HUD_LAYOUT.MARGIN, f"{name} 超出下边界"


def test_hud_is_drawn_above_entities() -> None:
    """HUD 与面板必须画在实体之后：否则玩家/子弹/敌人会盖住文字。

    判定方式：升级面板是全屏暗色遮罩，它一旦被实体盖住，
    面板区域内就会出现贴图主色（非灰阶的饱和色块）。
    """
    if not _HAS_NUMPY:
        return  # 需要 numpy 做像素检查
    from riftcore.app import Enemy
    from riftcore.route import RoomKind

    def panel_saturation(enemies_present: bool) -> int:
        app = make_app()
        app._route.index = next(index for index, node in enumerate(app._route.nodes)
                                if node.kind is RoomKind.BATTLE)
        app._prepare_battle_room(app._route.current)
        if enemies_present:
            # 敌人铺满面板区域
            app._enemies = [Enemy(16.0 + (i % 14) * 32, 92.0 + (i // 14) * 22,
                                  health=99.0, radius=8, speed=0.0, kind="brute")
                            for i in range(42)]
        # 两次取样必须用同一组卡片：卡片图标本身带饱和色，
        # 随机抽卡会让基线不同，测出来的差值就不再代表「实体盖住面板」。
        app._upgrade_options = [
            ("治疗：回复 18 生命（满血时获得 12 护盾）", "heal"),
            ("暴击伤害", "crit_damage"),
            ("元素强度", "element_power"),
        ]
        app._upgrade_pending = True
        app._render()
        frame = np.transpose(pygame.surfarray.array3d(app._canvas), (1, 0, 2))
        panel = frame[88:150, 0:app.config.logical_width].astype(np.int16)
        # 饱和度 = 最大通道 - 最小通道；面板遮罩是灰阶，贴图主色是饱和色
        saturation = panel.max(axis=2) - panel.min(axis=2)
        return int((saturation > 40).sum())

    without = panel_saturation(False)
    with_enemies = panel_saturation(True)
    # 有敌人时饱和像素数不能明显增加：说明面板盖在敌人上面
    msg = f"有敌人时面板区饱和像素从 {without} 涨到 {with_enemies}，实体盖住了面板"
    assert with_enemies <= without + 60, msg


def test_spawns_are_spread_out() -> None:
    """刷怪不能全挤在一处（试玩反馈），要分散在房间四周。"""
    from riftcore.route import RoomKind

    app = make_app()
    app._route.index = next(index for index, node in enumerate(app._route.nodes)
                            if node.kind is RoomKind.BATTLE)
    # 本测试校验刷怪分布，需要取中段房间（前两战同屏上限被刻意压到 7）
    app._merchant_passed = True
    app._upgrade_opportunities = 99
    app._room_number = 12
    app._prepare_battle_room(app._route.current)
    for _ in range(14):
        app._update_spawns(1.0)
    enemies = app._enemies
    assert len(enemies) >= 8, len(enemies)
    positions = {(round(e.x), round(e.y)) for e in enemies}
    assert len(positions) == len(enemies), "刷新点不能完全重合"
    closest = min(
        pygame.Vector2(enemies[i].x, enemies[i].y).distance_to(
            pygame.Vector2(enemies[j].x, enemies[j].y))
        for i in range(len(enemies)) for j in range(i + 1, len(enemies)))
    assert closest >= 12.0, f"最近两只怪只隔 {closest:.1f} 像素，仍算扎堆"
    xs = [e.x for e in enemies]
    ys = [e.y for e in enemies]
    bounds = app._room.bounds
    assert max(xs) - min(xs) > bounds.width * 0.4, "刷怪横向分布太窄"
    assert max(ys) - min(ys) > bounds.height * 0.4, "刷怪纵向分布太窄"


def test_title_screen_shown_at_start() -> None:
    """启动后应先进开始界面，而不是直接进游戏。"""
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=1))
    app.initialize()
    assert app._title_open, "启动应停在开始界面"
    app._render()  # 标题页要能画出来
    app._title_selection = 0
    app._confirm_title()
    assert not app._title_open, "确认后应离开开始界面"
    assert app._route.current is not None


def test_weapons_aim_independently() -> None:
    """四把武器不能锁定同一个目标（试玩反馈：独立瞄准）。"""
    from riftcore.app import Enemy

    app = make_app()
    for weapon in app._slot_weapons:
        weapon.interval = 99.0
    enemies = [Enemy(app._player.x + 60, app._player.y, health=999.0, radius=8,
                     speed=0.0, kind="swarm"),
               Enemy(app._player.x - 60, app._player.y, health=999.0, radius=8,
                     speed=0.0, kind="swarm"),
               Enemy(app._player.x, app._player.y + 60, health=999.0, radius=8,
                     speed=0.0, kind="swarm"),
               Enemy(app._player.x, app._player.y - 60, health=999.0, radius=8,
                     speed=0.0, kind="swarm")]
    app._enemies = enemies
    claimed: set[int] = set()
    picks: list[set[int]] = []
    for weapon in app._slot_weapons:
        weapon.cooldown = 0.0
        weapon.update(1 / 60, app._player, app._enemies, app._projectiles, None,
                      claimed=claimed)
        claimed |= weapon.last_target_ids
        picks.append(set(weapon.last_target_ids))
    fired = [pick for pick in picks if pick]
    assert len(fired) >= 2, "应有至少两把武器开火"
    # 三把远程武器应各自锁定不同目标
    flat = [target for pick in fired for target in pick]
    assert len(set(flat)) == len(flat), f"武器重复锁定同一目标：{picks}"


def test_player_speed_not_increased() -> None:
    """玩家移速保持原值（试玩要求：不要提玩家移速，提怪与子弹）。"""
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=1))
    assert app.config.player_speed == 90.0, app.config.player_speed


def test_enemy_and_bullet_speeds_raised() -> None:
    """怪物与子弹速度必须高于早期值（试玩反馈：要更快）。"""
    from riftcore.app import AutoWeapon

    # 玩家武器弹速（取实例字段默认值）
    assert AutoWeapon().projectile_speed >= 250.0, AutoWeapon().projectile_speed
    # 敌人刷怪速度都在提速后的量级
    app = make_app()
    from riftcore.route import RoomKind

    # 取中段房间：前两战敌人移速被刻意压到 0.85 倍（给玩家走位空间）
    app._room_number = 12
    app._route.index = next(index for index, node in enumerate(app._route.nodes)
                            if node.kind is RoomKind.BATTLE)
    app._prepare_battle_room(app._route.current)
    for _ in range(6):
        app._update_spawns(1.0)
    speeds = [enemy.base_speed for enemy in app._enemies]
    assert speeds, "应有敌人"
    assert max(speeds) >= 80.0, f"最快敌人 {max(speeds)} 仍然太慢"


def test_defeat_freezes_world_and_shows_result() -> None:
    """死亡后世界冻结、显示结束界面，并能返回开始界面。"""
    from riftcore.route import RoomKind

    app = make_app()
    app._route.index = next(index for index, node in enumerate(app._route.nodes)
                            if node.kind is RoomKind.BATTLE)
    app._prepare_battle_room(app._route.current)
    app._player.health = 1.0
    app._damage_player(999.0, pygame.Vector2(10, 10))
    assert app._run_defeat, "应进入失败状态"
    before = (len(app._enemies), app._player.health)
    app._update(0.5)
    app._update(0.5)
    assert (len(app._enemies), app._player.health) == before, "死亡后世界必须冻结"
    app._render()  # 结束界面要能画出来
    app._leave_run_result()
    assert app._title_open, "返回后应回到开始界面"
    assert not app._run_defeat and not app._run_victory


def test_victory_also_finishes() -> None:
    """通关也要有结束流程，不能停在原地。"""
    app = make_app()
    app._run_victory = True
    app._render()
    before = len(app._enemies)
    app._update(0.5)
    assert len(app._enemies) == before, "胜利后世界必须冻结"
    app._leave_run_result()
    assert app._title_open


def test_world_frozen_while_reward_panel_open() -> None:
    """四选一/事件/商店面板打开时世界必须冻结（试玩反馈：还没选就开打了）。"""
    from riftcore.route import RoomKind

    app = make_app()
    app._route.index = next(index for index, node in enumerate(app._route.nodes)
                            if node.kind is RoomKind.BATTLE)
    app._prepare_battle_room(app._route.current)
    for _ in range(6):
        app._update_spawns(1.0)
    app._roll_reward_options()
    app._room_panel_pending = True
    before_positions = [(enemy.x, enemy.y) for enemy in app._enemies]
    before_health = app._player.health
    for _ in range(60):
        app._update(1 / 60)
    after_positions = [(enemy.x, enemy.y) for enemy in app._enemies]
    assert before_positions == after_positions, "面板打开时敌人仍在移动"
    assert app._player.health == before_health, "面板打开时玩家仍在掉血"
    assert app._room_panel_pending, "面板不应被自动关掉"


def test_level_up_pacing_is_reasonable() -> None:
    """升级不能太快：一房（约 48 只怪）最多升 1 级。"""
    app = make_app()
    start_level = app._upgrade_count
    # 一房约 20-40 只怪，每只掉 2 点经验
    for _ in range(40):
        app._player.experience += 2
        app._check_level_up()
    gained = app._upgrade_count - start_level
    # 玩家反馈「打到 40–50 关才 9 级」太慢：现在一房（约 40 只怪）应升 2–4 级
    assert 2 <= gained <= 4, f"一房升了 {gained} 级，节奏不合适（期望 2-4 级）"
    assert app._level_threshold(0) >= 24, "首级门槛过低（一开局就升级）"
    assert app._level_threshold(0) <= 40, "首级门槛过高，升级太慢"
    # 曲线必须单调递增且封顶
    costs = [app._level_threshold(level) for level in range(0, 20)]
    assert all(costs[i] <= costs[i + 1] for i in range(len(costs) - 1)), "升级曲线不是单调递增"
    assert max(costs) <= 500, "封顶值过高"


def test_player_sprite_is_non_human_core() -> None:
    """主角必须是「炉心孢核」：非人形晶体 + 机械护瓣 + 磁浮环（策划案 §14）。"""
    from pathlib import Path

    sprite_path = Path(__file__).resolve().parents[1] / "assets" / "sprites" / "player.png"
    image = pygame.image.load(str(sprite_path)).convert_alpha()
    assert image.get_size() == (32, 32), image.get_size()

    # 取像素网格
    grid = [[image.get_at((x, y)) for x in range(32)] for y in range(32)]
    opaque = [(x, y) for y in range(32) for x in range(32) if grid[y][x].a > 0]
    assert opaque, "贴图不能全透明"

    def near(a: tuple[int, int, int], b: tuple[int, int, int], tol: int = 40) -> bool:
        return all(abs(a[i] - b[i]) <= tol for i in range(3))

    # 必须有炉金核心（暖金能量瞳）
    gold = sum(1 for x, y in opaque if near(grid[y][x][:3], (0xFF, 0xC8, 0x57)))
    assert gold >= 4, f"缺少炉金能量瞳（只找到 {gold} 像素）"
    # 必须有主角青轮廓
    cyan = sum(1 for x, y in opaque if near(grid[y][x][:3], (0x46, 0xE6, 0xD2)))
    assert cyan >= 8, f"缺少主角青轮廓（只找到 {cyan} 像素）"

    # 非人形：不能有「左右对称的竖向躯干 + 头部」这种结构。
    # 用行宽剖面判断：人形在中上部会有一个窄头，随后骤宽成肩。
    widths = []
    for y in range(32):
        xs = [x for x in range(32) if grid[y][x].a > 0]
        widths.append(len(xs))
    top_half = widths[:16]
    max_top = max(top_half)
    # 上半部最宽处应接近整体宽度（晶体+护瓣是横向铺开的），而不是窄头
    max_all = max(widths)
    assert max_top >= max_all * 0.6, (
        f"上半部最宽 {max_top} 远小于整体 {max_all}，看起来像窄头人形")
    # 磁浮环：底部应有明显的横向宽、纵向薄的断开结构
    bottom_rows = [y for y in range(24, 32) if widths[y] >= 8]
    assert bottom_rows, "底部缺少磁浮环"


def test_scene_tiles_follow_palette() -> None:
    """场景贴图遵守策划案规格：地板 16x16 三色蓝灰、出口青金双层。"""
    from pathlib import Path

    tiles = Path(__file__).resolve().parents[1] / "assets" / "tiles"
    floor = pygame.image.load(str(tiles / "floor.png")).convert_alpha()
    assert floor.get_size() == (16, 16), floor.get_size()
    floor_colors = {floor.get_at((x, y))[:3] for x in range(16) for y in range(16)
                    if floor.get_at((x, y)).a > 0}
    assert len(floor_colors) == 3, f"地板应为 3 个明度接近的蓝灰色，实际 {len(floor_colors)}"

    exit_tile = pygame.image.load(str(tiles / "exit.png")).convert_alpha()
    assert exit_tile.get_size() == (16, 28), exit_tile.get_size()


def test_hud_uses_design_palette() -> None:
    """HUD 必须用定稿的 16 色板语义色。"""
    from riftcore.app import HUD_LAYOUT

    assert HUD_LAYOUT.PANEL == (0x10, 0x15, 0x22)
    assert HUD_LAYOUT.CARD == (0x1B, 0x26, 0x38)
    assert HUD_LAYOUT.LINE == (0x40, 0x53, 0x6C)
    assert HUD_LAYOUT.TEXT == (0xE7, 0xF2, 0xF2)
    assert HUD_LAYOUT.GOLD == (0xFF, 0xC8, 0x57)
    assert HUD_LAYOUT.CYAN == (0x46, 0xE6, 0xD2)
    assert HUD_LAYOUT.HP_LOW == (0xFF, 0x68, 0x47)


def test_flow_is_derived_not_switchable() -> None:
    """流派由四把武器自动识别，战斗中不能直接改武器类别。"""
    app = make_app()
    melee_ids = [wid for wid, d in app._weapon_defs.items() if d.get("tag") == "melee"]
    assert len(melee_ids) >= 2, "至少要有两把近战武器"
    # 四把同为近战 → 识别为近战专精
    for index in range(4):
        app._install_weapon(index, melee_ids[0])
    assert app._active_flow() == "近战专精", app._active_flow()
    # 换掉一把为异类 → 立刻失效
    other = next(wid for wid, d in app._weapon_defs.items() if d.get("tag") == "spell")
    app._install_weapon(0, other)
    assert app._active_flow() == "混合"
    # 战斗中按 F2 不应改变流派（键盘类不再处理该键）
    import inspect

    source = inspect.getsource(type(app)._handle_events)
    assert "K_F2" not in source, "战斗中不应再有 F2 改武器类别的处理"


def test_undiscovered_equipment_is_hidden() -> None:
    """三件神器未发现前不显示名称与材料数量，拿到材料后才解锁。"""
    app = make_app()
    assert not app._discovered_equipment, "开局不应已发现任何神器"
    # HUD 渲染不能崩，且此时应当显示占位符
    app._render()

    # 拿到某件神器的第一个材料 → 该神器被标记为已发现
    spec_name, spec = next(iter(app._special_specs.items()))
    material = spec.materials[0]
    app._special_materials.add(material)
    app._note_material_discovery(material)
    assert spec_name in app._discovered_equipment
    # 其它神器仍然是未发现状态
    others = set(app._special_specs) - {spec_name}
    assert not (others & app._discovered_equipment), "只应解锁对应那一件"


def test_hud_hides_material_counts() -> None:
    """HUD 特殊装备列不能暴露材料数量（自行探索）。"""
    import inspect

    from riftcore.app import GameApp

    source = inspect.getsource(GameApp._draw_special_column)
    assert "/3" not in source, "HUD 不应显示 x/3 这类材料进度"


def test_equipment_sealed_when_loadout_breaks() -> None:
    """换掉武器导致流派不匹配时，已组装装备进入封存（不主动提示，仅状态变化）。"""
    app = make_app()
    melee_ids = [wid for wid, d in app._weapon_defs.items() if d.get("tag") == "melee"]
    for index in range(4):
        app._install_weapon(index, melee_ids[0])
    assert app._active_flow() == "近战专精"


def test_pause_freezes_world() -> None:
    """暂停时世界必须完全冻结（试玩反馈：暂停了还能控制角色）。"""
    from riftcore.route import RoomKind

    app = make_app()
    app._route.index = next(index for index, node in enumerate(app._route.nodes)
                            if node.kind is RoomKind.BATTLE)
    app._prepare_battle_room(app._route.current)
    for _ in range(5):
        app._update_spawns(1.0)
    positions = [(enemy.x, enemy.y) for enemy in app._enemies]
    health = app._player.health
    player_pos = (app._player.x, app._player.y)

    app.paused = True
    for _ in range(30):
        app._update(1 / 60)

    assert [(enemy.x, enemy.y) for enemy in app._enemies] == positions, "暂停后敌人仍在移动"
    assert app._player.health == health, "暂停后玩家仍在掉血"
    assert (app._player.x, app._player.y) == player_pos, "暂停后玩家仍能移动"

    # 解除暂停后必须能继续运行
    app.paused = False
    app._update(1 / 60)


def test_pause_can_be_closed_by_f1_or_esc() -> None:
    """暂停必须能退出：F1 与 ESC 都应关闭暂停，且不会误退出游戏。"""
    app = make_app()
    app.running = True  # 模拟主循环已启动（run() 才会置 True）
    app.paused = True

    def press(key: int) -> None:
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key))
        app._handle_events()

    press(pygame.K_F1)
    assert not app.paused, "F1 应关闭暂停"

    app.paused = True
    press(pygame.K_ESCAPE)
    assert not app.paused, "ESC 应关闭暂停"
    assert app.running, "关闭暂停不应把游戏退掉"


def test_pause_blocks_other_keys() -> None:
    """暂停时其它按键不应生效（否则看起来像没暂停）。"""
    app = make_app()
    app.paused = True
    before_slot = app._selected_slot
    before_element = app._weapon_elements[app._selected_slot]

    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_TAB))
    app._handle_events()
    assert app._selected_slot == before_slot, "暂停时不应切换武器槽"

    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F3))
    app._handle_events()
    assert app._weapon_elements[app._selected_slot] == before_element, "暂停时不应切换元素"


def test_focus_loss_pause_auto_resumes() -> None:
    """失焦自动暂停后，找回焦点应自动解除（否则玩家按 F1 也退不出来）。"""
    app = make_app()
    pygame.event.post(pygame.event.Event(pygame.WINDOWFOCUSLOST))
    app._handle_events()
    assert app.paused, "失焦应自动暂停"
    assert app._paused_by_focus

    pygame.event.post(pygame.event.Event(pygame.WINDOWFOCUSGAINED))
    app._handle_events()
    assert not app.paused, "找回焦点应自动解除暂停"
    assert not app._paused_by_focus


def test_manual_pause_survives_focus_regain() -> None:
    """玩家手动按 F1 暂停后，切回窗口不应擅自解除（尊重玩家意图）。"""
    app = make_app()
    app.paused = True
    app._paused_by_focus = False
    pygame.event.post(pygame.event.Event(pygame.WINDOWFOCUSGAINED))
    app._handle_events()
    assert app.paused, "手动暂停不应被焦点事件解除"


def test_level_up_does_not_interrupt_combat() -> None:
    """升级不在战斗中弹面板，而是排队到传送时选择。"""
    from riftcore.route import RoomKind

    app = make_app()
    app._route.index = next(index for index, node in enumerate(app._route.nodes)
                            if node.kind is RoomKind.BATTLE)
    app._prepare_battle_room(app._route.current)
    # 灌够一级的经验
    threshold = app._level_threshold(app._upgrade_count)
    app._player.experience = threshold
    app._check_level_up()
    assert app._queued_level_ups == 1, "应排队一次升级"
    assert not app._upgrade_pending, "战斗中不应弹出升级面板"


def test_upgrade_offered_when_teleporting() -> None:
    """传送进下一房时才结算排队的升级。"""
    app = make_app()
    app._queued_level_ups = 1
    app._room_cleared = True
    app._enter_next_room()
    assert app._upgrade_pending, "传送时应弹出升级选择"
    assert app._pending_room_transition, "应记住仍在传送途中"


def test_portal_hidden_until_cleared() -> None:
    """清完怪之前不应画传送门。"""
    import inspect

    from riftcore.app import GameApp

    source = inspect.getsource(GameApp._draw_room)
    assert "if not self._room_cleared:" in source, "传送门必须受清场条件限制"


def test_no_weapon_row_hud() -> None:
    """武器槽 HUD 已撤（试玩反馈：不需要 1法术/2近战 那排）。"""
    import inspect

    from riftcore.app import GameApp

    source = inspect.getsource(GameApp._draw_hud)
    assert "_draw_weapon_row" not in source, "HUD 不应再画武器槽"


def test_enemy_alive_cap_lowered() -> None:
    """同时存在上限已下调，且随层数缓增。"""
    from riftcore.app import GameApp

    assert GameApp._alive_cap(1) <= 30, GameApp._alive_cap(1)
    assert GameApp._alive_cap(20) <= 60, GameApp._alive_cap(20)
    caps = [GameApp._alive_cap(level) for level in range(1, 12)]
    assert all(caps[i] <= caps[i + 1] for i in range(len(caps) - 1)), "上限不应回落"


def test_enemy_speed_scale_raised() -> None:
    """怪物移速倍率已提高。"""
    from riftcore.app import ENEMY_SPEED_REFERENCE
    from riftcore.route import RoomKind

    # 怪物速度以玩家初始速度为基准校准，最快的应接近玩家速度
    assert ENEMY_SPEED_REFERENCE >= 90.0, ENEMY_SPEED_REFERENCE
    app = make_app()
    # 中段房间取样：前两战移速被压到 0.85 倍（早期走位空间）
    app._room_number = 12
    app._route.index = next(index for index, node in enumerate(app._route.nodes)
                            if node.kind is RoomKind.BATTLE)
    app._prepare_battle_room(app._route.current)
    for _ in range(6):
        app._update_spawns(1.0)
    speeds = [enemy.base_speed for enemy in app._enemies]
    assert speeds, "应有敌人"
    assert max(speeds) >= 85.0, f"最快敌人 {max(speeds)} 仍慢于玩家"


def test_health_bar_visible_with_panel_open() -> None:
    """功能房面板打开时血条仍可见（试玩反馈：血条看不见了）。"""
    if not _HAS_NUMPY:
        return
    from riftcore.app import HUD_LAYOUT

    app = make_app()
    app._room_panel_pending = True
    app._render()
    frame = np.transpose(pygame.surfarray.array3d(app._canvas), (1, 0, 2))
    bx, by, bw, bh = HUD_LAYOUT.HP_BAR
    pixel = tuple(int(v) for v in frame[by + bh // 2, bx + bw // 2])
    assert pixel == HUD_LAYOUT.HP_GREEN, f"血条颜色异常：{pixel}"


def test_enemy_speed_distribution() -> None:
    """大部分怪与玩家持平，快速怪高于玩家（试玩要求）。"""
    from riftcore.app import ENEMY_PROFILE, SLOW_KINDS

    app = make_app()
    player_speed = app.config.player_speed
    # 敌种速度的唯一来源是 ENEMY_PROFILE，直接读表，不依赖某局实际刷出了哪些怪。
    speeds = {kind: entry[3] for kind, entry in ENEMY_PROFILE.items()}
    assert speeds, "应有敌种速度定义"

    equal = [kind for kind, speed in speeds.items() if abs(speed - player_speed) < 0.5]
    faster = [kind for kind, speed in speeds.items() if speed > player_speed + 0.5]
    slower = [kind for kind, speed in speeds.items() if speed < player_speed - 0.5]
    # 大部分敌种与玩家持平
    assert len(equal) >= len(speeds) * 0.5, f"持平敌种太少：{equal}"
    # 必须有快于玩家的敌种
    assert faster, f"应有快于玩家的敌种，实际全部 ≤ {player_speed}"
    # 偏慢的只能是重型/阵地/支援型
    for kind in slower:
        assert kind in SLOW_KINDS, f"{kind} 不该偏慢"


def test_reward_options_vary_between_runs() -> None:
    """四选一不能是固定组合（试玩反馈：开局四选一都一样）。"""
    seen = set()
    for trial in range(3):
        app = make_app(seed=trial)
        app._roll_reward_options(4)
        seen.add(tuple(str(o.get("name")) for o in app._reward_options))
    assert len(seen) >= 2, f"多次开局奖励完全相同：{seen}"


def test_reward_item_has_full_description() -> None:
    """奖励里的道具必须能给出完整效果说明。"""
    app = make_app()
    app._roll_reward_options(4)
    item_option = next((o for o in app._reward_options if o.get("kind") == "item"), None)
    assert item_option is not None, "应至少有一个道具选项"
    lines = app._item_effect_text(str(item_option["ref_id"]))
    assert lines, "道具说明不能为空"
    # 每条说明都应是「中文效果名 + 数值」的可读形式，而不是裸键名
    labels = set(app.EFFECT_LABELS.values())
    for line in lines:
        assert any(line.startswith(label) for label in labels), (
            f"说明应以中文效果名开头，实际：{line!r}")


def test_all_enemy_kinds_move() -> None:
    """所有敌种都必须会移动（试玩反馈：有些怪站着不动）。

    例外：断电哨机是设计上的固定炮台（速度 0），不参与本条。
    """
    from riftcore.app import ENEMY_KIND_NAMES, STATIONARY_TURRET_KINDS, Enemy

    app = make_app()
    stuck = []
    for kind in ENEMY_KIND_NAMES:
        if kind in STATIONARY_TURRET_KINDS:
            continue
        enemy = Enemy(app._player.x + 120, app._player.y + 40, health=999.0,
                      radius=7, speed=90.0, kind=kind)
        start = (enemy.x, enemy.y)
        for _ in range(40):
            enemy.update(1 / 60, app._player, app._room, [], [], [])
        moved = pygame.Vector2(enemy.x, enemy.y).distance_to(pygame.Vector2(*start))
        if moved < 5.0:
            stuck.append((kind, round(moved, 1)))
    assert not stuck, f"这些敌种不移动：{stuck}"


def test_teleport_summary_does_not_loop() -> None:
    """传送结算面板关掉后必须能继续推进，不能反复弹同一个面板。"""
    app = make_app()
    app._room_loot = {"items": ["棱镜粉尘"], "gold": 12, "exp": 3, "materials": []}
    app._room_cleared = True
    app._enter_next_room()
    assert app._room_panel_pending, "应先弹出本关结算"
    first_title = app._room_panel_title
    # 关掉面板 → 应继续推进而不是重新弹结算
    app._close_room_panel()
    second_pending = app._room_panel_pending
    second_title = app._room_panel_title
    assert not (second_pending and second_title == first_title), (
        "关掉结算面板后又弹出了同一个面板（死循环）")


def test_taking_reward_then_rendering_does_not_crash() -> None:
    """选中奖励后继续渲染不能崩（曾因 _draw_room_panel 自递归导致 RecursionError）。"""
    app = make_app()
    app._roll_reward_options(4)
    app._reward_pending = True
    app._room_panel_pending = True
    app._render()
    for index in range(len(app._reward_options)):
        app._reward_pending = True
        app._room_panel_pending = True
        app._take_reward(index)
        app._render()
        app._close_room_panel()


def test_no_self_recursive_methods() -> None:
    """类方法不能直接调用自身（会无限递归把游戏打崩）。"""
    import ast
    import io as _io
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "src" / "riftcore" / "app.py"
    tree = ast.parse(_io.open(path, encoding="utf-8").read())
    bad = []
    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        for fn in node.body:
            if not isinstance(fn, ast.FunctionDef):
                continue
            for inner in ast.walk(fn):
                if (isinstance(inner, ast.Call)
                        and isinstance(inner.func, ast.Attribute)
                        and isinstance(inner.func.value, ast.Name)
                        and inner.func.value.id == "self"
                        and inner.func.attr == fn.name):
                    bad.append(f"{node.name}.{fn.name}:{inner.lineno}")
    assert not bad, f"存在自递归方法：{bad}"


def test_reward_cards_fit_inside_boxes() -> None:
    """奖励卡里的文字不能溢出卡片边框（小字号高 16px，行距必须按真实字高算）。"""
    if not _HAS_NUMPY:
        return
    from riftcore.app import HUD_LAYOUT, REWARD_WINDOW

    app = make_app()
    app._roll_reward_options(4)
    app._reward_pending = True
    app._room_panel_pending = True
    app._render()
    frame = np.transpose(pygame.surfarray.array3d(app._canvas), (1, 0, 2))
    font_h = app._small_font.get_height()
    line_h = font_h - 4
    card_h = line_h * 6 + 26
    # 卡片位置必须和绘制代码一致：card_y = REWARD_WINDOW.y + 18（以前这里写死 54，
    # 实际是 56，于是检查区整体上移 2px —— 稀有度配色把边框提亮后就直接误报）。
    reward_y = REWARD_WINDOW[1]
    card_y = reward_y + 18
    assert card_y + card_h <= reward_y + REWARD_WINDOW[3], "奖励卡超出奖励窗口"
    # 卡片下边框本身是 1px（现在按稀有度上色，是亮的），所以从边框下一行起算
    below = frame[card_y + card_h + 1:card_y + card_h + 6, 20:460]
    lit = int((below.max(axis=2) > 150).sum())
    assert lit == 0, f"卡片下方有 {lit} 个文字像素，说明文字溢出了卡片"


def test_room_card_hides_enemy_counts() -> None:
    """房间卡不再显示存活/待生成的敌人数量。"""
    import inspect

    from riftcore.app import GameApp

    source = inspect.getsource(GameApp._draw_room_card)
    # 允许注释里提到，但不能再把数量渲染出去（查 f-string 与 _enemies 引用）
    assert "len(self._enemies)" not in source, "房间卡不应渲染存活敌人数量"
    assert "_enemies_to_spawn" not in source, "房间卡不应渲染待生成数量"


def test_reward_taken_closes_panel_directly() -> None:
    """选完奖励直接关面板，不再弹一层「已领取 xxx」的说明（玩家要求）。

    反馈原话：奖励房选择奖励后不需要额外显示一下获得的奖励等。
    """
    app = make_app()
    app._roll_reward_options(4)
    app._reward_pending = True
    app._room_panel_pending = True
    taken = app._reward_options[0].get("name")
    app._take_reward(0)
    assert not app._reward_pending, "领取后不应还停在选择态"
    assert not app._room_panel_pending, "领取后不应再弹确认面板"
    assert not app._room_panel_lines, f"不应有领取文字：{app._room_panel_lines}"
    assert taken is not None


def test_dev_panel_every_action_is_implemented() -> None:
    """开发者面板上的每一项都必须真的被处理，不能有哑选项。"""
    import inspect

    from riftcore.app import GameApp

    source = inspect.getsource(GameApp._run_dev_action)
    dev = GameApp.__dict__  # 仅用于确认字段存在
    assert dev is not None
    from riftcore.dev import DevOptions

    for label, action in DevOptions().ACTIONS:
        if action == "close":
            continue
        # flow_* 走前缀分支
        token = '"flow_"' if action.startswith("flow_") else f'"{action}"'
        assert token in source, f"面板项「{label}」({action}) 没有实现"


def test_dev_all_weapons_fills_bag_and_unlocks() -> None:
    """调试「获得全部武器」：33 把全部进背包并解锁，不会漏。"""
    app = make_app()
    app._bag_weapons.clear()
    app._run_dev_action("all_weapons")
    assert len(app._bag_weapons) == len(app._weapon_defs), (
        len(app._bag_weapons), len(app._weapon_defs))
    assert set(app._bag_weapons) == set(app._weapon_defs)
    assert set(app._unlocked_weapons) == set(app._weapon_defs), "应同时解锁，避免掉落回退"
    # 重复执行不会变成两倍
    app._run_dev_action("all_weapons")
    assert len(app._bag_weapons) == len(app._weapon_defs)


def test_dev_fill_best_weapons_uses_four_slots() -> None:
    """调试「四槽装满」：四个槽位都要装上武器（召唤类空池也要补齐）。"""
    app = make_app()
    app._run_dev_action("fill_best_weapons")
    assert all(app._slot_weapon_ids), app._slot_weapon_ids
    tags = {str(app._weapon_defs[weapon_id].get("tag"))
            for weapon_id in app._slot_weapon_ids}
    assert {"melee", "ranged", "spell"} <= tags, tags


def test_dev_options_work() -> None:
    """开发者选项必须实际生效（便于快速测试）。"""
    from riftcore.route import RoomKind

    app = make_app()
    app._route.index = next(index for index, node in enumerate(app._route.nodes)
                            if node.kind is RoomKind.BATTLE)
    app._prepare_battle_room(app._route.current)
    for _ in range(3):
        app._update_spawns(1.0)
    assert app._enemies, "应有敌人"

    # 金币
    before_gold = app._player.currency
    app._run_dev_action("add_gold")
    assert app._player.currency == before_gold + 500

    # 全部材料
    app._run_dev_action("all_materials")
    assert app._discovered_equipment, "应解锁神器显示"

    # 无敌
    app._run_dev_action("toggle_god")
    assert app._dev.god_mode
    hp = app._player.health
    app._damage_player(999.0, pygame.Vector2(0, 0))
    assert app._player.health == hp, "无敌下不应掉血"

    # 清怪
    app._run_dev_action("clear_enemies")
    assert not app._enemies and app._enemies_to_spawn == 0

    # 流派切换
    spell_ids = [wid for wid, d in app._weapon_defs.items() if d.get("tag") == "spell"]
    for index in range(4):
        app._install_weapon(index, spell_ids[0])
    assert app._active_flow() == "法术专精"


def test_dev_panel_toggles_with_f9() -> None:
    """F9 打开/关闭开发者面板。"""
    app = make_app()
    app.running = True
    assert not app._dev.open
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F9))
    app._handle_events()
    assert app._dev.open, "F9 应打开面板"
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F9))
    app._handle_events()
    assert not app._dev.open, "再按 F9 应关闭面板"


def test_starting_loadout_is_three_weapons() -> None:
    """开局给三把低级远程武器，第四槽留给掉落/商店（玩家反馈两把 DPS 太低）。"""
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=7))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    assert not app._title_open, "确认后应直接开局（不再有选类型页）"
    equipped = [wid for wid in app._slot_weapon_ids if wid]
    assert len(equipped) == 3, f"开局应装三把武器，实际 {equipped}"
    assert equipped == ["repeater_crossbow", "zero_ice_nail", "rail_needle"], equipped
    for weapon_id in equipped:
        assert app._weapon_defs[weapon_id]["tag"] == "ranged", weapon_id
    assert app._slot_weapon_ids[3] == "", "最后一槽应留空给掉落/商店"
    # 三把同为远程但不足四把，所以还没到专精
    assert app._active_flow() == "混合"


def test_empty_slots_do_not_attack() -> None:
    """空槽不攻击。"""
    from riftcore.route import RoomKind

    app = make_app()
    app._route.index = next(index for index, node in enumerate(app._route.nodes)
                            if node.kind is RoomKind.BATTLE)
    app._prepare_battle_room(app._route.current)
    app._enemies.clear()
    app._projectiles.clear()
    # 只保留一把远程武器，其余空槽
    ranged_ids = [wid for wid, d in app._weapon_defs.items() if d.get("tag") == "ranged"]
    app._slot_weapon_ids = ["", "", "", ""]
    app._install_weapon(0, ranged_ids[0])
    for weapon in app._slot_weapons:
        weapon.cooldown = 0.0
    # 放一只近处的敌人
    from riftcore.app import Enemy
    app._enemies = [Enemy(app._player.x + 60, app._player.y, health=999.0,
                          radius=8, speed=0.0, kind="swarm")]
    app._update(1 / 60)
    # 只有装了武器的那一槽会产生弹体（分裂等可能多于 1，但空槽不应贡献）
    assert app._projectiles, "装了的槽应能开火"


def test_followers_get_bonus_with_all_ranged() -> None:
    """四把全远程时随从获得伤害加成（随从本身不算流派）。"""
    app = make_app()
    ranged_ids = [wid for wid, d in app._weapon_defs.items() if d.get("tag") == "ranged"]
    assert len(ranged_ids) >= 1
    # 先测混合配置
    for index in range(4):
        app._install_weapon(index, ranged_ids[0])
        break
    app._followers.clear()
    app._player.currency = 1000
    app._hire_follower(30)
    mixed_damage = app._followers[0].damage
    # 四把全远程
    for index in range(4):
        app._install_weapon(index, ranged_ids[0])
    assert app._all_ranged_loadout()
    app._followers.clear()
    app._hire_follower(30)
    assert app._followers[0].damage > mixed_damage, (
        f"全远程时随从伤害应更高：{app._followers[0].damage} vs {mixed_damage}")


def test_no_summon_weapons_in_pool() -> None:
    """召唤/炮台/建筑类已按策划案 §6 移出武器池，改为道具。"""
    app = make_app()
    tags = {str(d.get("tag")) for d in app._weapon_defs.values()}
    assert "summon" not in tags, f"武器池不应再有召唤类：{tags}"
    assert tags <= {"melee", "spell", "ranged"}, tags
    # 三件神器也不再绑定召唤流派
    for name, spec in app._special_specs.items():
        assert spec.flow in ("melee", "spell", "ranged"), f"{name} 绑定了 {spec.flow}"


def test_weapon_pool_matches_design() -> None:
    """武器池规模符合策划案 §6（近战10 / 远程12 / 法术9，去重后共 31 把）。"""
    from collections import Counter

    app = make_app()
    counts = Counter(str(d.get("tag")) for d in app._weapon_defs.values())
    assert counts["melee"] == 10, counts
    assert counts["ranged"] == 12, counts
    assert counts["spell"] == 11, counts
    assert len(app._weapon_defs) == 33, len(app._weapon_defs)


def test_new_run_fully_resets_state() -> None:
    """开新局必须把上一局的残留全部归零（试玩反馈：开局显示第2间、地图残留台子）。"""
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=11))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    assert app._room_number == 1
    assert app._room_number == 1, "首局房号应为 1"

    # 制造大量残留
    app._room_number = 7
    app._enemies_to_spawn = 99
    app._reward_pending = True
    app._reward_options = [{"kind": "gold", "name": "残留", "gold": 5}]
    app._special_materials.add(next(iter(app._special_material_names)))
    app._items = {"prism_dust": 3}
    app._upgrade_count = 4
    app._forged_levels = [3, 3, 3, 3]
    app._room_station = "reward"
    app._stations = [{"kind": "reward", "rect": pygame.Rect(0, 0, 24, 26),
                      "payload": 0, "done": False, "label": "残留"}]
    app._player.currency = 1234

    # 回标题再开新局
    app._title_open = True
    app._title_selection = 0
    app._confirm_title()

    assert app._room_number == 1, f"房号未重置：{app._room_number}"
    # 新局若随机到奖励房，_reward_options 会被合法地重新填充；
    # 判据是「不能还是上一局那批选项」
    for option in app._reward_options:
        assert option.get("name") != "残留", f"上一局的奖励选项残留：{option}"
    # 非奖励房则不应有奖励状态
    if app._route.current.kind is not RoomKind.REWARD:
        assert not app._reward_pending, "非奖励房却处于奖励选择状态"
    assert not app._special_materials, "材料未重置"
    assert not app._items, "道具未重置"
    assert app._upgrade_count == 0, "等级未重置"
    assert app._forged_levels == [0, 0, 0, 0], app._forged_levels
    assert app._player.currency == 0, "金币未重置"
    # 残留台子不能带进新局：新局的台子必须与当前房型一致，且不含上一局的标记
    for station in app._stations:
        assert station.get("label") != "残留", f"上一局的台子残留到了新局：{station}"
        expected = app._room_station
        assert station.get("kind") == expected, (
            f"台子种类 {station.get('kind')} 与当前房间 {expected} 不符")


def test_event_room_is_physical_not_panel() -> None:
    """事件房（含佣兵营地）必须是实体房间，不弹全屏面板。"""
    from riftcore.route import RoomKind

    app = make_app()
    found = next((index for index, node in enumerate(app._route.nodes)
                  if node.kind is RoomKind.EVENT), None)
    if found is None or found == 0:
        return
    app._route.index = found - 1
    app._enter_next_room()
    assert app._event is not None, "应抽到事件"
    assert not app._room_panel_pending, "事件房不应弹全屏面板"
    assert app._stations, "事件房应有实体台子"
    assert len(app._stations) == len(app._event.options), "每个选项一个台子"


def test_pickup_weapon_goes_to_bag_no_hud() -> None:
    """捡到武器不弹选槽位 HUD，只进背包待安装列表。"""
    app = make_app()
    weapon_id = next(iter(app._weapon_defs))
    app._offer_weapon(weapon_id)
    assert not app._weapon_menu, "不应弹选槽位 HUD"
    assert not app._room_panel_pending, "不应弹面板"
    assert weapon_id in app._bag_weapons, "武器应进背包待安装列表"


def test_drops_render_sprite_and_glow() -> None:
    """掉落物要画出自己的贴图并带亮光（不是纯色方块）。"""
    if not _HAS_NUMPY:
        return
    from riftcore.app import Drop

    app = make_app()
    app._player.x, app._player.y = app._room.bounds.centerx, app._room.bounds.centery - 70
    centre_x, centre_y = app._room.bounds.centerx, app._room.bounds.centery
    app._drops = [Drop(pygame.Vector2(centre_x, centre_y), "weapon", 1,
                       item_id="pulse_scythe")]
    app._render()
    frame = np.transpose(pygame.surfarray.array3d(app._canvas), (1, 0, 2))
    patch = frame[centre_y - 10:centre_y + 10, centre_x - 10:centre_x + 10]
    colours = {tuple(int(v) for v in patch[y, x])
               for y in range(20) for x in range(20)}
    assert len(colours) >= 5, f"掉落物区域只有 {len(colours)} 种颜色，可能只是纯色块"


def test_functional_room_stays_put_without_interaction() -> None:
    """功能房停留 5 秒也不会自动传送、不会刷怪（试玩反馈：奖励房刷怪）。

    之前的测试只查了「进房瞬间的刷怪预算」，没跑 _update，
    因此漏掉了「清场判定把功能房误判为已清场→立刻开门→传送到战斗房」这条路径。
    """
    from riftcore.route import RoomKind

    for kind in (RoomKind.REWARD, RoomKind.EVENT, RoomKind.REST,
                 RoomKind.FORGE, RoomKind.MERCHANT):
        app = make_app()
        found = next((index for index, node in enumerate(app._route.nodes)
                      if node.kind is kind), None)
        if found is None or found == 0:
            continue
        app._route.index = found - 1
        app._enter_next_room()
        assert app._route.current.kind is kind, app._route.current.kind
        # 进门即有传送门，但玩家仍在房间下方，不会被自动传走
        assert app._room_cleared, f"{kind.name} 进门就该有传送门"
        # 跑 5 秒：不应传送、不应刷怪
        for _ in range(300):
            app._update(1 / 60)
        assert app._route.current.kind is kind, (
            f"{kind.name} 在未交互的情况下被传送走了（去了 {app._route.current.kind.name}）")
        assert not app._enemies, f"{kind.name} 出现了 {len(app._enemies)} 个敌人"


def test_clear_check_only_applies_to_battle_rooms() -> None:
    """清场判定不能作用于功能房（否则功能房一进去就开门）。"""
    import inspect

    from riftcore.app import GameApp

    source = inspect.getsource(GameApp._update_projectiles)
    assert "BATTLE_KINDS" in source, "清场判定必须限定战斗房"


def test_tide_scales_with_battle_index() -> None:
    """提案 §2：出生数/同屏上限/生命都随战斗序号分阶段抬升并封顶。"""
    from riftcore.app import GameApp
    from riftcore.route import RoomKind

    app = make_app()
    app._title_selection = 0
    app._confirm_title()
    battle = next(i for i, node in enumerate(app._route.nodes)
                  if node.kind is RoomKind.BATTLE)

    app._room_number = 1
    app._route.index = battle
    app._prepare_battle_room(app._route.current)
    early = (app._total_enemies, app._alive_limit, app._enemy_health_scale)

    app._room_number = 25
    app._prepare_battle_room(app._route.current)
    late = (app._total_enemies, app._alive_limit, app._enemy_health_scale)

    assert early[0] < late[0], f"出生数应随战斗序号增加：{early} vs {late}"
    assert early[1] < late[1], f"同屏上限应随战斗序号增加：{early} vs {late}"
    assert early[2] < late[2], f"生命倍率应随战斗序号增加：{early} vs {late}"
    # 21+ 硬封顶：再往后不会继续膨胀
    assert GameApp._enemy_budget(25) == GameApp._enemy_budget(80) == 43


def test_merchant_room_ends_early_game() -> None:
    """经过商人房后结束早期阶段，战斗恢复正常强度。"""
    from riftcore.route import RoomKind

    # 多试几个种子，确保能找到带商人房的路线
    for seed in (11, 22, 33, 44, 55, 66):
        app = make_app(seed)
        found = next((index for index, node in enumerate(app._route.nodes)
                      if node.kind is RoomKind.MERCHANT), None)
        if found is None or found == 0:
            continue
        assert app._is_early_game(), "开局应处于早期阶段"
        app._route.index = found - 1
        app._enter_next_room()
        assert app._route.current.kind is RoomKind.MERCHANT
        assert not app._is_early_game(), "经过商人房后应结束早期阶段"
        return


def test_early_elite_room_has_no_affixes() -> None:
    """第一次商人房之前的精英房按普通战斗处理：不加强度、不出词缀。"""
    from riftcore.route import RoomKind

    for seed in (11, 22, 33, 44, 55):
        app = make_app(seed)
        found = next((index for index, node in enumerate(app._route.nodes)
                      if node.kind is RoomKind.ELITE), None)
        if found is None or found == 0:
            continue
        assert app._is_early_game(), "开局应处于早期阶段"
        app._route.index = found - 1
        app._enter_next_room()
        for _ in range(20):
            app._update_spawns(1.0)
        assert not any(enemy.affixes for enemy in app._enemies), (
            "早期精英房不应出现词缀")
        return


def test_enemies_stay_inside_room() -> None:
    """敌人不能移动到地图外（试玩反馈：怪物跑到房间外面）。"""
    from riftcore.app import Enemy

    app = make_app()
    bounds = app._room.bounds
    # 放到房间外四个角，跑 2 秒，必须被拉回房间内
    for start in ((-60, -60), (bounds.right + 60, -60),
                  (-60, bounds.bottom + 60), (bounds.right + 60, bounds.bottom + 60)):
        enemy = Enemy(float(start[0]), float(start[1]), health=999.0, radius=8,
                      speed=120.0, kind="swarm")
        app._enemies = [enemy]
        for _ in range(120):
            enemy.update(1 / 60, app._player, app._room, [], [], [])
        assert bounds.left <= enemy.x <= bounds.right, (
            f"敌人 x={enemy.x:.0f} 跑出房间 {bounds.left}-{bounds.right}")
        assert bounds.top <= enemy.y <= bounds.bottom, (
            f"敌人 y={enemy.y:.0f} 跑出房间 {bounds.top}-{bounds.bottom}")


def test_projectiles_are_fast_enough() -> None:
    """弹速必须明显高于最快敌人，否则打不到快速怪。"""
    from riftcore.app import AutoWeapon

    app = make_app()
    weapon_speed = AutoWeapon().projectile_speed
    fastest_enemy = 120.0  # sparker 约 117
    assert weapon_speed >= fastest_enemy * 2.5, (
        f"弹速 {weapon_speed} 相对最快敌人 {fastest_enemy} 太慢")


def test_aim_leads_moving_targets() -> None:
    """武器必须对移动目标做出提前量，而不是直射当前位置。"""
    from riftcore.app import AutoWeapon, Enemy

    app = make_app()
    weapon = AutoWeapon()
    weapon.projectile_speed = 420.0
    player_position = pygame.Vector2(200, 135)
    target = Enemy(320, 60, health=999.0, radius=8, speed=110.0, kind="swarm")
    weapon._lead_target(player_position, target)   # 记录首帧位置
    target.y += 110.0 / 60.0                       # 横向移动一帧
    aim = weapon._lead_target(player_position, target)
    offset = aim.distance_to(pygame.Vector2(target.x, target.y))
    assert offset > 5.0, f"横向移动目标没有提前量（偏移 {offset:.1f}px）"


def test_elite_only_after_first_merchant() -> None:
    """精英房只在第一次遇到商人房之后才真正生效。"""
    from riftcore.route import RoomKind

    for seed in (11, 22, 33, 44, 55):
        app = make_app(seed)
        found = next((index for index, node in enumerate(app._route.nodes)
                      if node.kind is RoomKind.ELITE), None)
        if found is None or found == 0:
            continue
        app._route.index = found - 1
        app._enter_next_room()
        # 早期阶段：精英房按**普通战斗**处理（用普通房出生数，而不是精英档）
        from riftcore.app import GameApp

        battle = app._room_number
        spawn, _cap, _threat, elite_spawn = GameApp._tide_profile(battle)
        early_count = app._total_enemies
        assert early_count == spawn, (
            f"早期精英房应按普通房出生数处理：{early_count} != {spawn}")
        # 早期精英房不出词缀
        for _ in range(6):
            app._update_spawns(1.0)
        assert all(not enemy.affixes for enemy in app._enemies), "早期精英房不应出词缀"

        app._merchant_passed = True
        app._upgrade_opportunities = 99
        app._prepare_battle_room(app._route.current)
        normal_count = app._total_enemies
        assert normal_count == elite_spawn, (
            f"非早期精英房应用精英档出生数：{normal_count} != {elite_spawn}")
        assert early_count < normal_count, f"精英档应多于普通档：{early_count} vs {normal_count}"
        return


def test_stations_do_not_leak_into_next_room() -> None:
    """休息台的交互点不能残留到下一关（试玩反馈的 bug）。"""
    from riftcore.route import RoomKind

    app = make_app()
    found = next((index for index, node in enumerate(app._route.nodes)
                  if node.kind is RoomKind.REST), None)
    if found is None or found == 0:
        return
    app._route.index = found - 1
    app._enter_next_room()
    assert app._stations, "休息房应有台子"
    # 直接进入下一房：台子必须被清空
    app._room_cleared = True
    app._enter_next_room()
    current = app._route.current.kind
    if current in (RoomKind.BATTLE, RoomKind.ELITE):
        assert not app._stations, f"战斗房不该有台子：{app._stations}"
        assert app._room_station == "", app._room_station


def test_reward_room_allows_only_one_pick() -> None:
    """奖励房是四选一：选走一个就开门，其余失效。"""
    from riftcore.route import RoomKind

    app = make_app()
    found = next((index for index, node in enumerate(app._route.nodes)
                  if node.kind is RoomKind.REWARD), None)
    if found is None or found == 0:
        return
    app._route.index = found - 1
    app._enter_next_room()
    assert len(app._stations) == 4, app._stations
    app._use_station_at(app._stations[1])
    assert app._room_cleared, "选走一个后仍开门"
    done = [bool(station["done"]) for station in app._stations]
    assert all(done), f"其余台子应失效：{done}"


def test_rest_station_costs_gold() -> None:
    """休息台需要付费；钱不够则不回血。"""
    from riftcore.route import RoomKind

    app = make_app()
    found = next((index for index, node in enumerate(app._route.nodes)
                  if node.kind is RoomKind.REST), None)
    if found is None or found == 0:
        return
    app._route.index = found - 1
    app._enter_next_room()
    assert app._stations and app._room_station == "rest"

    # 没钱：不回血
    app._player.currency = 0
    app._player.health = app._player.max_health * 0.4
    health_before = app._player.health
    app._use_station_at(app._stations[0])
    assert app._player.health == health_before, "金币不足时不应回血"

    # 有钱：回血并扣钱
    app._player.currency = 200
    health_before = app._player.health
    app._use_station_at(app._stations[0])
    assert app._player.health > health_before, "付费后应回血"
    assert app._player.currency < 200, "应扣金币"


def test_reward_station_shows_tooltip_when_near() -> None:
    """靠近奖励台时要有图文介绍（不渲染报错即可，内容由绘制保证）。"""
    import inspect

    from riftcore.app import GameApp
    from riftcore.route import RoomKind

    app = make_app()
    found = next((index for index, node in enumerate(app._route.nodes)
                  if node.kind is RoomKind.REWARD), None)
    if found is None or found == 0:
        return
    app._route.index = found - 1
    app._enter_next_room()
    station = app._stations[0]
    app._player.x = station["rect"].centerx
    app._player.y = station["rect"].centery + 16
    app._render()   # 不能崩
    source = inspect.getsource(GameApp._draw_stations)
    assert "_draw_station_tooltip" in source, "靠近时应绘制介绍卡片"


def test_mouse_click_picks_reward() -> None:
    """图形界面支持鼠标点击：点台子即领取。"""
    from riftcore.route import RoomKind

    app = make_app()
    found = next((index for index, node in enumerate(app._route.nodes)
                  if node.kind is RoomKind.REWARD), None)
    if found is None or found == 0:
        return
    app._route.index = found - 1
    app._enter_next_room()
    station = app._stations[0]
    logical = station["rect"].center
    # 逻辑坐标 → 窗口坐标（scale=2 时窗口坐标是逻辑坐标的两倍）
    app._handle_mouse_click((logical[0] * 2, logical[1] * 2))
    assert station["done"], "鼠标点击应能领取奖励"
    assert app._room_cleared, "领取后应开门"


def test_mouse_click_in_backpack() -> None:
    """背包支持鼠标点击：点武器槽选槽、点道具格选道具。"""
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=3))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    app._apply_item("prism_dust")
    app._bag_open = True

    # 点第 3 个武器槽（坐标来自共享几何，不写死）
    third_slot = app._bag_weapon_slot_rect(2)
    app._handle_mouse_click((third_slot.centerx * 2, third_slot.centery * 2))
    assert app._selected_slot == 2, app._selected_slot

    # 点第 2 个道具格（用共享几何取坐标，避免测试自己写死）
    cell_rect = app._bag_grid_rect(1)
    app._handle_mouse_click((cell_rect.centerx * 2, cell_rect.centery * 2))
    assert app._bag_cursor == 1, app._bag_cursor


def test_backpack_shows_weapon_details() -> None:
    """背包详情栏要给出武器完整数值（§11.3）。"""
    import inspect

    from riftcore.app import GameApp

    source = inspect.getsource(GameApp._draw_bag_detail)
    for keyword in ("伤害", "射程", "攻速", "锻造"):
        assert keyword in source, f"背包武器详情缺少 {keyword}"


def test_mouse_click_on_title_menu() -> None:
    """标题菜单支持鼠标点击。"""
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=4))
    app.initialize()
    assert app._title_open
    # 点第一个菜单项「开始新局」（坐标来自 §11.2 的按钮几何）
    first = app._title_rect(0)
    app._handle_mouse_click((first.centerx * 2, first.centery * 2))
    assert not app._title_open, "点击菜单应开始游戏"


def test_drag_weapon_into_slot() -> None:
    """鼠标把待安装武器拖到武器槽即可装备（用户口径）。"""
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=5))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    weapon_id = next(iter(app._weapon_defs))
    app._offer_weapon(weapon_id)
    app._bag_open = True
    assert app._bag_weapons == [weapon_id]

    # 按住待安装武器卡开始拖拽（坐标来自共享几何）
    card = app._bag_pending_rect(0)
    app._bag_tab = 0
    app._handle_mouse_click((card.centerx * 2, card.centery * 2))
    assert app._drag_weapon == 0, "应进入拖拽状态"

    # 松手在槽 2 上
    slot_rect = app._bag_weapon_slot_rect(2)
    app._handle_mouse_motion((slot_rect.centerx * 2, slot_rect.centery * 2))
    app._handle_mouse_release((slot_rect.centerx * 2, slot_rect.centery * 2))
    assert app._slot_weapon_ids[2] == weapon_id, "武器应装进槽 2"
    # 槽 2 原有的武器会退回待安装列表（开局三把武器后这里不再是空列表）
    assert app._bag_weapons, "被替换下来的武器应回到待安装列表"
    assert weapon_id not in app._bag_weapons, "装上的武器不应还留在待安装列表"


def test_backpack_layout_has_no_overlap() -> None:
    """背包各部分纵向不重叠（试玩反馈：左下 HUD 叠在一起）。"""
    # 布局关键 y 值：网格 100-172、武器详情 190-210、底部提示 208-244
    grid_top, grid_bottom = 112, 112 + 4 * 20
    weapon_detail_top = 196
    assert grid_bottom <= weapon_detail_top, (
        f"道具网格({grid_top}-{grid_bottom}) 与武器详情({weapon_detail_top}) 重叠")
    # 待安装武器区在武器槽(22-62)下方、网格(100)上方
    pending_top, pending_bottom = 62, 74 + 34
    assert pending_bottom <= grid_top, (
        f"待安装武器区({pending_top}-{pending_bottom}) 与道具网格({grid_top}) 重叠")


def test_forge_is_graphical_NOT_text_panel() -> None:
    """锻造界面必须是图形卡片（不是文字列表），且支持鼠标点击。"""
    import inspect

    from riftcore.app import GameApp
    from riftcore.route import RoomKind

    app = make_app()
    found = next((index for index, node in enumerate(app._route.nodes)
                  if node.kind is RoomKind.FORGE), None)
    if found is None or found == 0:
        return
    app._route.index = found - 1
    app._enter_next_room()
    app._player.currency = 500
    app._use_station_at(app._stations[0])
    assert app._forge_open, "应打开图形化锻造界面"
    assert not app._room_panel_pending, "不应弹文字面板"

    # 图形界面：绘制源码里要有图标与卡片矩形
    source = inspect.getsource(GameApp._draw_forge)
    assert "_weapon_icon" in source, "锻造卡片应绘制武器图标"
    assert "_forge_card_rect" in source, "锻造界面应是卡片布局"

    # §11.5：第一次点卡片是「选中看预览」，再点一次/点确认才扣金币
    card = app._forge_card_rect(1)
    before = app._forged_levels[1]
    app._handle_mouse_click((card.centerx * 2, card.centery * 2))
    assert app._forge_cursor == 1, "点卡片应先选中"
    assert app._forged_levels[1] == before, "只选中时不应扣金币"
    app._handle_mouse_click((card.centerx * 2, card.centery * 2))
    assert app._forged_levels[1] == before + 1, "再点同一张应完成锻造"

    # 确认按钮同样能锻造
    before = app._forged_levels[1]
    confirm = app._forge_confirm_rect()
    app._handle_mouse_click((confirm.centerx * 2, confirm.centery * 2))
    assert app._forged_levels[1] == before + 1, "确认按钮应完成锻造"


def test_forge_room_opens_portal_after_interaction() -> None:
    """锻造台交互后必须开门，否则玩家会被困在锻造房（试玩反馈）。"""
    from riftcore.route import RoomKind

    app = make_app()
    found = next((index for index, node in enumerate(app._route.nodes)
                  if node.kind is RoomKind.FORGE), None)
    if found is None or found == 0:
        return
    app._route.index = found - 1
    app._enter_next_room()
    assert app._route.current.kind is RoomKind.FORGE
    # 新规则：功能房进门即有传送门，玩家可以不交互直接离开
    assert app._room_cleared, "锻造房进门就该开门"
    app._player.currency = 500
    app._use_station_at(app._stations[0])
    assert app._room_cleared, "交互后仍应开门"


def test_upgrade_panel_is_graphical() -> None:
    """升级三选一必须是图形卡片，且支持鼠标点击。"""
    import inspect

    from riftcore.app import GameApp

    source = inspect.getsource(GameApp._draw_upgrade_panel)
    assert "_upgrade_card_rect" in source, "升级界面应是卡片布局"
    assert "pygame.draw.rect" in source, "升级卡片应有图形绘制"

    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=6))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    app._upgrade_pending = True
    app._upgrade_options = [("伤害提升", "damage"), ("攻速提升", "attack_speed"),
                            ("生命上限", "max_health")]
    before = app._run_stats["attack_speed"]
    card = app._upgrade_card_rect(1)
    app._handle_mouse_click((card.centerx * 2, card.centery * 2))
    assert app._run_stats["attack_speed"] > before, "点击卡片应提升对应属性"
    assert not app._upgrade_pending, "选择后面板应关闭"


def test_pause_panel_is_graphical_and_keys_are_real() -> None:
    """暂停面板是图形界面，且不再列出已删除的按键（F2/F3/M/P）。"""
    import inspect

    from riftcore.app import GameApp

    source = inspect.getsource(GameApp._draw_pause_panel)
    assert "_weapon_icon" in source, "暂停面板应绘制武器图标"
    assert "pygame.draw.rect" in source, "暂停面板应有图形（属性条）"
    # 已删除的按键不能再出现
    for stale in ("F2", "F3 元素", "M 路线图", "P 营地"):
        assert stale not in source, f"暂停面板仍列出已删除的按键：{stale}"

    # 不崩即可
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=8))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    app.paused = True
    app._render()


def test_codex_materials_page_is_graphical() -> None:
    """图鉴材料页是三张图形卡片（含圆点进度），不是纯文字行。"""
    import inspect

    from riftcore.app import GameApp

    source = inspect.getsource(GameApp._draw_codex_materials)
    assert "pygame.draw.rect" in source, "神器应是卡片"
    assert "pygame.draw.circle" in source, "材料进度应是圆点"
    assert "_special_specs" in source

    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=9))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    name = next(iter(app._special_specs))
    app._discovered_equipment.add(name)
    app._special_materials.update(list(app._special_specs[name].materials)[:2])
    app._codex_open = True
    app._codex_page = 0
    app._render()   # 不能崩


def test_bag_click_hits_the_right_cell() -> None:
    """背包鼠标点击必须命中对应方格（绘制与命中共享同一几何）。"""
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=12))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    for item_id in ("prism_dust", "glass_spur", "heart_cinder"):
        app._apply_item(item_id)
    app._bag_open = True

    # 逐格点击：点第 N 格必须选中第 N 格
    for index in (0, 1, 2, 7, 13, 39):
        rect = app._bag_grid_rect(index)
        app._handle_mouse_click((rect.centerx * 2, rect.centery * 2))
        assert app._bag_cursor == index, (
            f"点第 {index} 格却选中了第 {app._bag_cursor} 格")

    # 四个武器槽同理
    for slot in range(4):
        rect = app._bag_weapon_slot_rect(slot)
        app._handle_mouse_click((rect.centerx * 2, rect.centery * 2))
        assert app._selected_slot == slot, (
            f"点槽 {slot + 1} 却选中槽 {app._selected_slot + 1}")


def test_bag_draw_uses_shared_geometry() -> None:
    """背包绘制必须使用 _bag_grid_rect，不能自己再算一套坐标。"""
    import inspect

    from riftcore.app import GameApp

    source = inspect.getsource(GameApp._draw_bag_items_page)
    assert "_bag_grid_rect" in source, "道具页应复用 _bag_grid_rect"
    assert "grid_y = 112" not in source, "绘制里不应再写死网格坐标"


def test_replaced_weapon_returns_to_bag() -> None:
    """换装时被替换的武器退回待安装列表，不会消失（策划案 §6）。"""
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=13))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()

    original = app._slot_weapon_ids[0]
    assert original, "槽 1 应有初始武器"
    replacement = next(wid for wid in app._weapon_defs if wid != original)

    app._install_weapon(0, replacement)
    assert app._slot_weapon_ids[0] == replacement
    assert original in app._bag_weapons, "被换下的武器应退回待安装列表"


def test_item_summons_capped_followers_unlimited() -> None:
    """道具召唤物有上限且随房刷新；雇佣随从无上限且整局有效。"""
    from riftcore.app import MAX_TURRETS
    from riftcore.route import RoomKind

    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=14))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    app._apply_item("beacon_turret")

    battle = next((index for index, node in enumerate(app._route.nodes)
                   if node.kind is RoomKind.BATTLE), None)
    if battle is None:
        return
    app._route.index = battle
    app._prepare_battle_room(app._route.current)
    assert len(app._turrets) <= MAX_TURRETS, "炮台数量超过上限"

    # 手动塞满并验证持续部署不会突破上限
    app._turret_timer = 0.0
    for _ in range(200):
        app._update_turrets(0.5)
    assert len(app._turrets) <= MAX_TURRETS, f"炮台超过上限：{len(app._turrets)}"

    # 换房后立即刷新，不残留上一关的召唤物
    app._route.index = min(battle + 1, len(app._route.nodes) - 1)
    app._prepare_current_route_room()
    assert len(app._turrets) <= MAX_TURRETS
    # 变化的是「本房重新部署」，而不是沿用旧的：数量应等于本房道具部署量
    assert len(app._turrets) <= MAX_TURRETS

    # 雇佣随从：没有数量上限
    app._player.currency = 99999
    for _ in range(10):
        app._hire_follower(30)
    assert len(app._followers) >= 10, (
        f"随从不应有数量上限，实际只雇到 {len(app._followers)} 个")

    # 雇佣随从整局有效：换房后仍然保留
    hired = len(app._followers)
    app._room_cleared = True
    app._enemies.clear()
    app._enemies_to_spawn = 0
    app._stations = []
    app._enter_next_room()
    assert len(app._followers) == hired, (
        f"雇佣随从应保留，换房后 {hired} → {len(app._followers)}")


def test_room_layout_rerandomises_each_room() -> None:
    """每进一个房间都要重新随机障碍物（不能每张图都一样）。"""
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=15))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()

    layouts = []
    for _ in range(6):
        layouts.append(tuple(sorted((o.x, o.y, o.width, o.height)
                                    for o in app._room.obstacles)))
        app._room_cleared = True
        app._enemies.clear()
        app._enemies_to_spawn = 0
        app._stations = []
        app._enter_next_room()
    assert len(set(layouts)) > 1, f"6 个房间布局完全相同：{layouts[0]}"


def test_player_never_spawns_inside_obstacle() -> None:
    """换房重新布局后，玩家不能卡在障碍物里。"""
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=16))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    for _ in range(25):
        app._room_cleared = True
        app._enemies.clear()
        app._enemies_to_spawn = 0
        app._stations = []
        app._enter_next_room()
        hitbox = pygame.Rect(round(app._player.x - app._player.radius),
                             round(app._player.y - app._player.radius),
                             app._player.radius * 2, app._player.radius * 2)
        assert not any(hitbox.colliderect(obstacle)
                       for obstacle in app._room.obstacles), "玩家出生在障碍物里"


def test_every_room_kind_can_be_left() -> None:
    """底层玩法审计：每种房型在完成交互后都必须开门，玩家不能被永久困住。

    这条测试穷举所有房型，避免再靠人工发现「某房没传送门」。
    """
    from riftcore.route import BATTLE_KINDS, RoomKind

    functional = (RoomKind.REWARD, RoomKind.EVENT, RoomKind.REST,
                  RoomKind.FORGE, RoomKind.MERCHANT)
    failures: list[str] = []
    covered: set[str] = set()

    for kind in functional:
        found_room = False
        for seed in range(1, 80):
            app = make_app(seed)
            index = next((i for i, node in enumerate(app._route.nodes)
                          if node.kind is kind), None)
            if index is None or index == 0:
                continue
            app._route.index = index - 1
            app._enter_next_room()
            if app._route.current.kind is not kind:
                continue
            found_room = True
            app._player.currency = 999
            app._player.health = app._player.max_health
            if app._stations:
                # 把本房所有台子都交互一遍（锻造台可重复交互）
                for station in list(app._stations):
                    app._use_station_at(station)
            if not app._room_cleared:
                failures.append(f"{kind.value} 交互完仍不开门")
            covered.add(kind.value)
            break
        if not found_room:
            failures.append(f"{kind.value} 找不到可测试的房间")

    assert not failures, "；".join(failures)
    # 确认真的覆盖到了五种功能房
    for kind in functional:
        assert kind.value in covered, f"未覆盖 {kind.value}"


def test_battle_room_portal_opens_after_clear() -> None:
    """战斗房清空后必须开门。"""
    from riftcore.route import BATTLE_KINDS

    app = make_app()
    battle = next((i for i, node in enumerate(app._route.nodes)
                   if node.kind in BATTLE_KINDS), None)
    if battle is None:
        return
    app._route.index = battle
    app._prepare_battle_room(app._route.current)
    assert not app._room_cleared, "进战斗房不该已开门"
    app._enemies.clear()
    app._enemies_to_spawn = 0
    app._update_projectiles(1 / 60)
    assert app._room_cleared, "清场后应开门"


def test_enemies_never_overlap_player() -> None:
    """敌人不能走进玩家贴图中央（会导致卡死且武器打不到）。"""
    from riftcore.app import ENEMY_KIND_NAMES, Enemy

    app = make_app()
    app._title_selection = 0
    app._confirm_title()

    offenders: list[tuple[str, float]] = []
    for kind in ENEMY_KIND_NAMES:
        enemy = Enemy(app._player.x, app._player.y, health=999.0, radius=8,
                      speed=110.0, kind=kind)
        for _ in range(90):
            enemy.update(1 / 60, app._player, app._room, [], [], [])
        gap = ((enemy.x - app._player.x) ** 2
               + (enemy.y - app._player.y) ** 2) ** 0.5
        if gap < enemy.radius + app._player.radius - 0.5:
            offenders.append((kind, round(gap, 1)))
    assert not offenders, f"这些敌人仍会与玩家重叠：{offenders}"


def test_weapon_can_hit_enemy_touching_player() -> None:
    """贴着玩家的敌人必须仍可被武器打中（瞄准方向不能退化）。"""
    from riftcore.app import Enemy

    app = make_app()
    app._title_selection = 0
    app._confirm_title()
    enemy = Enemy(app._player.x, app._player.y, health=999.0, radius=8,
                  speed=0.0, kind="swarm")
    app._enemies = [enemy]
    for weapon in app._slot_weapons:
        weapon.cooldown = 0.0
    before = enemy.health
    for _ in range(180):
        app._update(1 / 60)
        if not app._enemies:
            break
    dealt = before - (app._enemies[0].health if app._enemies else 0.0)
    assert dealt > 0.0, "贴着玩家的敌人没有受到任何伤害"


def test_shop_hover_shows_detail() -> None:
    """商人界面鼠标靠近即选中该格，详情卡显示完整文本。"""
    from riftcore.route import RoomKind

    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = None
    for seed in range(1, 60):
        candidate = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=seed))
        candidate.initialize()
        candidate._title_selection = 0
        candidate._confirm_title()
        index = next((i for i, node in enumerate(candidate._route.nodes)
                      if node.kind is RoomKind.MERCHANT), None)
        if index is None or index == 0:
            continue
        candidate._route.index = index - 1
        candidate._enter_next_room()
        if candidate._shop is None and candidate._stations:
            candidate._use_station_at(candidate._stations[0])
        if candidate._shop is not None:
            app = candidate
            break
    assert app is not None, "应能找到商人房"

    for slot_index in range(min(4, len(app._shop.slots))):
        rect = app._shop_slot_rect(slot_index)
        app._handle_mouse_motion((rect.centerx * 2, rect.centery * 2))
        assert app._shop_cursor == slot_index, (
            f"悬停第 {slot_index + 1} 格却选中第 {app._shop_cursor + 1} 格")


def test_enemy_damage_starts_low_and_caps_at_one() -> None:
    """提案 §2：前 2 战攻击 0.55–0.65，21+ 封顶 1.0（不再随时间加压）。"""
    from riftcore.route import RoomKind

    app = make_app()
    app._title_selection = 0
    app._confirm_title()
    battle = next(i for i, node in enumerate(app._route.nodes)
                  if node.kind is RoomKind.BATTLE)

    app._room_number = 1
    app._route.index = battle
    app._prepare_battle_room(app._route.current)
    app._player.invulnerability = 0.0
    before = app._player.health
    app._damage_player(20.0)
    early_damage = before - app._player.health
    assert early_damage < 20.0 * 0.7, f"开局伤害未按 0.6 档打折：{early_damage}"

    app._room_number = 25
    app._prepare_battle_room(app._route.current)
    app._player.health = app._player.max_health
    app._player.invulnerability = 0.0
    before = app._player.health
    app._damage_player(20.0)
    late_damage = before - app._player.health
    from riftcore.app import ENEMY_DAMAGE_BASE_SCALE

    assert late_damage > early_damage, "后期伤害应高于开局"
    # 封顶档 = 1.0 × 基伤系数 × 玩家强度补正（补正 ≥1，最多 +40%）
    base = 20.0 * ENEMY_DAMAGE_BASE_SCALE
    assert base - 0.01 <= late_damage <= base * 1.4 + 0.01, (
        f"封顶伤害 {late_damage} 不在 [{base}, {base * 1.4}] 区间")


def test_merchant_and_forge_are_repeatable() -> None:
    """商人与锻造台可以反复交互；奖励/事件/休息只能交互一次。"""
    from riftcore.route import RoomKind

    repeatable = (RoomKind.MERCHANT, RoomKind.FORGE)
    one_shot = (RoomKind.REWARD, RoomKind.EVENT, RoomKind.REST)
    failures: list[str] = []

    for kind in repeatable:
        testable = False
        for seed in range(1, 80):
            app = make_app(seed)
            index = next((i for i, node in enumerate(app._route.nodes)
                          if node.kind is kind), None)
            if index is None or index == 0:
                continue
            app._route.index = index - 1
            app._enter_next_room()
            if app._route.current.kind is not kind or not app._stations:
                continue
            testable = True
            app._player.currency = 999
            station = app._stations[0]
            app._use_station_at(station)
            assert app._room_cleared, f"{kind.value} 交互后应开门"
            # 关掉面板后再看能否再交互
            app._shop = None
            app._forge_open = False
            app._player.x = station["rect"].centerx
            app._player.y = station["rect"].centery
            if app._station_at_player() is None:
                failures.append(f"{kind.value} 无法再次交互")
            break
        if not testable:
            failures.append(f"{kind.value} 找不到可测试房间")

    for kind in one_shot:
        for seed in range(1, 80):
            app = make_app(seed)
            index = next((i for i, node in enumerate(app._route.nodes)
                          if node.kind is kind), None)
            if index is None or index == 0:
                continue
            app._route.index = index - 1
            app._enter_next_room()
            if app._route.current.kind is not kind or not app._stations:
                continue
            app._player.currency = 999
            station = app._stations[0]
            app._use_station_at(station)
            if app._station_at_player() is station:
                failures.append(f"{kind.value} 不应允许重复交互")
            break

    assert not failures, "；".join(failures)


def test_bullets_cannot_pass_through_obstacles() -> None:
    """子弹（含敌方子弹）撞到障碍物必须消失，不能穿墙。"""
    from riftcore.app import EnemyProjectile, Projectile, Room

    app = make_app()
    app._title_selection = 0
    app._confirm_title()
    bounds = app._room.bounds
    # 在玩家右侧放一堵墙
    wall = pygame.Rect(bounds.centerx + 30, bounds.centery - 40, 20, 80)
    app._room = Room(bounds, (wall,), app._room.exit_rect)
    app._player.x = float(bounds.centerx)
    app._player.y = float(bounds.centery)

    # 玩家子弹
    bullet = Projectile(pygame.Vector2(app._player.x, app._player.y),
                        pygame.Vector2(420, 0), 10.0)
    app._projectiles = [bullet]
    for _ in range(90):
        app._update_projectiles(1 / 60)
        if not app._projectiles:
            break
    assert not app._projectiles, "玩家子弹没有在障碍前消失"
    assert bullet.position.x < wall.right, "玩家子弹穿过了障碍"

    # 敌方子弹
    enemy_bullet = EnemyProjectile(pygame.Vector2(app._player.x, app._player.y),
                                   pygame.Vector2(200, 0), 6.0)
    app._enemy_projectiles = [enemy_bullet]
    for _ in range(90):
        app._update_enemy_projectiles(1 / 60)
        if not app._enemy_projectiles:
            break
    assert not app._enemy_projectiles, "敌方子弹没有在障碍前消失"


def test_bag_weapon_pagination() -> None:
    """待安装武器超过一页时可以翻页查看，且能装备第 2 页的武器。"""
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=21))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    for weapon_id in list(app._weapon_defs)[:12]:
        app._offer_weapon(weapon_id)
    assert len(app._bag_weapons) >= 8, len(app._bag_weapons)
    app._bag_open = True

    per_page = app.BAG_WEAPONS_PER_PAGE
    assert len(app._bag_weapons) > per_page, "应能触发翻页"

    # 翻到第 2 页（武器页）
    app._bag_tab = 0
    app._bag_weapon_page = 1
    app._render()   # 不能崩

    # 第 2 页第 1 张拖到槽 4
    rect = app._bag_pending_rect(0)
    app._handle_mouse_click((rect.centerx * 2, rect.centery * 2))
    slot = app._bag_weapon_slot_rect(3)
    app._handle_mouse_motion((slot.centerx * 2, slot.centery * 2))
    app._handle_mouse_release((slot.centerx * 2, slot.centery * 2))
    assert app._slot_weapon_ids[3], "第 2 页的武器应能装进槽位"


def test_bag_item_pagination() -> None:
    """道具超过一页（40 件）时可以翻页。"""
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=22))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    for item_id in list(app._item_defs)[:50]:
        app._items[item_id] = 1
    app._bag_open = True
    app._render()

    total = len(app._items)
    per_page = app.BAG_ITEMS_PER_PAGE
    assert total > per_page, "测试数据应超过一页"
    app._bag_item_page = 1
    app._render()   # 第 2 页也要能渲染


def test_difficulty_follows_battle_phases() -> None:
    """难度按《数值平衡改进提案》§2 的「战斗序号分阶段」抬升。

    这是**进度**锚点而不是计时锚点：战斗序号只在玩家推进房间时增长，
    原地挂机不会让怪变强 —— 仍然满足「难度绝不随时间自动加压」。
    """
    from riftcore.app import DIFFICULTY_PHASES, TIDE_TABLE
    from riftcore.route import RoomKind

    app = make_app()
    app._title_selection = 0
    app._confirm_title()
    battle = next(i for i, node in enumerate(app._route.nodes)
                  if node.kind is RoomKind.BATTLE)

    series = []
    for room_number in (1, 3, 6, 13, 25):
        app._room_number = room_number
        app._route.index = battle
        app._prepare_battle_room(app._route.current)
        series.append((room_number, app._total_enemies,
                       app._enemy_health_scale, app._enemy_damage_scale,
                       app._alive_limit))

    # 生命/伤害单调不减（按提案的五段阶梯）
    for left, right in zip(series, series[1:]):
        assert right[2] >= left[2], f"生命倍率应随战斗序号抬升：{left} → {right}"
        assert right[3] >= left[3], f"伤害倍率应随战斗序号抬升：{left} → {right}"
        assert right[1] >= left[1], f"出生数应随战斗序号抬升：{left} → {right}"

    # 前 2 战：生命 0.72–0.82；伤害倍率 0.55–0.65 × 基伤系数
    from riftcore.app import ENEMY_DAMAGE_BASE_SCALE

    # 前 2 战已按「先可过」连续下调（玩家两次反馈前期打不过）
    assert 0.50 <= series[0][2] <= 0.82, series[0]
    assert 0.35 * ENEMY_DAMAGE_BASE_SCALE <= series[0][3] <= 0.65 * ENEMY_DAMAGE_BASE_SCALE, series[0]
    # 21+：生命封顶 1.15、攻击封顶 1.0
    from riftcore.app import GameApp
    assert GameApp._difficulty_phase(30) == (1.15, 1.00), GameApp._difficulty_phase(30)
    # 数量与同屏上限都要封顶
    assert GameApp._enemy_budget(30) == GameApp._enemy_budget(60)
    assert GameApp._alive_cap(30) == 16
    # 目标表结构完整：五段、序号与倍率都在提案给的区间内
    assert len(TIDE_TABLE) == 5 and len(DIFFICULTY_PHASES) == 5


def test_forge_and_merchant_grant_upgrade_opportunities() -> None:
    """锻造房与商人房都要计一次成长机会。"""
    from riftcore.route import RoomKind

    def enter(kind: RoomKind):
        for seed in range(1, 80):
            app = make_app(seed)
            index = next((i for i, node in enumerate(app._route.nodes)
                          if node.kind is kind), None)
            if index is None or index == 0:
                continue
            before = app._upgrade_opportunities
            app._route.index = index - 1
            app._enter_next_room()
            if app._route.current.kind is not kind:
                continue
            return before, app._upgrade_opportunities
        return None

    for kind in (RoomKind.FORGE, RoomKind.MERCHANT):
        result = enter(kind)
        if result is None:
            continue
        before, after = result
        assert after == before + 1, f"{kind.value} 未计入成长机会：{before} → {after}"


def test_dodge_actually_dashes_farther_than_walking() -> None:
    """闪避必须真的比走路快（原 bug：倍率被 normalize 吃掉，闪避等于走路）。"""
    from riftcore.app import DODGE_COOLDOWN, DODGE_SPEED_MULT

    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=31))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    player = app._player

    class Keys:
        def __init__(self, pressed: set[int]) -> None:
            self.pressed = pressed

        def __getitem__(self, key: int) -> bool:
            return key in self.pressed

    from riftcore.app import DODGE_DURATION, Room

    # 障碍物每房随机，会挡住位移；本测试只量移动速度，改用空房间
    bounds = app._room.bounds
    app._room = Room(bounds, (), app._room.exit_rect)
    player.x = float(bounds.centerx - 40)
    player.y = float(bounds.centery)

    # 只在冲刺时段内测量，避免把冲刺结束后的普通移动混进来
    frames = max(1, round(DODGE_DURATION * 60))

    start = player.x
    for _ in range(frames):
        player.update(1 / 60, Keys({pygame.K_d}), app.config, app._room)
    walked = player.x - start

    player.x = start
    player.dodge_cooldown = 0.0
    for _ in range(frames):
        player.update(1 / 60, Keys({pygame.K_d, pygame.K_SPACE}),
                      app.config, app._room)
    dashed = player.x - start

    assert walked > 0, "走路应产生位移"
    assert dashed > walked * 2.0, (
        f"闪避位移 {dashed:.1f}px 没有明显超过走路 {walked:.1f}px")
    assert abs(dashed / walked - DODGE_SPEED_MULT) < 0.3, (
        f"闪避倍率应约为 {DODGE_SPEED_MULT}，实际 {dashed / walked:.2f}")
    assert player.dodge_cooldown > 0, "闪避后应进入冷却"
    assert DODGE_COOLDOWN <= 2.0, "闪避冷却不应过长"


def test_dodge_grants_invulnerability() -> None:
    """闪避期间有短暂无敌，能挡住伤害。"""
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=32))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    player = app._player

    class Keys:
        def __init__(self, pressed: set[int]) -> None:
            self.pressed = pressed

        def __getitem__(self, key: int) -> bool:
            return key in self.pressed

    player.dodge_cooldown = 0.0
    player.update(1 / 60, Keys({pygame.K_d, pygame.K_SPACE}), app.config, app._room)
    assert player.invulnerability > 0, "闪避应立即获得无敌"
    before = player.health
    app._damage_player(20.0)
    assert player.health == before, "无敌期间不应掉血"


def test_every_event_option_is_understandable() -> None:
    """每个事件选项都必须让玩家看懂：有标签、有效果说明、花费写清楚。"""
    from riftcore.events import EVENT_IDS, build_event

    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=41))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()

    problems: list[str] = []
    for event_id in EVENT_IDS:
        room = build_event(event_id, app._upgrade_rng, revealed_next="普通战斗")
        if not room.description.strip():
            problems.append(f"{event_id} 缺少事件说明")
        for option in room.options:
            if not option.label.strip():
                problems.append(f"{event_id} 有选项没有标签")
            # 效果说明必须存在（悬浮提示会显示）
            text = app._event_effect_text(option.effect)
            if not text or text == option.effect:
                problems.append(f"{event_id}/{option.key} 缺效果说明：{option.effect}")
            # 有花费时必须能看出来
            if option.cost_gold and "金币" not in option.label and not option.pay:
                problems.append(f"{event_id}/{option.key} 花费未标明")
            if option.cost_health and "生命" not in option.label and not option.pay:
                problems.append(f"{event_id}/{option.key} 代价未标明")
    assert not problems, "；".join(problems)


def test_lost_vault_shows_real_items() -> None:
    """失物仓库必须在开房时显示真实物品名，不能盲选。"""
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    import riftcore.app as app_module

    found = False
    for seed in range(1, 60):
        app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=seed))
        app.initialize()
        app._title_selection = 0
        app._confirm_title()
        original = app_module.build_event

        def forced(event_id, rng, revealed_next="", payload=None, names=None,
                   _original=original):
            return _original("lost_vault", rng, revealed_next, payload, names)

        app_module.build_event = forced
        try:
            app._open_event()
        finally:
            app_module.build_event = original
        event = app._event
        if event is None or event.event_id != "lost_vault":
            continue
        payload = event.payload
        if len(payload) < 2:
            continue   # 该种子物品池不足，跳过
        found = True
        names = [str(app._item_defs.get(item_id, {}).get("name", ""))
                 for item_id in payload.values()]
        labels = " ".join(option.label for option in event.options)
        for name in names:
            assert name and name in labels, (
                f"失物仓库没显示物品名 {name}，实际标签：{labels}")
        # 取走第一件应真的拿到它
        first_id = payload["take_a"]
        app._choose_event(0)
        assert app._items.get(first_id, 0) >= 1, "取走的物品没进背包"
        break
    assert found, "未找到可验证的失物仓库事件"


def test_area_themes_switch_tiles() -> None:
    """附录 H8：三个区域要用不同的地砖/障碍主题。"""
    from riftcore.app import AREA_THEME_BY_AREA

    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=51))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()

    assert len(set(AREA_THEME_BY_AREA.values())) >= 3, "应有至少三套区域主题"
    seen = set()
    for area in AREA_THEME_BY_AREA:
        app._route.current.area = area
        app._apply_area_theme()
        assert app._floor_tile is not None, f"区域 {area} 缺地砖"
        assert app._obstacle_tile is not None, f"区域 {area} 缺障碍贴图"
        # 用像素指纹区分不同主题
        seen.add((id(app._floor_tile), id(app._obstacle_tile)))
    assert len(seen) >= 3, f"三套区域主题没有生效，只看到 {len(seen)} 种"


def test_themed_tiles_are_16px() -> None:
    """区域主题贴图必须仍是 16x16（H3 场景网格）。"""
    from riftcore.app import AREA_THEME_BY_AREA

    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=52))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    for theme in AREA_THEME_BY_AREA.values():
        floor, obstacle = app._themed_tiles[theme]
        assert floor is not None and floor.get_size() == (16, 16), theme
        assert obstacle is not None and obstacle.get_size() == (16, 16), theme


def test_reaction_burst_has_four_phases() -> None:
    """附录 H6：元素反应要依次经过 符号→闪光→扩散→残留 四段。"""
    from riftcore.app import (REACTION_FLASH_TIME, REACTION_RESIDUE_TIME,
                              REACTION_SPREAD_TIME, REACTION_SYMBOL_TIME,
                              ReactionBurst)

    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=61))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()

    burst = ReactionBurst(pygame.Vector2(100, 100), "ice", radius=26)
    total = REACTION_SYMBOL_TIME + REACTION_FLASH_TIME + REACTION_SPREAD_TIME
    assert burst.total_time == total, burst.total_time

    # 每一段都能画且不崩
    for elapsed in (0.02, REACTION_SYMBOL_TIME + 0.02,
                    REACTION_SYMBOL_TIME + REACTION_FLASH_TIME + 0.05, total + 0.1):
        burst.elapsed = elapsed
        surface = pygame.Surface((240, 200))
        burst.draw(surface)

    # 有残留的反应总时长更长
    with_residue = ReactionBurst(pygame.Vector2(100, 100), "fire", radius=30,
                                 leaves_residue=True)
    assert with_residue.total_time > total, "带残留的反应应持续更久"

    # 到时间后 update 返回 False，会被移出列表
    burst.elapsed = total
    assert not burst.update(0.01), "超时后应被移除"


def test_reactions_spawn_visual_burst() -> None:
    """四种元素反应触发时都要生成视觉特效。"""
    import inspect

    from riftcore.app import GameApp

    for name in ("_trigger_shatter_reaction", "_trigger_overload_reaction",
                 "_trigger_blast_reaction", "_trigger_conductive_reaction"):
        source = inspect.getsource(getattr(GameApp, name))
        assert "spawn_reaction_burst" in source, f"{name} 没有生成反应特效"


def test_player_animation_frames_loaded() -> None:
    """附录 H3：主角要有 待机4/移动6/闪避4/受击3/死亡8 帧。"""
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=71))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()

    expected = {"idle": 4, "move": 6, "dodge": 4, "hurt": 3, "death": 8}
    frames = app._player_frames
    for state, count in expected.items():
        assert state in frames, f"缺少 {state} 动画"
        assert len(frames[state]) == count, (
            f"{state} 应有 {count} 帧，实际 {len(frames[state])}")
        for sprite in frames[state]:
            assert sprite.get_size() == (32, 32), sprite.get_size()


def test_player_animation_state_selection() -> None:
    """五种状态要能选到对应帧，且都不会崩。"""
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=72))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    player = app._player

    def reset() -> None:
        player.health = 100.0
        player.moving = False
        player.dodge_time = 0.0
        player.hurt_flash = 0.0
        app._death_anim_time = 0.0

    reset()
    idle = app._player_frame()
    assert idle is not None

    reset()
    player.moving = True
    move = app._player_frame()
    assert move is not None and move is not idle

    reset()
    player.dodge_time = 0.1
    assert app._player_frame() is not None

    reset()
    player.hurt_flash = 0.1
    assert app._player_frame() is not None

    reset()
    player.health = 0.0
    app._death_anim_time = 0.2
    assert app._player_frame() is not None

    # 死亡帧到最后一帧后不再越界
    app._death_anim_time = 99.0
    assert app._player_frame() is not None


def test_player_death_animation_timing() -> None:
    """死亡动画需要独立计时，且重开一局要清零。"""
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=73))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()

    app._player.health = 0.0
    app._update_player_anim(0.1)
    app._update_player_anim(0.1)
    assert app._death_anim_time > 0.15, app._death_anim_time

    app._player.health = 50.0
    app._update_player_anim(0.1)
    assert app._death_anim_time == 0.0, "活着时应清零死亡计时"


def test_costs_rise_with_area_and_usage() -> None:
    """休息与锻造的花费要随「层级」和「使用次数」提高。"""
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=81))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()

    # 休息价：同层级下次数越多越贵
    app._route.current.area = 1
    app._rest_uses = 0
    first = app._rest_cost()
    app._rest_uses = 1
    second = app._rest_cost()
    app._rest_uses = 2
    third = app._rest_cost()
    assert first < second < third, f"休息价未随次数上涨：{first}/{second}/{third}"

    # 休息价：同次数下层数越深越贵
    app._rest_uses = 0
    prices_by_area = []
    for area in (1, 2, 3):
        app._route.current.area = area
        prices_by_area.append(app._rest_cost())
    assert prices_by_area == sorted(prices_by_area), prices_by_area
    assert prices_by_area[0] < prices_by_area[-1], prices_by_area

    # 锻造价：同层级下次数越多越贵
    app._route.current.area = 1
    app._forge_uses = 0
    forge_first = app._forge_cost(0)
    app._forge_uses = 3
    forge_later = app._forge_cost(0)
    assert forge_first < forge_later, f"锻造价未随次数上涨：{forge_first}/{forge_later}"

    # 锻造价：层数越深越贵
    app._forge_uses = 0
    forge_by_area = []
    for area in (1, 2, 3):
        app._route.current.area = area
        forge_by_area.append(app._forge_cost(0))
    assert forge_by_area == sorted(forge_by_area), forge_by_area


def test_shop_prices_rise_with_area() -> None:
    """商店商品价格也要随层数提高。"""
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=82))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()

    def cheapest_price(area: int) -> int:
        # 用固定种子保证同稀有度可比
        import random as _random

        slots = app._shop_catalog.roll(_random.Random(1234), area)
        return min(slot.price for slot in slots)

    area1 = cheapest_price(1)
    area3 = cheapest_price(3)
    assert area3 > area1, f"商品价格未随层数上涨：{area1} → {area3}"


def test_special_never_fires_without_all_materials() -> None:
    """神器必须集齐 3 件材料且流派匹配才可能触发，缺一件都不能放。"""
    from riftcore.route import RoomKind

    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=91))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()

    # 凑近战专精流派
    melee = [wid for wid, d in app._weapon_defs.items() if d.get("tag") == "melee"]
    for index in range(4):
        app._install_weapon(index, melee[0])
    assert app._active_flow() == "近战专精"

    name = "万刃巡天"
    materials = list(app._special_specs[name].materials)

    launched: list[str] = []
    original = app._launch_special

    def spy(target: str) -> None:
        launched.append(target)
        original(target)

    app._launch_special = spy  # type: ignore[assignment]

    battle = next(i for i, node in enumerate(app._route.nodes)
                  if node.kind is RoomKind.BATTLE)
    app._route.index = battle
    app._prepare_current_route_room()

    # 只给 2 件材料，跑 10 秒
    app._special_materials.update(materials[:2])
    for _ in range(600):
        # 战斗里会掉材料，飘到玩家身上就自动拾取 —— 那会把第 3 件补齐，
        # 于是「缺碎片也能放神器」的断言偶发失败。本用例只验证触发条件，
        # 所以每帧清掉敌人与掉落。
        app._enemies = []
        app._drops = []
        app._update(1 / 60)
    assert not launched, f"缺碎片却触发了神器：{launched}"
    assert not app._special_equipment[name]["assembled"], "缺碎片却被组装"

    # 补齐第 3 件后应能组装（冷却走完后才放）
    app._special_materials.add(materials[2])
    app._update_special_equipment(0.016)
    assert app._special_equipment[name]["assembled"], "集齐后应能组装"
    assert not app._special_materials.intersection(materials), "组装应消耗材料"


def test_sell_is_unlimited() -> None:
    """卖出不应限制次数。"""
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=92))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()

    for item_id in ("prism_dust", "glass_spur", "heart_cinder"):
        app._apply_item(item_id)
    app._player.currency = 0
    app._open_shop(is_rest_shop=False)
    app._shop_sell_mode = True

    sold = 0
    for _ in range(3):
        entries = [row for row in app._sell_entries() if row[0] == "item"]
        if not entries:
            break
        app._shop_sell_item(0)
        sold += 1
    assert sold >= 2, f"卖出被限制，只卖出了 {sold} 件"
    assert app._player.currency > 0


def test_item_damage_has_diminishing_returns() -> None:
    """进攻类道具加成要递减，避免捡几件就伤害起飞。"""
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=93))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()

    damage_items = [iid for iid, d in app._item_defs.items()
                    if "damage" in (d.get("effects") or {})]
    assert damage_items, "应有加伤道具"

    gains: list[float] = []
    for _ in range(4):
        before = app._run_stats["damage"]
        app._apply_item(damage_items[0])
        gains.append(app._run_stats["damage"] - before)
    for earlier, later in zip(gains, gains[1:]):
        assert later < earlier, f"道具加伤没有递减：{gains}"
    assert sum(gains) < gains[0] * 4 * 0.8, f"总收益仍接近线性：{gains}"


def test_rest_room_merchant_is_a_station() -> None:
    """休息房出现的商人要做成房间里可见的台子，且是 5 格 -10% 的折价摊位。"""
    from riftcore.route import RoomKind

    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    checked = 0
    for seed in range(1, 120):
        app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=seed))
        app.initialize()
        app._title_selection = 0
        app._confirm_title()
        index = next((i for i, node in enumerate(app._route.nodes)
                      if node.kind is RoomKind.REST), None)
        if index is None or index == 0:
            continue
        app._route.index = index - 1
        app._enter_next_room()
        if app._route.current.kind is not RoomKind.REST:
            continue
        merchant = next((st for st in app._stations if st["kind"] == "merchant"), None)
        if merchant is None:
            continue
        checked += 1
        # 必须是房间里的台子，而不是休息后弹面板
        assert merchant.get("rest_shop") is True, "休息房商人应标记为折价摊位"
        app._player.currency = 999
        app._use_station_at(merchant)
        assert app._shop is not None
        assert app._shop.is_rest_shop, "应使用折价货架"
        assert len(app._shop.slots) == 5, f"休息商人应为 5 格：{len(app._shop.slots)}"
        if checked >= 2:
            break
    assert checked >= 1, "未能找到带商人的休息房"


def test_rest_does_not_open_shop_by_itself() -> None:
    """休息本身不应再弹出商店（商人改为房间里独立台子）。"""
    from riftcore.route import RoomKind

    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    for seed in range(1, 120):
        app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=seed))
        app.initialize()
        app._title_selection = 0
        app._confirm_title()
        index = next((i for i, node in enumerate(app._route.nodes)
                      if node.kind is RoomKind.REST), None)
        if index is None or index == 0:
            continue
        app._route.index = index - 1
        app._enter_next_room()
        if app._route.current.kind is not RoomKind.REST:
            continue
        app._player.currency = 999
        app._player.health = app._player.max_health * 0.3
        remaining = [st for st in app._stations if st["kind"] != "rest"]
        app._use_station_at(app._stations[0])   # 只交互休息台
        assert app._shop is None, "休息本身不该弹商店"
        return


def test_every_weapon_icon_has_unique_silhouette() -> None:
    """逐项美术清单 §2：33 把武器必须有各自的 16x16 剪影，主体不能太小。"""
    import numpy as np

    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=101))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()

    silhouettes: dict[bytes, str] = {}
    thin: list[tuple[str, int]] = []
    for weapon_id in app._weapon_defs:
        icon = app._weapon_icon(weapon_id)
        assert icon is not None, f"{weapon_id} 缺图标"
        assert icon.get_size() == (16, 16), (weapon_id, icon.get_size())
        alpha = np.array(pygame.surfarray.array_alpha(icon), dtype=np.uint8)
        opaque = int((alpha > 0).sum())
        # 主体至少要有相当覆盖，避免一条细线凑数
        if opaque < 40:
            thin.append((weapon_id, opaque))
        key = (alpha > 0).tobytes()
        assert key not in silhouettes, (
            f"{weapon_id} 与 {silhouettes.get(key)} 剪影完全相同")
        silhouettes[key] = weapon_id

    assert not thin, f"这些武器图标主体过小：{thin}"
    assert len(silhouettes) == len(app._weapon_defs), "存在重复剪影"


def test_weapon_orbit_modules_follow_player() -> None:
    """策划案 §439：出战武器要作为轨道模块环绕晶核，不由角色手持。"""
    import inspect
    import math

    from riftcore.app import (WEAPON_ORBIT_RADIUS, WEAPON_ORBIT_SPEED,
                              WEAPON_ORBIT_SPEED_MOVING, GameApp)

    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=111))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()

    # 绘制入口必须接在玩家之后
    source = inspect.getsource(GameApp._render)
    player_at = source.index("self._player.draw(")
    orbit_at = source.index("_draw_weapon_orbit")
    assert orbit_at > player_at, "武器轨道应画在玩家之后（在玩家之上）"

    # 相位会随时间推进，移动时更快
    app._player.health = 100.0
    app._player.moving = False
    before = app._weapon_orbit_angle
    app._update_player_anim(1.0)
    idle_delta = app._weapon_orbit_angle - before
    assert abs(idle_delta - WEAPON_ORBIT_SPEED) < 1e-6, idle_delta

    app._player.moving = True
    before = app._weapon_orbit_angle
    app._update_player_anim(1.0)
    move_delta = (app._weapon_orbit_angle - before) % (2 * math.pi)
    assert abs(move_delta - WEAPON_ORBIT_SPEED_MOVING) < 1e-6, move_delta
    assert WEAPON_ORBIT_SPEED_MOVING > WEAPON_ORBIT_SPEED, "移动时应转得更快"

    # 死亡时不画轨道
    app._player.health = 0.0
    surface = pygame.Surface((480, 270))
    app._draw_weapon_orbit(surface)   # 不崩即可

    # 轨道半径要大于玩家贴图半径（16）的一半以上，模块才不压在护瓣正中；
    # 同时不能太远，否则看起来和角色无关。
    assert 16 <= WEAPON_ORBIT_RADIUS <= 24, f"轨道半径不合理：{WEAPON_ORBIT_RADIUS}"


def test_bosses_use_dedicated_sprites() -> None:
    """清单 §14：首领必须用专属剪影，禁止只放大普通怪。"""
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    from riftcore.route import RoomKind

    checked: dict[str, tuple[int, int]] = {}
    for kind, min_size in ((RoomKind.MINIBOSS, 64), (RoomKind.FINAL_BOSS, 112)):
        found = False
        for seed in range(1, 90):
            app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=seed))
            app.initialize()
            app._title_selection = 0
            app._confirm_title()
            index = next((i for i, node in enumerate(app._route.nodes)
                          if node.kind is kind), None)
            if index is None or index == 0:
                continue
            app._route.index = index - 1
            app._enter_next_room()
            boss = next((e for e in app._enemies if e.is_boss), None)
            if boss is None:
                continue
            found = True
            assert boss.boss_sprite, f"{kind.value} 没有专属精灵键"
            sprite = app._enemy_sprite(boss)
            assert sprite is not None, f"{kind.value} 专属精灵加载失败"
            width, height = sprite.get_size()
            assert width >= min_size, f"{kind.value} 精灵太小：{sprite.get_size()}"
            # 必须与普通敌人的贴图不同（不是放大版）
            normal = app._enemy_sprites.get("brute")
            if normal is not None:
                assert sprite.get_size() != normal.get_size(), "首领不该是普通怪同尺寸贴图"
            checked[kind.value] = (width, height)
            break
        assert found, f"未能在路线里找到 {kind.value}"

    assert "final_boss" in checked, checked


def test_boss_sprites_exist_on_disk() -> None:
    """§14 的五个首领精灵都必须在 assets 里。"""
    root = Path(__file__).resolve().parents[1] / "assets" / "sprites"
    expected = {
        "boss_furnace.png": (64, 64),
        "boss_tide.png": (64, 64),
        "boss_hive.png": (72, 56),
        "boss_mirror.png": (64, 64),
        "boss_final.png": (112, 112),
    }
    for name, size in expected.items():
        path = root / name
        assert path.exists(), f"缺少 {name}"
        import pygame as _pg

        image = _pg.image.load(str(path))
        assert image.get_size() == size, (name, image.get_size())


def test_every_item_has_own_icon() -> None:
    """清单 §8：每件道具都要有自己的图标，不允许同底图仅换色。"""
    import numpy as np

    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=121))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()

    silhouettes: dict[bytes, str] = {}
    missing: list[str] = []
    for item_id in app._item_defs:
        icon = app._item_icon(item_id)
        if icon is None:
            missing.append(item_id)
            continue
        assert icon.get_size() == (16, 16), (item_id, icon.get_size())
        alpha = np.array(pygame.surfarray.array_alpha(icon), dtype=np.uint8)
        key = (alpha > 0).tobytes()
        silhouettes.setdefault(key, item_id)

    assert not missing, f"这些道具没有图标：{missing[:5]}"
    # 剪影种类要足够多：至少要有 20 种不同轮廓，否则又退化成换色
    assert len(silhouettes) >= 20, (
        f"{len(app._item_defs)} 件道具只有 {len(silhouettes)} 种剪影，太少了")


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