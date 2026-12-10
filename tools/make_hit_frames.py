"""生成命中特效分帧（提案 §16.2 的命中特效素材）。

文档给的命名是 `enemy_{kind}_hit_{element}_{frame}`。这里落地成 **按元素** 的
`hit_{element}_{frame}.png`（6 种 × 4 帧 = 24 张 16×16），理由写清楚：

- 命中特效在 480×270 的画面里只有十几像素、存在 0.14 秒，
  玩家能读出的是「这是什么元素打中的」，读不出「是谁打中的」；
- 36 敌种 × 6 元素 = 216 张会让贴图数量翻倍，却对应不上任何可读信息；
- 因此元素决定命中特效，敌种身份由本体贴图与弹体族（`enemy_proj_*`）表达。

| element | 造型 |
| --- | --- |
| fire | 橙红十字 + 外扩火星 |
| ice | 冰蓝六角碎冰 |
| lightning | 金黄叉状电弧 |
| poison | 绿色三泡 |
| wet | 青色水滴环 |
| physical | 白灰十字（无元素时的兜底） |

用法：
    .\\.venv-dev\\Scripts\\python.exe tools\\make_hit_frames.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "sprites"

INK = (0x10, 0x15, 0x22)
SIZE = 16
FRAMES = 4

ELEMENTS: dict[str, tuple[int, int, int]] = {
    "fire": (0xFF, 0x9A, 0x3C),
    "ice": (0x9E, 0xE0, 0xFF),
    "lightning": (0xFF, 0xE2, 0x6B),
    "poison": (0x91, 0xE3, 0x6A),
    "wet": (0x46, 0xE6, 0xD2),
    "physical": (0xE7, 0xF2, 0xF2),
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


def build(element: str, color: tuple[int, int, int], frame: int) -> Image.Image:
    image, d = canvas()
    mid = SIZE // 2
    spread = 2 + frame * 2
    if element == "fire":
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            d.line([(mid, mid), (mid + dx * spread, mid + dy * spread)], fill=color)
        d.rectangle([mid - 1, mid - 1, mid, mid], fill=(255, 255, 255))
        if frame >= 2:
            d.point((mid + spread, mid - spread), fill=color)
    elif element == "ice":
        for step in range(6):
            import math
            angle = math.tau / 6 * step
            px = mid + math.cos(angle) * spread
            py = mid + math.sin(angle) * spread
            d.line([(mid, mid), (px, py)], fill=color)
        d.rectangle([mid - 1, mid - 1, mid, mid], fill=(255, 255, 255))
    elif element == "lightning":
        d.line([(mid - spread, mid - 2), (mid - 1, mid), (mid - 2, mid + 1),
                (mid + spread, mid - 1)], fill=color)
        d.line([(mid, mid), (mid + 1, mid + spread)], fill=color)
        d.rectangle([mid - 1, mid - 1, mid, mid], fill=(255, 255, 255))
    elif element == "poison":
        d.ellipse([mid - spread, mid - spread, mid + spread, mid + spread], outline=1)
        for offset in (-3, 0, 3):
            d.point((mid + offset, mid - 1 + (frame % 2)), fill=color)
        d.point((mid, mid + 2), fill=(255, 255, 255))
    elif element == "wet":
        d.ellipse([mid - spread, mid - spread + 1, mid + spread, mid + spread - 1],
                  fill=color)
        d.ellipse([mid - 1, mid, mid, mid + 1], fill=(255, 255, 255))
    else:  # physical
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            d.line([(mid, mid), (mid + dx * spread, mid + dy * spread)], fill=color)
        d.rectangle([mid - 1, mid - 1, mid, mid], fill=(255, 255, 255))
    return outline(image)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    total = 0
    for element, color in ELEMENTS.items():
        for frame in range(FRAMES):
            build(element, color, frame).save(OUT / f"hit_{element}_{frame}.png")
            total += 1
        print(f"  hit_{element}_0..{FRAMES - 1}.png")
    print(f"生成 {total} 张命中特效分帧（{len(ELEMENTS)} 元素 × {FRAMES} 帧）→ {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
