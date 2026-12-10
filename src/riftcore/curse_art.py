"""§8.2 二十四件诅咒道具的 16×16 图标与「代价/收益」双徽记。

统一语言（资产清单 §8.2）：洋红外框 + 深紫底，中心剪影每件独立；
获得前的预览要在同一行给出两枚小徽记：**代价在左、收益在右**。

图标全部现画，不进贴图文件 —— 诅咒数量会随设计扩张，程序化绘制不需要重新出图，
也保证 1× 下边界清晰（洋红边框是识别诅咒的唯一强线索，绝不能糊）。
"""

from __future__ import annotations

import math

import pygame

ICON_SIZE = 16
BADGE_SIZE = 9

# 洋红外框 + 深紫底
FRAME = (0xFF, 0x64, 0xCD)
FRAME_DIM = (0x6B, 0x2A, 0x55)
BASE = (0x2A, 0x1C, 0x33)
BASE_DARK = (0x1B, 0x12, 0x22)
INK = (0x10, 0x15, 0x22)
WHITE = (0xF2, 0xEE, 0xFA)
GOLD = (0xFF, 0xC8, 0x57)
SILVER = (0xC5, 0xD0, 0xDC)
FIRE = (0xFF, 0x68, 0x47)
ICE = (0x76, 0xCF, 0xFF)
BOLT = (0xFF, 0xE6, 0x6D)
POISON = (0x91, 0xE3, 0x6A)
ARCANE = (0xB5, 0x8C, 0xFF)
BLOOD = (0xC9, 0x30, 0x4A)

_icon_cache: dict[tuple, pygame.Surface] = {}


def _base_surface() -> pygame.Surface:
    """深紫底 + 洋红外框：所有诅咒共用同一层。"""
    surface = pygame.Surface((ICON_SIZE, ICON_SIZE), pygame.SRCALPHA)
    surface.fill((0, 0, 0, 0))
    pygame.draw.rect(surface, BASE, (1, 1, 14, 14))
    pygame.draw.rect(surface, BASE_DARK, (1, 11, 14, 4))
    pygame.draw.rect(surface, FRAME, (0, 0, 16, 16), 1)
    return surface


def _coin(surface, cx, cy, filled=GOLD) -> None:
    pygame.draw.circle(surface, filled, (cx, cy), 3)
    surface.set_at((cx, cy), BASE_DARK)


def _glyph_shadow_tax(surface) -> None:
    """裂口钱币与黑影缺口。"""
    _coin(surface, 7, 8)
    pygame.draw.line(surface, BASE_DARK, (7, 4), (7, 12), 1)
    for dy in (3, 6, 10, 13):
        surface.set_at((10, dy), (0x30, 0x20, 0x3A))


def _glyph_brittle_core(surface) -> None:
    """裂纹心形晶体。"""
    for y in range(4, 12):
        half = 4 if y < 8 else max(1, 11 - y)
        pygame.draw.line(surface, (0xC4, 0x6C, 0xFF), (7 - half, y), (7 + half, y), 1)
    pygame.draw.lines(surface, WHITE, False, [(7, 4), (6, 7), (9, 8), (7, 12)], 1)


def _glyph_static_tide(surface) -> None:
    """环形电云与追踪点。"""
    pygame.draw.circle(surface, BOLT, (7, 8), 5, 1)
    pygame.draw.lines(surface, BOLT, False, [(4, 8), (6, 6), (5, 9), (8, 7), (7, 10)], 1)
    surface.set_at((7, 3), WHITE)


def _glyph_sluggish_gear(surface) -> None:
    """半停齿轮与速度刻线。"""
    pygame.draw.circle(surface, SILVER, (7, 8), 4, 1)
    for index in range(4):
        angle = index * 90 + 45
        x = round(7 + math.cos(math.radians(angle)) * 5)
        y = round(8 + math.sin(math.radians(angle)) * 5)
        surface.set_at((x, y), SILVER)
    pygame.draw.line(surface, BLOOD, (11, 5), (12, 11), 1)


