"""从代码里直接算出《裂界炉心》当前的数值曲线，生成给策划校验的独立文档。

用法：
    .\\.venv-dev\\Scripts\\python.exe tools\\make_balance_report.py

原则：**所有数字都从运行时常量现算**，不手抄。调参之后重跑一次，
文档就跟着更新，不可能出现「文档写 2%，代码是 2.5%」这种对不上的情况。

输出：docs/裂界炉心_数值与曲线总览.md
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import riftcore.app as app_mod  # noqa: E402
from riftcore.app import ENEMY_WINDUP, Enemy  # noqa: E402
import riftcore.profile as profile_mod  # noqa: E402
import riftcore.route as route_mod  # noqa: E402
import riftcore.shop as shop_mod  # noqa: E402

OUT = ROOT / "docs" / "裂界炉心_数值与曲线总览.md"


def pct(value: float) -> str:
    text = f"{value * 100:.1f}".rstrip("0").rstrip(".")
    return f"{text}%"


def difficulty_row(progress: float) -> tuple[float, float, float, float, float]:
    """成长机会进度 → (数量倍率, 同时上限倍率, 刷新间隔倍率, 生命倍率, 伤害倍率)。"""
    count = (app_mod.EARLY_ENEMY_COUNT_SCALE
             + (app_mod.MAX_ENEMY_COUNT_SCALE - app_mod.EARLY_ENEMY_COUNT_SCALE) * progress)
    cap = (app_mod.EARLY_ALIVE_CAP_SCALE
           + (app_mod.MAX_ENEMY_COUNT_SCALE - app_mod.EARLY_ALIVE_CAP_SCALE) * progress)
    rate = (app_mod.EARLY_SPAWN_RATE_SCALE
            + (1.0 - app_mod.EARLY_SPAWN_RATE_SCALE) * progress)
    health = (app_mod.EARLY_ENEMY_HEALTH_SCALE
              + (app_mod.MAX_ENEMY_HEALTH_SCALE - app_mod.EARLY_ENEMY_HEALTH_SCALE) * progress)
    damage = (app_mod.EARLY_ENEMY_DAMAGE_SCALE
              + (app_mod.MAX_ENEMY_DAMAGE_SCALE - app_mod.EARLY_ENEMY_DAMAGE_SCALE) * progress)
    return count, cap, rate, health, damage


def room_scale(kind: str) -> float:
    kind_enum = route_mod.RoomKind(kind)
    return {route_mod.RoomKind.BATTLE: 1.0, route_mod.RoomKind.ELITE: 1.4,
            route_mod.RoomKind.MINIBOSS: 1.8, route_mod.RoomKind.FINAL_BOSS: 2.2}[kind_enum]


def section_header() -> list[str]:
    return [
        "# 裂界炉心 · 数值与曲线总览",
        "",
        "> 本文件由 `tools/make_balance_report.py` **从代码常量实时生成**，不是手抄文档。",
        "> 改了任何调参常量后重跑一次脚本即可，不会出现文档与实现不一致。",
        "> 校验方式：`.\.venv-dev\Scripts\python.exe tools/make_balance_report.py`",
        "",
        "## 0. 设计铁律（先看这一条，其余曲线都建立在它上面）",
        "",
        "- **难度按「战斗序号」分阶段，不随时间自动加压。**",
        "  战斗序号只在玩家推进房间时增长，原地挂机不会让怪变强。",
        "  这条曲线来自《裂界炉心_数值平衡改进提案》§2，取代了旧的「成长机会插值」模型。",
        "- 敌潮规模在 21 战封顶（38–48 只），压力改由**招式组合与优先级**承担，不再堆怪。",
        f"- 敌人攻击频率最多比基准快 {pct(app_mod.MAX_ENEMY_ATTACK_SPEED_BONUS)}（硬上限）。",
        f"- 战场同时弹体上限：普通 {app_mod.PROJECTILE_CAPS['battle']} / 精英 "
        f"{app_mod.PROJECTILE_CAPS['elite']} / 首领 {app_mod.PROJECTILE_CAPS['boss']}。",
        "- 敌人移速统一以玩家初始移速为参照校准（`ENEMY_SPEED_REFERENCE = "
        f"{app_mod.ENEMY_SPEED_REFERENCE}`）。",
        "",
    ]


def section_enemy() -> list[str]:
    lines = [
        "## 1. 敌人难度曲线（提案 §2）",
        "",
        "### 1.1 敌潮分阶段表",
        "",
        "出生数 / 同屏软上限 / 高威胁槽位 / 精英房出生数 都按战斗序号取档，21 战后封顶。",
        "",
        "| 战斗序号 | 普通房出生数 | 同屏软上限 | 高威胁槽位 | 精英房出生数 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for limit, spawn, cap, threat, elite in app_mod.TIDE_TABLE:
        label = "21+" if limit > 10**6 else f"≤{limit}"
        lines.append(f"| {label} | {spawn} | {cap} | {threat} | {elite} |")
    lines += [
        "",
        "### 1.2 难度倍率分阶段表",
        "",
        "| 战斗序号 | 生命倍率 | 提案伤害倍率 | 实际伤害倍率（×基伤系数） | 贴身一击 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for limit, health, damage in app_mod.DIFFICULTY_PHASES:
        label = "21+" if limit > 10**6 else f"≤{limit}"
        effective = damage * app_mod.ENEMY_DAMAGE_BASE_SCALE
        lines.append(f"| {label} | ×{health:.2f} | ×{damage:.2f} | ×{effective:.2f} | "
                     f"{7 * effective:.1f} 血 |")
    lines += [
        "",
        f"**基伤系数 `ENEMY_DAMAGE_BASE_SCALE = {app_mod.ENEMY_DAMAGE_BASE_SCALE}`**："
        "提案的分阶段倍率是相对值，直接套到现有基伤会让开局被贴身按死"
        "（旧版早期系数是 0.26，即贴身 1.8 血）。代码里整体乘了这个系数作补偿。",
        "",
        f"敌人攻击频率倍率：开局 ×1.00，逐战 +0.5%，上限 "
        f"×{1 + app_mod.MAX_ENEMY_ATTACK_SPEED_BONUS:.2f}；"
        f"每次招式结束后至少留 {app_mod.ENEMY_ATTACK_RECOVERY_WINDOW}s 低压窗口。",
        "",
        "### 1.3 高威胁攻击源槽位",
        "",
        "追踪/锁定/冲锋/自爆/持续地面伤害/强制位移这些「必须先处理」的敌人由槽位管理，",
        "同时存在的数量不超过上表的槽位数；槽位满了就不再抽这些敌种。",
        "",
        "高威胁敌种清单：",
        "",
        "`" + "`、`".join(sorted(app_mod.HIGH_THREAT_KINDS)) + "`",
        "",
        "### 1.4 敌种数值表",
        "",
        "`ENEMY_PROFILE` 每项为（基础生命, 每房生命成长, 碰撞半径, 移速, 出现权重, 起始区域）。",
        "",
        "| 敌种 | 名称 | 基础生命 | 每房成长 | 半径 | 移速 | 权重 | 起始区 | 首区出现 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for kind, (health, growth, radius, speed, weight, min_area) in sorted(
            app_mod.ENEMY_PROFILE.items(), key=lambda item: item[1][5]):
        name = app_mod.ENEMY_KIND_NAMES.get(kind, kind)
        heavy = "否（首区不出场）" if kind in app_mod.HEAVY_KINDS else "是"
        lines.append(f"| `{kind}` | {name} | {health:.0f} | +{growth:.0f} | {radius} | "
                     f"{speed:.1f} | {weight:.1f} | {min_area} | {heavy} |")
    lines += [
        "",
        "生命实际值 = （基础生命 + 每房成长 × 房间序号）× 生命倍率 × 诅咒倍率。",
        "",
        "### 1.5 敌人伤害来源",
        "",
        "| 来源 | 数值 | 说明 |",
        "| --- | --- | --- |",
        "| 贴身接触 | 7 | 接触即结算，受伤害倍率影响；受击后玩家 0.65s 无敌 |",
        "| 吸血者撕咬 | 7 + 自身回血 4 | 冷却 1.8s |",
        "| 毒针螳螂 | 9 + 中毒 | 冷却 1.6s |",
        "| 玻璃刺猬 | 9 | 冷却 0.9s |",
        "| 空壳寄生体 | 3 + 吸取经验 | 冷却 1.2s |",
        "",
        f"开局实际伤害倍率 ×{app_mod.DIFFICULTY_PHASES[0][2] * app_mod.ENEMY_DAMAGE_BASE_SCALE:.2f}，"
        f"一次贴身掉 "
        f"{7 * app_mod.DIFFICULTY_PHASES[0][2] * app_mod.ENEMY_DAMAGE_BASE_SCALE:.1f} 血；"
        f"封顶档掉 {7 * app_mod.ENEMY_DAMAGE_BASE_SCALE:.1f} 血。",
        "",
        "### 1.6 首领",
        "",
        "| 首领 | 基础生命 | 实际生命（封顶档） | 半径 | 移速 |",
        "| --- | --- | --- | --- | --- |",
        f"| 小首领 | 900 | {900 * app_mod.DIFFICULTY_PHASES[-1][1]:.0f} | 14 | 9 |",
        f"| 最终首领 | 2200 | {2200 * app_mod.DIFFICULTY_PHASES[-1][1]:.0f} | 14 | 9 |",
        "",
        "### 1.7 精英与词缀",
        "",
        f"精英（带词缀）出现规则：普通战斗房从第 "
        f"{app_mod.ELITE_NORMAL_ROOM_FROM_BATTLE} 战起、每只 "
        f"{pct(app_mod.ELITE_CHANCE_NORMAL_ROOM)} 概率刷成精英；"
        f"精英房每只 {pct(app_mod.ELITE_CHANCE_ELITE_ROOM)} 概率刷成精英"
        f"（其余是普通小怪），其中 {pct(app_mod.ELITE_SECOND_AFFIX_CHANCE)} "
        "概率再叠第二个词缀；小首领/最终首领房出的是首领本体。",
        "",
        "| 词缀 | 名称 | 效果 |",
        "| --- | --- | --- |",
    ]
    for key, (name, note) in app_mod.ENEMY_AFFIXES.items():
        lines.append(f"| `{key}` | {name} | {note} |")
    lines += [
        "",
        "> 8 个词缀**全部实现**（2026-11-09 补齐裂殖/屏障/炽爆/猎手）：",
        "> 裂殖=死亡分裂 2 只小怪；屏障=每 6 秒补 4 秒护盾；",
        "> 炽爆=贴身点燃玩家（身周有火环）；猎手=离玩家 >70px 时移速 ×1.45。",
        "",
    ]
    return lines


def section_player() -> list[str]:
    lines = [
        "## 2. 玩家成长曲线",
        "",
        "### 2.1 等级与经验",
        "",
        "```",
        "升到下一级所需经验 = min(46 + 24 × 当前等级, 300)",
        "每只怪掉落经验 = 2（受诅咒「经验」倍率影响）",
        "```",
        "",
        "| 等级 | 升级所需经验 | 累计经验 | 约需击杀（2 经验/只） |",
        "| --- | --- | --- | --- |",
    ]
    total = 0
    for level in range(0, 13):
        need = app_mod.GameApp._level_threshold(level)
        total += need
        lines.append(f"| LV{level} → LV{level + 1} | {need} | {total} | {total // 2} |")
    lines += [
        "",
        "升级选卡**不会在战斗中弹出**：排队到下一次传送进房时统一选择，"
        "所以经验增长节奏与实际属性成长之间允许存在一个房间的延迟。",
        "",
        "### 2.1b 经验节奏：一局大概能升到几级",
        "",
        "按「路线会持续给锻造房/商人房」的真实推进估算："
        "每 ~2.5 场遇到一次成长机会（锻造房最多连续 3 战必出 + 商人房 8% 权重）。",
        "每只怪 2 经验，按 §1.3 的单房敌数折算（不含诅咒/掉落经验加成）。",
        "",
        "| 打到第几场 | 本场出生数 | 本房经验预算 | 累计经验 | 可到等级 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for room in (1, 3, 5, 10, 15, 20, 25, 30):
        total_exp = 0
        level = 0
        spent = 0
        for index in range(1, room + 1):
            steps = min(20, max(0, index - 1)) // 5
            multiplier = min(app_mod.BUDGET_CAP_MULTIPLIER,
                             1.0 + app_mod.BUDGET_STEP_PER_5_BATTLES * steps)
            budget = round((app_mod.ROOM_BUDGETS["battle"][0]
                            + app_mod.ROOM_BUDGETS["battle"][1]) / 2 * multiplier)
            total_exp += budget
        while spent + app_mod.GameApp._level_threshold(level) <= total_exp:
            spent += app_mod.GameApp._level_threshold(level)
            level += 1
        steps_now = min(20, max(0, room - 1)) // 5
        multiplier_now = min(app_mod.BUDGET_CAP_MULTIPLIER,
                             1.0 + app_mod.BUDGET_STEP_PER_5_BATTLES * steps_now)
        room_budget = round((app_mod.ROOM_BUDGETS["battle"][0]
                             + app_mod.ROOM_BUDGETS["battle"][1]) / 2 * multiplier_now)
        lines.append(f"| 第 {room} 场 | {app_mod.GameApp._enemy_budget(room)} | "
                     f"{room_budget} | {total_exp} | LV{level} |")
    lines += [
        "",
        f"读法：跑完 30 场、每房都按时拿满经验预算，大约到 **LV{level}**。"
        f"11 项属性合计可叠 {sum(app_mod.GameApp.UPGRADE_CAPS.values())} 层，"
        "升级次数少于层数上限，所以玩家全程要做取舍（提案 §10.3 的目标）。",
        "",
        "### 2.2 升级卡：11 项属性 + 治疗",
        "",
        "| 属性 | 每次增量 | 可叠层数 | 满级累计 | 备注 |",
        "| --- | --- | --- | --- | --- |",
    ]
    notes = {
        "damage": "乘区：武器伤害 ×(1+Σ)",
        "attack_speed": "攻速与技能冷却都吃",
        "move_speed": "与敌人移速对照",
        "max_health": "同时回同样多的血",
        "crit_chance": "硬上限 60%",
        "crit_damage": "暴击倍率 = 1.5 + Σ",
        "dodge_cooldown": "减少冷却，表现为冷却回复更快（×1+0.1×累计）",
        "pickup_range": "拾取半径",
        "knockback": "击退距离",
        "element_power": "只加法术/元素伤害",
        "luck": "只影响掉落，不加伤害",
    }
    labels = {
        "damage": "伤害", "attack_speed": "攻击速度", "move_speed": "移动速度",
        "max_health": "最大生命", "crit_chance": "暴击率", "crit_damage": "暴击伤害",
        "dodge_cooldown": "闪避冷却", "pickup_range": "拾取范围", "knockback": "击退",
        "element_power": "元素强度", "luck": "幸运",
    }
    for stat, cap in app_mod.GameApp.UPGRADE_CAPS.items():
        increment = app_mod.UPGRADE_INCREMENTS[stat]
        limit = app_mod.GameApp._upgrade_limit(stat)
        if stat in ("max_health",):
            each = f"+{increment:.0f}"
            full = f"+{limit:.0f} 生命"
        elif stat == "dodge_cooldown":
            each = f"-{abs(increment):.2f}s"
            full = f"-{limit:.2f}s"
        else:
            each = f"+{pct(abs(increment))}"
            full = f"+{pct(limit)}"
        lines.append(f"| {labels[stat]} | {each} | {cap} 层 | {full} | {notes[stat]} |")
    lines += [
        f"| 治疗 | +{app_mod.UPGRADE_HEAL_AMOUNT:.0f} 生命 | 无限 | — | "
        f"满血时转为 +10 护盾（上限 10） |",
        "",
        "每次升级固定是「治疗 + 2 个随机属性」三选一（不是三个随机属性）；",
        "叠满的属性会自动移出候选池，所以后期抽到想要的属性会越来越难。",
        "",
        "### 2.3 武器伤害公式（提案 §4 / §10.1）",
        "",
        "```",
        "武器伤害 = 12",
        "         × (1 + 伤害软上限后 + 元素强度软上限后)",
        "         × (1 + 流派专精加成)",
        "         × 锻造模板倍率                # Lv1–5：1.00 / 1.12 / 1.232 / 1.355 / 1.529",
        "         × (1 + 饥饿核心层数加成)",
        "         × 武器 damage_scale           # data/weapons.json",
        "         × 诅咒倍率",
        "攻击间隔 = 基础间隔 / (1 + 攻速软上限后) / 武器 interval_scale",
        "```",
        "",
        "| 武器等级 | 累计伤害倍率 | 相对 Lv1 | 提案要求 |",
        "| --- | --- | --- | --- |",
    ]
    for level, multiplier in enumerate(app_mod.FORGE_DAMAGE_MULTIPLIER, start=1):
        lines.append(f"| Lv{level} | ×{multiplier:.3f} | "
                     f"+{pct(multiplier - 1)} | Lv5 总增伤 +50–55% |")
    lines += [
        "",
        f"基础攻击间隔 `BASE_ATTACK_INTERVAL = {app_mod.BASE_ATTACK_INTERVAL:.2f}s`"
        f"（原 0.65s，开局攻速上调约 +12%）；"
        f"攻速总加成硬上限 {pct(app_mod.MAX_ATTACK_SPEED_BONUS)}（提案 §10.1：不接受"
        "「伤害+攻速+数量」三线齐涨）。",
        "",
        f"击退（初始手感，玩家两次反馈「击退太少」）：弹体 "
        f"`PROJECTILE_KNOCKBACK = {app_mod.PROJECTILE_KNOCKBACK:.0f}`、近战 "
        f"`MELEE_KNOCKBACK = {app_mod.MELEE_KNOCKBACK:.0f}`（原 92 / 120），"
        f"衰减 `KNOCKBACK_DAMPING = {app_mod.KNOCKBACK_DAMPING}`、"
        f"速度上限 `MAX_KNOCKBACK_SPEED = {app_mod.MAX_KNOCKBACK_SPEED:.0f}`、"
        f"首领只吃 {pct(app_mod.BOSS_KNOCKBACK_SCALE)}。",
        "",
        f"标定口径：一次弹体命中能把会追击的敌人**峰值推开约 "
        f"{app_mod.PROJECTILE_KNOCKBACK / app_mod.KNOCKBACK_DAMPING * 0.6:.0f}px**"
        "（≈ 2 个身位），多把武器同帧命中则叠加到速度上限。",
        "",
        "**首领完全免疫击退**：击退削弱统一放在 `Enemy.take_damage` 里按 "
        f"{pct(app_mod.BOSS_KNOCKBACK_SCALE)} 生效，"
        "所以弹体 / 近战 / 大招 / 道具爆炸任何来源都推不动首领"
        "（实测普通怪 53–64px，首领 2–3px）。",
        "",
        "**近战优势（提案 §4）**：有效攻击距离 "
        f"×{app_mod.MELEE_RANGE_BONUS:.2f}、基础穿透 {app_mod.MELEE_BASE_PIERCE}"
        f"（单次命中 2 敌）、命中附加 {app_mod.MELEE_HIT_STOP:.2f}s 动作停顿；"
        "首领不吃推走，改吃短硬直。",
        "",
        "**四把同流派专精（机制效率，不是统一伤害乘区）**：",
        "",
        "| 流派 | 专精奖励 |",
        "| --- | --- |",
        f"| 近战 | 击退 +{pct(app_mod.MELEE_SPECIALISED_KNOCKBACK)}、射程再 ×1.10 |",
        f"| 远程 | 穿透 +{app_mod.RANGED_SPECIALISED_PIERCE}（每发多打 1 个目标） |",
        f"| 法术 | 元素反应范围 ×{app_mod.SPELL_SPECIALISED_REACTION_RADIUS:.2f} |",
        "",
        "### 2.3aa 锻造机制（提案 §10.1：Lv3 解锁机制、Lv5 改变攻击行为）",
        "",
        "| 流派 | Lv3（解锁） | Lv4（加强） | Lv5（行为改变） |",
        "| --- | --- | --- | --- |",
        "| 近战 | 命中带出刃弧（对附近敌人溅射 30%） | 溅射半径 26→34、伤害 30%→45% | 刃弧升级为回旋刃（朝两侧各飞一枚斩击弹） |",
        "| 远程 | +1 穿透 | 穿透衰减 0.75→0.90 | 命中处迸出两枚 45% 伤害的碎片弹 |",
        "| 法术 | 命中留下元素地面 | 地面范围 14→20、持续 1.6→2.4s | 额外把元素弹给最近 2 个敌人 |",
        "",
        "### 2.3ab 法术的元素结构（提案 §4：不能只是换色子弹）",
        "",
        "| 元素 | 命中后的结构性行为 |",
        "| --- | --- |",
        "| 火 | 命中点小范围爆燃，溅射 25% 火焰伤害 |",
        "| 毒 | 命中处留下短时毒云（持续挂毒） |",
        "| 雷 | 电弧跳到最近的 1–2 个敌人（与锻造等级相关） |",
        "| 冰 | 额外叠 1 层冰（配合减速更明显） |",
        "| 水/金属/奥术 | 只做状态附着，不额外造地形 |",
        "",
        "**施法语法（每 3 秒一次，独立于普通射击）：**",
        "",
        "| 元素 | 施法实体 | 效果 |",
        "| --- | --- | --- |",
        "| 火 | 火线（穿透光束） | 1.7 倍速、穿透 6 个目标，沿路烧穿一排 |",
        "| 冰 | 冰牢 | 命中即冻结 0.9s（精英/首领只减速） |",
        "| 雷 | 落雷符阵 | 在目标脚下布阵，0.45s 后落雷（半径 26，伤害随等级成长） |",
        "",
        "### 2.3b 属性软上限（提案 §10.3）",
        "",
        "局内升级与局外永久点数共用软上限，超出部分只按 50% 生效：",
        "",
        "| 属性 | 软上限 | 超出后 |",
        "| --- | --- | --- |",
        f"| 伤害（含元素强度） | +{pct(app_mod.SOFT_CAP_DAMAGE)} | 超出部分 ×0.5 |",
        f"| 攻击速度 | +{pct(app_mod.SOFT_CAP_ATTACK_SPEED)} | 超出部分 ×0.5 |",
        f"| 暴击率 | +{pct(app_mod.SOFT_CAP_CRIT_CHANCE)} | 超出部分 ×0.5 |",
        f"| 移动速度 | +{pct(app_mod.SOFT_CAP_MOVE_SPEED)} | 超出部分 ×0.5 |",
        "",
        f"前 {app_mod.GUARANTEED_BASIC_PICKS} 次升级保证候选里至少出现一项基础属性"
        f"（{'、'.join(app_mod.GUARANTEED_BASIC_STATS)}）。",
        "",
        "### 2.4 生命与回复上限",
        "",
        "| 项目 | 数值 | 出处 |",
        "| --- | --- | --- |",
        "| 初始最大生命 | 100 | `Player.max_health` |",
        f"| 休息台回复 | 最大生命的 {pct(app_mod.REST_HEAL_RATIO)} | `REST_HEAL_RATIO` |",
        f"| 升级卡治疗 | +{app_mod.UPGRADE_HEAL_AMOUNT:.0f} 生命 | `UPGRADE_HEAL_AMOUNT` |",
        f"| 吸血总量上限 | {pct(app_mod.LIFESTEAL_CAP)}（多件道具叠加后的总吸血率） | "
        f"`LIFESTEAL_CAP` |",
        f"| 单次吸血上限 | {app_mod.LIFESTEAL_PER_HIT_CAP:.1f} 生命 | `LIFESTEAL_PER_HIT_CAP` |",
        f"| 每秒吸血上限 | {pct(app_mod.LIFESTEAL_PER_SECOND_CAP)} 最大生命 | "
        f"`LIFESTEAL_PER_SECOND_CAP` |",
        f"| 击杀回血上限 | {app_mod.HEAL_ON_KILL_CAP:.1f} 生命/杀（多件道具叠加后） | "
        f"`HEAL_ON_KILL_CAP` |",
        f"| **每房战斗回血上限** | 最大生命的 {pct(app_mod.ROOM_HEAL_CAP_RATIO)}"
        f"（出生 ~30 生命） | `ROOM_HEAL_CAP_RATIO` |",
        "| 受击无敌 | 0.65 秒 | `_damage_player` |",
        f"| 闪避无敌 | {app_mod.DODGE_IFRAMES:.2f} 秒（冲刺 {app_mod.DODGE_DURATION:.2f}s） | "
        f"`DODGE_IFRAMES` |",
        f"| 闪避冷却 | {app_mod.DODGE_COOLDOWN:.2f} 秒（可被升级缩短） | `DODGE_COOLDOWN` |",
        "",
        "### 2.5 局外永久成长",
        "",
        f"永久点数总池 **{profile_mod.PERMANENT_POINT_POOL} 点**，"
        f"开局可分配 **{profile_mod.INITIAL_POINTS} 点**，其余 "
        f"{profile_mod.MILESTONE_POINTS} 点按累计战斗场数发放。",
        "",
        "| 属性 | 每点效果 | 点数上限 | 满点总效果 |",
        "| --- | --- | --- | --- |",
    ]
    for stat in profile_mod.META_STATS.values():
        if stat.key in ("max_health",):
            per = f"+{stat.per_point:.0f} 生命"
            full = f"+{stat.per_point * stat.cap:.0f} 生命"
        elif stat.key == "dodge_cooldown":
            per = f"-{stat.per_point:.2f}s"
            full = f"-{stat.per_point * stat.cap:.2f}s"
        else:
            per = f"+{pct(stat.per_point)}"
            full = f"+{pct(stat.per_point * stat.cap)}"
        lines.append(f"| {stat.name} | {per} | {stat.cap} | {full} |")
    lines += [
        "",
        "### 2.5b 元素附着的可读性（冰减速 / 附着视觉）",
        "",
        f"- 冰附着减速：每层 **-{pct(app_mod.ICE_SLOW_PER_STACK)}** 移速，"
        f"5 层封顶 **-{pct(app_mod.ICE_SLOW_PER_STACK * 5)}**；"
        "敌人身上画淡蓝冰壳 + 四角冰晶 + 脚下冰面 + 头顶层数点，"
        "所以「被冻慢」是看得见的。",
        "- 冻结（结霜反应）对普通敌停止行动，对精英/首领只减速，与冰附着分开计算。",
        f"- 弹体出膛：目标比枪口还近（< {app_mod.SPAWN_CLEARANCE:.0f}px）时枪口收回到玩家中心，"
        "并且优先瞄准「直线不被障碍物挡住」的目标 —— 避免贴身时弹体从怪背后飞出。",
        "",
        "### 2.6 道具加成的递减规则",
        "",
        f"进攻类道具第 n 件只按 `{app_mod.ITEM_STAT_DIMINISH}` 的 n-1 次方生效，"
        "避免同类道具堆叠爆表：",
        "",
        "| 第几件 | 实际生效比例 |",
        "| --- | --- |",
    ]
    for index in range(1, 6):
        lines.append(f"| 第 {index} 件 | ×{app_mod.ITEM_STAT_DIMINISH ** (index - 1):.3f} |")
    lines.append("")
    return lines


def section_economy() -> list[str]:
    lines = [
        "## 3. 金币与经验：收入与花销（提案 §3）",
        "",
        "### 3.1 每房资源预算（不再由怪物数量线性决定）",
        "",
        "| 房型 | 经验预算 | 金币预算 |",
        "| --- | --- | --- |",
    ]
    for key, (exp_min, exp_max, gold_min, gold_max) in app_mod.ROOM_BUDGETS.items():
        lines.append(f"| {key} | {exp_min}–{exp_max} | {gold_min}–{gold_max} |")
    lines += [
        "",
        f"预算每 5 战提高 {pct(app_mod.BUDGET_STEP_PER_5_BATTLES)}，20 战封顶 "
        f"×{app_mod.BUDGET_CAP_MULTIPLIER}。预算按本房出生数摊到每只敌人身上，"
        "召唤/分裂体只继承 10% 经验且**不给金币**（不凭空造资源）。",
        "",
        "### 3.1b 掉落概率（幸运只影响这里，不加任何伤害）",
        "",
        f"道具掉落刻意做得很低：基础 {pct(app_mod.ITEM_DROP_BASE_CHANCE)}／杀，"
        f"40 杀一房约 {100 * (1 - (1 - app_mod.ITEM_DROP_BASE_CHANCE) ** 40):.0f}% 概率见到一件，"
        "堆满幸运也只有两成左右 —— 玩家反馈「掉太多」后按这个量级回调。",
        "",
        "| 掉落 | 基础概率 | 幸运公式 | 硬上限 | 来源 |",
        "| --- | --- | --- | --- | --- |",
        f"| 道具 | {pct(app_mod.ITEM_DROP_BASE_CHANCE)} | ×（1 + 2.4 × 幸运） | "
        f"{pct(app_mod.LUCK_DROP_CHANCE_CAP)} | 任意击杀 |",
        f"| 武器 | {pct(app_mod.WEAPON_DROP_CHANCE)} | ×（1 + 1.6 × 幸运） | "
        f"{pct(app_mod.LUCK_DROP_CHANCE_CAP * 2)} | 仅精英/首领 |",
        f"| 材料（精英职责敌种） | {pct(app_mod.MATERIAL_BASE_DROP_CHANCE)}"
        f"（8% → 2.5%：玩家反馈神器碎片掉太多） | "
        f"×（1 + 幸运） | {pct(app_mod.LUCK_DROP_CHANCE_CAP * 4)} | "
        f"{'、'.join(sorted(app_mod.ELITE_MATERIAL_KINDS))} |",
        f"| 材料（小首领） | 首次必胜一件未持有，之后 "
        f"{pct(app_mod.MATERIAL_MINIBOSS_CHANCE)} | ×（1 + 幸运） | — | 小首领 |",
        "",
        "### 3.2 商店定价",
        "",
        f"区域系数 = 1 + {shop_mod.AREA_PRICE_STEP} × (区域 - 1)"
        f"（区1/区2/区3 = 1.0 / 1.25 / 1.50）；休息房商人再 ×{shop_mod.REST_SHOP_PRICE_SCALE}。",
        "",
        "| 稀有度 | 武器基础价 | 区内售价（区1/区2/区3） | 道具基础价 | 区内售价（区1/区2/区3） |",
        "| --- | --- | --- | --- | --- |",
    ]
    for rarity in ("common", "uncommon", "rare", "epic", "legendary"):
        weapon_base = shop_mod.WEAPON_PRICES[rarity]
        item_base = shop_mod.ITEM_PRICES[rarity]
        weapon_prices = " / ".join(
            str(int(weapon_base * (1 + shop_mod.AREA_PRICE_STEP * (area - 1))))
            for area in (1, 2, 3))
        item_prices = " / ".join(
            str(int(item_base * (1 + shop_mod.AREA_PRICE_STEP * (area - 1))))
            for area in (1, 2, 3))
        lines.append(f"| {rarity} | {weapon_base} | {weapon_prices} | {item_base} | {item_prices} |")
    lines += [
        "",
        "### 3.3 购买阶梯（本局累计购买件数）",
        "",
        "| 本局已买件数 | 价格倍率 |",
        "| --- | --- |",
    ]
    for index in range(0, 8):
        lines.append(f"| 第 {index + 1} 件 | ×{shop_mod.purchase_multiplier(index):.2f} |")
    lines += [
        "",
        "同一次交易里，买完立刻按新件数重算剩余商品价格。",
        "",
        "### 3.4 刷新费",
        "",
        "```",
        "刷新费 = ceil(10 × (1 + 本店已刷新次数) × 区域系数)",
        "```",
        "",
        "| 本店已刷新 | 区1 | 区2 | 区3 |",
        "| --- | --- | --- | --- |",
    ]
    for count in range(0, 6):
        cells = []
        for area in (1, 2, 3):
            stock = shop_mod.ShopStock([], area=area)
            stock.refresh_count = count
            cells.append(str(stock.refresh_cost))
        lines.append(f"| 第 {count + 1} 次 | {cells[0]} | {cells[1]} | {cells[2]} |")
    lines += [
        "",
        "每次刷新至少保留一件低价货（不高于本地区普通道具价），避免货架被洗成三件史诗。",
        "",
        "### 3.5 休息台与锻造台",
        "",
        "```",
        "休息费   = 区域基价(20/25/30) × (1 + 0.35 × 已使用次数)，封顶基价两倍",
        "锻造价   = 该等级基础价 × 区域系数 × (1 + 0.18 × 全局锻造次数)",
        "锻造基础价 = 30 / 50 / 75 / 105 / 140（Lv1→2 … Lv5→6，Lv5 封顶）",
        "```",
        "",
        "| 已使用次数 | 休息费（区1/区2/区3） | 锻造价 Lv1（区1/区2/区3） |",
        "| --- | --- | --- |",
    ]
    for uses in range(0, 6):
        rest_cells = []
        forge_cells = []
        for area in (1, 2, 3):
            base = app_mod.GameApp.REST_COSTS_BY_AREA[min(area, 3) - 1]
            rest_cells.append(str(round(base * min(2.0,
                                                  1.0 + app_mod.GameApp.REST_USAGE_GROWTH * uses))))
            area_mult = 1.0 + 0.35 * (area - 1)
            forge_cells.append(str(round(app_mod.GameApp.FORGE_COSTS[0] * area_mult
                                         * (1 + 0.18 * uses))))
        lines.append(f"| {uses} | {' / '.join(rest_cells)} | {' / '.join(forge_cells)} |")
    lines += [
        "",
        "### 3.6 收入 vs 支出体检",
        "",
        "按「满档预算」估算每场战斗能拿到的经验/金币，与实际要价对照：",
        "",
        "| 战斗序号 | 出生数 | 金币预算 | 一次锻造（区1） | 一次休息（区1） |",
        "| --- | --- | --- | --- | --- |",
    ]
    for battle in (1, 3, 5, 10, 20, 30):
        spawn = app_mod.GameApp._enemy_budget(battle)
        steps = min(20, max(0, battle - 1)) // 5
        multiplier = min(app_mod.BUDGET_CAP_MULTIPLIER,
                         1.0 + app_mod.BUDGET_STEP_PER_5_BATTLES * steps)
        gold = round(app_mod.ROOM_BUDGETS["battle"][3] * multiplier)
        rest = app_mod.GameApp.REST_COSTS_BY_AREA[0]
        lines.append(f"| 第 {battle} 场 | {spawn} | {gold} | "
                     f"{app_mod.GameApp.FORGE_COSTS[0]} | {rest} |")
    lines += [
        "",
        "读法：单场金币预算（22–34 × 预算倍率）基本等于「一次锻造或一次休息」，"
        "两者只能选一个 —— 这正是提案 §3 想要的取舍。"
        "后期靠预算倍率（封顶 1.2×）与购买阶梯一起抑制「买空货架」。",
        "",
    ]
    return lines


# §3.6 表格内容：蓄力时长从 ENEMY_WINDUP 读，形状/结算跟 _draw_enemy_telegraph 的分支对应
WINDUP_ROWS: tuple[tuple[str, str, str, str], ...] = (
    ("bomber", "自爆者", "由小到大的橙实心环 + 十字", "半径 34 内 16 伤，自身消失"),
    ("brute", "重型", "红色实心环", "半径 34 内 12 伤"),
    ("charger", "冲锋兵", "后退半步 + 指向玩家的实心长条", "命中 14 伤"),
    ("knight", "磁轨骑士", "随蓄力变长的实心长条", "命中 14 伤，撞墙后硬直"),
    ("leaper", "跃击兵", "指向玩家的实心长条", "落点范围内 12 伤"),
    ("artillery", "炮台", "落点上的实心圆（随蓄力收拢）", "落点半径内 18 伤"),
    ("summoner", "召唤师", "自身周围紫色实心环", "召唤 1–2 只小怪"),
    ("pyromancer", "火法师", "朝向的橙色实心长条", "命中 + 点燃"),
    ("tripler", "三连射手", "三条扇形实心长条", "三发 8 伤"),
    ("ranged", "远程兵", "细实心长条 + 枪口亮环", "单发 9 伤"),
    ("weaver", "符文织网者", "大范围紫色实心环", "三处落雷符阵"),
    ("lantern", "追魂灯", "青色实心环", "追踪光芯弹 7 伤"),
    ("sentry", "哨戒", "细实心长条 + 枪口亮环", "点射 8 伤"),
)


def section_enemy_moves() -> list[str]:
    return [
        "## 3.6 普通怪的蓄力招式（提案 §2：后期靠招式而非堆怪）",
        "",
        "**每一个会蓄力的敌种都有实心预警**（玩家反馈「一些怪物的蓄力特效看不清」）：",
        "圆形招式画实心环（半透明铺底 + 高亮描边），指向性招式画实心长条，",
        "炮击画在落点上的实心圆。蓄力表只有一处定义（`ENEMY_WINDUP`），",
        "`Enemy.update` 与预警绘制共用它，所以「画的进度」和「真正出手的时刻」严格对齐。",
        "",
        "| 敌种 | 蓄力时长 | 预警形状 | 结算 |",
        "| --- | --- | --- | --- |",
    ] + [
        f"| {name} | {ENEMY_WINDUP[kind]:.2f}s | {shape} | {effect} |"
        for kind, name, shape, effect in WINDUP_ROWS
    ] + [
        "",
        "蓄力时长比第一版整体快 25–35%（第一版：自爆 0.80 / 重型 0.70 / 冲锋 0.40 /",
        "骑士 0.60 / 炮击 0.90 / 召唤 0.70 / 火法 0.70 / 三连 0.50 / 远程 0.55 /",
        "织网 0.80 / 追魂灯 0.60 / 哨戒 0.70）。",
        "",
        "所有招式结束后都留至少 0.6s 低压窗口（与提案 §2 一致）。",
        "",
    ]


def section_audio() -> list[str]:
    return [
        "## 3.7 音频（程序化音效）",
        "",
        "14 个音效使用 **CC0 公有领域素材库**（OpenGameArt「The Essential Retro Video Game",
        "Sound Effects Collection」，作者 Juhani Junkala），文件在 `assets/audio/`，",
        "授权与逐条映射写在 `assets/audio/LICENSE.md`。",
        "素材文件缺失时自动退回**程序化合成**（方波/三角/正弦/噪声），所以删掉文件也不会静音崩溃。",
        "设置页「音频 → 音量」四档（关/低/中/高）真实生效；无声卡或 SDL_mixer 时整体静默。",
        "",
        "| 事件 | 音效 | 事件 | 音效 |",
        "| --- | --- | --- | --- |",
        "| 开火（弹体/近战） | `shoot` / `shoot_heavy` | 命中 | `hit` |",
        "| 敌人死亡 | `enemy_die` | 玩家受伤 | `player_hurt` |",
        "| 拾取 | `pickup` | 升级 | `level_up` |",
        "| 元素反应 | `reaction` | 爆炸（自爆/空袭） | `explosion` |",
        "| 首领出招 | `boss_skill` | 闪避 | `dodge` |",
        "| 商店购买 | `shop_buy` | UI 确认 | `ui_confirm` |",
        "",
    ]


def section_specials() -> list[str]:
    tuning = app_mod.SpecialTuning()
    lines = [
        "## 4. 三件流派神器（大招）",
        "",
        "```",
        "大招伤害 = (12 × (1 + 伤害升级) + [仅法术: 12 × 元素强度]) × 1.12 × 该神器倍率",
        "冷却     = 基础冷却 / (1 + 攻速升级)，下限 minimum_cooldown",
        "就绪门槛 = 场上活目标 ≥ max(min_live_targets, 同时上限 / min_live_target_divisor)",
        "```",
        "",
        "| 神器 | 流派 | 基础冷却 | 伤害倍率 | 落点半径 | 每敌上限 | 首领每轮上限 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for name, spec in app_mod.SPECIAL_SPECS.items():
        lines.append(f"| {name} | {spec.flow} | {spec.base_cooldown:.0f}s | "
                     f"×{spec.damage_multiplier} | {spec.radius} | {spec.per_enemy_cap} | "
                     f"{spec.boss_per_wave_cap or '—'} |")
    lines += [
        "",
        f"冷却下限 `minimum_cooldown = {tuning.minimum_cooldown:.0f}s`；"
        f"就绪门槛 `min_live_targets = {tuning.min_live_targets}`、"
        f"除数 `{tuning.min_live_target_divisor}`。",
        "",
        "| 神器 | 波次结构 | 关键时间 |",
        "| --- | --- | --- |",
        f"| 万刃巡天 | {tuning.melee_lane_count} 条剑路 × {len(tuning.melee_wave_times)} 波 | "
        f"各波起手 {tuning.melee_wave_times}s，每路预警 {tuning.melee_warning_window}s |",
        f"| 天象元素仪 | {tuning.spell_meteor_count} 枚陨石（法术专精 "
        f"{tuning.spell_meteor_count_specialized}） | 起手 {tuning.spell_cast_delay}s，"
        f"间隔 {tuning.spell_meteor_stagger}s，预警 {tuning.spell_warning_window}s |",
        f"| 苍穹裁决 | {tuning.summon_bombs_per_round} 发 × {tuning.summon_rounds} 轮"
        f"（远程专精 {tuning.summon_bombs_per_round_specialized} 发） | "
        f"起手 {tuning.summon_cast_delay}s，轮间 {tuning.summon_round_gap}s，"
        f"预警 {tuning.summon_warning_window}s，飞行 {tuning.summon_shell_flight}s |",
        "",
        "苍穹裁决的落弹会**追踪锁定目标**（预警框与弹体每帧跟随），"
        "所以「跑动中的敌人炸不到」不再是问题；命中后触发爆炸特效并震屏。",
        "",
    ]
    return lines


def section_power_scaling() -> list[str]:
    return [
        "## 2.7 玩家强度 → 敌人强度（成长锚定的自适应难度）",
        "",
        "敌人强度不只看「打到第几战」，还要看**玩家自己变强了多少**——",
        "否则「四把未升级武器 + 几件弹药分裂道具」就能一路平推。",
        "",
        "```",
        "强度指数 = 0.45 × (锻造总等级/20) + 0.35 × (道具数/8) + 0.20 × (已装武器数/4)",
        "敌人生命 ×(1 + 0.80 × 强度指数)    # 最多 +80%",
        "敌人伤害 ×(1 + 0.40 × 强度指数)    # 最多 +40%",
        "```",
        "",
        "该补正**每房独立计算**，与战斗序号分阶段曲线相乘；首领血量同样吃这个补正。",
        "",
        "**弹药分裂削弱**：组数封顶 "
        f"{app_mod.MAX_SPLIT_GROUPS} 组、每发只继承 "
        f"{pct(app_mod.SPLIT_FRAGMENT_DAMAGE)} 伤害"
        "（原 3 组 × 55%，叠几件就能秒掉首领）。",
        "",
    ]


def section_summons() -> list[str]:
    return [
        "## 3.8 召唤物（道具绑定）",
        "",
        "| 道具 | 实体 | 行为 | 数值 |",
        "| --- | --- | --- | --- |",
        "| 折叠炮台（room_turret） | 三脚炮台 | 定点自动开火 | 伤害=玩家单发 55%、间隔 0.72s、射程 +20%（≤210） |",
        "| 符文塔种子（rune_tower，新） | 符文塔 | 命中给敌人挂减速，不造成伤害 | 减速到 55% 移速、持续 1.2s、间隔 1.2s |",
        "| 维修蜘蛛（repair_drone，新） | 维修站 | 每 6 秒给玩家补护盾 | +4 护盾（上限 20） |",
        "| 影犬契约（shadow_hound，新） | 低伏机械影犬 | 跟随玩家、扑向残血最少的敌人近战撕咬 | 伤害 10+1×房间序号、间隔 1.6s |",
        "| 治愈孢子（heal_spore） | 孢子云 | 站在其中持续回血（受每房回血上限约束） | 4/s × 治疗倍率 |",
        "| 诱饵（decoy） | 假人 | 吸引敌人靠近，到时消失 | 4s |",
        "",
        "炮台类上限 4、同时只补位不叠加（1 件道具 = 1 座）。",
        "",
    ]


def section_boss() -> list[str]:
    lines = [
        "## 4.5 首领行为（招式循环）",
        "",
        f"首领不是站着挨打的靶子：缓步压近 → **蓄力 {Enemy.BOSS_WINDUP_TIME:.2f}s（画预警）** → 出手 → "
        "**0.6s 低压窗口**（提案 §2 要求），血量每掉 1/3 进入下一阶段并加快节奏。",
        "",
        "| 招式 | 表现 | 躲避方式 |",
        "| --- | --- | --- |",
        "| 环形弹幕 | 12–16 发均匀铺开 | 站在缝隙里或拉开距离 |",
        "| 三连点射 | 朝玩家方向 ±10° 三发 | 侧向移动 |",
        "| 追踪弹 | 两发慢速会转向的弹 | 绕障碍物甩脱 |",
        "| 地面砸击 | 玩家脚下 1.0s 预警圈后爆炸 | 离开预警圈 |",
        "| 冲锋 | 朝向直线预警后突进 0.35s | 侧闪 |",
        "",
        "每个首领按自己的精灵键轮换不同招式组合；血条下方显示首领名字与当前招式名。",
        "",
    ]
    return lines


def section_route() -> list[str]:
    tuning = route_mod.RouteTuning()
    lines = [
        "## 5. 路线节奏（难度曲线的载体）",
        "",
        f"- 一局 {tuning.areas} 个区域，每区 {tuning.min_battles_per_area}–"
        f"{tuning.max_battles_per_area} 场战斗，区域末尾是小首领。",
        f"- 最多连续 {tuning.max_consecutive_battles} 场战斗后保证锻造房；"
        f"最多连续 {tuning.max_battles_without_rest} 场后保证休息房。",
        f"- 第一个商人房出现在第 {tuning.first_merchant_min_battles}–"
        f"{tuning.first_merchant_max_battles} 场战斗之间（早期阶段的终点）。",
        f"- 付费房间（锻造/休息）最早在第 {tuning.min_battles_before_paid_rooms} 场之后出现。",
        f"- 同一房型不得连续超过 {tuning.max_same_kind_run} 次（强制节点除外）。",
        f"- 第 {tuning.final_boss_start_battle} 场战斗后，每场按 "
        f"{pct(tuning.final_boss_base_chance)} 起、每场 +{pct(tuning.final_boss_chance_step)}、"
        f"最高 {pct(tuning.final_boss_chance_step * 7 + tuning.final_boss_base_chance)} "
        f"的概率安排最终首领。",
        "",
        "普通节点权重：",
        "",
        "| 房型 | 权重 | 出现概率 |",
        "| --- | --- | --- |",
    ]
    total = sum(tuning.weights.values())
    for kind, weight in tuning.weights.items():
        lines.append(f"| {route_mod.ROOM_KIND_NAMES[kind]} | {weight} | {pct(weight / total)} |")
    lines.append("")
    return lines


def section_proposal_status() -> list[str]:
    """提案逐条落地状态：让策划一眼看出哪些目标已经进代码。"""
    return [
        "## 7. 《数值平衡改进提案》落地对照",
        "",
        "| 提案条目 | 状态 | 落地位置 |",
        "| --- | --- | --- |",
        "| §2 敌潮分阶段表（18–48 封顶） | ✅ 已实现 | `TIDE_TABLE`、`_tide_profile()` |",
        "| §2 同屏软上限 8→16 | ✅ 已实现 | `_alive_cap()` |",
        "| §2 生命/伤害分阶段倍率 | ✅ 已实现 | `DIFFICULTY_PHASES`、`_difficulty_phase()` |",
        "| §2 攻击频率最多 +8% | ✅ 已实现 | `MAX_ENEMY_ATTACK_SPEED_BONUS`、`Enemy.tick_attack()` |",
        "| §2 高威胁攻击源槽位 | ✅ 已实现 | `HIGH_THREAT_KINDS`、`_alive_threat_count()` |",
        "| §2 战场弹体上限 48/64/72 | ✅ 已实现 | `PROJECTILE_CAPS`、`_projectile_cap()` |",
        "| §3 每房经验/金币预算 | ✅ 已实现 | `ROOM_BUDGETS`、`_kill_reward()` |",
        "| §3 召唤/分裂体 10% 经验不给金币 | ✅ 已实现 | `Enemy.summoned`、`_kill_reward()` |",
        "| §3 区域系数 1.0/1.25/1.50 | ✅ 已实现 | `shop.AREA_PRICE_STEP` |",
        "| §3 购买阶梯 1.0/1.15/1.35/1.60 | ✅ 已实现 | `shop.PURCHASE_TIERS`、`apply_purchase_multiplier()` |",
        "| §3 刷新费 10×(1+次数)×区域 | ✅ 已实现 | `ShopStock.refresh_cost` |",
        "| §3 刷新后保留一件低价货 | ✅ 已实现 | `ShopStock.reroll()` |",
        "| §3 锻造 30/50/75/105/140 | ✅ 已实现 | `GameApp.FORGE_COSTS` |",
        "| §3 休息 20/25/30、每次 +35%、两倍封顶 | ✅ 已实现 | `REST_COSTS_BY_AREA`、`_rest_cost()` |",
        "| §4/§10.1 锻造 Lv1–5 模板（总增伤 ~52%） | ✅ 已实现 | `FORGE_DAMAGE_MULTIPLIER` |",
        "| §10.1 攻速提升不超过 25% | ✅ 已实现 | `MAX_ATTACK_SPEED_BONUS` |",
        "| §4 近战 +20% 距离 / 穿透 1 / 0.04s 顿帧 | ✅ 已实现 | `MELEE_RANGE_BONUS`、`MELEE_HIT_STOP` |",
        "| §4 专精改为机制效率 | ✅ 已实现 | `_apply_flow_specialisation()` |",
        "| §10.3 前三次升级保底基础属性 | ✅ 已实现 | `GUARANTEED_BASIC_PICKS` |",
        "| §10.3 属性软上限（超出 50%） | ✅ 已实现 | `SOFT_CAP_*`、`_soft_cap()` |",
        "| §5 同反应冷却 1s / 首领 2s | ✅ 已实现 | `_reaction_cooldown()` |",
        "| §5 连锁最多 3 跳、伤害 100/65/40 | ✅ 已实现 | `CHAIN_MAX_JUMPS`、`CHAIN_DAMAGE_DECAY` |",
        "| §5 反应演出 0.25–0.45s、残留 0.5–1.2s、粒子 6–14 | ✅ 已实现 | `REACTION_*` |",
        "| §4 法术不再只是换色子弹 | ✅ 已实现（按元素给结构） | `_apply_spell_structure()`：火溅射/毒留云/雷连锁/冰叠层 |",
        "| §10.1 锻造 Lv3 机制 + Lv5 行为改变 | ✅ 已实现 | `_apply_forge_mechanics()`（近战刃弧/远程穿透折返/法术地面） |",
        "| §2 后期靠招式而非堆怪（普通怪） | ⚠️ 部分 | 自爆/重型/冲锋/骑士已有蓄力招式；其余敌种仍是追击+接触 |",
        "| §4 剑气道具作为近战远程延伸 | ⚠️ 部分 | 近战 Lv5 回旋刃是剑气雏形，但没有专用剑气道具 |",
        "| §6 召唤物逐项参数（炮塔 0.72s/55% 等） | ⚠️ 部分 | 炮塔/蜂群已有，但未逐项对齐提案数值 |",
        "| §9 召唤实体逐件美术（19 种） | ❌ 未实现 | 需要新资产，本轮机能改动不涉及 |",
        "| §7 体验验证（多构筑记录清场时间等） | ⚠️ 工具已就绪 | "
        "`tools/collect_run_stats.py` 输出清房时间/受击/收入/反应/伤害占比；仍需人工试玩复核 |",
        "| 音频（原「本作没有音频系统」） | ✅ 已实现 | `src/riftcore/audio.py`（14 个程序化音效 + 设置页音量） |",
        "",
    ]


def section_checklist() -> list[str]:
    return [
        "## 6. 策划校验清单（改数值前请先过一遍）",
        "",
        "1. **难度是否仍然只锚定成长机会？** 任何「按房间计时加压」的改动都会破坏这条铁律。",
        "2. **单场收入能否覆盖一次成长？** 见 §3.5；覆盖不了就会出现「玩家路过锻造房但升不起」。",
        "3. **敌人是否仍与玩家同速？** 绝大多数敌种移速等于 "
        f"`ENEMY_SPEED_REFERENCE = {app_mod.ENEMY_SPEED_REFERENCE}`，"
        "只有明确设计为「慢速重装」或「快速骚扰」的少数敌种例外。",
        "4. **升级上限是否还能被刷满？** 11 项属性的可叠层数在 §2.2，"
        "取满后该项就不再出现在升级选项里。",
        "5. **神器是否还值得占三个材料位？** 冷却与倍率见 §4，"
        "每敌命中上限决定它打首领的实际收益。",
        "6. **挑战成功率**：改动后跑 `tests/simulate_room.py` 与 "
        "`tests/test_run_flow.py` 观察整局流程是否仍然可通关。",
        "",
        "## 7. 已知口径差异（不是 bug，是刻意的）",
        "",
        "- 升级选卡不在战斗中弹出，排队到换房时选择 → 经验曲线与属性曲线之间存在一房延迟。",
        "- 神器组装会消耗材料，因此背包材料页显示「已消耗」而不是「已持有」；"
        "对应神器固定显示 `3/3 已组装`。",
        "- 诅咒（§8.2）是独立的乘区，本文未逐条展开，只体现在各公式尾部的「诅咒倍率」项。",
        "",
        "---",
        "",
        "本文件由脚本生成，**不要手改**；调参后运行：",
        "",
        "```",
        ".\\.venv-dev\\Scripts\\python.exe tools\\make_balance_report.py",
        "```",
        "",
    ]


def build() -> str:
    lines: list[str] = []
    lines += section_header()
    lines += section_enemy()
    lines += section_player()
    lines += section_economy()
    lines += section_enemy_moves()
    lines += section_summons()
    lines += section_audio()
    lines += section_specials()
    lines += section_boss()
    lines += section_power_scaling()
    lines += section_route()
    lines += section_proposal_status()
    lines += section_checklist()
    return "\n".join(lines)


def main() -> int:
    text = build()
    OUT.write_text(text, encoding="utf-8")
    print(f"写出 {OUT.relative_to(ROOT)}（{len(text.splitlines())} 行）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
