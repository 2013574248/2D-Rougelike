"""§6 三件流派神器的 16×16 主视觉，以及 9 件材料的 16×16 菱晶图标。

全部用整数像素现画（不依赖贴图文件），这样：
1. 材料进度（0/3→3/3）能按段点亮外圈；
2. 冷却能直接叠一层灰化与环形进度；
3. 图鉴、HUD、掉落物三处共用同一份画法，不会各画一套。

画法约定见资产清单 §6：
- 万刃巡天：金色剑轮环绕青白炉芯，3/3 后外圈逐段点亮；
- 天象元素仪：紫色六角仪盘内嵌火/冰/雷/毒/奥术五枚色点，外有轨道刻度；
- 苍穹裁决：橙金轨道炮准星套在青白核心外，中心有垂直炮线；
- 材料：16×16 洋红外框菱晶，近战嵌金剑纹、法术嵌紫五相星、远程嵌橙轨道十字。
"""

from __future__ import annotations

import math

import pygame

ICON_SIZE = 16

# ---- 调色板（与 HUD_LAYOUT 一致的炉心色）----
INK = (0x10, 0x15, 0x22)
GOLD = (0xFF, 0xC8, 0x57)
GOLD_DIM = (0x6B, 0x52, 0x22)
CORE_WHITE = (0xE8, 0xF8, 0xFF)
CYAN = (0x6E, 0xE2, 0xC8)
ARCANE = (0xB5, 0x8C, 0xFF)
MAGENTA = (0xFF, 0x64, 0xCD)
FIRE = (0xFF, 0x8A, 0x4A)
ICE = (0x9E, 0xE0, 0xFF)
LIGHTNING = (0xFF, 0xE8, 0x5C)
POISON = (0x91, 0xE3, 0x6A)
DIM = (0x40, 0x4A, 0x58)
RANGE_ORANGE = (0xFF, 0xB7, 0x4C)

# 材料 → 流派家族
MATERIAL_FAMILY: dict[str, str] = {
    "blade_hilt": "melee", "blade_core": "melee", "storm_grinder": "melee",
    "astral_disc": "spell", "prism_nucleus": "spell", "ether_tuner": "spell",
    "orbit_chip": "ranged", "star_payload": "ranged", "command_shard": "ranged",
}
# 同一家族内三件材料的区分标记：小括号里的格数决定内侧亮点的位置
MATERIAL_VARIANT: dict[str, int] = {
    "blade_hilt": 0, "blade_core": 1, "storm_grinder": 2,
    "astral_disc": 0, "prism_nucleus": 1, "ether_tuner": 2,
    "orbit_chip": 0, "star_payload": 1, "command_shard": 2,
}

_icon_cache: dict[tuple, pygame.Surface] = {}


def _new_surface() -> pygame.Surface:
    surface = pygame.Surface((ICON_SIZE, ICON_SIZE), pygame.SRCALPHA)
    surface.fill((0, 0, 0, 0))
    return surface


def _plot_ring(surface: pygame.Surface, cx: float, cy: float, radius: float,
               color, segments: int = 1, lit: int = -1, gaps: int = 0) -> None:
    """按角度分段的圆环：lit 之前的段用 color，其余用暗色；gaps 控制留缺口数。"""
    step = 6
    for degrees in range(0, 360, step):
        if gaps:
            gap_angle = 360 / gaps
            if degrees % gap_angle < step:
                continue
        seg_index = (degrees * segments) // 360
        paint = color if (lit < 0 or seg_index < lit) else GOLD_DIM
        x = round(cx + math.cos(math.radians(degrees)) * radius)
        y = round(cy + math.sin(math.radians(degrees)) * radius)
        if 0 <= x < ICON_SIZE and 0 <= y < ICON_SIZE:
            surface.set_at((x, y), paint)


