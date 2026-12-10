"""生成首领**逐招式**蓄力帧（提案 §16.2 的 `boss_{sprite}_windup_{ability}_{frame}`）。

§16.2 之前只做到「每个敌种一套通用 windup/attack 帧」，首领各招式靠程序化预警形状区分，
没有各自的素材。这里按 `BOSS_COMBOS` / `BOSS_FINAL_PHASE_COMBOS` 里真正用到的组合，
给 5 个首领 × 5 种招式各出 4 帧 32×32 的蓄力光晕：

| ability | 招式含义 | 造型 |
| --- | --- | --- |
| burst | 环形弹幕 | 双圈 + 一圈放射点 |
| aimed | 三连点射 | 三支朝上的箭形 |
| homing | 追踪弹 | 一只「眼」+ 尾迹 |
| slam | 地面砸击 | 地面裂纹 + 下压弧 |
| charge | 冲锋 | 三道速度线 + 前指箭头 |

每个首领有自己的主色（熔炉橙 / 潮汐青 / 蜂巢金 / 镜界紫 / 裂界洋红），
帧与帧之间是「外扩 + 亮度」两档呼吸，配合 `_draw_boss_telegraph` 的实心形状一起读。

用法：
    .\\.venv-dev\\Scripts\\python.exe tools\\make_boss_windup_frames.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "sprites"

INK = (0x10, 0x15, 0x22)
WHITE = (0xFF, 0xFF, 0xFF)
SIZE = 32
FRAMES = 4

# 每个首领的主色（与 boss_*.png 的主色一致）
BOSS_COLORS: dict[str, tuple[int, int, int]] = {
    "boss_furnace": (0xE0, 0x7A, 0x2E),
    "boss_tide": (0x46, 0xC8, 0xD2),
    "boss_hive": (0xF0, 0xC0, 0x4A),
    "boss_mirror": (0xB5, 0x8C, 0xFF),
    "boss_final": (0xE0, 0x4A, 0x8A),
}
ABILITIES = ("burst", "aimed", "homing", "slam", "charge")


def canvas() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    return image, ImageDraw.Draw(image)


def outline(image: Image.Image) -> Image.Image:
    """1px 深描边，保证深色地板上也读得出。"""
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


def lighten(color: tuple[int, int, int], amount: int) -> tuple[int, int, int]:
    return tuple(min(255, channel + amount) for channel in color)


def build(color: tuple[int, int, int], ability: str, frame: int) -> Image.Image:
    image, d = canvas()
    mid = SIZE // 2
    progress = frame / (FRAMES - 1)
    bright = lighten(color, 40 if frame % 2 else 0)
    radius = 6 + int(4 * progress)
    if ability == "burst":
        d.ellipse([mid - radius, mid - radius, mid + radius, mid + radius], outline=1, fill=None)
        d.ellipse([mid - radius + 3, mid - radius + 3,
                   mid + radius - 3, mid + radius - 3], fill=bright)
        for step in range(8):
            import math
            angle = math.tau / 8 * step + 0.2 * frame
            px = mid + math.cos(angle) * (radius + 4)
            py = mid + math.sin(angle) * (radius + 4)
            d.rectangle([px - 1, py - 1, px, py], fill=bright)
    elif ability == "aimed":
        # 三支箭 + 一条横梁，整体居中（y 轴下移 8 像素）
        for offset in (-5, 0, 5):
            d.polygon([(mid + offset, 10), (mid + offset + 2, 16), (mid + offset - 1, 16)],
                      fill=bright)
        d.rectangle([mid - 8, 18, mid + 7, 19], fill=color)
    elif ability == "homing":
        d.ellipse([mid - 7, mid - 5, mid + 7, mid + 5], fill=WHITE)
        d.ellipse([mid - 3, mid - 3, mid + 3, mid + 3], fill=color)
        d.rectangle([mid - 1, mid - 1, mid, mid], fill=INK)
        d.line([(mid - 9, mid + 7), (mid + 9, mid + 7)], fill=bright)
    elif ability == "slam":
        d.arc([mid - radius, mid - radius, mid + radius, mid + radius], 200, 340, fill=bright)
        for step in (-1, 1):
            d.line([(mid + step * 3, mid + 4), (mid + step * 8, mid + 10)], fill=color)
        d.line([(mid - 10, mid + 12), (mid + 10, mid + 12)], fill=bright)
    else:  # charge
        for offset in (-6, -2, 2):
            d.line([(mid + offset, 12), (mid + offset, 24)], fill=bright)
        d.polygon([(mid, 8), (mid + 6, 14), (mid - 6, 14)], fill=bright)
    return outline(image)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    total = 0
    for sprite, color in BOSS_COLORS.items():
        for ability in ABILITIES:
            for frame in range(FRAMES):
                build(color, ability, frame).save(
                    OUT / f"{sprite}_windup_{ability}_{frame}.png")
                total += 1
            print(f"  {sprite}_windup_{ability}_0..{FRAMES - 1}.png")
    print(f"生成 {total} 张首领逐招式蓄力帧"
          f"（{len(BOSS_COLORS)} 首领 × {len(ABILITIES)} 招式 × {FRAMES} 帧）→ {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