def _glyph_greedy_ember(surface) -> None:
    """火焰包住齿币。"""
    _coin(surface, 7, 8)
    pygame.draw.lines(surface, FIRE, False, [(3, 12), (4, 7), (6, 4), (7, 6), (9, 4), (11, 8), (12, 12)], 1)


def _glyph_weightless_boots(surface) -> None:
    """倾斜靴底与漂移弧。"""
    pygame.draw.polygon(surface, SILVER, [(3, 11), (11, 11), (11, 7), (6, 9), (3, 9)])
    for index in range(3):
        pygame.draw.circle(surface, (0x8A, 0x96, 0xB4), (12 - index * 3, 4 + index), 1, 1)


def _glyph_blind_mirror(surface) -> None:
    """半遮镜面与边缘暗角。"""
    pygame.draw.rect(surface, SILVER, (4, 4, 8, 9), 1)
    pygame.draw.rect(surface, INK, (8, 4, 4, 9))
    pygame.draw.line(surface, SILVER, (8, 4), (8, 12), 1)


def _glyph_hollow_tonic(surface) -> None:
    """空心药瓶与断裂滴管。"""
    pygame.draw.rect(surface, (0x59, 0xC8, 0xA6), (5, 5, 6, 8), 1)
    pygame.draw.line(surface, BASE_DARK, (7, 6), (7, 11), 1)
    pygame.draw.line(surface, SILVER, (9, 2), (9, 4), 1)
    surface.set_at((9, 5), BLOOD)


def _glyph_wraith_pact(surface) -> None:
    """幽灵印章与追猎箭头。"""
    pygame.draw.circle(surface, ARCANE, (6, 9), 3, 1)
    pygame.draw.lines(surface, ARCANE, False, [(9, 5), (12, 5), (12, 8)], 1)
    surface.set_at((11, 7), WHITE)


def _glyph_broken_compass(surface) -> None:
    """错位指针与裂盘。"""
    pygame.draw.circle(surface, SILVER, (7, 8), 5, 1)
    pygame.draw.line(surface, GOLD, (7, 8), (10, 11), 1)
    pygame.draw.line(surface, BLOOD, (4, 11), (6, 4), 1)


def _glyph_glass_magazine(surface) -> None:
    """裂纹弹匣与弹簧。"""
    pygame.draw.rect(surface, ICE, (4, 4, 7, 9), 1)
    for y in (6, 8, 10):
        surface.set_at((6, y), WHITE)
    pygame.draw.line(surface, BLOOD, (9, 5), (11, 8), 1)


def _glyph_barbed_contract(surface) -> None:
    """倒钩纸契与闪刃。"""
    pygame.draw.rect(surface, (0xE8, 0xE2, 0xD2), (3, 4, 7, 9), 1)
    for dy in (6, 8, 10):
        pygame.draw.line(surface, (0x8A, 0x82, 0x74), (4, dy), (8, dy), 1)
    pygame.draw.line(surface, BLOOD, (11, 4), (11, 10), 1)
    surface.set_at((10, 11), BLOOD)
    surface.set_at((12, 9), BLOOD)


def _glyph_echo_debt(surface) -> None:
    """双层金币与敌弹点。"""
    _coin(surface, 6, 7)
    pygame.draw.circle(surface, FRAME_DIM, (9, 10), 3)
    surface.set_at((5, 4), BOLT)
    surface.set_at((10, 3), BOLT)


def _glyph_hungry_core(surface) -> None:
    """张口炉芯与击杀刻痕。"""
    pygame.draw.polygon(surface, FIRE, [(3, 9), (7, 4), (11, 9)])
    pygame.draw.lines(surface, INK, False, [(5, 8), (7, 10), (9, 8)], 1)
    for dx in (4, 7, 10):
        surface.set_at((dx, 12), WHITE)


def _glyph_red_fog_lens(surface) -> None:
    """红色滤片与刀锋：滤片用横向两条雾带，别画成禁行标志。"""
    for y in (5, 8, 11):
        pygame.draw.line(surface, (0xC0, 0x3C, 0x50), (3, y), (12, y - 2), 1)
    pygame.draw.line(surface, (0xFF, 0x9A, 0x8A), (10, 3), (13, 12), 1)
    surface.set_at((4, 4), (0xFF, 0xC8, 0xBE))


