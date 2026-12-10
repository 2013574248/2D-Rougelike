"""§10 房间功能台与交互物的专用主视觉（全部现画，不进贴图文件）。

每类台子都要能一眼看出「这是干什么的」，并且有 完整 / 使用中 / 已使用 三态：
- 恢复舱：白青竖向舱门 + 绿十字，可用时灯条呼吸，用过后变暗并亮「已使用」标记；
- 水晶泉：深青水盘 + 上浮水滴；
- 锻造炉：钢蓝外壳 + 炉心橙金，满级呈灰蓝封条；
- 商人柜台：非人型交易匣（金色眼形价签 + 青色货舱），售罄格留暗色轮廓；
- 奖励台：三段浮空六角基座 + 稀有度光柱（普通青金 / 稀有紫 / 传说橙金）；
- 材料架：24×24 悬浮菱晶架，拾取后只留刻度；
- 出口门：24×32 双片隔离门，锁闭时暗红边框 + 中央 X，清场后青金边缘由下向上点亮。
"""

from __future__ import annotations

import math

import pygame

INK = (0x10, 0x15, 0x22)
CARD = (0x1B, 0x26, 0x38)
LINE = (0x40, 0x53, 0x6C)
TEXT = (0xE6, 0xEC, 0xF6)
DIM = (0x67, 0x74, 0x8C)
GOLD = (0xFF, 0xC8, 0x57)
CYAN = (0x6E, 0xE2, 0xC8)
GREEN = (0x65, 0xD9, 0x8B)
ICE = (0x9E, 0xE0, 0xFF)
ARCANE = (0xB5, 0x8C, 0xFF)
ORANGE = (0xFF, 0xB7, 0x4C)
FIRE = (0xFF, 0x68, 0x47)
STEEL = (0x7F, 0x93, 0xB8)
MAGENTA = (0xFF, 0x64, 0xCD)
LOCK_RED = (0xC9, 0x3A, 0x48)

RARITY_COLORS = {"common": (0x6E, 0xE2, 0xC8), "uncommon": (0x63, 0xC8, 0xF0),
                 "rare": (0xB5, 0x8C, 0xFF), "epic": (0xFF, 0x8A, 0xC8),
                 "legendary": (0xFF, 0xB7, 0x4C)}


def _surface(width: int, height: int) -> pygame.Surface:
    surface = pygame.Surface((width, height), pygame.SRCALPHA)
    surface.fill((0, 0, 0, 0))
    return surface


def rest_pod(done: bool = False, pulse: bool = True) -> pygame.Surface:
    """28×28 恢复舱：竖向舱门 + 绿十字，可用时灯条呼吸。"""
    surface = _surface(28, 30)
    pygame.draw.ellipse(surface, (10, 12, 18, 130), pygame.Rect(5, 24, 18, 5))
    body = (0x2A, 0x3A, 0x4E) if done else (0x33, 0x48, 0x5E)
    pygame.draw.rect(surface, body, (2, 2, 24, 24))
    pygame.draw.rect(surface, LINE, (2, 2, 24, 24), 1)
    # 舱门
    door_color = DIM if done else ICE
    pygame.draw.rect(surface, door_color, (8, 5, 12, 18), 1)
    pygame.draw.line(surface, door_color, (14, 5), (14, 22), 1)
    # 绿十字
    cross = DIM if done else GREEN
    pygame.draw.rect(surface, cross, (12, 9, 4, 10))
    pygame.draw.rect(surface, cross, (9, 12, 10, 4))
    # 灯条：可用时呼吸，用过后常暗
    lamp = DIM if done or not pulse else GOLD
    pygame.draw.rect(surface, lamp, (5, 25, 18, 1))
    if done:
        pygame.draw.line(surface, LOCK_RED, (5, 5), (23, 23), 1)
    return surface


def crystal_spring(done: bool = False) -> pygame.Surface:
    """24×20 水晶泉：深青水盘 + 上浮水滴。"""
    surface = _surface(24, 20)
    pygame.draw.ellipse(surface, (0x1E, 0x3A, 0x44), (1, 9, 22, 10))
    pygame.draw.ellipse(surface, DIM if done else CYAN, (1, 9, 22, 10), 1)
    drop = DIM if done else ICE
    for dx, dy, size in ((6, 5, 2), (12, 2, 3), (17, 6, 2)):
        pygame.draw.circle(surface, drop, (dx, dy), size)
    pygame.draw.line(surface, drop, (12, 12), (12, 6), 1)
    return surface