def _plot_star(surface: pygame.Surface, cx: float, cy: float, radius: float,
               color, points: int = 5) -> None:
    """五相星：从中心向外画 5 条短辐条（只描外圈散点的话 16px 下看不出星形）。"""
    for index in range(points):
        angle = -90 + index * (360 / points)
        end_x = cx + math.cos(math.radians(angle)) * radius
        end_y = cy + math.sin(math.radians(angle)) * radius
        pygame.draw.line(surface, color, (round(cx), round(cy)), (round(end_x), round(end_y)), 1)
    # 中心一点亮芯，保证缩到 1× 也认得出
    surface.set_at((round(cx), round(cy)), (0xF0, 0xE6, 0xFF))


def _draw_blade_wheel(surface: pygame.Surface, owned: int) -> None:
    """万刃巡天：三道金环上的剑形缺口依次闭合 + 青白炉芯。"""
    _plot_ring(surface, 7.5, 7.5, 6.5, GOLD, segments=3, lit=owned)
    # 四枚剑片：画在环外侧的斜向短刃（画在环内会被环纹吞掉）
    for index, (dx, dy) in enumerate(((-1, -1), (1, -1), (1, 1), (-1, 1))):
        color = GOLD if index < owned + 1 else GOLD_DIM
        inner = (8 + dx * 5, 8 + dy * 5)
        outer = (8 + dx * 7, 8 + dy * 7)
        if 0 <= outer[0] < ICON_SIZE and 0 <= outer[1] < ICON_SIZE:
            pygame.draw.line(surface, color, inner, outer, 1)
    # 青白炉芯
    pygame.draw.rect(surface, CORE_WHITE, (7, 7, 2, 2))
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        surface.set_at((8 + dx, 8 + dy), CYAN)


def _draw_astral_dial(surface: pygame.Surface, owned: int) -> None:
    """天象元素仪：紫色六角仪盘 + 五相色点 + 外圈刻度。"""
    # 六边形仪盘
    points = []
    for index in range(6):
        angle = -90 + index * 60
        points.append((round(7.5 + math.cos(math.radians(angle)) * 6.5),
                       round(7.5 + math.sin(math.radians(angle)) * 6.5)))
    pygame.draw.polygon(surface, ARCANE, points, 1)
    # 五相色点：中心奥术，四周火/冰/雷/毒
    surface.set_at((8, 8), ARCANE)
    surface.set_at((8, 7), ARCANE)
    for (dx, dy), color in (((0, -3), FIRE), ((3, 0), LIGHTNING),
                            ((0, 3), ICE), ((-3, 0), POISON)):
        surface.set_at((8 + dx, 8 + dy), color)
        surface.set_at((8 + dx, 8 + dy - 1), color)
    # 外圈轨道刻度：材料越多刻度越亮（画成 2px 短刻线，1× 下才看得出差别）
    for index in range(8):
        angle = index * 45
        for reach in (6.4, 7.4):
            x = round(7.5 + math.cos(math.radians(angle)) * reach)
            y = round(7.5 + math.sin(math.radians(angle)) * reach)
            if 0 <= x < ICON_SIZE and 0 <= y < ICON_SIZE:
                surface.set_at((x, y), CYAN if index < owned * 3 else DIM)


def _draw_sky_verdict(surface: pygame.Surface, owned: int) -> None:
    """苍穹裁决：橙金准星 + 青白核心 + 中心垂直炮线。"""
    _plot_ring(surface, 7.5, 7.5, 6.0, RANGE_ORANGE, segments=4, lit=owned, gaps=4)
    # 垂直炮线
    for y in (1, 2, 13, 14):
        surface.set_at((8, y), RANGE_ORANGE)
    # 青白核心
    pygame.draw.rect(surface, CORE_WHITE, (7, 7, 2, 2))
    surface.set_at((8, 6), CYAN)
    surface.set_at((8, 9), CYAN)


_DRAWERS = {
    "万刃巡天": _draw_blade_wheel,
    "天象元素仪": _draw_astral_dial,
    "苍穹裁决": _draw_sky_verdict,
}


