"""按《逐项美术资产清单》§7 为敌人派生多状态动画帧。

清单要求：每个敌人要有 idle / move / windup / attack / hurt / death，
且攻击预警至少用「动作 + 地面符号」两种线索。

做法与主角一致：以现有敌人贴图为底图做像素级变换，不引入新颜色。
    idle    4 帧：轻微上下浮动
    move    4 帧：浮动更大并带前倾位移
    windup  3 帧：身体后仰 + 边缘提亮（蓄力）
    attack  3 帧：向前冲出 + 核心闪亮
    hurt    2 帧：闪白 + 裂纹
    death   6 帧：自下而上碎解
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SPRITES = ROOT / "assets" / "sprites"
OUT = SPRITES / "enemy_anim"

WHITE = (0xE7, 0xF2, 0xF2)
INK = (0x10, 0x15, 0x22)

# 提案 §16.1 的 7 状态模板：idle4 / move6 / windup3–5 / attack3–6 / recovery2–4 / hurt2 / death6
STATES = ("idle", "move", "windup", "attack", "recovery", "hurt", "death")
FRAMES = {"idle": 4, "move": 6, "windup": 4, "attack": 4, "recovery": 3,
          "hurt": 2, "death": 6}


def load(base: Image.Image, size: int) -> Image.Image:
    if base.size != (size, size):
        return base.resize((size, size), Image.NEAREST)
    return base


def shift(image: Image.Image, dx: int, dy: int) -> Image.Image:
    moved = Image.new("RGBA", image.size, (0, 0, 0, 0))
    moved.paste(image, (dx, dy))
    return moved


def scale_height(image: Image.Image, factor: float) -> Image.Image:
    """纵向缩放（后仰/压低用），保持画布尺寸。"""
    width, height = image.size
    new_height = max(1, round(height * factor))
    scaled = image.resize((width, new_height), Image.NEAREST)
    result = Image.new("RGBA", image.size, (0, 0, 0, 0))
    result.paste(scaled, (0, height - new_height))   # 贴地生长
    return result


def brighten(image: Image.Image, amount: float) -> Image.Image:
    """把部分像素替换成冷白，表现蓄力/受击的高亮。"""
    result = image.copy()
    pixels = result.load()
    for y in range(image.height):
        for x in range(image.width):
            if pixels[x, y][3] and ((x * 3 + y) % 7) < round(amount * 7):
                pixels[x, y] = (*WHITE, 255)
    return result


def cracks(image: Image.Image, length: int) -> Image.Image:
    result = image.copy()
    pixels = result.load()
    center_x, center_y = image.width // 2, image.height // 2
    for step in range(length):
        x = center_x - length // 2 + step
        y = center_y + (step % 2)
        if 0 <= x < image.width and 0 <= y < image.height and pixels[x, y][3]:
            pixels[x, y] = (*WHITE, 255)
    return result


def dissolve(image: Image.Image, progress: float) -> Image.Image:
    width, height = image.size
    result = Image.new("RGBA", image.size, (0, 0, 0, 0))
    src = image.load()
    dst = result.load()
    cut = round(progress * height)
    for y in range(height):
        for x in range(width):
            if src[x, y][3] and y < height - cut:
                dst[x, y] = src[x, y]
    fragments = max(0, int(progress * 5))
    for index in range(fragments):
        sx = 2 + index * max(1, width // 6)
        sy = height - 2 - (index % 4)
        if 0 <= sx < width and 0 <= sy < height and src[sx, sy][3]:
            tx = max(0, min(width - 1, sx + (index % 3) - 1))
            ty = max(0, height - cut - 2 - index)
            dst[tx, ty] = src[sx, sy]
    return result


def build_states(base: Image.Image) -> dict[str, list[Image.Image]]:
    frames: dict[str, list[Image.Image]] = {}
    frames["idle"] = [shift(base, 0, dy) for dy in (0, -1, 0, 1)]
    # 移动 6 帧（§16.1 要求 4–6 帧）
    frames["move"] = [shift(base, dx, dy)
                      for dx, dy in ((0, -1), (1, -1), (1, 0), (0, -1),
                                     (-1, 0), (-1, -1))]
    # 蓄力 4 帧：后仰（压扁）+ 逐渐提亮
    frames["windup"] = [brighten(scale_height(base, factor), amount)
                        for factor, amount in ((1.0, 0.05), (0.94, 0.12),
                                               (0.88, 0.20), (0.84, 0.26))]
    # 攻击 4 帧：前冲 + 核心亮
    frames["attack"] = [shift(brighten(base, amount), dx, 0)
                        for dx, amount in ((2, 0.08), (3, 0.16), (4, 0.20), (2, 0.10))]
    # 收招 3 帧（§16.1 要求 2–4 帧）：从攻击姿态回落，亮度递减 ——
    # 这是「可攻击窗口」的视觉提示，不能只靠头顶文字。
    frames["recovery"] = [shift(brighten(base, amount), dx, 0)
                          for dx, amount in ((2, 0.10), (1, 0.05), (0, 0.0))]
    # 受击：闪白 + 裂纹
    frames["hurt"] = [cracks(brighten(base, 0.45), 3),
                      cracks(base, 5)]
    # 死亡：碎解
    frames["death"] = [dissolve(base, (index + 1) / FRAMES["death"])
                       for index in range(FRAMES["death"])]
    return frames


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    count = 0
    kinds = 0
    for path in sorted(SPRITES.glob("enemy_*.png")):
        kind = path.stem.replace("enemy_", "")
        base = Image.open(path).convert("RGBA")
        base = load(base, base.width)
        states = build_states(base)
        for state, images in states.items():
            for index, image in enumerate(images):
                image.save(OUT / f"{kind}_{state}_{index}.png")
                count += 1
        kinds += 1
    print(f"生成 {kinds} 种敌人 × {len(STATES)} 状态，共 {count} 帧 → {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