def _glyph_rusted_oath(surface) -> None:
    """锈蚀扳手与升级箭头。"""
    pygame.draw.line(surface, (0xA8, 0x76, 0x4A), (4, 11), (10, 5), 2)
    pygame.draw.circle(surface, (0xA8, 0x76, 0x4A), (11, 4), 2)
    pygame.draw.lines(surface, GOLD, False, [(4, 5), (7, 2), (10, 5)], 1)


def _glyph_swarm_unbound(surface) -> None:
    """分叉蜂群轨迹。"""
    for index, (dx, dy) in enumerate(((0, 0), (-3, -3), (3, -3), (-3, 3), (3, 3))):
        pygame.draw.circle(surface, BOLT if index % 2 else (0xE0, 0xB4, 0x4C),
                           (7 + dx, 8 + dy), 1)
    pygame.draw.lines(surface, FRAME_DIM, False, [(7, 8), (4, 5), (7, 4)], 1)
    pygame.draw.lines(surface, FRAME_DIM, False, [(7, 8), (10, 5), (9, 3)], 1)


def _glyph_rift_scar(surface) -> None:
    """开裂空间环与闪避箭头。"""
    pygame.draw.circle(surface, ARCANE, (7, 8), 5, 1)
    pygame.draw.lines(surface, WHITE, False, [(6, 3), (8, 7), (6, 9), (9, 13)], 1)
    pygame.draw.lines(surface, FRAME, False, [(11, 6), (13, 8), (11, 10)], 1)


def _glyph_reversed_hourglass(surface) -> None:
    """倒置沙漏与增殖刻度：上下两块三角沙堆 + 中间细颈，别画成「Z」。"""
    pygame.draw.lines(surface, SILVER, False,
                      [(3, 3), (11, 3), (8, 7), (8, 8), (11, 12), (3, 12), (6, 8), (6, 7), (3, 3)], 1)
    pygame.draw.line(surface, GOLD, (4, 11), (10, 11), 1)   # 下半部积沙
    pygame.draw.line(surface, GOLD, (5, 4), (9, 4), 1)      # 上半部剩沙
    for dy in (5, 8, 11):
        surface.set_at((13, dy), FRAME)


def _glyph_cursed_ledger(surface) -> None:
    """锁格契书与礼物小匣。"""
    pygame.draw.rect(surface, (0xE8, 0xE2, 0xD2), (3, 3, 7, 10), 1)
    pygame.draw.rect(surface, INK, (4, 6, 5, 2))
    pygame.draw.rect(surface, GOLD, (9, 9, 5, 4), 1)
    surface.set_at((11, 11), FRAME)


def _glyph_cyclops_fire(surface) -> None:
    """单眼准星与锁定线。"""
    pygame.draw.circle(surface, FIRE, (7, 8), 5, 1)
    pygame.draw.circle(surface, WHITE, (7, 8), 2)
    surface.set_at((7, 8), INK)
    pygame.draw.line(surface, FRAME_DIM, (7, 2), (7, 4), 1)
    pygame.draw.line(surface, FRAME_DIM, (7, 12), (7, 14), 1)


def _glyph_broken_talisman(surface) -> None:
    """碎盾护符与奖励星。"""
    pygame.draw.lines(surface, SILVER, False, [(4, 3), (4, 9), (7, 12), (10, 9), (10, 3)], 1)
    pygame.draw.line(surface, FRAME, (5, 11), (9, 4), 1)
    _star(surface, 12.5, 5.0, 2.6, GOLD)


def _glyph_silent_bell(surface) -> None:
    """无声铃铛与方向波纹。"""
    pygame.draw.polygon(surface, SILVER, [(4, 10), (5, 5), (9, 5), (10, 10)])
    pygame.draw.line(surface, SILVER, (3, 11), (11, 11), 1)
    surface.set_at((7, 12), GOLD)
    for radius in (2, 4):
        pygame.draw.circle(surface, FRAME_DIM, (12, 6), radius, 1)


