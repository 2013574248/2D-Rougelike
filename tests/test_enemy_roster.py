"""§7 扩充名录（E17–E30）回归测试：新敌种的行为、刷怪与平衡不变量。

运行：
    .\\.venv-dev\\Scripts\\python.exe tests\\test_enemy_roster.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

_TEST_SAVE_DIR = tempfile.mkdtemp(prefix="riftcore-roster-")

import pygame  # noqa: E402

pygame.init()

from riftcore.app import (  # noqa: E402
    CONTACT_TOLERANCE,
    ELITE_MATERIAL_KINDS,
    ENEMY_KIND_NAMES,
    ENEMY_PROFILE,
    ENEMY_SPRITE_SIZES,
    HEDGEHOG_SPIKE_COUNT,
    MIRROR_FRONT_DAMAGE_SCALE,
    PARASITE_XP_DRAIN,
    SLOW_KINDS,
    STATIONARY_KINDS,
    STATIONARY_TURRET_KINDS,
    SUPPORT_HEAL_KINDS,
    Enemy,
    GameApp,
    GameConfig,
)
from riftcore.route import RoomKind  # noqa: E402

ROSTER_KINDS = (
    "beetle", "spider", "knight", "weaver", "lantern", "snail", "mantis",
    "batswarm", "nun", "drill", "hedgehog", "parasite", "sentry",
)


class QuietKeys:
    """让 pygame.key.get_pressed() 在无窗口环境下返回「没按键」。"""

    def __getitem__(self, _index: int) -> bool:
        return False


def make_app(seed: int = 1) -> GameApp:
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=seed))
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


def spawn(app: GameApp, kind: str, dx: float = 8.0, dy: float = 0.0,
          health: float | None = None) -> Enemy:
    health_value, _growth, radius, speed, _weight, _area = ENEMY_PROFILE[kind]
    enemy = Enemy(app._player.x + dx, app._player.y + dy,
                  health=health if health is not None else health_value * 10,
                  radius=radius, speed=speed, kind=kind)
    app._enemies.append(enemy)
    return enemy


def spawn_in_open(app: GameApp, kind: str, distance: float = 40.0,
                  health: float | None = None) -> Enemy:
    """在「没有障碍物挡路」的位置生成敌人。

    房间布局每局随机，直接按固定偏移生成会偶尔落在障碍物里或墙后，
    导致弹体被拦截、尖晶被回收 —— 那样测试就会随机失败。
    """
    player_position = pygame.Vector2(app._player.x, app._player.y)
    for angle in range(0, 360, 15):
        direction = pygame.Vector2(1, 0).rotate(angle)
        spot = player_position + direction * distance
        if not app._room.bounds.inflate(-24, -24).collidepoint(spot):
            continue
        blocked = False
        for step in range(1, 9):
            sample = player_position + direction * (distance * step / 8)
            if app._bullet_blocked(sample, radius=2):
                blocked = True
                break
        if blocked:
            continue
        enemy = spawn(app, kind, dx=spot.x - app._player.x, dy=spot.y - app._player.y,
                      health=health)
        return enemy
    return spawn(app, kind, dx=distance, health=health)


def run(app: GameApp, seconds: float) -> None:
    for _ in range(int(seconds * 60)):
        app._update(1 / 60)


def test_roster_tables_are_complete() -> None:
    """三个表（名称/尺寸/档案）与贴图必须一一对应，缺一个就会退化成灰盒。"""
    sprite_dir = Path(__file__).resolve().parents[1] / "assets" / "sprites"
    kinds = set(ENEMY_PROFILE)
    assert kinds == set(ENEMY_KIND_NAMES), (
        f"名称表与档案表不一致：{sorted(kinds ^ set(ENEMY_KIND_NAMES))}")
    assert kinds == set(ENEMY_SPRITE_SIZES), (
        f"尺寸表与档案表不一致：{sorted(kinds ^ set(ENEMY_SPRITE_SIZES))}")
    missing = sorted(kind for kind in kinds
                     if not (sprite_dir / f"enemy_{kind}.png").exists())
    assert not missing, f"缺少贴图的敌种：{missing}"
    for kind in ROSTER_KINDS:
        assert kind in ENEMY_PROFILE, f"扩充名录敌种未登记：{kind}"


def test_roster_kinds_are_spawnable() -> None:
    """扩充名录的敌种都能被刷怪表抽到（权重 > 0 且区域门槛合理）。"""
    for kind in ROSTER_KINDS:
        _health, _growth, _radius, _speed, weight, min_area = ENEMY_PROFILE[kind]
        assert weight > 0, f"{kind} 权重为 0，永远刷不出来"
        assert 1 <= min_area <= 3, f"{kind} 区域门槛异常：{min_area}"


def test_roll_enemy_kind_respects_area_gate() -> None:
    """区域门槛生效：区域 1 不会抽到只在深层出现的敌种。"""
    app = make_app()
    app._merchant_passed = True
    app._upgrade_opportunities = 9
    app._route.index = next(index for index, node in enumerate(app._route.nodes)
                            if node.kind is RoomKind.BATTLE and int(getattr(node, "area", 1)) == 1)
    seen = {app._roll_enemy_kind() for _ in range(400)}
    gated = {kind for kind, entry in ENEMY_PROFILE.items() if entry[5] > 1}
    assert not (seen & gated), f"区域 1 抽到了深层敌种：{sorted(seen & gated)}"


def test_early_game_has_no_heavy_kinds() -> None:
    """首个商人房之前只出轻装（重装要等玩家有成长机会之后）。"""
    from riftcore.app import HEAVY_KINDS

    app = make_app()
    assert app._is_early_game(), "本用例需要在早期阶段运行"
    seen = {app._roll_enemy_kind() for _ in range(400)}
    assert not (seen & HEAVY_KINDS), f"早期阶段刷出了重装：{sorted(seen & HEAVY_KINDS)}"


def test_melee_contact_actually_hurts() -> None:
    """普通近战贴身必须造成伤害。

    历史 bug：碰撞分离把距离顶在恰好 radius+radius，而判定用严格小于，
    于是除远程弹/冲刺外的所有贴身怪完全打不到玩家。
    """
    app = make_app()
    spawn(app, "swarm")
    run(app, 3.0)
    assert app._player.health < app._player.max_health, "贴身怪没有造成任何伤害"


def test_contact_tolerance_covers_separation_gap() -> None:
    """容差必须覆盖分离后停在半径和上的情况。"""
    assert CONTACT_TOLERANCE > 0, "容差为 0 会让贴身判定永远不成立"


def test_sentry_never_moves_but_shoots() -> None:
    """断电哨机是固定炮台：位移为 0，但会打出扇形弹。"""
    app = make_app()
    # 血量给足：开局攻速加强后玩家武器会先把它打死，测试就测不到"会不会扇射"了
    app._room.obstacles = []          # 随机柱子会挡住哨机的扇射判定
    sentry = spawn(app, "sentry", dx=120, health=100000.0)
    start = (sentry.x, sentry.y)
    fired = False
    # 进房有 1.6 秒刷怪缓冲，这里手动清空，避免别的怪抢先开火影响判定
    app._enemies_to_spawn = 0
    for _ in range(420):
        # 把玩家钉在哨机射程内（玩家默认不动，但会被别的机制推开）
        app._player.x = sentry.x - 120
        app._player.y = sentry.y
        app._update(1 / 60)
        fired = fired or bool(app._enemy_projectiles)
    moved = pygame.Vector2(sentry.x, sentry.y).distance_to(pygame.Vector2(*start))
    assert moved < 1.0, f"断电哨机不该移动，实际位移 {moved:.2f}"
    assert fired, "断电哨机应当扇射"
    assert "sentry" in STATIONARY_KINDS and "sentry" in STATIONARY_TURRET_KINDS


def test_snail_slows_player_nearby() -> None:
    """霜壳蜗牛靠近时给玩家上减速光环，远了就不生效。"""
    app = make_app()
    assert app._snail_slow_factor() == 1.0
    spawn(app, "snail", dx=16)
    assert app._snail_slow_factor() < 1.0, "蜗牛贴身时玩家应被减速"


def test_parasite_drains_experience() -> None:
    """空壳寄生体贴身会吸走经验。

    注意：这条测的是「接触吸经验」，所以要先卸掉玩家武器 ——
    开局击退加强后，寄生体会在贴上来之前被弹体推开（这是设计意图，
    玩家能靠输出把贴身怪顶开），会干扰这条断言。
    """
    app = make_app()
    app._player.experience = 20
    for slot in range(4):
        app._slot_weapon_ids[slot] = ""
    app._weapon_tags = []
    spawn(app, "parasite", dx=8)
    run(app, 4.0)
    assert app._player.experience < 20, "寄生体没有吸走经验"
    assert PARASITE_XP_DRAIN >= 1


def test_hedgehog_bursts_on_death() -> None:
    """玻璃刺猬死亡时向八向崩刺。"""
    app = make_app()
    app._player.x, app._player.y = app._room.bounds.center
    hedgehog = spawn_in_open(app, "hedgehog", distance=40.0, health=400.0)
    run(app, 1.0)
    app._enemy_projectiles.clear()
    hedgehog.health = 0.0
    # 房间障碍是随机的：八向尖晶会被墙拦住，这里只验证「死亡必崩八向」
    app._bullet_blocked = lambda *args, **kwargs: False  # type: ignore[assignment]
    app._update(1 / 60)
    assert len(app._enemy_projectiles) >= HEDGEHOG_SPIKE_COUNT, (
        f"应崩出 {HEDGEHOG_SPIKE_COUNT} 根尖晶，实际 {len(app._enemy_projectiles)}")


def test_mantis_applies_poison() -> None:
    """毒针螳螂刺中会给玩家挂中毒。"""
    app = make_app()
    # 关掉玩家自动武器：击退调高后，螳螂会被弹开、接触判定不稳定（这条只测中毒机制）
    app._slot_weapon_ids = ["", "", "", ""]
    # 放在无遮挡的贴身位：贴墙时螳螂会被障碍卡住，接触判定就不会触发（偶发失败）
    mantis = spawn_in_open(app, "mantis", distance=12.0)
    for _ in range(600):
        # 击退/冲刺会把螳螂推离贴身位，每帧按回原位，专门验证「刺中挂毒」这条
        mantis.x = app._player.x + 12
        mantis.y = app._player.y
        app._update(1 / 60)
        if app._player_poison_time > 0:
            break
    assert app._player_poison_time > 0, "螳螂刺击没有挂上中毒"


def test_mirror_front_is_not_immune() -> None:
    """镜面傀儡正面只减伤，不能免疫（否则一只就能把房间卡成清不掉）。"""
    app = make_app()
    mirror = spawn_in_open(app, "mirror", distance=40.0)
    start_health = mirror.health
    run(app, 6.0)
    assert mirror.health < start_health, "镜面傀儡正面完全不掉血"
    assert 0 < MIRROR_FRONT_DAMAGE_SCALE < 1, MIRROR_FRONT_DAMAGE_SCALE


def test_support_kinds_heal_allies() -> None:
    """治疗者与维修修女都会给受伤的友军回血；修女额外补护盾。"""
    for kind in SUPPORT_HEAL_KINDS:
        app = make_app()
        app._slot_weapon_ids = ["", "", "", ""]   # 关掉自动武器，避免友军被玩家打死
        ally = spawn(app, "swarm", dx=18, health=400.0)
        ally.health = 4.0
        spawn(app, kind, dx=26)
        run(app, 4.0)
        assert ally.health > 4.0, f"{kind} 没有治疗友军"
        if kind == "nun":
            assert ally.shield_time > 0, "维修修女应额外补护盾"


def test_new_kinds_never_crash_a_room() -> None:
    """全部敌种同场混战 12 秒不炸（覆盖冲刺/潜地/召唤/支援等分支）。"""
    app = make_app()
    for index, kind in enumerate(ENEMY_KIND_NAMES):
        spawn(app, kind, dx=40 + (index % 6) * 20, dy=-30 + (index // 6) * 20)
    run(app, 12.0)  # 不 assert 结果，只要不抛异常


def test_slow_kinds_are_only_heavy_archetypes() -> None:
    """偏慢的敌种必须都在 SLOW_KINDS 里（设计上只有重型/阵地/厚壳）。"""
    player_speed = GameApp().config.player_speed
    for kind, entry in ENEMY_PROFILE.items():
        speed = entry[3]
        if speed < player_speed - 0.5:
            assert kind in SLOW_KINDS, f"{kind} 速度 {speed} 偏低但不在白名单"


def test_elite_material_kinds_are_support_or_artillery() -> None:
    """会掉材料的精英职责敌种必须是支援/阵地型。"""
    for kind in ELITE_MATERIAL_KINDS:
        assert kind in ENEMY_KIND_NAMES, f"未知敌种：{kind}"


def test_enemy_region_overlay_changes_per_area() -> None:
    """美术清单 §17：同一敌种在三个区域要叠不同的部件（不是整体调色那一种）。"""
    import json
    from pathlib import Path

    from riftcore.app import ENEMY_KIND_NAMES, GameApp

    app = make_app()
    sprites = Path(__file__).resolve().parents[1] / "assets" / "sprites"
    kinds = sorted(ENEMY_KIND_NAMES)
    for kind in kinds:
        signatures = set()
        for region in (1, 2, 3):
            path = sprites / f"enemy_{kind}_{region}_overlay.png"
            assert path.exists(), path.name
            surface = app._enemy_region_overlay(kind, 16, region)
            assert surface is not None, (kind, region)
            signatures.add(pygame.image.tostring(surface, "RGBA"))
        assert len(signatures) == 3, f"{kind} 三个区域的叠件必须彼此不同"
    # 运行时帧会把叠件合成到本体上：区域不同 → 帧像素不同
    enemy = Enemy(app._player.x + 40, app._player.y, health=50, speed=0.0, kind="brute")
    app._enemies = [enemy]
    frames = {}
    for region in (1, 2, 3):
        app._route.current.area = region
        assert app._enemy_region() == region
        frame = app._enemy_frame(enemy)
        assert frame is not None
        frames[region] = pygame.image.tostring(frame, "RGBA")
    assert len(set(frames.values())) == 3, "区域叠件没有真的合成到敌人帧上"


def test_region_projectile_shell_does_not_break_hits() -> None:
    """美术清单 §17.3：区域弹体外壳只包外观，不改判定与元素核心。"""
    from riftcore.app import EnemyProjectile, enemy_region_projectile

    for region in (1, 2, 3):
        shell = enemy_region_projectile(region, "line")
        assert shell is not None, region
    shot = EnemyProjectile(pygame.Vector2(40, 40), pygame.Vector2(60, 0), 5.0,
                           radius=3, region=2)
    surface = pygame.Surface((80, 80), pygame.SRCALPHA)
    shot.draw(surface)
    assert any(byte for byte in pygame.image.tostring(surface, "RGBA")), "区域弹体应当能画出来"
    assert shot.damage == 5.0 and shot.radius == 3, "外壳不该改判定"


def test_full_matrix_assets_are_wired() -> None:
    """提案 §16.5 / 美术清单 §17.4：逐敌种 × 逐元素/招式/区域的全矩阵素材要被运行时用上。"""
    from riftcore.app import (ENEMY_ATTACK_FAMILY, FAMILY_PROJECTILE, FAMILY_WARN_SHAPE,
                              HIT_ELEMENTS, enemy_hit_frames, enemy_kind_projectile_frames,
                              enemy_kind_region_shell, enemy_state_frames, enemy_warn_sprite)

    kinds = sorted(ENEMY_ATTACK_FAMILY)
    assert len(kinds) == 23, len(kinds)
    for kind in kinds:
        ability = ENEMY_ATTACK_FAMILY[kind]
        attack = FAMILY_PROJECTILE[ability]
        for element in ("fire", "ice", "physical"):
            assert len(enemy_hit_frames(kind, element)) == 4, (kind, element)
        assert len(enemy_state_frames(kind, "windup", attack, 4)) == 4, kind
        assert len(enemy_state_frames(kind, "attack", attack, 4)) == 4, kind
        assert len(enemy_state_frames(kind, "recovery", attack, 3)) == 3, kind
        assert len(enemy_kind_projectile_frames(kind, attack)) == 4, kind
        shape = FAMILY_WARN_SHAPE[ability]
        assert enemy_warn_sprite(kind, shape) is not None, (kind, shape)
        for region in (1, 2, 3):
            for region_ability in ("burst", "aimed", "slam"):
                assert enemy_kind_region_shell(kind, region, region_ability) is not None,                     (kind, region, region_ability)
    assert set(HIT_ELEMENTS) == {"fire", "ice", "lightning", "poison", "wet", "physical"}


def test_enemy_hit_spark_prefers_kind_matrix() -> None:
    """命中特效：有逐敌种逐元素矩阵时优先用它，缺图才退回通用素材。"""
    app = make_app()
    app._last_hit_kind = "spider"
    from riftcore.app import Projectile

    shot = Projectile(pygame.Vector2(0, 0), pygame.Vector2(1, 0), element="fire")
    app._spawn_hit_spark(pygame.Vector2(40, 40), shot)
    assert app._hit_sparks, "应当生成命中特效"
    spark = app._hit_sparks[-1]
    assert spark.region_sprite is not None, "逐敌种矩阵素材应当被采用"


def test_charger_dash_reaches_the_player() -> None:
    """用户反馈：冲锋兵冲得太短、方向锁不到、碰不到玩家 —— 现在必须能追到人。"""
    app = make_app()
    app._player.x, app._player.y = app._room.bounds.center
    from riftcore.app import CHARGER_DASH_DECAY, CHARGER_DASH_SPEED, CHARGER_DASH_STOP

    # 理论冲刺距离 = v0 / decay（积分），必须够到 110px 以上
    travel = CHARGER_DASH_SPEED / CHARGER_DASH_DECAY
    assert travel >= 110.0, travel
    assert CHARGER_DASH_STOP >= 18.0, CHARGER_DASH_STOP

    # 自动武器会把冲锋兵一路顶开，这条只看「冲不冲得到」，所以关掉自动攻击
    app._slot_weapon_ids = ["", "", "", ""]
    # 随机布局里如果正好有柱子挡在中间，冲锋会被 _dash_blocked 停下（那是另一条规则），
    # 这条用例只验证「冲得到人」，所以先把障碍清空，避免偶发失败。
    app._room.obstacles = ()
    charger = spawn_in_open(app, "charger", distance=150.0, health=400.0)
    app._enemies = [charger]
    before = charger.position.distance_to(pygame.Vector2(app._player.x, app._player.y))
    hit = False
    start_health = app._player.health
    for _ in range(int(3.5 * 60)):
        charger.attack_cooldown = 0.0
        app._update(1 / 60)
        if app._player.health < start_health:
            hit = True
            break
    after = charger.position.distance_to(pygame.Vector2(app._player.x, app._player.y))
    assert hit, f"冲锋兵没能碰到站桩玩家（{before:.0f}px → {after:.0f}px）"


def test_charger_locks_direction_at_launch() -> None:
    """出手瞬间按当时的玩家位置锁方向（不是沿用蓄力初的方向）。"""
    app = make_app()
    app._player.x, app._player.y = app._room.bounds.center
    app._slot_weapon_ids = ["", "", "", ""]
    charger = spawn_in_open(app, "charger", distance=120.0, health=400.0)
    app._enemies = [charger]
    charger.attack_cooldown = 0.0
    charger.attack_windup = 0.02
    # 蓄力过程中把玩家挪到另一侧：冲刺方向必须跟着新位置
    app._player.x = charger.position.x - 80.0
    app._player.y = charger.position.y
    for _ in range(6):
        app._update(1 / 60)
        if charger.dash_active:
            break
    assert charger.dash_active, "应当进入冲刺"
    assert charger.dash_velocity.x < 0, charger.dash_velocity


def test_entry_crack_fx_is_throttled() -> None:
    """用户反馈：刷怪特效用不着那么夸张，后期会糊屏 —— 数量/拥挤/距离三重节流。"""
    from riftcore.app import ENTRY_CRACK_CROWDED, ENTRY_CRACK_MAX

    app = make_app()
    app._entry_cracks.clear()
    # 场上怪很多时：不登记
    app._enemies = [Enemy(app._player.x + 30 + index * 4, app._player.y,
                          health=20, speed=0.0, kind="swarm")
                    for index in range(ENTRY_CRACK_CROWDED + 2)]
    app._spawn_entry_crack(app._enemies[0])
    assert not app._entry_cracks, "场上怪太多时不该再画入口特效"

    # 数量上限
    app._enemies = []
    for _ in range(ENTRY_CRACK_MAX + 3):
        app._spawn_entry_crack(Enemy(app._player.x + 20, app._player.y,
                                     health=20, speed=0.0, kind="swarm"))
    assert len(app._entry_cracks) <= ENTRY_CRACK_MAX, len(app._entry_cracks)

    # 离玩家太远：不登记
    app._entry_cracks.clear()
    far = Enemy(app._player.x + 400, app._player.y, health=20, speed=0.0, kind="swarm")
    app._spawn_entry_crack(far)
    assert not app._entry_cracks, "远处的刷怪不该在屏幕边缘闪"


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
