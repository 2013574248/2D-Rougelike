"""元素地形美术：陨石砸地之后留在地上的那块地貌（程序化绘制，不入 PNG）。

设计口径（用户要求「陨石砸在地上，留下一些不同元素的地形，地形美术精美一点」）：

- 五种元素**形状语言必须不同**，不能只是换颜色：
  - 火：焦黑壳 + 发光裂隙 + 余烬点
  - 冰：冰面反光 + 三根冰刺 + 霜白边缘
  - 雷：焦痕 + 折线电弧 + 四枚放电钉
  - 毒：气泡沼泽 + 三个冒泡 + 脉动边缘
  - 奥术：符文圆环 + 四个转动刻度 + 中心菱核
- 全部画在 `radius*2+rind` 的方形画布上，中心对齐，**带透明边**，
  所以可以直接叠在地板上，不会出现一圈生硬的方块。
- 每个元素每种半径只渲染一次并缓存；绘制时只做 alpha 叠加，
  战时（五行地形同时存在）也不掉帧。
"""

from __future__ import annotations

import math

import pygame

# 元素 → (主色, 亮部, 暗部, 描边)
ELEMENT_PALETTE: dict[str, tuple[tuple[int, int, int], ...]] = {
    "fire": ((255, 109, 72), (255, 196, 120), (108, 40, 30), (46, 20, 18)),
    "ice": ((124, 218, 255), (226, 248, 255), (52, 108, 146), (22, 44, 62)),
    "lightning": ((255, 226, 102), (255, 248, 200), (140, 104, 26), (48, 36, 12)),
    "poison": ((124, 224, 115), (206, 255, 186), (44, 108, 52), (18, 46, 26)),
    "arcane": ((205, 141, 255), (240, 216, 255), (96, 56, 148), (38, 22, 62)),
    "wet": ((100, 191, 255), (206, 240, 255), (40, 88, 132), (18, 38, 58)),
    "metal": ((215, 213, 186), (248, 246, 226), (104, 102, 84), (40, 40, 32)),
}

_CACHE: dict[tuple[str, int], pygame.Surface] = {}


def _shade(base: tuple[int, int, int], factor: float) -> tuple[int, int, int]:
    return (max(0, min(255, round(base[0] * factor))),
            max(0, min(255, round(base[1] * factor))),
            max(0, min(255, round(base[2] * factor))))