def _glyph_core_gamble(surface) -> None:
    """半裂炉心与史诗菱晶。"""
    pygame.draw.circle(surface, FIRE, (7, 8), 4, 1)
    pygame.draw.line(surface, INK, (7, 4), (7, 12), 1)
    surface.set_at((5, 6), WHITE)
    surface.set_at((9, 10), WHITE)
    pygame.draw.polygon(surface, ARCANE, [(12, 3), (14, 6), (12, 9), (10, 6)])


def _star(surface, cx: float, cy: float, radius: float, color) -> None:
    for index in range(5):
        angle = -90 + index * 72
        end = (round(cx + math.cos(math.radians(angle)) * radius),
               round(cy + math.sin(math.radians(angle)) * radius))
        pygame.draw.line(surface, color, (round(cx), round(cy)), end, 1)


# 诅咒 id → 中心剪影
_GLYPHS = {
    "shadow_tax": _glyph_shadow_tax,
    "brittle_core": _glyph_brittle_core,
    "static_tide": _glyph_static_tide,
    "sluggish_gear": _glyph_sluggish_gear,
    "greedy_ember": _glyph_greedy_ember,
    "weightless_boots": _glyph_weightless_boots,
    "blind_mirror": _glyph_blind_mirror,
    "hollow_tonic": _glyph_hollow_tonic,
    "wraith_pact": _glyph_wraith_pact,
    "broken_compass": _glyph_broken_compass,
    "glass_magazine": _glyph_glass_magazine,
    "barbed_contract": _glyph_barbed_contract,
    "echo_debt": _glyph_echo_debt,
    "hungry_core": _glyph_hungry_core,
    "red_fog_lens": _glyph_red_fog_lens,
    "rusted_oath": _glyph_rusted_oath,
    "swarm_unbound": _glyph_swarm_unbound,
    "rift_scar": _glyph_rift_scar,
    "reversed_hourglass": _glyph_reversed_hourglass,
    "cursed_ledger": _glyph_cursed_ledger,
    "cyclops_fire": _glyph_cyclops_fire,
    "broken_talisman": _glyph_broken_talisman,
    "silent_bell": _glyph_silent_bell,
    "core_gamble": _glyph_core_gamble,
}

CURSE_ICON_IDS = tuple(_GLYPHS)


def curse_icon(curse_id: str, dim: bool = False) -> pygame.Surface:
    """取一件诅咒的 16×16 图标（未知 id 画一个通用裂晶，绝不崩）。"""
    key = (curse_id, dim)
    cached = _icon_cache.get(key)
    if cached is not None:
        return cached
    surface = _base_surface()
    glyph = _GLYPHS.get(curse_id)
    if glyph is None:
        pygame.draw.lines(surface, FRAME, False, [(7, 3), (9, 6), (6, 8), (9, 12)], 1)
    else:
        glyph(surface)
    if dim:
        surface.fill((112, 120, 138, 255), special_flags=pygame.BLEND_RGBA_MULT)
    _icon_cache[key] = surface
    return surface


def effect_badge(kind: str) -> pygame.Surface:
    """代价/收益小徽记：cost 在上缘开口的洋红三角，gain 在上缘收拢的青色三角。"""
    key = ("badge", kind)
    cached = _icon_cache.get(key)
    if cached is not None:
        return cached
    surface = pygame.Surface((BADGE_SIZE, BADGE_SIZE), pygame.SRCALPHA)
    surface.fill((0, 0, 0, 0))
    if kind == "cost":
        pygame.draw.polygon(surface, (255, 96, 120), [(4, 0), (8, 8), (0, 8)])
        pygame.draw.polygon(surface, INK, [(4, 3), (6, 7), (2, 7)], 1)
    elif kind == "gain":
        pygame.draw.polygon(surface, (110, 226, 200), [(4, 8), (8, 0), (0, 0)])
        pygame.draw.polygon(surface, INK, [(4, 5), (2, 1), (6, 1)], 1)
    else:
        pygame.draw.rect(surface, SILVER, (2, 2, 5, 5), 1)
    _icon_cache[key] = surface
    return surface


def clear_cache() -> None:
    _icon_cache.clear()