def forge_anvil(maxed: bool = False, selected: bool = False) -> pygame.Surface:
    """36×28 锻造炉：钢蓝外壳 + 炉心橙金；满级灰蓝封条，选中时炉盖开启。"""
    surface = _surface(36, 30)
    pygame.draw.ellipse(surface, (10, 12, 18, 130), pygame.Rect(4, 24, 28, 6))
    pygame.draw.rect(surface, (0x24, 0x2C, 0x3C), (1, 4, 34, 22))
    pygame.draw.rect(surface, STEEL, (1, 4, 34, 22), 1)
    # 两根竖轨
    pygame.draw.rect(surface, STEEL, (4, 1, 2, 26))
    pygame.draw.rect(surface, STEEL, (30, 1, 2, 26))
    # 炉门：选中时开启（露出内部炉心）
    if maxed:
        pygame.draw.rect(surface, DIM, (10, 8, 16, 14), 1)
        pygame.draw.line(surface, DIM, (10, 8), (26, 22), 1)
        pygame.draw.line(surface, DIM, (26, 8), (10, 22), 1)
    elif selected:
        pygame.draw.rect(surface, (0x3A, 0x16, 0x10), (10, 8, 16, 14))
        pygame.draw.rect(surface, FIRE, (13, 11, 10, 8))
        pygame.draw.rect(surface, GOLD, (15, 13, 6, 4))
    else:
        pygame.draw.rect(surface, (0x2C, 0x34, 0x44), (10, 8, 16, 14))
        pygame.draw.rect(surface, ORANGE, (10, 8, 16, 14), 1)
    # 悬浮齿轮
    pygame.draw.circle(surface, GOLD if not maxed else DIM, (18, 1), 2, 1)
    return surface


def merchant_counter(sold_out: bool = False) -> pygame.Surface:
    """64×32 商人柜台：非人型交易匣 + 金色眼形价签 + 青色货舱。"""
    surface = _surface(64, 34)
    pygame.draw.ellipse(surface, (10, 12, 18, 130), pygame.Rect(4, 26, 56, 7))
    body = (0x24, 0x2A, 0x3A) if sold_out else (0x2E, 0x36, 0x48)
    pygame.draw.polygon(surface, body, [(4, 30), (60, 30), (56, 12), (8, 12)])
    pygame.draw.lines(surface, LINE, True, [(4, 30), (60, 30), (56, 12), (8, 12)], 1)
    # 货舱（青色格）
    for index in range(6):
        cargo = DIM if sold_out else CYAN
        pygame.draw.rect(surface, cargo, (9 + index * 8, 18, 6, 8), 1)
    # 眼形价签
    pygame.draw.polygon(surface, GOLD if not sold_out else DIM,
                        [(24, 4), (32, 0), (40, 4), (32, 8)])
    pygame.draw.circle(surface, INK, (32, 4), 1)
    return surface


def reward_pedestal(rarity: str = "common", taken: bool = False) -> pygame.Surface:
    """48×44 立在地面上的奖励台：底座 + 柱身 + 顶板 + 稀有度光柱。

    用户口径：奖励台要像障碍物一样立在地图上、奖励摆在台面上 ——
    所以画成有厚度的实体（底座/柱/顶板 + 脚下投影），而不是一块 UI 方框。
    """
    surface = _surface(48, 44)
    color = RARITY_COLORS.get(rarity, RARITY_COLORS["common"])
    if taken:
        color = DIM
    cx = 24
    # 脚下投影
    pygame.draw.ellipse(surface, (10, 12, 18, 130), pygame.Rect(cx - 18, 36, 36, 7))
    # 底座（梯形）
    pygame.draw.polygon(surface, (0x24, 0x2E, 0x3E),
                        [(cx - 16, 38), (cx + 16, 38), (cx + 12, 30), (cx - 12, 30)])
    pygame.draw.lines(surface, color, True,
                      [(cx - 16, 38), (cx + 16, 38), (cx + 12, 30), (cx - 12, 30)], 1)
    # 柱身
    pygame.draw.rect(surface, (0x1E, 0x27, 0x36), (cx - 5, 16, 10, 15))
    pygame.draw.rect(surface, color, (cx - 5, 16, 10, 15), 1)
    pygame.draw.line(surface, (0x2E, 0x3A, 0x4C), (cx - 3, 18), (cx - 3, 29), 1)
    # 顶板（放奖励的地方）
    pygame.draw.polygon(surface, (0x2A, 0x36, 0x48),
                        [(cx - 15, 16), (cx + 15, 16), (cx + 12, 10), (cx - 12, 10)])
    pygame.draw.lines(surface, color, True,
                      [(cx - 15, 16), (cx + 15, 16), (cx + 12, 10), (cx - 12, 10)], 1)
    if not taken:
        beam = pygame.Surface((12, 16), pygame.SRCALPHA)
        beam.fill((*color, 80))
        surface.blit(beam, (cx - 6, 0))
        pygame.draw.line(surface, color, (cx - 5, 2), (cx - 5, 9), 1)
        pygame.draw.line(surface, color, (cx + 5, 2), (cx + 5, 9), 1)
    return surface


