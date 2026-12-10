"""严格按提案 §16.5 / 美术清单 §17.4 的命名出图（全矩阵）。

交付的矩阵（每个敌种、每个招式、每个区域各一套，不再用「按族折中」）：

| 命名 | 数量 | 说明 |
| --- | --- | --- |
| `enemy_{kind}_hit_{element}_{frame}.png` | 36 × 6 × 4 = 864 | 逐敌种逐元素的命中特效 |
| `enemy_{kind}_windup_{attack}_{frame}.png` | 23 × 4 = 92 | 逐敌种蓄力帧（每敌种一种招式） |
| `enemy_{kind}_attack_{attack}_{frame}.png` | 23 × 4 = 92 | 逐敌种出手帧 |
| `enemy_{kind}_recovery_{attack}_{frame}.png` | 23 × 3 = 69 | 逐敌种收招帧 |
| `enemy_{kind}_warn_{shape}.png` | 23 | 逐敌种地面预警形状 |
| `enemy_{kind}_proj_{projectile}_{frame}.png` | 23 × 4 = 92 | 逐敌种弹体帧 |
| `enemy_{kind}_{region}_projectile_{attack}.png` | 36 × 3 × 5 = 540 | 逐敌种逐区域弹体外壳 |

敌种主色直接取 `tools/make_enemy_sprites.py` 的 `SPECS`，保证同一只怪的
命中特效 / 弹体 / 预警与本体同色系；描边统一 `#101522`。

用法：
    .\\.venv-dev\\Scripts\\python.exe tools\\make_enemy_full_matrix.py
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "sprites"
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "src"))

INK = (0x10, 0x15, 0x22)

from make_enemy_sprites import SPECS  # noqa: E402

# 每个敌种的招式族（与 app.ENEMY_ATTACK_FAMILY 对齐）
ATTACK_FAMILY = {
    "leaper": "slam", "artillery": "charge", "summoner": "burst",
    "pyromancer": "homing", "tripler": "aimed", "charger": "charge",
    "ranged": "aimed", "bomber": "slam", "brute": "slam", "knight": "charge",
    "weaver": "burst", "lantern": "homing", "sentry": "aimed",
    "swarm": "slam", "spawner": "burst", "leech": "homing",
    "hedgehog": "burst", "snail": "aimed", "mirror": "aimed",
    "banner": "burst", "healer": "homing", "nun": "aimed", "parasite": "aimed",
}
# 招式族 → 预警形状（§16.3 的四种地面图形）
FAMILY_SHAPE = {"burst": "circle", "aimed": "line", "homing": "circle",
                "slam": "cross", "charge": "line"}
# 招式族 → 弹体族（与 app.ENEMY_PROJECTILE_ARTS 对齐）
FAMILY_PROJECTILE = {"burst": "orb", "aimed": "bolt", "homing": "eye",
                     "slam": "spike", "charge": "needle"}
ELEMENTS: dict[str, tuple[int, int, int]] = {
    "fire": (0xFF, 0x9A, 0x3C), "ice": (0x9E, 0xE0, 0xFF),
    "lightning": (0xFF, 0xE2, 0x6B), "poison": (0x91, 0xE3, 0x6A),
    "wet": (0x46, 0xE6, 0xD2), "physical": (0xE7, 0xF2, 0xF2),
}
REGION_ACCENT = {1: (0xFF, 0x68, 0x47), 2: (0x46, 0xE6, 0xD2), 3: (0x91, 0xE3, 0x6A)}
REGION_ABILITIES = ("burst", "aimed", "homing", "slam", "charge")


def canvas(width: int, height: int) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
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


def lighten(color: tuple[int, int, int], amount: int) -> tuple[int, int, int]:
    return tuple(min(255, channel + amount) for channel in color)


def main_color(kind: str) -> tuple[int, int, int]:
    spec = SPECS.get(kind)
    if spec is None:
        return (0xB4, 0xC0, 0xCE)
    return tuple(spec[2])


def accent_color(kind: str) -> tuple[int, int, int]:
    spec = SPECS.get(kind)
    if spec is None:
        return (0xE7, 0xF2, 0xF2)
    return tuple(spec[3])


def build_hit(kind: str, element: str, frame: int) -> Image.Image:
    """逐敌种逐元素命中特效：元素形状 + 敌种主色的外壳。"""
    size = 16
    image, d = canvas(size, size)
    mid = size // 2
    element_color = ELEMENTS[element]
    body = main_color(kind)
    spread = 2 + frame * 2
    # 外壳：敌种主色的一圈，保证「谁被打中」也读得出
    d.ellipse([mid - spread - 2, mid - spread - 2, mid + spread + 2, mid + spread + 2],
              outline=1)
    if element == "fire":
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            d.line([(mid, mid), (mid + dx * spread, mid + dy * spread)], fill=element_color)
    elif element == "ice":
        for step in range(6):
            angle = math.tau / 6 * step
            d.line([(mid, mid), (mid + math.cos(angle) * spread,
                                 mid + math.sin(angle) * spread)], fill=element_color)
    elif element == "lightning":
        d.line([(mid - spread, mid - 1), (mid, mid + 1), (mid + spread, mid - 2)],
               fill=element_color)
    elif element == "poison":
        # 毒：三颗实心气泡 + 一圈外晕（点太少会被判成空白）
        for offset in (-3, 0, 3):
            d.ellipse([mid + offset - 1, mid - 1 + (frame % 2),
                       mid + offset + 1, mid + 1 + (frame % 2)], fill=element_color)
        d.ellipse([mid - spread, mid - spread, mid + spread, mid + spread],
                  outline=element_color)
    elif element == "wet":
        d.ellipse([mid - spread, mid - spread + 1, mid + spread, mid + spread - 1],
                  fill=element_color)
    else:
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            d.line([(mid, mid), (mid + dx * spread, mid + dy * spread)], fill=body)
    d.point((mid, mid), fill=(255, 255, 255))
    return outline(image)


def build_state(kind: str, state: str, frame: int) -> Image.Image:
    """逐敌种蓄力 / 出手 / 收招帧：围绕本体的招式提示（按招式族换形状）。"""
    size = 20
    image, d = canvas(size, size)
    mid = size // 2
    body = main_color(kind)
    accent = accent_color(kind)
    family = ATTACK_FAMILY.get(kind, "aimed")
    if state == "windup":
        reach = 4 + frame * 2
        if family in ("burst", "homing"):
            d.ellipse([mid - reach, mid - reach, mid + reach, mid + reach],
                      outline=accent)
        elif family in ("aimed", "charge"):
            d.line([(mid, mid), (mid, mid - reach - 3)], fill=accent)
            d.polygon([(mid, mid - reach - 5), (mid + 2, mid - reach - 2),
                       (mid - 2, mid - reach - 2)], fill=accent)
        else:
            d.arc([mid - reach, mid - reach, mid + reach, mid + reach], 200, 340,
                  fill=accent)
        d.rectangle([mid - 2, mid - 2, mid + 1, mid + 1], fill=body)
    elif state == "attack":
        reach = 9 - frame
        if family in ("burst", "homing"):
            for step in range(8):
                angle = math.tau / 8 * step
                d.line([(mid, mid), (mid + math.cos(angle) * reach,
                                     mid + math.sin(angle) * reach)], fill=accent)
        elif family in ("aimed", "charge"):
            d.line([(mid, mid + 3), (mid, mid - reach - 4)], fill=accent)
            d.point((mid, mid - reach - 5), fill=(255, 255, 255))
        else:
            for step in (-1, 1):
                d.line([(mid + step * 2, mid + 3), (mid + step * 5, mid + reach + 2)],
                       fill=accent)
        d.rectangle([mid - 1, mid - 1, mid, mid], fill=body)
    else:  # recovery
        reach = 3 + frame * 2
        d.ellipse([mid - reach, mid - reach, mid + reach, mid + reach], outline=body)
        d.point((mid, mid), fill=lighten(body, 40))
    return outline(image)


def build_warn(kind: str, shape: str) -> Image.Image:
    """逐敌种地面预警形状（line / circle / cross，与 §16.3 一致）。"""
    size = 24
    image, d = canvas(size, size)
    mid = size // 2
    accent = accent_color(kind)
    if shape == "line":
        d.rectangle([mid - 2, 2, mid + 1, size - 3], fill=accent)
        d.polygon([(mid - 4, 2), (mid + 3, 2), (mid, 0)], fill=accent)
    elif shape == "cross":
        d.rectangle([2, mid - 2, size - 3, mid + 1], fill=accent)
        d.rectangle([mid - 2, 2, mid + 1, size - 3], fill=accent)
    else:
        d.ellipse([2, 2, size - 3, size - 3], outline=accent)
        d.ellipse([mid - 3, mid - 3, mid + 2, mid + 2], fill=accent)
    return outline(image)


def build_projectile(kind: str, frame: int) -> Image.Image:
    """逐敌种弹体帧：外形随招式族，颜色随敌种。"""
    size = 10
    image, d = canvas(size, size)
    mid = size // 2
    body = main_color(kind)
    accent = lighten(body, 50)
    family = ATTACK_FAMILY.get(kind, "aimed")
    grow = frame % 2
    if family in ("burst", "homing"):
        d.ellipse([mid - 3 - grow, mid - 3 - grow, mid + 2 + grow, mid + 2 + grow], fill=body)
        d.rectangle([mid - 1, mid - 1, mid, mid], fill=accent)
    elif family in ("aimed", "charge"):
        d.line([(1, mid), (size - 3, mid - 1)], fill=body)
        d.point((size - 2, mid - 1), fill=accent)
    else:
        d.polygon([(mid, 1), (size - 2, mid + 2), (mid, size - 2), (1, mid + 2)], fill=body)
        d.rectangle([mid - 1, mid, mid, mid + 1], fill=accent)
    return outline(image)


def build_region_projectile(kind: str, region: int, ability: str) -> Image.Image:
    """逐敌种逐区域弹体外壳：区域材质 + 招式朝向提示。"""
    size = 12
    image, d = canvas(size, size)
    mid = size // 2
    region_color = REGION_ACCENT[region]
    body = main_color(kind)
    if region == 1:
        d.rectangle([2, mid - 3, size - 3, mid + 2], fill=region_color)
        for x in (4, size - 5):
            d.point((x, mid - 1), fill=(0xFF, 0xE7, 0xB0))
    elif region == 2:
        d.ellipse([2, mid - 4, size - 3, mid + 3], fill=region_color)
        d.arc([3, mid - 3, size - 4, mid + 2], 200, 340, fill=(0xE7, 0xF2, 0xF2))
    else:
        d.polygon([(mid, 1), (size - 3, mid), (mid, size - 2), (2, mid)], fill=region_color)
    d.rectangle([mid - 1, mid - 1, mid, mid], fill=body)
    if ability in ("aimed", "charge"):
        d.line([(size - 3, mid), (size - 1, mid)], fill=region_color)
    elif ability == "slam":
        d.line([(mid, size - 3), (mid, size - 1)], fill=region_color)
    return outline(image)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    data = json.loads((ROOT / "data" / "enemies.json").read_text(encoding="utf-8"))
    kinds = list(data)
    total = 0

    for kind in kinds:
        for element in ELEMENTS:
            for frame in range(4):
                build_hit(kind, element, frame).save(
                    OUT / f"enemy_{kind}_hit_{element}_{frame}.png")
                total += 1
        for region in (1, 2, 3):
            for ability in REGION_ABILITIES:
                build_region_projectile(kind, region, ability).save(
                    OUT / f"enemy_{kind}_{region}_projectile_{ability}.png")
                total += 1

    for kind in ATTACK_FAMILY:
        family = ATTACK_FAMILY[kind]
        attack = FAMILY_PROJECTILE[family]
        for frame in range(4):
            build_state(kind, "windup", frame).save(
                OUT / f"enemy_{kind}_windup_{attack}_{frame}.png")
            build_state(kind, "attack", frame).save(
                OUT / f"enemy_{kind}_attack_{attack}_{frame}.png")
            build_projectile(kind, frame).save(
                OUT / f"enemy_{kind}_proj_{attack}_{frame}.png")
            total += 3
        for frame in range(3):
            build_state(kind, "recovery", frame).save(
                OUT / f"enemy_{kind}_recovery_{attack}_{frame}.png")
            total += 1
        build_warn(kind, FAMILY_SHAPE[family]).save(
            OUT / f"enemy_{kind}_warn_{FAMILY_SHAPE[family]}.png")
        total += 1

    print(f"生成 {total} 张全矩阵敌人资产 → {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
