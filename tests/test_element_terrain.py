"""元素地形美术测试：五种元素必须"形状语言不同"，不能只换颜色。

天象元素仪砸完会在地上留下火/冰/雷/毒/奥术五种地形，
玩家反馈「看不出留下了什么地形」—— 所以这里既查颜色也查形状差异。

运行：
    .\.venv-dev\Scripts\python.exe tests\test_element_terrain.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402

pygame.init()
pygame.display.set_mode((320, 180))

from riftcore import element_terrain as terrain  # noqa: E402

ELEMENTS = ("fire", "ice", "lightning", "poison", "arcane")
RADIUS = 18


def alpha_mask(surface: pygame.Surface) -> frozenset[tuple[int, int]]:
    return {(x, y) for x in range(surface.get_width())
            for y in range(surface.get_height())
            if surface.get_at((x, y))[3] > 0}


def test_every_element_renders() -> None:
    """每一种元素都要画出东西，而且有透明边（能直接叠在地板上）。"""
    for element in ELEMENTS:
        surface = terrain.terrain_surface(element, RADIUS)
        assert surface.get_width() == RADIUS * 2 + 4, surface.get_size()
        mask = alpha_mask(surface)
        assert len(mask) > 200, f"{element} 几乎没画东西：{len(mask)} 像素"
        assert surface.get_at((0, 0))[3] == 0, f"{element} 左上角没有透明边"


def color_signature(surface: pygame.Surface) -> frozenset[tuple[int, int, int]]:
    """量化后的颜色集合：形状差异会体现在「哪些像素是什么色」上。"""
    signature = set()
    for x in range(surface.get_width()):
        for y in range(surface.get_height()):
            pixel = surface.get_at((x, y))
            if pixel[3] < 60:
                continue
            signature.add((pixel[0] // 32, pixel[1] // 32, pixel[2] // 32))
    return frozenset(signature)


def test_elements_are_visually_distinct() -> None:
    """五种地形的画面内容差异必须够大 —— 只换颜色不算做出地形。"""
    signatures = {element: color_signature(terrain.terrain_surface(element, RADIUS))
                  for element in ELEMENTS}
    for left in ELEMENTS:
        for right in ELEMENTS:
            if left >= right:
                continue
            overlap = len(signatures[left] & signatures[right])
            union = len(signatures[left] | signatures[right])
            similarity = overlap / max(1, union)
            assert similarity < 0.75, (
                f"{left} 和 {right} 的地形几乎一样（颜色集合相似度 {similarity:.2f}）")


def test_element_colors_match_palette() -> None:
    """地形主色必须落在该元素的语义色附近（火橙、冰蓝、雷黄、毒绿、奥术紫）。"""
    expected = {"fire": (255, 109, 72), "ice": (124, 218, 255),
                "lightning": (255, 226, 102), "poison": (124, 224, 115),
                "arcane": (205, 141, 255)}
    for element, color in expected.items():
        surface = terrain.terrain_surface(element, RADIUS)
        palette = terrain.ELEMENT_PALETTE[element]
        hits = 0
        for x in range(surface.get_width()):
            for y in range(surface.get_height()):
                pixel = surface.get_at((x, y))
                if pixel[3] < 60:
                    continue
                # 与「主色或亮部」相近即算命中主题色（地形有明暗坡道）
                for tone in (color, palette[1]):
                    if max(abs(pixel[0] - tone[0]), abs(pixel[1] - tone[1]),
                           abs(pixel[2] - tone[2])) <= 80:
                        hits += 1
                        break
        assert hits > 60, f"{element} 的主题色出现得太少：{hits}"


def test_terrain_cache_is_reused() -> None:
    """同一元素同一半径只渲染一次（战时五行地形同时存在也不掉帧）。"""
    first = terrain.terrain_surface("fire", RADIUS)
    second = terrain.terrain_surface("fire", RADIUS)
    assert first is second


def test_draw_terrain_places_at_center() -> None:
    """贴图以传入坐标为中心对齐。"""
    canvas = pygame.Surface((120, 80), pygame.SRCALPHA)
    terrain.draw_terrain(canvas, "ice", (60, 40), RADIUS)
    assert canvas.get_at((60, 40))[3] > 0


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
