"""像素画公共工具：色彩坡道、方向光、细节点缀、放大出高清版。

道具图标（191 张）与武器图标（33 张）共用这一套后处理，
保证两边"同一世界里的同一套材质语言"：

- `ramp()` 生成五级明暗坡道：hi / light / mid / dark / deep
- `polish()` 统一加**左上方向光**（上/左边缘提亮、下/右边缘压暗）、
  高光点、1px 深描边；这样即使剪影很简单，也不会是一块纯色
- `add_micro_details()` 按素材家族补铆钉 / 接缝 / 玻璃反光 / 刻线
- `upscale()` 用最近邻放大后再补一层 1px 细节，给需要 32px 显示的地方用

注意：所有随机都要**确定性**（按 id 哈希），否则每次重新生成图标都会变，
diff 会炸、也没法复现。
"""

from __future__ import annotations

from PIL import Image

INK = (0x10, 0x15, 0x22)
WHITE = (0xE7, 0xF2, 0xF2)


def _clamp(value: float) -> int:
    return max(0, min(255, int(round(value))))


def mix(color: tuple[int, int, int], other: tuple[int, int, int], amount: float
        ) -> tuple[int, int, int]:
    return (round(color[0] + (other[0] - color[0]) * amount),
            round(color[1] + (other[1] - color[1]) * amount),
            round(color[2] + (other[2] - color[2]) * amount))


def scale(color: tuple[int, int, int], factor: float) -> tuple[int, int, int]:
    return (_clamp(color[0] * factor), _clamp(color[1] * factor), _clamp(color[2] * factor))


def ramp(base: tuple[int, int, int]) -> dict[str, tuple[int, int, int]]:
    """五级明暗坡道：加亮偏暖、压暗偏冷，是像素画里最耐看的做法。"""
    return {
        "hi": mix(base, WHITE, 0.62),
        "light": mix(base, WHITE, 0.30),
        "mid": base,
        "dark": scale(mix(base, (0, 0, 0), 0.18), 0.72),
        "deep": scale(mix(base, (0, 0, 0), 0.30), 0.48),
    }


def _neighbor_empty(pixels, x: int, y: int, width: int, height: int) -> bool:
    if not (0 <= x < width and 0 <= y < height):
        return True
    return pixels[x, y][3] == 0


def outline(image: Image.Image, ink: tuple[int, int, int] = INK) -> Image.Image:
    """1px 深描边（只描外轮廓，不描内部）。"""
    width, height = image.size
    pixels = image.load()
    border = []
    for y in range(height):
        for x in range(width):
            if pixels[x, y][3] == 0:
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                if _neighbor_empty(pixels, x + dx, y + dy, width, height):
                    border.append((x, y))
                    break
    for x, y in border:
        pixels[x, y] = (*ink, 255)
    return image


def polish(image: Image.Image, base: tuple[int, int, int], *,
           rim: bool = True, shade: bool = True) -> Image.Image:
    """方向光：只动**最外一圈 1px**，主体颜色原样保留。

    早先的版本按整块坡道重刷，16px 的小剪影几乎每个像素都在边界上，
    结果图标被刷成「空心圆圈」——那是坏味道，不是细节。
    现在的规则：
    - 上/左边缘 1px → 提亮（受光面）
    - 下/右边缘 1px → 压暗（背光面 + 轻微厚度）
    - 内部像素不动，多材质细节得以保留
    """
    width, height = image.size
    pixels = image.load()
    source = image.copy().load()
    for y in range(height):
        for x in range(width):
            alpha = source[x, y][3]
            if alpha == 0 or source[x, y][:3] == INK:
                continue
            current = source[x, y][:3]
            top_open = _neighbor_empty(source, x, y - 1, width, height)
            left_open = _neighbor_empty(source, x - 1, y, width, height)
            bottom_open = _neighbor_empty(source, x, y + 1, width, height)
            right_open = _neighbor_empty(source, x + 1, y, width, height)
            if shade and (bottom_open or right_open):
                lit = mix(current, (0, 0, 0), 0.34)
            elif rim and (top_open or left_open):
                lit = mix(current, WHITE, 0.34)
            else:
                continue
            pixels[x, y] = (*lit, 255)
    return outline(image)


def glint(image: Image.Image, tone: tuple[int, int, int], positions) -> None:
    """高光点：2–4 个 1px 亮点就够，多了会脏。"""
    pixels = image.load()
    width, height = image.size
    for x, y in positions:
        if 0 <= x < width and 0 <= y < height and pixels[x, y][3]:
            pixels[x, y] = (*tone, 255)


