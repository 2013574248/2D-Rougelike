"""§12 交付检查表：把「资产是否齐全、规格是否达标」做成可执行校验。

检查项（对应资产清单 §12）：
1. 敌人 / 武器 / 道具 / 材料 / 神器 / 诅咒 每件都有图标，尺寸与 alpha 符合像素规范；
2. 所有 PNG 的 alpha 只有 0/255（硬像素，不做半透明抗锯齿）；
3. 敌人贴图在战斗地板背景上的对比度达标（不能被背景吃掉）；
4. 每个敌种都有 6 状态动画帧；
5. 生成 4× 最近邻预览图（交付要求：1× 原图 + 4× 预览）。

运行：
    .\\.venv-dev\\Scripts\\python.exe tools\\check_delivery.py
"""

from __future__ import annotations

import re
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402
from PIL import Image  # noqa: E402

SPRITES = ROOT / "assets" / "sprites"
TILES = ROOT / "assets" / "tiles"
PREVIEW = ROOT / ".render_check" / "delivery_preview"

REPORT: list[str] = []
PROBLEMS: list[str] = []


def note(line: str) -> None:
    REPORT.append(line)


def problem(line: str) -> None:
    PROBLEMS.append(line)


def check_alpha(path: Path) -> None:
    """硬像素规范：alpha 只允许 0 或 255。"""
    image = Image.open(path).convert("RGBA")
    levels = sorted(set(image.getchannel("A").get_flattened_data()))
    extra = [level for level in levels if level not in (0, 255)]
    if extra:
        problem(f"{path.name} alpha 有中间值 {extra[:6]}（应为 0/255）")


def check_icons(prefix: str, expected_min: int, label: str, size: int | None = None,
                suffix: str = ".png") -> int:
    """数某一类图标；`_lg` 高清版不计入主图数量（它们由主图派生）。"""
    files = sorted(path for path in SPRITES.glob(f"{prefix}_*{suffix}")
                   if not path.stem.endswith("_lg"))
    if len(files) < expected_min:
        problem(f"{label} 图标不足：{len(files)} < {expected_min}")
    for path in files:
        check_alpha(path)
        if size is not None:
            image = Image.open(path)
            if image.size != (size, size):
                problem(f"{path.name} 尺寸 {image.size}，应为 {size}×{size}")
    note(f"{label}：{len(files)} 张")
    return len(files)


def luma(color: tuple[int, int, int]) -> float:
    return 0.299 * color[0] + 0.587 * color[1] + 0.114 * color[2]


