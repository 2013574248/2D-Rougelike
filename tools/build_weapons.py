"""按策划案 §6（新文档）重建武器表。

文档格式：基础伤害 / 冷却 / 射程(米) / 击退。
本引擎口径：damage = 12 × damage_scale；interval = 0.65 / interval_scale；range = 米 × 32px。
多段武器（如 9×3）按「单发伤害 × 段数」折算总伤害预算。

召唤/炮台/建筑类武器按文档要求**移出武器池**，转为道具。
"""
import io
import json
from pathlib import Path

PIXELS_PER_METER = 32.0
BASE_DAMAGE = 12.0
BASE_INTERVAL = 0.65

# (id, 名称, 类别, 元素, 稀有度, 单发伤害, 段数, 冷却, 射程米, 击退)
WEAPONS = [
    # ---- 近战 10 ----
    ("rune_sword", "旧式符文剑", "melee", "none", "common", 18, 1, 0.75, 1.6, 1.0),
    ("chain_blade", "链刃", "melee", "none", "uncommon", 9, 3, 1.2, 3.2, 0.4),
    ("shock_hammer", "震荡锤", "melee", "none", "rare", 32, 1, 1.7, 1.8, 2.2),
    ("rail_lance", "轨道长枪", "melee", "none", "uncommon", 24, 1, 1.3, 2.4, 1.4),
    ("mag_knuckle", "磁轨拳刃", "melee", "none", "common", 14, 3, 0.95, 1.5, 0.6),
    ("pulse_scythe", "脉冲战镰", "melee", "none", "rare", 22, 1, 1.5, 2.2, 1.2),
    ("quake_drill", "震地钻锥", "melee", "none", "rare", 26, 1, 1.4, 2.8, 1.0),
    ("prism_shield", "回旋棱盾", "melee", "none", "epic", 12, 4, 1.6, 2.0, 0.5),
    ("frost_twin", "霜轨双刃", "melee", "ice", "uncommon", 10, 2, 0.7, 1.5, 0.3),
    ("ember_chain", "余烬链锤", "melee", "fire", "rare", 20, 2, 1.45, 2.4, 1.5),
    # ---- 远程 12 ----
    ("repeater_crossbow", "连发弩", "ranged", "none", "common", 8, 3, 1.35, 9.0, 0.3),
    ("coil_cannon", "线圈手炮", "ranged", "none", "uncommon", 20, 1, 0.9, 8.0, 0.7),
    ("rail_needle", "轨道针枪", "ranged", "none", "rare", 13, 1, 0.8, 11.0, 0.2),
    ("homing_marker", "诱导雷标", "ranged", "lightning", "epic", 7, 4, 2.4, 8.0, 0.1),
    ("quantum_bolt", "量子缝隙弩", "ranged", "none", "rare", 11, 2, 0.95, 9.0, 0.3),
    ("reflect_prism", "反射棱镜炮", "ranged", "none", "epic", 19, 1, 1.25, 9.5, 0.8),
    ("zero_ice_nail", "零点冰钉", "ranged", "ice", "uncommon", 9, 1, 0.75, 10.0, 0.2),
    ("magstorm_sower", "磁暴撒播器", "ranged", "lightning", "rare", 5, 5, 1.6, 7.0, 0.2),
    ("rail_grapple", "轨道钩索枪", "ranged", "none", "uncommon", 7, 1, 1.1, 8.5, 1.8),
    ("phase_nailgun", "相位钉枪", "ranged", "arcane", "epic", 6, 1, 0.6, 10.5, 0.1),
    ("flux_sprayer", "熔蚀喷射枪", "ranged", "fire", "rare", 4, 5, 1.0, 5.0, 0.2),
    ("echo_rangefinder", "回声测距弩", "ranged", "none", "uncommon", 10, 1, 1.0, 9.5, 0.3),
    # ---- 法术 9（文档标注 12，但表内去重后为 9 把）----
    ("ember_staff", "炉火法杖", "spell", "fire", "common", 16, 1, 1.0, 7.0, 0.4),
    ("frost_codex", "霜纹典籍", "spell", "ice", "uncommon", 10, 2, 1.6, 7.0, 0.1),
    ("acid_still", "酸雾蒸馏器", "spell", "poison", "rare", 6, 5, 2.0, 6.0, 0.2),
    ("arcane_prism", "奥术棱镜", "spell", "arcane", "epic", 15, 1, 1.2, 9.0, 0.2),
    ("star_arc", "星弧投射器", "spell", "arcane", "rare", 17, 1, 1.35, 8.5, 0.4),
    ("tide_vial", "潮汐棱瓶", "spell", "wet", "uncommon", 8, 2, 1.5, 7.0, 0.1),
    ("arc_dial", "电枢咒盘", "spell", "lightning", "rare", 18, 1, 1.7, 8.0, 0.3),
    ("corrode_hive", "蚀界蜂巢", "spell", "poison", "epic", 7, 3, 1.8, 7.5, 0.2),
    ("slow_star_seed", "缓释星种", "spell", "arcane", "rare", 14, 1, 2.1, 8.0, 0.1),
    # 之前漏掉的两把法术武器（策划案 §6 武器表内）
    ("vortex_sigil", "涡流定身符", "spell", "wet", "uncommon", 7, 2, 1.6, 6.5, 0.1),
    ("delay_thunder_ring", "延迟雷环", "spell", "lightning", "rare", 12, 2, 1.7, 7.5, 0.2),
]

