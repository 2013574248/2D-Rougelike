"""给现有 16x16 贴图程序化补明暗层次（统一左上光源）。

做法：对每个不透明像素，按其「相对轮廓内部的横向位置 + 纵向位置」决定明暗档，
再用该像素所属色相生成 4 级明暗（rim / light / base / dark / deep）。
好处：23 种敌人一次全部提升，不用逐个手绘；光照方向与玩家一致。

输出仍为原尺寸（不放大，避免模糊），但颜色层次从原来的 6 色增加到 12-20 色。
"""
from __future__ import annotations

import colorsys
from pathlib import Path

from PIL import Image

OUTLINE = (27, 36, 48, 255)


def shift(color: tuple[int, int, int], factor: float) -> tuple[int, int, int, int]:
    """按因子调整明度（保持色相/饱和度），factor>1 变亮。"""
    h, l, s = colorsys.rgb_to_hls(color[0] / 255, color[1] / 255, color[2] / 255)
    l = max(0.0, min(1.0, l * factor))
    r, g, b = colorsys.hls_to_rgb(h, l, s)
    return (round(r * 255), round(g * 255), round(b * 255), 255)


def shade(image: Image.Image) -> Image.Image:
    w, h = image.size
    src = image.load()
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dst = out.load()

    # 先算每个不透明像素的横向占比（0=最左，1=最右），用于确定受光面
    spans: dict[int, tuple[int, int]] = {}
    for y in range(h):
        xs = [x for x in range(w) if src[x, y][3] > 0]
        if xs:
            spans[y] = (min(xs), max(xs))

    for y in range(h):
        if y not in spans:
            continue
        left, right = spans[y]
        width = max(1, right - left)
        for x in range(left, right + 1):
            pixel = src[x, y]
            if pixel[3] == 0:
                continue
            base = (pixel[0], pixel[1], pixel[2])
            # 描边像素保持原样，避免描边被染色
            if base == OUTLINE[:3]:
                dst[x, y] = OUTLINE
                continue
            t = (x - left) / width          # 0 左 → 1 右
            # 光源左上：左侧亮、右侧暗；顶部略亮
            # 4 级、保住中间调：亮/暗各占少数，避免小图变脏或发黑。
            top_bonus = 1.0 - (y / max(1, h)) * 0.22
            if t < 0.15:
                factor = 1.32 * top_bonus   # rim
            elif t < 0.35:
                factor = 1.14 * top_bonus   # light
            elif t <= 0.75:
                factor = 1.0 * top_bonus    # base（占大面积）
            else:
                factor = 0.82               # dark
            dst[x, y] = shift(base, factor)
    return out


def main() -> None:
    """从 sprites_raw/ 读原始图，写到 sprites/，因此可重复运行而不叠加。"""
    root = Path(__file__).resolve().parents[1] / "assets"
    raw_dir = root / "sprites_raw"
    out_dir = root / "sprites"
    targets = sorted(raw_dir.glob("enemy_*.png")) + sorted(raw_dir.glob("icon_*.png"))
    for path in targets:
        image = Image.open(path).convert("RGBA")
        shaded = shade(image)
        shaded.save(out_dir / path.name)
        path = out_dir / path.name
        colors = {p for p in shaded.getdata() if p[3] > 0}
        print(f"{path.name}: {len(colors)} colors")


if __name__ == "__main__":
    main()
