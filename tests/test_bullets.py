"""§3 弹体库回归测试：33 把武器都有弹体外观，13 种弹体都能画、方向正确。

运行：
    .\.venv-dev\Scripts\python.exe tests\test_bullets.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

_TEST_SAVE_DIR = tempfile.mkdtemp(prefix="riftcore-bullets-")

import pygame  # noqa: E402

pygame.init()
pygame.display.set_mode((320, 180))

from riftcore.app import (  # noqa: E402
    BULLET_LIBRARY,
    DEFAULT_BULLET,
    ENEMY_PROJECTILE_ARTS,
    ENEMY_PROJ_FRAMES,
    AutoWeapon,
    EnemyProjectile,
    GameApp,
    GameConfig,
    Projectile,
    enemy_projectile_frames,
)

WEAPONS = json.loads((ROOT / "data" / "weapons.json").read_text(encoding="utf-8"))


def render(projectile: Projectile, size: int = 41) -> pygame.Surface:
    surface = pygame.Surface((size, size), pygame.SRCALPHA)
    projectile.position = pygame.Vector2(size // 2, size // 2)
    projectile.draw(surface)
    return surface


def opaque_pixels(surface: pygame.Surface) -> int:
    return sum(1 for x in range(surface.get_width()) for y in range(surface.get_height())
               if surface.get_at((x, y)).a > 0)


def test_every_weapon_declares_a_known_bullet() -> None:
    """33 把武器都必须声明 bullet，且键必须在弹体库里。"""
    assert len(WEAPONS) == 33, len(WEAPONS)
    for weapon_id, definition in WEAPONS.items():
        bullet = definition.get("bullet")
        assert bullet, f"{weapon_id} 缺少 bullet 字段"
        assert bullet in BULLET_LIBRARY, f"{weapon_id} 的弹体 {bullet} 不在弹体库里"


def test_library_entries_are_complete() -> None:
    """每个弹体条目都要有名字、颜色、剪影、形状。"""
    for name, style in BULLET_LIBRARY.items():
        assert style.get("name"), name
        assert len(style.get("color", ())) == 3, name
        assert style.get("shape") in {"solid", "needle", "bolt", "spore", "arc"}, name
        assert len(style.get("body", ())) >= 3, name


def test_every_bullet_renders_pixels() -> None:
    """13 种弹体都要真的画出像素（不能是空剪影）。"""
    thin = []
    for name in BULLET_LIBRARY:
        surface = render(Projectile(pygame.Vector2(0, 0), pygame.Vector2(1, 0),
                                    bullet=name))
        count = opaque_pixels(surface)
        assert count >= 4, f"{name} 只画出 {count} 个像素"
        if count < 12:
            thin.append((name, count))
    assert len(thin) <= 3, f"像素过少的弹体太多：{thin}"


def test_bullet_shape_rotates_with_velocity() -> None:
    """剪影必须跟着速度方向转（曾经用数学坐标算角度，朝下的弹体被画成朝上）。

    穿透针的针尖是 +x 方向最亮的一像素；朝右时应落在中心右侧，朝下时落在中心下方。
    """
    cases = {
        (1, 0): (5, 0),
        (0, 1): (0, 5),
        (-1, 0): (-5, 0),
        (0, -1): (0, -5),
    }
    for (dx, dy), (ox, oy) in cases.items():
        surface = render(Projectile(pygame.Vector2(0, 0), pygame.Vector2(dx, dy),
                                    bullet="pierce_needle"))
        center = surface.get_width() // 2
        pixel = surface.get_at((center + ox, center + oy))
        assert pixel.a > 0 and min(pixel.r, pixel.g, pixel.b) >= 200, (
            f"速度 {(dx, dy)} 时针尖不在 ({(ox, oy)}) 处：{tuple(pixel)}")


def test_tail_points_backwards() -> None:
    """尾迹必须画在速度反方向。"""
    surface = render(Projectile(pygame.Vector2(0, 0), pygame.Vector2(1, 0),
                                bullet="light_bolt"))
    center = surface.get_width() // 2
    behind = any(surface.get_at((center - offset, center)).a > 0 for offset in (3, 4, 5))
    ahead = any(surface.get_at((center + offset, center)).a > 0 for offset in (4, 5))
    assert behind, "朝右的弹体没有向左的尾迹"
    assert not ahead, "尾迹画到了运动方向前面"


def test_unknown_bullet_falls_back() -> None:
    """未知弹体键不能崩，也要画出东西（退回按 tag 画）。"""
    surface = render(Projectile(pygame.Vector2(0, 0), pygame.Vector2(1, 0), bullet="no_such"))
    assert opaque_pixels(surface) > 0


def test_weapon_install_sets_bullet() -> None:
    """装武器后 AutoWeapon.bullet 必须跟着武器定义走。"""
    pygame.key.get_pressed = lambda: type("K", (), {"__getitem__": lambda self, i: False})()
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=7))
    app.initialize()
    app._install_weapon(0, "coil_cannon")
    assert app._slot_weapons[0].bullet == WEAPONS["coil_cannon"]["bullet"]
    app._install_weapon(0, "tide_vial")
    assert app._slot_weapons[0].bullet == WEAPONS["tide_vial"]["bullet"]


def test_split_shots_use_fragment_bullet() -> None:
    """分裂弹必须用「爆炸碎片」外观，否则副弹和主弹看起来一样。"""
    from riftcore.app import Enemy, Player

    weapon = AutoWeapon(bullet="light_bolt", range=200.0, interval=0.5, damage=10.0)
    weapon.split = 1
    player = Player(50.0, 50.0)
    target = Enemy(90.0, 50.0, health=500.0, radius=6, speed=0.0, kind="swarm")
    projectiles: list[Projectile] = []
    for _ in range(4):
        weapon.update(1 / 60, player, [target], projectiles)
    assert projectiles, "武器没有发射"
    bullets = {projectile.bullet for projectile in projectiles}
    assert "light_bolt" in bullets, f"主弹外观不对：{bullets}"
    assert "fragment" in bullets, f"分裂副弹应使用爆炸碎片外观：{bullets}"


def test_default_bullet_exists() -> None:
    assert DEFAULT_BULLET in BULLET_LIBRARY


def _enemy_projectile_arts() -> list[str]:
    """从 app.py 源码里扫出所有用到的弹体美术族（art="xxx"）。"""
    import re
    source = (ROOT / "src" / "riftcore" / "app.py").read_text(encoding="utf-8")
    return sorted(set(re.findall(r'art="([a-z_]+)"', source)))


def test_every_enemy_projectile_art_has_four_frames() -> None:
    """§16.2：每个用到的弹体族都要有 4 帧贴图，缺一帧就整族算缺。"""
    arts = _enemy_projectile_arts()
    assert len(arts) >= 8, arts
    for art in arts:
        frames = enemy_projectile_frames(art)
        assert len(frames) == ENEMY_PROJ_FRAMES, (art, len(frames))
        for frame in frames:
            assert frame.get_width() > 0 and frame.get_height() > 0, art


def test_enemy_projectile_sprite_is_actually_drawn() -> None:
    """带 art 的弹体必须画成贴图：输出像素要与「没有 art」的程序化形状不同。"""
    surface = pygame.Surface((16, 16), pygame.SRCALPHA)
    plain = EnemyProjectile(pygame.Vector2(8, 8), pygame.Vector2(120, 0), 6.0, radius=3)
    plain.draw(surface)
    plain_bytes = pygame.image.tostring(surface, "RGBA")

    surface.fill((0, 0, 0, 0))
    sprited = EnemyProjectile(pygame.Vector2(8, 8), pygame.Vector2(120, 0), 6.0,
                              radius=3, art="fireball")
    sprited.draw(surface)
    sprite_bytes = pygame.image.tostring(surface, "RGBA")
    assert sprite_bytes != plain_bytes, "带 art 的弹体应当画分帧贴图，而不是几何形状"


def test_every_declared_art_is_used_and_defined() -> None:
    """代码里 art="..." 的值必须都在 ENEMY_PROJECTILE_ARTS 里，反之亦然。"""
    arts = set(_enemy_projectile_arts())
    declared = set(ENEMY_PROJECTILE_ARTS)
    assert arts <= declared, f"用了没声明的弹体族：{sorted(arts - declared)}"
    unused = declared - arts
    assert not unused, f"声明了却没人用的弹体族：{sorted(unused)}"


def test_enemy_projectile_frames_animate() -> None:
    """动画帧要随时间切换（不然 4 帧等于 1 帧）。"""
    frames = enemy_projectile_frames("fireball")
    surface = pygame.Surface((16, 16), pygame.SRCALPHA)
    shots = []
    for age in (0.0, 0.09, 0.17, 0.26):
        surface.fill((0, 0, 0, 0))
        bullet = EnemyProjectile(pygame.Vector2(8, 8), pygame.Vector2(120, 0), 6.0,
                                 radius=3, art="fireball", age=age)
        bullet.draw(surface)
        shots.append(pygame.image.tostring(surface, "RGBA"))
    assert len(set(shots)) >= 2, "4 帧里至少要看得出两帧不同"
    assert frames, "贴图族不应为空"


def test_hit_effect_frames_cover_every_element() -> None:
    """提案 §16.2：6 种元素各 4 帧命中特效，缺一帧就整族算缺。"""
    from riftcore.app import HIT_ELEMENTS, HIT_FRAMES, hit_effect_frames

    assert len(HIT_ELEMENTS) == 6, HIT_ELEMENTS
    for element in HIT_ELEMENTS:
        frames = hit_effect_frames(element)
        assert len(frames) == HIT_FRAMES, (element, len(frames))


def test_hit_spark_uses_element_sprite() -> None:
    """命中火花：带元素时画贴图，不带元素时退回程序化十字。"""
    from riftcore.app import HitSpark

    surface = pygame.Surface((32, 32), pygame.SRCALPHA)
    plain = HitSpark(pygame.Vector2(16, 16), style="cross")
    plain.draw(surface)
    plain_bytes = pygame.image.tostring(surface, "RGBA")

    surface.fill((0, 0, 0, 0))
    fiery = HitSpark(pygame.Vector2(16, 16), style="cross", element="fire")
    fiery.draw(surface)
    assert pygame.image.tostring(surface, "RGBA") != plain_bytes,         "带元素的命中火花应当画分帧贴图"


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
