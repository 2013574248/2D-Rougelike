"""§6 三件神器主视觉回归测试：图标、材料进度、灰化、冷却环、材料菱晶。

运行：
    .\\.venv-dev\\Scripts\\python.exe tests\\test_special_art.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

_TEST_SAVE_DIR = tempfile.mkdtemp(prefix="riftcore-special-")

import pygame  # noqa: E402

pygame.init()
pygame.display.set_mode((320, 180))

from riftcore.app import HUD_LAYOUT, GameApp, GameConfig, SPECIAL_MATERIAL_NAMES  # noqa: E402
from riftcore.special_art import (  # noqa: E402
    ICON_SIZE,
    MATERIAL_FAMILY,
    material_icon,
    special_icon,
)

ARTIFACTS = ("万刃巡天", "天象元素仪", "苍穹裁决")


def lit_pixels(surface: pygame.Surface) -> int:
    return sum(1 for x in range(surface.get_width()) for y in range(surface.get_height())
               if surface.get_at((x, y)).a > 0)


def brightness(surface: pygame.Surface) -> int:
    total = 0
    for x in range(surface.get_width()):
        for y in range(surface.get_height()):
            color = surface.get_at((x, y))
            if color.a > 0:
                total += color.r + color.g + color.b
    return total


def make_app(seed: int = 5) -> GameApp:
    pygame.key.get_pressed = lambda: type("K", (), {"__getitem__": lambda self, i: False})()
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=seed))
    app.initialize()
    app._title_open = False
    app._close_room_panel()
    app._start_new_run()          # 必须有真实局内状态，_render 才会画 HUD
    app._prepare_current_route_room()
    return app


def test_icons_are_16_and_not_empty() -> None:
    """三件神器都有 16×16 主视觉，且不是空图。"""
    for name in ARTIFACTS:
        icon = special_icon(name, owned=3)
        assert icon.get_size() == (ICON_SIZE, ICON_SIZE), (name, icon.get_size())
        assert lit_pixels(icon) >= 24, f"{name} 图标像素过少：{lit_pixels(icon)}"


def test_material_progress_lights_the_ring() -> None:
    """材料越多外圈越亮（像素数一样，但暗金会换成亮金）。"""
    for name in ARTIFACTS:
        empty = special_icon(name, owned=0)
        full = special_icon(name, owned=3)
        assert brightness(full) > brightness(empty) * 1.1, (
            f"{name} 材料集齐后外圈没有点亮：{brightness(empty)} → {brightness(full)}")


def test_dim_icon_is_darker() -> None:
    """未发现/封存时要整枚压暗，不能和就绪状态一样亮。"""
    for name in ARTIFACTS:
        normal = brightness(special_icon(name, owned=3))
        dim = brightness(special_icon(name, owned=3, dim=True))
        assert dim < normal * 0.6, f"{name} 灰化后仍然太亮：{dim} vs {normal}"


def test_cooldown_ring_adds_pixels() -> None:
    """冷却中要额外画出环形进度。"""
    ready = special_icon("万刃巡天", owned=3)
    cooling = special_icon("万刃巡天", owned=3, cooldown_ratio=0.8)
    assert lit_pixels(cooling) > lit_pixels(ready)


def test_all_materials_render_with_family_motif() -> None:
    """9 件材料都有 16×16 洋红菱晶，且家族纹样互不相同。"""
    assert len(MATERIAL_FAMILY) == 9, len(MATERIAL_FAMILY)
    assert set(MATERIAL_FAMILY) == set(SPECIAL_MATERIAL_NAMES), (
        set(MATERIAL_FAMILY) ^ set(SPECIAL_MATERIAL_NAMES))
    by_family: dict[str, int] = {}
    for material_id, family in MATERIAL_FAMILY.items():
        icon = material_icon(material_id)
        assert icon.get_size() == (ICON_SIZE, ICON_SIZE), material_id
        assert lit_pixels(icon) >= 20, f"{material_id} 像素过少：{lit_pixels(icon)}"
        by_family.setdefault(family, lit_pixels(icon))
    assert len(by_family) == 3, by_family
    # 三家族必须真的画出不同的东西（像素数或颜色不同）
    signatures = set()
    for material_id in MATERIAL_FAMILY:
        icon = material_icon(material_id)
        signatures.add(tuple(tuple(icon.get_at((x, y))) for x in range(ICON_SIZE)
                             for y in range(ICON_SIZE)))
    assert len(signatures) == 9, f"材料图标有重复：{len(signatures)}/9"


def test_unknown_keys_do_not_crash() -> None:
    """未知神器/材料也不能崩（数据表新增时先保命）。"""
    assert lit_pixels(special_icon("不存在的神器")) > 0
    assert lit_pixels(material_icon("no_such_material")) > 0


def test_material_drops_use_crystal_icon() -> None:
    """材料掉落要用菱晶图标，而不是无图标的色块。"""
    from riftcore.app import Drop

    app = make_app()
    drop = Drop(pygame.Vector2(0, 0), "material", 1, item_id="blade_hilt")
    icon = app._drop_icon(drop)
    assert icon is not None, "材料掉落没有图标"
    assert icon.get_size() == (ICON_SIZE, ICON_SIZE)


def test_artifact_hud_column_is_gone() -> None:
    """试玩反馈：神器列不再常驻战斗 HUD（四周 HUD 会挡画面），改在背包/图鉴看。"""
    import inspect

    from riftcore.app import GameApp

    source = inspect.getsource(GameApp._draw_hud)
    assert "_draw_special_column" not in source, "HUD 不应再画神器列"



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
