"""按《附录 H3》为主角「炉心孢核」派生动画帧。

帧表（逻辑 480x270，32x32 帧）：
    待机 4 帧 / 每帧 0.16s：整体轻微上下浮动 + 护瓣呼吸
    移动 6 帧 / 每帧 0.08s：浮动幅度加大 + 护瓣前后错开
    闪避 4 帧 / 每帧 0.05s：护瓣向内收拢（收瓣）
    受击 3 帧 / 总长 0.12s：裂纹 + 闪白，不超过 0.16s
    死亡 8 帧 / 总长 0.45s：自下而上碎解成碎片

做法：以 assets/sprites/player.png 为底图做像素级变换，
保持原图的色板与轮廓，不引入新颜色（闪白用已有的冷白 #E7F2F2）。
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "assets" / "sprites" / "player.png"
OUT_DIR = ROOT / "assets" / "sprites" / "player_anim"

COLD_WHITE = (0xE7, 0xF2, 0xF2)
RIFT_MAGENTA = (0xF4, 0x5B, 0xCE)

IDLE_FRAMES = 4
MOVE_FRAMES = 6
DODGE_FRAMES = 4
HURT_FRAMES = 3
DEATH_FRAMES = 8


def load_source() -> Image.Image:
    image = Image.open(SOURCE).convert("RGBA")
    if image.size != (32, 32):
        image = image.resize((32, 32), Image.NEAREST)
    return image


def shift(image: Image.Image, dx: int, dy: int) -> Image.Image:
    """整体平移，空出来的区域保持透明。"""
    moved = Image.new("RGBA", image.size, (0, 0, 0, 0))
    moved.paste(image, (dx, dy))
    return moved


def squash_petals(image: Image.Image, factor: float) -> Image.Image:
    """护瓣向内收拢：把左右两侧的像素按比例向中心压缩（收瓣闪避用）。"""
    width, height = image.size
    center = width // 2
    result = Image.new("RGBA", image.size, (0, 0, 0, 0))
    src = image.load()
    dst = result.load()
    for y in range(height):
        for x in range(width):
            if not src[x, y][3]:
                continue
            # 只压缩外侧像素，中央晶核保持不动
            offset = x - center
            compressed = center + round(offset * factor)
            if 0 <= compressed < width:
                dst[compressed, y] = src[x, y]
    return result


def add_cracks(image: Image.Image, seed_offset: int) -> Image.Image:
    """在晶核区域加洋红裂纹像素（受击帧）。"""
    result = image.copy()
    pixels = result.load()
    length = 3 + seed_offset
    start_x, start_y = 13 + seed_offset, 11 + seed_offset
    for step in range(length):
        x = start_x + step
        y = start_y + (step % 2)
        if 0 <= x < 32 and 0 <= y < 32 and pixels[x, y][3]:
            pixels[x, y] = (*RIFT_MAGENTA, 255)
    return result


def flash_white(image: Image.Image, amount: float) -> Image.Image:
    """按比例把不透明像素替换成冷白（受击闪白）。"""
    result = image.copy()
    pixels = result.load()
    for y in range(32):
        for x in range(32):
            if pixels[x, y][3] and ((x + y) % 3) < round(amount * 3):
                pixels[x, y] = (*COLD_WHITE, 255)
    return result


def dissolve(image: Image.Image, progress: float) -> Image.Image:
    """自下而上碎解：progress 越大，越多的下方像素变成碎屑并向上飞散。"""
    width, height = image.size
    result = Image.new("RGBA", image.size, (0, 0, 0, 0))
    src = image.load()
    dst = result.load()
    cut = round(progress * height)          # 底部被侵蚀的高度
    for y in range(height):
        for x in range(width):
            if not src[x, y][3]:
                continue
            if y >= height - cut:
                continue                     # 被碎解掉
            dst[x, y] = src[x, y]
    # 碎屑：从被侵蚀区域取少量像素，向上飘散
    fragments = int(progress * 6)
    for index in range(fragments):
        sx = 6 + index * 3 + (index % 2)
        sy = height - 2 - (index % 5)
        if 0 <= sx < width and 0 <= sy < height and src[sx, sy][3]:
            tx = max(0, min(width - 1, sx + (index % 3) - 1))
            ty = max(0, height - cut - 2 - index)
            dst[tx, ty] = src[sx, sy]
    return result


def build_frames() -> dict[str, list[Image.Image]]:
    base = load_source()
    frames: dict[str, list[Image.Image]] = {}

    # 待机：4 帧上下浮动 0/1/0/-1
    bob = (0, -1, 0, 1)
    frames["idle"] = [shift(base, 0, dy) for dy in bob]

    # 移动：6 帧，浮动更大且带左右摆动，表现漂浮推进
    move_offsets = ((0, -1), (1, -2), (1, -1), (0, 0), (-1, -1), (-1, -2))
    frames["move"] = [shift(base, dx, dy) for dx, dy in move_offsets]

    # 闪避：4 帧收瓣（横向压缩）
    frames["dodge"] = [squash_petals(base, factor) for factor in (0.92, 0.80, 0.70, 0.86)]

    # 受击：3 帧裂纹递增 + 首帧闪白
    hurt: list[Image.Image] = []
    for index in range(HURT_FRAMES):
        frame = add_cracks(base, index)
        if index == 0:
            frame = flash_white(frame, 0.33)
        hurt.append(frame)
    frames["hurt"] = hurt

    # 死亡：8 帧自下而上碎解
    frames["death"] = [dissolve(base, (index + 1) / DEATH_FRAMES)
                       for index in range(DEATH_FRAMES)]

    return frames


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    frames = build_frames()
    total = 0
    for state, images in frames.items():
        for index, image in enumerate(images):
            image.save(OUT_DIR / f"{state}_{index}.png")
            total += 1
    summary = ", ".join(f"{state}={len(images)}" for state, images in frames.items())
    print(f"生成主角动画 {total} 帧：{summary}")


if __name__ == "__main__":
    main()
