"""生成召唤物 / 圣物实体贴图（§9 召唤道具映射里还只有色块的那些）。

本作之前只有炮台（turret_base.png）有贴图，其余召唤物 —— 影犬、符文塔、
维修蜘蛛、随从无人机、治愈孢子、诱饵木偶 —— 都是运行时用 pygame 图形画的色块。
这里按提案 §9 的规格把它们做成像素贴图：

| 文件 | 尺寸 | 造型要点 |
| --- | --- | --- |
| summon_hound.png | 22×14 | 低伏四足机械猎犬、尖面甲、后腿弹簧 |
| summon_rune_tower.png | 18×24 | 单柱短塔、顶端方形符文炮眼（紫晶+深钢） |
| summon_repair.png | 14×12 | 八足工具蜘蛛、前足钳、背部扳手天线 |
| summon_follower.png | 16×16 | 浮空随从无人机：核心 + 双翼 + 枪口 |
| summon_spore.png | 14×12 | 伞形孢囊，青色孢体在罩内 |
| summon_decoy.png | 16×20 | 布片包住的空壳假靶，中心黄灯 |

统一规范：1px 深描边 #101522、友方青绿外描边、脚下暗色椭圆投影由运行时绘制。

用法：
    .\\.venv-dev\\Scripts\\python.exe tools\\make_summon_sprites.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "sprites"

INK = (0x10, 0x15, 0x22)
STEEL = (0x8A, 0x9A, 0xB0)
STEEL_DARK = (0x4A, 0x56, 0x68)
STEEL_LIGHT = (0xC6, 0xD2, 0xE0)
ALLY = (0x6E, 0xE2, 0xC8)          # 友方青绿
CYAN = (0x46, 0xE6, 0xD2)
GOLD = (0xFF, 0xC8, 0x57)
ARCANE = (0xB5, 0x8C, 0xFF)
ARCANE_DARK = (0x6A, 0x4A, 0xA8)
GREEN = (0x91, 0xE3, 0x6A)
GREEN_DARK = (0x4E, 0x8A, 0x3C)
WHITE = (0xE7, 0xF2, 0xF2)
CLOTH = (0x8A, 0x84, 0x96)
CLOTH_DARK = (0x56, 0x52, 0x62)


def canvas(width: int, height: int) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    return image, ImageDraw.Draw(image)


def outline(image: Image.Image, color=INK) -> Image.Image:
    pixels = image.load()
    width, height = image.size
    border = []
    for y in range(height):
        for x in range(width):
            if pixels[x, y][3] == 0:
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if not (0 <= nx < width and 0 <= ny < height) or pixels[nx, ny][3] == 0:
                    border.append((x, y))
                    break
    for x, y in border:
        pixels[x, y] = (*color, 255)
    return image


def ally_rim(image: Image.Image) -> Image.Image:
    """友方统一：上/左边缘加一道青绿受光边（和敌方红橙明确区分）。"""
    pixels = image.load()
    width, height = image.size
    source = image.copy().load()
    for y in range(height):
        for x in range(width):
            if source[x, y][3] == 0 or source[x, y][:3] == INK:
                continue
            top_open = y == 0 or source[x, y - 1][3] == 0
            left_open = x == 0 or source[x - 1, y][3] == 0
            if top_open or left_open:
                pixels[x, y] = (*ALLY, 255)
    return image


def build_hound() -> Image.Image:
    """影犬：低伏四足机械猎犬（22×14）—— 背线拱起、头前伸下垂、四肢奔跑姿态。"""
    image, d = canvas(22, 14)
    # 尾巴（向后上方扫起，和「低伏猛兽」体态呼应）
    d.line([(6, 7), (4, 5), (1, 4)], fill=STEEL_DARK)
    # 躯干：低伏，背线略拱
    d.polygon([(5, 8), (6, 6), (12, 6), (16, 7), (16, 9), (6, 10)], fill=STEEL_DARK)
    d.line([(6, 6), (12, 6), (16, 7)], fill=STEEL)          # 背脊受光
    d.line([(6, 10), (15, 9)], fill=(0x33, 0x3C, 0x4A))      # 腹线暗部
    # 头：前伸、面甲尖锐、下颚微张
    d.polygon([(15, 6), (19, 6), (21, 8), (21, 9), (16, 9)], fill=STEEL_LIGHT)
    d.polygon([(18, 9), (21, 9), (20, 10)], fill=STEEL_DARK)  # 下颚
    d.point((18, 7), fill=(0xFF, 0x5A, 0x7A))                 # 红眼传感
    d.line([(16, 5), (17, 3)], fill=STEEL)                    # 立耳
    # 四肢：前后交错（奔跑瞬间）
    for a, b in (((7, 9), (5, 12)), ((9, 9), (10, 12)),
                 ((13, 9), (12, 12)), ((15, 8), (17, 12))):
        d.line([a, b], fill=STEEL_DARK)
    d.point((4, 12), fill=INK)
    d.point((18, 12), fill=INK)
    return ally_rim(outline(image))


def build_rune_tower() -> Image.Image:
    """符文塔：18×24 单柱短塔 + 顶端方形符文炮眼。"""
    image, d = canvas(18, 24)
    # 底座
    d.rectangle([3, 19, 14, 22], fill=STEEL_DARK)
    d.rectangle([4, 18, 13, 19], fill=STEEL)
    # 塔柱
    d.rectangle([7, 7, 10, 19], fill=STEEL_DARK)
    d.rectangle([8, 7, 9, 19], fill=STEEL_LIGHT)
    # 顶端符文炮眼
    d.rectangle([4, 2, 13, 8], fill=ARCANE_DARK)
    d.rectangle([5, 3, 12, 7], fill=ARCANE)
    d.rectangle([7, 4, 10, 6], fill=WHITE)
    # 符文环
    for y in (11, 14, 17):
        d.line([(6, y), (11, y)], fill=ARCANE_DARK)
    return ally_rim(outline(image))


def build_repair() -> Image.Image:
    """维修蜘蛛：14×12 八足工具蜘蛛 + 背部扳手天线 + 维修火花。"""
    image, d = canvas(14, 12)
    # 八足（四对，向外张开、末端落地）
    legs = (((5, 7), (2, 5)), ((5, 7), (1, 7)), ((5, 8), (2, 10)), ((6, 9), (4, 11)),
            ((9, 7), (12, 5)), ((9, 7), (13, 7)), ((9, 8), (12, 10)), ((8, 9), (10, 11)))
    for start, end in legs:
        d.line([start, end], fill=STEEL_DARK)
    # 身体（两节，前节更亮）
    d.ellipse([4, 5, 10, 10], fill=STEEL_DARK)
    d.ellipse([5, 6, 9, 9], fill=STEEL)
    d.line([(6, 6), (8, 6)], fill=STEEL_LIGHT)
    # 背部扳手天线（金色，读作「维修工具」）
    d.line([(7, 5), (7, 2)], fill=GOLD)
    d.rectangle([6, 0, 8, 2], fill=GOLD)
    # 维修火花
    d.point((7, 8), fill=CYAN)
    return ally_rim(outline(image))


def build_follower() -> Image.Image:
    """随从无人机：16×16 悬浮核心 + 双鳍 + 底部枪口。"""
    image, d = canvas(16, 16)
    # 双鳍（斜向下的掠翼）
    d.polygon([(5, 6), (1, 3), (1, 4), (4, 8)], fill=STEEL)
    d.polygon([(11, 6), (15, 3), (15, 4), (12, 8)], fill=STEEL)
    # 机体
    d.ellipse([4, 5, 12, 12], fill=STEEL_DARK)
    d.ellipse([5, 6, 11, 11], fill=STEEL)
    d.ellipse([6, 7, 10, 10], fill=CYAN)
    d.point((8, 8), fill=WHITE)
    # 底部枪口
    d.rectangle([7, 12, 9, 14], fill=STEEL_DARK)
    d.point((8, 14), fill=GOLD)
    return ally_rim(outline(image))


def build_spore() -> Image.Image:
    """治愈孢子：14×12 伞形孢囊 —— 伞盖 + 伞柄 + 漂浮孢子。"""
    image, d = canvas(14, 12)
    # 伞盖
    d.ellipse([1, 1, 12, 8], fill=GREEN_DARK)
    d.ellipse([2, 2, 11, 7], fill=GREEN)
    d.line([(3, 3), (10, 3)], fill=(0xC8, 0xF5, 0xA8))       # 盖顶受光
    d.line([(1, 7), (12, 7)], fill=(0x3E, 0x6E, 0x30))       # 伞缘暗线
    # 伞柄
    d.rectangle([6, 7, 8, 10], fill=GREEN_DARK)
    # 漂浮孢子（治愈信号的视觉暗示）
    d.point((3, 9), fill=(0xD8, 0xFF, 0xE4))
    d.point((11, 9), fill=(0xD8, 0xFF, 0xE4))
    d.point((2, 11), fill=(0xD8, 0xFF, 0xE4))
    return ally_rim(outline(image))


def build_decoy() -> Image.Image:
    """诱饵木偶：16×20 草人骨架 + 布片包壳，中心黄灯（诱敌信号）。"""
    image, d = canvas(16, 20)
    # 布片躯干
    d.polygon([(3, 7), (13, 6), (13, 15), (8, 17), (2, 15)], fill=CLOTH)
    d.polygon([(3, 7), (13, 6), (13, 9), (3, 10)], fill=CLOTH_DARK)
    for y in (12, 14):
        d.line([(4, y), (11, y)], fill=CLOTH_DARK)           # 缝线
    # 草人骨架露出的部分（木杆 + 双臂）
    d.line([(8, 16), (8, 19)], fill=(0x6B, 0x4E, 0x33))
    d.line([(1, 8), (3, 8)], fill=(0x6B, 0x4E, 0x33))
    d.line([(13, 7), (15, 7)], fill=(0x6B, 0x4E, 0x33))
    d.line([(8, 4), (8, 7)], fill=(0x6B, 0x4E, 0x33))
    # 中心黄灯（吸引火力的信号源）
    d.ellipse([5, 9, 11, 15], outline=INK)
    d.ellipse([6, 10, 10, 14], fill=(0xF2, 0xE0, 0x9A))
    d.point((7, 11), fill=WHITE)
    return ally_rim(outline(image))


def build_bee() -> Image.Image:
    """追火蜂：12×10 六角腹舱 + 短透明翼 + 前置针炮（炉金 + 青钢）。"""
    image, d = canvas(12, 10)
    # 双翼（亮青，尖端加宽 1px，缩到 12px 也看得见）
    d.line([(4, 3), (1, 1)], fill=CYAN)
    d.point((1, 2), fill=CYAN)
    d.line([(8, 3), (11, 1)], fill=CYAN)
    d.point((11, 2), fill=CYAN)
    # 六角腹舱
    d.polygon([(4, 2), (8, 2), (10, 5), (8, 8), (4, 8), (2, 5)], fill=GOLD)
    d.line([(4, 3), (8, 3)], fill=(0xFF, 0xE6, 0xA8))
    d.line([(3, 4), (9, 4)], fill=(0xFF, 0xE6, 0xA8))
    # 腹舱横纹
    d.line([(4, 6), (8, 6)], fill=(0xC9, 0x93, 0x30))
    d.line([(4, 7), (8, 7)], fill=(0xC9, 0x93, 0x30))
    # 前置针炮（朝右）+ 尾部毒针
    d.line([(9, 5), (11, 5)], fill=STEEL_DARK)
    d.point((11, 4), fill=STEEL_LIGHT)
    d.point((1, 6), fill=STEEL_DARK)
    # 单眼
    d.point((5, 5), fill=(0xFF, 0x5A, 0x7A))
    return ally_rim(outline(image))


def build_drone() -> Image.Image:
    """采集无人机：14×10 扁平双翼磁吸器，腹面吸嘴（金色）。"""
    image, d = canvas(14, 10)
    # 双旋翼横梁
    d.line([(1, 2), (12, 2)], fill=STEEL)
    d.point((1, 1), fill=STEEL_LIGHT)
    d.point((12, 1), fill=STEEL_LIGHT)
    # 机身
    d.rectangle([4, 3, 9, 7], fill=STEEL_DARK)
    d.rectangle([5, 4, 8, 6], fill=STEEL)
    d.point((6, 4), fill=CYAN)
    # 腹面磁吸嘴
    d.rectangle([6, 7, 7, 8], fill=GOLD)
    d.point((6, 9), fill=(0xFF, 0xE6, 0xA8))
    return ally_rim(outline(image))


def build_mine() -> Image.Image:
    """爬行地雷：12×10 四足小雷 + 正面红橙传感器（暗钢 + 警示橙）。"""
    image, d = canvas(12, 10)
    # 四足（交替）
    for a, b in (((3, 6), (2, 9)), ((5, 7), (5, 9)),
                 ((7, 7), (7, 9)), ((9, 6), (10, 9))):
        d.line([a, b], fill=STEEL_DARK)
    # 雷体
    d.ellipse([2, 2, 9, 7], fill=STEEL_DARK)
    d.ellipse([3, 3, 8, 6], fill=STEEL)
    d.line([(3, 4), (8, 4)], fill=STEEL_LIGHT)
    # 正面传感器（红橙）
    d.rectangle([4, 4, 7, 5], fill=(0xE0, 0x5A, 0x36))
    d.point((5, 4), fill=(0xFF, 0xD2, 0x57))
    return ally_rim(outline(image))


def build_shield_piece() -> Image.Image:
    """盾卫构件：14×18 六角浮盾片，正面青色槽线（绕玩家公转）。"""
    image, d = canvas(14, 18)
    d.polygon([(7, 1), (12, 4), (12, 12), (7, 15), (2, 12), (2, 4)], fill=STEEL_DARK)
    d.polygon([(7, 3), (10, 5), (10, 11), (7, 13), (4, 11), (4, 5)], fill=STEEL)
    # 正面青色槽线（读作「挡弹面」）
    d.line([(7, 4), (7, 12)], fill=CYAN)
    d.line([(5, 6), (9, 6)], fill=CYAN)
    d.point((7, 8), fill=WHITE)
    return ally_rim(outline(image))


def build_heal_hive() -> Image.Image:
    """治疗蜂箱：20×18 六角蜂箱 + 顶部巢门 + 侧面绿十字。"""
    image, d = canvas(20, 18)
    d.polygon([(10, 1), (17, 5), (17, 12), (10, 16), (3, 12), (3, 5)], fill=STEEL_DARK)
    d.polygon([(10, 3), (15, 6), (15, 11), (10, 14), (5, 11), (5, 6)], fill=GOLD)
    # 巢门
    d.rectangle([8, 4, 11, 6], fill=INK)
    # 侧面绿十字
    d.rectangle([7, 8, 12, 9], fill=GREEN)
    d.rectangle([9, 7, 10, 11], fill=GREEN)
    return ally_rim(outline(image))


def build_supply_crate() -> Image.Image:
    """空投箱：18×16 带降落翼的方箱，顶部黄黑警告格。"""
    image, d = canvas(18, 16)
    # 降落翼
    d.line([(2, 2), (15, 2)], fill=STEEL_LIGHT)
    d.line([(4, 2), (2, 0)], fill=STEEL)
    d.line([(13, 2), (15, 0)], fill=STEEL)
    # 箱体
    d.rectangle([3, 4, 14, 14], fill=STEEL_DARK)
    d.rectangle([4, 5, 13, 13], fill=(0x8A, 0x6E, 0x46))
    # 黄黑警告格
    for x in range(4, 13, 3):
        d.rectangle([x, 5, x + 1, 6], fill=GOLD)
        d.rectangle([x + 1, 5, x + 2, 6], fill=INK)
    # 中缝
    d.line([(9, 7), (9, 13)], fill=STEEL_DARK)
    return ally_rim(outline(image))


def build_tracked_turret() -> Image.Image:
    """移动炮台底盘：22×16 履带底盘 + 顶置小炮塔（一眼可读为炮台）。"""
    image, d = canvas(22, 16)
    # 履带底盘
    d.rectangle([1, 9, 20, 14], fill=STEEL_DARK)
    for x in range(2, 20, 3):
        d.rectangle([x, 10, x + 1, 12], fill=STEEL)
    # 顶置炮塔
    d.rectangle([7, 4, 15, 9], fill=STEEL)
    d.rectangle([8, 5, 14, 8], fill=STEEL_LIGHT)
    d.line([(15, 6), (20, 6)], fill=STEEL_DARK)      # 炮管
    d.point((20, 6), fill=CYAN)
    d.point((10, 6), fill=(0x46, 0xE6, 0xD2))        # 核心
    return ally_rim(outline(image))


def build_forge_spirit() -> Image.Image:
    """炉边矮灵：16×16 悬浮锻造核 + 三支小机械工具臂（不做人形）。"""
    image, d = canvas(16, 16)
    # 锻造核（多面体）
    d.polygon([(8, 4), (12, 7), (12, 11), (8, 14), (4, 11), (4, 7)], fill=STEEL_DARK)
    d.polygon([(8, 6), (10, 8), (10, 10), (8, 12), (6, 10), (6, 8)], fill=GOLD)
    d.point((8, 9), fill=WHITE)
    # 三支工具臂
    for dx, dy in ((-1, -1), (1, -1), (0, 1)):
        d.line([(8 + dx * 4, 9 + dy * 4), (8 + dx * 6, 9 + dy * 6)], fill=STEEL_LIGHT)
        d.point((8 + dx * 6, 9 + dy * 6), fill=GOLD)
    return ally_rim(outline(image))


def build_fault_cannon() -> Image.Image:
    """断层炮架：22×16 双轨重炮，厚炮口与散热翼清晰可见。"""
    image, d = canvas(22, 16)
    # 双轨底座
    d.line([(2, 12), (20, 12)], fill=STEEL_DARK)
    d.line([(2, 14), (20, 14)], fill=STEEL)
    # 主体
    d.rectangle([4, 5, 15, 11], fill=STEEL_DARK)
    d.rectangle([5, 6, 14, 10], fill=STEEL)
    # 长炮管 + 散热翼
    d.line([(15, 8), (21, 8)], fill=STEEL_LIGHT)
    d.point((21, 7), fill=WHITE)
    for y in (4, 10):
        d.line([(6, y), (11, y)], fill=STEEL_LIGHT)
    d.point((9, 8), fill=ARCANE)
    return ally_rim(outline(image))


def build_shield_spore() -> Image.Image:
    """盾菇孢子：16×14 伞形硬壳蘑菇，伞下青色六角孢囊。"""
    image, d = canvas(16, 14)
    d.ellipse([1, 1, 14, 9], fill=STEEL_DARK)
    d.ellipse([2, 2, 13, 8], fill=STEEL)
    d.line([(3, 3), (12, 3)], fill=STEEL_LIGHT)
    # 伞下青色六角孢囊
    d.polygon([(8, 8), (11, 9), (11, 12), (8, 13), (5, 12), (5, 9)], fill=CYAN)
    d.point((8, 10), fill=WHITE)
    return ally_rim(outline(image))


def build_cover_wall() -> Image.Image:
    """掩体投影仪生成的墙段：48×12 六角网格投影墙（半透明感用暗青）。"""
    image, d = canvas(48, 12)
    d.rectangle([0, 2, 47, 9], fill=(0x1B, 0x36, 0x40))
    for x in range(0, 48, 8):
        d.line([(x, 2), (x + 4, 5), (x, 8)], fill=CYAN)
        d.line([(x + 4, 5), (x + 8, 2)], fill=CYAN)
    d.line([(0, 2), (47, 2)], fill=STEEL_LIGHT)
    d.line([(0, 9), (47, 9)], fill=STEEL_LIGHT)
    return outline(image)


def build_shrapnel_crow() -> Image.Image:
    """破片乌鸦：16×12 菱翼机械鸟，灰紫菱翼 + 碎片尖锥喙。"""
    image, d = canvas(16, 12)
    # 机身：细长菱形，头朝右
    d.polygon([(4, 6), (7, 4), (12, 5), (13, 6), (12, 7), (7, 8)], fill=STEEL_DARK)
    d.line([(5, 6), (11, 6)], fill=STEEL)
    # 双菱翼（上下各一片，明显不是蜂的透明短翼）
    d.polygon([(5, 4), (9, 0), (10, 3), (7, 5)], fill=CLOTH)
    d.polygon([(5, 8), (9, 11), (10, 9), (7, 7)], fill=CLOTH_DARK)
    # 头部与碎片尖锥喙
    d.rectangle([11, 5, 12, 7], fill=STEEL_LIGHT)
    d.polygon([(12, 6), (15, 6), (12, 7)], fill=(0xD8, 0xD2, 0xE6))
    d.point((11, 6), fill=CYAN)      # 单眼
    return ally_rim(outline(image))


def build_spore_greenhouse() -> Image.Image:
    """孢子温室：24×20 拱形罩棚，罩内三颗待放的芽点。"""
    image, d = canvas(24, 20)
    # 底座
    d.rectangle([3, 16, 20, 18], fill=STEEL_DARK)
    d.line([(3, 16), (20, 16)], fill=STEEL)
    # 拱形玻璃罩
    d.ellipse([3, 3, 20, 18], fill=(0x2A, 0x4A, 0x38))
    d.arc([3, 3, 20, 18], 182, 358, fill=GREEN)
    for x in range(5, 20, 4):        # 罩棚骨架
        d.line([(x, 5), (x, 16)], fill=GREEN_DARK)
    # 罩内芽点：一大两小，成熟的那颗亮起来
    d.ellipse([9, 10, 13, 15], fill=GREEN)
    d.point((11, 11), fill=WHITE)
    d.ellipse([5, 12, 7, 15], fill=GREEN_DARK)
    d.ellipse([15, 12, 17, 15], fill=GREEN_DARK)
    d.line([(4, 17), (19, 17)], fill=STEEL_LIGHT)
    return ally_rim(outline(image))


def build_mirror_bastion() -> Image.Image:
    """镜面堡垒：28×12 悬空矩形镜框，紫色铆钉与一道镜面斜切。"""
    image, d = canvas(28, 12)
    # 镜框（紫色铆钉边框）
    d.rectangle([0, 1, 27, 9], fill=(0x2C, 0x24, 0x44))
    d.rectangle([1, 2, 26, 8], fill=(0x6A, 0x4A, 0xA8))
    # 镜面：斜向反光条
    for x in range(2, 26, 6):
        d.line([(x, 8), (x + 4, 2)], fill=(0xC8, 0xB4, 0xFF))
    d.line([(1, 5), (26, 5)], fill=(0xE7, 0xE0, 0xFF))
    # 铆钉
    for x in (1, 6, 11, 16, 21, 26):
        d.point((x, 1), fill=ARCANE)
    # 支脚
    d.line([(4, 9), (3, 11)], fill=STEEL_DARK)
    d.line([(23, 9), (24, 11)], fill=STEEL_DARK)
    return ally_rim(outline(image))


def build_twin_tower() -> Image.Image:
    """双生塔基：24×18 一座底座升起两座塔身，两个炮口一高一低。"""
    image, d = canvas(24, 18)
    # 共用底座
    d.rectangle([3, 14, 20, 16], fill=STEEL_DARK)
    d.line([(3, 14), (20, 14)], fill=STEEL)
    # 两座塔身（左高右低，避免与单塔混淆）
    d.rectangle([6, 6, 10, 14], fill=STEEL_DARK)
    d.rectangle([7, 7, 9, 13], fill=STEEL)
    d.rectangle([14, 8, 18, 14], fill=STEEL_DARK)
    d.rectangle([15, 9, 17, 13], fill=STEEL)
    # 两个炮口
    d.line([(9, 8), (13, 7)], fill=STEEL_LIGHT)
    d.point((13, 7), fill=CYAN)
    d.line([(17, 10), (21, 10)], fill=STEEL_LIGHT)
    d.point((21, 10), fill=CYAN)
    # 底座联动的青绿能量线：说明「两座是一套」
    d.line([(10, 12), (14, 12)], fill=ALLY)
    d.point((12, 12), fill=WHITE)
    return ally_rim(outline(image))


BUILDERS = {
    "summon_hound.png": build_hound,
    "summon_rune_tower.png": build_rune_tower,
    "summon_repair.png": build_repair,
    "summon_follower.png": build_follower,
    "summon_spore.png": build_spore,
    "summon_decoy.png": build_decoy,
    "summon_bee.png": build_bee,
    "summon_drone.png": build_drone,
    "summon_mine.png": build_mine,
    "summon_shield_piece.png": build_shield_piece,
    "summon_heal_hive.png": build_heal_hive,
    "summon_supply_crate.png": build_supply_crate,
    "summon_tracked_turret.png": build_tracked_turret,
    "summon_forge_spirit.png": build_forge_spirit,
    "summon_fault_cannon.png": build_fault_cannon,
    "summon_shield_spore.png": build_shield_spore,
    "summon_cover_wall.png": build_cover_wall,
    "summon_shrapnel_crow.png": build_shrapnel_crow,
    "summon_spore_greenhouse.png": build_spore_greenhouse,
    "summon_mirror_bastion.png": build_mirror_bastion,
    "summon_twin_tower.png": build_twin_tower,
}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, builder in BUILDERS.items():
        sprite = builder()
        sprite.save(OUT / name)
        print(f"  {name} {sprite.size}")
    print(f"生成 {len(BUILDERS)} 张召唤物贴图 → {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
