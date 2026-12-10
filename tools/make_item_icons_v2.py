"""按《逐项美术资产清单》§8/§8.1 逐件生成道具图标（16×16）。

清单硬性规则：
- 每件单独绘制，**不允许同底图仅换色**
- 从名称中的实体名词提取唯一剪影（齿轮/瓶/针/面具/罗盘/蜂/塔/票据/契约…）
- 效果触发动作画成**右上角 2–3px 徽记**
- 主色取效果语义色；稀有度另加外框角标，不改主体色
- 主体 10×10，1px 深描边 #101522

做法：把名称拆成「名词 → 剪影函数」，效果 → 语义色 + 徽记形状。
同一件道具的图标与它的触发特效复用同一个识别符号。
"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw

import pixel_art

SIZE = 16
INK = (0x10, 0x15, 0x22)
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
HP_GREEN = (0x65, 0xD9, 0x8B)

# 效果 → (语义色, 徽记形状)
EFFECT_STYLE = {
    "damage": (GOLD, "up"), "attack_speed": (CYAN, "chevron"),
    "move_speed": (CYAN, "wing"), "max_health": (HP_GREEN, "plus"),
    "crit_chance": (GOLD, "star"), "crit_damage": (FIRE, "burst"),
    "heal_on_kill": (HP_GREEN, "plus"), "dodge_cooldown": (CYAN, "ring"),
    "pickup_range": (GOLD, "magnet"), "knockback": (MAGENTA, "arrow"),
    "element_power": (ARCANE, "diamond"), "luck": (GOLD, "star"),
    "pierce": (CYAN, "needle"), "split": (ARCANE, "y"),
    "echo_pulse": (ARCANE, "wave"), "homing": (GOLD, "compass"),
    "ricochet": (GOLD, "zag"), "shield": (CYAN, "shield"),
    "room_turret": (STEEL, "turret"), "kill_burst": (FIRE, "burst"),
    "heal_spore": (HP_GREEN, "plus"), "chain_hit": (BOLT, "zag"),
    "slow_field": (ICE, "ring"), "orbit_shard": (ARCANE, "ring"),
}


def blank() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    return image, ImageDraw.Draw(image)


MIN_INK = 68       # 单张图标至少要有这么多不透明像素（24px 显示时才不空）


def thicken_if_sparse(image: Image.Image, color) -> Image.Image:
    """剪影像素太少时按 4 邻域加粗一圈，保证缩到 16px 也认得出。"""
    width, height = image.size
    budget = MIN_INK * (width * height) // (SIZE * SIZE)

    def ink_count(img: Image.Image) -> int:
        return sum(1 for y in range(height) for x in range(width)
                   if img.getpixel((x, y))[3])

    guard = 0
    while ink_count(image) < budget and guard < 5:
        guard += 1
        source = image.copy()
        src = source.load()
        grown = image.copy()
        pixels = grown.load()
        for y in range(height):
            for x in range(width):
                if src[x, y][3]:
                    continue
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < width and 0 <= ny < height and src[nx, ny][3]:
                        pixels[x, y] = (*color, 255)
                        break
        image = grown
    return image


def outline(image: Image.Image) -> Image.Image:
    pixels = image.load()
    border = []
    for y in range(SIZE):
        for x in range(SIZE):
            if pixels[x, y][3] == 0:
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if not (0 <= nx < SIZE and 0 <= ny < SIZE) or pixels[nx, ny][3] == 0:
                    border.append((x, y))
                    break
    for x, y in border:
        pixels[x, y] = (*INK, 255)
    return image


# ---- 名词剪影：每个函数占据中间 10×10 区域 ----
def s_shield(d, c):
    d.polygon([(7, 2), (12, 4), (12, 8), (7, 12), (2, 8), (2, 4)], fill=c)
    d.line([(7, 5), (7, 9)], fill=WHITE)


def s_feather(d, c):
    d.line([(3, 12), (11, 3)], fill=c, width=2)
    for y in (5, 7, 9):
        d.line([(7, y + 2), (10, y)], fill=WHITE)


def s_gear(d, c):
    d.ellipse([3, 3, 11, 11], fill=c)
    d.ellipse([6, 6, 8, 8], fill=INK)
    for dx, dy in ((0, -5), (5, 0), (0, 5), (-5, 0)):
        d.point((7 + dx, 7 + dy), fill=c)


def s_target(d, c):
    for r in (5, 3):
        d.ellipse([7 - r, 7 - r, 7 + r, 7 + r], outline=c)
    d.point((7, 7), fill=WHITE)


def s_magnet(d, c):
    d.arc([3, 3, 11, 11], 0, 180, fill=c, width=2)
    d.line([(3, 7), (3, 11)], fill=c)
    d.line([(11, 7), (11, 11)], fill=c)


def s_bottle(d, c):
    d.rectangle([5, 5, 9, 12], fill=c)
    d.rectangle([6, 2, 8, 5], fill=STEEL)
    d.line([(6, 8), (8, 8)], fill=WHITE)


def s_needle(d, c):
    """钉子 / 针：2px 粗杆 + 钉头 + 白尖。

    以前只画一条 1px 斜线（整张图标 11 个像素），在 16px 下基本看不见 ——
    玩家反馈「锈钉在结算界面看不到贴图」就是这里。
    """
    d.line([(4, 11), (10, 5)], fill=c, width=2)          # 杆
    d.line([(5, 12), (11, 6)], fill=STEEL, width=1)      # 高光边
    d.rectangle([9, 2, 12, 4], fill=c)                   # 钉头
    d.point((10, 3), fill=WHITE)
    d.point((3, 12), fill=WHITE)                         # 针尖
    d.point((4, 12), fill=STEEL)


def s_dropper(d, c):
    d.rectangle([6, 2, 8, 6], fill=STEEL)
    d.polygon([(7, 6), (9, 11), (5, 11)], fill=c)


def s_sleeve(d, c):
    d.arc([2, 3, 12, 13], 0, 360, fill=c)
    d.arc([4, 5, 10, 11], 0, 360, fill=INK)


def s_spring(d, c):
    for y in (4, 6, 8, 10):
        d.line([(4, y), (11, y)], fill=c)
    d.rectangle([6, 11, 9, 13], fill=STEEL)


def s_stone(d, c):
    d.polygon([(3, 10), (6, 4), (11, 5), (12, 10)], fill=c)
    d.line([(5, 8), (8, 7)], fill=WHITE)


def s_battery(d, c):
    d.rectangle([4, 4, 10, 12], fill=c)
    d.rectangle([6, 2, 8, 4], fill=STEEL)
    d.line([(5, 10), (9, 10)], fill=WHITE)


def s_pincer(d, c):
    d.arc([3, 3, 9, 11], 270, 90, fill=c, width=2)
    d.arc([7, 3, 13, 11], 90, 270, fill=c, width=2)


def s_crowbar(d, c):
    d.line([(3, 12), (11, 4)], fill=c, width=2)
    d.arc([9, 2, 13, 6], 180, 360, fill=c)


def s_chalk(d, c):
    d.polygon([(4, 11), (7, 3), (11, 5), (8, 12)], fill=c)
    d.line([(6, 9), (9, 7)], fill=WHITE)


def s_flame(d, c):
    d.polygon([(7, 2), (11, 9), (7, 12), (3, 9)], fill=c)
    d.polygon([(7, 6), (9, 9), (7, 11), (5, 9)], fill=WHITE)


def s_scroll(d, c):
    d.rectangle([3, 4, 11, 11], fill=c)
    d.line([(4, 6), (10, 6)], fill=INK)
    d.line([(4, 8), (9, 8)], fill=INK)


def s_coil(d, c):
    for r in (5, 3):
        d.ellipse([7 - r, 7 - r, 7 + r, 7 + r], outline=c)
    d.point((7, 7), fill=WHITE)


def s_prism(d, c):
    d.polygon([(7, 2), (12, 7), (7, 12), (2, 7)], fill=c)
    d.line([(7, 4), (7, 10)], fill=WHITE)


def s_net(d, c):
    for offset in (4, 7, 10):
        d.line([(offset, 3), (offset, 11)], fill=c)
        d.line([(3, offset), (11, offset)], fill=c)


def s_compass(d, c):
    d.ellipse([2, 2, 12, 12], outline=c)
    d.line([(7, 7), (10, 4)], fill=WHITE)
    d.point((7, 7), fill=c)


def s_mask(d, c):
    d.polygon([(3, 5), (11, 5), (9, 11), (5, 11)], fill=c)
    d.point((6, 7), fill=WHITE)
    d.point((9, 7), fill=WHITE)


def s_contract(d, c):
    d.rectangle([4, 2, 11, 13], fill=c)
    for y in (5, 7, 9):
        d.line([(6, y), (9, y)], fill=INK)


def s_bee(d, c):
    d.ellipse([4, 5, 10, 11], fill=c)
    for y in (7, 9):
        d.line([(4, y), (10, y)], fill=INK)
    d.line([(6, 3), (7, 5)], fill=WHITE)


def s_tower(d, c):
    d.rectangle([5, 4, 9, 12], fill=c)
    d.rectangle([3, 10, 11, 13], fill=STEEL)
    d.rectangle([6, 1, 8, 4], fill=c)


def s_dice(d, c):
    d.rectangle([3, 3, 11, 11], fill=c)
    for px, py in ((5, 5), (9, 9), (7, 7)):
        d.point((px, py), fill=INK)


def s_orb(d, c):
    d.ellipse([3, 3, 11, 11], fill=c)
    d.ellipse([5, 5, 9, 9], fill=WHITE)


def s_ticket(d, c):
    d.rectangle([2, 5, 12, 10], fill=c)
    for x in (4, 7, 10):
        d.line([(x, 6), (x, 9)], fill=INK)


def s_crown(d, c):
    """王冠：底座 + 三个尖齿。"""
    d.rectangle([3, 9, 12, 12], fill=c)
    for x in (3, 7, 11):
        d.polygon([(x, 9), (x + 2, 4), (x + 4, 9)], fill=c)
    d.point((7, 11), fill=WHITE)


def s_anchor(d, c):
    """锚：竖杆 + 横梁 + 底部钩弧。"""
    d.line([(7, 3), (7, 12)], fill=c, width=2)
    d.line([(4, 5), (10, 5)], fill=c)
    d.arc([3, 6, 12, 14], 0, 180, fill=c, width=2)
    d.point((7, 2), fill=WHITE)


def s_heart(d, c):
    """心形：两瓣 + 尖底。"""
    d.ellipse([3, 3, 8, 8], fill=c)
    d.ellipse([7, 3, 12, 8], fill=c)
    d.polygon([(3, 6), (12, 6), (7, 13)], fill=c)
    d.point((5, 5), fill=WHITE)


def s_ash(d, c):
    """灰烬 / 尘：一堆散点 + 底部薄层。"""
    d.ellipse([3, 10, 12, 13], fill=c)
    for x, y in ((4, 8), (7, 6), (9, 9), (11, 7), (6, 10)):
        d.point((x, y), fill=c)
    d.point((7, 5), fill=WHITE)


def s_cloth(d, c):
    """布片 / 裹带：折角布。"""
    d.polygon([(3, 4), (12, 3), (10, 9), (6, 13), (3, 10)], fill=c)
    d.line([(5, 6), (10, 6)], fill=WHITE)


def s_pouch(d, c):
    """囊袋：圆肚 + 收口。"""
    d.ellipse([3, 5, 12, 13], fill=c)
    d.line([(5, 5), (10, 5)], fill=STEEL)
    d.line([(6, 3), (9, 3)], fill=STEEL)
    d.point((7, 9), fill=WHITE)


def s_seal(d, c):
    """印章：方印 + 底部印痕。"""
    d.rectangle([4, 2, 11, 8], fill=c)
    d.rectangle([6, 9, 9, 12], fill=STEEL)
    d.line([(4, 13), (11, 13)], fill=c)


def s_chain(d, c):
    """链 / 绳：三个环相连。"""
    for x in (2, 6, 10):
        d.ellipse([x, 5, x + 5, 11], outline=c)
    d.point((4, 7), fill=WHITE)


def s_sieve(d, c):
    """筛 / 网兜：碗形 + 孔。"""
    d.arc([2, 3, 13, 14], 0, 180, fill=c, width=2)
    d.line([(2, 7), (13, 7)], fill=c)
    for x in (4, 7, 10):
        d.point((x, 9), fill=STEEL)


def s_doll(d, c):
    """木偶：头 + 方身 + 两只手。"""
    d.ellipse([5, 2, 10, 7], fill=c)
    d.rectangle([5, 7, 10, 13], fill=c)
    d.line([(2, 9), (5, 9)], fill=c)
    d.line([(10, 9), (13, 9)], fill=c)
    d.point((7, 4), fill=WHITE)


def s_sprout(d, c):
    """芽 / 苗：种壳 + 两片叶。"""
    d.ellipse([5, 8, 10, 13], fill=c)
    d.line([(7, 8), (7, 4)], fill=c)
    d.polygon([(7, 4), (4, 2), (5, 6)], fill=c)
    d.polygon([(7, 4), (11, 2), (9, 6)], fill=c)
    d.point((6, 10), fill=WHITE)


def s_skull(d, c):
    d.ellipse([4, 3, 10, 9], fill=c)
    d.point((6, 6), fill=INK)
    d.point((8, 6), fill=INK)
    d.line([(5, 11), (9, 11)], fill=c)




# ---- 第二轮补的剪影：把「27 件都用球、26 件都用菱形」的撞车拆开 ----
def s_blade(d, c):
    """刃 / 锋：斜置宽刃 + 血槽 + 护手。"""
    d.polygon([(4, 12), (10, 3), (12, 5), (6, 14)], fill=c)
    d.line([(6, 11), (11, 5)], fill=STEEL)
    d.line([(5, 13), (7, 11)], fill=GOLD)


def s_fang(d, c):
    """獠牙 / 利齿：上宽下尖的弯牙 + 牙根。"""
    d.polygon([(4, 4), (9, 3), (7, 13)], fill=c)
    d.polygon([(9, 4), (12, 5), (10, 12)], fill=STEEL)
    d.line([(4, 4), (9, 3)], fill=WHITE)


def s_piston(d, c):
    """活塞 / 气缸：圆柱缸体 + 伸出活塞杆 + 两道环。"""
    d.rectangle([4, 6, 10, 12], fill=STEEL)
    d.rectangle([6, 2, 8, 6], fill=c)
    d.line([(4, 8), (10, 8)], fill=c)
    d.line([(4, 11), (10, 11)], fill=INK)


def s_board(d, c):
    """板 / 片 / 壳：带缺角的硬质板件 + 四枚铆钉。"""
    d.polygon([(3, 5), (10, 3), (13, 7), (11, 12), (4, 12)], fill=c)
    for x, y in ((5, 6), (9, 6), (6, 10), (10, 10)):
        d.point((x, y), fill=STEEL)


def s_lens(d, c):
    """透镜 / 镜片：厚边圆镜 + 中心亮核 + 反光弧。"""
    d.ellipse([2, 3, 12, 13], fill=STEEL)
    d.ellipse([4, 5, 10, 11], fill=c)
    d.ellipse([6, 7, 8, 9], fill=WHITE)
    d.line([(4, 6), (6, 4)], fill=WHITE)


def s_wire(d, c):
    """线 / 丝 / 引信：两段折线 + 末端火点。"""
    d.line([(3, 12), (7, 8)], fill=c, width=1)
    d.line([(7, 8), (10, 11)], fill=c, width=1)
    d.line([(10, 11), (12, 4)], fill=STEEL, width=1)
    d.point((12, 3), fill=FIRE)


def s_coin(d, c):
    """币 / 筹码：厚边圆币 + 中间纹样。"""
    d.ellipse([3, 3, 12, 12], fill=c)
    d.ellipse([4, 4, 11, 11], outline=STEEL)
    d.line([(7, 6), (7, 9)], fill=STEEL)
    d.line([(6, 7), (8, 7)], fill=STEEL)
    d.point((5, 5), fill=WHITE)


def s_crystal(d, c):
    """结晶 / 粉尘 / 碎片：主晶柱 + 两枚碎晶。"""
    d.polygon([(6, 3), (10, 6), (8, 13), (4, 9)], fill=c)
    d.polygon([(10, 8), (13, 10), (11, 13)], fill=STEEL)
    d.point((7, 6), fill=WHITE)
    d.point((11, 4), fill=c)


# 名词关键词 → 剪影（按顺序匹配，越具体越靠前）
NOUN_RULES: list[tuple[tuple[str, ...], object]] = [
    (("护片", "盾", "甲片", "护甲"), s_shield),
    (("羽", "绑带", "翼"), s_feather),
    (("齿轮", "齿"), s_gear),
    (("靶", "靶心"), s_target),
    (("磁石", "磁铁", "磁轨", "磁"), s_magnet),
    (("瓶", "药剂", "蒸馏", "液"), s_bottle),
    (("针", "钉", "刺"), s_needle),
    (("滴管", "吸管"), s_dropper),
    (("套", "环", "线圈", "圈"), s_coil),
    (("弹簧", "弹匣", "弹头", "弹"), s_spring),
    (("石", "矿", "晶石"), s_stone),
    (("电池", "电容"), s_battery),
    (("钳", "夹"), s_pincer),
    (("撬", "棒", "杆", "杖"), s_crowbar),
    (("粉笔", "符", "刻"), s_chalk),
    (("火", "焰", "余烬", "火花", "帽"), s_flame),
    (("地图", "卷", "纸", "册"), s_scroll),
    (("刃", "锋", "刀"), s_blade),
    (("獠牙", "牙", "尖齿"), s_fang),
    (("活塞", "气缸", "缸"), s_piston),
    (("板", "片", "壳", "瓦"), s_board),
    (("透镜", "镜片"), s_lens),
    (("引信", "丝", "弦", "线"), s_wire),
    (("币", "筹码", "钱"), s_coin),
    (("晶核", "结晶", "晶", "尘", "砂", "碎"), s_crystal),
    (("棱镜", "菱"), s_prism),
    (("网", "网格", "织"), s_net),
    (("罗盘", "指", "导"), s_compass),
    (("面具", "面"), s_mask),
    (("契约", "合约", "票据", "券"), s_contract),
    (("蜂", "巢"), s_bee),
    (("塔", "炮", "哨", "台座"), s_tower),
    (("骰", "赌"), s_dice),
    (("珠", "球", "核"), s_orb),
    (("钩", "撬钩"), s_pincer),
    (("骨", "颅"), s_skull),
    (("冠", "王冠"), s_crown),
    (("锚",), s_anchor),
    (("心",), s_heart),
    (("灰", "尘", "烟", "灰烬"), s_ash),
    (("布", "裹", "毯", "披", "衣"), s_cloth),
    (("袋", "囊", "包", "囊袋"), s_pouch),
    (("印", "章", "封", "签证"), s_seal),
    (("链", "绳", "索", "带"), s_chain),
    (("筛", "滤", "网兜"), s_sieve),
    (("偶", "傀", "假人"), s_doll),
    (("芽", "苗", "种子", "孢"), s_sprout),
]


def _hash(item_id: str, modulo: int) -> int:
    return sum((index + 1) * ord(ch) for index, ch in enumerate(item_id)) % max(1, modulo)


def pick_shape_variants(item_id: str, name: str) -> list:
    """返回候选剪影列表（按 id 哈希轮换选择，同族道具不再共用一个剪影）。"""
    candidates = []
    for keywords, shape in NOUN_RULES:
        if any(word in name for word in keywords) and shape not in candidates:
            candidates.append(shape)
    fallbacks = [s_orb, s_prism, s_bottle, s_gear, s_needle, s_ticket,
                 s_crystal, s_blade, s_pouch, s_charm if "s_charm" in globals() else s_seal]
    for shape in fallbacks:
        if shape not in candidates:
            candidates.append(shape)
    return candidates


def pick_shape_variants_index(item_id: str) -> int:
    return _hash(item_id, 3)


def pick_shape(item_id: str, name: str):
    candidates = pick_shape_variants(item_id, name)
    return candidates[pick_shape_variants_index(item_id) % len(candidates)]


def draw_badge(d, shape: str, color, scale: int = 1) -> None:
    """右上角 2–3px 效果徽记（清单要求的功能符号）。"""
    if scale != 1:
        d = pixel_art.ScaledDraw(d, scale)
    if shape == "up":
        d.line([(12, 4), (12, 1)], fill=color)
        d.point((11, 2), fill=color)
        d.point((13, 2), fill=color)
    elif shape == "chevron":
        d.line([(11, 2), (12, 3)], fill=color)
        d.line([(12, 3), (13, 2)], fill=color)
    elif shape == "wing":
        d.line([(12, 3), (13, 1)], fill=color)
        d.line([(12, 3), (13, 4)], fill=color)
    elif shape == "plus":
        d.line([(11, 2), (13, 2)], fill=color)
        d.line([(12, 1), (12, 3)], fill=color)
    elif shape == "star":
        d.point((12, 1), fill=color)
        d.point((11, 2), fill=color)
        d.point((13, 2), fill=color)
        d.point((12, 3), fill=color)
    elif shape == "burst":
        for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
            d.point((12 + dx, 2 + dy), fill=color)
    elif shape == "ring":
        d.ellipse([10, 0, 14, 4], outline=color)
    elif shape == "magnet":
        d.arc([10, 0, 14, 4], 0, 180, fill=color)
    elif shape == "arrow":
        d.line([(10, 2), (14, 2)], fill=color)
        d.point((13, 1), fill=color)
        d.point((13, 3), fill=color)
    elif shape == "diamond":
        d.polygon([(12, 0), (14, 2), (12, 4), (10, 2)], fill=color)
    elif shape == "needle":
        d.line([(10, 3), (14, 1)], fill=color)
    elif shape == "y":
        d.line([(12, 1), (12, 2)], fill=color)
        d.line([(12, 2), (11, 4)], fill=color)
        d.line([(12, 2), (13, 4)], fill=color)
    elif shape == "wave":
        d.arc([10, 0, 14, 4], 180, 360, fill=color)
        d.arc([11, 1, 13, 3], 180, 360, fill=color)
    elif shape == "compass":
        d.ellipse([10, 0, 14, 4], outline=color)
        d.point((12, 2), fill=color)
    elif shape == "zag":
        d.line([(10, 3), (12, 2), (12, 0)], fill=color)
    elif shape == "shield":
        d.polygon([(12, 0), (14, 1), (14, 3), (12, 4), (10, 3), (10, 1)], fill=color)
    elif shape == "turret":
        d.rectangle([11, 2, 13, 4], fill=color)
        d.line([(12, 0), (12, 2)], fill=color)
    else:
        d.point((12, 2), fill=color)


FAMILY_BY_SHAPE = {
    "s_bottle": "glass", "s_dropper": "glass", "s_battery": "glass",
    "s_orb": "gem", "s_prism": "gem", "s_crystal": "gem", "s_lens": "gem",
    "s_stone": "gem", "s_coin": "gem", "s_heart": "gem",
    "s_gear": "mech", "s_piston": "mech", "s_board": "mech", "s_coil": "mech",
    "s_spring": "mech", "s_tower": "mech", "s_sieve": "mech", "s_crowbar": "mech",
    "s_needle": "blade", "s_blade": "blade", "s_fang": "blade", "s_pincer": "blade",
    "s_feather": "blade", "s_anchor": "blade",
    "s_cloth": "soft", "s_pouch": "soft", "s_chain": "soft", "s_net": "soft",
    "s_scroll": "soft", "s_contract": "soft", "s_sleeve": "soft",
    "s_ash": "soft", "s_wire": "soft", "s_ticket": "soft",
    "s_skull": "organic", "s_sprout": "organic", "s_bee": "organic",
    "s_mask": "organic", "s_doll": "organic", "s_crown": "organic",
}


def accent_of(base: tuple[int, int, int]) -> tuple[int, int, int]:
    """副材质色：暖色主体配钢、冷色主体配黄铜，避免整张图只有一种颜色。"""
    warm = base[0] > base[2] + 24
    return GOLD if not warm else STEEL


def decorate(image: Image.Image, family: str, base: tuple[int, int, int],
             seed: int) -> Image.Image:
    """按素材家族叠一层细部：刻线 / 铆钉 / 液面 / 反光 / 针脚。

    这一层是把「一块色块」变成「一件东西」的关键：
    玩家看到的细节其实只是 3–6 个 1px 像素，但足以读出材质。
    """
    width, height = image.size
    tones = pixel_art.ramp(base)
    pixels = image.load()
    opaque = [(x, y) for y in range(height) for x in range(width) if pixels[x, y][3]]
    if not opaque:
        return image
    xs = [point[0] for point in opaque]
    ys = [point[1] for point in opaque]
    left, right = min(xs), max(xs)
    top, bottom = min(ys), max(ys)
    span = max(1, right - left)
    accent = accent_of(base)

    if family == "glass":
        # 液面 + 玻璃反光 + 瓶口钢箍
        level = top + round((bottom - top) * 0.62)
        pixel_art.seam(image, (left + 1, level), (right - 1, level), tones["dark"])
        pixel_art.glint(image, tones["hi"], [(left + 1, top + 2), (left + 1, top + 3)])
        pixel_art.seam(image, (left + 1, top), (right - 1, top), accent)
    elif family == "gem":
        # 内部切面 + 一点星芒高光
        pixel_art.seam(image, (left + 1, top + 2), (right - 1, bottom - 2), tones["dark"])
        pixel_art.glint(image, pixel_art.WHITE,
                        [(left + 2, top + 2), (left + 3, top + 2), (left + 2, top + 3)])
        pixel_art.rivet(image, right - 2, bottom - 2, tones)
    elif family == "mech":
        # 铆钉两枚 + 一道接缝，机械感来自这两样
        pixel_art.rivet(image, left + 2, bottom - 3, tones)
        pixel_art.rivet(image, right - 3, bottom - 3, tones)
        pixel_art.seam(image, (left + 1, top + 1), (right - 1, top + 1), tones["light"])
        pixel_art.glint(image, accent, [(left + 2, top + 1)])
    elif family == "blade":
        # 刃口提亮 + 血槽压暗
        pixel_art.seam(image, (left + 2, bottom - 2), (right - 2, top + 2), tones["hi"])
        pixel_art.seam(image, (left + 3, bottom - 2), (right - 2, top + 3), tones["deep"])
        pixel_art.glint(image, accent,
                        [(left + span // 2, top + span // 2)])
    elif family == "soft":
        # 折痕 + 针脚
        pixel_art.seam(image, (left + 2, top + 2), (left + 2, bottom - 2), tones["dark"])
        pixel_art.seam(image, (left + 2, top + 2), (right - 2, top + 2), tones["light"])
        for step in range(2, max(3, right - 1), 3):
            pixel_art.glint(image, accent, [(step, bottom - 2)])
    else:  # organic
        pixel_art.glint(image, tones["hi"],
                        [(left + 2, top + 2), (right - 3, top + 3)])
        pixel_art.rivet(image, left + span // 2, bottom - 2, tones)

    # 每件物品再补一个确定性微细节：同族的图标也不会长得一模一样
    points = pixel_art.deterministic_points(seed, 3, width, height)
    for index, (x, y) in enumerate(points):
        if pixels[x, y][3] == 0:
            continue
        if index == 0:
            pixel_art.glint(image, tones["hi"], [(x, y)])
        elif index == 1:
            pixel_art.rivet(image, x, y, tones)
        else:
            pixel_art.glint(image, tones["deep"], [(x, y)])
    return image


def draw_icon(item_id: str, definition: dict[str, object], scale: int,
              shape_offset: int = 0) -> Image.Image:
    """生成一张图标：剪影 → 家族细部 → 方向光 → 描边。"""
    image = Image.new("RGBA", (SIZE * scale, SIZE * scale), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    name = str(definition.get("name", item_id))
    effects = definition.get("effects") or {}
    first_effect = next(iter(effects), "damage") if isinstance(effects, dict) else "damage"
    color, badge = EFFECT_STYLE.get(str(first_effect), (STEEL, "up"))
    candidates = pick_shape_variants(item_id, name)
    shape = candidates[(pick_shape_variants_index(item_id) + shape_offset) % len(candidates)]
    shape(pixel_art.ScaledDraw(draw, scale) if scale > 1 else draw, color)
    image = thicken_if_sparse(image, color)
    if scale > 1:
        # 放大版的内缘压暗单独处理（16px 太细，做不了这一层）
        # 放大版才加得下的 1px 细边：主体内缘再压一圈暗色，立刻有厚度
        pixels = image.load()
        width, height = image.size
        edge = []
        for y in range(height):
            for x in range(width):
                if pixels[x, y][3] == 0:
                    continue
                for dx, dy in ((1, 0), (0, 1)):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < width and 0 <= ny < height and pixels[nx, ny][3]:
                        continue
                    edge.append((x, y))
                    break
        tones = pixel_art.ramp(color)
        for x, y in edge:
            pixels[x, y] = (*tones["dark"], 255)
    family = FAMILY_BY_SHAPE.get(shape.__name__, "gem")
    seed = sum(ord(ch) * (index + 3) for index, ch in enumerate(item_id))
    image = decorate(image, family, color, seed)
    # 效果徽记放在右上角（清单要求），放大版按比例补偿
    if badge:
        draw_badge(draw, badge, pixel_art.mix(color, WHITE, 0.5), scale)
    return pixel_art.polish(image, color)


def apply_variant(image: Image.Image, base: tuple[int, int, int],
                  variant: int) -> Image.Image:
    """逐件外观变体：解决「同剪影 + 同配色」的两件道具长得一模一样。

    6 级递进，全部确定性（按道具 id 决定从第几级开始试），
    保证 191 张图标两两不相同 —— 玩家才不会觉得「这货没有贴图」。
    """
    if variant <= 0:
        return image
    step = (variant - 1) % 6 + 1
    tones = pixel_art.ramp(base)
    if step >= 1:
        image = image.transpose(Image.FLIP_LEFT_RIGHT)
    if step >= 2:
        # 换成另一种副材质色（钢 ↔ 黄铜）
        accent = STEEL if pixel_art.mix(base, WHITE, 0) == GOLD else GOLD
        pixels = image.load()
        for y in range(image.height):
            for x in range(image.width):
                if pixels[x, y][3] == 0:
                    continue
                if pixels[x, y][:3] in (GOLD, STEEL):
                    pixels[x, y] = (*accent, 255)
    if step >= 3:
        # 内侧加一道短刻线（方向也换，形成不同的内部结构）
        if (variant // 6) % 2:
            pixel_art.seam(image, (3, image.height - 4), (image.width - 3, 3),
                           tones["deep"])
        else:
            pixel_art.seam(image, (3, 3), (image.width - 4, image.height - 3),
                           tones["deep"])
        pixel_art.seam(image, (2, image.height // 2), (image.width - 3, image.height // 2),
                       tones["dark"])
    if step >= 4:
        # 角落加一枚铆钉标记
        pixel_art.rivet(image, 3, 3, tones)
    if step >= 5:
        # 顶边压一条亮边
        pixel_art.seam(image, (2, 2), (image.width - 3, 2), tones["light"])
    if step >= 6:
        # 整体下移 1px，改变外轮廓
        shifted = Image.new("RGBA", image.size, (0, 0, 0, 0))
        shifted.paste(image, (0, 1))
        image = shifted
    return image


def stamp(image: Image.Image, item_id: str, count: int) -> Image.Image:
    """兜底区分：在剪影内部按 id 哈希点几个亮像素，保证两两不同。

    点在**已有的不透明像素**上（不是随机坐标），否则很可能会落在图形外被跳过。
    """
    if count <= 0:
        return image
    pixels = image.load()
    opaque = [(x, y) for y in range(image.height) for x in range(image.width)
              if pixels[x, y][3] > 0]
    if not opaque:
        return image
    seed = sum((index + 5) * ord(ch) for index, ch in enumerate(item_id))
    tone = (0xE7, 0xF2, 0xF2)
    for step in range(count):
        x, y = opaque[(seed + step * 7) % len(opaque)]
        pixels[x, y] = (*tone, 255)
    return image


def signature(image: Image.Image) -> frozenset:
    """位置敏感签名：判断两张图标是否「看起来一样」。"""
    pixels = image.load()
    return frozenset(
        (x, y, pixels[x, y][0] // 24, pixels[x, y][1] // 24, pixels[x, y][2] // 24)
        for y in range(image.height) for x in range(image.width)
        if pixels[x, y][3] > 60)


def build(item_id: str, definition: dict[str, object],
          variant: int = 0) -> Image.Image:
    """16×16 主图标（背包/台面/提示用）。"""
    image = draw_icon(item_id, definition, 1, shape_offset=variant // 2)
    effects = definition.get("effects") or {}
    first_effect = next(iter(effects), "damage") if isinstance(effects, dict) else "damage"
    color, _badge = EFFECT_STYLE.get(str(first_effect), (STEEL, "up"))
    return apply_variant(image, color, variant % 2 * 3 + (1 if variant % 2 else 0))


def build_large(item_id: str, definition: dict[str, object],
                variant: int = 0) -> Image.Image:
    """32×32 高清图标（结算面板等 2 倍放大的地方用，细节更多）。"""
    image = draw_icon(item_id, definition, 2, shape_offset=variant // 2)
    effects = definition.get("effects") or {}
    first_effect = next(iter(effects), "damage") if isinstance(effects, dict) else "damage"
    color, _badge = EFFECT_STYLE.get(str(first_effect), (STEEL, "up"))
    if variant:
        # 高清版按同一套变体处理（镜像/换色在放大版上同样成立）
        image = apply_variant(image, color, variant % 2 * 3 + (1 if variant % 2 else 0))
    return image


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    items = json.loads((root / "data" / "items.json").read_text(encoding="utf-8"))
    out = root / "assets" / "sprites" / "items"
    out.mkdir(parents=True, exist_ok=True)
    index: dict[str, str] = {}
    seen: list[tuple[frozenset, str]] = []
    variants_used = 0

    def too_similar(sig: frozenset) -> bool:
        """精确重复或 Jaccard ≥ 0.97 都算撞脸（玩家看起来就是同一个图标）。"""
        for other, _name in seen:
            if not other:
                continue
            similarity = len(sig & other) / max(1, len(sig | other))
            if similarity >= 0.90:
                return True
        return False

    for item_id, definition in items.items():
        variant = 0
        image = build(item_id, definition, 0)
        while too_similar(signature(image)) and variant < 30:
            variant += 1
            image = build(item_id, definition, variant)
        stamp_count = 0
        while too_similar(signature(image)) and stamp_count < 12:
            stamp_count += 1
            image = stamp(image, item_id, stamp_count)
        if variant:
            variants_used += 1
        seen.append((signature(image), item_id))
        image.save(out / f"item_{item_id}.png")
        build_large(item_id, definition, variant).save(out / f"item_{item_id}_lg.png")
        index[item_id] = f"item_{item_id}.png"

    sigs = [sig for sig, _name in seen]
    duplicates = sum(1 for i in range(len(sigs)) for j in range(i + 1, len(sigs))
                     if sigs[i] == sigs[j])
    (root / "data" / "item_icon_files.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"生成 {len(items)} 张道具图标 → {out.relative_to(root)}；"
          f"其中 {variants_used} 张为消除撞脸启用了外观变体，重复 {duplicates} 组")


if __name__ == "__main__":
    main()