def material_rack(owned: int = 0) -> pygame.Surface:
    """24×24 悬浮菱晶架：拾取后只留已收集刻度。"""
    surface = _surface(24, 24)
    pygame.draw.rect(surface, CARD, (2, 8, 20, 14))
    pygame.draw.rect(surface, LINE, (2, 8, 20, 14), 1)
    if owned >= 3:
        pygame.draw.polygon(surface, GOLD, [(12, 2), (18, 8), (12, 14), (6, 8)])
        pygame.draw.polygon(surface, INK, [(12, 5), (15, 8), (12, 11), (9, 8)])
    else:
        pygame.draw.polygon(surface, MAGENTA, [(12, 2), (18, 8), (12, 14), (6, 8)], 1)
    for index in range(3):
        pygame.draw.rect(surface, CYAN if index < owned else LINE,
                         (5 + index * 5, 18, 4, 2))
    return surface


def merchant_bays(states: list[tuple[str, bool]] | None = None) -> pygame.Surface:
    """§18.6 商人场景的实体商品舱：6 个舱门，样式随稀有度、状态随售罄。

    - 普通：平面抽屉（一条横向缝）
    - 罕见：带双侧卡扣
    - 稀有/史诗：四角锁扣
    - 传说：独立顶层展示台（抬高 4px）
    - 已售：舱门压暗并画一道斜纹封条
    """
    bays = states or [("common", False)] * 6
    width = 12 * len(bays) + 4
    surface = _surface(width, 20)
    pygame.draw.rect(surface, CARD, (0, 6, width, 14))
    pygame.draw.rect(surface, LINE, (0, 6, width, 14), 1)
    for index, (rarity, sold) in enumerate(bays):
        x = 4 + index * 12
        color = RARITY_COLORS.get(rarity, LINE)
        if rarity == "legendary":
            pygame.draw.rect(surface, color, (x, 1, 10, 18), 1)     # 顶层展示台
        pygame.draw.rect(surface, color if not sold else INK, (x, 8, 10, 10), 1)
        if rarity == "uncommon":
            pygame.draw.rect(surface, color, (x - 1, 10, 1, 6))
            pygame.draw.rect(surface, color, (x + 10, 10, 1, 6))
        elif rarity in ("rare", "epic"):
            for dx, dy in ((0, 0), (9, 0), (0, 9), (9, 9)):
                pygame.draw.rect(surface, color, (x + dx, 8 + dy, 2, 2))
        elif rarity == "legendary":
            pygame.draw.rect(surface, GOLD, (x + 3, 12, 4, 3))
        else:
            pygame.draw.line(surface, color, (x + 2, 13), (x + 8, 13), 1)
        if sold:
            pygame.draw.line(surface, MAGENTA, (x + 1, 18), (x + 9, 8), 1)
    return surface


