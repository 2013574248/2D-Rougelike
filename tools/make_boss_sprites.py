"""按《逐项美术资产清单》§14 生成首领专属精灵。

清单明确：小首领 64×64、最终首领 112×112，**禁止只放大普通怪**，
每个首领至少 3 个大形状特征，且必须非人形、不画脸。

四个小首领（按现有玩法转译外形，不追加新招式）：
    熔炉守卫  双足攻城炉甲、不对称熔渣板、胸前炉膛、两只大小不同铸锤臂
    潮汐贤者  三瓣潮汐棱壳、中心水核、外绕三枚冰晶书页
    蜂巢主脑  72×56 横向六角母巢、暗金主核、层叠蜂房孔、四支悬挂机械腿
    镜界剑士  无头浮空刃匣、四片镜面翼、紫白透镜、两把平直长刃

最终首领「裂界炉心」112×112：
    32×32 青白多面核心 + 三层不共心轨道环 + 六条浮空装甲肢 + 四个元素节点
"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "sprites"

INK = (0x10, 0x15, 0x22)
DEEP = (0x1B, 0x26, 0x38)
STEEL = (0x40, 0x53, 0x6C)
COLD = (0xC5, 0xD0, 0xDC)
WHITE = (0xE7, 0xF2, 0xF2)
GOLD = (0xFF, 0xC8, 0x57)
CYAN = (0x46, 0xE6, 0xD2)
MAGENTA = (0xF4, 0x5B, 0xCE)
FIRE = (0xFF, 0x68, 0x47)
ICE = (0x76, 0xCF, 0xFF)
BOLT = (0xFF, 0xE6, 0x6D)
POISON = (0x91, 0xE3, 0x6A)
ARCANE = (0xB5, 0x8C, 0xFF)
RUST = (0x73, 0x4B, 0x3C)


class Canvas:
    def __init__(self, width: int, height: int | None = None) -> None:
        self.w = width
        self.h = height if height is not None else width
        self.img = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        self.px = self.img.load()

    def rect(self, x0: float, y0: float, x1: float, y1: float, color) -> None:
        for y in range(max(0, round(y0)), min(self.h, round(y1) + 1)):
            for x in range(max(0, round(x0)), min(self.w, round(x1) + 1)):
                self.px[x, y] = (*color, 255)

    def ellipse(self, cx: float, cy: float, rx: float, ry: float, color,
                filled: bool = True) -> None:
        for y in range(max(0, round(cy - ry)), min(self.h, round(cy + ry) + 1)):
            for x in range(max(0, round(cx - rx)), min(self.w, round(cx + rx) + 1)):
                dx = (x + 0.5 - cx) / max(0.001, rx)
                dy = (y + 0.5 - cy) / max(0.001, ry)
                d = dx * dx + dy * dy
                if d <= 1.0:
                    if filled or d > 0.55:
                        self.px[x, y] = (*color, 255)

    def arc(self, cx: float, cy: float, radius: float, color,
            start: float = 0.0, end: float = math.tau, thickness: float = 1.6) -> None:
        steps = max(8, int(radius * 2.2))
        for index in range(steps + 1):
            angle = start + (end - start) * index / steps
            for offset in (-thickness / 2, 0.0, thickness / 2):
                x = round(cx + math.cos(angle) * (radius + offset))
                y = round(cy + math.sin(angle) * (radius + offset))
                if 0 <= x < self.w and 0 <= y < self.h:
                    self.px[x, y] = (*color, 255)

    def outline(self) -> None:
        border = []
        for y in range(self.h):
            for x in range(self.w):
                if self.px[x, y][3] == 0:
                    continue
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = x + dx, y + dy
                    if not (0 <= nx < self.w and 0 <= ny < self.h) or self.px[nx, ny][3] == 0:
                        border.append((x, y))
                        break
        for x, y in border:
            self.px[x, y] = (*INK, 255)


def furnace_guard() -> Image.Image:
    """熔炉守卫 64×64：双足炉甲 + 不对称熔渣板 + 胸前炉膛 + 两只大小不同铸锤臂。"""
    c = Canvas(64)
    # 躯干：上宽下窄的炉甲
    c.rect(18, 18, 46, 46, RUST)
    c.rect(16, 22, 48, 42, STEEL)
    # 双足
    c.rect(20, 46, 30, 58, STEEL)
    c.rect(34, 46, 44, 58, STEEL)
    # 胸前橙色矩形炉膛
    c.rect(26, 26, 38, 36, FIRE)
    c.rect(28, 28, 36, 34, GOLD)
    # 不对称熔渣板（左小右大）
    c.rect(10, 14, 22, 24, RUST)
    c.rect(42, 10, 58, 26, RUST)
    c.rect(44, 12, 56, 18, GOLD)
    # 铸锤臂：左侧小、右侧大
    c.rect(6, 26, 14, 30, STEEL)
    c.rect(2, 24, 10, 34, COLD)
    c.rect(50, 28, 60, 33, STEEL)
    c.ellipse(58, 38, 8, 7, COLD)
    # 头部横向狭缝传感器（不画脸）
    c.rect(24, 16, 40, 20, STEEL)
    c.rect(26, 17, 38, 19, FIRE)
    c.outline()
    return c.img


def tide_sage() -> Image.Image:
    """潮汐贤者 64×64：三瓣潮汐棱壳 + 中心水核 + 三枚冰晶书页。"""
    c = Canvas(64)
    center = (32, 32)
    # 三瓣棱壳（漂浮、非人形）
    for index in range(3):
        angle = -math.pi / 2 + index * (math.tau / 3)
        px = center[0] + math.cos(angle) * 16
        py = center[1] + math.sin(angle) * 16
        c.ellipse(px, py, 13, 11, CYAN)
        c.ellipse(px, py, 9, 7, (0x2A, 0x6C, 0x7A))
    # 中心青蓝水核
    c.ellipse(center[0], center[1], 10, 10, ICE)
    c.ellipse(center[0], center[1], 5, 5, WHITE)
    # 外绕三枚冰晶书页
    for index in range(3):
        angle = index * (math.tau / 3) + 0.5
        px = center[0] + math.cos(angle) * 26
        py = center[1] + math.sin(angle) * 26
        c.rect(px - 2, py - 6, px + 2, py + 6, ICE)
        c.rect(px - 1, py - 4, px + 1, py + 4, COLD)
    c.outline()
    return c.img


def hive_mind() -> Image.Image:
    """蜂巢主脑 72×56：横向六角母巢 + 暗金主核 + 层叠蜂房孔 + 四支悬挂腿。"""
    c = Canvas(72, 56)
    # 横向六角母巢主体
    for gy in range(3):
        for gx in range(5):
            px = 12 + gx * 12
            py = 12 + gy * 10
            c.ellipse(px, py, 6, 5, (0x4A, 0x38, 0x26), filled=False)
            c.ellipse(px, py, 5, 4, (0x2E, 0x24, 0x1C))
    # 层叠蜂房孔
    for gy in range(2):
        for gx in range(4):
            px = 18 + gx * 12
            py = 16 + gy * 11
            c.ellipse(px, py, 4, 3, (0x1B, 0x2A, 0x33))
    # 中心暗金主核
    c.ellipse(36, 24, 9, 8, GOLD)
    c.ellipse(36, 24, 4, 4, INK)
    # 两侧蜂翼光链
    c.rect(4, 20, 14, 22, CYAN)
    c.rect(58, 20, 68, 22, CYAN)
    # 四支短悬挂机械腿
    for lx in (20, 30, 42, 52):
        c.rect(lx, 38, lx + 3, 50, STEEL)
        c.rect(lx - 1, 50, lx + 4, 52, COLD)
    c.outline()
    return c.img


def mirror_swordsman() -> Image.Image:
    """镜界剑士 64×64：无头浮空刃匣 + 四片镜面翼 + 紫白透镜 + 两把平直长刃。"""
    c = Canvas(64)
    # 无头浮空刃匣主体
    c.rect(24, 20, 40, 44, STEEL)
    c.rect(26, 24, 38, 40, ARCANE)
    # 中心紫白透镜（不画脸）
    c.ellipse(32, 30, 6, 6, WHITE)
    c.ellipse(32, 30, 3, 3, ARCANE)
    # 四片镜面翼（不对称剑阵）
    c.rect(12, 14, 24, 20, COLD)
    c.rect(40, 12, 54, 18, COLD)
    c.rect(10, 34, 22, 39, COLD)
    c.rect(42, 38, 56, 43, COLD)
    # 两把平直长刃（前臂）
    c.rect(26, 44, 30, 60, WHITE)
    c.rect(34, 44, 38, 60, WHITE)
    c.outline()
    return c.img


def rift_core() -> Image.Image:
    """裂界炉心 112×112：青白多面核心 + 三层不共心轨道环 + 六条装甲肢 + 四元素节点。"""
    c = Canvas(112)
    center = (56, 56)
    # 三层不共心轨道环
    for radius, offset, color in ((46, (0, 0), STEEL), (38, (4, -3), (0x46, 0x51, 0x6E)),
                                 (30, (-3, 4), (0x40, 0x53, 0x6C))):
        c.arc(center[0] + offset[0], center[1] + offset[1], radius, color,
              thickness=2.4)
    # 六条长短不等的浮空装甲肢
    for index in range(6):
        angle = index * (math.tau / 6) + 0.35
        length = 34 if index % 2 == 0 else 26
        for step in range(0, length, 3):
            x = round(center[0] + math.cos(angle) * (18 + step))
            y = round(center[1] + math.sin(angle) * (18 + step))
            c.rect(x, y, x + 2, y + 2, STEEL if step % 6 else COLD)
    # 四元素节点（斜向象限各一个）
    for index, color in enumerate((FIRE, ICE, BOLT, POISON)):
        angle = math.pi / 4 + index * (math.tau / 4)
        px = center[0] + math.cos(angle) * 30
        py = center[1] + math.sin(angle) * 30
        c.rect(px - 2, py - 2, px + 2, py + 2, color)
    # 中央 32×32 青白多面核心
    c.rect(40, 40, 72, 72, DEEP)
    c.ellipse(center[0], center[1], 15, 15, WHITE)
    c.ellipse(center[0], center[1], 10, 10, CYAN)
    c.ellipse(center[0], center[1], 5, 5, WHITE)
    # 裂隙洋红裂纹
    for dx, dy in ((-8, 0), (7, 3), (0, 8)):
        c.rect(center[0] + dx, center[1] + dy, center[0] + dx + 2, center[1] + dy + 1, MAGENTA)
    c.outline()
    return c.img


BUILDERS = {
    "boss_furnace": furnace_guard,
    "boss_tide": tide_sage,
    "boss_hive": hive_mind,
    "boss_mirror": mirror_swordsman,
    "boss_final": rift_core,
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, builder in BUILDERS.items():
        image = builder()
        image.save(OUT / f"{name}.png")
        print(f"{name}.png {image.size}")


if __name__ == "__main__":
    main()
