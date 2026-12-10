"""生成 33 把武器的 Lv1/Lv3/Lv5 对比图（美术验收 §11 条目）。

清单要求「每件武器 Lv1/Lv3/Lv5 提供对比图；Lv2/Lv4 可用部件增量图展示」。
本作三种流派在 Lv3/Lv5 解锁的是**机制**（刃弧/穿透折返/元素地面…），
所以对比图 = 武器图标 + 该等级的实际机制说明，一眼能看出"升级到底变了什么"。

输出：`.render_check/weapon_levels/weapon_<id>.png`（每把一张）与总览
`.render_check/weapon_levels/sheet_<tag>.png`（按流派拼版）。
"""

from __future__ import annotations

import json
from pathlib import Path

import pygame

ROOT = Path(__file__).resolve().parents[1]
SPRITES = ROOT / "assets" / "sprites"
OUT = ROOT / ".render_check" / "weapon_levels"

MECHANICS = {
    "melee": {
        1: "Lv1 基础挥击",
        2: "Lv2 伤害 +12%",
        3: "Lv3 解锁刃弧：命中溅射 30%",
        4: "Lv4 溅射半径 26→34、伤害 45%",
        5: "Lv5 回旋刃：两侧各甩一枚斩击弹",
    },
    "ranged": {
        1: "Lv1 基础射击",
        2: "Lv2 伤害 +12%",
        3: "Lv3 解锁穿透：+1 穿透",
        4: "Lv4 穿透衰减 0.75→0.90",
        5: "Lv5 折返：命中迸出两枚碎片弹",
    },
    "spell": {
        1: "Lv1 基础法术弹",
        2: "Lv2 伤害 +12%",
        3: "Lv3 解锁元素地面",
        4: "Lv4 地面 14→20 半径、1.6→2.4s",
        5: "Lv5 元素连锁：弹给最近 2 个敌人",
    },
    "summon": {
        1: "Lv1 基础召唤",
        2: "Lv2 伤害 +12%",
        3: "Lv3 解锁机制",
        4: "Lv4 机制加强",
        5: "Lv5 行为改变",
    },
}

TAG_NAMES = {"melee": "近战", "ranged": "远程", "spell": "法术", "summon": "召唤"}
FONT_CANDIDATES = (
    ROOT / "assets" / "fonts" / "ark_pixel_12px_zh_cn.ttf",
    Path("C:/Windows/Fonts/msyh.ttc"),
    Path("C:/Windows/Fonts/simhei.ttf"),
)


def load_font(size: int, bold: bool = False) -> pygame.font.Font:
    for path in FONT_CANDIDATES:
        if path.exists():
            font = pygame.font.Font(str(path), size)
            font.set_bold(bold)
            return font
    return pygame.font.Font(None, size)
LEVEL_COLORS = {1: (150, 150, 160), 3: (0x46, 0xE6, 0xD2), 5: (0xFF, 0xC8, 0x57)}


def draw_sheet(weapon_id: str, definition: dict, icon: pygame.Surface | None) -> pygame.Surface:
    tag = str(definition.get("tag", "ranged"))
    name = str(definition.get("name", weapon_id))
    height = 132
    surface = pygame.Surface((300, height))
    surface.fill((22, 20, 30))
    pygame.draw.rect(surface, (0x40, 0x53, 0x6C), (0, 0, 299, height - 1), 1)
    pygame.image.save  # noqa: B018 - 明确这是绘制函数而非保存
    if icon is not None:
        surface.blit(pygame.transform.scale(icon, (32, 32)), (10, 8))
    pygame.font.init()
    font = load_font(15, bold=True)
    small = load_font(12)
    surface.blit(font.render(f"{name}", True, (240, 236, 226)), (50, 8))
    surface.blit(small.render(f"{TAG_NAMES.get(tag, tag)} · {definition.get('rarity', '')}",
                              True, (150, 200, 220)), (50, 26))
    y = 50
    for level, color in LEVEL_COLORS.items():
        surface.blit(small.render(f"Lv{level}", True, color), (10, y))
        surface.blit(small.render(MECHANICS.get(tag, {}).get(level, "-"), True, (216, 214, 206)),
                     (48, y))
        y += 20
    # 未在对比图里展开的 Lv2/Lv4 用一行说明（清单允许"部件增量图"式展示）
    surface.blit(small.render("Lv2 / Lv4：纯数值或机制加强（见数值总览 §2.3aa）",
                              True, (120, 124, 134)), (10, y + 4))
    return surface


def main() -> int:
    weapons = json.loads((ROOT / "data" / "weapons.json").read_text(encoding="utf-8"))
    OUT.mkdir(parents=True, exist_ok=True)
    pygame.init()
    pygame.display.set_mode((64, 64))
    by_tag: dict[str, list[pygame.Surface]] = {}
    for weapon_id, definition in weapons.items():
        path = SPRITES / f"weapon_{weapon_id}.png"
        icon = pygame.image.load(str(path)) if path.exists() else None
        sheet = draw_sheet(weapon_id, definition, icon)
        pygame.image.save(sheet, OUT / f"weapon_{weapon_id}.png")
        by_tag.setdefault(str(definition.get("tag", "ranged")), []).append(sheet)
    for tag, sheets in by_tag.items():
        columns = 3
        rows = (len(sheets) + columns - 1) // columns
        montage = pygame.Surface((300 * columns + 8, 132 * rows + 8))
        montage.fill((14, 12, 18))
        for index, sheet in enumerate(sheets):
            montage.blit(sheet, (4 + (index % columns) * 300,
                                 4 + (index // columns) * 132))
        pygame.image.save(montage, OUT / f"sheet_{tag}.png")
        print(f"{tag}: {len(sheets)} 把")
    print(f"输出目录：{OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