def rivet(image: Image.Image, x: int, y: int,
          tones: dict[str, tuple[int, int, int]]) -> None:
    """铆钉：1px 暗 + 1px 亮，是最省的「机械细节」。"""
    pixels = image.load()
    width, height = image.size
    if not (0 <= x < width and 0 <= y < height):
        return
    if pixels[x, y][3] == 0:
        return
    pixels[x, y] = (*tones["hi"], 255)
    if x + 1 < width and pixels[x + 1, y][3]:
        pixels[x + 1, y] = (*tones["deep"], 255)


def seam(image: Image.Image, start: tuple[int, int], end: tuple[int, int],
         tone: tuple[int, int, int]) -> None:
    """接缝/刻线：一条 1px 暗线，把一个大面拆成两个面。"""
    pixels = image.load()
    width, height = image.size
    x0, y0 = start
    x1, y1 = end
    span = max(abs(x1 - x0), abs(y1 - y0))
    for step in range(span + 1):
        x = round(x0 + (x1 - x0) * (step / span if span else 0))
        y = round(y0 + (y1 - y0) * (step / span if span else 0))
        if 0 <= x < width and 0 <= y < height and pixels[x, y][3]:
            pixels[x, y] = (*tone, 255)


def deterministic_points(seed: int, count: int, width: int, height: int):
    """按 seed 生成确定性的像素坐标（不用 random，保证可复现）。"""
    points = []
    value = seed or 1
    for _ in range(count):
        value = (value * 1103515245 + 12345) & 0x7FFFFFFF
        x = value % width
        value = (value * 1103515245 + 12345) & 0x7FFFFFFF
        y = value % height
        points.append((x, y))
    return points


def upscale(image: Image.Image, factor: int = 2) -> Image.Image:
    return image.resize((image.width * factor, image.height * factor), Image.NEAREST)


def contact_sheet(paths, columns: int, cell: int, cell_scale: int, background
                  ) -> Image.Image:
    """把若干图标排成一张对照图（人工验收用，不参与运行时）。"""
    rows = (len(paths) + columns - 1) // columns
    sheet = Image.new("RGBA",
                      (columns * cell * cell_scale + 8, rows * cell * cell_scale + 8),
                      background)
    for index, path in enumerate(paths):
        sprite = Image.open(path).convert("RGBA")
        sprite = sprite.resize((sprite.width * cell_scale, sprite.height * cell_scale),
                               Image.NEAREST)
        sheet.alpha_composite(sprite, (4 + (index % columns) * cell * cell_scale,
                                       4 + (index // columns) * cell * cell_scale))
    return sheet


class ScaledDraw:
    """PixelDraw 代理：把整套绘制调用按整数倍放大。

    形状函数仍用 16 网格的坐标书写，放大版（32px）直接复用同一份代码，
    再在后面叠加真正只属于 32px 的 1px 细节。
    """

    def __init__(self, draw, scale: int) -> None:
        self._draw = draw
        self._scale = max(1, scale)

    def _point(self, point):
        return (point[0] * self._scale, point[1] * self._scale)

    def _box(self, box):
        return [box[0] * self._scale, box[1] * self._scale,
                box[2] * self._scale, box[3] * self._scale]

    def line(self, xy, fill=None, width: int = 1, joint=None):
        return self._draw.line([self._point(point) for point in xy], fill=fill,
                               width=width * self._scale)

    def polygon(self, xy, fill=None, outline=None):
        return self._draw.polygon([self._point(point) for point in xy], fill=fill,
                                  outline=outline)

    def rectangle(self, box, fill=None, outline=None, width: int = 1):
        return self._draw.rectangle(self._box(box), fill=fill, outline=outline,
                                    width=width * self._scale)

    def ellipse(self, box, fill=None, outline=None, width: int = 1):
        return self._draw.ellipse(self._box(box), fill=fill, outline=outline,
                                  width=width * self._scale)

    def arc(self, box, start, end, fill=None, width: int = 1):
        return self._draw.arc(self._box(box), start, end, fill=fill,
                              width=width * self._scale)

    def point(self, xy, fill=None):
        x, y = self._point(xy)
        size = self._scale
        return self._draw.rectangle([x, y, x + size - 1, y + size - 1], fill=fill)

    def regular_polygon(self, bounding_circle, n_sides: int, fill=None, outline=None):
        cx, cy, radius = bounding_circle
        return self._draw.regular_polygon(
            (cx * self._scale, cy * self._scale, radius * self._scale), n_sides,
            fill=fill, outline=outline)