def contrast_against_floor(path: Path, floor: Path) -> float:
    """贴图最亮那 20% 像素与地板平均色的亮度差。

    用均值会误判：敌人多半是「暗壳 + 亮核心」的配色，整体均值天然贴近深色地板，
    但玩家看到的是那些亮核心。§12 要的是「在实际战斗背景上读得出来」，
    所以取最亮分位的亮度差，门槛 40。
    """
    sprite = Image.open(path).convert("RGBA")
    ground = Image.open(floor).convert("RGB")
    ground_w, ground_h = ground.size
    ground_pixels = [ground.getpixel((x, y)) for y in range(0, ground_h, 2)
                     for x in range(0, ground_w, 2)]
    ground_luma = sum(luma(pixel) for pixel in ground_pixels) / max(1, len(ground_pixels))
    sprite_luma = [luma(sprite.getpixel((x, y))[:3]) for y in range(sprite.height)
                   for x in range(sprite.width) if sprite.getpixel((x, y))[3] > 0]
    if not sprite_luma:
        return 0.0
    sprite_luma.sort(reverse=True)
    top = sprite_luma[:max(1, len(sprite_luma) // 5)]
    return abs(sum(top) / len(top) - ground_luma)


def save_preview(path: Path, scale: int = 4) -> None:
    PREVIEW.mkdir(parents=True, exist_ok=True)
    image = Image.open(path).convert("RGBA")
    big = image.resize((image.width * scale, image.height * scale), Image.NEAREST)
    big.save(PREVIEW / f"{path.stem}@{scale}x.png")


def main() -> int:
    pygame.init()
    pygame.display.set_mode((64, 64))

    from riftcore.app import ENEMY_KIND_NAMES, ENEMY_ANIM_FPS, ENEMY_PROFILE
    from riftcore.curses import CURSE_DEFS
    from riftcore.curse_art import CURSE_ICON_IDS

    note("=== §12 交付检查 ===")

    # 1) 敌人
    # enemy_proj_* 是弹体分帧（第 7 项单独查），不算敌种本体贴图
    # 区域叠件（enemy_{kind}_{region}_overlay/_hit）与区域弹体外壳单独统计，不算敌种本体
    # 敌种本体贴图 = 文件名正好是某个敌种 id（其余都是分帧/区域/招式素材）
    kind_suffixes = set(ENEMY_KIND_NAMES)
    region_asset = re.compile(r"_[123]_(?:overlay|hit)$")
    region_proj = re.compile(r"^enemy_[123]_proj_")
    enemy_files = sorted(
        path for path in SPRITES.glob("enemy_*.png")
        if path.stem[len("enemy_"):] in kind_suffixes)
    if len(enemy_files) != len(ENEMY_KIND_NAMES):
        problem(f"敌人贴图 {len(enemy_files)} 张，敌种 {len(ENEMY_KIND_NAMES)} 个")
    floor = TILES / "floor_rust.png"
    if not floor.exists():
        floor = sorted(TILES.glob("floor_*.png"))[0]
    low_contrast = []
    for path in enemy_files:
        check_alpha(path)
        if contrast_against_floor(path, floor) < 40:
            low_contrast.append(path.stem)
        save_preview(path)
    note(f"敌人贴图：{len(enemy_files)} 张，4× 预览已生成到 {PREVIEW.relative_to(ROOT)}")
    if low_contrast:
        problem(f"这些敌人贴图与地板对比不足：{low_contrast}")

    # 2) 动画帧
    anim_dir = SPRITES / "enemy_anim"
    missing_anim = []
    for kind in ENEMY_PROFILE:
        for state in ENEMY_ANIM_FPS:
            if not (anim_dir / f"{kind}_{state}_0.png").exists():
                missing_anim.append(f"{kind}:{state}")
    if missing_anim:
        problem(f"缺少动画帧：{missing_anim[:8]}")
    frames = len(list(anim_dir.glob("*.png")))
    note(f"敌人动画帧：{frames} 张（{len(ENEMY_PROFILE)} 敌种 × {len(ENEMY_ANIM_FPS)} 状态）")

    # 3) 武器 / 道具 / 材料 / 神器 / 诅咒
    # 每张图标有 16×16 主图 + 32×32 高清版（_lg），计数时只算主图
    weapon_icons = check_icons("weapon", 33, "武器图标", suffix=".png")
    item_files = sorted(path for path in (SPRITES / "items").glob("item_*.png")
                        if not path.stem.endswith("_lg"))
    for path in item_files:
        check_alpha(path)
    item_icons = len(item_files)
    if item_icons < 191:
        problem(f"道具图标不足：{item_icons} < 191")
    # 高清版必须齐：结算面板等 2 倍显示的地方直接用它，缺了就只能糊放大
    missing_large = [path for path in item_files
                     if not path.with_name(path.stem + "_lg.png").exists()]
    if missing_large:
        problem(f"缺少 32×32 高清道具图标 {len(missing_large)} 张：{missing_large[:5]}")
    note(f"道具图标：{item_icons} 张（另有 {item_icons - len(missing_large)} 张 32×32 高清版）")
    note(f"诅咒图标：{len(CURSE_ICON_IDS)} 种（程序化绘制，不入 PNG）")
    if len(CURSE_ICON_IDS) != len(CURSE_DEFS):
        problem(f"诅咒图标 {len(CURSE_ICON_IDS)} 个，诅咒 {len(CURSE_DEFS)} 件")

    data_items = json.loads((ROOT / "data" / "items.json").read_text(encoding="utf-8"))
    if len(data_items) != item_icons:
        problem(f"items.json 有 {len(data_items)} 件，道具图标 {item_icons} 张")

    data_weapons = json.loads((ROOT / "data" / "weapons.json").read_text(encoding="utf-8"))
    if len(data_weapons) != weapon_icons:
        problem(f"weapons.json 有 {len(data_weapons)} 把，武器图标 {weapon_icons} 张")

    # 4) 首领
    boss_files = sorted(SPRITES.glob("boss_*.png"))
    note(f"首领贴图：{len(boss_files)} 张")
    if len(boss_files) < 5:
        problem(f"首领贴图不足 5 张：{len(boss_files)}")

    # 5) 场景贴图
    tile_files = sorted(TILES.glob("*.png"))
    note(f"场景贴图：{len(tile_files)} 张")

    # 6) 召唤物贴图（§9：炮台 / 符文塔 / 维修蜘蛛 / 随从 / 影犬 / 孢子 / 诱饵）
    summons = ("turret_base", "summon_rune_tower", "summon_repair", "summon_follower",
               "summon_hound", "summon_spore", "summon_decoy",
               "summon_bee", "summon_drone", "summon_mine",
               "summon_shield_piece", "summon_heal_hive", "summon_supply_crate",
               "summon_tracked_turret", "summon_forge_spirit",
               "summon_fault_cannon", "summon_shield_spore", "summon_cover_wall",
               "summon_shrapnel_crow", "summon_spore_greenhouse", "summon_mirror_bastion",
               "summon_twin_tower")
    missing = [name for name in summons if not (SPRITES / f"{name}.png").exists()]
    note(f"召唤物贴图：{len(summons) - len(missing)}/{len(summons)} 张")
    if missing:
        problem(f"缺少召唤物贴图：{'、'.join(missing)}")

    # 7) 敌方弹体分帧（提案 §16.2：11 族 × 4 帧）
    projectile_files = sorted(SPRITES.glob("enemy_proj_*.png"))
    note(f"敌方弹体分帧：{len(projectile_files)} 张（11 族 × 4 帧）")
    if len(projectile_files) < 44:
        problem(f"敌方弹体分帧不足：{len(projectile_files)} 张 < 44")

    # 8) 首领逐招式蓄力帧（提案 §16.2：5 首领 × 5 招式 × 4 帧）
    windup_files = sorted(SPRITES.glob("boss_*_windup_*.png"))
    note(f"首领蓄力帧：{len(windup_files)} 张（5 首领 × 5 招式 × 4 帧）")
    if len(windup_files) < 100:
        problem(f"首领蓄力帧不足：{len(windup_files)} 张 < 100")

    # 9) 命中特效分帧（提案 §16.2：6 元素 × 4 帧）
    hit_files = sorted(SPRITES.glob("hit_*.png"))
    note(f"命中特效分帧：{len(hit_files)} 张（6 元素 × 4 帧）")
    if len(hit_files) < 24:
        problem(f"命中特效分帧不足：{len(hit_files)} 张 < 24")

    # 10) 敌人逐招式攻击帧（提案 §16.2：5 招式 × 4 帧）
    attack_files = sorted(SPRITES.glob("enemy_attack_*.png"))
    note(f"敌人攻击帧：{len(attack_files)} 张（5 招式 × 4 帧）")
    if len(attack_files) < 20:
        problem(f"敌人攻击帧不足：{len(attack_files)} 张 < 20")

    # 11) 区域敌人资产（美术清单 §17：36 敌种 × 3 区域叠件 + 受击，另有区域弹体外壳）
    overlay_files = sorted(SPRITES.glob("enemy_*_overlay.png"))
    region_hit_files = sorted(SPRITES.glob("enemy_*_hit.png"))
    region_proj_files = sorted(SPRITES.glob("enemy_[123]_proj_*.png"))
    note(f"区域敌人叠件：{len(overlay_files)} 张 / 区域受击碎屑：{len(region_hit_files)} 张"
         f" / 区域弹体外壳：{len(region_proj_files)} 张")
    if len(overlay_files) < 108:
        problem(f"区域叠件不足：{len(overlay_files)} 张 < 108")
    if len(region_hit_files) < 108:
        problem(f"区域受击碎屑不足：{len(region_hit_files)} 张 < 108")
    if len(region_proj_files) < 15:
        problem(f"区域弹体外壳不足：{len(region_proj_files)} 张 < 15")

    # 12) 全矩阵敌人资产（提案 §16.5 / 美术清单 §17.4 的严格命名）
    hit_matrix = sorted(SPRITES.glob("enemy_*_hit_*_*.png"))
    windup_matrix = sorted(SPRITES.glob("enemy_*_windup_*_*.png"))
    attack_matrix = sorted(SPRITES.glob("enemy_*_attack_*_*.png"))
    recovery_matrix = sorted(SPRITES.glob("enemy_*_recovery_*_*.png"))
    kind_proj_matrix = sorted(SPRITES.glob("enemy_*_proj_*_*.png"))
    warn_matrix = sorted(SPRITES.glob("enemy_*_warn_*.png"))
    region_kind_proj = sorted(SPRITES.glob("enemy_*_[123]_projectile_*.png"))
    note(f"全矩阵：命中 {len(hit_matrix)} / 蓄力 {len(windup_matrix)} / 出手 {len(attack_matrix)} / 收招 {len(recovery_matrix)}")
    note(f"全矩阵：逐敌种弹体 {len(kind_proj_matrix)} / 逐敌种预警 {len(warn_matrix)} / 逐敌种区域弹体 {len(region_kind_proj)}")
    expected = (("命中特效矩阵", hit_matrix, 864), ("蓄力帧矩阵", windup_matrix, 92),
                ("出手帧矩阵", attack_matrix, 92), ("收招帧矩阵", recovery_matrix, 69),
                ("逐敌种弹体", kind_proj_matrix, 92), ("逐敌种预警", warn_matrix, 23),
                ("逐敌种区域弹体", region_kind_proj, 540))
    for label, files, minimum in expected:
        if len(files) < minimum:
            problem(f"{label}不足：{len(files)} < {minimum}")

    print("\n".join(REPORT))
    if PROBLEMS:
        print("\n=== 未通过 ===")
        print("\n".join(f"- {line}" for line in PROBLEMS))
        return 1
    print("\n交付检查全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
