"""程序化生成道具图标原型（16x16）。

相比之前用豆包出的版本，这里改成：
- 每个原型用**明确几何形**（圆/方/三角/瓶/钩/链/冠/面具…），小尺寸下更好认
- 统一 3-4 级明暗 + 描边，光照与角色/敌人一致（左上受光）
- 色数控制在 6-10 色，避免小图噪点

输出 assets/sprites/icon_<arch>.png
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image

OUTLINE = (27, 36, 48)
SIZE = 16


def ramp(color: tuple[int, int, int]) -> dict[str, tuple[int, int, int, int]]:
    """由基色派生 4 级明暗。"""
    def scale(f: float) -> tuple[int, int, int, int]:
        r = min(255, round(color[0] * f))
        g = min(255, round(color[1] * f))
        b = min(255, round(color[2] * f))
        return (r, g, b, 255)

    return {"rim": scale(1.35), "light": scale(1.15), "base": scale(1.0), "dark": scale(0.72),
            "deep": scale(0.5), "line": OUTLINE + (255,)}


def blanks() -> Image.Image:
    return Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))


def outline_pass(img: Image.Image) -> Image.Image:
    px = img.load()
    border = {}
    for y in range(SIZE):
        for x in range(SIZE):
            if px[x, y][3] == 0:
                continue
            if any(
                not (0 <= x + dx < SIZE and 0 <= y + dy < SIZE and px[x + dx, y + dy][3])
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
            ):
                border[(x, y)] = OUTLINE + (255,)
    for key, color in border.items():
        px[key] = color
    return img


def shade_pass(img: Image.Image) -> Image.Image:
    """按轮廓横向位置补明暗：左侧亮、右侧暗。"""
    px = img.load()
    for y in range(SIZE):
        xs = [x for x in range(SIZE) if px[x, y][3] > 0]
        if not xs:
            continue
        left, right = min(xs), max(xs)
        width = max(1, right - left)
        for x in range(left, right + 1):
            pixel = px[x, y]
            if pixel[3] == 0 or pixel[:3] == OUTLINE:
                continue
            t = (x - left) / width
            factor = 1.18 if t < 0.25 else (1.0 if t < 0.7 else 0.76)
            r = min(255, round(pixel[0] * factor))
            g = min(255, round(pixel[1] * factor))
            b = min(255, round(pixel[2] * factor))
            px[x, y] = (r, g, b, 255)
    return img


def disc(px, cx: int, cy: int, radius: float, color) -> None:
    for y in range(SIZE):
        for x in range(SIZE):
            if (x - cx) ** 2 + (y - cy) ** 2 <= radius ** 2:
                px[x, y] = color


def box(px, x0: int, y0: int, x1: int, y1: int, color) -> None:
    for y in range(max(0, y0), min(SIZE, y1 + 1)):
        for x in range(max(0, x0), min(SIZE, x1 + 1)):
            px[x, y] = color


def tri(px, cx: int, top: int, bottom: int, half: int, color) -> None:
    height = max(1, bottom - top)
    for y in range(top, bottom + 1):
        w = round(half * (y - top) / height)
        for x in range(cx - w, cx + w + 1):
            if 0 <= x < SIZE and 0 <= y < SIZE:
                px[x, y] = color


def build(arch: str) -> Image.Image:
    img = blanks()
    px = img.load()
    base = {
        "dust": (154, 168, 192), "spike": (138, 106, 74), "bullet": (200, 160, 80),
        "prism": (118, 224, 193), "shard": (168, 200, 224), "coil": (184, 115, 51),
        "compass": (224, 192, 96), "core": (155, 92, 214), "plate": (142, 150, 160),
        "gear": (201, 162, 39), "vial": (110, 202, 133), "lens": (168, 224, 240),
        "hook": (122, 128, 136), "chain": (144, 154, 160), "crown": (240, 208, 96),
        "mask": (232, 220, 192),
    }[arch]
    tone = ramp(base)

    if arch == "dust":
        box(px, 4, 10, 11, 12, tone["base"])
        box(px, 5, 8, 10, 9, tone["light"])
        box(px, 6, 6, 9, 7, tone["rim"])
    elif arch == "spike":
        tri(px, 8, 2, 13, 4, tone["base"])
        tri(px, 4, 6, 13, 2, tone["dark"])
        tri(px, 12, 6, 13, 2, tone["light"])
    elif arch == "bullet":
        box(px, 6, 6, 9, 13, tone["base"])
        tri(px, 8, 1, 6, 3, tone["light"])
        box(px, 6, 12, 9, 13, tone["dark"])
    elif arch == "prism":
        tri(px, 8, 2, 8, 4, tone["light"])
        tri(px, 8, 8, 13, 4, tone["base"])
        tri(px, 8, 9, 13, 2, tone["dark"])
    elif arch == "shard":
        tri(px, 6, 3, 12, 3, tone["light"])
        tri(px, 10, 5, 13, 2, tone["base"])
    elif arch == "coil":
        for i, y in enumerate(range(4, 13, 3)):
            box(px, 4, y, 11, y + 1, tone["base"] if i % 2 else tone["light"])
        box(px, 4, 4, 5, 12, tone["dark"])
    elif arch == "compass":
        disc(px, 8, 8, 6, tone["base"])
        disc(px, 8, 8, 4, tone["light"])
        box(px, 7, 4, 8, 9, tone["dark"])
    elif arch == "core":
        disc(px, 8, 8, 5, tone["base"])
        disc(px, 7, 7, 2, tone["rim"])
    elif arch == "plate":
        box(px, 3, 3, 12, 12, tone["base"])
        box(px, 4, 4, 11, 5, tone["light"])
        box(px, 4, 10, 11, 11, tone["dark"])
    elif arch == "gear":
        disc(px, 8, 8, 5, tone["base"])
        disc(px, 8, 8, 2, (0, 0, 0, 0))
        for x in (7, 8):
            box(px, x, 0, x, 2, tone["light"])
            box(px, x, 13, x, 15, tone["dark"])
        for y in (7, 8):
            box(px, 0, y, 2, y, tone["light"])
            box(px, 13, y, 15, y, tone["dark"])
    elif arch == "vial":
        box(px, 6, 1, 9, 3, tone["dark"])
        box(px, 4, 4, 11, 14, tone["base"])
        box(px, 5, 9, 10, 13, tone["light"])
    elif arch == "lens":
        disc(px, 8, 8, 6, tone["base"])
        disc(px, 8, 8, 4, tone["light"])
        disc(px, 6, 6, 2, tone["rim"])
    elif arch == "hook":
        box(px, 9, 2, 10, 8, tone["base"])
        for x, y in ((8, 9), (7, 10), (6, 11), (7, 12), (8, 12), (9, 11)):
            box(px, x, y, x, y, tone["light"])
    elif arch == "chain":
        disc(px, 6, 5, 3, tone["base"])
        disc(px, 6, 5, 1, (0, 0, 0, 0))
        disc(px, 10, 11, 3, tone["dark"])
        disc(px, 10, 11, 1, (0, 0, 0, 0))
    elif arch == "crown":
        box(px, 3, 10, 12, 13, tone["base"])
        for cx in (4, 8, 12):
            tri(px, cx, 3, 10, 2, tone["light"])
    elif arch == "mask":
        box(px, 3, 4, 12, 12, tone["base"])
        box(px, 5, 7, 6, 8, (0, 0, 0, 0))
        box(px, 9, 7, 10, 8, (0, 0, 0, 0))
    img = shade_pass(img)
    return outline_pass(img)


def main() -> None:
    out = Path(__file__).resolve().parents[1] / "assets" / "sprites"
    arches = ("dust", "spike", "bullet", "prism", "shard", "coil", "compass", "core",
              "plate", "gear", "vial", "lens", "hook", "chain", "crown", "mask")
    for arch in arches:
        img = build(arch)
        img.save(out / f"icon_{arch}.png")
    print("generated", len(arches), "icons")


if __name__ == "__main__":
    main()