def special_icon(name: str, owned: int = 3, dim: bool = False,
                 cooldown_ratio: float = 0.0) -> pygame.Surface:
    """取一件神器的 16×16 图标。

    owned：已持有材料数（0–3），决定外圈点亮段数；
    dim：未发现/封存时整体压暗；
    cooldown_ratio：0–1，冷却中在图标外圈画环形进度（0 表示就绪不画）。
    """
    key = (name, owned, dim, round(cooldown_ratio, 2))
    cached = _icon_cache.get(key)
    if cached is not None:
        return cached
    surface = _new_surface()
    drawer = _DRAWERS.get(name)
    if drawer is not None:
        drawer(surface, max(0, min(3, owned)))
    else:
        pygame.draw.rect(surface, GOLD, (3, 3, 10, 10), 1)
    if dim:
        # 只压暗已有像素：铺一层半透明黑会把整张图变成实心方块，
        # 反而让「未发现」比「就绪」更显眼。
        surface.fill((112, 120, 138, 255), special_flags=pygame.BLEND_RGBA_MULT)
    if cooldown_ratio > 0:
        # 环形进度：从 12 点方向顺时针填充
        steps = max(1, round(36 * max(0.0, min(1.0, cooldown_ratio))))
        for index in range(steps):
            angle = -90 + index * (360 / 36)
            x = round(7.5 + math.cos(math.radians(angle)) * 7.0)
            y = round(7.5 + math.sin(math.radians(angle)) * 7.0)
            if 0 <= x < ICON_SIZE and 0 <= y < ICON_SIZE:
                surface.set_at((x, y), GOLD)
    _icon_cache[key] = surface
    return surface


# 每件材料一个独立纹样：以前同家族三件只差几个像素（相似度 0.95），
# 玩家在背包材料页看到的就是「九张一模一样的粉色菱形」，等于没有贴图。
def _glyph_blade_hilt(surface: pygame.Surface) -> None:
    """剑柄：竖柄 + 护手 + 柄头。"""
    pygame.draw.line(surface, GOLD, (7, 4), (7, 10), 1)
    pygame.draw.line(surface, GOLD, (4, 6), (10, 6), 1)
    pygame.draw.rect(surface, GOLD, (6, 3, 3, 2))
    surface.set_at((7, 11), GOLD_DIM)


def _glyph_blade_core(surface: pygame.Surface) -> None:
    """剑芯：菱形晶核 + 上下两截断刃。"""
    pygame.draw.polygon(surface, GOLD, [(7, 4), (10, 7), (7, 10), (4, 7)])
    surface.set_at((7, 7), CORE_WHITE)
    pygame.draw.line(surface, GOLD_DIM, (7, 3), (7, 4), 1)
    pygame.draw.line(surface, GOLD_DIM, (7, 10), (7, 12), 1)


def _glyph_storm_grinder(surface: pygame.Surface) -> None:
    """风磨：四叶风车（斜向刀片），一眼和剑纹区分。"""
    for dx, dy in ((1, -1), (1, 1), (-1, 1), (-1, -1)):
        pygame.draw.line(surface, GOLD, (7, 8), (7 + dx * 4, 8 + dy * 3), 1)
    pygame.draw.rect(surface, CORE_WHITE, (7, 8, 2, 2))


def _glyph_astral_disc(surface: pygame.Surface) -> None:
    """星蚀法盘：圆盘 + 穿越盘面的斜置星轨。"""
    pygame.draw.circle(surface, ARCANE, (7, 8), 4, 1)
    pygame.draw.line(surface, ARCANE, (3, 11), (11, 5), 1)
    for point in ((4, 5), (10, 11)):
        surface.set_at(point, CORE_WHITE)
    surface.set_at((7, 8), ARCANE)


def _glyph_prism_nucleus(surface: pygame.Surface) -> None:
    """四相晶核：正方棱晶 + 四个象限色点（火/冰/雷/毒各一相）。"""
    pygame.draw.rect(surface, ARCANE, (5, 6, 6, 6), 1)
    pygame.draw.line(surface, ARCANE, (5, 6), (10, 11), 1)
    pygame.draw.line(surface, ARCANE, (10, 6), (5, 11), 1)
    surface.set_at((6, 6), FIRE)
    surface.set_at((9, 6), ICE)
    surface.set_at((6, 10), LIGHTNING)
    surface.set_at((9, 10), POISON)
    surface.set_at((7, 8), CORE_WHITE)


