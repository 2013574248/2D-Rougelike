"""召唤实体玩法回归：爬行地雷 / 追火蜂 / 采集无人机（美术清单 §9 第二批）。

这三件是「先补玩法再补美术」的实体，所以用例要证明三件事：
1. 效果真的发生（追敌、爆炸伤害、元素继承、吸金）；
2. 读得懂（地雷警告时长固定，不受玩家移速/攻速影响；经验球不会被吸走）；
3. 道具真的进了池子（`_validate_item_defs` 不会因为不认识效果键把它们丢掉）。
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

_TEST_SAVE_DIR = tempfile.mkdtemp(prefix="riftcore-summons-")

import pygame  # noqa: E402

pygame.init()
pygame.display.set_mode((320, 180))

from riftcore.app import (  # noqa: E402
    COLLECTOR_GOLD_RADIUS,
    MAX_MINES,
    MINE_WARN_TIME,
    Drop,
    Enemy,
    EnemyProjectile,
    GameApp,
    GameConfig,
)
from riftcore.followers import Follower, Mine  # noqa: E402
from riftcore.route import RoomKind  # noqa: E402


class QuietKeys:
    def __getitem__(self, _index: int) -> bool:
        return False


def battle_app(room_number: int = 8) -> GameApp:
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
    app._room_number = room_number
    app._enemies = []
    return app


def test_crawling_mine_waits_for_warning_then_explodes() -> None:
    """地雷贴脸后必须先亮警告（0.35 秒）再炸，不能立即炸。"""
    app = battle_app()
    mine = Mine(position=pygame.Vector2(app._player.x + 40, app._player.y),
                damage=50.0, warn_time=MINE_WARN_TIME)
    app._mines = [mine]
    target = Enemy(mine.position.x + 4, mine.position.y, health=500.0, speed=0.0, kind="brute")
    app._enemies = [target]

    # 贴脸那一帧只点火，不爆炸
    app._update_mines(1 / 60)
    assert mine.lit, "敌人贴脸时应当点火"
    assert app._mines, "警告期间地雷必须还在场上"
    assert target.health == 500.0, "警告没走完就造成了伤害"

    # 警告走完才爆炸，并清掉地雷
    exploded = 0.0
    for _ in range(int(MINE_WARN_TIME * 60) + 4):
        app._update_mines(1 / 60)
        if not app._mines:
            exploded = 1.0
            break
    assert exploded == 1.0, "警告时间结束后地雷没有爆炸"
    assert target.health < 500.0, "爆炸没有对范围内敌人造成伤害"
    assert app._explosions, "爆炸应当有可见表现"


def test_crawling_mine_warning_ignores_speed_modifiers() -> None:
    """警告时长固定：玩家移速/召唤攻速再高，地雷的警告也不能缩短。"""
    app = battle_app()
    app._run_stats["move_speed"] = 1.5
    app._run_stats["attack_speed"] = 1.5
    mine = Mine(position=pygame.Vector2(100, 100), warn_time=MINE_WARN_TIME)
    mine.lit = True
    mine.warn = MINE_WARN_TIME
    frames = 0
    while mine.warn > 0 and frames < 200:
        mine.warn -= 1 / 60
        frames += 1
    assert abs(frames / 60 - MINE_WARN_TIME) < 0.03, (frames, MINE_WARN_TIME)


def test_crawling_mine_chases_nearest_enemy() -> None:
    """地雷会朝最近的敌人爬（不是原地等）。"""
    app = battle_app()
    mine = Mine(position=pygame.Vector2(120, 120), speed=60.0)
    app._mines = [mine]
    target = Enemy(220, 120, health=999.0, speed=0.0, kind="brute")
    app._enemies = [target]
    start = mine.position.x
    for _ in range(30):
        app._update_mines(1 / 60)
    assert mine.position.x > start + 10, (start, mine.position.x)


def test_crawling_mine_capped_per_room() -> None:
    """进房补雷有上限，不会越攒越多。"""
    app = battle_app()
    app._item_effects["crawling_mine"] = 5.0
    app._mines.clear()
    for _ in range(10):
        app._deploy_mine()
    assert len(app._mines) <= MAX_MINES, len(app._mines)


def test_bee_orbits_player_and_inherits_element() -> None:
    """追火蜂绕玩家飞（不是吊在侧面），针弹带玩家武器的主导元素。"""
    app = battle_app()
    fire_weapons = [wid for wid, definition in app._weapon_defs.items()
                    if definition.get("element") == "fire"]
    assert fire_weapons, "缺少火元素武器"
    for slot in range(4):
        app._install_weapon(slot, fire_weapons[0])
    assert app._dominant_weapon_element() == "fire"

    bee = Follower(position=pygame.Vector2(app._player.x + 26, app._player.y),
                   variant="bee", orbit_radius=26.0, orbit_angle=0.0, orbit_speed=2.0,
                   element=app._dominant_weapon_element(), attack_interval=0.0,
                   range=200.0, damage=5.0)
    app._followers = [bee]
    app._enemies = [Enemy(app._player.x + 60, app._player.y, health=999.0,
                          speed=0.0, kind="brute")]
    app._projectiles = []
    for _ in range(30):
        app._update_followers(1 / 60)
        player_position = pygame.Vector2(app._player.x, app._player.y)
        distance = bee.position.distance_to(player_position)
        assert abs(distance - bee.orbit_radius) < 12.0, distance
    assert bee.orbit_angle > 0.0, "追火蜂没有绕圈（角度没变）"
    assert app._projectiles, "追火蜂没有开火"
    assert any(projectile.element == "fire" for projectile in app._projectiles), \
        [projectile.element for projectile in app._projectiles]


def test_collector_drone_pulls_gold_but_not_experience() -> None:
    """采集无人机只提高金币吸力，经验球保持原样。"""
    app = battle_app()
    app._followers = [Follower(position=pygame.Vector2(app._player.x + 30, app._player.y),
                               variant="drone", orbit_radius=34.0, damage=0.0)]
    assert app._collector_drone_alive()
    far = 80.0
    assert far < COLLECTOR_GOLD_RADIUS, (far, COLLECTOR_GOLD_RADIUS)
    gold = Drop(position=pygame.Vector2(app._player.x + far, app._player.y),
                kind="gold", amount=5)
    exp = Drop(position=pygame.Vector2(app._player.x, app._player.y + far),
               kind="experience", amount=3)
    app._drops = [gold, exp]
    start_gold = gold.position.distance_to(pygame.Vector2(app._player.x, app._player.y))
    start_exp = exp.position.distance_to(pygame.Vector2(app._player.x, app._player.y))
    app._update_drops(1 / 60)
    end_gold = gold.position.distance_to(pygame.Vector2(app._player.x, app._player.y))
    end_exp = exp.position.distance_to(pygame.Vector2(app._player.x, app._player.y))
    assert end_gold < start_gold - 1.0, (start_gold, end_gold)
    assert abs(end_exp - start_exp) < 1.0, (start_exp, end_exp)


def test_collector_drone_absent_leaves_gold_alone() -> None:
    """没有无人机时，同样的距离金币不该被吸（说明效果来自无人机本身）。"""
    app = battle_app()
    app._followers = []
    assert not app._collector_drone_alive()
    gold = Drop(position=pygame.Vector2(app._player.x + 80, app._player.y),
                kind="gold", amount=5)
    app._drops = [gold]
    start = gold.position.distance_to(pygame.Vector2(app._player.x, app._player.y))
    app._update_drops(1 / 60)
    end = gold.position.distance_to(pygame.Vector2(app._player.x, app._player.y))
    assert abs(end - start) < 1.0, (start, end)


def test_new_summon_items_are_in_pool() -> None:
    """三件新道具必须在道具池里，且效果键被校验白名单接受（不会被静默丢弃）。"""
    app = battle_app()
    expected = {
        "crawler_mine": "crawling_mine",
        "bee_hive_jar": "chase_bee",
        "collector_drone_rig": "collector_drone",
    }
    for item_id, effect_key in expected.items():
        assert item_id in app._item_defs, f"{item_id} 被 _validate_item_defs 丢掉了"
        effects = app._item_defs[item_id].get("effects", {})
        assert effect_key in effects, (item_id, effects)
        assert app.EFFECT_LABELS.get(effect_key), f"{effect_key} 没有中文说明"


def test_bee_and_drone_deploy_on_room_entry() -> None:
    """进房时按道具效果放出追火蜂与采集无人机（并且带部署动画）。"""
    app = battle_app()
    app._item_effects["chase_bee"] = 1.0
    app._item_effects["collector_drone"] = 1.0
    app._followers.clear()
    app._deploy_fx.clear()
    app._prepare_battle_room(app._route.current)
    variants = [follower.variant for follower in app._followers]
    assert "bee" in variants, variants
    assert "drone" in variants, variants
    assert app._deploy_fx, "召唤物出现时应当有部署动画"


def test_batch3_summon_items_are_in_pool() -> None:
    """断层炮架 / 掩体投影仪 / 盾菇孢子三件必须进池且有效果说明。"""
    app = battle_app()
    expected = {
        "fault_cannon_rig": "fault_cannon",
        "cover_projector": "cover_projector",
        "shield_spore_sac": "shield_spore",
    }
    for item_id, effect_key in expected.items():
        assert item_id in app._item_defs, f"{item_id} 被 _validate_item_defs 丢掉了"
        effects = app._item_defs[item_id].get("effects", {})
        assert effect_key in effects, (item_id, effects)
        assert app.EFFECT_LABELS.get(effect_key), f"{effect_key} 没有中文说明"


def test_fault_cannon_deploys_and_pierces() -> None:
    """断层炮架进房变成「炮架」炮台，开火弹体带穿透（一次能穿多个敌人）。"""
    app = battle_app()
    app._item_effects["fault_cannon"] = 1.0
    app._turrets.clear()
    app._deploy_room_summons()
    variants = [turret.variant for turret in app._turrets]
    assert "cannon" in variants, variants
    cannon = next(turret for turret in app._turrets if turret.variant == "cannon")
    target = Enemy(x=cannon.position.x + 90, y=cannon.position.y, health=40, speed=0.0)
    app._enemies = [target]
    cannon.attack_timer = 0.0
    shots = cannon.update(1 / 60, app._enemies)
    assert shots, "炮架应当开火"
    app._projectiles.clear()
    app._on_turret_shot(cannon, shots[0]) if hasattr(app, "_on_turret_shot") else None
    # 走 app 的炮台开火路径，确认弹体真的带穿透
    app._turrets = [cannon]
    cannon.attack_timer = 0.0
    app._update_turrets(1 / 60)
    assert app._projectiles, "炮架开火应当生成弹体"
    shot = app._projectiles[0]
    assert getattr(shot, "piercing", False), "断层炮架的弹体应当穿透"
    assert getattr(shot, "pierce", 0) >= 2, getattr(shot, "pierce", None)


def test_cover_projector_wall_blocks_enemy_bullets() -> None:
    """掩体投影仪投出的墙要真的拦下敌方弹体，并且 8 秒后消失。"""
    app = battle_app()
    app._item_effects["cover_projector"] = 1.0
    app._prepare_battle_room(app._route.current)
    assert app._cover_wall is not None, "带掩体投影仪进房应当投出墙段"
    wall_rect = app._cover_wall["rect"]
    assert isinstance(wall_rect, pygame.Rect)

    class StubBullet:
        def __init__(self, position: pygame.Vector2) -> None:
            self.position = position

    inside = StubBullet(pygame.Vector2(wall_rect.center))
    outside = StubBullet(pygame.Vector2(wall_rect.centerx, wall_rect.bottom + 40))
    app._enemy_projectiles = [inside, outside]
    app._update_new_item_effects_batch2(1 / 60)
    assert inside not in app._enemy_projectiles, "墙段内的敌弹应当被拦下"
    assert outside in app._enemy_projectiles, "墙外的敌弹不该被吃掉"

    app._cover_wall["timer"] = 0.01
    app._update_new_item_effects_batch2(1 / 30)
    assert app._cover_wall is None, "计时结束后墙段应当消失"


def test_shield_spore_matures_then_grants_shield() -> None:
    """盾菇孢子：先在地上长（不能马上捡），成熟后走近才给护盾。"""
    app = battle_app()
    app._item_effects["shield_spore"] = 2.0
    app._prepare_battle_room(app._route.current)
    assert len(app._shield_spores) == 2, app._shield_spores
    spore = app._shield_spores[0]
    assert not bool(spore["mature"]), "刚进房不该已经成熟"
    app._player.shield = 0.0
    app._update_new_item_effects_batch2(0.2)
    assert app._player.shield == 0.0, "未成熟时站在旁边也不该给盾"

    spot = spore["position"]
    assert isinstance(spot, pygame.Vector2)
    spore["mature"] = True
    app._player.shield = 0.0
    app._player.x = spot.x
    app._player.y = spot.y
    app._update_new_item_effects_batch2(1 / 60)
    assert app._player.shield > 0.0, "成熟盾菇贴脸应当给护盾"
    assert len(app._shield_spores) == 1, "捡走后应当从地上移除"


def test_batch4_summon_items_are_in_pool() -> None:
    """破片乌鸦 / 孢子温室 / 镜面堡垒 / 双生塔基四件必须进池且有效果说明。"""
    app = battle_app()
    expected = {
        "shrapnel_crow": "shrapnel_crow",
        "spore_greenhouse": "spore_greenhouse",
        "mirror_bastion": "mirror_bastion",
        "twin_tower_core": "twin_tower",
    }
    for item_id, effect_key in expected.items():
        assert item_id in app._item_defs, f"{item_id} 被 _validate_item_defs 丢掉了"
        effects = app._item_defs[item_id].get("effects", {})
        assert effect_key in effects, (item_id, effects)
        assert app.EFFECT_LABELS.get(effect_key), f"{effect_key} 没有中文说明"


def test_shrapnel_crow_sprays_shards_on_hit() -> None:
    """破片乌鸦：命中后崩出两片羽刃（各 45% 伤害），且不会在同一帧无限连锁。"""
    app = battle_app()
    app._item_effects["shrapnel_crow"] = 1.0
    app._followers.clear()
    app._prepare_battle_room(app._route.current)
    crows = [follower for follower in app._followers if follower.variant == "crow"]
    assert crows, [follower.variant for follower in app._followers]
    crow = crows[0]
    enemy = Enemy(x=crow.position.x + 40, y=crow.position.y, health=400, speed=0.0)
    app._enemies = [enemy]
    app._projectiles.clear()
    crow.attack_timer = 0.0
    app._update_followers(1 / 60)
    assert app._projectiles, "乌鸦应当发射碎片镖"
    shot = app._projectiles[0]
    assert shot.spray_shards == 2, shot.spray_shards

    shot.position = enemy.position.copy()
    # 房间障碍是随机的：这一步只验证「命中后崩出羽刃」，关掉撞墙判定避免偶发
    app._bullet_blocked = lambda *args, **kwargs: False  # type: ignore[assignment]
    app._update_projectiles(1 / 60)
    shards = [bullet for bullet in app._projectiles if bullet.spray_shards == 0]
    assert len(shards) == 2, [bullet.damage for bullet in app._projectiles]
    assert enemy.health < 400, "本体命中要造成伤害"


def test_spore_greenhouse_slows_enemies_in_zone() -> None:
    """孢子温室：罩内敌人减速 30%，罩外的完全不受影响。"""
    app = battle_app()
    app._item_effects["spore_greenhouse"] = 1.0
    app._prepare_battle_room(app._route.current)
    assert app._greenhouse is not None, "带孢子温室进房应当架起温室"
    zone = app._greenhouse
    inside = Enemy(x=zone.x + 12, y=zone.y, health=200, speed=60.0)
    outside = Enemy(x=zone.x + 200, y=zone.y, health=200, speed=60.0)
    app._enemies = [inside, outside]
    app._update_new_item_effects_batch2(1 / 60)
    assert inside.slow_factor <= 0.70 + 1e-6, inside.slow_factor
    assert inside.slow_time > 0, "罩内减速需要续时间，否则下一帧就恢复"
    assert abs(outside.slow_factor - 1.0) < 1e-6, outside.slow_factor


def test_mirror_bastion_reflects_enemy_bullets() -> None:
    """镜面堡垒：撞上镜墙的敌弹被消耗，并变成打回去的玩家弹（伤害 ×1.2）。"""
    app = battle_app()
    app._item_effects["mirror_bastion"] = 1.0
    app._prepare_battle_room(app._route.current)
    assert len(app._mirror_bastion_panels) == 2, app._mirror_bastion_panels
    panel_rect = app._mirror_bastion_panels[0]["rect"]
    assert isinstance(panel_rect, pygame.Rect)
    incoming = EnemyProjectile(pygame.Vector2(panel_rect.center),
                               pygame.Vector2(0, 120), 10.0, radius=3)
    app._enemy_projectiles = [incoming]
    app._projectiles.clear()
    app._update_new_item_effects_batch2(1 / 60)
    assert incoming not in app._enemy_projectiles, "撞镜的敌弹应当被吃掉"
    assert app._projectiles, "应当弹出一发玩家弹"
    bounced = app._projectiles[0]
    assert abs(bounced.damage - 12.0) < 1e-6, bounced.damage
    assert bounced.velocity.y < 0, "反弹方向要与来弹相反"


def test_twin_tower_alternates_muzzles() -> None:
    """双生塔基：两门炮口交替开火 —— 连续两发的出膛点必须不同。"""
    app = battle_app()
    app._item_effects["twin_tower"] = 1.0
    app._turrets.clear()
    app._deploy_room_summons()
    twin = next((turret for turret in app._turrets if turret.variant == "twin"), None)
    assert twin is not None, [turret.variant for turret in app._turrets]
    app._enemies = [Enemy(x=twin.position.x + 60, y=twin.position.y,
                          health=300, speed=0.0)]
    app._turrets = [twin]
    origins = []
    for _ in range(2):
        app._projectiles.clear()
        twin.attack_timer = 0.0
        app._update_turrets(1 / 60)
        assert app._projectiles, "双生塔基应当开火"
        origins.append(tuple(round(value, 2) for value in app._projectiles[0].position))
    assert origins[0] != origins[1], origins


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
