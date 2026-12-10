"""按《逐项美术资产清单》§2 重构 33 把武器的 16×16 图标。

清单要求：
- 画布 16×16，主体约 10×12，**45 度斜放**
- 轮廓不可仅换色——每种武器必须有自己的剪影
- 缩小到槽位小图时仍须认出「刃 / 枪口 / 法器核心」之一
- 深色 1px 描边 #101522，色板取清单给定饱和色

每种武器一个绘制函数片段，靠 _ELEMENTS 决定主色，靠形状区分身份。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pixel_art

SIZE = 16
INK = (0x10, 0x15, 0x22)
CYAN = (0x46, 0xE6, 0xD2)
GOLD = (0xFF, 0xC8, 0x57)
FIRE = (0xFF, 0x68, 0x47)
ICE = (0x76, 0xCF, 0xFF)
BOLT = (0xFF, 0xE6, 0x6D)
POISON = (0x91, 0xE3, 0x6A)
ARCANE = (0xB5, 0x8C, 0xFF)
MAGENTA = (0xF4, 0x5B, 0xCE)
STEEL = (0xC5, 0xD0, 0xDC)
WHITE = (0xE7, 0xF2, 0xF2)

ELEMENT_COLOR = {
    "none": STEEL, "fire": FIRE, "ice": ICE, "lightning": BOLT,
    "poison": POISON, "arcane": ARCANE, "wet": ICE, "metal": STEEL,
}


def new_icon() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    return image, ImageDraw.Draw(image)


def outline(image: Image.Image) -> Image.Image:
    """1px 深色描边（清单共通规格）。"""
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


# --- 每把武器的剪影；入参 draw 与主色 ---
def base_body(d, tag: str, color: tuple[int, int, int]) -> None:
    """先画分类主体，保证任何一张缩到槽位小图都能认出刃/枪口/法器核心。

    清单要求主体约 10×12，因此这里用 2-3px 宽的实心条撑起体积，
    再叠加各武器的专属细节。
    """
    if tag == "melee":
        # 斜放刀刃：4px 宽带状刃身 —— 亮刃口 / 主体色 / 暗刀脊三层，
        # 这样 16px 下第一眼就认出是「一把刀」而不是一根斜线。
        d.line([(3, 13), (12, 3)], fill=INK, width=4)
        d.line([(4, 12), (12, 4)], fill=STEEL, width=3)
        d.line([(4, 12), (12, 4)], fill=color, width=2)
        d.line([(5, 11), (12, 5)], fill=WHITE)
        # 护手 + 握柄 + 柄尾配重：三块明确的部件
        d.rectangle([2, 11, 6, 13], fill=GOLD)
        d.rectangle([2, 13, 4, 15], fill=STEEL)
        d.point((3, 15), fill=INK)
    elif tag == "ranged":
        # 枪身：机匣 + 枪管 + 弹匣 + 枪口环，四个部件都留出边界
        d.rectangle([2, 6, 10, 10], fill=STEEL)
        d.rectangle([10, 7, 14, 9], fill=STEEL)
        d.rectangle([12, 7, 14, 8], fill=color)
        d.rectangle([4, 11, 8, 13], fill=INK)      # 弹匣
        d.rectangle([4, 10, 8, 10], fill=GOLD)     # 弹匣卡榫
        d.line([(2, 6), (10, 6)], fill=WHITE)      # 机匣顶面反光
    else:
        # 法器：钢制护环 + 元素核心 + 短柄（环不要画满画布，留白给专属细节）
        d.ellipse([3, 2, 11, 10], fill=STEEL)
        d.ellipse([5, 4, 9, 8], fill=color)
        d.point((6, 5), fill=WHITE)
        d.line([(7, 10), (7, 14)], fill=STEEL, width=2)
        d.rectangle([5, 13, 9, 14], fill=GOLD)


def w_rune_sword(d, c):
    """旧式符文剑：斜置短阔刃 + 中央青色断续符文。"""
    d.polygon([(4, 12), (11, 3), (13, 5), (6, 14)], fill=STEEL)
    for y in (6, 8, 10):
        d.point((9 - (y - 6), y + 1), fill=CYAN)
    d.line([(3, 13), (6, 10)], fill=GOLD)


def w_chain_blade(d, c):
    """链刃：三节链 + 钩形刃。"""
    for i, (x, y) in enumerate(((3, 12), (6, 10), (9, 7))):
        d.rectangle([x - 1, y - 1, x + 1, y + 1], fill=STEEL)
    d.polygon([(11, 4), (14, 3), (13, 6), (10, 7)], fill=c)


def w_shock_hammer(d, c):
    """震荡锤：大锤头内嵌橙色六角芯。"""
    d.rectangle([8, 2, 14, 8], fill=STEEL)
    d.ellipse([10, 4, 12, 6], fill=FIRE)
    d.line([(3, 13), (9, 8)], fill=GOLD)


def w_rail_lance(d, c):
    """轨道长枪：长矛尖端 + 磁轨双翼。"""
    d.line([(2, 14), (12, 3)], fill=STEEL, width=2)
    d.polygon([(12, 3), (15, 1), (13, 5)], fill=GOLD)
    d.line([(6, 8), (9, 11)], fill=CYAN)


def w_mag_knuckle(d, c):
    """磁轨拳刃：方形护拳 + 青色磁铁芯。"""
    d.rectangle([3, 6, 7, 12], fill=STEEL)
    d.rectangle([9, 3, 13, 9], fill=STEEL)
    d.rectangle([5, 8, 6, 10], fill=CYAN)


def w_pulse_scythe(d, c):
    """脉冲战镰：外弯镰刃 + 柄尾能量匣。"""
    d.arc([2, 2, 14, 12], 300, 120, fill=MAGENTA, width=2)
    d.line([(3, 12), (6, 9)], fill=GOLD)
    d.rectangle([2, 12, 4, 14], fill=MAGENTA)


def w_quake_drill(d, c):
    """震地钻锥：锥头前置 + 尾端三片稳定翼。"""
    d.polygon([(13, 3), (15, 5), (7, 13)], fill=STEEL)
    for i in range(3):
        d.line([(8 - i, 11 - i), (6 - i, 13 - i)], fill=GOLD)


def w_prism_shield(d, c):
    """回旋棱盾：六边盾片 + 三角切口。"""
    d.polygon([(8, 2), (13, 5), (13, 10), (8, 13), (3, 10), (3, 5)], fill=STEEL)
    d.polygon([(8, 5), (11, 8), (8, 11)], fill=(0, 0, 0, 0))


def w_frost_twin(d, c):
    """霜轨双刃：两把不对称冰刃交叉。"""
    d.line([(3, 12), (12, 3)], fill=ICE, width=2)
    d.line([(4, 4), (12, 12)], fill=WHITE, width=1)
    d.point((7, 8), fill=WHITE)


def w_ember_chain(d, c):
    """余烬链锤：熔红锤头 + 粗短链。"""
    d.ellipse([8, 2, 14, 8], fill=FIRE)
    for i, (x, y) in enumerate(((3, 11), (5, 9))):
        d.rectangle([x, y, x + 1, y + 1], fill=STEEL)


def w_repeater_crossbow(d, c):
    """连发弩：双臂弩架 + 三根短矢。"""
    d.line([(7, 2), (7, 13)], fill=GOLD, width=1)
    d.line([(3, 4), (7, 7)], fill=STEEL)
    d.line([(11, 4), (7, 7)], fill=STEEL)
    for dy in (0, 3, 6):
        d.line([(8, 6 + dy), (13, 4 + dy)], fill=WHITE)


def w_coil_cannon(d, c):
    """线圈手炮：圆筒枪口 + 两道铜线圈。"""
    d.rectangle([3, 7, 12, 11], fill=STEEL)
    for x in (5, 8):
        d.line([(x, 6), (x, 12)], fill=GOLD)
    d.ellipse([11, 7, 14, 11], fill=FIRE)


def w_rail_needle(d, c):
    """轨道针枪：细长枪管 + 三段磁环。"""
    d.line([(2, 13), (13, 2)], fill=CYAN, width=1)
    for t in (4, 7, 10):
        d.line([(t - 1, 14 - t), (t + 1, 12 - t)], fill=STEEL)


def w_homing_marker(d, c):
    """诱导雷标：四枚针围绕中心电核。"""
    for dx, dy in ((0, -4), (4, 0), (0, 4), (-4, 0)):
        d.line([(8, 8), (8 + dx, 8 + dy)], fill=BOLT)
    d.ellipse([6, 6, 10, 10], fill=BOLT)


def w_quantum_bolt(d, c):
    """量子缝隙弩：双枪口错位。"""
    d.rectangle([2, 5, 8, 7], fill=STEEL)
    d.rectangle([5, 9, 13, 11], fill=STEEL)
    d.point((13, 10), fill=CYAN)
    d.point((8, 6), fill=ARCANE)


def w_reflect_prism(d, c):
    """反射棱镜炮：短炮管前装三棱镜。"""
    d.rectangle([2, 6, 10, 9], fill=STEEL)
    d.polygon([(10, 4), (14, 8), (10, 12)], fill=ARCANE)
    d.point((12, 8), fill=WHITE)


def w_zero_ice_nail(d, c):
    """零点冰钉：冰蓝长钉 + 尾部黑导轨。"""
    d.line([(3, 12), (12, 3)], fill=ICE, width=2)
    d.line([(2, 13), (5, 10)], fill=INK)
    d.point((11, 4), fill=WHITE)


def w_magstorm_sower(d, c):
    """磁暴撒播器：扇形五孔喷口 + 黄线圈。"""
    d.polygon([(3, 8), (11, 3), (11, 13)], fill=STEEL)
    for dy in (-3, -1, 1, 3):
        d.point((12, 8 + dy), fill=BOLT)


def w_rail_grapple(d, c):
    """轨道钩索枪：枪体 + 下垂倒钩线缆。"""
    d.rectangle([3, 3, 10, 6], fill=STEEL)
    d.arc([4, 6, 12, 14], 90, 270, fill=CYAN)
    d.polygon([(11, 12), (13, 14), (10, 14)], fill=CYAN)


def w_phase_nailgun(d, c):
    """相位钉枪：方形枪机 + 紫色相位窗。"""
    d.rectangle([3, 5, 11, 11], fill=STEEL)
    d.rectangle([6, 7, 9, 9], fill=ARCANE)
    d.line([(11, 8), (14, 8)], fill=ARCANE)


def w_flux_sprayer(d, c):
    """熔蚀喷射枪：双喷嘴 + 橙绿分色压力罐。"""
    d.rectangle([2, 8, 7, 12], fill=STEEL)
    d.rectangle([2, 4, 5, 8], fill=FIRE)
    d.rectangle([5, 4, 8, 8], fill=POISON)
    d.line([(8, 9), (14, 7)], fill=FIRE)
    d.line([(8, 11), (14, 11)], fill=POISON)


def w_echo_rangefinder(d, c):
    """回声测距弩：弩身 + 同心测距环。"""
    d.line([(3, 11), (11, 3)], fill=GOLD, width=1)
    for r in (2, 4):
        d.arc([8 - r, 8 - r, 8 + r, 8 + r], 0, 360, fill=CYAN)


def w_ember_staff(d, c):
    """炉火法杖：黑色短杖 + 顶端炉口。"""
    d.line([(4, 13), (10, 5)], fill=STEEL, width=2)
    d.ellipse([9, 2, 14, 7], fill=FIRE)
    d.point((11, 4), fill=GOLD)


def w_frost_codex(d, c):
    """霜纹典籍：悬浮合页书 + 冰蓝晶脊。"""
    d.polygon([(3, 5), (8, 3), (8, 12), (3, 14)], fill=WHITE)
    d.polygon([(8, 3), (13, 5), (13, 14), (8, 12)], fill=STEEL)
    d.line([(8, 3), (8, 12)], fill=ICE)


def w_acid_still(d, c):
    """酸雾蒸馏器：玻璃瓶 + 金属滴管 + 绿液。"""
    d.polygon([(6, 12), (10, 12), (11, 5), (5, 5)], fill=POISON)
    d.line([(5, 5), (11, 5)], fill=STEEL)
    d.line([(8, 2), (8, 5)], fill=STEEL)


def w_arcane_prism(d, c):
    """奥术棱镜：三角紫晶镶在六角框。"""
    d.polygon([(8, 2), (13, 6), (13, 10), (8, 14), (3, 10), (3, 6)], fill=STEEL)
    d.polygon([(8, 5), (11, 8), (8, 11)], fill=ARCANE)
    d.point((8, 7), fill=WHITE)


def w_star_arc(d, c):
    """星弧投射器：弧形支架夹一颗紫星。"""
    d.arc([2, 4, 14, 14], 200, 340, fill=STEEL)
    d.polygon([(8, 2), (10, 6), (6, 6)], fill=ARCANE)
    d.point((8, 5), fill=WHITE)


def w_tide_vial(d, c):
    """潮汐棱瓶：水滴形瓶身 + 透明棱框。"""
    d.ellipse([5, 6, 11, 13], fill=ICE)
    d.polygon([(8, 2), (8, 6), (5, 6)], fill=WHITE)
    d.rectangle([4, 5, 12, 13], outline=STEEL)


def w_arc_dial(d, c):
    """电枢咒盘：扁平圆盘分四象刻度。"""
    d.ellipse([3, 3, 13, 13], fill=STEEL)
    for dx, dy in ((0, -4), (4, 0), (0, 4), (-4, 0)):
        d.line([(8, 8), (8 + dx, 8 + dy)], fill=BOLT)
    d.ellipse([6, 6, 10, 10], fill=BOLT)


def w_corrode_hive(d, c):
    """蚀界蜂巢：六角蜂巢 + 毒液囊。"""
    for cy in (4, 9):
        for cx in (5, 10):
            d.regular_polygon((cx, cy, 3), 6, fill=POISON, outline=INK)
    d.ellipse([6, 6, 10, 10], fill=POISON)


def w_slow_star_seed(d, c):
    """缓释星种：黑紫种荚包住金色星点。"""
    d.ellipse([4, 3, 12, 13], fill=ARCANE)
    d.point((8, 7), fill=GOLD)
    d.line([(8, 8), (8, 11)], fill=INK)


def w_vortex_sigil(d, c):
    """涡流定身符：水滴符纸卷成旋涡。"""
    d.ellipse([3, 3, 13, 13], outline=ICE)
    d.arc([4, 4, 12, 12], 0, 270, fill=ICE)
    d.point((8, 8), fill=WHITE)


def w_delay_thunder_ring(d, c):
    """延迟雷环：双层圆环 + 缺口雷纹。"""
    d.ellipse([2, 2, 14, 14], outline=BOLT)
    d.ellipse([5, 5, 11, 11], outline=BOLT)
    d.line([(8, 3), (7, 8), (10, 8)], fill=WHITE)


DRAWERS = {
    "rune_sword": w_rune_sword, "chain_blade": w_chain_blade,
    "shock_hammer": w_shock_hammer, "rail_lance": w_rail_lance,
    "mag_knuckle": w_mag_knuckle, "pulse_scythe": w_pulse_scythe,
    "quake_drill": w_quake_drill, "prism_shield": w_prism_shield,
    "frost_twin": w_frost_twin, "ember_chain": w_ember_chain,
    "repeater_crossbow": w_repeater_crossbow, "coil_cannon": w_coil_cannon,
    "rail_needle": w_rail_needle, "homing_marker": w_homing_marker,
    "quantum_bolt": w_quantum_bolt, "reflect_prism": w_reflect_prism,
    "zero_ice_nail": w_zero_ice_nail, "magstorm_sower": w_magstorm_sower,
    "rail_grapple": w_rail_grapple, "phase_nailgun": w_phase_nailgun,
    "flux_sprayer": w_flux_sprayer, "echo_rangefinder": w_echo_rangefinder,
    "ember_staff": w_ember_staff, "frost_codex": w_frost_codex,
    "acid_still": w_acid_still, "arcane_prism": w_arcane_prism,
    "star_arc": w_star_arc, "tide_vial": w_tide_vial,
    "arc_dial": w_arc_dial, "corrode_hive": w_corrode_hive,
    "slow_star_seed": w_slow_star_seed, "vortex_sigil": w_vortex_sigil,
    "delay_thunder_ring": w_delay_thunder_ring,
}


def decorate(draw, weapon_id: str, tag: str, color, scale: int) -> None:
    """逐把武器的第二层细节：金属接缝、铭文、能量口、握把织纹。

    第一层剪影只解决「认得出是哪一类」，这一层才让它看起来是**一件做出来的东西**：
    - 近战：刃口高光 + 血槽暗线 + 柄部缠绕
    - 远程：机匣铆钉 + 枪管环 + 弹匣卡榫
    - 法术：核心高光 + 双环刻度 + 引线
    """
    proxy = pixel_art.ScaledDraw(draw, scale) if scale > 1 else draw
    if tag == "melee":
        proxy.point((6, 11), fill=INK)                      # 刃根缺口
        proxy.point((11, 4), fill=WHITE)                    # 刀尖高光
    elif tag == "ranged":
        proxy.point((3, 7), fill=WHITE)                     # 机匣铆钉
        proxy.point((9, 9), fill=INK)
        proxy.line([(11, 6), (11, 6)], fill=GOLD)
    else:
        proxy.point((4, 4), fill=WHITE)                     # 护环受光点
        proxy.point((10, 10), fill=INK)
    # 每把武器再补一个确定性微细节（同类的图标也不会一模一样）
    seed = sum(ord(ch) * (index + 5) for index, ch in enumerate(weapon_id))
    for index, (x, y) in enumerate(pixel_art.deterministic_points(seed, 2, 16, 16)):
        if index == 0:
            proxy.point((x, y), fill=STEEL)
        else:
            proxy.point((x, y), fill=INK)


def build(weapon_id: str, definition: dict[str, object], scale: int = 1) -> Image.Image:
    size = 16 * scale
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    proxy = pixel_art.ScaledDraw(draw, scale) if scale > 1 else draw
    tag = str(definition.get("tag", "ranged"))
    color = ELEMENT_COLOR.get(str(definition.get("element", "none")), STEEL)
    # 先立主体（保证类别可辨），再画该武器的专属细节
    base_body(proxy, tag, color)
    drawer = DRAWERS.get(weapon_id)
    if drawer is not None:
        drawer(proxy, color)
    decorate(draw, weapon_id, tag, color, scale)
    return pixel_art.polish(image, color)


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    weapons = json.loads((root / "data" / "weapons.json").read_text(encoding="utf-8"))
    out = root / "assets" / "sprites"
    missing = [wid for wid in weapons if wid not in DRAWERS]
    for weapon_id, definition in weapons.items():
        build(weapon_id, definition).save(out / f"weapon_{weapon_id}.png")
        # 32×32 高清版：结算面板/奖励台等放大显示的地方用
        build(weapon_id, definition, 2).save(out / f"weapon_{weapon_id}_lg.png")
    print(f"生成 {len(weapons)} 张武器图标（逐项剪影），无专属画法的：{missing or '无'}")


if __name__ == "__main__":
    main()