def _glyph_ether_tuner(surface: pygame.Surface) -> None:
    """以太定相器：音叉（两根共振齿 + 横梁）。"""
    pygame.draw.line(surface, ARCANE, (5, 4), (5, 9), 1)
    pygame.draw.line(surface, ARCANE, (9, 4), (9, 9), 1)
    pygame.draw.line(surface, ARCANE, (5, 9), (9, 9), 1)
    pygame.draw.line(surface, ARCANE, (7, 9), (7, 12), 1)
    for y in (5, 6, 7):
        surface.set_at((7, y), CORE_WHITE)


def _glyph_orbit_chip(surface: pygame.Surface) -> None:
    """轨道芯片：方形芯片 + 外圈轨道弧。"""
    pygame.draw.rect(surface, RANGE_ORANGE, (5, 6, 6, 5), 1)
    for x in (6, 8, 10):
        surface.set_at((x, 8), RANGE_ORANGE)
    for dx, dy in ((-4, 0), (4, 0), (0, -4), (0, 4)):
        surface.set_at((7 + dx, 8 + dy), RANGE_ORANGE)


def _glyph_star_payload(surface: pygame.Surface) -> None:
    """星载弹头：向下的尖弹体 + 尾翼。"""
    pygame.draw.polygon(surface, RANGE_ORANGE, [(8, 3), (11, 8), (5, 8)])
    pygame.draw.line(surface, RANGE_ORANGE, (5, 11), (7, 8), 1)
    pygame.draw.line(surface, RANGE_ORANGE, (11, 11), (9, 8), 1)
    surface.set_at((8, 6), CORE_WHITE)


def _glyph_command_shard(surface: pygame.Surface) -> None:
    """指挥碎片：破裂的三角片 + 一道裂纹。"""
    pygame.draw.polygon(surface, RANGE_ORANGE, [(4, 11), (8, 4), (11, 10)])
    pygame.draw.line(surface, INK, (8, 4), (7, 11), 1)
    surface.set_at((9, 8), CORE_WHITE)


_MATERIAL_GLYPHS = {
    "blade_hilt": _glyph_blade_hilt, "blade_core": _glyph_blade_core,
    "storm_grinder": _glyph_storm_grinder,
    "astral_disc": _glyph_astral_disc, "prism_nucleus": _glyph_prism_nucleus,
    "ether_tuner": _glyph_ether_tuner,
    "orbit_chip": _glyph_orbit_chip, "star_payload": _glyph_star_payload,
    "command_shard": _glyph_command_shard,
}


def material_icon(material_id: str, dim: bool = False) -> pygame.Surface:
    """取一件材料的 16×16 洋红菱晶图标（内嵌该材料专属纹样）。"""
    key = ("material", material_id, dim)
    cached = _icon_cache.get(key)
    if cached is not None:
        return cached
    surface = _new_surface()
    # 洋红外框菱晶（家族共同外框）
    diamond = [(7, 1), (14, 8), (7, 14), (0, 8)]
    pygame.draw.polygon(surface, MAGENTA, diamond, 1)
    pygame.draw.polygon(surface, (0x2A, 0x1C, 0x33), [(7, 3), (12, 8), (7, 12), (2, 8)])
    glyph = _MATERIAL_GLYPHS.get(material_id)
    if glyph is not None:
        glyph(surface)
    else:  # 未知材料：兜底画一个菱晶核，绝不返回空白
        pygame.draw.polygon(surface, MAGENTA, [(7, 5), (10, 8), (7, 11), (4, 8)])
    if dim:
        surface.fill((112, 120, 138, 255), special_flags=pygame.BLEND_RGBA_MULT)
    _icon_cache[key] = surface
    return surface


def clear_cache() -> None:
    _icon_cache.clear()
