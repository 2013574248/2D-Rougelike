"""§10 功能台贴图（2D 科幻像素风）。

本作是俯视 2D 科幻像素风：金属外壳、能量槽、全息界面、霓虹描边，
不出现石头/木头/条纹遮篷这类奇幻元素。这里逐层叠细节出 PNG 贴图：

- 锻造台 FORGE：金属机架 + 橙色熔炉舱（格栅后透出熔光）+ 顶部锻造臂 + 侧面全息参数屏；
- 交易终端 SHOP：悬浮六棱交易舱 + 三格青色货舱 + 金色全息价签 + 两侧推进器喷口；
- 恢复舱 MEDBAY：白色医疗舱体 + 青色能量液 + 绿色医疗十字 + 舱体散热槽；
- 冷却泉 COOLANT：六边能量池 + 发光冷却液 + 三根输送管；
- 奖励台 PEDESTAL：悬浮六棱台（底座能量环 + 光柱 + 顶板），漂浮而非立在石柱上；
- 传送门 PORTAL：椭圆轨道环 + 八枚节点 + 旋涡内芯；
- 炮台 TURRET：三脚底盘 + 主体 + 顶部能量匣（炮管由代码按瞄准方向旋转绘制）。
每个对象都带脚下投影，读作"立在地图上"的实体。

运行：
    python tools/make_station_sprites.py
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "sprites"

INK = (0x10, 0x15, 0x22)
PLATE_DARK = (0x1E, 0x27, 0x36)      # 金属暗面
PLATE = (0x33, 0x3F, 0x4E)           # 金属主色
PLATE_LIGHT = (0x4A, 0x59, 0x6C)     # 金属亮面
PLATE_EDGE = (0x6C, 0x7E, 0x94)      # 高光棱边
GOLD = (0xFF, 0xC8, 0x57)
GOLD_DARK = (0xB4, 0x84, 0x24)
FIRE = (0xFF, 0x68, 0x47)
FIRE_LIGHT = (0xFF, 0xC8, 0x57)
ICE = (0x9E, 0xE0, 0xFF)
CYAN = (0x6E, 0xE2, 0xC8)
CYAN_DARK = (0x2E, 0x7C, 0x84)
GREEN = (0x65, 0xD9, 0x8B)
MAGENTA = (0xFF, 0x64, 0xCD)
ARCANE = (0xB5, 0x8C, 0xFF)
WHITE = (0xF2, 0xF8, 0xFF)
SHADOW = (8, 10, 16, 120)


def canvas(width: int, height: int) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    return image, ImageDraw.Draw(image)


def ground_shadow(draw: ImageDraw.ImageDraw, cx: int, y: int, half: int, height: int = 6) -> None:
    draw.ellipse([cx - half, y, cx + half, y + height], fill=SHADOW)


def bevel_rect(draw: ImageDraw.ImageDraw, box, fill, light, dark) -> None:
    """带 1px 明暗边的矩形（像素画里的立体感）。"""
    x0, y0, x1, y1 = box
    draw.rectangle(box, fill=fill)
    draw.line([(x0, y0), (x1, y0)], fill=light)
    draw.line([(x0, y0), (x0, y1)], fill=light)
    draw.line([(x0, y1), (x1, y1)], fill=dark)
    draw.line([(x1, y0), (x1, y1)], fill=dark)


def build_forge() -> Image.Image:
    """44×40 锻造机：金属机架 + 橙色熔炉舱 + 顶部锻造臂 + 侧面全息参数屏。"""
    image, d = canvas(44, 40)
    cx = 22
    ground_shadow(d, cx, 34, 19, 6)
    # 顶部锻造臂（液压杆 + 锤头）
    d.rectangle([19, 1, 25, 4], fill=PLATE_DARK)
    d.rectangle([17, 4, 27, 7], fill=PLATE)
    d.line([(17, 4), (27, 4)], fill=PLATE_EDGE)
    d.rectangle([20, 7, 24, 14], fill=PLATE_LIGHT)
    d.line([(22, 7), (22, 14)], fill=PLATE_EDGE)
    # 机架主体
    bevel_rect(d, (7, 14, 37, 34), PLATE, PLATE_LIGHT, PLATE_DARK)
    # 两侧散热鳍
    for x in (5, 39):
        d.rectangle([x, 17, x + 1, 31], fill=PLATE_LIGHT)
        for y in range(18, 31, 3):
            d.point((x, y), fill=PLATE_EDGE)
    # 熔炉舱：格栅后面透出熔光
    d.rectangle([14, 20, 30, 32], fill=INK)
    d.rectangle([15, 21, 29, 31], fill=(0x4A, 0x1C, 0x14))
    d.rectangle([16, 24, 28, 31], fill=FIRE)
    d.rectangle([18, 26, 26, 31], fill=FIRE_LIGHT)
    d.rectangle([20, 28, 24, 31], fill=WHITE)
    for x in range(15, 30, 3):
        d.line([(x, 21), (x, 31)], fill=PLATE_DARK)
    # 全息参数屏（青色，体现科幻感）
    d.rectangle([8, 16, 13, 22], fill=(0x12, 0x2A, 0x30))
    d.rectangle([8, 16, 13, 22], outline=CYAN_DARK)
    for y in (17, 19, 21):
        d.line([(9, y), (12, y)], fill=CYAN)
    d.rectangle([32, 16, 36, 22], fill=(0x12, 0x2A, 0x30))
    d.rectangle([32, 16, 36, 22], outline=CYAN_DARK)
    d.line([(33, 18), (35, 18)], fill=CYAN)
    d.line([(33, 20), (35, 20)], fill=CYAN)
    # 底座
    bevel_rect(d, (9, 34, 35, 37), PLATE_DARK, PLATE, INK)
    return image


def build_merchant() -> Image.Image:
    """72×44 交易终端：悬浮六棱舱 + 三格青色货舱 + 金色全息价签 + 推进器喷口。"""
    image, d = canvas(72, 44)
    cx = 36
    ground_shadow(d, cx, 36, 30, 7)
    # 底部推进器（喷口向下发光）
    for x in (18, 50):
        d.rectangle([x, 30, x + 4, 36], fill=PLATE_DARK)
        d.rectangle([x + 1, 36, x + 3, 38], fill=CYAN_DARK)
        d.point((x + 2, 39), fill=CYAN)
    # 主体：六棱舱
    d.polygon([(8, 24), (16, 14), (56, 14), (64, 24), (56, 32), (16, 32)], fill=PLATE)
    d.line([(8, 24), (16, 14)], fill=PLATE_EDGE)
    d.line([(16, 14), (56, 14)], fill=PLATE_EDGE)
    d.line([(56, 14), (64, 24)], fill=PLATE_LIGHT)
    d.line([(16, 32), (56, 32)], fill=PLATE_DARK)
    d.line([(8, 24), (16, 32)], fill=PLATE_DARK)
    d.line([(64, 24), (56, 32)], fill=PLATE_DARK)
    # 三格青色货舱（在售货位）
    for index in range(3):
        x = 16 + index * 14
        d.rectangle([x, 18, x + 10, 28], fill=(0x10, 0x24, 0x2A))
        d.rectangle([x, 18, x + 10, 28], outline=CYAN_DARK)
        d.rectangle([x + 1, 19, x + 9, 21], fill=CYAN)
        d.rectangle([x + 3, 23, x + 7, 27], fill=CYAN_DARK)
    # 金色全息价签（悬浮在舱体上方）
    d.polygon([(28, 10), (36, 5), (44, 10), (36, 15)], fill=(0x3A, 0x2C, 0x10))
    d.polygon([(30, 10), (36, 7), (42, 10), (36, 13)], fill=GOLD)
    d.point((36, 10), fill=INK)
    d.line([(36, 3), (36, 5)], fill=GOLD_DARK)
    # 侧边天线 + 信号灯
    d.line([(10, 16), (6, 10)], fill=PLATE_LIGHT)
    d.point((6, 9), fill=MAGENTA)
    d.line([(62, 16), (66, 10)], fill=PLATE_LIGHT)
    d.point((66, 9), fill=CYAN)
    return image


def build_rest_pod() -> Image.Image:
    """30×34 恢复舱：白色医疗舱体 + 青色能量液 + 绿色医疗十字 + 散热槽。"""
    image, d = canvas(30, 34)
    cx = 15
    ground_shadow(d, cx, 28, 12, 5)
    # 舱体
    bevel_rect(d, (5, 4, 25, 31), PLATE_LIGHT, PLATE_EDGE, PLATE_DARK)
    # 观察窗（能量液）
    d.rectangle([8, 7, 22, 27], fill=INK)
    d.rectangle([9, 8, 21, 26], fill=(0x12, 0x3C, 0x44))
    d.rectangle([9, 15, 21, 26], fill=CYAN_DARK)
    d.rectangle([9, 22, 21, 26], fill=(0x3A, 0x9C, 0xA8))
    d.line([(10, 16), (20, 16)], fill=CYAN)
    d.point((11, 23), fill=WHITE)
    d.point((17, 24), fill=WHITE)
    # 医疗十字（绿）
    d.rectangle([13, 9, 17, 21], fill=GREEN)
    d.rectangle([10, 13, 20, 17], fill=GREEN)
    d.rectangle([13, 9, 17, 10], fill=(0xC8, 0xFF, 0xD8))
    # 顶部散热槽 + 状态灯
    for x in (7, 10, 13, 16, 19, 22):
        d.point((x, 5), fill=PLATE_DARK)
    d.point((6, 8), fill=GOLD)
    d.point((23, 8), fill=CYAN)
    # 底部支脚
    bevel_rect(d, (3, 30, 27, 33), PLATE, PLATE_LIGHT, INK)
    return image


def build_spring() -> Image.Image:
    """30×26 冷却泉：六边能量池 + 发光冷却液 + 三根输送管。"""
    image, d = canvas(30, 26)
    cx = 15
    ground_shadow(d, cx, 20, 13, 5)
    # 六边池体
    d.polygon([(4, 14), (10, 10), (20, 10), (26, 14), (20, 22), (10, 22)], fill=PLATE)
    d.line([(4, 14), (10, 10)], fill=PLATE_EDGE)
    d.line([(10, 10), (20, 10)], fill=PLATE_EDGE)
    d.line([(20, 22), (26, 14)], fill=PLATE_DARK)
    d.line([(10, 22), (20, 22)], fill=PLATE_DARK)
    # 池内冷却液
    d.polygon([(7, 15), (11, 12), (19, 12), (23, 15), (19, 20), (11, 20)], fill=CYAN_DARK)
    d.line([(9, 16), (15, 16)], fill=CYAN)
    d.point((12, 15), fill=WHITE)
    d.point((18, 17), fill=WHITE)
    # 三根输送管
    for x, height in ((9, 7), (15, 9), (21, 6)):
        d.rectangle([x, 10 - height, x + 1, 12], fill=PLATE_LIGHT)
        d.rectangle([x - 1, 10 - height, x + 2, 10 - height + 2], fill=PLATE_EDGE)
        d.point((x, 10 - height + 2), fill=CYAN)
    return image


def build_pedestal(rarity: str = "common") -> Image.Image:
    """48×44 奖励台：悬浮六棱台（能量环底座 + 光柱 + 顶板），不落地。"""
    colors = {"common": CYAN, "uncommon": (0x63, 0xC8, 0xF0), "rare": ARCANE,
              "epic": (0xFF, 0x8A, 0xC8), "legendary": GOLD}
    accent = colors.get(rarity, CYAN)
    image, d = canvas(48, 44)
    cx = 24
    ground_shadow(d, cx, 36, 17, 6)
    # 地面能量环（悬浮底座）
    d.ellipse([cx - 14, 32, cx + 14, 38], fill=(0x1A, 0x24, 0x32))
    d.ellipse([cx - 14, 32, cx + 14, 38], outline=accent)
    d.ellipse([cx - 9, 34, cx + 9, 37], outline=accent)
    # 光柱（顶板 → 底座）
    beam = Image.new("RGBA", (12, 14), (*accent, 70))
    image.alpha_composite(beam, (cx - 6, 20))
    d.line([(cx - 5, 33), (cx - 5, 21)], fill=accent)
    d.line([(cx + 5, 33), (cx + 5, 21)], fill=accent)
    # 六棱柱体
    d.polygon([(cx - 7, 22), (cx, 18), (cx + 7, 22), (cx + 7, 30),
               (cx, 34), (cx - 7, 30)], fill=PLATE)
    d.line([(cx - 7, 22), (cx, 18)], fill=PLATE_EDGE)
    d.line([(cx, 18), (cx + 7, 22)], fill=PLATE_EDGE)
    d.line([(cx - 7, 30), (cx, 34)], fill=PLATE_DARK)
    d.line([(cx, 34), (cx + 7, 30)], fill=PLATE_DARK)
    d.line([(cx - 2, 21), (cx - 2, 31)], fill=accent)
    d.line([(cx + 2, 21), (cx + 2, 31)], fill=accent)
    # 顶板
    d.polygon([(cx - 13, 18), (cx, 12), (cx + 13, 18), (cx, 22)], fill=PLATE_LIGHT)
    d.line([(cx - 13, 18), (cx, 12)], fill=PLATE_EDGE)
    d.line([(cx, 12), (cx + 13, 18)], fill=accent)
    d.line([(cx - 13, 18), (cx, 22)], fill=PLATE_DARK)
    d.line([(cx + 13, 18), (cx, 22)], fill=PLATE_DARK)
    return image


def build_turret() -> Image.Image:
    """22×20 折叠炮台：三脚底盘 + 主体 + 顶部能量匣（炮管由代码按瞄准旋转）。"""
    image, d = canvas(22, 20)
    cx = 11
    ground_shadow(d, cx, 15, 9, 4)
    # 三脚（亮金属 + 高光边，否则在地板上会糊成一团黑）
    for dx in (-8, 8):
        d.line([(cx, 12), (cx + dx, 18)], fill=PLATE_EDGE)
        d.rectangle([cx + dx - 1, 17, cx + dx + 1, 18], fill=PLATE_LIGHT)
    d.line([(cx, 12), (cx, 18)], fill=PLATE_EDGE)
    d.rectangle([cx - 1, 18, cx + 1, 19], fill=PLATE_LIGHT)
    # 主体
    bevel_rect(d, (cx - 7, 6, cx + 7, 14), PLATE, PLATE_LIGHT, PLATE_DARK)
    # 顶部能量匣（青色）
    d.rectangle([cx - 4, 3, cx + 4, 6], fill=PLATE_DARK)
    d.rectangle([cx - 3, 4, cx + 3, 6], fill=CYAN)
    d.point((cx, 5), fill=WHITE)
    # 侧向散热槽
    for y in (8, 10, 12):
        d.line([(cx - 6, y), (cx - 3, y)], fill=PLATE_EDGE)
        d.line([(cx + 3, y), (cx + 6, y)], fill=PLATE_EDGE)
    return image


def build_portal(locked: bool = False) -> Image.Image:
    """32×40 传送门贴图（开启态）。锁闭态在代码里用同一张 + 暗化叠 X。"""
    image, d = canvas(32, 40)
    cx, cy = 16, 20
    ground_shadow(d, cx, 34, 12, 5)
    rx, ry = 12, 15
    ring = CYAN
    for step in range(48):
        angle = math.tau * step / 48
        x = round(cx + math.cos(angle) * rx)
        y = round(cy + math.sin(angle) * ry)
        d.point((x, y), fill=ring)
    # 八枚节点
    for step in range(8):
        angle = math.tau * step / 8 - math.pi / 2
        x = round(cx + math.cos(angle) * rx)
        y = round(cy + math.sin(angle) * ry)
        d.rectangle([x - 1, y - 1, x + 1, y + 1], fill=GOLD)
    # 内芯旋涡（三层：暗底 → 青色旋臂 → 金色高光）
    d.ellipse([cx - rx + 3, cy - ry + 3, cx + rx - 3, cy + ry - 3], fill=(0x18, 0x2A, 0x3A))
    for step in range(48):
        angle = math.tau * step / 48
        radius = 0.25 + 0.55 * (step % 12) / 12
        x = round(cx + math.cos(angle) * rx * radius)
        y = round(cy + math.sin(angle) * ry * radius)
        if step % 5 == 0:
            d.point((x, y), fill=GOLD)
        elif step % 3 == 0:
            d.point((x, y), fill=(0xC8, 0xF8, 0xEE))
        else:
            d.point((x, y), fill=CYAN)
    d.ellipse([cx - 4, cy - 4, cx + 4, cy + 4], fill=(0xF2, 0xFE, 0xFF))
    d.ellipse([cx - 2, cy - 2, cx + 2, cy + 2], fill=(0xFF, 0xFF, 0xFF))
    # 环上的暗边，增加层次
    for step in range(48):
        angle = math.tau * step / 48 + 0.06
        x = round(cx + math.cos(angle) * (rx + 1))
        y = round(cy + math.sin(angle) * (ry + 1))
        if 0 <= x < 32 and 0 <= y < 40:
            d.point((x, y), fill=(0x2A, 0x3A, 0x4A))
    return image


def build_coin() -> Image.Image:
    """18×18 金币：齿轮币边 + 内圈 + 高光（奖励房/结算里的「金币」用它）。"""
    image, d = canvas(18, 18)
    cx, cy = 9, 9
    d.ellipse([1, 1, 17, 17], fill=GOLD_DARK)
    d.ellipse([2, 2, 16, 16], fill=GOLD)
    for step in range(8):
        angle = math.tau * step / 8
        x = round(cx + math.cos(angle) * 8)
        y = round(cy + math.sin(angle) * 8)
        d.rectangle([x - 1, y - 1, x + 1, y + 1], fill=GOLD)
    d.ellipse([4, 4, 14, 14], fill=(0xD8, 0x9A, 0x22))
    d.ellipse([5, 5, 13, 13], fill=GOLD)
    d.ellipse([6, 6, 12, 12], fill=(0xFF, 0xDE, 0x8A))
    d.rectangle([8, 7, 10, 11], fill=(0x8A, 0x60, 0x18))
    d.rectangle([8, 7, 10, 8], fill=(0x5C, 0x3E, 0x0E))
    d.point((6, 6), fill=(0xFF, 0xF8, 0xD8))
    d.point((7, 5), fill=(0xFF, 0xF2, 0xC0))
    d.point((12, 12), fill=(0x9C, 0x6E, 0x1C))
    return image


def build_exp_orb() -> Image.Image:
    """20×20 经验晶柱：外圈护罩 + 三层晶芯 + 顶光（奖励房里的「经验」用它）。"""
    image, d = canvas(20, 20)
    cx, cy = 10, 10
    # 外圈护罩（椭圆，读作能量场）
    d.ellipse([1, 1, 19, 19], outline=(0x2E, 0x7C, 0x96))
    d.ellipse([3, 3, 17, 17], fill=(0x10, 0x26, 0x30))
    # 晶芯三层
    d.polygon([(cx, 2), (cx + 6, cy), (cx, 18), (cx - 6, cy)], fill=(0x2E, 0x7C, 0x96))
    d.polygon([(cx, 4), (cx + 4, cy), (cx, 16), (cx - 4, cy)], fill=(0x64, 0xD9, 0xF2))
    d.polygon([(cx, 6), (cx + 2, cy), (cx, 14), (cx - 2, cy)], fill=(0xD2, 0xF6, 0xFF))
    # 顶光与棱面高光
    d.line([(cx - 3, 7), (cx, 4)], fill=(0xFF, 0xFF, 0xFF))
    d.line([(cx + 3, 13), (cx, 16)], fill=(0x46, 0xB4, 0xD0))
    d.point((cx, 9), fill=(0xFF, 0xFF, 0xFF))
    d.point((cx, 11), fill=(0xFF, 0xFF, 0xFF))
    return image


def build_stat_icon(kind: str) -> Image.Image:
    """20×20 属性图标：等级提升卡片用（每项形状不同，不靠颜色区分）。"""
    image, d = canvas(20, 20)
    cx = cy = 10
    if kind == "damage":
        # 剑：斜向刃 + 护手
        d.line([(5, 15), (15, 5)], fill=(0xD8, 0xE4, 0xF0), width=3)
        d.line([(5, 15), (15, 5)], fill=FIRE, width=1)
        d.line([(4, 11), (9, 16)], fill=GOLD)
        d.point((4, 16), fill=GOLD_DARK)
    elif kind == "attack_speed":
        # 三道速度线 + 箭头
        for y in (6, 10, 14):
            d.line([(3, y), (12, y)], fill=CYAN)
        d.polygon([(12, 5), (17, 10), (12, 15)], fill=CYAN)
    elif kind == "move_speed":
        # 侧视跑鞋（L 形）+ 左侧速度线，避免看起来像一块灰板
        d.polygon([(7, 5), (13, 5), (13, 13), (17, 13), (17, 17),
                   (6, 17), (6, 12)], fill=PLATE_LIGHT)
        d.line([(6, 17), (17, 17)], fill=PLATE_DARK)
        d.line([(7, 5), (13, 5)], fill=WHITE)
        for y in (8, 12):
            d.line([(2, y), (5, y)], fill=CYAN)
    elif kind == "max_health":
        # 心形
        d.ellipse([3, 4, 10, 11], fill=FIRE)
        d.ellipse([9, 4, 16, 11], fill=FIRE)
        d.polygon([(3, 8), (16, 8), (10, 17)], fill=FIRE)
        d.point((6, 6), fill=(0xFF, 0xD2, 0xC8))
    elif kind == "crit_chance":
        # 准星 + 中心点
        d.ellipse([3, 3, 17, 17], outline=GOLD)
        d.line([(10, 1), (10, 5)], fill=GOLD)
        d.line([(10, 15), (10, 19)], fill=GOLD)
        d.line([(1, 10), (5, 10)], fill=GOLD)
        d.line([(15, 10), (19, 10)], fill=GOLD)
        d.rectangle([9, 9, 11, 11], fill=FIRE)
    elif kind == "crit_damage":
        # 星形爆点
        for i in range(8):
            import math
            angle = math.tau * i / 8
            x = round(cx + math.cos(angle) * 8)
            y = round(cy + math.sin(angle) * 8)
            d.line([(cx, cy), (x, y)], fill=GOLD)
        d.rectangle([9, 9, 11, 11], fill=FIRE)
    elif kind == "dodge_cooldown":
        # 沙漏（闪避冷却）
        d.polygon([(5, 3), (15, 3), (10, 10)], fill=CYAN)
        d.polygon([(5, 17), (15, 17), (10, 10)], fill=CYAN_DARK)
        d.line([(5, 3), (15, 3)], fill=WHITE)
        d.line([(5, 17), (15, 17)], fill=WHITE)
    elif kind == "pickup_range":
        # 磁铁
        d.arc([4, 4, 16, 16], 0, 180, fill=CYAN, width=3)
        d.line([(4, 10), (4, 15)], fill=CYAN)
        d.line([(16, 10), (16, 15)], fill=CYAN)
        d.rectangle([3, 15, 5, 17], fill=WHITE)
        d.rectangle([15, 15, 17, 17], fill=WHITE)
    elif kind == "knockback":
        # 冲击：左侧实心圆 + 向右箭头 + 右侧墙体（表示把敌人推开）
        d.ellipse([2, 6, 10, 14], fill=GOLD)
        d.polygon([(11, 6), (11, 14), (16, 10)], fill=FIRE)
        d.line([(18, 4), (18, 16)], fill=PLATE_LIGHT)
        d.line([(19, 4), (19, 16)], fill=PLATE_DARK)
    elif kind == "element_power":
        # 元素棱镜
        d.polygon([(10, 2), (17, 10), (10, 18), (3, 10)], fill=ARCANE)
        d.polygon([(10, 5), (14, 10), (10, 15), (6, 10)], fill=(0xE8, 0xD8, 0xFF))
        d.point((10, 9), fill=WHITE)
    elif kind == "luck":
        # 四叶草 / 幸运符
        for dx, dy in ((-4, -4), (4, -4), (-4, 4), (4, 4)):
            d.ellipse([cx + dx - 3, cy + dy - 3, cx + dx + 3, cy + dy + 3], fill=GREEN)
        d.rectangle([9, 9, 11, 11], fill=GOLD)
    else:  # heal
        d.rectangle([8, 3, 12, 17], fill=GREEN)
        d.rectangle([3, 8, 17, 12], fill=GREEN)
        d.rectangle([8, 3, 12, 5], fill=(0xD8, 0xFF, 0xE4))
    return image


STAT_ICONS = ("damage", "attack_speed", "move_speed", "max_health", "crit_chance",
              "crit_damage", "dodge_cooldown", "pickup_range", "knockback",
              "element_power", "luck", "heal")


def save(image: Image.Image, name: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    image.save(OUT / name)
    print(f"  {name} {image.size}")


def main() -> None:
    print("生成 §10 功能台贴图 →")
    save(build_forge(), "station_forge.png")
    save(build_merchant(), "station_merchant.png")
    save(build_rest_pod(), "station_rest.png")
    save(build_spring(), "station_spring.png")
    save(build_turret(), "turret_base.png")
    for stat in STAT_ICONS:
        save(build_stat_icon(stat), f"stat_{stat}.png")
    save(build_portal(), "portal_gate.png")
    save(build_coin(), "icon_coin.png")
    save(build_exp_orb(), "icon_exp.png")
    for rarity in ("common", "rare", "legendary"):
        save(build_pedestal(rarity), f"station_pedestal_{rarity}.png")
    print("完成")


if __name__ == "__main__":
    main()