def _paint_fire(surface: pygame.Surface, color, light, dark, ink, radius: int) -> None:
    """火：焦黑硬壳 + 三条发光裂隙 + 余烬。"""
    crust = _shade(dark, 1.05)
    pygame.draw.ellipse(surface, (*crust, 170),
                        pygame.Rect(0, 0, radius * 2, radius * 2))
    pygame.draw.ellipse(surface, (*ink, 210), pygame.Rect(0, 0, radius * 2, radius * 2), 2)
    center = radius
    for index in range(3):
        angle = math.tau * index / 3 + 0.4
        outer = (center + math.cos(angle) * (radius - 3), center + math.sin(angle) * (radius - 3))
        mid = (center + math.cos(angle + 0.45) * radius * 0.5,
               center + math.sin(angle + 0.45) * radius * 0.5)
        pygame.draw.lines(surface, (*color, 235), False, [(center, center), mid, outer], 2)
        pygame.draw.lines(surface, (*light, 200), False, [mid, outer], 1)
    pygame.draw.circle(surface, (*light, 200), (center, center), max(2, radius // 5))
    for index in range(5):
        angle = math.tau * index / 5 + 0.9
        distance = radius * 0.66
        spot = (round(center + math.cos(angle) * distance),
                round(center + math.sin(angle) * distance))
        pygame.draw.rect(surface, (*light, 220), (spot[0], spot[1], 2, 2))


def _paint_ice(surface: pygame.Surface, color, light, dark, ink, radius: int) -> None:
    """冰：半透明冰面 + 三根冰刺 + 霜白边缘刻线。"""
    pygame.draw.ellipse(surface, (*_shade(color, 0.55), 130),
                        pygame.Rect(0, 0, radius * 2, radius * 2))
    pygame.draw.ellipse(surface, (*light, 170), pygame.Rect(0, 0, radius * 2, radius * 2), 1)
    center = radius
    # 冰面反光：两道斜擦的高光
    for offset in (-radius // 3, radius // 4):
        pygame.draw.line(surface, (*light, 110),
                         (center - radius + 3, center + offset),
                         (center + radius - 3, center + offset - 3), 1)
    # 三根细冰刺（不要太粗，否则整块地形会被三角形吃掉）
    for index in range(3):
        angle = math.tau * index / 3 - math.pi / 2
        length = radius * (0.72 if index == 0 else 0.58)
        tip = (center + math.cos(angle) * length, center + math.sin(angle) * length)
        side = 0.34
        left = (center + math.cos(angle - side) * radius * 0.30,
                center + math.sin(angle - side) * radius * 0.30)
        right = (center + math.cos(angle + side) * radius * 0.30,
                 center + math.sin(angle + side) * radius * 0.30)
        pygame.draw.polygon(surface, (*color, 235), [tip, left, right])
        pygame.draw.line(surface, (*light, 240), left, tip, 1)
        pygame.draw.line(surface, (*ink, 190), right, tip, 1)
    # 冰裂：三道从中心散开的细白线
    for index in range(3):
        angle = math.tau * index / 3 + 0.7
        end = (center + math.cos(angle) * (radius - 3),
               center + math.sin(angle) * (radius - 3))
        pygame.draw.line(surface, (*light, 150), (center, center), end, 1)
    pygame.draw.circle(surface, (*ink, 200), (center, center), max(2, radius // 6))


def _paint_lightning(surface: pygame.Surface, color, light, dark, ink, radius: int) -> None:
    """雷：焦痕 + 两道折线电弧 + 四枚放电钉。"""
    pygame.draw.ellipse(surface, (*_shade(dark, 0.9), 150),
                        pygame.Rect(0, 0, radius * 2, radius * 2))
    pygame.draw.ellipse(surface, (*ink, 190), pygame.Rect(0, 0, radius * 2, radius * 2), 1)
    center = radius
    for index in range(2):
        angle = math.pi * index + 0.6
        points = [(center, center)]
        for step in range(1, 4):
            spread = (radius * 0.85) * step / 3
            wobble = (-1) ** step * radius * 0.22
            points.append((center + math.cos(angle) * spread - math.sin(angle) * wobble,
                           center + math.sin(angle) * spread + math.cos(angle) * wobble))
        pygame.draw.lines(surface, (*color, 235), False, points, 2)
        pygame.draw.lines(surface, (*light, 210), False, points[1:], 1)
    for index in range(4):
        angle = math.tau * index / 4 + math.pi / 4
        px = round(center + math.cos(angle) * (radius - 2))
        py = round(center + math.sin(angle) * (radius - 2))
        pygame.draw.rect(surface, (*light, 230), (px - 1, py - 1, 3, 3))


def _paint_poison(surface: pygame.Surface, color, light, dark, ink, radius: int) -> None:
    """毒：凹凸沼泽面 + 三个冒泡 + 起伏的边缘。"""
    points = []
    for step in range(28):
        angle = math.tau * step / 28
        wobble = 1.0 + 0.08 * math.sin(angle * 3) + 0.04 * math.cos(angle * 5)
        points.append((radius + math.cos(angle) * radius * 0.92 * wobble,
                       radius + math.sin(angle) * radius * 0.92 * wobble))
    pygame.draw.polygon(surface, (*_shade(color, 0.42), 170), points)
    # 内层毒液：小一圈、亮一档，做出"液面"的层次
    inner = [(radius + (x - radius) * 0.68, radius + (y - radius) * 0.68)
             for x, y in points]
    pygame.draw.polygon(surface, (*_shade(color, 0.62), 190), inner)
    pygame.draw.polygon(surface, (*ink, 210), points, 1)
    # 冒泡：大小不一，带高光点
    for fx, fy, size in ((0.60, 0.58, 4), (0.42, 0.72, 3), (0.56, 0.36, 3),
                         (0.76, 0.46, 2), (0.34, 0.44, 2)):
        bx = round(radius * 2 * fx)
        by = round(radius * 2 * fy)
        pygame.draw.circle(surface, (*color, 235), (bx, by), size)
        pygame.draw.circle(surface, (*light, 240), (bx - 1, by - 1), max(1, size - 2))
    # 毒气：几缕上升的淡色细点
    for fx, fy in ((0.30, 0.30), (0.70, 0.26), (0.50, 0.20)):
        surface.set_at((round(radius * 2 * fx), round(radius * 2 * fy)), (*light, 150))


def _paint_arcane(surface: pygame.Surface, color, light, dark, ink, radius: int) -> None:
    """奥术：双层符文环 + 四个刻度 + 中心菱核。"""
    center = radius
    pygame.draw.ellipse(surface, (*_shade(color, 0.4), 120),
                        pygame.Rect(0, 0, radius * 2, radius * 2))
    pygame.draw.ellipse(surface, (*color, 220), pygame.Rect(0, 0, radius * 2, radius * 2), 1)
    inner = pygame.Rect(0, 0, int(radius * 1.35), int(radius * 1.35))
    inner.center = (center, center)
    pygame.draw.ellipse(surface, (*light, 190), inner, 1)
    for index in range(4):
        angle = math.tau * index / 4 + math.pi / 8
        px = center + math.cos(angle) * (radius - 2)
        py = center + math.sin(angle) * (radius - 2)
        pygame.draw.line(surface, (*light, 220),
                         (px - math.cos(angle) * 3, py - math.sin(angle) * 3), (px, py), 2)
    pygame.draw.polygon(surface, (*light, 225),
                        [(center, center - radius * 0.42),
                         (center + radius * 0.30, center),
                         (center, center + radius * 0.42),
                         (center - radius * 0.30, center)])
    pygame.draw.polygon(surface, (*ink, 220),
                        [(center, center - radius * 0.42),
                         (center + radius * 0.30, center),
                         (center, center + radius * 0.42),
                         (center - radius * 0.30, center)], 1)


def _paint_liquid(surface: pygame.Surface, color, light, dark, ink, radius: int,
                  metal: bool = False) -> None:
    """水/金属：水洼涟漪 或 金属残片。"""
    pygame.draw.ellipse(surface, (*_shade(color, 0.55), 150),
                        pygame.Rect(0, 0, radius * 2, radius * 2))
    pygame.draw.ellipse(surface, (*light, 180), pygame.Rect(0, 0, radius * 2, radius * 2), 1)
    for scale in (0.72, 0.44):
        rect = pygame.Rect(0, 0, int(radius * 2 * scale), int(radius * 2 * scale * 0.62))
        rect.center = (radius, radius)
        pygame.draw.ellipse(surface, (*light, 130), rect, 1)
    if metal:
        for angle in (0.4, 2.1, 4.0):
            px = round(radius + math.cos(angle) * radius * 0.45)
            py = round(radius + math.sin(angle) * radius * 0.45)
            pygame.draw.polygon(surface, (*light, 220),
                                [(px, py - 2), (px + 2, py), (px, py + 2), (px - 2, py)])


PAINTERS = {
    "fire": _paint_fire,
    "ice": _paint_ice,
    "lightning": _paint_lightning,
    "poison": _paint_poison,
    "arcane": _paint_arcane,
    "wet": lambda *args: _paint_liquid(*args),
    "metal": lambda *args: _paint_liquid(*args, metal=True),
}


def terrain_surface(element: str, radius: int) -> pygame.Surface:
    """取一块元素地形贴图（带缓存）。画布比半径大 4px，留出边缘呼吸空间。"""
    key = (element, radius)
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    size = radius * 2 + 4
    surface = pygame.Surface((size, size), pygame.SRCALPHA)
    painter = PAINTERS.get(element, PAINTERS["arcane"])
    # 画布比地形大 2px，绘制时整体偏移 2px 让中心对齐
    painter(surface, *ELEMENT_PALETTE.get(element, ELEMENT_PALETTE["arcane"]), radius + 2)
    _CACHE[key] = surface
    return surface


def draw_terrain(surface: pygame.Surface, element: str, center: tuple[int, int],
                 radius: int, pulse: float = 1.0) -> None:
    """把一块元素地形画到地面：`pulse` 控制整体亮度（0.6–1.0 呼吸）。"""
    art = terrain_surface(element, radius)
    if pulse < 0.999:
        art = art.copy()
        art.set_alpha(int(255 * max(0.15, min(1.0, pulse))))
    rect = art.get_rect(center=center)
    surface.blit(art, rect)
