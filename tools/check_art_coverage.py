"""美术资产全覆盖自检：缺图 / 空白图 / 撞图 / 悬空引用 一次性扫出来。

为什么要这个脚本：玩家反馈「四相晶核还没有贴图」，实际上文件与像素都在，
问题是九件材料画得几乎一样（相似度 0.95），在 16px 下等于没画。
所以这里除了检查「有没有图」，还要检查「像不像同一个图」。

检查项
1. 道具 / 武器（16px + 32px 高清）/ 敌种 / 首领 / 场景 / 属性图标 是否齐全；
2. 每张图是否有足够墨迹（不是一张全透明 PNG）；
3. 同类图标之间是否撞脸（位置敏感 Jaccard ≥ 阈值即报告）；
4. 程序化图标（材料 / 神器 / 诅咒）是否非空、是否互相撞脸；
5. 武器引用的弹体键是否在 `BULLET_LIBRARY` 里（悬空引用 = 看不到弹体）。

用法：
    .\\.venv-dev\\Scripts\\python.exe tools\\check_art_coverage.py
返回值：发现问题时非 0。
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pygame  # noqa: E402

pygame.init()
pygame.display.set_mode((320, 180))

import riftcore.curse_art as curse_art  # noqa: E402
import riftcore.special_art as special_art  # noqa: E402
from riftcore.app import (  # noqa: E402
    ENEMY_ATTACK_FAMILY,
    FAMILY_PROJECTILE,
    FAMILY_WARN_SHAPE,
    BOSS_WINDUP_ABILITIES,
    BOSS_WINDUP_FRAMES,
    BOSS_WINDUP_SPRITES,
    BULLET_LIBRARY,
    ENEMY_KIND_NAMES,
    ENEMY_PROFILE,
    ENEMY_ATTACK_ABILITIES,
    ENEMY_ATTACK_FRAMES,
    ENEMY_PROJECTILE_ARTS,
    ENEMY_PROJ_FRAMES,
    HIT_ELEMENTS,
    HIT_FRAMES,
    SPECIAL_SPECS,
)
from riftcore.curses import CURSE_DEFS  # noqa: E402

SPRITES = ROOT / "assets" / "sprites"
SIMILARITY_LIMIT = 0.90          # 超过这个相似度就算「撞脸」
MIN_ITEM_INK = 40                # 16×16 图标至少要有这么多不透明像素
MIN_PROJECTILE_INK = 16          # 8×8 弹体帧：只要不是几乎全空就算有内容


def ink(surface: pygame.Surface) -> int:
    return sum(1 for x in range(surface.get_width()) for y in range(surface.get_height())
               if surface.get_at((x, y))[3] > 0)


def pixel_signature(surface: pygame.Surface, quant: int = 24) -> frozenset:
    """位置敏感签名：同一像素位置上颜色也接近才算像。"""
    width, height = surface.get_size()
    return frozenset(
        (x, y, surface.get_at((x, y))[0] // quant, surface.get_at((x, y))[1] // quant,
         surface.get_at((x, y))[2] // quant)
        for y in range(height) for x in range(width)
        if surface.get_at((x, y))[3] > 60)


def similarity(sig_a: frozenset, sig_b: frozenset) -> float:
    if not sig_a or not sig_b:
        return 0.0
    return len(sig_a & sig_b) / len(sig_a | sig_b)


def check_file(path: Path, label: str, minimum: int, problems: list[str]
               ) -> pygame.Surface | None:
    if not path.exists():
        problems.append(f"缺文件：{label}（{path.relative_to(ROOT)}）")
        return None
    surface = pygame.image.load(str(path))
    count = ink(surface)
    if count < minimum:
        problems.append(f"接近空白：{label}（不透明像素 {count} < {minimum}）")
    return surface


def check_duplicates(named: dict[str, pygame.Surface], label: str,
                     problems: list[str]) -> None:
    signatures = {name: pixel_signature(surface) for name, surface in named.items()}
    keys = list(signatures)
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            value = similarity(signatures[keys[i]], signatures[keys[j]])
            if value >= SIMILARITY_LIMIT:
                problems.append(
                    f"撞脸：{label}「{keys[i]}」与「{keys[j]}」相似度 {value:.2f}"
                    f"（≥{SIMILARITY_LIMIT} 在 16px 下等于同一张图）")


def run() -> list[str]:
    problems: list[str] = []

    # --- 道具：16px 主图 + 32px 高清图 ---
    items = json.loads((ROOT / "data" / "items.json").read_text(encoding="utf-8"))
    item_surfaces: dict[str, pygame.Surface] = {}
    for item_id, definition in items.items():
        name = str(definition.get("name", item_id))
        surface = check_file(SPRITES / "items" / f"item_{item_id}.png",
                             f"道具 {name}", MIN_ITEM_INK, problems)
        if surface is not None:
            item_surfaces[name] = surface
        if not (SPRITES / "items" / f"item_{item_id}_lg.png").exists():
            problems.append(f"缺高清道具图：{name}（item_{item_id}_lg.png）")
    check_duplicates(item_surfaces, "道具", problems)

    # --- 武器：图标 + 弹体引用 ---
    weapons = json.loads((ROOT / "data" / "weapons.json").read_text(encoding="utf-8"))
    weapon_surfaces: dict[str, pygame.Surface] = {}
    for weapon_id, definition in weapons.items():
        name = str(definition.get("name", weapon_id))
        surface = check_file(SPRITES / f"weapon_{weapon_id}.png", f"武器 {name}",
                             MIN_ITEM_INK, problems)
        if surface is not None:
            weapon_surfaces[name] = surface
        if not (SPRITES / f"weapon_{weapon_id}_lg.png").exists():
            problems.append(f"缺高清武器图：{name}（weapon_{weapon_id}_lg.png）")
        bullet = str(definition.get("bullet", ""))
        if bullet and bullet not in BULLET_LIBRARY:
            problems.append(f"武器 {name} 引用了未定义的弹体 `{bullet}`（弹体会画不出来）")
    check_duplicates(weapon_surfaces, "武器", problems)

    # --- 敌种 / 首领 / 场景 / 属性图标 ---
    for kind in ENEMY_PROFILE:
        check_file(SPRITES / f"enemy_{kind}.png",
                   f"敌人 {ENEMY_KIND_NAMES.get(kind, kind)}", MIN_ITEM_INK, problems)
    for boss in ("furnace", "tide", "hive", "mirror", "final"):
        check_file(SPRITES / f"boss_{boss}.png", f"首领 {boss}", 200, problems)
    summon_surfaces: dict[str, pygame.Surface] = {}
    for name in ("turret_base", "portal_gate", "summon_hound", "summon_rune_tower",
                 "summon_repair", "summon_follower", "summon_spore", "summon_decoy",
                 "summon_bee", "summon_drone", "summon_mine",
                 "summon_shield_piece", "summon_heal_hive", "summon_supply_crate",
                 "summon_tracked_turret", "summon_forge_spirit",
                 "summon_fault_cannon", "summon_shield_spore", "summon_cover_wall",
                 "summon_shrapnel_crow", "summon_spore_greenhouse",
                 "summon_mirror_bastion", "summon_twin_tower"):
        surface = check_file(SPRITES / f"{name}.png", f"召唤物 {name}",
                             MIN_ITEM_INK, problems)
        if surface is not None:
            summon_surfaces[name] = surface
    check_duplicates(summon_surfaces, "召唤物", problems)
    # --- 敌人逐招式攻击帧（提案 §16.2）：5 招式 × 4 帧 ---
    for ability in ENEMY_ATTACK_ABILITIES:
        for frame in range(ENEMY_ATTACK_FRAMES):
            check_file(SPRITES / f"enemy_attack_{ability}_{frame}.png",
                       f"敌人攻击 {ability} 第 {frame} 帧", MIN_PROJECTILE_INK, problems)
    # --- 命中特效分帧（提案 §16.2）：6 元素 × 4 帧 ---
    for element in HIT_ELEMENTS:
        for frame in range(HIT_FRAMES):
            check_file(SPRITES / f"hit_{element}_{frame}.png",
                       f"命中特效 {element} 第 {frame} 帧", MIN_PROJECTILE_INK, problems)
    # --- 首领逐招式蓄力帧（提案 §16.2）：5 首领 × 5 招式 × 4 帧 ---
    boss_windup_surfaces: dict[str, pygame.Surface] = {}
    for sprite in BOSS_WINDUP_SPRITES:
        for ability in BOSS_WINDUP_ABILITIES:
            for frame in range(BOSS_WINDUP_FRAMES):
                name = f"{sprite}_windup_{ability}_{frame}.png"
                surface = check_file(SPRITES / name, f"首领蓄力 {sprite}/{ability} 第 {frame} 帧",
                                     MIN_ITEM_INK, problems)
                if surface is not None:
                    boss_windup_surfaces[name] = surface
    # --- 敌方弹体分帧（提案 §16.2）：每族 4 帧，缺一帧就点名 ---
    projection_surfaces: dict[str, pygame.Surface] = {}
    for art in sorted(ENEMY_PROJECTILE_ARTS):
        for frame in range(ENEMY_PROJ_FRAMES):
            name = f"enemy_proj_{art}_{frame}.png"
            surface = check_file(SPRITES / name, f"敌方弹体 {art} 第 {frame} 帧",
                                 MIN_PROJECTILE_INK, problems)
            if surface is not None:
                projection_surfaces[name] = surface
    # --- 全矩阵敌人资产（提案 §16.5 / §17.4 的严格命名） ---
    hit_matrix_count = 0
    for kind in ENEMY_PROFILE:
        for element in HIT_ELEMENTS:
            for frame in range(HIT_FRAMES):
                if check_file(SPRITES / f"enemy_{kind}_hit_{element}_{frame}.png",
                              f"命中矩阵 {kind}/{element} 第{frame}帧",
                              MIN_PROJECTILE_INK, problems) is not None:
                    hit_matrix_count += 1
    if hit_matrix_count < 864:
        problems.append(f"命中矩阵不足：{hit_matrix_count} < 864")
    for kind, ability in ENEMY_ATTACK_FAMILY.items():
        attack = FAMILY_PROJECTILE.get(ability, "bolt")
        for frame in range(4):
            check_file(SPRITES / f"enemy_{kind}_windup_{attack}_{frame}.png",
                       f"逐敌种蓄力 {kind} 第{frame}帧", MIN_PROJECTILE_INK, problems)
            check_file(SPRITES / f"enemy_{kind}_attack_{attack}_{frame}.png",
                       f"逐敌种出手 {kind} 第{frame}帧", MIN_PROJECTILE_INK, problems)
            check_file(SPRITES / f"enemy_{kind}_proj_{attack}_{frame}.png",
                       f"逐敌种弹体 {kind} 第{frame}帧", MIN_PROJECTILE_INK, problems)
        for frame in range(3):
            check_file(SPRITES / f"enemy_{kind}_recovery_{attack}_{frame}.png",
                       f"逐敌种收招 {kind} 第{frame}帧", MIN_PROJECTILE_INK, problems)
        check_file(SPRITES / f"enemy_{kind}_warn_{FAMILY_WARN_SHAPE.get(ability, 'circle')}.png",
                   f"逐敌种预警 {kind}", MIN_PROJECTILE_INK, problems)
        for region in (1, 2, 3):
            for region_ability in ("burst", "aimed", "homing", "slam", "charge"):
                check_file(SPRITES / f"enemy_{kind}_{region}_projectile_{region_ability}.png",
                           f"逐敌种区域弹体 {kind}/{region}/{region_ability}",
                           MIN_PROJECTILE_INK, problems)

    # --- 区域敌人资产（美术清单 §17）：每敌种三区域叠件必须彼此可辨 ---
    for kind in ENEMY_PROFILE:
        region_surfaces: dict[str, pygame.Surface] = {}
        for region in (1, 2, 3):
            for suffix in ("overlay", "hit"):
                surface = check_file(SPRITES / f"enemy_{kind}_{region}_{suffix}.png",
                                     f"区域敌人 {kind} 第{region}区 {suffix}",
                                     MIN_PROJECTILE_INK, problems)
                if surface is not None and suffix == "overlay":
                    region_surfaces[str(region)] = surface
        if len(region_surfaces) == 3:
            signatures = {region: pixel_signature(surface)
                          for region, surface in region_surfaces.items()}
            # 三个区域的叠件必须彼此不同（用相似度阈值，不是要求完全不同）
            for region in ("1", "2"):
                other = "2" if region == "1" else "3"
                if similarity(signatures[region], signatures[other]) > 0.92:
                    problems.append(
                        f"区域叠件不可辨：{kind} 第{region}区与第{other}区几乎一样")
    for region in (1, 2, 3):
        for ability in ("burst", "aimed", "homing", "slam", "charge"):
            check_file(SPRITES / f"enemy_{region}_proj_{ability}.png",
                       f"区域弹体外壳 {region}/{ability}", MIN_PROJECTILE_INK, problems)

    for name in ("station_forge", "station_merchant", "station_rest", "station_spring",
                 "station_pedestal_common", "station_pedestal_rare",
                 "station_pedestal_legendary", "icon_coin", "icon_exp"):
        check_file(SPRITES / f"{name}.png", f"场景 {name}", MIN_ITEM_INK, problems)
    stat_surfaces: dict[str, pygame.Surface] = {}
    for stat in ("damage", "attack_speed", "move_speed", "max_health", "crit_chance",
                 "crit_damage", "dodge_cooldown", "pickup_range", "knockback",
                 "element_power", "luck", "heal"):
        surface = check_file(SPRITES / f"stat_{stat}.png", f"属性图标 {stat}", 20, problems)
        if surface is not None:
            stat_surfaces[stat] = surface
    check_duplicates(stat_surfaces, "属性图标", problems)

    # --- 程序化：材料 / 神器 / 诅咒 ---
    material_surfaces: dict[str, pygame.Surface] = {}
    for material in special_art.MATERIAL_FAMILY:
        icon = special_art.material_icon(material)
        count = ink(icon)
        if count < MIN_ITEM_INK:
            problems.append(f"材料图标接近空白：{material}（{count} 像素）")
        material_surfaces[material] = icon
    check_duplicates(material_surfaces, "材料图标", problems)

    artifact_surfaces: dict[str, pygame.Surface] = {}
    for name in SPECIAL_SPECS:
        icon = special_art.special_icon(name)
        if ink(icon) < MIN_ITEM_INK:
            problems.append(f"神器图标接近空白：{name}")
        artifact_surfaces[name] = icon
    check_duplicates(artifact_surfaces, "神器图标", problems)

    curse_surfaces: dict[str, pygame.Surface] = {}
    for curse_id, definition in CURSE_DEFS.items():
        icon = curse_art.curse_icon(curse_id)
        if ink(icon) < 20:
            problems.append(f"诅咒图标接近空白：{definition.name if hasattr(definition, 'name') else curse_id}")
        curse_surfaces[curse_id] = icon
    check_duplicates(curse_surfaces, "诅咒图标", problems)

    return problems


def main() -> int:
    problems = run()
    print("=== 美术资产覆盖自检 ===")
    if problems:
        print(f"发现 {len(problems)} 个问题：")
        for line in problems:
            print("  -", line)
        return 1
    print("全部通过：无缺图、无空白图、无撞脸、无悬空弹体引用")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
