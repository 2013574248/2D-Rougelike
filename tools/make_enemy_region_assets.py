"""生成区域敌人变体资产（美术清单 §17）。

三套生态：锈蚀前哨 / 潮汐档案馆 / 折叠温室。按 §17.1 的材质语言，
每个敌种每个区域产出一张**区域叠件**（`enemy_{kind}_{region}_overlay.png`），
运行时叠在本体贴图上 —— 这样剪影还是同一只怪，但看得出它来自哪个生态：

| 区域 | 叠件造型（占主体 20–35%） | 颜色 |
| --- | --- | --- |
| 1 锈蚀前哨 | 方形铆接护板 + 铆钉 + 铜管 + 锈蚀缺口 | 炉橙 / 警示金 / 煤灰 |
| 2 潮汐档案馆 | 曲面玻璃罩弧 + 波纹刻线 + 黄铜阀门环 | 湿润青 / 冰蓝 |
| 3 折叠温室 | 不规则菌冠 + 根须 + 紫色裂隙接缝 | 毒绿 / 裂隙紫 |

同时按 §17.4 的命名交付：
- `enemy_{kind}_{region}_hit.png`：该区域受击碎屑（铁屑火星 / 水滴冰晶 / 孢子裂片）
- `enemy_{region}_proj_{ability}.png`：区域弹体外壳（覆盖在弹体上，不改元素核心色）

用法：
    .\\.venv-dev\\Scripts\\python.exe tools\\make_enemy_region_assets.py
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "sprites"

INK = (0x10, 0x15, 0x22)
SIZE = 16
HIT_SIZE = 12
PROJ_SIZE = 16
ABILITIES = ("burst", "aimed", "homing", "slam", "charge")

REGIONS: dict[int, dict[str, object]] = {
    1: {
        "key": "rust",
        "main": (0xFF, 0x68, 0x47),
        "accent": (0xFF, 0xC8, 0x57),
        "dark": (0x4A, 0x3A, 0x33),
    },
    2: {
        "key": "tide",
        "main": (0x46, 0xE6, 0xD2),
        "accent": (0x76, 0xCF, 0xFF),
        "dark": (0x1E, 0x4E, 0x58),
    },
    3: {
        "key": "grove",
        "main": (0x91, 0xE3, 0x6A),
        "accent": (0xB5, 0x8C, 0xFF),
        "dark": (0x2E, 0x42, 0x28),
    },
}


def canvas(size: int = SIZE) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    return image, ImageDraw.Draw(image)


def outline(image: Image.Image) -> Image.Image:
    width, height = image.size
    pixels = image.load()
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


def build_overlay(region: int, kind_index: int) -> Image.Image:
    """区域叠件：造型随敌种序号轻微变化，避免 36 只怪长得一模一样。"""
    spec = REGIONS[region]
    main = spec["main"]
    accent = spec["accent"]
    dark = spec["dark"]
    image, d = canvas()
    mid = SIZE // 2
    shift = (kind_index % 3) - 1          # -1 / 0 / 1：部件左右错位
    if region == 1:
        # 锈蚀前哨：方形铆接护板 + 铆钉 + 铜管 + 锈蚀缺口
        d.rectangle([2 + shift, 3, 13 + shift, 7], fill=dark)
        d.rectangle([3 + shift, 4, 12 + shift, 6], fill=main)
        for x in (4, 7, 10):
            d.point((x + shift, 5), fill=accent)
        d.line([(3 + shift, 8), (11 + shift, 8)], fill=accent)
        d.point((2 + shift, 3), fill=(0x8A, 0x9A, 0xB0))       # 锈蚀缺口
        d.line([(2 + shift, 9), (4 + shift, 11)], fill=dark)   # 铜管
    elif region == 2:
        # 潮汐档案馆：玻璃罩 + 波纹刻线 + 黄铜阀门环
        d.arc([2 + shift, 2, 13 + shift, 12], 200, 340, fill=main)
        d.arc([4 + shift, 4, 11 + shift, 11], 210, 330, fill=accent)
        for offset in range(0, 9, 3):
            d.point((4 + shift + offset, 9), fill=accent)      # 波纹刻线
        d.ellipse([1 + shift, 9, 5 + shift, 13], outline=accent)  # 阀门环
    else:
        # 折叠温室：菌冠 + 根须 + 紫色裂隙接缝
        d.ellipse([3 + shift, 1, 12 + shift, 7], fill=main)
        d.ellipse([5 + shift, 2, 10 + shift, 6], fill=dark)
        for step in range(3):
            x = 4 + shift + step * 3
            d.line([(x, 7), (x - 1, 12)], fill=main)           # 根须
        d.line([(6 + shift, 4), (9 + shift, 9), (7 + shift, 12)], fill=accent)  # 裂隙
    return outline(image)


def build_hit(region: int) -> Image.Image:
    """区域受击碎屑：铁屑火星 / 水滴冰晶 / 孢子裂片。"""
    spec = REGIONS[region]
    main = spec["main"]
    accent = spec["accent"]
    image, d = canvas(HIT_SIZE)
    mid = HIT_SIZE // 2
    if region == 1:
        for dx, dy in ((2, 2), (-2, 2), (2, -2), (-2, -2), (0, 3)):
            d.rectangle([mid + dx, mid + dy, mid + dx + 1, mid + dy + 1], fill=main)
        d.point((mid, mid - 3), fill=accent)
    elif region == 2:
        d.polygon([(mid, mid - 4), (mid + 2, mid), (mid, mid + 3), (mid - 2, mid)], fill=main)
        d.point((mid + 3, mid + 2), fill=accent)
        d.point((mid - 3, mid - 1), fill=accent)
    else:
        for dx, dy in ((0, 0), (2, 1), (-2, 1), (1, -2)):
            d.point((mid + dx, mid + dy), fill=main)
        d.point((mid - 1, mid + 2), fill=accent)
        d.line([(mid - 3, mid - 2), (mid - 1, mid)], fill=accent)
    return outline(image)


def build_region_projectile(region: int, ability: str) -> Image.Image:
    """区域弹体外壳：保留元素核心不动，只换外层材质（方壳 / 玻璃 / 荚壳）。"""
    spec = REGIONS[region]
    main = spec["main"]
    dark = spec["dark"]
    image, d = canvas(PROJ_SIZE)
    mid = PROJ_SIZE // 2
    if region == 1:
        d.rectangle([mid - 4, mid - 3, mid + 3, mid + 2], fill=dark)
        d.rectangle([mid - 3, mid - 2, mid + 2, mid + 1], fill=main)
        for x in (mid - 2, mid + 1):
            d.point((x, mid - 1), fill=(0xFF, 0xE7, 0xB0))
    elif region == 2:
        d.ellipse([mid - 5, mid - 4, mid + 4, mid + 3], fill=dark)
        d.ellipse([mid - 4, mid - 3, mid + 3, mid + 2], fill=main)
        d.arc([mid - 3, mid - 2, mid + 2, mid + 1], 200, 340, fill=(0xE7, 0xF2, 0xF2))
    else:
        d.polygon([(mid, mid - 5), (mid + 4, mid), (mid, mid + 4), (mid - 4, mid)], fill=dark)
        d.polygon([(mid, mid - 3), (mid + 2, mid), (mid, mid + 2), (mid - 2, mid)], fill=main)
    if ability in ("aimed", "charge"):
        d.line([(mid + 4, mid), (mid + 6, mid)], fill=main)
    elif ability == "slam":
        d.line([(mid, mid + 3), (mid, mid + 5)], fill=main)
    return outline(image)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    data = json.loads((ROOT / "data" / "enemies.json").read_text(encoding="utf-8"))
    kinds = list(data.keys()) if isinstance(data, dict) else list(data)
    total = 0
    for index, kind in enumerate(kinds):
        for region in REGIONS:
            build_overlay(region, index).save(OUT / f"enemy_{kind}_{region}_overlay.png")
            build_hit(region).save(OUT / f"enemy_{kind}_{region}_hit.png")
            total += 2
    for region in REGIONS:
        for ability in ABILITIES:
            build_region_projectile(region, ability).save(
                OUT / f"enemy_{region}_proj_{ability}.png")
            total += 1
    print(f"生成 {total} 张区域敌人资产（{len(kinds)} 敌种 × 3 区域叠件 + 受击，"
          f"另有 {len(REGIONS)} × {len(ABILITIES)} 区域弹体外壳）→ {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