# 文档要求移出武器池的召唤类，转为道具
MOVED_TO_ITEMS = {
    "hunt_swarm_pod": {"name": "追猎蜂群舱", "rarity": "epic",
                       "effects": {"room_turret": 1, "split": 1}},
    "stasis_pylon": {"name": "凝滞力场桩", "rarity": "rare",
                     "effects": {"slow_field": 1.0}},
    "mirror_turret": {"name": "镜像炮台", "rarity": "rare",
                      "effects": {"room_turret": 1, "echo_pulse": 1}},
    "sprout_hatchery": {"name": "灵芽孵化器", "rarity": "epic",
                        "effects": {"heal_spore": 1, "heal_on_kill": 1.0}},
    "sunder_pylon": {"name": "断界电塔", "rarity": "epic",
                     "effects": {"chain_hit": 1.0, "element_power": 0.1}},
    "beacon_turret": {"name": "信标炮塔", "rarity": "common",
                      "effects": {"room_turret": 1}},
    "orbit_relay": {"name": "环轨中继器", "rarity": "rare",
                    "effects": {"orbit_shard": 1, "element_power": 0.08}},
}


def build_weapon(entry: tuple) -> dict[str, object]:
    weapon_id, name, tag, element, rarity, damage, hits, cooldown, reach_m, knockback = entry
    total_damage = damage * hits
    return {
        "name": name,
        "tag": tag,
        # 元素是法术的副标签；非法术武器元素一律 none（文档：元素不改变主流派）
        "element": element if tag == "spell" or element in ("ice", "fire", "lightning", "arcane")
                   else "none",
        "rarity": rarity,
        "damage_scale": round(total_damage / BASE_DAMAGE, 3),
        "interval_scale": round(BASE_INTERVAL / cooldown, 3),
        "range": round(reach_m * PIXELS_PER_METER, 1),
        # 文档的击退值，供后续接入击退强度
        "knockback": knockback,
        "hits": hits,
    }


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    weapons: dict[str, dict[str, object]] = {}
    for entry in WEAPONS:
        weapons[entry[0]] = build_weapon(entry)

    (root / "data" / "weapons.json").write_text(
        json.dumps(weapons, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    # 召唤类转入道具
    item_path = root / "data" / "items.json"
    items = json.loads(item_path.read_text(encoding="utf-8"))
    added = 0
    for item_id, definition in MOVED_TO_ITEMS.items():
        if item_id not in items:
            items[item_id] = definition
            added += 1
    item_path.write_text(json.dumps(items, ensure_ascii=False, indent=1) + "\n",
                         encoding="utf-8")

    from collections import Counter
    counts = Counter(w["tag"] for w in weapons.values())
    print(f"武器 {len(weapons)} 把：{dict(counts)}")
    print(f"新增道具 {added} 件（召唤类移出武器池），道具总数 {len(items)}")


if __name__ == "__main__":
    main()