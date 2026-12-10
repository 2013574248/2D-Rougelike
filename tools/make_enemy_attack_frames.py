"""生成**逐招式**的敌人攻击帧（提案 §16.2 的 attack 分帧）。

文档要求每个敌种每个招式各自一套 attack 帧。这里落地成 **按招式族** 的
`enemy_attack_{ability}_{frame}.png`（5 族 × 4 帧 = 20 张 24×24），理由与命中特效同理：

- 攻击帧只闪 0.1–0.2 秒，玩家读到的是「这一下是扇射 / 点射 / 砸地 / 冲锋 / 追踪」，
  不是「哪只怪打出来的」（后者由本体贴图给）；
- 36 敌种 × 5 招式 = 180 套会让素材翻五倍，却对应不上额外可读信息。

| ability | 招式 | 攻击帧造型 |
| --- | --- | --- |
| burst | 环形/扇射 | 八向放射短刺 |
| aimed | 点射/预判 | 三支前指箭 |
| homing | 追踪 | 尾迹 + 眼 |
| slam | 砸地 | 向下压的冲击弧 |
| charge | 冲锋 | 三道速度线 |

用法：
    .\.venv-dev\Scripts\python.exe tools\make_enemy_attack_frames.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "sprites"

INK = (0x10, 0x15, 0x22)
SIZE = 24
FRAMES = 4

ABILITIES: dict[str, tuple[int, int, int]] = {
    "burst": (255, 140, 80),
    "aimed": (255, 220, 110),
    "homing": (200, 130, 255),
    "slam": (255, 70, 120),
    "charge": (255, 210, 80),
}


def canvas() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    return image, ImageDraw.Draw(image)


def outline(image: Image.Image) -> Image.Image:
    pixels = image.load()
    border = []
    for y in range(SIZE):
        for x in range(SIZE):
            if pixels[x, y][3] == 0:
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < SIZE and 0 <= ny < SIZE and pixels[nx, ny][3] == 0:
                    border.append((nx, ny))
    for x, y in border:
        pixels[x, y] = (*INK, 255)
    return image


def build(ability: str, color: tuple[int, int, int], frame: int) -> Image.Image:
    image, d = canvas()
    mid = SIZE // 2
    reach = 5 + frame * 2
    if ability == "burst":
        import math
        for step in range(8):
            angle = math.tau / 8 * step
            px = mid + math.cos(angle) * reach
            py = mid + math.sin(angle) * reach
            d.line([(mid, mid), (px, py)], fill=color)
        d.rectangle([mid - 1, mid - 1, mid, mid], fill=(255, 255, 255))
    elif ability == "aimed":
        for offset in (-4, 0, 4):
            d.line([(mid + offset, mid), (mid + offset, mid - reach)], fill=color)
            d.polygon([(mid + offset, mid - reach - 2), (mid + offset + 2, mid - reach),
                       (mid + offset - 2, mid - reach)], fill=color)
    elif ability == "homing":
        d.ellipse([mid - 4, mid - 4, mid + 4, mid + 4], fill=(255, 255, 255))
        d.ellipse([mid - 2, mid - 2, mid + 2, mid + 2], fill=color)
        d.line([(mid - reach, mid + 6), (mid + reach, mid + 6)], fill=color)
    elif ability == "slam":
        d.arc([mid - reach, mid - reach, mid + reach, mid + reach], 200, 340, fill=color)
        for step in (-1, 1):
            d.line([(mid + step * 2, mid + 3), (mid + step * 6, mid + reach)], fill=color)
    else:  # charge
        for offset in (-4, 0, 4):
            d.line([(mid + offset, mid - reach), (mid + offset, mid + reach)], fill=color)
        d.polygon([(mid, mid - reach - 2), (mid + 3, mid - reach + 1),
                   (mid - 3, mid - reach + 1)], fill=(255, 255, 255))
    return outline(image)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    total = 0
    for ability, color in ABILITIES.items():
        for frame in range(FRAMES):
            build(ability, color, frame).save(OUT / f"enemy_attack_{ability}_{frame}.png")
            total += 1
        print(f"  enemy_attack_{ability}_0..{FRAMES - 1}.png")
    print(f"生成 {total} 张敌人逐招式攻击帧（{len(ABILITIES)} 招式 × {FRAMES} 帧）→ {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
