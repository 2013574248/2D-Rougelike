"""按《附录 H3》重生成敌人精灵（原生尺寸 + 规范剪影）。

要点：
- 每个敌种用自己的原生尺寸（16/20/24/28/32），不再统一 24 后缩放（缩放会糊像素）。
- 剪影遵循 H3 的形状语言：
    群怪/幼体   低矮三角或团块，绝不画「头+身体」的人形结构
    普通近战    前倾楔形
    普通远程    楔形 + 明显的枪口/蓄光器
    重型        宽方盾
    爆炸怪      亮色核心 + 环绕警示环
    召唤者      背部传送环
    治疗者      十字形能量节
- 统一 1px 外轮廓（H1），阵营主色加深色边；内部走 5 级明暗坡道避免扁平。

注意：swarm / charger / ranged / brute 四张采用豆包工作台产出的素材，
不再由本脚本覆盖（DOUBAO_KINDS）。
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]

# 由豆包产出、本脚本不覆盖的敌种。
# 注意：真正决定「不覆盖」的是目标文件是否已存在（见 main 里的 target.exists()），
# 这里只是把「已定稿」的名单记下来，方便 main 打印跳过清单；
# 名单写错不会再冲掉豆包素材，但会误导排查，所以新增敌种时要一并维护。
DOUBAO_KINDS = {
    # §7 E01–E35 全部定稿：36 个敌种的贴图都来自豆包，本脚本只做兜底。
    "charger", "ranged", "spawner", "drone", "artillery", "brute", "mirror", "thief",
    "shade", "leech", "warden", "leaper", "sparker", "healer", "burrower", "tripler",
    "summoner", "shielder", "bulwark", "banner", "bomber", "swarm", "pyromancer",
    "beetle", "spider", "knight", "weaver", "lantern", "snail", "mantis", "batswarm",
    "nun", "drill", "hedgehog", "parasite", "sentry",
}

# 敌种 → (尺寸, 剪影, 主色, 强调色, 附加特征)
SPECS: dict[str, tuple[int, str, tuple[int, int, int], tuple[int, int, int], str]] = {
    # ---- 群怪 / 幼体：16px ----
    "leech": (16, "blob", (128, 168, 136), (182, 216, 190), "tentacles"),
    "spawner": (16, "colony", (62, 138, 72), (150, 220, 156), "spores"),
    "shade": (16, "blob", (96, 84, 132), (156, 144, 196), "wisps"),
    "drone": (16, "flyer", (150, 206, 140), (206, 240, 198), "rotor"),
    # ---- 普通近战：20px，前倾楔形 ----
    "leaper": (20, "wedge", (168, 96, 44), (222, 156, 96), "tail"),
    "thief": (20, "wedge", (48, 178, 158), (120, 230, 210), "pack"),
    "burrower": (20, "wedge", (150, 128, 76), (204, 184, 124), "spines"),
    "tripler": (20, "wedge", (206, 108, 172), (248, 168, 214), "arrows"),
    # ---- 普通远程：20-24px，楔形 + 枪口/蓄光器 ----
    "sparker": (20, "gunner", (248, 226, 96), (255, 248, 176), "coil"),
    "pyromancer": (20, "gunner", (236, 140, 72), (255, 196, 140), "orb"),
    "mirror": (20, "gunner", (132, 214, 230), (200, 246, 252), "mirror"),
    "banner": (20, "gunner", (214, 186, 56), (255, 228, 126), "flag"),
    # ---- 重型 / 特种：28-32px ----
    "shielder": (28, "shield", (140, 156, 182), (204, 218, 240), "plate"),
    "artillery": (28, "shield", (218, 108, 220), (250, 170, 250), "cannon"),
    "bomber": (28, "orb", (238, 126, 52), (255, 178, 104), "warning"),
    "summoner": (28, "shield", (128, 62, 176), (196, 130, 236), "portal"),
    "healer": (28, "cross", (110, 214, 140), (182, 246, 200), "cross"),
    "bulwark": (32, "shield", (120, 116, 96), (172, 168, 144), "spines"),
    "warden": (32, "shield", (58, 118, 168), (130, 182, 224), "ring"),
    # ---- §7 扩充名录里豆包尚未定稿的 6 只：先用程序化占位，返工到位后逐个替换 ----
    "weaver": (24, "gunner", (150, 96, 206), (212, 168, 246), "orb"),
    "mantis": (24, "wedge", (118, 214, 92), (188, 244, 156), "spines"),
    "batswarm": (16, "flyer", (132, 96, 196), (196, 176, 246), "rotor"),
    "nun": (28, "cross", (206, 200, 232), (246, 242, 255), "cross"),
    "hedgehog": (20, "orb", (170, 208, 232), (232, 248, 255), "warning"),
    "parasite": (16, "blob", (52, 84, 60), (126, 202, 128), "tentacles"),
}


def tone(color: tuple[int, int, int], factor: float) -> tuple[int, int, int]:
    return tuple(max(0, min(255, round(channel * factor))) for channel in color)


class Canvas:
    """按相对坐标作图，尺寸变化时形状不失真。"""

    def __init__(self, size: int) -> None:
        self.size = size
        self.img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        self.px = self.img.load()

    def rect(self, x0: float, y0: float, x1: float, y1: float, color) -> None:
        left = max(0, round(x0 * self.size))
        top = max(0, round(y0 * self.size))
        right = min(self.size - 1, round(x1 * self.size))
        bottom = min(self.size - 1, round(y1 * self.size))
        for y in range(top, bottom + 1):
            for x in range(left, right + 1):
                self.px[x, y] = (*color, 255)

    def ellipse(self, cx: float, cy: float, rx: float, ry: float, color) -> None:
        center_x, center_y = cx * self.size, cy * self.size
        radius_x, radius_y = rx * self.size, ry * self.size
        for y in range(self.size):
            for x in range(self.size):
                dx = (x + 0.5 - center_x) / max(0.001, radius_x)
                dy = (y + 0.5 - center_y) / max(0.001, radius_y)
                if dx * dx + dy * dy <= 1.0:
                    self.px[x, y] = (*color, 255)

    def polygon(self, points: list[tuple[float, float]], color) -> None:
        """扫描线填充多边形（相对坐标）。"""
        scaled = [(px * self.size, py * self.size) for px, py in points]
        ys = [py for _, py in scaled]
        for y in range(max(0, int(min(ys))), min(self.size, int(max(ys)) + 1)):
            xs: list[float] = []
            for index in range(len(scaled)):
                ax, ay = scaled[index]
                bx, by = scaled[(index + 1) % len(scaled)]
                if (ay <= y < by) or (by <= y < ay):
                    ratio = (y - ay) / (by - ay)
                    xs.append(ax + (bx - ax) * ratio)
            if not xs:
                continue
            for x in range(max(0, int(min(xs))), min(self.size, int(max(xs)) + 1)):
                self.px[x, y] = (*color, 255)

    def shade_vertical(self, base: tuple[int, int, int]) -> None:
        """五级明暗坡道：上方受光、下方压暗，避免整块扁平。"""
        ramp = [tone(base, 1.30), tone(base, 1.14), tone(base, 1.0),
                tone(base, 0.84), tone(base, 0.68)]
        for y in range(self.size):
            index = min(len(ramp) - 1, int(y / self.size * len(ramp)))
            for x in range(self.size):
                if self.px[x, y][3]:
                    self.px[x, y] = (*ramp[index], 255)

    def bevel(self, base: tuple[int, int, int]) -> None:
        """倒角：上方与左侧受光提亮，下方与右侧压暗，让体块有体积感。"""
        light = tone(base, 1.34)
        dark = tone(base, 0.72)
        marks: list[tuple[int, int, tuple[int, int, int]]] = []
        for y in range(self.size):
            for x in range(self.size):
                if not self.px[x, y][3]:
                    continue
                above = self.px[x, y - 1][3] if y > 0 else 0
                left = self.px[x - 1, y][3] if x > 0 else 0
                below = self.px[x, y + 1][3] if y + 1 < self.size else 0
                right = self.px[x + 1, y][3] if x + 1 < self.size else 0
                if not above or not left:
                    marks.append((x, y, light))
                elif not below or not right:
                    marks.append((x, y, dark))
        for x, y, color in marks:
            self.px[x, y] = (*color, 255)

    def seams(self, base: tuple[int, int, int], rows: list[float],
              inset: float = 0.22) -> None:
        """在实心区域内画横向接缝（装甲板分块），只画在已有像素上。"""
        color = tone(base, 0.68)
        left = round(inset * self.size)
        right = self.size - left
        for row in rows:
            y = min(self.size - 1, max(0, round(row * self.size)))
            for x in range(left, right):
                if self.px[x, y][3]:
                    self.px[x, y] = (*color, 255)

    def rivets(self, base: tuple[int, int, int],
               points: list[tuple[float, float]]) -> None:
        """铆钉点：小面积的暗色像素，增加机械质感。"""
        color = tone(base, 0.60)
        for px, py in points:
            x = min(self.size - 1, max(0, round(px * self.size)))
            y = min(self.size - 1, max(0, round(py * self.size)))
            if self.px[x, y][3]:
                self.px[x, y] = (*color, 255)

    def outline(self, color: tuple[int, int, int]) -> None:
        """1px 外轮廓：只在透明→实心的边界着色。"""
        border: list[tuple[int, int]] = []
        for y in range(self.size):
            for x in range(self.size):
                if not self.px[x, y][3]:
                    continue
                edge = False
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = x + dx, y + dy
                    if not (0 <= nx < self.size and 0 <= ny < self.size):
                        edge = True
                    elif not self.px[nx, ny][3]:
                        edge = True
                    if edge:
                        break
                if edge:
                    border.append((x, y))
        for x, y in border:
            self.px[x, y] = (*color, 255)

    def ring(self, cx: float, cy: float, radius: float, color,
             steps: int = 12, thickness: float = 0.06) -> None:
        for step in range(steps):
            angle = step / steps * math.tau
            px = cx + math.cos(angle) * radius
            py = cy + math.sin(angle) * radius
            self.rect(px, py, px + thickness, py + thickness, color)


def build(kind: str) -> Image.Image:
    size, shape, base, accent, feature = SPECS[kind]
    canvas = Canvas(size)
    dark = tone(base, 0.55)

    # ---- 剪影（H3 形状语言）----
    if shape == "blob":
        # 团块：主团 + 左右不对称凸起，剪影不平整（不是一颗蛋）
        canvas.ellipse(0.48, 0.58, 0.40, 0.28, base)
        canvas.ellipse(0.22, 0.66, 0.16, 0.14, base)
        canvas.ellipse(0.76, 0.62, 0.18, 0.16, base)
        canvas.ellipse(0.50, 0.76, 0.30, 0.14, dark)
    elif shape == "colony":
        canvas.ellipse(0.32, 0.50, 0.20, 0.18, base)
        canvas.ellipse(0.66, 0.42, 0.18, 0.16, base)
        canvas.ellipse(0.52, 0.72, 0.26, 0.16, dark)
    elif shape == "flyer":
        canvas.ellipse(0.5, 0.50, 0.26, 0.22, base)
        canvas.rect(0.32, 0.68, 0.68, 0.74, dark)
    elif shape == "wedge":
        # 前倾楔形：前低后高，像要扑上来
        canvas.polygon([(0.92, 0.72), (0.10, 0.40), (0.26, 0.92)], base)
        canvas.rect(0.10, 0.80, 0.46, 0.96, dark)
    elif shape == "gunner":
        # 楔形 + 右侧枪管与蓄光点
        canvas.polygon([(0.76, 0.70), (0.12, 0.44), (0.26, 0.90)], base)
        canvas.rect(0.10, 0.78, 0.42, 0.94, dark)
        canvas.rect(0.74, 0.46, 0.96, 0.56, dark)
        canvas.rect(0.94, 0.48, 0.98, 0.54, accent)
    elif shape == "shield":
        # 宽方盾：切角梯形躯干 + 左侧竖盾 + 肩部识别灯（H3 重型语言）
        canvas.polygon([(0.34, 0.26), (0.80, 0.32), (0.88, 0.80),
                        (0.70, 0.94), (0.24, 0.94), (0.16, 0.70)], base)
        # 左侧竖盾：比躯干更亮，边缘切角
        canvas.polygon([(0.10, 0.30), (0.30, 0.26), (0.32, 0.86),
                        (0.22, 0.98), (0.08, 0.92)], tone(base, 1.16))
        # 盾面横梁与铆钉
        canvas.rect(0.12, 0.50, 0.30, 0.56, tone(base, 0.86))
        for rivet in (0.34, 0.52, 0.70):
            canvas.rect(rivet, 0.62, rivet + 0.05, 0.67, tone(base, 0.7))
        # 底部厚重阴影
        canvas.rect(0.24, 0.88, 0.86, 0.94, dark)
    elif shape == "orb":
        # 亮色核心 + 环绕警示环（爆炸怪）
        canvas.ellipse(0.5, 0.54, 0.26, 0.24, tone(base, 0.9))
        canvas.ellipse(0.5, 0.54, 0.14, 0.13, accent)
    elif shape == "cross":
        # 十字形能量节（治疗者）
        canvas.rect(0.38, 0.14, 0.62, 0.94, base)
        canvas.rect(0.14, 0.38, 0.86, 0.64, base)
        canvas.rect(0.44, 0.22, 0.56, 0.86, dark)

    canvas.shade_vertical(base)
    canvas.bevel(base)

    # ---- 体块细节：装甲接缝与铆钉（让身体不是一块纯色）----
    if shape in ("shield", "orb"):
        canvas.seams(base, (0.46, 0.66))
        canvas.rivets(base, [(0.40, 0.52), (0.62, 0.52), (0.40, 0.72), (0.62, 0.72)])
    elif shape in ("wedge", "gunner"):
        canvas.seams(base, (0.62,))
        canvas.rivets(base, [(0.34, 0.70), (0.46, 0.78)])
    elif shape == "cross":
        canvas.seams(base, (0.58,))
    elif shape in ("blob", "colony"):
        # 生物质感：几个暗斑当作体表纹理
        canvas.rivets(base, [(0.34, 0.56), (0.60, 0.62), (0.46, 0.72)])
    elif shape == "flyer":
        canvas.seams(base, (0.60,))
        canvas.rivets(base, [(0.40, 0.44), (0.60, 0.44)])

    # ---- 特征（H3 的识别点）----
    if feature == "tentacles":
        for tx in (0.16, 0.34, 0.62, 0.80):
            canvas.rect(tx, 0.84, tx + 0.06, 0.98, accent)
    elif feature == "spores":
        for sx, sy in ((0.20, 0.24), (0.72, 0.18), (0.50, 0.08)):
            canvas.rect(sx, sy, sx + 0.06, sy + 0.08, accent)
    elif feature == "wisps":
        for sx, sy in ((0.14, 0.20), (0.80, 0.26)):
            canvas.rect(sx, sy, sx + 0.06, sy + 0.06, accent)
    elif feature == "rotor":
        canvas.rect(0.16, 0.22, 0.84, 0.30, accent)
        canvas.rect(0.46, 0.30, 0.54, 0.42, accent)
    elif feature == "tail":
        canvas.rect(0.86, 0.78, 0.98, 0.84, accent)
        canvas.rect(0.92, 0.84, 0.98, 0.92, tone(accent, 0.85))
    elif feature == "pack":
        canvas.rect(0.10, 0.48, 0.22, 0.74, tone(accent, 0.95))
    elif feature == "spines":
        for sx in (0.26, 0.42, 0.58, 0.74):
            canvas.rect(sx, 0.14, sx + 0.06, 0.28, accent)
    elif feature == "arrows":
        for sx in (0.80, 0.88):
            canvas.rect(sx, 0.32, sx + 0.04, 0.60, accent)
    elif feature == "coil":
        canvas.rect(0.80, 0.36, 0.92, 0.60, accent)
    elif feature == "orb":
        canvas.ellipse(0.84, 0.44, 0.10, 0.10, accent)
    elif feature == "mirror":
        canvas.rect(0.80, 0.38, 0.94, 0.58, tone(accent, 1.1))
    elif feature == "flag":
        canvas.rect(0.70, 0.12, 0.76, 0.60, accent)
        canvas.rect(0.76, 0.14, 0.94, 0.32, tone(accent, 1.15))
    elif feature == "plate":
        canvas.rect(0.26, 0.42, 0.78, 0.48, accent)
        canvas.rect(0.26, 0.64, 0.78, 0.70, tone(accent, 0.9))
    elif feature == "cannon":
        canvas.rect(0.58, 0.32, 0.98, 0.42, accent)
        canvas.rect(0.58, 0.48, 0.98, 0.56, tone(accent, 0.9))
    elif feature == "warning":
        canvas.ring(0.5, 0.54, 0.40, accent, steps=12)
    elif feature == "portal":
        canvas.ring(0.74, 0.34, 0.22, accent, steps=10)
    elif feature == "cross":
        canvas.rect(0.46, 0.28, 0.54, 0.80, accent)
        canvas.rect(0.26, 0.46, 0.74, 0.62, accent)
    elif feature == "ring":
        canvas.ring(0.5, 0.5, 0.42, accent, steps=12, thickness=0.05)

    # 所有「宽方盾」重型都带两盏肩部识别灯（H3 要求，便于远距离识别）
    if shape == "shield":
        for lamp_x in (0.44, 0.60):
            canvas.rect(lamp_x, 0.34, lamp_x + 0.06, 0.40, accent)

    canvas.outline(dark)
    return canvas.img


def main() -> None:
    out = ROOT / "assets" / "sprites"
    out.mkdir(parents=True, exist_ok=True)
    written = 0
    force = "--force" in sys.argv
    for kind in SPECS:
        target = out / f"enemy_{kind}.png"
        if not force and (kind in DOUBAO_KINDS or target.exists()):
            continue
        build(kind).save(target)
        written += 1
    sizes = sorted({SPECS[kind][0] for kind in SPECS if kind not in DOUBAO_KINDS})
    print(f"生成 {written} 个敌人精灵，尺寸={sizes}")
    print(f"跳过豆包素材：{sorted(DOUBAO_KINDS)}")


if __name__ == "__main__":
    main()
