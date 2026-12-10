"""生成主角「炉心孢核」（32x32，按策划案 §14 规格）。

策划案定稿（不得违反）：
- 漂浮的多面晶核，外覆三片不对称机械护瓣，内部有旋转能量瞳
- 底部以短脉冲尾焰/磁浮环表现移动
- **不得出现头、躯干、手脚、人类服饰或人形剪影**
- 主体占画布中心约 18x18 px，护瓣各 7x10 px，护瓣间露出暗色缝隙
- 瞳孔直径 5 px（#FFC857 核心，#FFF1B8 高光），青色 1 px 外轮廓
- 磁浮环宽 22 px、高 5 px，以 2 px 断环表示悬浮
- 识别色：暖金核心 + 青蓝轮廓 + 少量洋红裂隙高光
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from PIL import Image, ImageDraw

from palette import rgba

SIZE = 32


def draw_core(img: Image.Image, cx: float, cy: float, radius: float) -> None:
    """中央多面晶核：八边形，带三级明暗 + 洋红裂隙。"""
    draw = ImageDraw.Draw(img)
    points = []
    for index in range(8):
        angle = math.pi / 8 + index * math.pi / 4
        points.append((cx + math.cos(angle) * radius, cy + math.sin(angle) * radius))
    draw.polygon(points, fill=rgba("night_panel"))
    # 内层：受光面（左上偏移的小八边形）
    inner = []
    for index in range(8):
        angle = math.pi / 8 + index * math.pi / 4
        inner.append((cx - 1.2 + math.cos(angle) * radius * 0.72,
                      cy - 1.2 + math.sin(angle) * radius * 0.72))
    draw.polygon(inner, fill=rgba("steel_line"))
    # 洋红裂隙：一条斜线
    draw.line([(cx - 4, cy + 3), (cx - 1, cy - 1), (cx + 2, cy - 3)],
              fill=rgba("rift_magenta"), width=1)


def draw_petals(img: Image.Image, cx: float, cy: float, spread: float,
                rotation: float = 0.0) -> None:
    """三片不对称机械护瓣，各约 7x10 px，围绕晶核，瓣间露出暗色缝隙。"""
    draw = ImageDraw.Draw(img)
    # 角度刻意不等分（规格要求"不对称"）
    angles = (rotation - 138.0, rotation - 18.0, rotation + 102.0)
    lengths = (10.0, 9.5, 8.0)
    widths = (7.0, 6.5, 6.0)
    for angle_deg, length, width in zip(angles, lengths, widths):
        angle = math.radians(angle_deg)
        # 护瓣是一条从晶核外侧伸出的梯形板
        near_x = cx + math.cos(angle) * (spread - 1.0)
        near_y = cy + math.sin(angle) * (spread - 1.0)
        far_x = cx + math.cos(angle) * (spread + length)
        far_y = cy + math.sin(angle) * (spread + length)
        # 垂直于护瓣方向的偏移，形成板宽
        perp_x = -math.sin(angle) * (width / 2)
        perp_y = math.cos(angle) * (width / 2)
        quad = [(near_x + perp_x, near_y + perp_y),
                (far_x + perp_x * 0.6, far_y + perp_y * 0.6),
                (far_x - perp_x * 0.6, far_y - perp_y * 0.6),
                (near_x - perp_x, near_y - perp_y)]
        draw.polygon(quad, fill=rgba("metal_silver"))
        # 外侧（远离晶核的一半）压暗，做出板厚
        dark_quad = [(near_x + perp_x, near_y + perp_y),
                     (far_x + perp_x * 0.6, far_y + perp_y * 0.6),
                     (far_x, far_y),
                     (near_x, near_y)]
        draw.polygon(dark_quad, fill=rgba("steel_line"))
        # 瓣间暗缝：护瓣根部压一条深空色
        draw.line([(near_x, near_y),
                   (cx + math.cos(angle) * (spread - 2.5),
                    cy + math.sin(angle) * (spread - 2.5))],
                  fill=rgba("deep_space"), width=1)


def draw_pupil(img: Image.Image, cx: float, cy: float) -> None:
    """能量瞳：直径 5 px，炉金核心 + 高光。"""
    draw = ImageDraw.Draw(img)
    draw.ellipse([cx - 2.5, cy - 2.5, cx + 2.5, cy + 2.5], fill=rgba("core_gold"))
    draw.point([(cx - 1, cy - 1)], fill=rgba("highlight"))
    draw.point([(cx - 1, cy - 2)], fill=rgba("highlight"))


def draw_ring(img: Image.Image, cx: float, cy: float) -> None:
    """磁浮环：宽 22 px、高 5 px 的扁椭圆，用 2 px 断口表示悬浮。

    只画 1 px 细线（不是实心块），左右两端各留 2 px 断口。
    """
    draw = ImageDraw.Draw(img)
    half_w = 11.0
    half_h = 2.5
    # 采样椭圆周长，跳过左右两端的断口区
    steps = 96
    for index in range(steps):
        angle = index * 360.0 / steps
        radians = math.radians(angle)
        x = cx + math.cos(radians) * half_w
        y = cy + math.sin(radians) * half_h
        # 断口：靠近 0 度与 180 度（左右端点）各留 2 px
        near_end = min(abs(math.cos(radians)), 1.0)
        if near_end > 0.94:
            continue
        draw.point((round(x), round(y)), fill=rgba("hero_cyan"))


def outline(img: Image.Image) -> Image.Image:
    """青色 1 px 外轮廓（只描外侧，不填内部）。"""
    width, height = img.size
    source = img.load()
    outline_pixels = {}
    for y in range(height):
        for x in range(width):
            if source[x, y][3] != 0:
                continue
            touching = False
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < width and 0 <= ny < height and source[nx, ny][3] > 0:
                    touching = True
                    break
            if touching:
                outline_pixels[(x, y)] = rgba("hero_cyan")
    for (x, y), color in outline_pixels.items():
        source[x, y] = color
    return img


def build(rotation: float = 0.0) -> Image.Image:
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    cx, cy = SIZE / 2, SIZE / 2 - 2      # 略偏上，给磁浮环留位
    draw_petals(img, cx, cy, spread=8.0, rotation=rotation)
    draw_core(img, cx, cy, radius=9.0)   # 主体 18x18
    draw_pupil(img, cx, cy)
    draw_ring(img, cx, cy + 15)
    return outline(img)


def main() -> None:
    out = Path(__file__).resolve().parents[1] / "assets" / "sprites" / "player.png"
    img = build(0.0)
    img.save(out)
    opaque = [p for p in img.getdata() if p[3] > 0]
    print(f"{out.name}: {img.size} colors={len(set(opaque))} opaque={len(opaque)}")


if __name__ == "__main__":
    main()