def portal_gate(unlocked: bool, tick_ms: int = 0,
                opening: float | None = None) -> pygame.Surface:
    """32×40 裂界传送门：椭圆环 + 八枚轨道节点 + 内芯旋涡。

    之前房间出口是一块彩色矩形，看着像贴图漏画；这里做成真正的传送门：
    锁闭时暗红断续环 + 中央 X，清场后青金环逐段点亮、内芯缓慢旋转。
    opening=0→1 时播放「开启」过程：环从下往上接通、内芯从中心张开。
    """
    width, height = 32, 40
    surface = _surface(width, height)
    cx, cy = width // 2, height // 2
    rx, ry = 12, 16
    phase = (tick_ms // 120) % 8

    def ring_point(step: int, scale: float = 1.0) -> tuple[int, int]:
        angle = math.tau * step / 8 - math.pi / 2
        return (round(cx + math.cos(angle) * rx * scale),
                round(cy + math.sin(angle) * ry * scale))

    outer = CYAN if unlocked else LOCK_RED
    progress = 1.0 if opening is None else max(0.0, min(1.0, opening))
    # 外环：按 24 步画出椭圆。锁闭时留断续暗段；开启过程中按进度从下往上接通
    for step in range(24):
        angle = math.tau * step / 24
        x = round(cx + math.cos(angle) * rx)
        y = round(cy + math.sin(angle) * ry)
        if unlocked:
            # 从底部（angle≈90°）向两侧展开：step 越大越晚亮
            spread = abs(math.sin(angle))
            lit = spread <= progress * 1.02
        else:
            lit = step % 3 != 0
        surface.set_at((x, y), outer if lit else (0x40, 0x1C, 0x24))
    # 内芯：解锁后是旋转旋涡（开启过程中从中心张开）；锁闭时才画暗底 + X
    if unlocked:
        if progress > 0.35:
            grow = (progress - 0.35) / 0.65      # 内芯从中心张开
            for step in range(24):
                angle = math.tau * step / 24 + tick_ms / 900.0
                radius = (0.25 + 0.55 * (step % 8) / 8) * grow
                x = round(cx + math.cos(angle) * rx * radius)
                y = round(cy + math.sin(angle) * ry * radius)
                if 0 <= x < width and 0 <= y < height:
                    surface.set_at((x, y), GOLD if step % 3 == 0 else CYAN)
            if progress > 0.9:
                pygame.draw.circle(surface, GOLD, (cx, cy), 2)
        else:
            # 刚开门：中心先亮一点，避免中间空着
            pygame.draw.circle(surface, CYAN, (cx, cy), 1)
    else:
        pygame.draw.circle(surface, (0x2A, 0x1C, 0x24), (cx, cy), 6)
        pygame.draw.line(surface, LOCK_RED, (cx - 5, cy - 6), (cx + 5, cy + 6), 1)
        pygame.draw.line(surface, LOCK_RED, (cx + 5, cy - 6), (cx - 5, cy + 6), 1)
    # 八枚轨道节点：解锁后按时间逐点点亮（开启过程中跟着进度逐枚出现）
    for step in range(8):
        x, y = ring_point(step, 1.0)
        appeared = step / 8 <= progress
        lit = unlocked and appeared and (step + phase) % 8 < 4
        if not appeared and unlocked:
            continue
        pygame.draw.rect(surface, GOLD if lit else outer,
                         pygame.Rect(x - 1, y - 1, 3, 3))
    # 开启瞬间的冲击环
    if unlocked and opening is not None and progress < 0.55:
        radius = round(6 + 14 * progress)
        pygame.draw.circle(surface, GOLD, (cx, cy), radius, 1)
    # 地面投影
    pygame.draw.ellipse(surface, (10, 12, 18, 130), pygame.Rect(cx - 10, cy + ry - 2, 20, 5))
    return surface


def exit_door(unlocked: bool) -> pygame.Surface:
    """24×32 双片隔离门：锁闭暗红边框 + 中央 X，解锁后青金边缘由下向上点亮。"""
    surface = _surface(24, 32)
    frame = CYAN if unlocked else LOCK_RED
    pygame.draw.rect(surface, CARD, (1, 1, 22, 30))
    pygame.draw.rect(surface, frame, (1, 1, 22, 30), 1)
    # 双片门扇
    pygame.draw.rect(surface, (0x26, 0x30, 0x42), (3, 3, 8, 26))
    pygame.draw.rect(surface, (0x22, 0x2C, 0x3C), (13, 3, 8, 26))
    pygame.draw.line(surface, frame, (12, 3), (12, 29), 1)
    if unlocked:
        # 边缘由下向上点亮
        pygame.draw.rect(surface, GOLD, (2, 24, 2, 6))
        pygame.draw.rect(surface, GOLD, (20, 24, 2, 6))
    else:
        pygame.draw.line(surface, LOCK_RED, (5, 12), (19, 20), 2)
        pygame.draw.line(surface, LOCK_RED, (19, 12), (5, 20), 2)
    return surface


def enemy_entry_crack() -> pygame.Surface:
    """48×16 敌潮入口：地面暗红裂纹（画在出生点附近，短促闪烁）。"""
    surface = _surface(48, 16)
    points = [(2, 8), (10, 4), (18, 10), (26, 5), (34, 11), (46, 7)]
    pygame.draw.lines(surface, (0x7A, 0x22, 0x2C), False, points, 1)
    for x, y in points[1:-1]:
        pygame.draw.line(surface, (0x7A, 0x22, 0x2C), (x, y), (x, y + 3), 1)
    return surface


def elite_frame(width: int = 48, height: int = 48) -> pygame.Surface:
    """精英入场标识：金色断角框（四角各缺一段）。"""
    surface = _surface(width, height)
    for x, y, dx, dy in ((0, 0, 1, 1), (width - 1, 0, -1, 1),
                         (0, height - 1, 1, -1), (width - 1, height - 1, -1, -1)):
        pygame.draw.lines(surface, GOLD, False,
                          [(x + dx * 6, y), (x, y), (x, y + dy * 6)], 2)
    return surface


def breathe(tick_ms: int, period_ms: int = 900) -> bool:
    """统一的「呼吸」节拍，给灯条/光柱用，避免各处各写一套。"""
    phase = (tick_ms % period_ms) / period_ms
    return math.sin(phase * math.tau) > 0
