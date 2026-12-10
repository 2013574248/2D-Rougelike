"""生成房间场景贴图（按策划案 §14 规格）。

- 普通地板单块 16x16 px，采用 3 个明度接近的蓝灰色；每 4 块最多 1 个装饰像素簇
- 墙/障碍块 16x16，外缘 1 px 钢蓝线、顶部 2 px 冷白高光
- 出口占 16x28 px，青金双层轮廓
- 场景装饰不使用敌方攻击的纯色实心圆形剪影
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))

from palette import rgba, shade

# 地板：三个明度接近的蓝灰（都用深空底派生，保证低对比）
FLOOR_A = shade("deep_space", 1.35)
FLOOR_B = shade("deep_space", 1.55)
FLOOR_C = shade("deep_space", 1.20)


def make_floor() -> Image.Image:
    """16x16 地砖，3 个蓝灰色，外加一个装饰像素簇。"""
    size = 16
    img = Image.new("RGBA", (size, size), FLOOR_A)
    draw = ImageDraw.Draw(img)
    # 砖缝：底/右各 1px 用最暗色
    draw.line([(0, size - 1), (size - 1, size - 1)], fill=FLOOR_C)
    draw.line([(size - 1, 0), (size - 1, size - 1)], fill=FLOOR_C)
    # 受光：左上各 1px 用中间色
    draw.line([(0, 0), (size - 2, 0)], fill=FLOOR_B)
    draw.line([(0, 0), (0, size - 2)], fill=FLOOR_B)
    # 每块最多 1 个小装饰像素簇（2x2 的暗点）
    draw.rectangle([7, 9, 8, 10], fill=FLOOR_C)
    return img


def make_obstacle() -> Image.Image:
    """16x16 障碍：钢蓝 1px 外缘 + 顶部 2px 冷白高光 + 内部两级蓝灰。"""
    size = 16
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    body = shade("steel_line", 0.78)
    draw.rectangle([0, 0, size - 1, size - 1], fill=body)
    # 内部明暗：右下压暗
    draw.rectangle([size // 2, size // 2, size - 2, size - 2], fill=shade("steel_line", 0.6))
    # 外缘 1px 钢蓝线
    draw.rectangle([0, 0, size - 1, size - 1], outline=rgba("steel_line"))
    # 顶部 2px 冷白高光
    draw.line([(1, 0), (size - 2, 0)], fill=rgba("cold_white"))
    draw.line([(1, 1), (size - 2, 1)], fill=shade("cold_white", 0.8))
    return img


def make_exit() -> Image.Image:
    """16x28 出口：青金双层轮廓（内圈炉金、外圈主角青）。"""
    width, height = 16, 28
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # 外层：主角青
    draw.rectangle([0, 0, width - 1, height - 1], outline=rgba("hero_cyan"), width=1)
    # 内层：炉金
    draw.rectangle([1, 1, width - 2, height - 2], outline=rgba("core_gold"), width=1)
    # 内部：纵向能量流（自上而下渐亮）
    for y in range(2, height - 2):
        ratio = y / height
        color = shade("core_gold", 0.35 + ratio * 0.45, 220)
        draw.line([(2, y), (width - 3, y)], fill=color)
    return img


def main() -> None:
    out = Path(__file__).resolve().parents[1] / "assets" / "tiles"
    out.mkdir(parents=True, exist_ok=True)
    make_floor().save(out / "floor.png")
    make_obstacle().save(out / "obstacle.png")
    make_exit().save(out / "exit.png")
    # 附录 H8：三套区域主题地砖与障碍
    for theme_name in AREA_THEMES:
        make_themed_floor(theme_name).save(out / f"floor_{theme_name}.png")
        make_themed_obstacle(theme_name).save(out / f"obstacle_{theme_name}.png")
    for name in ("floor.png", "obstacle.png", "exit.png"):
        path = out / name
        image = Image.open(path).convert("RGBA")
        colors = {p for p in image.getdata() if p[3] > 0}
        print(f"{name}: {image.size} colors={len(colors)}")


# ---- 附录 H8：三套区域主题（地面主色 / 结构色 / 强调色）----
AREA_THEMES = {
    # 区域 1 锈蚀前哨：冷钢 + 氧化铜 + 炉火
    "rust": {"floor": (0x20, 0x2A, 0x38), "struct": (0x69, 0x71, 0x7C),
             "accent": (0xFF, 0x8A, 0x43)},
    # 区域 2 潮汐档案馆：玻璃蓝绿 + 水光
    "tide": {"floor": (0x1B, 0x34, 0x42), "struct": (0x34, 0x7A, 0x83),
             "accent": (0x64, 0xD9, 0xF2)},
    # 区域 3 折叠温室：藤蔓紫 + 毒孢绿
    "greenhouse": {"floor": (0x27, 0x24, 0x3A), "struct": (0x5E, 0x4B, 0x73),
                   "accent": (0x91, 0xE3, 0x6A)},
}


def make_themed_floor(theme_name: str) -> Image.Image:
    """按区域主题生成 16x16 地砖：地面只用 3 种相近明度，强调色只点 1-2 个像素。"""
    theme = AREA_THEMES[theme_name]
    base = theme["floor"]
    size = 16
    img = Image.new("RGBA", (size, size), (*base, 255))
    draw = ImageDraw.Draw(img)
    light = tuple(min(255, int(channel * 1.18)) for channel in base)
    dark = tuple(int(channel * 0.82) for channel in base)
    # 砖缝（暗）
    draw.line([(0, size - 1), (size - 1, size - 1)], fill=(*dark, 255))
    draw.line([(size - 1, 0), (size - 1, size - 1)], fill=(*dark, 255))
    # 受光边（亮）
    draw.line([(0, 0), (size - 2, 0)], fill=(*light, 255))
    draw.line([(0, 0), (0, size - 2)], fill=(*light, 255))
    # 主题签名：结构色铆钉 + 1 个强调色像素（H8 要求装饰预算极低）
    struct = theme["struct"]
    draw.point((5, 5), fill=(*struct, 255))
    draw.point((11, 10), fill=(*struct, 255))
    draw.point((8, 13), fill=(*theme["accent"], 255))
    return img


def make_themed_obstacle(theme_name: str) -> Image.Image:
    """按区域主题生成 16x16 障碍：硬轮廓 + 顶部 1px 高光。"""
    theme = AREA_THEMES[theme_name]
    size = 16
    img = Image.new("RGBA", (size, size), (*theme["struct"], 255))
    draw = ImageDraw.Draw(img)
    dark = tuple(int(channel * 0.55) for channel in theme["struct"])
    light = tuple(min(255, int(channel * 1.28)) for channel in theme["struct"])
    draw.rectangle([0, 0, size - 1, size - 1], outline=(*dark, 255))
    draw.line([(1, 1), (size - 2, 1)], fill=(*light, 255))
    draw.point((3, 12), fill=(*dark, 255))
    draw.point((12, 4), fill=(*dark, 255))
    return img


if __name__ == "__main__":
    main()
