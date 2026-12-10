"""生成敌方招式弹体的分帧贴图（提案 §16.2 的 `enemy_proj_{art}_{frame}`）。

§16.2 原来只做了「按攻击含义区分轮廓」的程序化图形（line / aimed / homing / area），
弹体本身没有分帧素材，同一招在不同帧里看不出蓄势与尾焰。这里按**攻击族**补齐：

| art | 来源招式 | 造型要点 |
| --- | --- | --- |
| arena | 谜雾/回响债务等杂项弹 | 紫色秘法球，白核呼吸 |
| orb | 首领环形弹幕（burst） | 洋红圆弹，边缘一圈暗描边 |
| bolt | 首领三连点射 / 三连射 | 琥珀短梭，尖端提亮 |
| eye | 首领追踪弹 | 白色眼白 + 深色瞳孔，瞳孔朝飞行方向 |
| fireball | 焰术士火球 | 橙心火球 + 黄焰尾 |
| needle | 远程点射 / 哨机扇射 | 青色细针，尾端留一格虚影 |
| crystal | 玻璃刺猬 / 镜壳蜥蜴碎片 | 淡青水晶，棱面高光 |
| ice_shard | 霜壳蜗牛冰锥 | 冰蓝锥形，锥尖白点 |
| holy | 维修修女修理钉 | 金色小钉 + 十字高光 |
| spore | 空壳寄生体孢刺 | 绿色孢囊 + 两点孢子 |
| flame | 追魂灯灯焰 | 幽蓝火焰，焰心更亮 |

每族 4 帧、8×8 像素，统一 1px 深描边（#101522），保证深色地板上读得出。
运行时若缺图会退回程序化形状（`EnemyProjectile.draw` 的第二分支），不会崩。

用法：
    .\\.venv-dev\\Scripts\\python.exe tools\\make_enemy_projectiles.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "sprites"

INK = (0x10, 0x15, 0x22)
WHITE = (0xF2, 0xF6, 0xFF)
FRAMES = 4
SIZE = 8


def canvas() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    return image, ImageDraw.Draw(image)


def outline(image: Image.Image) -> Image.Image:
    """1px 深描边：所有非透明像素的 4 邻空位填 INK。"""
    pixels = image.load()
    width, height = image.size
    border = []
    for y in range(height):
        for x in range(width):
            if pixels[x, y][3] == 0:
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < width and 0 <= ny < height and pixels[nx, ny][3] == 0:
                    border.append((nx, ny))
    for x, y in border:
        pixels[x, y] = (*INK, 255)
    return image


def build_arena(frame: int) -> Image.Image:
    image, d = canvas()
    radii = (2, 3, 2, 3)
    r = radii[frame]
    d.ellipse([4 - r, 4 - r, 3 + r, 3 + r], fill=(0x6A, 0x4A, 0xA8))
    d.ellipse([3, 3, 4, 4], fill=(0xC8, 0xB4, 0xFF))
    if frame % 2:
        d.point((4, 1), fill=(0xE7, 0xE0, 0xFF))
        d.point((4, 6), fill=(0xE7, 0xE0, 0xFF))
    return outline(image)


def build_orb(frame: int) -> Image.Image:
    image, d = canvas()
    d.ellipse([1, 1, 6, 6], fill=(0xD0, 0x50, 0x9A))
    d.ellipse([2, 2, 5, 5], fill=(0xFF, 0x7A, 0xC0))
    d.rectangle([3, 3, 4, 4], fill=WHITE)
    if frame % 2:
        d.point((0, 3), fill=(0xFF, 0x7A, 0xC0))
        d.point((7, 4), fill=(0xFF, 0x7A, 0xC0))
    return outline(image)


def build_bolt(frame: int) -> Image.Image:
    image, d = canvas()
    tail = 0 if frame % 2 else 1
    d.line([(1 + tail, 4), (6, 3)], fill=(0xE0, 0x9A, 0x30))
    d.line([(1 + tail, 5), (6, 5)], fill=(0xFF, 0xC8, 0x57))
    d.point((6, 3), fill=WHITE)
    d.point((6, 5), fill=(0xFF, 0xE7, 0xB0))
    return outline(image)


def build_eye(frame: int) -> Image.Image:
    image, d = canvas()
    d.ellipse([1, 1, 6, 6], fill=(0xE7, 0xF2, 0xFF))
    pupil = 4 + (1 if frame % 2 else 0)
    d.rectangle([pupil, 3, pupil + 1, 4], fill=(0x24, 0x2A, 0x3C))
    d.point((2, 2), fill=WHITE)
    return outline(image)


def build_fireball(frame: int) -> Image.Image:
    image, d = canvas()
    d.ellipse([2, 1, 7, 6], fill=(0xE0, 0x5A, 0x1E))
    d.ellipse([3, 2, 6, 5], fill=(0xFF, 0x9A, 0x3C))
    d.rectangle([4, 3, 5, 4], fill=(0xFF, 0xE7, 0xB0))
    if frame % 2:
        d.point((0, 5), fill=(0xE0, 0x5A, 0x1E))
        d.point((1, 6), fill=(0xB0, 0x3C, 0x14))
    else:
        d.point((0, 6), fill=(0xE0, 0x5A, 0x1E))
    return outline(image)


def build_needle(frame: int) -> Image.Image:
    image, d = canvas()
    length = 6 if frame % 2 else 5
    d.line([(7 - length, 4), (6, 3)], fill=(0x3C, 0xA8, 0xC0))
    d.point((6, 3), fill=(0xD8, 0xF6, 0xFF))
    d.point((7 - length, 4), fill=(0x7A, 0xD8, 0xE8))
    return outline(image)


def build_crystal(frame: int) -> Image.Image:
    image, d = canvas()
    d.polygon([(6, 1), (7, 4), (4, 7), (2, 4), (4, 2)], fill=(0xB4, 0xE0, 0xFF))
    d.line([(4, 2), (4, 6)], fill=WHITE)
    if frame % 2:
        d.line([(2, 5), (6, 3)], fill=(0x88, 0xC0, 0xE8))
    return outline(image)


def build_ice_shard(frame: int) -> Image.Image:
    image, d = canvas()
    tip = 6 if frame % 2 else 5
    d.polygon([(tip, 1), (6, 4), (3, 7), (2, 4)], fill=(0x74, 0xB4, 0xE8))
    d.line([(tip, 1), (3, 6)], fill=(0xD8, 0xF0, 0xFF))
    d.point((tip - 1, 2), fill=WHITE)
    return outline(image)


def build_holy(frame: int) -> Image.Image:
    image, d = canvas()
    d.line([(2, 6), (5, 3)], fill=(0xC8, 0x9A, 0x30))
    d.line([(3, 6), (6, 3)], fill=(0xFF, 0xC8, 0x57))
    d.point((5, 2), fill=WHITE)
    if frame % 2:
        d.point((1, 4), fill=(0xFF, 0xE7, 0xB0))
        d.point((6, 6), fill=(0xFF, 0xE7, 0xB0))
    return outline(image)


def build_spore(frame: int) -> Image.Image:
    image, d = canvas()
    d.ellipse([1, 2, 6, 6], fill=(0x4E, 0x8A, 0x3C))
    d.ellipse([2, 2, 5, 5], fill=(0x91, 0xE3, 0x6A))
    d.point((3, 3), fill=WHITE)
    if frame % 2:
        d.point((0, 1), fill=(0x91, 0xE3, 0x6A))
        d.point((7, 4), fill=(0x4E, 0x8A, 0x3C))
    return outline(image)


def build_flame(frame: int) -> Image.Image:
    image, d = canvas()
    height = 1 if frame % 2 else 0
    d.polygon([(4, height), (6, 4), (4, 7), (2, 4)], fill=(0x3C, 0x7A, 0xC8))
    d.polygon([(4, 2 + height), (5, 4), (4, 6), (3, 4)], fill=(0x9A, 0xE0, 0xFF))
    d.rectangle([4, 4, 4, 4], fill=WHITE)
    return outline(image)


BUILDERS = {
    "arena": build_arena,
    "orb": build_orb,
    "bolt": build_bolt,
    "eye": build_eye,
    "fireball": build_fireball,
    "needle": build_needle,
    "crystal": build_crystal,
    "ice_shard": build_ice_shard,
    "holy": build_holy,
    "spore": build_spore,
    "flame": build_flame,
}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    total = 0
    for art, builder in BUILDERS.items():
        for index in range(FRAMES):
            builder(index).save(OUT / f"enemy_proj_{art}_{index}.png")
            total += 1
        print(f"  enemy_proj_{art}_0..{FRAMES - 1}.png")
    print(f"生成 {total} 张敌方弹体分帧贴图（{len(BUILDERS)} 族 × {FRAMES} 帧）→ {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
