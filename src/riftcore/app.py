from __future__ import annotations

from dataclasses import dataclass, field
from collections import deque
from collections.abc import Callable
import json
from math import isfinite
from pathlib import Path
import math
import random

import pygame

from . import audio
from . import element_terrain
from .special_art import MATERIAL_FAMILY, material_icon, special_icon
from .curse_art import curse_icon, effect_badge
from . import station_art
from .route import (
    BATTLE_KINDS,
    ROOM_KIND_NAMES,
    RoomKind,
    RouteTuning,
    RunRoute,
)
from .profile import META_STATS, MetaProfile, PERMANENT_POINT_POOL
from .save import SaveSnapshot, SaveStore
from .dev import DevOptions
from .curses import CURSE_DEFS, CURSE_IDS, curse_names, has_hook, stat_multiplier
from .events import EVENT_IDS, EventRoom, build_event
from .followers import Follower, Mine, Turret
from .nav import NAV_GOAL_DRIFT, NAV_REPLAN_INTERVAL, NavCache
from .paths import resource_path, user_path
from .shop import ITEM_PRICES, ShopCatalog, ShopStock

# 休息房额外刷新商人的概率（策划案 §13：25%）。
REST_MERCHANT_CHANCE = 0.25

# 休息房使用休息台需要付费（用户口径：经过休息房后休息要花钱）
REST_HEAL_COST = 25          # 休息基础价
REST_COST_GROWTH = 0.6       # 每使用一次休息台，后续价格再涨这么多
AREA_COST_GROWTH = 0.35      # 每深入一个区域，所有花费涨这么多
FORGE_USAGE_GROWTH = 0.18    # 每锻造一次，后续锻造费再涨这么多


# 单位换算：逻辑像素与世界单位的唯一口径。房间 444x224 逻辑像素 = 13.9m x 7.0m。
# 策划要求的“玩家脚下 1.5 米安全区”由此换算成 48 逻辑像素，不要在别处硬写像素值。
DEFAULT_PIXELS_PER_METER = 32.0

# 玩家贴图在屏幕上的边长（像素）。角色体型约 0.5 米，与碰撞半径 4 相称。
# 敌人移速统一倍率（原值偏慢，追不上玩家；集中在这里便于调平衡）
# 怪物移速基准：以玩家初始移速为参照按敌种比例校准（试玩反馈：要跟玩家一样快）
# 开局默认装备：三把低级武器（第四槽留给掉落/商店，保留构筑选择）
# 玩家反馈「开局两把武器 DPS 太低，前几房根本清不完」，因此补到三把。
STARTING_WEAPONS = ("repeater_crossbow", "zero_ice_nail", "rail_needle")

ENEMY_SPEED_REFERENCE = 90.0

# 首领/精英掉武器的概率
# 精英/首领掉武器的基础概率（同样只由幸运与来源等级抬高）
WEAPON_DROP_CHANCE = 0.10

# 道具召唤物（炮台/孢子等）数量上限，且不跨房间（每房重新召唤）。
# 注意：雇佣随从不受此限制——随从没有数量上限，且整局有效。
MAX_TURRETS = 4
MAX_HEAL_SPORES = 3
MAX_MINES = 3
MAX_BEES = 2
MINE_BLAST_DAMAGE = 26.0        # 爬行地雷基础爆炸伤害
MINE_WARN_TIME = 0.35           # 警告固定 0.35 秒，不受移速/攻速影响
COLLECTOR_GOLD_RADIUS = 96      # 采集无人机给金币加的吸力半径

# ===== 数值平衡改进提案（2026-11-08）§2：敌潮数量与难度分阶段 =====
# 提案把「敌潮规模」与「难度倍率」都改成**按战斗序号**分阶段的目标表。
# 这是「进度锚点」而不是计时锚点：战斗序号只在玩家推进房间时增长，
# 原地挂机不会让怪变强 —— 仍然满足「难度绝不随时间自动加压」这条铁律。
#
# (战斗序号上限, 普通房出生数, 普通房同屏软上限, 高威胁槽位, 精英房出生数)
TIDE_TABLE: tuple[tuple[int, int, int, int, int], ...] = (
    (2, 14, 6, 1, 20),      # 1–2：取提案区间下沿再降（玩家两次反馈前期打不过）
    (5, 22, 8, 1, 28),      # 3–5：同上
    (10, 30, 11, 2, 36),    # 6–10：30–38 / 同屏 12 / 高威胁 2 / 精英 36–44（下调一档）
    (20, 39, 14, 2, 45),    # 11–20：34–44 / 同屏 14 / 高威胁 2 / 精英 40–50
    (10**9, 43, 16, 3, 50),  # 21+：38–48 封顶 / 同屏 16 / 高威胁 3 / 精英 44–56
)

# 难度分阶段（提案 §2「难度分阶段建议」）：
# (战斗序号上限, 生命倍率, 攻击/伤害倍率)
DIFFICULTY_PHASES: tuple[tuple[int, float, float], ...] = (
    (2, 0.58, 0.42),      # 前 2 战：继续下调，贴身一击 ≈1.8 血（回到旧版手感）
    (5, 0.78, 0.58),      # 3–5 战：
    (12, 0.95, 0.82),     # 6–12 战：生命 1.0、攻击 0.82–0.92（取区间下沿）
    (20, 1.13, 0.96),     # 13–20 战：生命 1.08–1.18、攻击 0.92–1.0
    (10**9, 1.15, 1.00),  # 21+：生命封顶 1.15、攻击封顶 1.0
)

# 提案的分阶段表是**相对倍率**；绝对伤害还要乘这个基准。
# 为什么需要它：旧版早期把伤害系数压到 0.26（贴身 1.8 血）才勉强可玩，
# 而提案第一档就是 0.60 —— 直接照搬会让开局按 4.2 血/下被贴死。
# 这里把接触/弹体基伤整体压到 0.6，使 0.60×0.6=0.36（贴身 2.5 血）贴近旧手感，
# 而封顶档 1.00×0.6=0.60（贴身 4.2 血）—— 配合「同屏 16 + 高威胁槽位 3」
# 让后期压力来自招式组合而不是贴脸磨血。
ENEMY_DAMAGE_BASE_SCALE = 0.60

# 敌人攻击频率最多比基准快 8%（提案 §2），超过就不许再加快。
MAX_ENEMY_ATTACK_SPEED_BONUS = 0.08
# 招式结束后的低压窗口：敌人攻击后至少安静这么久（提案 §2）
ENEMY_ATTACK_RECOVERY_WINDOW = 0.6
# 战场同时弹体上限（提案 §2：普通 48 / 精英 64 / 首领 72）
PROJECTILE_CAPS = {"battle": 48, "elite": 64, "boss": 72}
# 精英（带词缀）出现概率（玩家口径：普通房到一定程度后按概率刷，精英房高概率刷）
ELITE_NORMAL_ROOM_FROM_BATTLE = 8    # 普通战斗房从第 8 战起才可能出现精英
ELITE_CHANCE_NORMAL_ROOM = 0.10      # 普通房单只刷成精英的概率
ELITE_CHANCE_ELITE_ROOM = 0.80       # 精英房单只刷成精英的概率（剩下的是普通小怪）
ELITE_SECOND_AFFIX_CHANCE = 0.25     # 精英房里再叠第二词缀的概率

# 首领名字（按精灵键）：血条上要显示"是谁"，玩家才知道自己在打什么
BOSS_NAMES = {
    "boss_furnace": "熔炉守望者", "boss_tide": "潮汐贤者", "boss_hive": "蜂巢主脑",
    "boss_mirror": "镜界剑士", "boss_final": "裂界炉心",
}

# 高威胁攻击源（提案 §2 点名：追踪、锁定、冲锋、自爆、持续地面伤害、强制位移）
HIGH_THREAT_KINDS = frozenset({"charger", "bomber", "artillery", "summoner", "leaper",
                               "sparker", "mantis", "weaver", "sentry", "warden"})

# 每房资源预算（提案 §3）：怪物数量不再线性决定总收益。
# (房型, 经验下限, 经验上限, 金币下限, 金币上限)
ROOM_BUDGETS: dict[str, tuple[int, int, int, int]] = {
    "battle": (40, 60, 22, 34),
    "elite": (50, 70, 30, 45),
    "miniboss": (45, 65, 25, 40),
    "final_boss": (30, 45, 18, 30),   # 最终战普通掉落更低，奖励来自结局
}
# 预算每 5 战提高 5%，20 战封顶 1.2 倍
BUDGET_STEP_PER_5_BATTLES = 0.05
BUDGET_CAP_MULTIPLIER = 1.2


# ===== 数值平衡改进提案 §4 / §10.1：武器成长模板 =====
# Lv1–5 累计伤害倍率：+12% / +10% / +10% / +13%（满级 ≈ +52%）
FORGE_DAMAGE_MULTIPLIER: tuple[float, ...] = (1.0, 1.12, 1.232, 1.355, 1.529)
# 攻速总加成上限 25%（提案 §10.1：不出现「伤害+攻速+数量」三线齐涨）
MAX_ATTACK_SPEED_BONUS = 0.25
# 近战优势（提案 §4）：攻击距离 +20%、基础穿透 1（单次命中 2 敌）、
# 命中有 0.04 秒动作停顿（见 _on_weapon_hit）
MELEE_RANGE_BONUS = 1.20
# 专精奖励（机制效率，不是统一伤害乘区）
MELEE_SPECIALISED_KNOCKBACK = 0.25
RANGED_SPECIALISED_PIERCE = 1
# 法术专精：反应范围 ×1.25（不给统一伤害乘区）
SPELL_SPECIALISED_REACTION_RADIUS = 1.25
MELEE_BASE_PIERCE = 1
MELEE_HIT_STOP = 0.04

# 弹药分裂：最多 2 组、每发只继承 35% 伤害（玩家反馈"捡几件分裂就能秒掉首领"）
# 提案 §13.8.3：分裂副弹最多 2 枚（= 1 组），副弹 35%，不递归
MAX_SPLIT_GROUPS = 1
SPLIT_FRAGMENT_DAMAGE = 0.35

# 属性软上限（提案 §10.3）：超过部分只按 50% 生效，避免满局外点数碾压前期
SOFT_CAP_DAMAGE = 0.25
SOFT_CAP_ATTACK_SPEED = 0.20
SOFT_CAP_CRIT_CHANCE = 0.12
SOFT_CAP_MOVE_SPEED = 0.15

# 提案 §10.3：前三次升级保证出现一项基础属性
GUARANTEED_BASIC_PICKS = 3
GUARANTEED_BASIC_STATS = ("damage", "attack_speed", "max_health", "dodge_cooldown")


def _soft_cap(value: float, cap: float) -> float:
    """软上限：前 cap 全额生效，超出部分按 50% 递减。"""
    if value <= cap:
        return value
    return cap + (value - cap) * 0.5


# 附录 H8：区域主题（1 锈蚀前哨 / 2 潮汐档案馆 / 3 折叠温室）
AREA_THEME_BY_AREA = {1: "rust", 2: "tide", 3: "greenhouse"}

# 出战武器环绕（策划案 §439：武器是环绕晶核的轨道模块，不由角色手持）
WEAPON_ORBIT_RADIUS = 19.0
WEAPON_ORBIT_SPEED = 0.85        # 弧度/秒（待机）
WEAPON_ORBIT_SPEED_MOVING = 1.5  # 移动时转得更快，表现推进感
WEAPON_ORBIT_MODULE = 12         # 轨道模块边长（px）

PLAYER_SPRITE_SIZE = 32

# 闪避参数（试玩反馈：闪避太弱、移动中按了没感觉）
DODGE_SPEED_MULT = 2.2       # 闪避期间移动速度倍率
DODGE_DURATION = 0.16        # 冲刺持续时间（位移 ≈ 32px）
DODGE_IFRAMES = 0.30         # 无敌时间（略长于冲刺，容错更好）
DODGE_COOLDOWN = 1.5         # 冷却

# H3 主角帧表：每帧时长（秒）
PLAYER_ANIM_FPS = {
    "idle": 0.16, "move": 0.08, "dodge": 0.05, "hurt": 0.04, "death": 0.056,
}
PLAYER_HURT_TOTAL = 0.12     # 受击 3 帧总长（闪白不超过 0.16s）
PLAYER_DEATH_TOTAL = 0.45    # 死亡 8 帧总长

# 道具图标在列表里的显示边长（列表行距 15px，留 3px 余量）
ICON_DISPLAY_SIZE = 12

# 敌人贴图显示边长（源图 24x24，与玩家 32x32 的比例保持协调）
ENEMY_SPRITE_SIZE = 24

# 附录 H3：敌人精灵尺寸分级（px）
# 贴图实际尺寸（加载时以文件为准；此表用于测试与兜底判断）
ENEMY_SPRITE_SIZES: dict[str, int] = {
    # 群怪 / 幼体：16x16
    "swarm": 16, "leech": 24, "spawner": 24, "shade": 16, "drone": 16,
    # 普通近战 / 远程：20-24
    "ranged": 20, "leaper": 24, "charger": 24, "thief": 20, "sparker": 24,
    "pyromancer": 20, "tripler": 24, "burrower": 32, "mirror": 24, "banner": 20,
    # 重型 / 特种：28-32
    "brute": 32, "bulwark": 32, "artillery": 24, "warden": 24,
    "bomber": 24, "summoner": 28, "healer": 24, "shielder": 28,
    # §7 扩充名录 E17–E30（数值与已落盘贴图的文件尺寸一致）
    "beetle": 24, "spider": 24, "knight": 32, "weaver": 24, "lantern": 20,
    "snail": 28, "mantis": 24, "batswarm": 16, "nun": 28, "drill": 32,
    "hedgehog": 24, "parasite": 16, "sentry": 24,
}
# 首领尺寸：小首领 64，最终首领 112
# §7：敌人 6 状态帧时长（秒/帧）
ENEMY_ANIM_FPS = {"idle": 0.16, "move": 0.10, "windup": 0.15,
                  "attack": 0.08, "recovery": 0.12, "hurt": 0.06, "death": 0.075}
# §3 弹体库：每种弹体一个固定剪影（+x 为前进方向），按 8 方向量化绘制。
# body/core/accent 都写成以弹体中心为原点的整数像素坐标。
BULLET_LIBRARY: dict[str, dict] = {
    # shape = solid（多边实心）/ needle（细长针）/ bolt（锯齿折线）/ spore（菌帽+柄）
    "light_bolt": {
        "name": "直线轻弹", "color": (0xD6, 0xF0, 0xF8), "tail": 3, "accent": "",
        "shape": "solid",
        "body": [(2, 0), (1, -1), (-1, -1), (-2, 0), (-1, 1), (1, 1)],
        "core": [(1, 0)],
    },
    "heavy_shell": {
        "name": "重型炮弹", "color": (0xFF, 0xC2, 0x5C), "tail": 4, "accent": "flame",
        "shape": "solid",
        "body": [(3, 0), (1, -3), (-2, -2), (-3, 0), (-2, 2), (1, 3)],
        "core": [(1, 0), (0, -1), (0, 1)],
    },
    "pierce_needle": {
        "name": "穿透针", "color": (0xE6, 0xFA, 0xF6), "tail": 5, "accent": "",
        "shape": "needle",
        "body": [(5, 0), (2, -1), (-4, -1), (-4, 1), (2, 1)],
        "core": [(5, 0), (4, 0)],
    },
    "pellet": {
        "name": "霰射弹", "color": (0xF2, 0xF6, 0xFA), "tail": 1, "accent": "",
        "shape": "solid",
        "body": [(1, -1), (1, 1), (-1, 1), (-1, -1)],
        "core": [],
    },
    "homing_bolt": {
        "name": "追踪弹", "color": (0xFF, 0x7E, 0xD8), "tail": 3, "accent": "pupil",
        "shape": "solid",
        "body": [(3, 0), (1, -2), (-2, -2), (-3, 0), (-2, 2), (1, 2)],
        "core": [(1, 0), (1, -1), (1, 1)],
    },
    "boomerang": {
        # 月牙用折线画（多边形填充会把弯口填平，看不出月牙）
        "name": "回旋弹", "color": (0x8A, 0xB4, 0xFF), "tail": 0, "accent": "",
        "shape": "arc",
        "body": [(2, -2), (3, 0), (2, 2), (0, 1), (-1, 0), (0, -1)],
        "core": [(2, 0)],
    },
    "fragment": {
        "name": "爆炸碎片", "color": (0xFF, 0x8A, 0x52), "tail": 1, "accent": "",
        "shape": "solid",
        "body": [(2, -2), (2, 2), (-2, 2)],
        "core": [],
    },
    "fireball": {
        "name": "火球", "color": (0xFF, 0x9A, 0x4A), "tail": 3, "accent": "flame",
        "shape": "solid",
        "body": [(4, 0), (2, -2), (0, -3), (-2, -2), (-2, 2), (0, 3), (2, 2)],
        "core": [(3, 0), (2, -1), (2, 1)],
    },
    "frost_needle": {
        "name": "霜针", "color": (0x9E, 0xE0, 0xFF), "tail": 3, "accent": "",
        "shape": "needle",
        "body": [(4, 0), (1, -2), (-2, -1), (-2, 1), (1, 2)],
        "core": [(3, 0)],
    },
    "lightning_arrow": {
        "name": "雷矢", "color": (0xFF, 0xE8, 0x5C), "tail": 0, "accent": "",
        "shape": "bolt",
        "body": [(5, -1), (2, -1), (1, 1), (-1, -2), (-3, -1), (-2, 1), (-4, 2)],
        "core": [],
    },
    "poison_spore": {
        "name": "毒孢", "color": (0x9A, 0xE0, 0x6E), "tail": 2, "accent": "cap",
        "shape": "spore",
        "body": [(2, -1), (1, -2), (-2, -2), (-3, -1), (-2, 0), (2, 0)],
        "core": [],
    },
    "arcane_star": {
        "name": "奥术星弹", "color": (0xC4, 0x9C, 0xFF), "tail": 2, "accent": "spikes",
        "shape": "solid",
        "body": [(1, -1), (1, 1), (-1, 1), (-1, -1)],
        "core": [(0, 0)],
    },
    "water_drop": {
        "name": "水滴", "color": (0x86, 0xD8, 0xF0), "tail": 2, "accent": "",
        "shape": "solid",
        "body": [(3, 0), (1, -2), (-1, -2), (-2, 0), (-1, 2), (1, 2)],
        "core": [(2, 0)],
    },
}
DEFAULT_BULLET = "light_bolt"

MINIBOSS_SPRITE_SIZE = 64
FINAL_BOSS_SPRITE_SIZE = 112

# 稀有材料只从“精英职责”敌人掉落；普通小怪与可破坏物不掉材料。
# 敌人词缀（第 12 步内容扩充）：只加一条可读的行为差异，不做纯数值皮肤。
# 附录 H2：元素 → 语义色（子弹尾迹、状态徽记、反应特效共用同一张表）
ELEMENT_COLORS: dict[str, tuple[int, int, int]] = {
    "wet": (0x64, 0xBF, 0xFF),
    "fire": (0xFF, 0x68, 0x47),
    "ice": (0x76, 0xCF, 0xFF),
    "lightning": (0xFF, 0xE6, 0x6D),
    "poison": (0x91, 0xE3, 0x6A),
    "metal": (0xC5, 0xD0, 0xDC),
    "arcane": (0xB5, 0x8C, 0xFF),
}

class HUD_LAYOUT:
    """战斗 HUD 定稿坐标（策划案 §14，逻辑画布 480x270）。

    所有卡片位置集中在这里，改版式只改这张表。
    """

    PANEL = (0x10, 0x15, 0x22)      # 深空底（信息底板）
    CARD = (0x1B, 0x26, 0x38)       # 夜蓝面板
    LINE = (0x40, 0x53, 0x6C)       # 钢蓝描边
    TEXT = (0xE7, 0xF2, 0xF2)       # 冷白文字
    DIM = (0x9B, 0xAE, 0xBB)        # 雾灰文字
    GOLD = (0xFF, 0xC8, 0x57)       # 炉金（焦点/金币）
    CYAN = (0x46, 0xE6, 0xD2)       # 主角青（护盾/经验）
    MAGENTA = (0xF4, 0x5B, 0xCE)    # 洋红（危险）
    HP_GREEN = (0x65, 0xD9, 0x8B)   # 生命绿
    HP_LOW = (0xFF, 0x68, 0x47)     # 低血橙红

    # ---- 附录 H2 元素语义色（唯一主用途，禁止混用）----
    ICE = (0x76, 0xCF, 0xFF)        # 冰附着/冻结
    LIGHTNING = (0xFF, 0xE6, 0x6D)  # 雷附着/过载
    POISON = (0x91, 0xE3, 0x6A)     # 毒附着/毒区
    METAL = (0xC5, 0xD0, 0xDC)      # 金属化/装甲
    ARCANE = (0xB5, 0x8C, 0xFF)     # 奥术印记/法阵
    WET = (0x64, 0xBF, 0xFF)        # 湿润
    XP = (0x64, 0xD9, 0xF2)         # 经验晶片/经验条
    COIN = (0xF6, 0xC0, 0x4B)       # 金币
    FIRE = (0xFF, 0x68, 0x47)       # 火附着/火焰攻击
    ALLY = (0x46, 0xE6, 0xD2)       # 友军/护盾
    INK = (0x10, 0x15, 0x22)        # 最深描边

    # ---- 各卡片 (x, y, w, h)：坐标对齐资产清单 §11.1 线框规格 ----
    STATUS_CARD = (6, 6, 108, 30)       # 左上：生命条 + 数值 + 护盾条（收窄，少挡画面）
    ROOM_CARD = (366, 6, 108, 40)       # 右上：房间序号 / 房型 / 计时
    BOSS_BAR = (118, 6, 238, 8)         # §11.1 首领战血条（右侧留 2px 给房间卡）
    BATTLEFIELD = (6, 40, 468, 126)     # 战场（不放常驻文字，也不压 HUD）
    # 注：§11.1 写的是 140×36（12px/行），但当前小字号实际高 16px，
    # 三行需要 48px，否则行与行互相压字。这里按可读性取 48。
    SPECIAL_COL = (6, 178, 140, 48)     # 特殊装备三行（16px/行）
    CURSE_STRIP = (6, 210, 128, 14)     # 随身诅咒图标条（贴左下角，不挡战场）
    WEAPON_ROW = (354, 218, 120, 46)    # §11.1 右下：四武器 2×2，每槽 56×20
    EXP_CARD = (6, 226, 128, 38)        # 左下：经验条 + 等级 + 金币
    TOAST_BAR = (146, 196, 180, 12)     # 状态/提示条（避让左右两列）
    KEY_HINT = (330, 168, 144, 40)      # 操作提示
    STAT_LINE = (140, 253, 210, 11)     # 底栏属性摘要（让开右下武器槽）
    EXP_BAR = (10, 240, 120, 4)         # 经验条（画在左下资源卡内部）
    STAT_LINE_FALLBACK = (6, 253, 468, 11)

    # 左上状态卡内部
    HP_BAR = (18, 10, 84, 6)
    SHIELD_BAR = (18, 17, 84, 3)
    HP_ICON = (9, 10, 10, 10)
    SHIELD_ICON = (9, 20, 10, 10)
    STATUS_ICON = (78, 21, 10, 10)      # 状态图标起点（最多 3 个 10×10，卡内对齐）

    # 武器槽：2×2，每槽 56×20，间距 4
    WEAPON_SLOT_W = 56
    WEAPON_SLOT_H = 20
    WEAPON_SLOT_GAP = 4

    # 安全边距
    MARGIN = 4


ENEMY_AFFIXES = {
    "swift": ("迅捷", "移速 +60%，生命 -20%"),
    "armored": ("坚甲", "生命 +80%，移速 -25%"),
    "volatile": ("易爆", "死亡时小范围爆炸"),
    "regen": ("自愈", "每秒回复生命"),
    # ---- 本轮补齐的四个（提案 §13 的 8 词缀口径）----
    "splitter": ("裂殖", "死亡时分裂成 2 只小怪"),
    "barrier": ("屏障", "周期性获得可打破的护盾"),
    "blazing": ("炽爆", "接触时给玩家挂燃烧，自身带火环"),
    "hunter": ("猎手", "脱离战斗后加速追击，命中带短冲刺"),
}
ENEMY_KIND_NAMES = {
    "swarm": "群怪", "ranged": "远程射手", "brute": "重型", "bomber": "自爆者",
    "spawner": "分裂者", "artillery": "定点炮手", "leaper": "跳跃突袭",
    "banner": "增益旗手", "leech": "吸血者", "healer": "治疗者",
    "mirror": "镜壳蜥蜴", "thief": "盗火者", "summoner": "裂隙召唤者",
    "shielder": "持盾者", "tripler": "三连射手", "charger": "冲锋兵",
    "warden": "结界卫士", "sparker": "电痕兽", "burrower": "潜地兽", "shade": "影行者",
    "bulwark": "壁垒巨像", "drone": "浮游机蜂", "pyromancer": "焰术士",
    # §7 扩充名录 E17–E30（E20 已并入 bomber）
    "beetle": "炉渣甲虫", "spider": "跳蛛", "knight": "磁轨骑士",
    "weaver": "符文织网者", "lantern": "追魂灯", "snail": "霜壳蜗牛",
    "mantis": "毒针螳螂", "batswarm": "以太蝠群", "nun": "维修修女",
    "drill": "矿井钻头", "hedgehog": "玻璃刺猬", "parasite": "空壳寄生体",
    "sentry": "断电哨机",
}
# §8.2 诅咒调参：集中在这里，别散进各战斗方法
GLASS_MAGAZINE_DOWNTIME = 2.0     # C11 武器停机秒数
BARBED_HP_COST = 1.0              # C12 每次闪避的扣血
BARBED_CRIT_WINDOW = 3.0          # C12 闪避后必暴窗口
ECHO_GOLD_STEP = 10               # C13 每多少金币结算一次
ECHO_GOLD_REWARD = 5              # C13 每次结算额外金币
HUNGRY_KILL_STEP = 15             # C14 每多少击杀叠一层
HUNGRY_MAX_STACKS = 10
HUNGRY_DAMAGE_PER_STACK = 0.04    # C14 每层 +4% 伤害
RED_FOG_MELEE_BONUS = 0.35        # C15 近战伤害加成
RED_FOG_CROWD = 12                # C15 敌人达到多少只时视野变暗
SILENT_BELL_WARN_SCALE = 1.25      # C23 预警时长倍率
CLICK_FOCUS_GUARD = 0.20           # 窗口刚获得焦点时忽略点击的时长（秒）
PORTAL_OPEN_TIME = 0.75            # 清场后传送门开启动画时长（秒）
# §9 召唤实体部署三段动画（提案美术清单 §9 明确要求「不能凭空 pop-in」）：
# 轮廓圈 0.18s → 部件由下向上拼装 0.24s → 核心点亮 0.12s，合计 0.54s。
DEPLOY_RING_TIME = 0.18
DEPLOY_RAISE_TIME = 0.24
DEPLOY_CORE_TIME = 0.12
DEPLOY_TOTAL_TIME = DEPLOY_RING_TIME + DEPLOY_RAISE_TIME + DEPLOY_CORE_TIME
DEPLOY_ALLY_COLOR = (0x46, 0xE6, 0xD2)
ROOM_SPAWN_GRACE = 1.6             # 进战斗房后的刷怪缓冲（秒）
STATION_LABEL_WIDTH = 54           # 台子名牌最大宽度（台子间距约 60，再宽会互相压字）
# 回血相关上限（试玩反馈：回血太猛）
# 玩家再次要求削弱回血（「继续削弱回血」）：休息、升级治疗、吸血、击杀回血、
# 每房回血总量全线再降一档。
REST_HEAL_RATIO = 0.15             # 休息台回复最大生命的比例（0.22 → 0.15）
UPGRADE_HEAL_AMOUNT = 9.0          # 升级卡「治疗」回复量（13 → 9）
# 吸血削弱（玩家反馈「吸血过于强势」）：
# 总量上限 18% → 8%，单次回血 3 → 1.2，并新增「每秒回血上限 6% 最大生命」，
# 避免多把武器同时命中时瞬间回满。
LIFESTEAL_CAP = 0.018              # 吸血总量上限（4% → 2.5% → 1.8%）
LIFESTEAL_PER_HIT_CAP = 0.2        # 单次命中最多回多少血（0.5 → 0.3 → 0.2）
LIFESTEAL_PER_SECOND_CAP = 0.008   # 每秒最多回多少（占最大生命的比例）
# 击杀回血：多件道具叠加后每杀一只最多回这么多（1.0 → 0.5 → 0.35）
HEAL_ON_KILL_CAP = 0.35
# 提案 §13.8.3：击杀回血每房总量上限 6 点、同一秒最多 1 点
HEAL_ON_KILL_ROOM_BUDGET = 6.0
HEAL_ON_KILL_PER_SECOND = 1.0
HEAL_ON_KILL_TICK = 1.0
# 提案 §13.8.3：击杀爆发不再线性叠加，只取拥有的最高一档（按稀有度）
KILL_BURST_BASE = 12.0
# 文档四档（普通 25% / 罕见 35% / 史诗 45% / 传说 55%）映射到五档稀有度：
# rare 与 uncommon 同档，避免「稀有比罕见更强」的隐性加伤。
KILL_BURST_TIERS = {"common": 0.25, "uncommon": 0.35, "rare": 0.35,
                    "epic": 0.45, "legendary": 0.55}
KILL_BURST_RADIUS = 26.0
# 提案 §13.8.3：命中爆炸 0.8 秒一次、20% 伤害、最多 3 个目标
EXPLODE_COOLDOWN = 0.8
EXPLODE_RATIO = 0.20
EXPLODE_MAX_TARGETS = 3
# 提案 §13.8.3：连锁 0.8 秒一次、25% 伤害、只跳一个新目标
CHAIN_COOLDOWN = 0.8
CHAIN_RATIO = 0.25
# 提案 §13.8.3：回声脉冲固定 25% 原伤害、0.8 秒内置冷却、不叠层
ECHO_RATIO = 0.25
# 提案 §13.8.1 的逐件改稿
NAIL_PIN_TIME = 0.25            # 锈钉：普通敌被钉住
NAIL_PIN_TARGET_COOLDOWN = 2.0  # 同一目标 2 秒一次
NAIL_PIN_BOSS_SLOW = 0.95       # 首领只减速 5%
NAIL_PIN_BOSS_TIME = 0.5
ARMOR_BREAK_HITS = 3            # 磨石：近战同一目标第 3 次命中破甲
ARMOR_BREAK_TIME = 2.0
ARMOR_BREAK_BOSS_TIME = 1.0
ARMOR_BREAK_WINDOW = 6.0        # 连击计数在这么久没有命中就清零
LONG_BARREL_SPEED_SCALE = 1.25  # 长管：远程弹速 +25%
LONG_BARREL_INTERVAL_SCALE = 1.08   # 发射间隔 +8%（更慢）
MELEE_LIFESTEAL_PER_HIT = 0.2   # 油布：近战每次回血
MELEE_LIFESTEAL_PER_SECOND = 0.6
# 提案 §13.8.1 第二批
KILL_STREAK_TARGET = 3          # 玻璃棘轮：连续击杀 3 只
KILL_STREAK_HEAL = 2.0          # 之后一次闪避回 2 点
KILL_STREAK_ROOM_CAP = 2        # 每房最多 2 次
HUNTER_MARK_RATIO = 0.25        # 猎手标记：额外一次基础伤害的 25%
HUNTER_MARK_COOLDOWN = 2.0      # 每个目标 2 秒一次
MOVEMENT_PIERCE_TIME = 1.0      # 弓弦：连续移动满 1 秒
IDLE_WINDUP_IDLE = 2.0          # 击发簧：停火超过 2 秒
IDLE_WINDUP_SCALE = 0.80        # 下一次齐射间隔 −20%
DODGE_RELOAD_SCALE = 0.85       # 线圈：闪避后下一次装填 ×0.85
COIN_TOSS_ROOM_CAP = 12         # 贪财钱袋：每房最多 12 次投币弹
COIN_TOSS_DAMAGE = 7.0
GOLD_LOSS_ON_HIT_RATIO = 0.10   # 受击丢掉未吸取金币的 10%
GLASS_CANNON_FOCUS_BONUS = 1.25 # 玻璃重炮：选中武器 +25%
GLASS_CANNON_OTHER_SCALE = 0.90 # 其余武器 −10%
TOXIN_TRAIL_COOLDOWN = 3.0      # 毒瓶：同一目标 3 秒一次
TOXIN_TRAIL_TIME = 1.1          # 毒迹在地面留多久
STORM_JUMP_COOLDOWN = 1.0       # 雷结：跳跃电 1 秒冷却
STORM_JUMP_RATIO = 0.35
# 提案 §13.8.2 第一批
CRIT_WEAK_POINT_TIME = 2.0      # 冷透镜：破绽标记持续
CRIT_WEAK_POINT_BONUS = 1.05    # 破绽期间受伤 +5%
CRIT_WEAK_POINT_COOLDOWN = 6.0  # 同一目标多久可以再被标一次
REACTION_EXPLODE_RATIO = 0.20   # 电弧线圈：反应伤害的 20%
REACTION_EXPLODE_RADIUS = 16
GAMBLER_LOCK_TIME = 6.0         # 赌徒骰：封锁武器槽 6 秒
PRISM_SLOW_BASE = 0.04          # 棱珠：命中减速 4%
PRISM_SLOW_CRIT = 0.10          # 暴击时 10%
PRISM_SLOW_TIME = 0.7
SPELL_PUDDLE_TIME = 3.0         # 雷瓶：水洼存在时间
SPELL_PUDDLE_RADIUS = 18
# 提案 §13.8.2 第二批
FROST_REACTION_NAMES = ("frost", "freeze", "shatter", "ice")
EMBER_DEATH_LINE_TIME = 0.6     # 余烬结：燃烧敌死亡后的火线
EMBER_DEATH_LINE_ROOM_CAP = 8
BOUNCE_DECAY = 0.65             # 折射晶核：每次弹跳衰减到 65%
BOUNCE_MAX = 2                  # 最多弹 2 次
PIERCE_NEEDLE_HITS = 3          # 星针：穿透到第 3 个目标
PIERCE_NEEDLE_TIME = 1.2        # 减速针存在时间
PIERCE_NEEDLE_SLOW = 0.55
# 提案 §13.8.2 第三批
CRIT_WINDUP_CUT = 0.15          # 快速引信：普通敌蓄力条削减
CRIT_WINDUP_CUT_BOSS = 0.08     # 首领削减
PHASE_THROUGH_TIME = 0.35       # 相位网：闪避后的穿越窗口
PHASE_THROUGH_ROOM_CAP = 4      # 每房最多 4 次
# 提案 §13.8.2 第四批
BURN_SPREAD_TARGETS = 2         # 焚核：火烧到最多 2 个目标
FORGE_SLAG_DISCOUNT = 30        # 炉心余烬：炉渣币可抵的锻造费
SHIELD_PIERCE_CHARGE = 0.5      # 深钻头：停火蓄势时间
SHIELD_PIERCE_SPEED_PENALTY = 0.10   # 蓄势期间攻速惩罚
DODGE_FAN_SHARDS = 3            # 扇形挡板：闪避后三片碎片
DODGE_FAN_ROOM_CAP = 10
DODGE_FAN_DAMAGE = 6.0
TWIN_MIRROR_RATIO = 0.35        # 双生灵魂：复制弹 35%
TWIN_MIRROR_COOLDOWN = 0.8
# 提案 §13.10-B 重做件
AEGIS_BLOCK_RADIUS = 26.0       # 圣盾碎片：挡弹判定半径
CINDER_SHARDS_COUNT = 3         # 灰烬护甲：受击弹出碎片数
CINDER_SHARDS_DAMAGE = 4.0
CINDER_SHARDS_COOLDOWN = 2.0
HOOK_SNAG_TIME = 0.6            # 钩刺：挂住目标时长
HOOK_SNAG_SLOW = 0.50
HOOK_SNAG_BOSS_SLOW = 0.85
LOW_HP_THRESHOLD = 0.35         # 铁骨髓：残血阈值
LOW_HP_KNOCKBACK_SCALE = 2.4
QUIET_STEP_TIME = 0.3           # 静步：锁定闪避方向
TURRET_MARK_TIME = 3.0          # 炮台标记有效期
ASH_CROWN_ROOM_CAP = 3          # 灰烬王冠：每房 3 次闪避火线
BLAST_SEED_COUNT = 3            # 爆裂种子：精英死亡留 3 枚
BLAST_SEED_DAMAGE = 8.0
BLAST_SEED_RADIUS = 22.0
EMBER_VEIN_COOLDOWN = 2.0       # 余烬导管：同目标 2 秒一次
GALE_PUSH_FORCE = 22.0          # 疾风靴：推波位移
GALE_PUSH_COOLDOWN = 2.0
LATTICE_SLOW_RADIUS = 20.0      # 晶格连线：减速范围
LATTICE_SLOW_TIME = 1.2
SCOUT_BEE_COUNT = 3             # 侦察蜂：3 个目标
ENTRY_CRACK_TIME = 0.26         # 入口特效时长（用户反馈「太夸张」，收到 0.26 秒）
ENTRY_CRACK_MAX = 4             # 同屏最多几道入口特效（后期刷怪量大时不再糊屏）
ENTRY_CRACK_CROWDED = 10        # 场上敌人超过这么多就不再画入口特效
ENTRY_CRACK_MAX_RADIUS = 15     # 半径上限（原 30px 太大）
DISCOUNT_CHIP_VALUE = 25        # 折扣筹码：可抵的锻造费
SCOPE_MAGNET_TIME = 2.0         # 落点预览：闪避后的拾取吸附时长
SCOPE_PREVIEW_RADIUS = 26.0     # 落点预览的标记半径
MIRROR_STAND_WIDTH = 28         # 镜台尺寸
MIRROR_STAND_HEIGHT = 12
MIRROR_STAND_CHARGE = 4.0       # 镜台充能间隔
THORN_PYRE_RADIUS_SCALE = 1.6   # 反应扩幅
THORN_PYRE_COOLDOWN_BONUS = 1.0
ECHO_COOLDOWN = 0.8
# 每局战斗（每个房间）玩家能从战斗效果里回复的总量上限（占最大生命比例）。
# 玩家要求「规定每局战斗有回血上限」——否则吸血 + 击杀回血叠起来等于无敌。
# 奖励房的额外格子：金币与神器碎片都是概率出现（玩家要求不再固定刷）
REWARD_GOLD_CHANCE = 0.55
REWARD_MATERIAL_CHANCE = 0.45
ROOM_HEAL_CAP_RATIO = 0.22
# 击退：武器打出去的推力（用户反馈击退太弱，整体上调）
# 初始手感（玩家要求：开局就该有击退感、攻速别太黏）
# 攻速：基础间隔 0.65 → 0.58（≈ +12% 出手频率）；击退：弹体 92→118、近战 120→152（+28%）
BASE_ATTACK_INTERVAL = 0.58
# 法术弹的基础微追踪（弧度/秒）：让法球会拐一点，和远程的直线弹在观感/手感上都不同
SPELL_BASE_HOMING = 1.1
# 击退：118/152 只能推动 ~17px，而敌人自己会以 90px/s 追回来，
# 净位移几乎为零 —— 玩家反馈「击退太少」。现在按「一次命中推开约 1.5 个身位」标定。
PROJECTILE_KNOCKBACK = 300.0
MELEE_KNOCKBACK = 360.0
# 击退速度衰减系数（越小越快停）。7.0 → 5.5 让同一初速多推 27% 的距离。
KNOCKBACK_DAMPING = 5.5
# 首领完全不吃击退（玩家反馈「首领会一直被推到房间边缘/屏幕外」）。
# 系数在 Enemy.take_damage 里统一生效 —— 任何击退来源都推不动它。
BOSS_KNOCKBACK_SCALE = 0.0
# 首领招式伤害倍率：杂兵的伤害倍率对首领不够看，这里额外加成
BOSS_DAMAGE_SCALE = 1.5
# 击退速度上限：四把武器同帧命中时会叠加，超过这个速度就会把人钉穿到墙上
MAX_KNOCKBACK_SPEED = 430.0

ELITE_FRAME_SHOW_TIME = 1.2        # 精英房金色断角框只在场 1.2 秒
RUSTED_FORGE_COST_SCALE = 1.5     # C16 锻造成本倍率
RUSTED_FORGED_BONUS = 0.05        # C16 每锻造等级额外伤害
SWARM_EXTRA_FOLLOWERS = 2         # C17 额外随从数
SWARM_FOLLOWER_DAMAGE_SCALE = 1.3
FOLLOWER_HEALTH = 42.0            # 随从血量（玩家反馈「存活偏弱」：24 → 42）
FOLLOWER_REVIVE_TIME = 12.0       # 随从阵亡后多久复活
FOLLOWER_REVIVE_INVULN = 1.5      # 复活后的无敌时间
FOLLOWER_REVIVE_HEAL_RATIO = 0.6  # 复活时恢复的血量比例
SWARM_BERSERK_CHANCE = 0.25       # C17 随从失控概率
# ---- 场地危害（策划案 A7）----
# 硬规则：三段式（预告 → 生效 → 退场/冷却）、预告 ≥0.65s、每次 6–10% 最大生命、
# 连续命中 0.8s 间隔、按战斗进度开放、危险占地很小且不落在玩家脚下。
HAZARD_WARN_TIME = 0.75          # 预告时长（首领房更长，见 _hazard_warn_time）
HAZARD_WARN_TIME_BOSS = 0.9
HAZARD_ACTIVE_TIME = 2.0         # 生效时长（A7.2 岩浆裂池：生效周期不超过 2 秒）
HAZARD_TICK = 0.5                # 岩浆池每 0.5 秒结算一次（A7.2）
HAZARD_HIT_INTERVAL = 0.5        # 同一危害连续命中的最小间隔
HAZARD_DAMAGE_RATIO = 0.03       # 每次伤害占玩家最大生命的比例（A7.2 站入 3%/0.5s）
HAZARD_CRUST_TIME = 3.0          # 岩浆结黑壳的时间（A7.2 退场 = 黑壳 3 秒）
HAZARD_RADIUS = 26               # 判定半径（= 3×3 地砖的一半 + 2px 溢出）
HAZARD_TILE = 16                 # 房间地砖边长（美术基准 16px 网格）
HAZARD_TILE_SPAN = 3             # 岩浆池 = 3×3 块地砖（48×48，范围比原来大一倍）
HAZARD_FIRST_BATTLE = 6          # 战斗 6 起才出现
HAZARD_SECOND_BATTLE = 21        # 战斗 21 起最多两种
HAZARD_AREA_THEMES = {
    1: ("熔炉喷口", (255, 148, 72)),
    2: ("高压排水", (120, 206, 240)),
    3: ("毒雾喷口", (150, 226, 120)),
}
RIFT_SCAR_RADIUS = 16
RIFT_SCAR_TICK = 1.2
HOURGLASS_EXTRA_ENEMIES = 4       # C19 清场后追加的敌人数
CYCLOPS_FOCUS_BONUS = 0.25        # C21 集火目标额外伤害
# §11.7 设置：四页签（画面/音频/操作/辅助）
SETTINGS_TABS = ("画面", "音频", "操作", "辅助")
# 面板几何：画布 480×270，面板把中间区域占满，并保证「操作」页 12 条按键全部落在框内。
# 行距/内边距集中在这里，绘制与鼠标命中测试共用同一套几何，不会各画各的。
SETTINGS_WINDOW = (56, 8, 368, 252)
SETTINGS_PAD = 10                 # 条目与面板左右边框的间距
SETTINGS_TITLE_HEIGHT = 20        # 标题条高度（16px 大字的墨迹约 16px，留 4px 余量）
SETTINGS_TABS_TOP = 24            # 页签行相对面板顶部的偏移
SETTINGS_TABS_HEIGHT = 16
SETTINGS_ROWS_TOP = 46            # 第一行条目相对面板顶部的偏移
SETTINGS_ROW_PITCH = 18           # 行距
SETTINGS_ROW_HEIGHT = 17          # 行高（12px 小字墨迹 11–12px + 2px 聚焦边框，上下各留 2px）
SETTINGS_TWO_COLUMN = 6           # 「操作」页排两列，每列 6 条（12 条单列塞不进面板）
SETTINGS_VALUE_WIDTH = 84         # 右侧取值框宽度
# 说明：音频系统已落地（assets/audio + audio.py），音频页的音量滑块是真的接上了，
# 只是本作没有背景音乐，所以音量只影响音效。
SETTINGS_ITEMS: dict[str, tuple[tuple[str, tuple[str, ...]], ...]] = {
    "画面": (
        ("scale", ("窗口 1x", "窗口 2x", "窗口 3x")),
        ("shake", ("震动 关", "震动 弱", "震动 强")),
        ("flash", ("闪光 关", "闪光 弱", "闪光 强")),
        ("damage_numbers", ("伤害数字 少", "伤害数字 中", "伤害数字 多")),
    ),
    "音频": (
        ("volume", ("音量 关", "音量 低", "音量 中", "音量 高")),
    ),
    "操作": (),
    "辅助": (
        # 说明：本作没有「蓄力」机制（大招是材料集齐即触发），
        # 所以这里不放「显示蓄力条」这种没有对应玩法的假开关。
        ("show_enemy_hp", ("敌人血条 关", "敌人血条 开")),
        ("show_fps", ("显示 FPS 关", "显示 FPS 开")),
    ),
}
DEFAULT_SETTINGS: dict[str, int] = {
    # damage_numbers：0=关 1=只显示暴击/大伤害 2=全部显示。
    # 默认 2：玩家要求「造成伤害时也展示出伤害数字」，想看少的可以自己调回去。
    "scale": 1, "shake": 1, "flash": 1, "damage_numbers": 2,
    "show_enemy_hp": 0, "show_fps": 0,
    "volume": 2,          # 音频页：0=关 1=低 2=中 3=高
}
# 键位表（只读展示，真实按键处理仍在事件循环里硬编码）
ACTION_KEYS: tuple[tuple[str, str], ...] = (
    ("移动", "WASD"), ("瞄准", "鼠标"), ("闪避", "Space"), ("交互", "E"),
    ("背包", "I"), ("暂停", "Esc"), ("确认", "Enter"), ("刷新商店", "R"),
    ("出售", "S"), ("切武器槽", "Tab"), ("地图", "M"), ("图鉴", "C"),
)
# §11.2 开始界面：左侧竖排按钮（高 18、间隔 4）
TITLE_MENU = ("new", "continue", "codex", "settings", "quit")
TITLE_MENU_LABELS = {"new": "开始新局", "continue": "继续进度",
                     "codex": "图鉴", "settings": "设置", "quit": "退出"}
TITLE_MENU_BOX = (28, 96, 132, 18)
TITLE_LOGO = (24, 18, 210, 52)
# 立绘框与背景环轨共用同一个圆心（之前两者各算一套，主角看着偏出圆圈）
TITLE_PORTRAIT_CENTER = (372, 142)
TITLE_PORTRAIT_SIZE = 120
TITLE_PORTRAIT = (TITLE_PORTRAIT_CENTER[0] - TITLE_PORTRAIT_SIZE // 2,
                  TITLE_PORTRAIT_CENTER[1] - TITLE_PORTRAIT_SIZE // 2,
                  TITLE_PORTRAIT_SIZE, TITLE_PORTRAIT_SIZE)
# §11.6 升级 / 奖励窗口
UPGRADE_WINDOW = (56, 40, 368, 190)
REWARD_WINDOW = (40, 38, 400, 194)
# §11.4 商人界面布局
SHOP_WINDOW = (18, 20, 444, 230)
SHOP_SHELF = (28, 44, 276, 168)
SHOP_DETAIL = (312, 44, 140, 168)
# §11.5 锻造界面布局
FORGE_WINDOW = (22, 24, 436, 222)
FORGE_SLOTS = (32, 42, 72, 36)        # 左列四槽（宽 72，高 36）
FORGE_PREVIEW = (116, 42, 188, 130)   # 中央预览
FORGE_COST_PANEL = (314, 42, 132, 130)
FORGE_FOOTER = (116, 184, 330, 46)
# §11.3 背包页签
BAG_TAB_NAMES = ("武器", "道具", "材料", "属性")
# §8.2 诅咒图标条最多显示几枚（其余折成 +N）
CURSE_STRIP_MAX_ICONS = 8
# §7 敌种档案：(基础生命, 每房生命成长, 半径, 速度, 刷怪权重, 出现区域下限)
# 速度基线 = 玩家站速 90：多数持平，快怪高于它，慢怪只留给重型/阵地型。
ENEMY_PROFILE: dict[str, tuple[float, float, int, float, float, int]] = {
    "swarm":      (9.0,  1.0, 4,  90.0, 34.0, 1),
    "ranged":     (16.0, 1.0, 6,  90.0, 12.0, 1),
    "brute":      (52.0, 2.0, 9,  90.0,  6.0, 1),
    "charger":    (30.0, 0.0, 7,  99.0,  3.0, 1),
    "tripler":    (26.0, 0.0, 6,  90.0,  3.0, 1),
    "drone":      (20.0, 0.0, 5, 103.5,  3.0, 1),
    "leech":      (32.0, 0.0, 7,  90.0,  3.0, 1),
    "sparker":    (22.0, 0.0, 5, 117.0,  3.0, 1),
    "spider":     (18.0, 0.0, 6, 103.5,  3.0, 1),
    "batswarm":   (12.0, 0.5, 4, 126.0,  3.0, 1),
    "bomber":     (11.0, 0.0, 5, 108.0,  3.0, 1),
    "artillery":  (24.0, 0.0, 7,  67.5,  3.0, 1),
    "spawner":    (24.0, 0.0, 7,  90.0,  3.0, 1),
    "leaper":     (36.0, 0.0, 7,  99.0,  3.0, 1),
    "shade":      (28.0, 0.0, 6,  90.0,  2.5, 1),
    "mantis":     (24.0, 0.0, 7, 108.0,  2.5, 1),
    "hedgehog":   (30.0, 1.0, 8,  72.0,  2.5, 1),
    "beetle":     (34.0, 1.0, 8,  72.0,  2.5, 1),
    "parasite":   (10.0, 0.0, 4, 117.0,  2.0, 1),
    "lantern":    (20.0, 0.0, 6,  90.0,  2.0, 1),
    "thief":      (20.0, 0.0, 6,  90.0,  1.5, 1),
    "banner":     (44.0, 0.0, 8,  90.0,  2.0, 1),
    "healer":     (40.0, 0.0, 8,  90.0,  2.0, 1),
    "burrower":   (34.0, 0.0, 7,  90.0,  2.0, 1),
    "pyromancer": (44.0, 0.0, 8,  90.0,  2.0, 1),
    "knight":     (40.0, 1.0, 8,  90.0,  2.0, 2),
    "weaver":     (26.0, 0.0, 7,  90.0,  2.0, 2),
    "snail":      (56.0, 2.0, 9,  54.0,  2.0, 2),
    "drill":      (44.0, 1.0, 9,  90.0,  2.0, 2),
    "nun":        (34.0, 0.0, 8,  90.0,  1.5, 2),
    "sentry":     (30.0, 1.0, 8,   0.0,  1.5, 2),
    "mirror":     (34.0, 0.0, 7,  90.0,  1.5, 1),
    "shielder":   (38.0, 0.0, 7,  90.0,  1.5, 1),
    "summoner":   (42.0, 0.0, 8,  76.5,  1.5, 1),
    "bulwark":    (52.0, 0.0, 9,  67.5,  1.5, 1),
    "warden":     (46.0, 0.0, 8,  72.0,  1.2, 1),
}
# 早期阶段（未过第一个商人）不出场的重装/特种敌种：开局只有轻装。
HEAVY_KINDS = frozenset({"brute", "bulwark", "warden", "summoner", "banner", "healer",
                         "nun", "knight", "drill", "sentry", "snail"})
# 远程/阵地型：不贴身，不参与近战碰撞与诱饵位移。
STATIONARY_KINDS = frozenset({"ranged", "artillery", "sentry"})
# §7 镜面傀儡：正面镜片把伤害压到 35%（侧面/背面是弱点，照常吃满伤害）
# 冰附着减速系数（每层）。5 层 → 0.35 倍速，配合冰壳视觉能明显看出"被冻住"
ICE_SLOW_PER_STACK = 0.18
# 弹体出膛点与目标的最小间距：低于这个值就把枪口收回到玩家中心
# （武器模块挂在玩家外侧 19px，贴身怪会被"绕过"从而打不中）
SPAWN_CLEARANCE = 24.0
# 远程类敌人主动保持的距离（策划案 §11：远程尝试保持标注射程；以前它们会贴脸挨打）
KITER_KINDS = ("artillery", "ranged", "pyromancer", "tripler")
KITER_PREFERRED_RANGE = 118.0
MIRROR_FRONT_DAMAGE_SCALE = 0.35
# 清场兜底：战斗房拖太久且只剩极少数怪时，关闭障碍物拦截，避免卡死
# 每种敌人的蓄力（预警）时长。玩家反馈「蓄力速度可以快一点」，
# 所以整体比第一版快 25–35%，同时所有蓄力都用实心预警（见 Enemy._draw_enemy_telegraph）。
# 表只在这里定义：Enemy.update 与预警绘制都读它，改一处即可，
# 不会出现「画的进度和真正的出手时刻对不上」。
ENEMY_WINDUP: dict[str, float] = {
    "leaper": 0.34,       # 跳劈（原 0.45）
    "artillery": 0.62,    # 炮击（原 0.90）
    "summoner": 0.50,     # 召唤（原 0.70）
    "pyromancer": 0.50,   # 火球（原 0.70）
    "tripler": 0.36,      # 三连射（原 0.50）
    "charger": 0.30,      # 冲锋（原 0.40）
    "ranged": 0.40,       # 远程点射（原 0.55）
    "bomber": 0.55,       # 自爆（原 0.80）
    "brute": 0.50,        # 重击（原 0.70）
    "knight": 0.45,       # 突刺（原 0.60 / 0.65）
    "weaver": 0.56,       # 织网（原 0.80）
    "lantern": 0.44,      # 灯焰（原 0.60）
    "sentry": 0.50,       # 哨戒点射（原 0.70）
    # 提案 §15.3：以下敌种原来只有「追上去撞」，现在都改成可读招式
    "swarm": 0.34,        # 群怪：错峰后跳扑击
    "spawner": 0.60,      # 孵化囊：原地展开投放幼体
    "leech": 0.45,        # 吸血者：吸附连线后才吸血
    "hedgehog": 0.55,     # 玻璃刺猬：八方向慢速晶针
    "snail": 0.50,        # 霜壳蜗牛：扇形三枚冰锥
    "mirror": 0.45,       # 镜壳蜥蜴：举镜反射
    "banner": 0.60,       # 增益旗手：插旗强化锥形盟友
    "healer": 0.55,       # 治疗者：可截断治疗光束
    "nun": 0.55,          # 维修修女：给盟友上护盾
    "parasite": 0.50,     # 空壳寄生体：孢刺
}
# 提案 §13.5 新增玩法道具的参数
# 提案 §13.5 第二批道具参数
# 提案 §13.5 第三批
WALL_NAIL_RADIUS = 34            # 凿壁钉：沿墙传导半径
SPORE_BOARD_MAX = 3              # 孢子棋盘：最多 3 枚
TUNING_FORK_RADIUS_BONUS = 1.4   # 元素调音叉：定调元素首次反应范围 ×1.4
TUNING_FORK_COOLDOWN_SCALE = 1.5
CHAIN_ETCHER_DAMAGE = 10.0       # 链路蚀刻器：引爆电弧伤害
TIDE_CAPACITOR_STEPS = 3        # 潮汐电容：累计 3 层架导线
TIDE_CAPACITOR_COOLDOWN = 2.0
PRICE_COUPON_DISCOUNT = 0.20    # 代价契券：商店降价 20%
EXPIRED_ARCHIVE_EVERY = 3       # 过期档案：每 3 次升级多一个选项
CORE_BOND_MERCHANT_PENALTY = 0.30
MIRROR_ARRAY_MAX = 3             # 小型镜阵：最多 3 面
EMBER_FUSE_RADIUS = 22           # 余烬导火线：爆燃半径
EMBER_FUSE_COOLDOWN = 1.5        # 同一目标 1.5 秒不重复
FROST_NET_RADIUS = 26            # 冰棱捕网：网格半径
FROST_NET_MAX = 2                # 同屏最多 2 张
FROST_NET_FREEZE_STEPS = 3       # 第三次穿越冻结
FAULT_JAVELIN_COOLDOWN = 0.8     # 断层标枪：剑气间隔
RAIL_CALIBRATOR_WINDOW = 1.0     # 轨道校准仪：同向移动 1 秒
SCAVENGER_TRAIL_TIME = 5.0       # 拾荒者回声：轨迹保留 5 秒
BULLET_CATCHER_MAX = 3           # 弹幕捕手：最多吸收 3 枚
MIGRATION_BEACON_RADIUS = 90.0   # 迁徙信标：牵引半径
OVERHEAT_HITS = 6                # 过热弹仓：连续命中 6 次加热满格
OVERHEAT_COOL_RATE = 1.2         # 停手时每秒散掉的命中数
OVERHEAT_PIERCE = 3              # 满格那一发的穿透
REPAIR_KIT_INTERVAL = 10.0       # 修复工具包：每 10 秒修一次
REPAIR_KIT_ROOM_CAP = 4          # 每房最多 4 次
DASH_MINE_ROOM_CAP = 6           # 迁跃地雷图：每房最多 6 枚
COUNTER_CORE_INTERCEPT_GOAL = 3  # 反相炮台核心：拦截 3 枚后反制
COUNTER_CORE_ROOM_CAP = 8        # 每房最多触发 8 次
COVER_WALL_TIME = 8.0           # 掩体投影仪：墙段存在 8 秒
COVER_WALL_WARN = 2.0           # 最后 2 秒开始闪烁提示
GREENHOUSE_ZONE_RADIUS = 46.0    # 孢子温室：减速罩半径
GREENHOUSE_SLOW = 0.70           # 罩内敌人移速 ×0.70
GREENHOUSE_SPORE_INTERVAL = 5.0  # 每 5 秒冒一颗减速孢
GREENHOUSE_SPORE_LIFE = 6.0      # 减速孢在地面留 6 秒
GREENHOUSE_SPORE_RADIUS = 22.0   # 踩上减速孢再降一档的范围
GREENHOUSE_SPORE_SLOW = 0.55     # 减速孢的额外减速
BASTION_PANEL_W = 28             # 镜面堡垒：单面镜墙尺寸
BASTION_PANEL_H = 12
BASTION_REFLECT_RATIO = 1.20     # 反弹弹伤害 = 原弹 ×1.20
BASTION_REFLECT_SPEED = 260.0    # 反弹弹速度
BASTION_FLASH_TIME = 0.12        # 反弹瞬间镜面斜切 1 帧的时间
SHIELD_SPORE_PICKUP = 22.0      # 盾菇孢子：拾取半径
SHIELD_SPORE_BONUS = 6.0        # 每颗成熟盾菇给的护盾
# 美术清单 §9 第三批召唤实体
SHIELD_WARD_COUNT = 2           # 盾卫构件：两片浮盾
SHIELD_WARD_RADIUS = 26.0       # 公转半径
SHIELD_WARD_COOLDOWN = 0.6      # 挡弹间隔
HEAL_HIVE_INTERVAL = 4.0        # 治疗蜂箱：每 4 秒派一只蜂
HEAL_HIVE_ROOM_CAP = 6          # 每房最多 6 次
HEAL_HIVE_AMOUNT = 6.0          # 每次回血量
BOSS_ICE_RING_SIZE = 4        # 潮汐贤者：冰柱成环的根数（4 根围住玩家）
BOSS_ICE_RING_RADIUS = 62.0   # 成环半径
BOSS_ICE_RING_SHIELD = 0.40   # 冰环完整时的受伤倍率
SECTOR_HALF_WIDTH = 42.0      # 安全扇区半角（度）
SECTOR_RADIUS = 150.0         # 扇区半径
SECTOR_WARNING = 0.72         # 轮换预警时长（策划案 §14.4：最终首领 ≥0.65 秒）
SECTOR_BEAM_TIME = 0.18       # 危险区被扫过后的余辉
SECTOR_DAMAGE_RATIO = 0.08    # 站在危险区 = 8% 最大生命（不吃早期减伤）
BOSS_HIT_RATIO = 0.075        # 首领单次命中 = 玩家最大生命 7.5%（§14.4 的 6–10% 区间）
BOSS_REFERENCE_MAX_HEALTH = 100.0   # 换算基准（结算时按真实最大生命等比缩放）
PHASE_FLASH_TIME = 0.9              # 首领阶段切换的过场时长（冲击环 + 震屏 + 提示）
SPECIAL_CAST_TAIL = 0.5        # 大招最后一个事件之后的收尾时间（倒计时显示到这时为止）
MOPUP_AFTER_SECONDS = 20.0
MOPUP_MAX_ENEMIES = 2
MOPUP_RESCUE_INTERVAL = 2.5      # 清场兜底：每隔这么久把残留敌人挪到玩家旁边
MOPUP_RESCUE_DIG_TIME = 0.9      # 破土预警时长：地面先裂开，再钻出来
# 贴身判定容差：_separate_from_player 会把敌人推到「恰好 radius+radius」，
# 若判定用严格小于就永远不成立（普通近战怪曾因此完全打不到玩家）。
CONTACT_TOLERANCE = 1.5
# 冲锋兵（用户反馈「冲得太短、锁不到方向」）：冲刺 ≈ v0/decay ≈ 145px
CHARGER_DASH_SPEED = 320.0       # 起步速度
CHARGER_DASH_DECAY = 2.2         # 每秒衰减（越小冲得越远）
CHARGER_DASH_STOP = 22.0         # 低于这个速度就停（原来 11，尾巴拖太久）
CHARGER_HIT_DAMAGE = 13.0        # 冲撞命中伤害
CHARGER_KNOCKBACK_SCALE = 0.25   # 蓄力/冲刺期间只吃 25% 击退
CHARGER_WALL_STUN = 1.0          # 冲撞墙体眩晕（策划案 §11：冲撞墙体眩晕 1 秒）（否则永远冲不过来）
# 设计上完全不动的地面炮台（速度 0，不参与「所有敌种都会移动」的检查）
STATIONARY_TURRET_KINDS = frozenset({"sentry"})
# 会给友军治疗的支援敌种（治疗者 / 维修修女）
SUPPORT_HEAL_KINDS = frozenset({"healer", "nun"})
# §7 霜壳蜗牛：光环半径与减速系数
SNAIL_AURA_RADIUS = 44.0
SNAIL_SLOW_FACTOR = 0.72
# §7 空壳寄生体：每次吸附吸走的经验量
PARASITE_XP_DRAIN = 2
# §7 毒针螳螂：刺中后玩家身上的中毒秒数 / 每秒伤害（无视无敌帧的持续掉血）
PLAYER_POISON_TIME = 3.0
PLAYER_POISON_DPS = 3.0
# §7 玻璃刺猬：死亡时向八个方向崩出的尖晶
HEDGEHOG_SPIKE_COUNT = 8
HEDGEHOG_SPIKE_SPEED = 104.0
HEDGEHOG_SPIKE_DAMAGE = 6.0
# §13 精英：体型上限、登场时长、词缀视觉（颜色 + 外骨骼标记）
ELITE_MAX_SPRITE_SIZE = 48
ELITE_SPAWN_ANIM = 0.6
ELITE_AFFIX_LOOK: dict[str, tuple[tuple[int, int, int], str]] = {
    "swift": ((0x78, 0xDC, 0xFF), "翼"),
    "armored": ((0xC8, 0xC8, 0xD2), "甲"),
    "volatile": ((0xFF, 0x96, 0x3C), "爆"),
    "regen": ((0x8C, 0xE6, 0x8C), "愈"),
    "splitter": ((0xB4, 0x8C, 0xFF), "裂"),
    "barrier": ((0x6E, 0xE2, 0xC8), "障"),
    "blazing": ((0xFF, 0x68, 0x47), "炽"),
    "hunter": ((0xFF, 0xD2, 0x57), "猎"),
}
ELITE_OUTLINE = (0xFF, 0xC8, 0x57)     # 金色外骨骼描边
# 稀有度配色（玩家要求：背包 / 商店 / 奖励台等处的武器与道具按稀有度上色，包含文字）。
# 一档一个色相，普通为冷灰白、传说为炉金，保证在深色面板上都能读出来。
RARITY_COLORS: dict[str, tuple[int, int, int]] = {
    "common": (0xB4, 0xC0, 0xCE),      # 普通：冷灰白
    "uncommon": (0x74, 0xDE, 0x8C),    # 罕见：绿
    "rare": (0x5C, 0xB4, 0xFF),        # 稀有：蓝
    "epic": (0xC0, 0x86, 0xFF),        # 史诗：紫
    "legendary": (0xFF, 0xC8, 0x57),   # 传说：金
}
RARITY_NAMES: dict[str, str] = {
    "common": "普通", "uncommon": "罕见", "rare": "稀有",
    "epic": "史诗", "legendary": "传说",
}
# §9 友方召唤物贴图映射（assets/sprites/summon_*.png）。
# 缺图时 followers.py 会退回原来的色块绘制，不会崩。
_TURRET_SPRITE = {
    "turret": "turret_base",
    "rune": "summon_rune_tower",
    "repair": "summon_repair",
    "tracked": "summon_tracked_turret",
    "sentry": "turret_base",
    "cannon": "summon_fault_cannon",
    "twin": "summon_twin_tower",
}
# 美术清单 §2：每把武器一套攻击特效（样式, 颜色, 尺寸倍率）
# 样式：arc 扇形斩弧 / twin 双错层弧 / line 直刺线 / triple 三连扇线 /
#       ring 圆环冲击 / star 星点飞散 / wave 宽弧冲击
WEAPON_ATTACK_FX: dict[str, tuple[str, tuple[int, int, int], float]] = {
    "rune_sword": ("arc", (0x6E, 0xE2, 0xC8), 1.0),
    "chain_blade": ("twin", (0xC6, 0xD2, 0xE0), 1.1),
    "shock_hammer": ("ring", (0xFF, 0xA0, 0x46), 1.3),
    "rail_lance": ("line", (0xFF, 0xE2, 0x6B), 1.2),
    "mag_knuckle": ("triple", (0x6E, 0xE2, 0xC8), 0.9),
    "pulse_scythe": ("wave", (0xF4, 0x5B, 0xCE), 1.3),
    "quake_drill": ("line", (0xC6, 0xD2, 0xE0), 1.1),
    "prism_shield": ("ring", (0xB4, 0xC0, 0xCE), 1.1),
    "frost_twin": ("twin", (0x9E, 0xE0, 0xFF), 1.1),
    "ember_chain": ("arc", (0xFF, 0x6A, 0x3A), 1.3),
    "repeater_crossbow": ("triple", (0xC6, 0xD2, 0xE0), 1.0),
    "coil_cannon": ("ring", (0xFF, 0xB4, 0x50), 1.4),
    "rail_needle": ("line", (0x9A, 0xE8, 0xFF), 0.9),
    "homing_marker": ("star", (0xFF, 0xE2, 0x6B), 1.1),
    "quantum_bolt": ("twin", (0x8A, 0xD8, 0xFF), 1.0),
    "reflect_prism": ("line", (0x74, 0xD8, 0xE8), 1.3),
    "zero_ice_nail": ("line", (0xD8, 0xF0, 0xFF), 0.9),
    "magstorm_sower": ("triple", (0xFF, 0xE2, 0x6B), 1.1),
    "rail_grapple": ("line", (0x6E, 0xE2, 0xC8), 1.0),
    "phase_nailgun": ("star", (0xC0, 0x86, 0xFF), 1.0),
    "flux_sprayer": ("wave", (0xFF, 0xA0, 0x46), 1.3),
    "echo_rangefinder": ("ring", (0x6E, 0xE2, 0xC8), 1.1),
    "ember_staff": ("arc", (0xFF, 0x7A, 0x3A), 1.2),
    "frost_codex": ("star", (0x9E, 0xE0, 0xFF), 1.0),
    "acid_still": ("wave", (0x91, 0xE3, 0x6A), 1.2),
    "arcane_prism": ("line", (0xC0, 0x86, 0xFF), 1.0),
    "star_arc": ("star", (0xC0, 0x86, 0xFF), 1.2),
    "tide_vial": ("wave", (0x46, 0xE6, 0xD2), 1.2),
    "arc_dial": ("ring", (0xFF, 0xE2, 0x6B), 1.2),
    "corrode_hive": ("wave", (0x91, 0xE3, 0x6A), 1.1),
    "slow_star_seed": ("star", (0xFF, 0xC8, 0x57), 1.2),
    "vortex_sigil": ("wave", (0x74, 0xD8, 0xE8), 1.1),
    "delay_thunder_ring": ("ring", (0xFF, 0xE2, 0x6B), 1.2),
}
WEAPON_FX_TIME = 0.14


def weapon_attack_fx(weapon_id: str) -> tuple[str, tuple[int, int, int], float]:
    """取一把武器的攻击特效；没登记过的武器退回中性的青色斩弧。"""
    return WEAPON_ATTACK_FX.get(weapon_id, ("arc", (0x6E, 0xE2, 0xC8), 1.0))

_FOLLOWER_SPRITE = {
    "gunner": "summon_follower",
    "hound": "summon_hound",
    "bee": "summon_bee",
    "drone": "summon_drone",
    "crow": "summon_shrapnel_crow",
}
MINE_SPRITE = "summon_mine"
# 偏慢的敌种（设计上只有重型与阵地型允许低于玩家站速）
SLOW_KINDS = frozenset({"artillery", "bulwark", "warden", "summoner", "sentry",
                        "snail", "beetle", "hedgehog"})
ELITE_MATERIAL_KINDS = frozenset({"banner", "healer", "nun", "mirror", "summoner", "artillery"})
MATERIAL_BASE_DROP_CHANCE = 0.025
# 小首领之后每次 35%；商人特殊货架 6%；史诗以上奖励槽 10% 替换。
MATERIAL_MINIBOSS_CHANCE = 0.12
MATERIAL_MERCHANT_SHELF_CHANCE = 0.06
MATERIAL_MERCHANT_PRICE_RANGE = (45, 75)
MATERIAL_REWARD_REPLACE_CHANCE = 0.10
MATERIAL_REWARD_MIN_RARITY = ("epic", "legendary")
MATERIAL_DUPLICATE_GOLD = 15
# 追踪偏好：只在同一流派的三种材料之间挪权重，不改变总掉率。
MATERIAL_WEIGHT_UNCOLLECTED = 2.0
MATERIAL_WEIGHT_HELD = 1.0
MATERIAL_WEIGHT_ASSEMBLED = 0.6

# 掉落概率：初始幸运下几乎不掉（用户口径），靠幸运/掉落加成往上爬
# 玩家反馈「初始幸运太高，一关能掉好几个道具」：
# 0.35% / 击杀 ≈ 40 杀一房只有 13% 概率见到一件道具（原 1.5% ≈ 45%）。
# 幸运斜率也从 2.4 降到 1.5：堆满幸运也只到 ~0.5% / 杀，仍然"很难掉"。
ITEM_DROP_BASE_CHANCE = 0.0035
LUCK_DROP_CHANCE_CAP = 0.06

# 元素状态名，用于“地面残留元素”判定目标是否已带该状态。
ELEMENT_STATUS_FOR = {
    "wet": "wet", "fire": "burning", "ice": "ice", "lightning": "conductive",
    "poison": "poison", "metal": "metalized", "arcane": "arcane",
}

MELEE_SPECIAL_COLOR = (248, 238, 191)
SPELL_SPECIAL_COLOR = (155, 115, 255)
SUMMON_SPECIAL_COLOR = (255, 183, 76)

# 升级属性单次增量；选项池与选卡共用同一张表，避免两处口径不一致。
# 试玩反馈：前中期伤害成型太快，缺少成长感。
# 因此下调每次升级的进攻类收益，并把上限压低；生存类保持不变。
UPGRADE_INCREMENTS = {
    "damage": 0.025, "attack_speed": 0.020, "move_speed": 0.02, "max_health": 6,
    "crit_chance": 0.012, "crit_damage": 0.030, "dodge_cooldown": -0.08,
    "pickup_range": 0.10, "knockback": 0.05, "element_power": 0.03, "luck": 0.04,
}

# 道具的进攻类加成递减：第 n 件同类道具只按 ITEM_STAT_DIMINISH^(n-1) 生效，
# 避免「捡几件加伤道具伤害立刻起飞」。
ITEM_STAT_DIMINISH = 0.72
DIMINISHING_STATS = frozenset({"damage", "attack_speed", "crit_chance", "crit_damage"})

# 天象元素仪按落点轮换的元素次序。
METEOR_ELEMENTS = ("fire", "ice", "lightning", "poison", "arcane")
# 陨石从出现到落地的飞行时间（表现用）：预警框亮起 → 陨石斜砸下来 → 落地炸开留地形
METEOR_FLIGHT = 0.32

# 字体：优先用随包字体（打包发行时放进 assets/fonts），否则退回本机常见中文字体。
# 默认 pygame 字体不含汉字，会把 HUD 全部渲染成同一个方块，必须避免。
BUNDLED_FONT_DIR = "assets/fonts"
FONT_SUFFIXES = {".ttf", ".otf", ".ttc"}
CJK_SYSTEM_FONTS = (
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\Deng.ttf",
    r"C:\Windows\Fonts\simsun.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
)
HUD_BIG_FONT_SIZE = 16
HUD_SMALL_FONT_SIZE = 12

SPECIAL_MATERIAL_NAMES = {
    "blade_hilt": "裂钢剑胚", "blade_core": "剑灵核心", "storm_grinder": "风暴磨轮",
    "astral_disc": "星蚀法盘", "prism_nucleus": "四相晶核", "ether_tuner": "以太定相器",
    "orbit_chip": "轨道定位芯", "star_payload": "坠星弹体", "command_shard": "主控授权片",
}


@dataclass(frozen=True, slots=True)
class SpecialTuning:
    """特殊装备调参表：大招数值集中在此，禁止散写进各个战斗方法。"""

    minimum_cooldown: float = 18.0
    melee_cooldown_scale: float = 0.92
    # 就绪门槛：场上活够一定数量才放，避免刚组装就把 90 秒冷却砸进空房间。
    min_live_targets: int = 4
    min_live_target_divisor: int = 8

    # 万刃巡天：3 波，每波 18 条横向剑路，逐路错开起手。
    melee_lane_count: int = 18
    melee_wave_times: tuple[float, float, float] = (0.8, 1.15, 1.5)
    melee_lane_stagger: float = 0.012
    melee_lane_half_width: float = 6.0
    melee_warning_window: float = 0.45
    melee_sweep_speed: float = 1500.0
    melee_sweep_life: float = 0.32
    melee_knockback: float = 60.0
    boss_stagger_stun: float = 0.18

    # 天象元素仪：24/28 枚陨石，逐个落点预警 + 残留元素地面。
    spell_meteor_count: int = 24
    spell_meteor_count_specialized: int = 28
    spell_cast_delay: float = 1.0
    spell_meteor_stagger: float = 0.08
    spell_warning_window: float = 1.0
    spell_ground_radius: int = 18
    spell_ground_duration: float = 3.6   # 5.0 → 3.6：24 发陨石叠起来会糊满地板
    spell_ground_tick: float = 0.8
    spell_ground_intensity_scale: float = 0.69

    # 苍穹裁决：3 轮，每轮 8/10 发；预警 → 真实落弹飞行 → 爆炸。
    summon_bombs_per_round: int = 8
    summon_bombs_per_round_specialized: int = 10
    summon_rounds: int = 3
    summon_cast_delay: float = 0.9
    summon_round_gap: float = 0.45
    summon_bomb_stagger: float = 0.035
    summon_warning_window: float = 0.5
    summon_shell_flight: float = 0.28
    summon_shell_drop_height: float = 34.0
    summon_knockback: float = 40.0


@dataclass(frozen=True, slots=True)
class SpecialSpec:
    """一件特殊装备的规则口径：流派、材料、冷却、倍率与命中上限。"""

    flow: str
    materials: tuple[str, str, str]
    base_cooldown: float
    damage_multiplier: float
    radius: int
    per_enemy_cap: int
    per_wave_cap: int = 0
    boss_per_wave_cap: int = 0


SPECIAL_SPECS: dict[str, SpecialSpec] = {
    # 每敌总计最多 3 次，且每条剑路（每波）只吃 1 次。
    "万刃巡天": SpecialSpec("melee", ("blade_hilt", "blade_core", "storm_grinder"),
                            72.0, 2.2, 0, per_enemy_cap=3, per_wave_cap=1),
    # 每敌最多 5 次命中，落点半径 24。
    "天象元素仪": SpecialSpec("spell", ("astral_disc", "prism_nucleus", "ether_tuner"),
                              90.0, 1.15, 24, per_enemy_cap=5, per_wave_cap=5),
    # 每敌最多 4 次；首领每轮最多 2 发。召唤类已移出武器池，改绑远程专精。
    # 落点半径 24（原 20）：落弹会追踪锁定目标，但仍要给一点容错。
    "苍穹裁决": SpecialSpec("ranged", ("orbit_chip", "star_payload", "command_shard"),
                            84.0, 1.6, 24, per_enemy_cap=4, boss_per_wave_cap=2),
}


@dataclass(frozen=True, slots=True)
class GameConfig:
    title: str = "裂界炉心 - 开发原型"
    logical_width: int = 480
    logical_height: int = 270
    scale: int = 2
    target_fps: int = 60
    player_speed: float = 90.0
    room_bounds: pygame.Rect = field(default_factory=lambda: pygame.Rect(18, 28, 444, 224))
    pixels_per_meter: float = DEFAULT_PIXELS_PER_METER
    special_safe_zone_meters: float = 1.5
    special: SpecialTuning = field(default_factory=SpecialTuning)
    # 一局的路线种子：同种子得到同一条路线（便于复现与对照测试）。
    run_seed: int = 20261107
    # 存档目录；None 表示用工作区的 saves/。测试用临时目录，避免互相污染。
    save_dir: Path | None = None

    @property
    def special_safe_zone_px(self) -> float:
        """策划的 1.5 米安全区换算成逻辑像素（32px/m → 48px）。"""
        return self.special_safe_zone_meters * self.pixels_per_meter


@dataclass(slots=True)
class Room:
    bounds: pygame.Rect
    obstacles: tuple[pygame.Rect, ...]
    exit_rect: pygame.Rect
    # 寻路网格缓存（nav.py 的 NavCache）：由 GameApp 每帧 sync，敌人通过它绕柱子
    nav: object | None = None

    @classmethod
    def prototype(cls, config: GameConfig, rng: random.Random | None = None) -> Room:
        """生成一间房：障碍物位置随机，且保证中心与出口可达。"""
        bounds = config.room_bounds.copy()
        # 传送门刷在房间正中央（试玩反馈），尺寸按策划案 16x28
        exit_rect = pygame.Rect(bounds.centerx - 8, bounds.centery - 14, 16, 28)
        generator = rng or random.Random()
        # 最多试若干次，直到布局满足"中心可达 + 出口可达"
        for _ in range(24):
            obstacles = cls._random_obstacles(bounds, exit_rect, generator)
            room = cls(bounds, obstacles, exit_rect)
            if room.exit_is_reachable() and room.center_is_clear():
                return room
        # 兜底：空房间，绝不会卡住玩家
        return cls(bounds, (), exit_rect)

    @staticmethod
    def _random_obstacles(bounds: pygame.Rect, exit_rect: pygame.Rect,
                          rng: random.Random) -> tuple[pygame.Rect, ...]:
        """随机撒 2-4 个障碍，避开房间中心、出口与出生点。"""
        center = bounds.center
        safe_zones = [
            pygame.Rect(center[0] - 26, center[1] - 24, 52, 48),   # 传送门所在中央留空
            exit_rect.inflate(30, 30),                              # 出口周围
            pygame.Rect(bounds.left + 20, bounds.top + 20, 30, 30),  # 左上角出生点
        ]
        obstacles: list[pygame.Rect] = []
        for _ in range(rng.randint(2, 4)):
            for _ in range(12):
                width = rng.choice((16, 20, 24, 32))
                height = rng.choice((16, 20, 24))
                x = rng.randrange(bounds.left + 12, bounds.right - width - 12)
                y = rng.randrange(bounds.top + 12, bounds.bottom - height - 12)
                candidate = pygame.Rect(x, y, width, height)
                if any(candidate.colliderect(zone) for zone in safe_zones):
                    continue
                if any(candidate.colliderect(other.inflate(10, 10)) for other in obstacles):
                    continue
                obstacles.append(candidate)
                break
        return tuple(obstacles)

    def center_is_clear(self) -> bool:
        """房间中央（玩家出生点）必须没有障碍。"""
        spawn = pygame.Rect(self.bounds.centerx - 8, self.bounds.centery - 8, 16, 16)
        return not any(obstacle.colliderect(spawn) for obstacle in self.obstacles)

    def exit_is_reachable(self, cell_size: int = 4) -> bool:
        """Flood-fill walkable cells to catch sealed exits in greybox layouts."""
        cols = (self.bounds.width - 8) // cell_size
        rows = (self.bounds.height - 8) // cell_size
        start = (1, rows // 2)
        queue = [start]
        seen = {start}
        while queue:
            col, row = queue.pop()
            x = self.bounds.left + 4 + col * cell_size
            y = self.bounds.top + 4 + row * cell_size
            point = pygame.Rect(x, y, 2, 2)
            if self.exit_rect.colliderect(point):
                return True
            for next_cell in ((col + 1, row), (col - 1, row), (col, row + 1), (col, row - 1)):
                nx, ny = next_cell
                if not (0 <= nx < cols and 0 <= ny < rows) or next_cell in seen:
                    continue
                cell = pygame.Rect(
                    self.bounds.left + 4 + nx * cell_size,
                    self.bounds.top + 4 + ny * cell_size,
                    2,
                    2,
                )
                if any(obstacle.colliderect(cell) for obstacle in self.obstacles):
                    continue
                seen.add(next_cell)
                queue.append(next_cell)
        return False

    def move_player(self, player: Player, dx: float, dy: float) -> None:
        # Axis-separated resolution lets the player slide along walls and obstacles.
        player.x += dx
        self._resolve_axis(player, "x")
        player.y += dy
        self._resolve_axis(player, "y")

    def _resolve_axis(self, player: Player, axis: str) -> None:
        radius = player.radius
        if axis == "x":
            player.x = max(self.bounds.left + radius, min(self.bounds.right - radius, player.x))
        else:
            player.y = max(self.bounds.top + radius, min(self.bounds.bottom - radius, player.y))

        rect = player.hitbox
        for obstacle in self.obstacles:
            if not rect.colliderect(obstacle):
                continue
            if axis == "x":
                if player.x < obstacle.centerx:
                    player.x = obstacle.left - radius
                else:
                    player.x = obstacle.right + radius
            else:
                if player.y < obstacle.centery:
                    player.y = obstacle.top - radius
                else:
                    player.y = obstacle.bottom + radius
            rect = player.hitbox


@dataclass(slots=True)
class Player:
    x: float
    y: float
    radius: int = 4
    health: float = 80.0
    max_health: float = 100.0
    shield: float = 0.0
    experience: int = 0
    currency: int = 0
    invulnerability: float = 0.0
    dodge_cooldown: float = 0.0
    dodge_time: float = 0.0
    # 动画状态（H3 帧表）
    anim_time: float = 0.0
    moving: bool = False
    dodge_direction: pygame.Vector2 = field(default_factory=lambda: pygame.Vector2(1, 0))
    hurt_flash: float = 0.0
    knockback_velocity: pygame.Vector2 = field(default_factory=pygame.Vector2)

    @property
    def hitbox(self) -> pygame.Rect:
        return pygame.Rect(round(self.x - self.radius), round(self.y - self.radius), self.radius * 2, self.radius * 2)

    def update(self, dt: float, keys: pygame.key.ScancodeWrapper, config: GameConfig, room: Room) -> None:
        self.invulnerability = max(0.0, self.invulnerability - dt)
        self.hurt_flash = max(0.0, self.hurt_flash - dt)
        self.dodge_cooldown = max(0.0, self.dodge_cooldown - dt)
        self.dodge_time = max(0.0, self.dodge_time - dt)
        if self.knockback_velocity.length_squared() > 0.1:
            room.move_player(self, self.knockback_velocity.x * dt, self.knockback_velocity.y * dt)
            self.knockback_velocity *= max(0.0, 1.0 - 8.0 * dt)
        x_axis = float(keys[pygame.K_d] or keys[pygame.K_RIGHT]) - float(
            keys[pygame.K_a] or keys[pygame.K_LEFT]
        )
        y_axis = float(keys[pygame.K_s] or keys[pygame.K_DOWN]) - float(
            keys[pygame.K_w] or keys[pygame.K_UP]
        )
        direction = pygame.Vector2(x_axis, y_axis)
        speed_mult = 1.0
        if keys[pygame.K_SPACE] and self.dodge_cooldown <= 0:
            if direction.length_squared() == 0:
                direction = pygame.Vector2(1, 0)
            # 闪避方向取当前输入方向（站着不动则朝右）
            self.dodge_direction.update(direction.normalize())
            self.dodge_time = DODGE_DURATION
            self.invulnerability = DODGE_IFRAMES
            self.dodge_cooldown = DODGE_COOLDOWN
        if self.dodge_time > 0:
            # 方向固定为闪避方向，速度靠倍率提升。
            # 注意：倍率必须作用在速度上，不能乘在 direction 上再 normalize，
            # 否则倍率会被归一化吃掉（原 bug：闪避速度和走路一样）。
            direction = pygame.Vector2(self.dodge_direction)
            speed_mult = DODGE_SPEED_MULT
        self.anim_time += dt
        self.moving = False
        if direction.length_squared() > 0:
            direction = direction.normalize()
            before = (self.x, self.y)
            room.move_player(
                self,
                direction.x * config.player_speed * speed_mult * dt,
                direction.y * config.player_speed * speed_mult * dt,
            )
            self.moving = (self.x, self.y) != before

    def draw(self, surface: pygame.Surface, sprite: pygame.Surface | None = None) -> None:
        # 闪避残影：三段渐隐本体剪影 + 两道速度线 + 起脚扬尘
        # 用户反馈「闪避和普通移动分不出来」——所以把「爆发位移」画重一点：
        # 玩家看自己的角色时，这三样东西只在闪避时出现。
        if self.dodge_time > 0:
            direction = pygame.Vector2(getattr(self, "dodge_direction", pygame.Vector2(1, 0)))
            if direction.length_squared() <= 1e-6:
                direction = pygame.Vector2(1, 0)
            direction = direction.normalize()
            for step, alpha in ((9, 150), (18, 100), (27, 55)):
                tail = (round(self.x - direction.x * step),
                        round(self.y - direction.y * step))
                ghost = pygame.Surface((12, 12), pygame.SRCALPHA)
                pygame.draw.circle(ghost, (*HUD_LAYOUT.CYAN, alpha), (6, 6), 5)
                pygame.draw.circle(ghost, (*HUD_LAYOUT.INK, min(255, alpha)), (6, 6), 5, 1)
                surface.blit(ghost, (tail[0] - 6, tail[1] - 6))
            # 速度线：沿闪避方向两道短线，越过本体
            for lane in (-3, 3):
                offset = pygame.Vector2(-direction.y, direction.x) * lane
                start = pygame.Vector2(self.x, self.y) + offset - direction * 16
                end = pygame.Vector2(self.x, self.y) + offset - direction * 5
                pygame.draw.line(surface, HUD_LAYOUT.CYAN,
                                 (round(start.x), round(start.y)),
                                 (round(end.x), round(end.y)), 2)
            # 起脚扬尘：闪避开头 0.1 秒在原点画一小圈
            if self.dodge_time > DODGE_DURATION - 0.10:
                origin_ring = pygame.Surface((18, 18), pygame.SRCALPHA)
                pygame.draw.circle(origin_ring, (*HUD_LAYOUT.CYAN, 170), (9, 9), 7, 2)
                surface.blit(origin_ring, (round(self.x) - 9, round(self.y) - 9))
        # 玩家独占识别：脚下椭圆光环（与敌人、障碍、出口都不同色相）
        halo = pygame.Rect(0, 0, self.radius * 4, self.radius * 2)
        halo.center = (round(self.x), round(self.y + self.radius + 2))
        ring = (86, 226, 200) if self.invulnerability > 0 else (52, 150, 132)
        pygame.draw.ellipse(surface, ring, halo, 1)
        if sprite is not None:
            # 有贴图时按脚底对齐绘制；受击闪白用色调叠加表现。
            rect = sprite.get_rect(center=(round(self.x), round(self.y)))
            if self.hurt_flash > 0:
                tint = sprite.copy()
                tint.fill((120, 40, 40, 0), special_flags=pygame.BLEND_RGBA_ADD)
                surface.blit(tint, rect)
            else:
                surface.blit(sprite, rect)
            if self.invulnerability > 0:
                # 无敌帧改成贴地的青色光环（原来那圈白方框像 UI 边框，很出戏）
                pulse = 1 if (pygame.time.get_ticks() // 90) % 2 else 0
                glow = pygame.Rect(0, 0, self.radius * 3 + pulse, self.radius * 2 + pulse)
                glow.center = (round(self.x), round(self.y + self.radius + 1))
                pygame.draw.ellipse(surface, (150, 240, 255), glow, 1)
            return
        # 没有贴图时退回原来的色块灰盒。
        color = (255, 239, 239) if self.hurt_flash > 0 else ((226, 255, 255) if self.invulnerability > 0 else (118, 224, 193))
        pygame.draw.rect(surface, color, self.hitbox)
        pygame.draw.rect(
            surface,
            (220, 255, 236),
            pygame.Rect(round(self.x - 1), round(self.y - self.radius), 2, self.radius * 2),
        )


class GameApp:
    """Fixed-step pygame shell with room collision and pixel-scaled rendering."""

    def __init__(self, config: GameConfig | None = None) -> None:
        self.config = config or GameConfig()
        self.running = False
        self.paused = False
        # 是否因窗口失焦而自动暂停（找回焦点时据此自动恢复）
        self._paused_by_focus = False
        self.accumulator = 0.0
        self.fixed_dt = 1.0 / self.config.target_fps
        self._font: pygame.font.Font | None = None
        self._small_font: pygame.font.Font | None = None
        self._window: pygame.Surface | None = None
        self._player_sprite: pygame.Surface | None = None
        # 主角动画帧（H3：待机4/移动6/闪避4/受击3/死亡8）
        self._player_frames: dict[str, list[pygame.Surface]] = {}
        # 武器轨道相位（持续旋转）
        self._weapon_orbit_angle = 0.0
        self._death_anim_time = 0.0
        self._enemy_sprites: dict[str, pygame.Surface] = {}
        self._icon_sprites: dict[str, pygame.Surface] = {}
        self._item_icons: dict[str, str] = {}
        self._weapon_icons: dict[str, pygame.Surface | None] = {}
        # §8 逐件道具图标缓存
        self._item_art: dict[str, pygame.Surface | None] = {}
        self._boss_sprites: dict[str, pygame.Surface] = {}
        # 首领专属精灵（§14），按文件名加载，不做缩放
        self._boss_art: dict[str, pygame.Surface | None] = {}
        # §7 敌人多状态帧：{ (kind, state): [frames] }
        self._enemy_frames: dict[tuple[str, str], list[pygame.Surface]] = {}
        # 死亡动画：被杀死的敌人先播碎解再移除
        self._dying_enemies: list[tuple[object, float]] = []
        self._floor_tile: pygame.Surface | None = None
        self._obstacle_tile: pygame.Surface | None = None
        self._exit_tile: pygame.Surface | None = None
        self._canvas: pygame.Surface | None = None
        # 房间布局用配置种子生成，保证同种子可复现
        self._room = Room.prototype(
            self.config, random.Random(self.config.run_seed + 7717))
        self._player = Player(self._room.bounds.centerx, self._room.bounds.centery)
        self._enemies: list[Enemy] = []
        self._projectiles: list[Projectile] = []
        self._enemy_projectiles: list[EnemyProjectile] = []
        self._hit_sparks: list[HitSpark] = []
        self._rim_cache: dict[int, pygame.Surface] = {}
        # 美术清单 §17：区域敌人叠件缓存（key = kind@size@region）
        self._region_overlay_cache: dict[str, pygame.Surface | None] = {}
        self._region_hit_cache: dict[str, pygame.Surface | None] = {}
        self._station_sprites: dict[str, pygame.Surface | None] = {}
        # 32×32 高清图标缓存（结算面板等放大显示用）
        self._large_icons: dict[str, pygame.Surface | None] = {}
        self._ground_strikes: list[GroundStrike] = []
        # 天象元素仪的陨石本体（纯表现：伤害仍由 cast 事件在落地时结算）
        self._meteors: list[Meteor] = []
        self._meteors: list[Meteor] = []
        self._corrosion_zones: list[CorrosionZone] = []
        self._elemental_grounds: list[ElementalGround] = []
        self._overload_fields: list[OverloadField] = []
        # 伤害统计：按来源聚合，避免 _damage_events 无上限增长。
        self._damage_by_source: dict[str, float] = {}
        self._hits_by_source: dict[str, int] = {}
        self._recent_damage: deque[DamageEvent] = deque(maxlen=64)
        self._show_damage_stats = False
        self._impact_pulses: list[ImpactPulse] = []
        # 大招落地的爆炸表现（苍穹裁决用，比 ImpactPulse 的细圆环重得多）
        self._explosions: list[ExplosionBurst] = []
        # 元素反应特效（H6 四段式）
        self._reaction_bursts: list[ReactionBurst] = []
        self._drops: list[Drop] = []
        self._special_materials: set[str] = set()
        self._special_material_names = dict(SPECIAL_MATERIAL_NAMES)
        self._special_specs = dict(SPECIAL_SPECS)
        self._special_equipment = {name: {"assembled": False, "cooldown": 0.0}
                                   for name in self._special_specs}
        self._special_casts: list[SpecialCast] = []
        self._special_markers: list[SpecialMarker] = []
        self._lane_sweeps: list[LaneSweep] = []
        self._skyfall_shells: list[SkyfallShell] = []
        # 材料图鉴：来源 → 材料 → 次数；用于后续来源记录与追踪偏好核对。
        self._material_sources: dict[str, dict[str, int]] = {}
        self._duplicate_material_count = 0
        # 小首领首次击败的材料保底，一局只触发一次。
        self._miniboss_material_guaranteed = False
        self._weapon_tags = ["melee", "ranged", "spell", "melee"]
        self._weapon_elements = ["none", "wet", "lightning", "none"]
        self._selected_slot = 0
        self._slot_weapons = [AutoWeapon(tag=tag) for tag in self._weapon_tags]
        for weapon, element in zip(self._slot_weapons, self._weapon_elements):
            weapon.element = element
        self._weapon_hit_callbacks = [
            (lambda enemy, element, hit_damage, attack_kind, weapon=weapon:
             self._on_weapon_hit(weapon, enemy, element, hit_damage, attack_kind))
            for weapon in self._slot_weapons
        ]
        self._run_stats = {"damage": 0.0, "attack_speed": 0.0, "move_speed": 0.0,
                           "max_health": 0, "crit_chance": 0.0, "crit_damage": 0.0,
                           "dodge_cooldown": 0.0, "pickup_range": 0.0, "knockback": 0.0,
                           "element_power": 0.0, "luck": 0.0}
        all_item_defs = self._load_item_defs()
        # 提案 §13.10-A：87 件退役道具不再进奖励/掉落/商店池。
        # 记录本身留着（存档与旧图鉴要靠 merged_into 迁移），但 _item_defs 只装正式池。
        self._retired_items = {item_id for item_id, definition in all_item_defs.items()
                               if definition.get("retired")}
        self._retired_merge = {item_id: str(all_item_defs[item_id].get("merged_into", "") or "")
                               for item_id in self._retired_items}
        self._all_item_defs = all_item_defs
        self._item_defs = {item_id: definition for item_id, definition
                           in all_item_defs.items() if item_id not in self._retired_items}
        # 第 11 步局外成长与存档：档案在小屋（局外）维护，进局时把加成折算进局内数值。
        self._save_dir = self.config.save_dir or (user_path("saves"))
        self._save_store = SaveStore(self._save_dir)
        loaded = self._save_store.load()
        self._profile = MetaProfile.from_dict(loaded.meta if loaded else None)
        # §11.7 设置：从档案里恢复（没有就用默认值）
        self._settings: dict[str, int] = dict(DEFAULT_SETTINGS)
        saved_settings = (loaded.meta or {}).get("settings") if loaded else None
        if isinstance(saved_settings, dict):
            for key in DEFAULT_SETTINGS:
                value = saved_settings.get(key)
                if isinstance(value, int) and not isinstance(value, bool):
                    self._settings[key] = value
        # 解锁集合必须先建好，_apply_meta_bonuses 会在里面填内容。
        self._unlocked_weapons: set[str] = set()
        self._unlocked_items: set[str] = set()
        self._weapon_defs = self._load_weapon_defs()
        self._shop_catalog = ShopCatalog(weapons=self._weapon_defs, items=self._item_defs)
        # 局外加成与解锁都依赖上面两张表，放在它们之后就绪。
        self._apply_meta_bonuses()
        # 每个槽位装的具体武器；空字符串 = 空槽（不攻击）。
        # 开局只给 2 把默认武器，另 2 槽留空，靠战斗掉落与商店补齐。
        self._slot_weapon_ids: list[str] = ["", "", "", ""]
        self._shop: ShopStock | None = None
        # 本局在商人处已购买件数：提案 §3 的购买阶梯按它涨价
        self._shop_purchases = 0
        self._shop_cursor = 0
        self._shop_message = ""
        self._shop_sell_mode = False
        self._shop_sell_cursor = 0
        self._items: dict[str, int] = {}
        self._item_effects: dict[str, float] = {}
        # 进攻类道具的递减计数
        self._item_stat_counts: dict[str, int] = {}
        self._effect_cooldown_duration: dict[str, float] = {}
        self._effect_cooldowns: dict[str, float] = {}
        self._upgrade_options: list[tuple[str, str]] = []
        self._upgrade_pending = False
        self._queued_level_ups = 0
        # 是否处于「传送途中排队选升级」状态
        self._pending_room_transition = False
        # 本关所得汇总（传送时展示）：{"item": [...], "gold": int, "exp": int}
        self._room_loot: dict[str, object] = {"items": [], "gold": 0, "exp": 0, "entries": []}
        # 功能房里的交互台，玩家走近后按键交互。
        # 每项：{"kind": "forge"/"reward"/"event"/"rest"/"merchant",
        #        "rect": Rect, "payload": 选项下标或 id, "done": bool, "label": str}
        self._room_station = ""
        self._stations: list[dict[str, object]] = []
        # 是否已经过第一个商人房（之前为早期阶段，战斗大幅削弱）
        self._merchant_passed = False
        self._upgrade_opportunities = 0
        # 过首个商人房之后已经打了多少场战斗（用于强度过渡）
        self._battles_after_merchant = 0
        self._station_menu = ""
        self._station_rect = pygame.Rect(0, 0, 20, 24)
        self._upgrade_count = 0
        # 本局已选过几次升级卡（提案 §10.3 的前三次保底）
        self._upgrade_picks = 0
        # 局内随机源：必须用真随机种子，否则每次开局四选一/掉落完全一样
        self._upgrade_rng = random.Random()
        self._room_number = 1
        self._total_enemies = self._enemy_budget(self._room_number)
        self._enemies_to_spawn = self._total_enemies
        self._spawn_timer = 0.0
        self._room_elapsed = 0.0
        self._spawn_interval = self._spawn_rate(self._room_number)
        self._alive_limit = self._alive_cap(self._room_number)
        # 提案 §2/§3 的新状态：高威胁槽位与每房资源预算
        self._threat_slots = self._tide_profile(self._room_number)[2]
        self._threat_slot_adjust = 0
        self._room_exp_budget = 0
        self._room_gold_budget = 0
        self._exp_budget_left = 0.0
        self._gold_budget_left = 0.0
        self._room_kill_credit = 1
        # 每房战斗内回血预算（吸血/击杀回血/孢子共用）
        self._room_healed = 0.0
        self._room_heal_capped = False
        # 精英标记说明只提示一次（新局重置）
        self._elite_tip_shown = False
        self._enemy_attack_rate = 1.0
        self._spawn_index = 0
        self._player_poison_time = 0.0
        # 吸血每秒预算（削强后新增的第二道闸）
        self._lifesteal_healed_this_second = 0.0
        self._lifesteal_tick = 0.0
        # 提案 §13.8.3：击杀回血每房总量（进房清零）+ 每秒预算
        self._heal_on_kill_room = 0.0
        self._heal_on_kill_second = 0.0
        self._heal_on_kill_tick = HEAL_ON_KILL_TICK
        # 提案 §13.8.1 油布：近战回血的每秒预算
        self._melee_heal_this_second = 0.0
        # 提案 §13.8.1 第二批：连杀 / 移动蓄势 / 停火蓄势 / 闪避装填
        self._kill_streak = 0
        self._kill_streak_heals = 0
        self._move_streak = 0.0
        self._last_player_pos = pygame.Vector2(0, 0)
        self._weapon_idle = 0.0
        self._dodge_reload_ready = False
        self._coin_toss_used = 0
        self._glass_cannon_slot = -1
        # 提案 §13.8.2：赌徒锁槽 / 施法水洼
        self._locked_weapon_slots: dict[int, float] = {}
        self._ember_death_lines = 0
        self._spell_puddle_spawned = False
        # 提案 §13.8.2：相位网（闪避穿越）窗口与每房次数
        self._phase_through_time = 0.0
        self._phase_through_used = 0
        # 提案 §13.8.2 第四批
        self._burn_spread_used = False
        self._forge_slag_used = False
        self._dodge_fan_used = 0
        self._forge_slag_credit = 0
        # 提案 §13.10-B 重做件状态
        self._aegis_block_used = False
        self._cinder_shards_ready = 0.0
        self._low_hp_knock_used = False
        self._quiet_step_time = 0.0
        self._quiet_step_consumed = True
        self._turret_mark_target: Enemy | None = None
        self._turret_mark_time = 0.0
        # 提案 §13.10-B 第二批重做件状态
        self._ash_crown_ready = 0
        self._ash_crown_used = 0
        self._blast_seeds: list[pygame.Vector2] = []
        self._gale_push_ready = 0.0
        self._gale_charge = 0.0
        self._gilded_choice_used = False
        self._lattice_lines: list[dict[str, object]] = []
        self._scout_targets: list[Enemy] = []
        # 提案 §13.10-B 第三批状态
        self._discount_chip_used = False
        self._scope_preview: dict[str, object] | None = None
        # 美术清单 §10：敌潮入口裂纹（0.2 秒三段动画）
        self._entry_cracks: list[dict[str, object]] = []
        # 美术清单 §2：最近的开火特效（斩弧 / 枪口闪光）
        self._weapon_fx: list[dict[str, object]] = []
        self._scope_magnet_time = 0.0
        self._mirror_stand: dict[str, object] | None = None
        self._mutable_spore: dict[str, object] | None = None
        self._thorn_pyre_ready = False
        self._thorn_pyre_used = False
        self._vault_peek_used = False
        self._shop_peek_slot = -1
        # 美术清单 §18.7：刷新时「旧货收起 → 新货滑入」的动画计时
        self._shop_refresh_anim = 0.0
        self._room_lost_gold = 0
        # §8.2 诅咒运行态
        self._guaranteed_crit_time = 0.0     # 倒刺契约：闪避后的必暴窗口
        self._hungry_stacks = 0              # 饥饿核心：击杀累计的伤害层
        self._hungry_kill_count = 0
        self._echo_gold_counter = 0          # 回声债务：每 10 金币结算一次
        self._rift_hazards: list[dict] = []  # 裂隙疤痕：本房裂隙
        self._rift_timer = 0.0
        self._silent_bell_dim = False        # 寂静铃：预警图形压暗
        self._focus_target = None            # 单眼火控：当前集火目标
        # §11.7 画面设置的运行时表现：飘字 / 震屏 / 受伤闪屏
        self._damage_numbers: list[DamageNumber] = []
        self._shake_time = 0.0
        self._shake_strength = 0.0
        self._shake_cooldown = 0.0
        self._flash_time = 0.0
        self._hourglass_paid = False         # 逆行沙漏：本房是否已追加过敌人
        self._portal_anim = 0.0              # 传送门开启动画剩余时间
        self._loot_panel = False             # 当前弹出的是「本关结算」图形面板
        # 寻路网格缓存（nav.py）：敌人绕柱子用，每帧 sync 一次
        self._nav = NavCache()
        self._loot_cursor = 0
        self._room_cleared = False
        # 第 10 步路线状态机：一局走一条按种子生成的节点路线。
        self._route_tuning = RouteTuning()
        # 房间布局随机源（每进一房重新生成障碍物，同种子可复现）
        self._route_seed_rng = random.Random(self.config.run_seed)
        self._route = RunRoute.from_seed(self.config.run_seed, self._route_tuning)
        # 功能房（休息/奖励/锻造/商人/事件）用一个简单的待确认面板收尾。
        self._room_panel_title = ""
        self._room_panel_lines: list[str] = []
        self._room_panel_pending = False
        self._run_victory = False
        self._run_defeat = False
        self._run_settled = False
        # 是否已经为「当前房间」写过局内快照（写完才有可恢复的局）。
        self._has_run_snapshot = False
        # 局外营地面板（P 键开关）：分配永久点数、查看里程碑。
        self._camp_open = False
        self._camp_cursor = 0
        self._camp_message = ""
        self._forged_levels = [0, 0, 0, 0]
        self._rest_uses = 0
        self._forge_uses = 0
        # 奖励四选一（策划案：普通战斗三选一、奖励房与小首领四选一且至少一件罕见）。
        self._reward_options: list[dict[str, object]] = []
        self._reward_pending = False
        self._reward_taken = False
        self._map_open = False
        # 事件房与诅咒（诅咒系统还没做，先用集合占位供净化祭坛使用）。
        self._event: EventRoom | None = None
        self._seen_events: set[str] = set()      # 本局抽过的事件（避免同局重复）
        self._curses: set[str] = set()
        self._static_tide_timer = 4.0
        self._spawn_reserved: list[tuple[float, float]] = []
        # 随从（佣兵营地雇佣 / 召唤流派）
        self._followers: list[Follower] = []
        self._seen_enemy_kinds: set[str] = set()
        # 放置型建筑（召唤/建筑专精）：召唤槽会在战斗中自动部署炮台。
        self._turrets: list[Turret] = []
        self._turret_timer = 0.0
        self._heal_spores: list[pygame.Vector2] = []
        self._orbit_angle = 0.0
        self._decoys: list[dict[str, object]] = []
        # 爬行地雷（道具 crawling_mine）：沿地面追敌的爆炸物
        self._mines: list[Mine] = []
        # 最近 30 帧的帧率（设置里「显示 FPS」读它）
        self._fps_history: list[float] = []
        # 元素附着 / 元素反应的小字飘标签
        self._float_labels: list[FloatingLabel] = []
        # 同一只怪同一种附着的最小重发间隔（按 id(enemy) 记时间）
        self._label_cooldowns: dict[tuple[int, str], float] = {}
        # 清场兜底：残留敌人多久挪一次（替代原来的「子弹穿墙」）
        self._mopup_rescue_timer = 0.0
        # 本房已经部署过的召唤类道具（同一个道具一关只生效一次）
        self._deployed_this_room: set[str] = set()
        # 清场兜底的「破土」标记：{"enemy": Enemy, "spot": Vector2, "timer": 秒}
        self._rescue_marks: list[dict[str, object]] = []
        # 阵亡随从的复活倒计时队列
        self._follower_revives: list[dict[str, object]] = []
        # 场地危害（策划案 A7）：每房按进度生成 0–2 处，三段式循环
        self._terrain_hazards: list[dict[str, object]] = []
        # 下一房可选：-1 表示没在选择中
        self._route_choice = -1
        self._route_choice_options_cache: list[tuple[str, str]] = []
        # 提案 §13.5 道具的运行时状态
        self._overheat = 0.0             # 过热弹仓：连续命中计数
        self._repair_kit_timer = 0.0
        self._repair_kit_used = 0
        self._wound_charge = 0           # 伤口电池用（预留）
        self._counter_intercepts = 0     # 反相炮台核心：本轮已拦截数
        self._counter_core_used = 0
        self._dash_mine_count = 0        # 迁跃地雷图：本房已埋雷数
        # 美术清单 §9 第三批：盾卫构件 / 治疗蜂箱 / 空投箱
        self._shield_ward_angle = 0.0
        self._shield_ward_cooldown = 0.0
        self._heal_hive_timer = 0.0
        self._heal_hive_used = 0
        self._supply_crate: pygame.Vector2 | None = None
        self._supply_crate_lands = 0.0
        self._supply_crate_opened = False
        # 美术清单 §9 第五批：掩体投影仪 / 盾菇孢子
        self._cover_wall: dict[str, object] | None = None
        self._shield_spores: list[dict[str, object]] = []
        self._shield_spore_used = 0
        self._greenhouse: pygame.Vector2 | None = None
        self._greenhouse_spore_timer = 0.0
        self._greenhouse_spores: list[dict[str, object]] = []
        self._mirror_bastion_panels: list[dict[str, object]] = []
        self._sector_pulses: list[SectorPulse] = []
        # 提案 §13.5 第二批道具状态
        self._ember_marks: list[dict[str, object]] = []      # 余烬导火线留下的燃线
        self._frost_nets: list[dict[str, object]] = []        # 冰棱捕网
        self._fault_javelin_timer = 0.0                       # 断层标枪 CD
        self._rail_dir: pygame.Vector2 = pygame.Vector2(0, 0)  # 轨道校准仪：持续移动方向
        self._rail_timer = 0.0
        self._rail_ready = False                              # 下一发远程弹可弹跳
        self._scavenger_trail: list[tuple[pygame.Vector2, float]] = []
        self._bullet_caught = 0                               # 弹幕捕手已吸收
        self._beacon: pygame.Vector2 | None = None            # 迁徙信标位置
        # 提案 §13.5 第三批
        self._spores: list[pygame.Vector2] = []                # 孢子棋盘的孢子
        self._tuned_element = ""                               # 元素调音叉：本房定调
        self._tuning_used = False                              # 定调元素的首次加成是否已用
        self._prism_used = False                               # 反应棱镜：本房是否已转换
        self._chain_lines: list[dict[str, object]] = []        # 链路蚀刻器留下的短线
        self._mirrors: list[dict[str, object]] = []            # 小型镜阵的镜面
        # 提案 §13.5 第四批
        self._boss_adds: dict[int, list[object]] = {}           # id(首领) → 它的造物列表
        self._tide_charges = 0                                 # 潮汐电容：已蓄电荷
        self._tide_cooldown = 0.0
        self._shadow_swap_used = False                          # 影位交换器：每房一次
        self._price_coupon_marks = 0                            # 代价契券：已购买次数
        self._expired_archive_skips = 0                         # 过期档案：跳过的次数
        self._expired_extra_index = -1                          # 过期档案：本次多出的选项下标
        self._core_bond_debt = False                            # 炉心债券：债务中
        # §9 部署三段动画的追踪表：{"entity": 实体对象, "position": Vector2, "age": 秒}
        self._deploy_fx: list[dict[str, object]] = []
        # 图鉴与解锁：材料图鉴面板、追踪偏好、武器/道具解锁集合。
        self._codex_open = False
        # 开始界面：启动后先进标题页，玩家选「新的一局」或「继续」后才开始
        self._title_open = True
        self._title_selection = 0
        self._settings_open = False
        self._settings_tab = 0
        self._settings_cursor = 0
        self._window_scale = self.config.scale
        self._click_guard_until = 0          # 毫秒时间戳，见 _handle_events
        # 开发者选项（F9）：只改运行态，不写存档
        self._dev = DevOptions()
        # 出战准备页：选四把武器的流派后再开局
        # 待安装的武器与选槽位菜单状态
        self._bag_open = False
        self._bag_tab = 1      # 默认停在道具页（最常用），武器页按上键切换
        self._bag_cursor = 0
        # 背包里待安装的武器（捡到但还没装进槽位的）
        self._bag_weapons: list[str] = []
        self._bag_weapon_cursor = 0
        # 背包翻页：道具页与待安装武器页各自独立
        self._bag_item_page = 0
        self._bag_weapon_page = 0
        # 拖拽状态：正在拖的待安装武器下标（-1 表示没在拖）与鼠标位置
        self._drag_weapon = -1
        self._drag_pos: tuple[int, int] | None = None
        # 图形化锻造界面
        self._forge_open = False
        self._forge_cursor = 0
        self._pending_weapon = ""
        self._weapon_menu = False
        # 状态/提示条：只保留最近一条重要短提示（策划案：最多 30 字、持续 2 秒）
        # 已发现的特殊装备（拿到过任一对应材料才算发现，用于「自行探索」）
        self._discovered_equipment: set[str] = set()
        self._toast_text = ""
        self._toast_timer = 0.0
        self._codex_page = 0
        self._tracked_set = ""
        self._discovered_items: set[str] = set()

    @staticmethod
    def _load_item_defs() -> dict[str, dict[str, object]]:
        """Load prototype item tuning from the project data directory."""
        item_file = resource_path("data") / "items.json"
        fallback = {
            "prism_dust": {"name": "棱镜粉尘", "rarity": "common", "effects": {"damage": 0.08}},
            "glass_spur": {"name": "玻璃棘轮", "rarity": "rare", "effects": {"damage": 0.20, "move_speed": -0.05}},
            "bore_slug": {"name": "贯穿弹芯", "rarity": "uncommon", "effects": {"pierce": 1}},
            "split_prism": {"name": "分裂棱镜", "rarity": "rare", "effects": {"split": 1}},
            "echo_shard": {"name": "回响棱片", "rarity": "rare", "effects": {"echo_pulse": 1},
                            "cooldowns": {"echo_pulse": 0.24}},
            "hunter_compass": {"name": "猎星罗盘", "rarity": "epic", "effects": {"homing": 150}},
            "refraction_core": {"name": "折射晶核", "rarity": "rare", "effects": {"ricochet": 2}},
            "phase_coil": {"name": "闪界线圈", "rarity": "rare", "effects": {"phase_burst": 0.35},
                           "cooldowns": {"phase_burst": 0.3}},
        }
        try:
            with item_file.open("r", encoding="utf-8-sig") as handle:
                definitions = json.load(handle)
        except (OSError, json.JSONDecodeError):
            return fallback
        return GameApp._validate_item_defs(definitions, fallback)

    def _load_enemy_frames(self) -> None:
        """加载 assets/sprites/enemy_anim 下的敌人状态帧（缺失则退回单帧）。"""
        directory = resource_path("assets") / "sprites" / "enemy_anim"
        if not directory.exists():
            return
        for kind in ENEMY_SPRITE_SIZES:
            for state in ENEMY_ANIM_FPS:
                frames: list[pygame.Surface] = []
                for index in range(16):
                    path = directory / f"{kind}_{state}_{index}.png"
                    if not path.exists():
                        break
                    try:
                        frames.append(pygame.image.load(str(path)).convert_alpha())
                    except (OSError, pygame.error):
                        break
                if frames:
                    self._enemy_frames[(kind, state)] = frames

    def _load_player_frames(self) -> dict[str, list[pygame.Surface]]:
        """加载 assets/sprites/player_anim 下的动画帧；缺失则返回空表（退回单帧）。"""
        frames: dict[str, list[pygame.Surface]] = {}
        directory = resource_path("assets") / "sprites" / "player_anim"
        for state in PLAYER_ANIM_FPS:
            loaded: list[pygame.Surface] = []
            for index in range(64):
                path = directory / f"{state}_{index}.png"
                if not path.exists():
                    break
                try:
                    sprite = pygame.image.load(str(path)).convert_alpha()
                except (OSError, pygame.error):
                    break
                loaded.append(sprite)
            if loaded:
                frames[state] = loaded
        return frames

    def _player_frame(self) -> pygame.Surface | None:
        """按当前状态与时间选帧（H3 帧表：待机0.16s/帧，其余见 PLAYER_ANIM_FPS）。"""
        frames = self._player_frames
        if not frames:
            return self._player_sprite
        player = self._player
        if player.health <= 0 and "death" in frames:
            state = "death"
            elapsed = self._death_anim_time
        elif player.hurt_flash > 0 and "hurt" in frames:
            state = "hurt"
            elapsed = PLAYER_HURT_TOTAL - player.hurt_flash
        elif player.dodge_time > 0 and "dodge" in frames:
            state = "dodge"
            elapsed = DODGE_DURATION - player.dodge_time
        elif player.moving and "move" in frames:
            state = "move"
            elapsed = player.anim_time
        elif "idle" in frames:
            state = "idle"
            elapsed = player.anim_time
        else:
            return self._player_sprite
        sequence = frames[state]
        per_frame = PLAYER_ANIM_FPS[state]
        index = int(elapsed / per_frame)
        if state == "death":
            index = min(index, len(sequence) - 1)
        else:
            index %= len(sequence)
        return sequence[index]

    @staticmethod
    def _load_tile(name: str) -> pygame.Surface | None:
        """加载 assets/tiles 下的场景贴图；缺失返回 None。"""
        path = resource_path("assets") / "tiles" / name
        if not path.exists():
            return None
        try:
            return pygame.image.load(str(path)).convert_alpha()
        except (OSError, pygame.error):
            return None

    @staticmethod
    def _load_item_icons() -> dict[str, str]:
        """加载道具→图标原型映射；文件缺失时返回空表（调用方回退 dust）。"""
        path = resource_path("data") / "item_icons.json"
        try:
            with path.open("r", encoding="utf-8-sig") as handle:
                data = json.load(handle)
        except (OSError, json.JSONDecodeError):
            return {}
        if not isinstance(data, dict):
            return {}
        return {str(k): str(v) for k, v in data.items() if isinstance(v, str)}

    def _item_icon(self, item_id: str) -> pygame.Surface | None:
        """取一件道具的图标贴图。

        优先用 §8 的逐件图标 assets/sprites/items/item_<id>.png；
        缺失时退回旧的 16 原型图标（保证任何道具都有图）。
        """
        if item_id in self._item_art:
            return self._item_art[item_id]
        art = self._load_sprite(f"items/item_{item_id}.png")
        self._item_art[item_id] = art
        if art is not None:
            return art
        arch = self._item_icons.get(item_id, "dust")
        return self._icon_sprites.get(arch)

    @staticmethod
    def _load_weapon_defs() -> dict[str, dict[str, object]]:
        """加载武器数据表；坏条目跳过，全坏则退回内置最小表。"""
        weapon_file = resource_path("data") / "weapons.json"
        fallback = {
            "iron_cleaver": {"name": "裂钢巨刃", "tag": "melee", "element": "none",
                             "rarity": "common", "damage_scale": 1.15,
                             "interval_scale": 1.0, "range": 40},
            "longshot_crossbow": {"name": "远眺弩", "tag": "ranged", "element": "none",
                                  "rarity": "common", "damage_scale": 1.1,
                                  "interval_scale": 1.0, "range": 165},
        }
        try:
            with weapon_file.open("r", encoding="utf-8-sig") as handle:
                definitions = json.load(handle)
        except (OSError, json.JSONDecodeError):
            return fallback
        if not isinstance(definitions, dict):
            return fallback
        valid: dict[str, dict[str, object]] = {}
        for weapon_id, definition in definitions.items():
            if (not isinstance(weapon_id, str) or not weapon_id.strip()
                    or not isinstance(definition, dict)
                    or not isinstance(definition.get("name"), str)
                    or definition.get("tag") not in {"melee", "spell", "ranged"}):
                continue
            rarity = definition.get("rarity")
            if rarity not in {"common", "uncommon", "rare", "epic", "legendary"}:
                continue
            scales = (definition.get("damage_scale", 1.0), definition.get("interval_scale", 1.0),
                      definition.get("range", 150.0))
            if any(isinstance(value, bool) or not isinstance(value, (int, float))
                   or not isfinite(value) or value <= 0 for value in scales):
                continue
            valid[weapon_id] = definition
        return valid or fallback

    @staticmethod
    def _validate_item_defs(
        definitions: object, fallback: dict[str, dict[str, object]]
    ) -> dict[str, dict[str, object]]:
        """Filter malformed content records without rejecting valid siblings."""
        if not isinstance(definitions, dict) or not definitions:
            return fallback
        valid: dict[str, dict[str, object]] = {}
        for item_id, definition in definitions.items():
            rarity = definition.get("rarity") if isinstance(definition, dict) else None
            if (not isinstance(item_id, str) or not item_id.strip() or not isinstance(definition, dict)
                    or not isinstance(definition.get("name"), str) or not definition["name"].strip()
                    or not isinstance(rarity, str)
                    or rarity not in {"common", "uncommon", "rare", "epic", "legendary"}):
                continue
            effects = definition.get("effects")
            if not isinstance(effects, dict) or not effects:
                continue
            if any(key not in {"damage", "attack_speed", "move_speed", "max_health", "crit_chance",
                               "crit_damage", "dodge_cooldown", "pickup_range", "knockback",
                               "element_power", "pierce", "split", "echo_pulse", "homing", "ricochet",
                               "phase_burst", "kill_burst", "hurt_thorns", "gold_gain",
                               "heal_on_kill", "luck", "room_turret", "heal_spore",
                               "slow_on_hit", "burn_on_hit", "explode_on_hit", "chain_hit",
                               "lifesteal", "orbit_shard", "decoy", "slow_field",
                               "rune_tower", "repair_drone", "shadow_hound",
                   "crawling_mine", "chase_bee", "collector_drone",
                   "overheat_mag", "repair_kit", "dash_mine", "counter_core",
                   "wound_battery", "ember_fuse", "frost_net", "fault_javelin",
                   "returning_blade", "rail_calibrator", "scavenger_echo",
                   "bullet_catcher", "migration_beacon",
                   "wall_nail", "spore_board", "tuning_fork", "reaction_prism",
                   "chain_etcher", "mirror_array", "tide_capacitor",
                   "shadow_swapper", "price_coupon", "expired_archive", "core_bond",
                   "shield_ward", "heal_hive", "supply_drop",
                   "tracked_turret", "stationary_sentry", "forge_spirit",
                   "fault_cannon", "cover_projector", "shield_spore",
                   "shrapnel_crow", "spore_greenhouse", "mirror_bastion", "twin_tower",
                   "nail_pin", "armor_break", "ranged_barrel", "melee_lifesteal",
                   "kill_streak_heal", "hunter_mark", "movement_pierce",
                   "idle_windup", "dodge_reload",
                   "coin_toss", "gold_loss_on_hit", "glass_cannon_focus",
                   "toxin_trail", "storm_jump",
                   "crit_weak_point", "crit_illuminate", "crit_slow_bonus",
                   "gambler_lock", "reaction_explode", "spell_puddle",
                   "frost_reaction_explode", "ember_death_line", "bounce_decay",
                   "pierce_needle", "crit_windup_cut", "phase_through",
                   "element_swap", "burn_spread", "forge_slag", "shield_pierce",
                   "dodge_fan_shards", "twin_mirror", "element_swap_generic",
                   "gold_magnet", "block_projectile", "cinder_shards", "hook_snag",
                   "low_hp_knockback", "quiet_step", "far_mark", "turret_mark",
                   "ash_crown_line", "blast_seed", "ember_vein_mark", "gale_push",
                   "gilded_choice", "lattice_line", "scout_bees",
                   "discount_chip", "scope_preview", "mirror_stand",
                   "mutable_spore", "thorn_pyre", "twin_sentry", "vault_peek"}
                   or isinstance(value, bool) or not isinstance(value, (int, float))
                   or not isfinite(value)
                   for key, value in effects.items()):
                continue
            cooldowns = definition.get("cooldowns", {})
            if (not isinstance(cooldowns, dict)
                    or any(key not in effects or isinstance(value, bool)
                           or not isinstance(value, (int, float)) or not isfinite(value) or value < 0
                           for key, value in cooldowns.items())):
                continue
            valid[item_id] = definition
        return valid or fallback

    @staticmethod
    def _font_has_cjk(font: pygame.font.Font) -> bool:
        """用两个不同汉字渲染结果是否相同来判断字体是否真的带汉字字形。"""
        try:
            left = pygame.image.tostring(font.render("测", False, (255, 255, 255)), "RGB")
            right = pygame.image.tostring(font.render("试", False, (255, 255, 255)), "RGB")
        except pygame.error:
            return False
        return left != right and max(left, default=0) > 40

    # 最近一次成功加载的中文字体路径（自检报告与设置界面会读它）
    FONT_SOURCE = ""

    @classmethod
    def _make_font(cls, size: int) -> tuple[pygame.font.Font, bool]:
        """返回 (字体, 是否支持中文)。优先随包字体，其次本机中文字体。"""
        project_root = resource_path()
        bundled = project_root / BUNDLED_FONT_DIR
        candidates: list[Path] = []
        if bundled.is_dir():
            candidates.extend(sorted(path for path in bundled.iterdir()
                                     if path.suffix.lower() in FONT_SUFFIXES))
        candidates.extend(Path(path) for path in CJK_SYSTEM_FONTS)
        for path in candidates:
            if not path.exists():
                continue
            try:
                font = pygame.font.Font(str(path), size)
            except (OSError, pygame.error):
                continue
            if cls._font_has_cjk(font):
                GameApp.FONT_SOURCE = str(path)
                return font, True
        return pygame.font.Font(None, size), False

    @staticmethod
    def _wrap_text(font: pygame.font.Font, text: str, max_width: int) -> list[str]:
        """按像素宽度折行（中文按字折、英文优先在空格处断）。

        事件台的选项文案最长有 19 个汉字，之前 tooltip 固定 132px 宽、
        超出直接加「…」截断 —— 玩家反馈「事件房有些事件文案显示不完全」。
        """
        if max_width <= 0 or not text:
            return [text] if text else []
        if font.size(text)[0] <= max_width:
            return [text]
        lines: list[str] = []
        current = ""
        for char in text:
            candidate = current + char
            if font.size(candidate)[0] <= max_width or not current:
                current = candidate
                continue
            # 英文单词尽量不拆：回退到最后一个空格
            if " " in current and char != " ":
                head, _, tail = current.rpartition(" ")
                if head:
                    lines.append(head)
                    current = (tail + char) if tail else char
                    continue
            lines.append(current)
            current = char
        if current:
            lines.append(current)
        return lines

    @staticmethod
    def _fit_text(font: pygame.font.Font, text: str, max_width: int | None) -> str:
        """HUD 文本按可用宽度裁剪，避免中文长行溢出画布被硬切。"""
        if not max_width or max_width <= 0 or font.size(text)[0] <= max_width:
            return text
        ellipsis = "…"
        trimmed = text
        while trimmed and font.size(trimmed + ellipsis)[0] > max_width:
            trimmed = trimmed[:-1]
        return trimmed + ellipsis if trimmed else ""

    def initialize(self) -> None:
        pygame.init()
        pygame.display.set_caption(self.config.title)
        # 窗口倍率跟随设置（存档里存过就让下次启动也一致）
        # GameConfig 是 frozen dataclass，不能改 config.scale，另存一份窗口倍率
        self._window_scale = max(1, int(self._settings.get("scale", 1)) + 1)
        self._window = pygame.display.set_mode(
            (self.config.logical_width * self._window_scale,
             self.config.logical_height * self._window_scale),
            pygame.RESIZABLE,
        )
        # 音频：程序化音效（没有声卡/没有 SDL_mixer 时静默降级，绝不崩）
        audio.init()
        self._apply_audio_settings()
        self._canvas = pygame.Surface((self.config.logical_width, self.config.logical_height))
        self._font, big_cjk = self._make_font(HUD_BIG_FONT_SIZE)
        self._small_font, small_cjk = self._make_font(HUD_SMALL_FONT_SIZE)
        self._cjk_font_available = big_cjk and small_cjk
        player_sprite = self._load_sprite("player.png")
        self._player_sprite = (self._scale_sprite(player_sprite, PLAYER_SPRITE_SIZE)
                               if player_sprite is not None else None)
        self._player_frames = self._load_player_frames()
        self._load_enemy_frames()
        # 场景贴图：地砖 / 障碍 / 出口（缺失时退回原来的纯色绘制）
        self._floor_tile = self._load_tile("floor.png")
        self._obstacle_tile = self._load_tile("obstacle.png")
        self._exit_tile = self._load_tile("exit.png")
        # 附录 H8：三套区域主题贴图（按区域自动切换）
        self._themed_tiles: dict[str, tuple[pygame.Surface | None, pygame.Surface | None]] = {
            theme: (self._load_tile(f"floor_{theme}.png"),
                    self._load_tile(f"obstacle_{theme}.png"))
            for theme in AREA_THEME_BY_AREA.values()
        }
        # 道具图标：按 data/item_icons.json 把每件道具映射到图标原型。
        self._icon_sprites: dict[str, pygame.Surface] = {}
        for arch in ("dust", "spike", "bullet", "prism", "shard", "coil", "compass",
                     "core", "plate", "gear", "vial", "lens", "hook", "chain", "crown", "mask"):
            sprite = self._load_sprite(f"icon_{arch}.png")
            if sprite is not None:
                # 列表行距只有 15px，统一缩到 ICON_DISPLAY_SIZE 免得压行
                self._icon_sprites[arch] = self._scale_sprite(sprite, ICON_DISPLAY_SIZE)
        self._item_icons = self._load_item_icons()
        # 敌种贴图：按 enemy_<kind>.png 命名；缺失的敌种单独回退色块。
        self._enemy_sprites: dict[str, pygame.Surface] = {}
        for kind in ENEMY_KIND_NAMES:
            sprite = self._load_sprite(f"enemy_{kind}.png")
            if sprite is not None:
                # 贴图按自身原生尺寸使用：不同敌种尺寸不同，
                # 强行缩放到统一尺寸会糊像素（§7 明确每只尺寸不同）。
                self._enemy_sprites[kind] = sprite
        # 有局内快照就恢复到「当前房间开始前」，否则从路线首个节点开局。
        self._restore_run_if_available()

    @staticmethod
    def _load_sprite(name: str) -> pygame.Surface | None:
        """加载 assets/sprites 下的贴图；缺失或损坏时返回 None（退回色块）。"""
        path = resource_path("assets") / "sprites" / name
        if not path.exists():
            return None
        try:
            image = pygame.image.load(str(path))
        except (OSError, pygame.error):
            return None
        return image.convert_alpha()

    @staticmethod
    def _scale_sprite(sprite: pygame.Surface, size: int) -> pygame.Surface:
        """把贴图缩放到指定边长（像素风关闭平滑，避免糊边）。"""
        if sprite.get_width() == size:
            return sprite
        return pygame.transform.scale(sprite, (size, size))

    def _restore_run_if_available(self) -> bool:
        """尝试恢复上一局未结束的房间。成功恢复则重进该房。"""
        loaded = self._save_store.load()
        run = loaded.run if loaded is not None else None
        if not isinstance(run, dict):
            self._prepare_current_route_room()
            return False
        if not self._apply_run_snapshot(run):
            self._prepare_current_route_room()
            return False
        self._has_run_snapshot = True
        self._prepare_current_route_room()
        return True

    # 解锁门槛：累计战斗场数 → 解锁的武器/道具稀有度档。
    UNLOCK_STEPS = ((0, "common"), (4, "uncommon"), (10, "rare"),
                    (18, "epic"), (26, "legendary"))

    def _refresh_unlocks(self) -> None:
        """按局外累计战斗场数解锁武器与道具（策划案 §4「解锁」）。"""
        battles = self._profile.total_battles
        allowed: set[str] = set()
        for threshold, rarity in self.UNLOCK_STEPS:
            if battles >= threshold:
                allowed.add(rarity)
        self._unlocked_weapons = {weapon_id for weapon_id, definition in self._weapon_defs.items()
                                  if str(definition.get("rarity")) in allowed}
        self._unlocked_items = {self.resolve_item_id(item_id)
                                for item_id, definition in self._all_item_defs.items()
                                if str(definition.get("rarity")) in allowed}

    def _curse_mult(self, stat: str) -> float:
        """当前诅咒对某项数值的合乘数（无诅咒时为 1.0）。"""
        if not self._curses:
            return 1.0
        return stat_multiplier(self._curses, stat)

    def _apply_curse(self, curse_id: str) -> str:
        """施加一条诅咒：已持有则改为金币补偿（不叠加）。"""
        definition = CURSE_DEFS.get(curse_id)
        if definition is None:
            return "未知诅咒"
        if curse_id in self._curses:
            self._player.currency += 15
            return f"{definition.name} 已持有，转 15 金币"
        self._curses.add(curse_id)
        # 生命上限类诅咒要立刻夹住当前生命。
        if definition.modifiers.get("max_health", 1.0) != 1.0:
            self._player.max_health = max(1.0, 100.0 + self._meta_base.get("max_health", 0.0))
            self._player.max_health *= self._curse_mult("max_health")
            self._player.health = min(self._player.health, self._player.max_health)
        extra = self._curse_acquire_side_effects(definition)
        return f"获得诅咒：{definition.name}（{definition.upside} / {definition.downside}）" + extra

    def _curse_acquire_side_effects(self, definition) -> str:
        """§8.2 某些诅咒在「拿到的那一刻」就要结算（赌注/饥饿核心/蜂群）。"""
        extra = ""
        if definition.hook == "core_gamble":
            self._player.health = max(1.0, self._player.health * 0.5)
            gift = self._roll_item_of_rarity("epic")
            if gift:
                self._apply_item(gift)
                extra = (f"（生命减半，获得史诗道具："
                         f"{self._item_display_name(gift)}）")
        if definition.hook == "hungry_core":
            self._hungry_stacks = 0
            self._hungry_kill_count = 0
        if definition.hook == "swarm_unbound":
            for index in range(SWARM_EXTRA_FOLLOWERS):
                swarmling = Follower(
                    position=pygame.Vector2(self._player.x + 20 + index * 8,
                                            self._player.y - 12 + index * 6),
                    health=24.0,
                    damage=(6.0 + 0.8 * self._room_number) * SWARM_FOLLOWER_DAMAGE_SCALE)
                self._followers.append(swarmling)
                self._mark_deploy(swarmling, swarmling.position)
            extra = f"（{SWARM_EXTRA_FOLLOWERS} 名随从加入）"
        return extra

    def _random_curse(self) -> str:
        pool = [curse_id for curse_id in CURSE_IDS if curse_id not in self._curses]
        return self._upgrade_rng.choice(pool) if pool else self._upgrade_rng.choice(list(CURSE_IDS))

    def _apply_meta_bonuses(self) -> None:
        """把局外永久点数折算成开局基础值（局内不可重置）。"""
        profile_bonus = self._profile.bonus
        self._player.max_health = 100.0 + profile_bonus("max_health")
        self._player.health = self._player.max_health
        self._meta_base = {
            "move_speed": profile_bonus("move_speed"),
            "attack_speed": profile_bonus("attack_speed"),
            "crit_chance": profile_bonus("crit_chance"),
            "crit_damage": profile_bonus("crit_damage"),
            "luck": profile_bonus("luck"),
            "dodge_cooldown": profile_bonus("dodge_cooldown"),
            "melee_damage": profile_bonus("melee_damage"),
            "ranged_damage": profile_bonus("ranged_damage"),
            "spell_power": profile_bonus("spell_power"),
        }
        self._run_stats["move_speed"] += self._meta_base["move_speed"]
        self._run_stats["attack_speed"] += self._meta_base["attack_speed"]
        self._run_stats["crit_chance"] += self._meta_base["crit_chance"]
        self._run_stats["crit_damage"] += self._meta_base["crit_damage"]
        self._run_stats["luck"] += self._meta_base["luck"]
        # 闪避冷却按“冷却倒计时加速”实现，与局内强化同一口径。
        self._run_stats["dodge_cooldown"] -= self._meta_base["dodge_cooldown"]
        self._refresh_unlocks()

    def _damage_bonus_for(self, tag: str) -> float:
        """按流派取局外伤害加成：近战/远程/法术各自独立。"""
        if tag == "melee":
            bonus = self._meta_base.get("melee_damage", 0.0)
            # §8.2 C15 红雾滤镜：近战伤害 +35%
            if has_hook(self._curses, "red_fog_lens"):
                bonus += RED_FOG_MELEE_BONUS
            return bonus
        if tag == "spell":
            return self._meta_base.get("spell_power", 0.0)
        return self._meta_base.get("ranged_damage", 0.0)

    def _camp_adjust(self, delta: int) -> None:
        """在营地面板里调整某项永久属性（每级 1 点，受上限约束）。"""
        keys = list(META_STATS)
        key = keys[self._camp_cursor % len(keys)]
        stat = META_STATS[key]
        if delta > 0:
            if self._profile.allocate(key, 1):
                self._camp_message = f"{stat.name} +1"
            else:
                self._camp_message = (f"{stat.name} 已满级" if self._profile.allocation.get(key, 0)
                                      >= stat.cap else "可用点数不足")
        else:
            current = self._profile.allocation.get(key, 0)
            if current <= 0:
                self._camp_message = f"{stat.name} 未分配"
            else:
                self._profile.allocation[key] = current - 1
                if self._profile.allocation[key] <= 0:
                    del self._profile.allocation[key]
                self._camp_message = f"{stat.name} -1"
        self._apply_meta_bonuses()
        self._save_progress()

    def _finish_run(self, victory: bool) -> None:
        """一局结束：结算里程碑点数、记录最好区域，并落盘。"""
        # 结算界面是静帧：清掉震屏/闪屏，否则死亡画面会一直抖
        self._shake_time = 0.0
        self._shake_strength = 0.0
        self._flash_time = 0.0
        if self._run_settled:
            return
        self._run_settled = True
        battles = max(0, self._room_number)
        self._profile.record_battles(battles)
        self._profile.best_area = max(self._profile.best_area, self._route.current.area)
        # 一局已结束：清掉局内快照，下次启动不会再恢复这局。
        self._clear_run_snapshot()

    def _run_snapshot(self) -> dict[str, object]:
        """当前这局的可恢复状态。

        只记录「房间开始前」的持久状态：敌人、弹体、预警等瞬时实体不进档，
        恢复后由 `_prepare_current_route_room` 重新生成。
        """
        return {
            "room_number": self._room_number,
            "route_index": self._route.index,
            "run_seed": self.config.run_seed,
            "cleared_nodes": [index for index, node in enumerate(self._route.nodes)
                              if node.cleared],
            "player": {
                "health": self._player.health,
                "max_health": self._player.max_health,
                "shield": self._player.shield,
                "currency": self._player.currency,
                "experience": self._player.experience,
            },
            "run_stats": dict(self._run_stats),
            "items": dict(self._items),
            "item_effects": dict(self._item_effects),
            "forged_levels": list(self._forged_levels),
            "upgrade_count": self._upgrade_count,
            "selected_slot": self._selected_slot,
            "slot_weapon_ids": list(self._slot_weapon_ids),
            "weapon_tags": list(self._weapon_tags),
            "weapon_elements": list(self._weapon_elements),
            "special_materials": sorted(self._special_materials),
            "special_equipment": {name: {"assembled": bool(data["assembled"]),
                                         "cooldown": float(data["cooldown"])}
                                  for name, data in self._special_equipment.items()},
            "duplicate_material_count": self._duplicate_material_count,
            "miniboss_material_guaranteed": self._miniboss_material_guaranteed,
            "material_sources": {origin: dict(entries)
                                 for origin, entries in self._material_sources.items()},
        }

    def _apply_run_snapshot(self, data: object) -> bool:
        """从存档恢复到「当前房间开始前」。数据不合法时返回 False，不抛异常。"""
        if not isinstance(data, dict):
            return False
        try:
            room_number = int(data.get("room_number", 1))
            route_index = int(data.get("route_index", 0))
        except (TypeError, ValueError):
            return False
        if not 0 <= route_index < len(self._route.nodes):
            return False

        # 路线：重建已清标记，回到该房间起点。
        cleared = data.get("cleared_nodes")
        if isinstance(cleared, list):
            for index in cleared:
                if isinstance(index, int) and 0 <= index < len(self._route.nodes):
                    self._route.nodes[index].cleared = True
        self._route.index = route_index
        self._route.reveal(route_index)
        self._room_number = max(1, room_number)

        player = data.get("player")
        if isinstance(player, dict):
            for key in ("health", "max_health", "shield", "currency"):
                value = player.get(key)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    setattr(self._player, key, float(value))
            experience = player.get("experience")
            if isinstance(experience, int) and not isinstance(experience, bool):
                self._player.experience = max(0, experience)
        self._player.health = min(self._player.health, self._player.max_health)

        stats = data.get("run_stats")
        if isinstance(stats, dict):
            for key in self._run_stats:
                value = stats.get(key)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    self._run_stats[key] = float(value)
        items = data.get("items")
        if isinstance(items, dict):
            restored_items: dict[str, int] = {}
            for key, value in items.items():
                key = str(key)
                if not isinstance(value, int) or isinstance(value, bool):
                    continue
                # §13.10-A：旧存档里的退役 ID 迁移到主留 ID，进度不会丢
                mapped = self.resolve_item_id(key)
                if mapped in self._item_defs:
                    restored_items[mapped] = restored_items.get(mapped, 0) + value
            self._items = restored_items
        effects = data.get("item_effects")
        if isinstance(effects, dict):
            self._item_effects = {str(key): float(value) for key, value in effects.items()
                                  if isinstance(value, (int, float))
                                  and not isinstance(value, bool)}
        forged = data.get("forged_levels")
        if isinstance(forged, list) and len(forged) == 4:
            self._forged_levels = [int(value) for value in forged
                                   if isinstance(value, int) and not isinstance(value, bool)] or [0, 0, 0, 0]
        upgrade_count = data.get("upgrade_count")
        if isinstance(upgrade_count, int) and not isinstance(upgrade_count, bool):
            self._upgrade_count = max(0, upgrade_count)
        slot = data.get("selected_slot")
        if isinstance(slot, int) and not isinstance(slot, bool) and 0 <= slot < 4:
            self._selected_slot = slot
        weapon_ids = data.get("slot_weapon_ids")
        if isinstance(weapon_ids, list) and len(weapon_ids) == 4:
            self._slot_weapon_ids = [str(value) if isinstance(value, str) else ""
                                     for value in weapon_ids]
        tags = data.get("weapon_tags")
        if isinstance(tags, list) and len(tags) == 4:
            self._weapon_tags = [str(value) for value in tags]
        elements = data.get("weapon_elements")
        if isinstance(elements, list) and len(elements) == 4:
            self._weapon_elements = [str(value) for value in elements]
        for index in range(4):
            self._slot_weapons[index].tag = self._weapon_tags[index]
            self._slot_weapons[index].element = self._weapon_elements[index]
            # 弹体外观由武器 id 决定；读档时按 id 重新查表，旧存档也不会丢外观
            definition = self._weapon_defs.get(self._slot_weapon_ids[index], {})
            self._slot_weapons[index].bullet = str(
                definition.get("bullet", DEFAULT_BULLET))

        materials = data.get("special_materials")
        if isinstance(materials, list):
            self._special_materials = {str(value) for value in materials
                                       if isinstance(value, str)}
        equipment = data.get("special_equipment")
        if isinstance(equipment, dict):
            for name, saved in equipment.items():
                current = self._special_equipment.get(name)
                if current is None or not isinstance(saved, dict):
                    continue
                current["assembled"] = bool(saved.get("assembled"))
                cooldown = saved.get("cooldown")
                if isinstance(cooldown, (int, float)) and not isinstance(cooldown, bool):
                    current["cooldown"] = max(0.0, float(cooldown))
        duplicates = data.get("duplicate_material_count")
        if isinstance(duplicates, int) and not isinstance(duplicates, bool):
            self._duplicate_material_count = max(0, duplicates)
        guaranteed = data.get("miniboss_material_guaranteed")
        if isinstance(guaranteed, bool):
            self._miniboss_material_guaranteed = guaranteed
        sources = data.get("material_sources")
        if isinstance(sources, dict):
            self._material_sources = {
                str(origin): {str(material): int(count) for material, count in entries.items()
                              if isinstance(count, int) and not isinstance(count, bool)}
                for origin, entries in sources.items() if isinstance(entries, dict)
            }
        return True

    def _clear_run_snapshot(self) -> None:
        """一局结束后清掉局内快照，避免下次启动恢复一局已结束的档。"""
        self._has_run_snapshot = False
        snapshot = SaveSnapshot(meta=self._profile.to_dict(), run=None)
        try:
            self._save_store.save(snapshot)
        except OSError:
            pass

    def _save_progress(self) -> None:
        """写档：局外档案 + 局内快照（快照始终是「当前房间开始前」）。"""
        run = self._run_snapshot() if self._has_run_snapshot else None
        meta = self._profile.to_dict()
        meta["settings"] = dict(self._settings)      # §11.7 设置随档案持久化
        snapshot = SaveSnapshot(meta=meta, run=run)
        try:
            self._save_store.save(snapshot)
        except OSError:
            # 存档失败不影响本局继续，只提示。
            self._shop_message = "存档写入失败"

    def _prepare_current_route_room(self) -> None:
        node = self._route.current
        # 进任何房间都先清掉上一房的交互台，否则休息台/奖励台会残留到下一关
        self._stations = []
        self._room_station = ""
        self._station_menu = ""
        # 按区域切换场景主题贴图（H8）
        self._apply_area_theme()
        # 房间布局每关重新随机（否则每张图的障碍物完全一样）
        self._room = Room.prototype(self.config, self._route_seed_rng)
        # 换房后把玩家放到安全位置：新布局可能把出生点压在障碍上
        self._place_player_safely()
        # 道具召唤物不跨房间：进新房间一律清空，由道具在本房重新召唤。
        # 雇佣随从不清：它们是花钱雇佣的，本局有效。
        self._turrets.clear()
        self._dying_enemies.clear()
        self._heal_spores.clear()
        self._decoys.clear()
        self._mines.clear()
        self._rescue_marks.clear()
        self._deploy_fx.clear()
        self._turret_timer = 0.0
        if node.kind in BATTLE_KINDS:
            self._prepare_battle_room(node)
        else:
            # 功能房绝不刷怪：先清空上一关残留的刷怪预算与战场实体。
            # （之前漏了这步，导致奖励房里还在持续刷怪）
            self._enemies.clear()
            self._enemies_to_spawn = 0
            self._total_enemies = 0
            self._alive_limit = 0
            self._projectiles.clear()
            self._enemy_projectiles.clear()
            self._ground_strikes.clear()
            self._meteors.clear()
            self._elemental_grounds.clear()
            self._corrosion_zones.clear()
            self._overload_fields.clear()
            self._drops.clear()
            self._resolve_functional_room(node)

    def run(self, max_frames: int | None = None) -> None:
        self.initialize()
        clock = pygame.time.Clock()
        self.running = True
        frames = 0
        while self.running and (max_frames is None or frames < max_frames):
            frame_dt = min(clock.tick(self.config.target_fps) / 1000.0, 0.1)
            self._sample_fps(frame_dt)
            self._handle_events()
            if not self.paused:
                self.accumulator += frame_dt
                while self.accumulator >= self.fixed_dt:
                    self._update(self.fixed_dt)
                    self.accumulator -= self.fixed_dt
            self._render()
            frames += 1
        pygame.quit()

    def _title_rect(self, index: int) -> pygame.Rect:
        """§11.2 开始界面左侧竖排按钮：高 18、间隔 4。"""
        x, y, w, h = TITLE_MENU_BOX
        return pygame.Rect(x, y + index * (h + 4), w, h)

    def _confirm_title(self) -> None:
        """§11.2 开始界面的五项：新局 / 继续 / 图鉴 / 设置 / 退出。"""
        action = TITLE_MENU[self._title_selection % len(TITLE_MENU)]
        if action == "quit":
            self.running = False
            return
        if action == "continue":
            if self._save_store.load() is None:
                return
            self._restore_run_if_available()
        elif action == "codex":
            # 只打开图鉴覆盖层，标题页保留：否则关掉图鉴会落到一个没开局的空场景里
            self._codex_open = True
            self._codex_page = 0
            return
        elif action == "settings":
            self._settings_open = True
            self._settings_tab = 0
            self._settings_cursor = 0
            return
        else:
            self._start_new_run()
        self._title_open = False

    def _start_new_run(self) -> None:
        """开新局：装配两把默认武器，清空其余槽位。"""
        # 重新播种，保证每局奖励/掉落都不一样
        self._clear_run_snapshot()
        self._upgrade_rng = random.Random()
        self._route_seed = self._upgrade_rng.randrange(1, 10 ** 9)
        # 房间布局用独立随机源：同种子可复现，但每进一房都重新布局
        self._route_seed_rng = random.Random(self._route_seed)
        self._route = RunRoute.from_seed(self._route_seed, self._route_tuning)
        # 先把上一局的残留状态全部归零，再装初始武器
        self._reset_run_state()
        # 初始两把默认武器，另两槽留空
        self._slot_weapon_ids = ["", "", "", ""]
        for index, weapon_id in enumerate(STARTING_WEAPONS[:4]):
            if weapon_id in self._weapon_defs:
                self._install_weapon(index, weapon_id)
        # 玩家出生在房间偏下位置，避免一进功能房就踩到中央传送门
        self._player.x = self._room.bounds.centerx
        self._player.y = self._room.bounds.bottom - 34
        self._prepare_current_route_room()

    def _reset_run_state(self) -> None:
        """把一局内的所有状态归零（开新局时必须先调）。

        集中在这里，避免像之前那样只重置一半，导致上一局的房间序号、
        奖励台子、材料等残留到新一局。
        """
        # 房间进度
        self._room_number = 1
        self._room_cleared = False
        self._run_victory = False
        self._run_defeat = False
        self._run_settled = False
        # 战场实体
        self._enemies.clear()
        self._projectiles.clear()
        self._enemy_projectiles.clear()
        self._ground_strikes.clear()
        self._corrosion_zones.clear()
        self._elemental_grounds.clear()
        self._overload_fields.clear()
        self._impact_pulses.clear()
        self._explosions.clear()
        self._hit_sparks.clear()
        self._reaction_bursts.clear()
        self._drops.clear()
        self._special_casts.clear()
        self._follower_revives.clear()
        self._float_labels.clear()
        self._label_cooldowns.clear()
        self._special_markers.clear()
        self._lane_sweeps.clear()
        self._skyfall_shells.clear()
        self._followers.clear()
        self._turrets.clear()
        self._heal_spores.clear()
        self._decoys.clear()
        self._mines.clear()
        self._rescue_marks.clear()
        self._deploy_fx.clear()
        self._spawn_reserved.clear()
        # 刷怪预算
        self._total_enemies = self._enemy_budget(self._room_number)
        self._enemies_to_spawn = self._total_enemies
        self._alive_limit = self._alive_cap(self._room_number)
        self._spawn_timer = 0.0
        self._spawn_index = 0
        self._room_elapsed = 0.0
        self._player_poison_time = 0.0
        # 房间交互台（上一局残留会让地图出现幽灵交互区）
        self._room_station = ""
        self._stations = []
        self._station_menu = ""
        self._merchant_passed = False
        # 面板与菜单
        self._room_panel_pending = False
        self._room_panel_lines = []
        self._room_panel_title = ""
        self._reward_pending = False
        self._reward_taken = False
        self._reward_options = []
        self._upgrade_pending = False
        self._upgrade_options = []
        self._queued_level_ups = 0
        self._pending_room_transition = False
        self._event = None
        self._seen_events: set[str] = set()
        self._shop = None
        self._shop_sell_mode = False
        self._shop_sell_cursor = 0
        self._shop_message = ""
        self._shop_cursor = 0
        self._weapon_menu = False
        self._pending_weapon = ""
        self._bag_open = False
        self._codex_open = False
        self._map_open = False
        self._camp_open = False
        # 局内成长
        self._elite_tip_shown = False
        self._upgrade_count = 0
        self._upgrade_picks = 0
        self._forged_levels = [0, 0, 0, 0]
        self._rest_uses = 0
        self._forge_uses = 0
        self._items = {}
        self._item_effects = {}
        self._effect_cooldowns = {}
        self._effect_cooldown_duration = {}
        self._run_stats = {"damage": 0.0, "attack_speed": 0.0, "move_speed": 0.0,
                           "max_health": 0, "crit_chance": 0.0, "crit_damage": 0.0,
                           "dodge_cooldown": 0.0, "pickup_range": 0.0, "knockback": 0.0,
                           "element_power": 0.0, "luck": 0.0}
        # 特殊装备与材料
        self._special_materials.clear()
        self._discovered_equipment.clear()
        self._material_sources = {}
        self._duplicate_material_count = 0
        self._tracked_set = ""
        self._miniboss_material_guaranteed = False
        self._special_equipment = {name: {"assembled": False, "cooldown": 0.0}
                                   for name in self._special_specs}
        # 诅咒与统计
        self._curses.clear()
        self._damage_by_source = {}
        self._hits_by_source = {}
        self._recent_damage.clear()
        self._room_loot = {"items": [], "gold": 0, "exp": 0, "entries": []}
        self._seen_enemy_kinds = set()
        self._static_tide_timer = 4.0
        self._toast_text = ""
        self._toast_timer = 0.0
        self._pending_room_transition = False
        # 玩家
        self._player.health = self._player.max_health
        self._player.shield = 0.0
        self._player.experience = 0
        self._player.currency = 0
        self._player.invulnerability = 0.0
        self._player.dodge_cooldown = 0.0
        self._player.dodge_time = 0.0
        self._player.hurt_flash = 0.0
        self._player.knockback_velocity.update(0, 0)
        self._apply_meta_bonuses()

    # 区域 → 小首领专属外观（§14 的四个小首领）
    MINIBOSS_SPRITE_BY_AREA = {1: "boss_furnace", 2: "boss_tide", 3: "boss_hive"}

    def _pick_boss_sprite(self, room_kind) -> str:
        """按房型与区域挑首领精灵：最终首领固定裂界炉心，小首领按区域轮换。"""
        if room_kind is RoomKind.FINAL_BOSS:
            return "boss_final"
        area = int(getattr(self._route.current, "area", 1))
        index = max(1, min(3, area))
        base = self.MINIBOSS_SPRITE_BY_AREA.get(index, "boss_furnace")
        # 第四个小首领「镜界剑士」作为区域 3 的备选，避免重复感
        if index == 3 and (self._room_number % 2 == 0):
            return "boss_mirror"
        return base

    def _apply_area_theme(self) -> None:
        """按当前区域切换地砖与障碍贴图；缺图时保留默认。"""
        area = getattr(self._route.current, "area", 1)
        theme = AREA_THEME_BY_AREA.get(area)
        if theme is None:
            return
        floor, obstacle = self._themed_tiles.get(theme, (None, None))
        if floor is not None:
            self._floor_tile = floor
        if obstacle is not None:
            self._obstacle_tile = obstacle

    def _place_player_safely(self) -> None:
        """把玩家放到不与障碍物重叠的位置。

        优先房间下方：传送门刷在正中央，若出生在中央会一进功能房就被传走
        （功能房现在一进门就有传送门，允许玩家不交互直接离开）。
        """
        bounds = self._room.bounds
        candidates = [
            (bounds.centerx, bounds.bottom - 34),
            (bounds.centerx, bounds.centery),
            (bounds.centerx, bounds.top + 34),
            (bounds.left + 30, bounds.centery),
            (bounds.right - 30, bounds.centery),
            (bounds.left + 30, bounds.top + 30),
            (bounds.right - 30, bounds.top + 30),
        ]
        for x, y in candidates:
            hitbox = pygame.Rect(round(x - self._player.radius),
                                 round(y - self._player.radius),
                                 self._player.radius * 2, self._player.radius * 2)
            if not any(hitbox.colliderect(obstacle) for obstacle in self._room.obstacles):
                self._player.x = float(x)
                self._player.y = float(y)
                return
        # 兜底：清掉障碍，保证玩家绝不会被卡住
        self._room = Room(self._room.bounds, (), self._room.exit_rect)
        self._player.x = float(bounds.centerx)
        self._player.y = float(bounds.centery)

    def _install_weapon(self, index: int, weapon_id: str) -> None:
        """把一件具体武器装进第 index 个槽位，并同步标签与元素。

        槽位里原有的武器会退回「待安装武器」列表，不会丢失
        （策划案 §6：被替换武器回到收藏，不丢失）。
        """
        definition = self._weapon_defs.get(weapon_id)
        if definition is None:
            return
        replaced = self._slot_weapon_ids[index]
        if replaced and replaced in self._weapon_defs:
            self._bag_weapons.append(replaced)
        self._slot_weapon_ids[index] = weapon_id
        tag = str(definition.get("tag", "ranged"))
        element = str(definition.get("element", "none"))
        self._weapon_tags[index] = tag
        self._weapon_elements[index] = element
        weapon = self._slot_weapons[index]
        weapon.tag = tag
        weapon.element = element
        weapon.bullet = str(definition.get("bullet", DEFAULT_BULLET))

    # ---- 武器选槽位 ----

    def _offer_weapon(self, weapon_id: str) -> None:
        """获得一把武器：只放进背包的待安装列表，不弹任何 HUD。

        玩家按 I 打开背包，在背包里自己选择装到哪个槽位（用户口径）。
        """
        if weapon_id not in self._weapon_defs:
            return
        # 不再按 id 去重：以前重复拿到同名武器会被并成 1 件，
        # 装掉那一件之后「另一把」就直接消失了（玩家反馈「整堆一起消失」）。
        self._bag_weapons.append(weapon_id)
        self._record_loot("weapon", weapon_id)

    def _unequip_weapon(self, index: int) -> bool:
        """卸下第 index 个槽位的武器：放回待安装列表，槽位变空。

        玩家反馈「已安装的武器只能替换，不能直接卸下来」——以前只能靠装另一把
        把它顶出来，想空出槽位做不到。
        """
        if not 0 <= index < 4:
            return False
        weapon_id = self._slot_weapon_ids[index]
        if not weapon_id:
            return False
        self._bag_weapons.append(weapon_id)          # 允许重复：卸下的与包里同名的并存
        self._slot_weapon_ids[index] = ""
        self._weapon_tags[index] = "ranged"
        self._weapon_elements[index] = "none"
        weapon = self._slot_weapons[index]
        weapon.tag = "ranged"
        weapon.element = "none"
        weapon.bullet = DEFAULT_BULLET
        self._forged_levels[index] = 0
        name = str(self._weapon_defs.get(weapon_id, {}).get("name", weapon_id))
        self._push_toast(f"已卸下 {name}（回到待安装）", 1.8)
        return True

    def _choose_weapon_slot(self, index: int) -> None:
        """玩家选择把待装武器放进哪个槽位。"""
        if not self._pending_weapon or not 0 <= index < 4:
            return
        weapon_id = self._pending_weapon
        self._pending_weapon = ""
        self._weapon_menu = False
        self._install_weapon(index, weapon_id)
        name = str(self._weapon_defs.get(weapon_id, {}).get("name", weapon_id))
        self._room_panel_title = "安装武器"
        self._room_panel_lines = [f"{name} 已装入槽{index + 1}"]
        self._room_panel_pending = True


    # ---- 开发者选项（F9）----

    def _run_dev_action(self, action: str) -> None:
        """执行一条开发者指令。所有改动只影响当前运行态。"""
        dev = self._dev
        if action == "toggle_god":
            dev.god_mode = not dev.god_mode
        elif action == "toggle_one_hit":
            dev.one_hit = not dev.one_hit
        elif action == "max_forge":
            self._forged_levels = [5, 5, 5, 5]
        elif action == "heal_full":
            self._player.health = self._player.max_health
            self._player.shield = 20.0
        elif action == "epic_item":
            gift = self._roll_item_of_rarity("epic")
            if gift:
                self._apply_item(gift)
        elif action == "all_curses":
            for curse_id in CURSE_IDS:
                if curse_id not in self._curses:
                    self._apply_curse(curse_id)
        elif action == "clear_curses":
            self._curses.clear()
            self._player.max_health = max(1.0, 100.0 + self._meta_base.get("max_health", 0.0))
        elif action == "level_once":
            self._queued_level_ups += 1
            audio.play("level_up")
            self._upgrade_count += 1
            self._show_next_upgrade()
        elif action == "respawn_wave":
            self._enemies_to_spawn = max(self._enemies_to_spawn, 8)
            self._spawn_timer = 0.0
        elif action == "goto_boss":
            self._room_cleared = True
            self._enemies.clear()
            self._enemies_to_spawn = 0
            self._room_panel_pending = False
            target = next((index for index, node in enumerate(self._route.nodes)
                           if node.kind in (RoomKind.MINIBOSS, RoomKind.FINAL_BOSS)
                           and index >= self._route.index), None)
            if target is not None:
                self._route.index = target
                self._prepare_current_route_room()
        elif action == "open_shop":
            self._open_shop(is_rest_shop=False)
        elif action == "open_forge":
            self._open_forge_menu()
        elif action == "open_reward":
            self._roll_reward_options(4)
            self._reward_pending = True
            self._room_panel_pending = True
        elif action == "add_gold":
            self._player.currency += 500
        elif action == "all_materials":
            for spec in self._special_specs.values():
                for material in spec.materials:
                    self._special_materials.add(material)
                    self._note_material_discovery(material)
        elif action == "random_items":
            for _ in range(10):
                self._apply_item(self._roll_item_id())
        elif action == "force_level":
            for _ in range(3):
                self._queued_level_ups += 1
                self._upgrade_count += 1
            audio.play("level_up")
        elif action == "clear_enemies":
            self._enemies.clear()
            self._enemies_to_spawn = 0
        elif action == "force_clear":
            self._enemies.clear()
            self._enemies_to_spawn = 0
            self._room_cleared = True
        elif action == "next_room":
            self._room_cleared = True
            self._enemies.clear()
            self._enemies_to_spawn = 0
            self._room_panel_pending = False
            self._enter_next_room()
        elif action == "all_weapons":
            # 调试：33 把武器全部进背包（按设计武器只能从背包安装到槽位）
            added = 0
            for weapon_id in sorted(self._weapon_defs):
                if weapon_id not in self._bag_weapons:
                    self._bag_weapons.append(weapon_id)
                    added += 1
            # 同时解锁，避免后续掉落/商店又回到旧解锁集
            self._unlocked_weapons.update(self._weapon_defs)
            self._push_toast(f"已放入全部武器 {added} 把（按 I 开背包安装）", 2.4)
        elif action == "fill_best_weapons":
            """调试：四个槽位各装一把面板伤害最高的武器，方便直接开测。

            优先覆盖近战/远程/法术三个流派；召唤类武器已移出武器池，
            剩下空槽用全体伤害最高的补齐（不留空槽）。
            """
            def best_of(flow: str | None) -> str:
                pool = [weapon_id for weapon_id, definition in self._weapon_defs.items()
                        if flow is None or str(definition.get("tag")) == flow]
                if not pool:
                    return ""
                return max(pool, key=lambda weapon_id: float(
                    self._weapon_defs[weapon_id].get("damage_scale", 1.0)))

            used: set[str] = set()
            for slot, flow in enumerate(("melee", "ranged", "spell")):
                pick = best_of(flow)
                if pick:
                    self._install_weapon(slot, pick)
                    used.add(pick)
            filler_pool = sorted(self._weapon_defs,
                                 key=lambda weapon_id: -float(
                                     self._weapon_defs[weapon_id].get("damage_scale", 1.0)))
            for slot in range(4):
                if self._slot_weapon_ids[slot]:
                    continue
                pick = next((weapon_id for weapon_id in filler_pool
                             if weapon_id not in used), "")
                if pick:
                    self._install_weapon(slot, pick)
                    used.add(pick)
            for weapon_id in used:
                if weapon_id in self._bag_weapons:
                    self._bag_weapons.remove(weapon_id)
            self._unlocked_weapons.update(self._weapon_defs)
            self._push_toast("四槽已装满（各流派最强各一把）", 2.4)
        elif action.startswith("flow_"):
            tag = action.split("_", 1)[1]
            for index in range(4):
                self._weapon_tags[index] = tag
                self._slot_weapons[index].tag = tag
        elif action == "toggle_debug":
            dev.show_debug = not dev.show_debug
        elif action == "close":
            dev.open = False
            audio.play("ui_confirm")

    # ---- 背包几何：绘制与鼠标命中共用同一套坐标（§11.3 线框） ----
    BAG_WINDOW = (24, 18, 432, 234)      # 中心窗口
    BAG_TABS = (26, 34, 64, 180)         # 左侧页签栏
    BAG_GRID = (96, 78, 236, 140)        # 网格区
    BAG_DETAIL = (338, 34, 110, 184)     # 右侧详情栏
    BAG_FOOTER = (26, 222, 428, 28)      # 底栏提示
    BAG_SLOTS_Y = 34                     # 武器槽行
    BAG_SLOT_W = 56
    BAG_SLOT_H = 36
    BAG_SLOT_GAP = 4
    BAG_GRID_X = 98
    BAG_GRID_Y = 80
    BAG_CELL = 24
    BAG_CELL_GAP = 2
    BAG_COLS = 8
    BAG_PENDING_Y = 116
    BAG_ITEMS_PER_PAGE = 40     # 8 列 x 5 行
    BAG_WEAPONS_PER_PAGE = 8    # 待安装武器每页 8 张（4 列 x 2 行）

    def _bag_tab_rect(self, index: int) -> pygame.Rect:
        """左侧页签第 index 个的矩形（每格 18 高）。"""
        x, y, w, _h = self.BAG_TABS
        return pygame.Rect(x + 2, y + 2 + index * 19, w - 4, 18)

    def _bag_grid_rect(self, index: int) -> pygame.Rect:
        """道具网格第 index 格的矩形（8 列 x 5 行）。"""
        col = index % self.BAG_COLS
        row = index // self.BAG_COLS
        step = self.BAG_CELL + self.BAG_CELL_GAP
        return pygame.Rect(self.BAG_GRID_X + col * step,
                           self.BAG_GRID_Y + row * step,
                           self.BAG_CELL, self.BAG_CELL)

    def _bag_pending_rect(self, index: int) -> pygame.Rect:
        """待安装武器第 index 张卡的矩形（4 列 x 2 行，卡片 56x42）。"""
        col = index % 4
        row = index // 4
        return pygame.Rect(self.BAG_GRID[0] + 2 + col * 58,
                           self.BAG_PENDING_Y + row * 44, 56, 42)

    def _draw_bag(self, surface: pygame.Surface) -> None:
        """§11.3 背包：中心窗口 + 左侧页签 + 网格区 + 右侧详情。

        布局按线框：窗口 432×234 居中，页签栏宽 64，
        四个武器槽常驻（拖拽目标要一直可用），下面是页签内容区。
        """
        width, _height = surface.get_size()
        surface.fill(HUD_LAYOUT.PANEL)
        wx, wy, ww, wh = self.BAG_WINDOW
        pygame.draw.rect(surface, HUD_LAYOUT.CARD, (wx, wy, ww, wh))
        pygame.draw.rect(surface, HUD_LAYOUT.LINE, (wx, wy, ww, wh), 1)
        pygame.draw.rect(surface, HUD_LAYOUT.PANEL, (wx + 1, wy + 1, ww - 2, 14))
        self._blit_text(surface, "背包", (wx + ww // 2, wy + 1), center=True,
                        max_width=ww - 40, color_override=HUD_LAYOUT.GOLD)

        self._draw_bag_tabs(surface)
        self._draw_bag_weapon_slots(surface)
        self._draw_bag_grid(surface)
        self._draw_bag_detail(surface)
        self._draw_bag_footer(surface)
        self._draw_bag_drag(surface)

    def _draw_bag_tabs(self, surface: pygame.Surface) -> None:
        """左侧页签栏：武器 / 道具 / 材料 / 属性。"""
        x, y, w, h = self.BAG_TABS
        pygame.draw.line(surface, HUD_LAYOUT.LINE, (x + w, y), (x + w, y + h), 1)
        for index, label in enumerate(BAG_TAB_NAMES):
            rect = self._bag_tab_rect(index)
            focused = index == self._bag_tab
            pygame.draw.rect(surface, HUD_LAYOUT.CARD if not focused else HUD_LAYOUT.PANEL,
                             rect)
            frame = HUD_LAYOUT.CYAN if focused else HUD_LAYOUT.LINE
            pygame.draw.rect(surface, frame, rect, 2 if focused else 1)
            self._blit_text_in_box(surface, label, rect,
                                   color_override=HUD_LAYOUT.CYAN if focused else HUD_LAYOUT.TEXT)

    def _draw_bag_weapon_slots(self, surface: pygame.Surface) -> None:
        """四个武器槽常驻：任何页签下都能把武器拖进来。"""
        for index in range(4):
            rect = self._bag_weapon_slot_rect(index)
            focused = index == self._selected_slot
            pygame.draw.rect(surface, HUD_LAYOUT.CARD, rect)
            pygame.draw.rect(surface, HUD_LAYOUT.GOLD if focused else HUD_LAYOUT.LINE,
                             rect, 2 if focused else 1)
            weapon_id = self._slot_weapon_ids[index]
            if weapon_id and weapon_id in self._weapon_defs:
                definition = self._weapon_defs[weapon_id]
                icon = self._weapon_icon(weapon_id)
                if icon is not None:
                    surface.blit(self._scale_sprite(icon, 16), (rect.x + 2, rect.y + 2))
                # 小字号 16px 高：名字单独占一行，否则槽宽只放得下 2 个字
                # 56px 槽宽只放得下 4 个汉字，等级放到右侧详情栏里
                self._blit_text_in_box(surface, str(definition.get("name", weapon_id)),
                                       pygame.Rect(rect.x + 1, rect.y + 18,
                                                   rect.width - 2, 17),
                                       color_override=HUD_LAYOUT.TEXT)
            else:
                self._blit_text_in_box(surface, f"{index + 1} 空槽", rect,
                                       color_override=HUD_LAYOUT.DIM)

    def _draw_bag_grid(self, surface: pygame.Surface) -> None:
        """网格区：按页签画不同内容。"""
        gx, gy, gw, gh = self.BAG_GRID
        pygame.draw.rect(surface, HUD_LAYOUT.PANEL, (gx, gy, gw, gh))
        pygame.draw.rect(surface, HUD_LAYOUT.LINE, (gx, gy, gw, gh), 1)
        if self._bag_tab == 0:
            self._draw_bag_weapons_page(surface)
        elif self._bag_tab == 1:
            self._draw_bag_items_page(surface)
        elif self._bag_tab == 2:
            self._draw_bag_materials_page(surface)
        else:
            self._draw_bag_stats_page(surface)

    def _bag_weapon_page_count(self) -> int:
        """待安装武器共几页（至少 1 页）。"""
        per_page = self.BAG_WEAPONS_PER_PAGE
        return max(1, (len(self._bag_weapons) + per_page - 1) // per_page)

    def _bag_weapon_page_start(self) -> int:
        """当前页第一条武器在 _bag_weapons 里的绝对下标。"""
        return self._bag_weapon_page * self.BAG_WEAPONS_PER_PAGE

    def _flip_bag_page(self, step: int) -> bool:
        """翻当前页签的页；返回是否真的翻了页（页数 > 1 时才算）。"""
        if self._bag_tab == 0:
            pages = self._bag_weapon_page_count()
            if pages <= 1:
                return False
            self._bag_weapon_page = (self._bag_weapon_page + step) % pages
            start = self._bag_weapon_page_start()
            self._bag_weapon_cursor = min(start, max(0, len(self._bag_weapons) - 1))
            return True
        if self._bag_tab == 1:
            pages = max(1, (len(self._items) + self.BAG_ITEMS_PER_PAGE - 1)
                        // self.BAG_ITEMS_PER_PAGE)
            if pages <= 1:
                return False
            self._bag_item_page = (self._bag_item_page + step) % pages
            self._bag_cursor = 0
            return True
        return False

    def _draw_bag_weapons_page(self, surface: pygame.Surface) -> None:
        """武器页：待安装武器（可拖到上方武器槽）。"""
        gx, gy, gw, _gh = self.BAG_GRID
        per_page = self.BAG_WEAPONS_PER_PAGE
        if not self._bag_weapons:
            self._blit_text(surface, "没有待安装的武器", (gx + 8, gy + 6), small=True,
                            max_width=gw - 16, color_override=HUD_LAYOUT.DIM)
            return
        total_pages = self._bag_weapon_page_count()
        self._bag_weapon_page %= total_pages
        self._blit_text(surface, f"待安装 {len(self._bag_weapons)} 件",
                        (gx + 4, gy + 1), small=True, max_width=gw - 92,
                        color_override=HUD_LAYOUT.CYAN)
        self._draw_page_arrows(surface, total_pages, self._bag_weapon_page)
        start = self._bag_weapon_page_start()
        tag_names = {"melee": "近战", "ranged": "远程", "spell": "法术"}
        for index, weapon_id in enumerate(self._bag_weapons[start:start + per_page]):
            rect = self._bag_pending_rect(index)
            # 焦点用绝对下标比较：翻页后高亮仍然落在正确的那一张卡上
            focused = start + index == self._bag_weapon_cursor
            pygame.draw.rect(surface, HUD_LAYOUT.CARD, rect)
            rarity_color = self._weapon_color(weapon_id)
            pygame.draw.rect(surface, HUD_LAYOUT.GOLD if focused else rarity_color,
                             rect, 2 if focused else 1)
            # 小字体墨迹高约 16px：图标 16 + 名称 16 就要 32px，
            # 所以「图标 + 类型标签」并排一行、名称独占一行，标签不再压到底框外。
            icon = self._weapon_icon(weapon_id)
            if icon is not None:
                surface.blit(self._scale_sprite(icon, 16), (rect.x + 3, rect.y + 3))
            profile = self._weapon_defs.get(weapon_id, {})
            same_count = self._bag_weapons.count(weapon_id)
            if same_count > 1:
                # 同名武器在待安装里按件数叠着：右上角标 xN，装一件只减一件
                self._blit_text(surface, f"x{same_count}", (rect.right - 16, rect.y + 2),
                                small=True, max_width=16, color_override=HUD_LAYOUT.GOLD)
            self._blit_text_in_box(surface, tag_names.get(str(profile.get("tag")), ""),
                                   pygame.Rect(rect.x + 21, rect.y + 3,
                                               rect.width - 24, 16),
                                   color_override=HUD_LAYOUT.DIM)
            self._blit_text_in_box(surface, str(profile.get("name", weapon_id)),
                                   pygame.Rect(rect.x + 1, rect.y + 20,
                                               rect.width - 2, 18),
                                   color_override=rarity_color)

    def _draw_bag_items_page(self, surface: pygame.Surface) -> None:
        """道具页：8 列 × 5 行，每格 24×24，图标 16×16。"""
        all_item_ids = sorted(self._items)
        per_page = self.BAG_ITEMS_PER_PAGE
        total_pages = max(1, (len(all_item_ids) + per_page - 1) // per_page)
        self._bag_item_page %= total_pages
        start = self._bag_item_page * per_page
        page_items = all_item_ids[start:start + per_page]
        for index in range(per_page):
            rect = self._bag_grid_rect(index)
            focused = index == self._bag_cursor % per_page
            pygame.draw.rect(surface, HUD_LAYOUT.CARD, rect)
            pygame.draw.rect(surface, HUD_LAYOUT.GOLD if focused else HUD_LAYOUT.LINE,
                             rect, 2 if focused else 1)
            if index >= len(page_items):
                continue
            item_id = page_items[index]
            rarity_color = self._item_color(item_id)
            # 格子边框直接就是稀有度色（焦点仍是炉金，靠粗细区分），
            # 这样扫一眼整页就知道哪件是史诗/传说。
            if not focused:
                pygame.draw.rect(surface, rarity_color, rect, 1)
            icon = self._item_icon(item_id)
            if icon is not None:
                surface.blit(self._scale_sprite(icon, 16), (rect.x + 4, rect.y + 4))
            count = int(self._items.get(item_id, 1))
            if count > 1:
                self._blit_text(surface, str(count), (rect.right - 10, rect.bottom - 15),
                                small=True, max_width=9, color_override=HUD_LAYOUT.GOLD)
        self._draw_page_arrows(surface, total_pages, self._bag_item_page)

    def _bag_page_arrow_rects(self) -> tuple[pygame.Rect, pygame.Rect]:
        """翻页箭头矩形：绘制与点击必须共用这一份（以前两处各写一套，边缘点不中）。"""
        gx, gy, gw, _gh = self.BAG_GRID
        return (pygame.Rect(gx + gw - 40, gy + 1, 16, 14),
                pygame.Rect(gx + gw - 22, gy + 1, 16, 14))

    def _draw_page_arrows(self, surface: pygame.Surface, total: int, page: int) -> None:
        """网格区右上角的 ◀ ▶ 翻页按钮（页数 > 1 时才画）。"""
        if total <= 1:
            return
        prev_rect, next_rect = self._bag_page_arrow_rects()
        for rect, is_prev in ((prev_rect, True), (next_rect, False)):
            pygame.draw.rect(surface, HUD_LAYOUT.PANEL, rect)
            pygame.draw.rect(surface, HUD_LAYOUT.CYAN, rect, 1)
            if is_prev:
                pts = [(rect.centerx + 3, rect.y + 3), (rect.centerx - 3, rect.centery),
                       (rect.centerx + 3, rect.bottom - 3)]
            else:
                pts = [(rect.centerx - 3, rect.y + 3), (rect.centerx + 3, rect.centery),
                       (rect.centerx - 3, rect.bottom - 3)]
            pygame.draw.polygon(surface, HUD_LAYOUT.CYAN, pts)
        self._blit_text_in_box(surface, f"{page + 1}/{total}",
                               pygame.Rect(prev_rect.x - 30, prev_rect.y, 28, prev_rect.height),
                               color_override=HUD_LAYOUT.CYAN)

    def _material_state(self, material: str) -> str:
        """材料状态：owned 已持有 / used 已用于组装 / missing 未获得。"""
        if material in self._special_materials:
            return "owned"
        for name, spec in self._special_specs.items():
            if (material in spec.materials
                    and bool(self._special_equipment[name]["assembled"])):
                return "used"      # 组装时被消耗，但神器已经激活
        return "missing"

    def _draw_bag_materials_page(self, surface: pygame.Surface) -> None:
        """材料页：9 件材料图标 + 三件神器的集齐进度。"""
        gx, gy, gw, _gh = self.BAG_GRID
        state_text = {"owned": ("已持有", HUD_LAYOUT.CYAN),
                      "used": ("已消耗", HUD_LAYOUT.GOLD),
                      "missing": ("未持有", HUD_LAYOUT.DIM)}
        for index, material in enumerate(self._special_material_names):
            col = index % 3
            row = index // 3
            cx = gx + 5 + col * 74
            cy = gy + 3 + row * 17
            state = self._material_state(material)
            label, color = state_text[state]
            surface.blit(material_icon(material, dim=(state == "missing")), (cx, cy))
            self._blit_text_in_box(surface, label, pygame.Rect(cx + 17, cy, 54, 16),
                                   color_override=color)
        base_y = gy + 56
        for name, spec in self._special_specs.items():
            owned = sum(1 for material in spec.materials
                        if material in self._special_materials)
            surface.blit(special_icon(name, owned=owned,
                                      dim=name not in self._discovered_equipment),
                         (gx + 4, base_y))
            assembled = bool(self._special_equipment[name]["assembled"])
            if assembled:
                # 组装会消耗材料：这里必须按 3/3 显示，否则玩家会误以为没集齐
                owned = 3
                text = f"{name}  3/3 已组装"
            else:
                text = f"{name}  {owned}/3"
            self._blit_text(surface, text, (gx + 23, base_y), small=True,
                            max_width=gw - 28,
                            color_override=HUD_LAYOUT.GOLD if assembled else HUD_LAYOUT.TEXT)
            base_y += 17

    def _draw_bag_stats_page(self, surface: pygame.Surface) -> None:
        """属性页：本局全部数值 + 随身诅咒图标。"""
        gx, gy, gw, _gh = self.BAG_GRID
        lines = [
            f"伤害 +{self._run_stats['damage']:.0%}",
            f"攻速 +{self._run_stats['attack_speed']:.0%}",
            f"暴击 {self._run_stats['crit_chance']:.0%}",
            f"移速 +{self._run_stats['move_speed']:.0%}",
            f"幸运 +{self._run_stats['luck']:.0%}",
            f"生命 {self._player.health:.0f}/{self._player.max_health:.0f}",
            f"金币 {self._player.currency}   等级 LV{self._upgrade_count}",
        ]
        for index, line in enumerate(lines):
            self._blit_text(surface, line, (gx + 4, gy + 1 + index * 13), small=True,
                            max_width=gw - 8, color_override=HUD_LAYOUT.TEXT)
        if self._curses:
            top = gy + 1 + len(lines) * 13 + 2
            self._blit_text(surface, "随身诅咒", (gx + 4, top), small=True,
                            max_width=gw - 8, color_override=HUD_LAYOUT.MAGENTA)
            for index, curse_id in enumerate(sorted(self._curses)[:8]):
                surface.blit(curse_icon(curse_id), (gx + 4 + index * 17, top + 15))

    def _draw_bag_detail(self, surface: pygame.Surface) -> None:
        """右侧详情栏：名称 / 稀有度 / 完整效果。"""
        dx, dy, dw, dh = self.BAG_DETAIL
        pygame.draw.rect(surface, HUD_LAYOUT.PANEL, (dx, dy, dw, dh))
        pygame.draw.rect(surface, HUD_LAYOUT.LINE, (dx, dy, dw, dh), 1)
        rarity_names = {"common": "普通", "uncommon": "罕见", "rare": "稀有",
                        "epic": "史诗", "legendary": "传说"}
        cursor = dy + 2
        if self._bag_tab == 1:
            all_item_ids = sorted(self._items)
            if not all_item_ids:
                self._blit_text(surface, "还没有道具", (dx + 4, cursor), small=True,
                                max_width=dw - 8, color_override=HUD_LAYOUT.DIM)
                return
            item_id = all_item_ids[self._bag_cursor % len(all_item_ids)]
            definition = self._item_defs.get(item_id, {})
            rarity = str(definition.get("rarity", "common"))
            rarity_color = self._rarity_color(rarity)
            # 名称与稀有度都用稀有度色：玩家要求「按物品本身的稀有度赋予颜色，包括文本」
            self._blit_text(surface, str(definition.get("name", item_id)), (dx + 4, cursor),
                            small=True, max_width=dw - 8, color_override=rarity_color)
            cursor += 15
            self._blit_text(surface, rarity_names.get(rarity, rarity), (dx + 4, cursor),
                            small=True, max_width=dw - 8, color_override=rarity_color)
            cursor += 15
            for line in self._item_effect_text(item_id)[:7]:
                self._blit_text(surface, line, (dx + 4, cursor), small=True,
                                max_width=dw - 8, color_override=HUD_LAYOUT.TEXT)
                cursor += 15
        elif self._bag_tab == 0:
            # 待安装列表里有东西时，详情跟着焦点卡走（否则玩家看不到后续武器的信息）
            pending = self._bag_weapons
            if pending:
                # 焦点是绝对下标：只夹到合法范围，不再按页内位置取模
                weapon_id = pending[max(0, min(self._bag_weapon_cursor, len(pending) - 1))]
                source = f"待安装 {self._bag_weapon_cursor + 1}/{len(pending)}"
            else:
                weapon_id = self._slot_weapon_ids[self._selected_slot]
                source = f"槽 {self._selected_slot + 1}"
            self._blit_text(surface, source, (dx + 4, cursor),
                            small=True, max_width=dw - 8, color_override=HUD_LAYOUT.CYAN)
            cursor += 15
            if not weapon_id or weapon_id not in self._weapon_defs:
                self._blit_text(surface, "空槽", (dx + 4, cursor), small=True,
                                max_width=dw - 8, color_override=HUD_LAYOUT.DIM)
                return
            profile = self._weapon_defs[weapon_id]
            tag_names = {"melee": "近战", "spell": "法术", "ranged": "远程"}
            element_names = {"none": "无", "wet": "水", "fire": "火", "ice": "冰",
                             "lightning": "雷", "poison": "毒", "metal": "金属",
                             "arcane": "奥术"}
            weapon_color = self._weapon_color(weapon_id)
            for line_index, line in enumerate((
                str(profile.get("name", weapon_id)),
                f"{RARITY_NAMES.get(self._weapon_rarity(weapon_id), '')} · "
                f"{tag_names.get(str(profile.get('tag')), '?')} "
                f"{element_names.get(str(profile.get('element')), '?')}",
                f"伤害×{float(profile.get('damage_scale', 1.0)):.2f}",
                f"射程 {float(profile.get('range', 0)):.0f}",
                f"攻速×{float(profile.get('interval_scale', 1.0)):.2f}",
                f"锻造 Lv{self._forged_levels[self._selected_slot]}",
            )):
                self._blit_text(surface, line, (dx + 4, cursor), small=True,
                                max_width=dw - 8,
                                color_override=weapon_color if line_index == 0
                                else HUD_LAYOUT.TEXT)
                cursor += 15
        elif self._bag_tab == 2:
            self._blit_text(surface, "材料", (dx + 4, cursor), small=True,
                            max_width=dw - 8, color_override=HUD_LAYOUT.GOLD)
            cursor += 15
            for line in (f"已持有 {len(self._special_materials)}/9",
                         "同套 3 件集齐",
                         "即可组装神器"):
                self._blit_text(surface, line, (dx + 4, cursor), small=True,
                                max_width=dw - 8, color_override=HUD_LAYOUT.TEXT)
                cursor += 15
        else:
            self._blit_text(surface, "本局进度", (dx + 4, cursor), small=True,
                            max_width=dw - 8, color_override=HUD_LAYOUT.GOLD)
            cursor += 15
            assembled = sum(1 for state in self._special_equipment.values()
                            if state["assembled"])
            for line in (f"诅咒 {len(self._curses)} 件",
                         f"随从 {len(self._followers)} 名",
                         f"神器 {assembled}/3"):
                self._blit_text(surface, line, (dx + 4, cursor), small=True,
                                max_width=dw - 8, color_override=HUD_LAYOUT.TEXT)
                cursor += 15

    def _draw_bag_footer(self, surface: pygame.Surface) -> None:
        fx, fy, fw, _fh = self.BAG_FOOTER
        self._blit_text(
            surface,
            f"道具 {len(self._items)}  材料 {len(self._special_materials)}  "
            f"诅咒 {len(self._curses)}  金币 {self._player.currency}",
            (fx + 4, fy - 2), small=True, max_width=fw - 8, color_override=HUD_LAYOUT.CYAN)
        # 提示里必须写明翻页键：玩家反馈「看不到其它武器」，多半只是不知道从哪翻
        if self._bag_tab == 0:
            hint = "拖到槽内装备  ENTER 装入  DEL 卸下  Z/X 翻页  ESC 退出"
        elif self._bag_tab == 1:
            hint = "Q/E 或滚轮翻页  点击图标看说明  上下切页签  ESC 退出"
        else:
            hint = "上下切页签  点击材料看状态  ESC 退出"
        self._blit_text(surface, hint, (fx + 4, fy + 11), small=True, max_width=fw - 8,
                        color_override=HUD_LAYOUT.DIM)

    def _draw_bag_drag(self, surface: pygame.Surface) -> None:
        """拖拽反馈：高亮可放置的武器槽 + 图标跟随鼠标。"""
        if self._drag_weapon < 0:
            return
        hover = self._drag_pos
        for slot in range(4):
            slot_rect = self._bag_weapon_slot_rect(slot)
            if hover is not None and slot_rect.collidepoint(hover):
                pygame.draw.rect(surface, HUD_LAYOUT.GOLD, slot_rect.inflate(4, 4), 2)
        if hover is not None and self._drag_weapon < len(self._bag_weapons):
            weapon_id = self._bag_weapons[self._drag_weapon]
            icon = self._weapon_icon(weapon_id)
            if icon is not None:
                surface.blit(self._scale_sprite(icon, 20), (hover[0] - 10, hover[1] - 10))

    def _drop_icon(self, drop) -> pygame.Surface | None:
        """按掉落类型取对应贴图：武器用武器图标，道具用道具图标。"""
        if drop.kind == "weapon":
            return self._weapon_icon(str(drop.item_id))
        if drop.kind == "item":
            return self._item_icon(str(drop.item_id))
        if drop.kind == "material":
            return material_icon(str(drop.item_id))
        return None

    def _weapon_module_position(self, index: int) -> pygame.Vector2:
        """第 index 个武器模块当前的画布位置（绘制与开火共用同一套几何）。"""
        import math

        angle = self._weapon_orbit_angle + index * (math.pi / 2)
        return pygame.Vector2(
            self._player.x + math.cos(angle) * WEAPON_ORBIT_RADIUS,
            self._player.y + math.sin(angle) * WEAPON_ORBIT_RADIUS * 0.72,
        )

    def _draw_weapon_orbit(self, surface: pygame.Surface) -> None:
        """把四个武器槽画成环绕晶核的轨道模块（策划案 §439）。

        - 已装武器：画该武器图标的缩小版，外圈一道淡色轨道弧
        - 空槽：画一枚暗色六边插槽，提示这里还能装
        - 模块跟随玩家移动，移动时转得更快
        """
        player = self._player
        if player.health <= 0:
            return                      # 死亡时不画轨道
        import math

        for index in range(4):
            module = self._weapon_module_position(index)
            px, py = round(module.x), round(module.y)
            weapon_id = self._slot_weapon_ids[index]
            if weapon_id:
                icon = self._weapon_icon(weapon_id)
                if icon is not None:
                    size = WEAPON_ORBIT_MODULE
                    scaled = self._scale_sprite(icon, size)
                    surface.blit(scaled, (px - size // 2, py - size // 2))
                # 轨道光点：标明模块沿轨道运行
                surface.set_at((px, py + WEAPON_ORBIT_MODULE // 2), HUD_LAYOUT.ALLY)
            else:
                # 空槽：暗色六边形插槽
                points = []
                for step in range(6):
                    hex_angle = step / 6 * math.tau
                    points.append((px + math.cos(hex_angle) * 5,
                                   py + math.sin(hex_angle) * 5))
                pygame.draw.polygon(surface, HUD_LAYOUT.LINE, points, 1)

    def _enemy_frame(self, enemy) -> pygame.Surface | None:
        """按当前状态选敌人动画帧（§7：idle/move/windup/attack/hurt/death）。"""
        kind = enemy.kind
        if enemy.is_boss:
            return self._enemy_sprite(enemy)
        region = self._enemy_region()
        # §16.5：蓄力 / 出手 / 收招优先用逐敌种逐招式帧
        attack = ENEMY_ATTACK_FAMILY.get(kind, "aimed")
        family_proj = FAMILY_PROJECTILE.get(attack, "bolt")
        if getattr(enemy, "attack_windup", 0.0) > 0:
            frames = enemy_state_frames(kind, "windup", family_proj, 4)
            if frames:
                index = min(len(frames) - 1,
                            int((ENEMY_WINDUP.get(kind, 0.5) - enemy.attack_windup)
                                / ENEMY_ANIM_FPS["windup"]))
                return frames[index]
        elif getattr(enemy, "attack_cooldown", 99.0) > 2.0:
            frames = enemy_state_frames(kind, "attack", family_proj, 4)
            if frames:
                return frames[int(pygame.time.get_ticks() / 90) % len(frames)]
        elif (getattr(enemy, "attack_cooldown", 0.0) > 0.0
              and getattr(enemy, "recovery_time", 0.0) > 0.0):
            frames = enemy_state_frames(kind, "recovery", family_proj, 3)
            if frames:
                index = min(len(frames) - 1,
                            int(getattr(enemy, "recovery_time", 0.0)
                                / ENEMY_ANIM_FPS["recovery"]))
                return frames[index]
        if enemy.hit_flash > 0 and (kind, "hurt") in self._enemy_frames:
            state = "hurt"
        elif getattr(enemy, "attack_windup", 0.0) > 0 and (kind, "windup") in self._enemy_frames:
            state = "windup"
        elif getattr(enemy, "attack_cooldown", 99.0) > 2.0 and (kind, "attack") in self._enemy_frames:
            state = "attack"
        elif (getattr(enemy, "attack_cooldown", 0.0) > 0.0
              and getattr(enemy, "recovery_time", 0.0) > 0.0
              and (kind, "recovery") in self._enemy_frames):
            # 收招帧（§16.1 的 7 状态）：招式放完到冷却结束前是可攻击窗口，
            # 用「姿态回落 + 亮度递减」的画面表达，不靠头顶文字。
            state = "recovery"
        elif enemy.speed > 0 and (kind, "move") in self._enemy_frames:
            state = "move"
        elif (kind, "idle") in self._enemy_frames:
            state = "idle"
        else:
            return self._enemy_sprite(enemy)
        frames = self._enemy_frames[(kind, state)]
        per_frame = ENEMY_ANIM_FPS[state]
        index = int(enemy.anim_time / per_frame) % len(frames)
        frame = frames[index]
        if frame is not None and not enemy.is_boss:
            overlay = self._enemy_region_overlay(kind, frame.get_width(), region)
            if overlay is not None:
                composed = frame.copy()
                composed.blit(overlay, overlay.get_rect(
                    midtop=(frame.get_width() // 2 - 1, 0)))
                frame = composed
        return frame

    def _with_rim(self, sprite: pygame.Surface) -> pygame.Surface:
        """给敌人贴图套一圈 1px 深色描边。

        §12 要求在真实战斗背景上检查对比度：豆包贴图里有几只本身很暗
        （重型、甲虫、骑士），直接贴在地板上会糊进背景，所以统一在绘制前
        补一圈 INK 描边 —— 只做一次并缓存。
        """
        key = id(sprite)
        cached = self._rim_cache.get(key)
        if cached is not None:
            return cached
        width, height = sprite.get_size()
        rimmed = pygame.Surface((width + 2, height + 2), pygame.SRCALPHA)
        rimmed.fill((0, 0, 0, 0))
        silhouette = pygame.mask.from_surface(sprite).to_surface(
            setcolor=HUD_LAYOUT.INK, unsetcolor=(0, 0, 0, 0))
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1),
                       (-1, -1), (1, -1), (-1, 1), (1, 1)):
            rimmed.blit(silhouette, (1 + dx, 1 + dy))
        rimmed.blit(sprite, (1, 1))
        self._rim_cache[key] = rimmed
        return rimmed

    def _enemy_region(self) -> int:
        """当前区域编号（1 锈蚀前哨 / 2 潮汐档案馆 / 3 折叠温室）。"""
        room = getattr(self, "_room", None)
        node = getattr(self, "_route", None)
        area = 1
        if node is not None and getattr(node, "current", None) is not None:
            area = int(getattr(node.current, "area", 1) or 1)
        elif room is not None:
            area = 1
        return max(1, min(3, area))

    def _enemy_region_overlay(self, kind: str, size: int, region: int) -> pygame.Surface | None:
        """取某个敌种在当前区域的叠件（缺图返回 None，不假装有变体）。"""
        key = f"{kind}@{size}@{region}"
        if key in self._region_overlay_cache:
            return self._region_overlay_cache[key]
        sprite = self._load_sprite(f"enemy_{kind}_{region}_overlay.png")
        if sprite is not None:
            # §17.1：区域零件只占主体 20–35% 面积 —— 缩到 6 成，只压在上半部分，
            # 保证「还是同一只怪」的剪影读得出来
            part = max(8, round(size * 0.62))
            if sprite.get_width() != part:
                sprite = self._scale_sprite(sprite, part)
        self._region_overlay_cache[key] = sprite
        return sprite

    def _enemy_region_hit(self, kind: str, region: int) -> pygame.Surface | None:
        """取受击碎屑素材（铁屑火星 / 水滴冰晶 / 孢子裂片）。"""
        key = f"{kind}@{region}"
        if key in self._region_hit_cache:
            return self._region_hit_cache[key]
        sprite = self._load_sprite(f"enemy_{kind}_{region}_hit.png")
        self._region_hit_cache[key] = sprite
        return sprite

    def _enemy_sprite(self, enemy) -> pygame.Surface | None:
        """取敌种贴图；首领优先用 §14 的专属剪影。"""
        key = getattr(enemy, "boss_sprite", "")
        if getattr(enemy, "is_boss", False) and key:
            if key not in self._boss_art:
                self._boss_art[key] = self._load_sprite(f"{key}.png")
            art = self._boss_art[key]
            if art is not None:
                return art
        base = self._enemy_sprites.get(enemy.kind)
        if base is None:
            return None
        target = enemy.sprite_size()
        if base.get_width() == target:
            return base
        key = f"{enemy.kind}@{target}"
        cached = self._boss_sprites.get(key)
        if cached is None:
            cached = self._scale_sprite(base, target)
            self._boss_sprites[key] = cached
        return cached

    def _weapon_icon(self, weapon_id: str) -> pygame.Surface | None:
        """武器图标（首次使用时加载并缓存）。"""
        if weapon_id in self._weapon_icons:
            return self._weapon_icons[weapon_id]
        sprite = self._load_sprite(f"weapon_{weapon_id}.png")
        if sprite is not None:
            sprite = self._scale_sprite(sprite, 16)
        self._weapon_icons[weapon_id] = sprite
        return sprite

    def _draw_dev_panel(self, surface: pygame.Surface) -> None:
        """开发者面板：两列布局（选项变多后单列会溢出屏幕）。"""
        _width, height = surface.get_size()
        actions = self._dev.ACTIONS
        rows = (len(actions) + 1) // 2
        col_w = 176
        panel_w = col_w * 2 + 12
        panel_h = min(height - 24, 38 + rows * 14)
        x = surface.get_width() - panel_w - 8
        y = 12
        plate = pygame.Surface((panel_w, panel_h), pygame.SRCALPHA)
        plate.fill((*HUD_LAYOUT.PANEL, 242))
        surface.blit(plate, (x, y))
        pygame.draw.rect(surface, HUD_LAYOUT.GOLD, (x, y, panel_w, panel_h), 1)
        self._blit_text(surface, "开发者选项 (F9)  ↑↓ 选  Enter 执行  F9 关闭",
                        (x + 6, y + 3), small=True, max_width=panel_w - 12,
                        color_override=HUD_LAYOUT.GOLD)
        status = []
        if self._dev.god_mode:
            status.append("无敌")
        if self._dev.one_hit:
            status.append("一击必杀")
        if self._dev.show_debug:
            status.append("调试信息")
        if status:
            self._blit_text(surface, " / ".join(status), (x + 6, y + 18), small=True,
                            max_width=panel_w - 12, color_override=HUD_LAYOUT.MAGENTA)
        top = y + 32
        for index, (label, _action) in enumerate(actions):
            col = index // rows
            row = index % rows
            row_y = top + row * 14
            row_x = x + 5 + col * col_w
            focused = index == self._dev.focus_index
            if focused:
                pygame.draw.rect(surface, HUD_LAYOUT.LINE,
                                 (row_x - 2, row_y - 1, col_w - 4, 14), 1)
            self._blit_text(surface, ("▶ " if focused else "  ") + label,
                            (row_x, row_y), small=True, max_width=col_w - 8,
                            color_override=(HUD_LAYOUT.TEXT if focused
                                            else HUD_LAYOUT.DIM))

    def _draw_dev_overlay(self, surface: pygame.Surface) -> None:
        """调试信息：实体数量与运行状态。"""
        lines = [
            f"敌 {len(self._enemies)} 待生成 {self._enemies_to_spawn}",
            f"弹 {len(self._projectiles)}/{len(self._enemy_projectiles)}",
            f"掉落 {len(self._drops)} 地面区 {len(self._elemental_grounds)}",
            f"房 {self._room_number} 等级 {self._upgrade_count} "
            f"排队 {self._queued_level_ups}",
        ]
        for index, line in enumerate(lines):
            self._blit_text(surface, line, (8, 40 + index * 10), small=True,
                            max_width=220, color_override=HUD_LAYOUT.CYAN)

    def _handle_events(self) -> None:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                # 刚点窗口把窗口提到前台的那一下不算交互：
                # 否则在开始界面点窗口就会直接开局（误触过）
                if pygame.time.get_ticks() < self._click_guard_until:
                    continue
                # 图形界面支持鼠标点击
                if self._handle_mouse_click(event.pos):
                    continue
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                if self._handle_mouse_release(event.pos):
                    continue
            elif event.type == pygame.VIDEORESIZE:
                self._clamp_window_size(event.size)
            elif event.type == pygame.MOUSEMOTION:
                self._handle_mouse_motion(event.pos)
            elif event.type == pygame.MOUSEWHEEL:
                # 滚轮翻页：背包的武器/道具页、商店翻页都用它
                if self._bag_open and event.y:
                    self._flip_bag_page(-1 if event.y > 0 else 1)
            elif event.type == pygame.KEYDOWN:
                # 开始界面：只处理选择与确认，其余按键一律不往下走
                if self._settings_open:
                    tab_items = SETTINGS_ITEMS[SETTINGS_TABS[self._settings_tab]]
                    if event.key == pygame.K_ESCAPE:
                        self._settings_open = False
                        self._save_progress()
                    elif event.key in (pygame.K_TAB, pygame.K_RETURN, pygame.K_KP_ENTER):
                        self._settings_tab = (self._settings_tab + 1) % len(SETTINGS_TABS)
                        self._settings_cursor = 0
                    elif event.key == pygame.K_UP and tab_items:
                        self._settings_cursor = ((self._settings_cursor - 1)
                                                 % len(tab_items))
                    elif event.key == pygame.K_DOWN and tab_items:
                        self._settings_cursor = ((self._settings_cursor + 1)
                                                 % len(tab_items))
                    elif event.key in (pygame.K_LEFT, pygame.K_RIGHT) and tab_items:
                        key = tab_items[self._settings_cursor % len(tab_items)][0]
                        self._settings_adjust(
                            key, -1 if event.key == pygame.K_LEFT else 1)
                        self._save_progress()
                    continue
                if self._codex_open and self._title_open:
                    # 开始界面打开的图鉴：关闭后回到标题，不进入战斗
                    if event.key in (pygame.K_c, pygame.K_ESCAPE):
                        self._codex_open = False
                    elif event.key in (pygame.K_UP, pygame.K_DOWN):
                        self._codex_page = (self._codex_page + (
                            1 if event.key == pygame.K_DOWN else -1)) % 3
                    continue
                if self._title_open:
                    if event.key == pygame.K_ESCAPE:
                        self.running = False
                    elif event.key in (pygame.K_UP, pygame.K_DOWN):
                        step = -1 if event.key == pygame.K_UP else 1
                        self._title_selection = (self._title_selection
                                                 + step) % len(TITLE_MENU)
                    elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                        self._confirm_title()
                    continue
                # 一局结束界面：ENTER 回开始界面，ESC 退出游戏
                if (self._run_victory or self._run_defeat) and not self._camp_open:
                    if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                        self._leave_run_result()
                    elif event.key == pygame.K_ESCAPE:
                        self.running = False
                    continue
                # 暂停中：只接受 F1 / ESC 关闭暂停，其它按键一律不生效，
                # 避免"暂停了还能换槽换元素"的错觉。
                if self.paused:
                    if event.key in (pygame.K_F1, pygame.K_ESCAPE):
                        self.paused = False
                    continue
                # 图形化锻造界面
                if self._forge_open:
                    if event.key in (pygame.K_e, pygame.K_ESCAPE):
                        self._forge_open = False
                    elif event.key in (pygame.K_LEFT, pygame.K_RIGHT):
                        step = -1 if event.key == pygame.K_LEFT else 1
                        self._forge_cursor = (self._forge_cursor + step) % 4
                    elif event.key in (pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4):
                        self._forge_choose(event.key - pygame.K_1)
                    continue
                # 图形化背包：方向键移动焦点，ESC/I 关闭
                if self._route_choice >= 0 and self._route_choice_options_cache:
                    # 「下一房选择」面板优先吃键：1/2/3 选，ESC 取消
                    if event.key in (pygame.K_1, pygame.K_2, pygame.K_3):
                        self._confirm_route_choice(event.key - pygame.K_1)
                    elif event.key == pygame.K_ESCAPE:
                        self._route_choice = -1
                        self._route_choice_options_cache = []
                    continue
                if self._bag_open:
                    if event.key in (pygame.K_ESCAPE, pygame.K_i):
                        self._bag_open = False
                    elif event.key in (pygame.K_LEFT, pygame.K_RIGHT):
                        step = -1 if event.key == pygame.K_LEFT else 1
                        self._bag_cursor = ((self._bag_cursor + step)
                                            % max(1, len(self._items)))
                    elif event.key in (pygame.K_UP, pygame.K_DOWN):
                        # §11.3：上下切页签（武器/道具/材料/属性）
                        step = -1 if event.key == pygame.K_UP else 1
                        self._bag_tab = (self._bag_tab + step) % len(BAG_TAB_NAMES)
                        self._bag_cursor = 0
                        self._bag_weapon_cursor = 0
                    elif event.key in (pygame.K_q, pygame.K_e):
                        # 翻道具页
                        self._flip_bag_page(-1 if event.key == pygame.K_q else 1)
                    elif event.key in (pygame.K_z, pygame.K_x):
                        # 翻待安装武器页
                        self._flip_bag_page(-1 if event.key == pygame.K_z else 1)
                    elif event.key in (pygame.K_PAGEUP, pygame.K_PAGEDOWN):
                        # 通用翻页键：武器页 / 道具页都吃
                        self._flip_bag_page(-1 if event.key == pygame.K_PAGEUP else 1)
                    elif event.key == pygame.K_TAB:
                        self._selected_slot = (self._selected_slot + 1) % 4
                    elif event.key in (pygame.K_w, pygame.K_s) and self._bag_weapons:
                        # 焦点走整张待安装列表，并自动翻到焦点所在页
                        step = -1 if event.key == pygame.K_w else 1
                        self._bag_weapon_cursor = (
                            (self._bag_weapon_cursor + step) % len(self._bag_weapons))
                        self._bag_weapon_page = (
                            self._bag_weapon_cursor // self.BAG_WEAPONS_PER_PAGE)
                    elif event.key in (pygame.K_DELETE, pygame.K_BACKSPACE):
                        # 卸下当前选中槽位的武器（放回待安装列表）
                        self._unequip_weapon(self._selected_slot)
                    elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and self._bag_weapons:
                        # 把当前选中的待安装武器装到当前选中槽位
                        cursor = max(0, min(self._bag_weapon_cursor,
                                            len(self._bag_weapons) - 1))
                        weapon_id = self._bag_weapons[cursor]
                        self._install_weapon(self._selected_slot, weapon_id)
                        self._bag_weapons.pop(cursor)
                        # 装完后焦点停在原位置（末尾则回退一格），页也跟着夹回合法范围
                        self._bag_weapon_cursor = min(cursor, max(0, len(self._bag_weapons) - 1))
                        self._bag_weapon_page = min(
                            self._bag_weapon_cursor // self.BAG_WEAPONS_PER_PAGE,
                            self._bag_weapon_page_count() - 1)
                        name = str(self._weapon_defs.get(weapon_id, {}).get("name", weapon_id))
                        self._push_toast(f"{name} 已装入槽{self._selected_slot + 1}", 2.0)
                    continue
                # 武器选槽位菜单
                if self._weapon_menu and self._room_panel_pending:
                    if event.key in (pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4):
                        self._choose_weapon_slot(event.key - pygame.K_1)
                    elif event.key == pygame.K_ESCAPE:
                        self._pending_weapon = ""
                        self._weapon_menu = False
                        self._close_room_panel()
                    continue
                # 开发者面板优先接管按键（仅调试用）
                if self._dev.open:
                    if event.key == pygame.K_F9:
                        self._dev.open = False
                    elif event.key == pygame.K_UP:
                        self._dev.focus_index = ((self._dev.focus_index - 1)
                                                 % self._dev.count)
                    elif event.key == pygame.K_DOWN:
                        self._dev.focus_index = ((self._dev.focus_index + 1)
                                                 % self._dev.count)
                    elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                        self._run_dev_action(
                            self._dev.ACTIONS[self._dev.focus_index][1])
                    continue
                if event.key == pygame.K_F9:
                    self._dev.open = True
                    continue
                # 模态面板优先：面板开着时 ESC 只关面板，绝不能落到「打开暂停/再开一层」
                if self._modal_panel_open():
                    if event.key == pygame.K_ESCAPE:
                        if self._shop is not None:
                            self._close_shop()
                        elif self._room_panel_pending:
                            self._close_room_panel()
                        elif self._codex_open:
                            self._codex_open = False
                        continue
                    # 面板开着时不允许用 I/C 叠开别的界面
                    if event.key in (pygame.K_i, pygame.K_c):
                        continue
                if event.key == pygame.K_ESCAPE:
                    # 未暂停时 ESC 打开暂停菜单，而不是直接退出游戏
                    self.paused = True
                elif event.key == pygame.K_F1:
                    self.paused = True
                elif event.key == pygame.K_TAB and not self._upgrade_pending:
                    self._selected_slot = (self._selected_slot + 1) % 4
                # 流派不能在战斗中直接切换：它由出战武器自动识别（策划案 §按键设置）。
                # 改武器类别只能在出战准备页进行，战斗内 F2 不再生效。
                elif event.key == pygame.K_i:
                    # 背包：战斗中只读，打开即暂停（策划案 §背包界面）
                    self._bag_open = not self._bag_open
                    self._bag_cursor = 0
                elif event.key == pygame.K_F3 and not self._upgrade_pending:
                    elements = ["none", "wet", "fire", "ice", "lightning", "poison", "metal", "arcane"]
                    current = elements.index(self._weapon_elements[self._selected_slot])
                    element = elements[(current + 1) % len(elements)]
                    self._weapon_elements[self._selected_slot] = element
                    self._slot_weapons[self._selected_slot].element = element
                elif self._upgrade_pending and event.key in (pygame.K_1, pygame.K_2, pygame.K_3):
                    self._choose_upgrade(event.key - pygame.K_1)
                elif self._reward_pending and event.key in (
                        pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4):
                    self._take_reward(event.key - pygame.K_1)
                elif (self._event is not None and not self._event.resolved
                      and event.key in (pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4)):
                    self._choose_event(event.key - pygame.K_1)
                elif event.key == pygame.K_m:
                    self._map_open = not self._map_open
                elif event.key == pygame.K_c:
                    self._codex_open = not self._codex_open
                elif event.key == pygame.K_ESCAPE and self._codex_open:
                    self._codex_open = False
                elif self._codex_open and event.key in (pygame.K_LEFT, pygame.K_RIGHT):
                    self._cycle_tracking(-1 if event.key == pygame.K_LEFT else 1)
                elif self._codex_open and event.key in (pygame.K_UP, pygame.K_DOWN):
                    self._codex_page = (self._codex_page + (1 if event.key == pygame.K_DOWN else -1)) % 3
                elif self._shop is not None and event.key in (
                        pygame.K_1, pygame.K_2, pygame.K_3,
                        pygame.K_4, pygame.K_5, pygame.K_6):
                    if self._shop_sell_mode:
                        self._shop_sell_item(event.key - pygame.K_1)
                    else:
                        self._shop_buy(event.key - pygame.K_1)
                elif self._shop is not None and event.key in (pygame.K_LEFT, pygame.K_RIGHT):
                    step = -1 if event.key == pygame.K_LEFT else 1
                    slots = len(self._shop.slots) if self._shop is not None else 1
                    self._shop_cursor = (self._shop_cursor + step) % max(1, slots)
                elif self._shop is not None and event.key == pygame.K_r:
                    self._shop_refresh()
                elif self._shop is not None and event.key == pygame.K_s:
                    self._shop_sell()
                elif event.key == pygame.K_p:
                    # 局外营地：分配永久点数（局内不可重置，这里只做开局前分配）。
                    self._camp_open = not self._camp_open
                    self._camp_message = ""
                elif self._camp_open and event.key in (pygame.K_UP, pygame.K_DOWN):
                    step = -1 if event.key == pygame.K_UP else 1
                    self._camp_cursor = (self._camp_cursor + step) % len(META_STATS)
                elif self._camp_open and event.key in (pygame.K_RIGHT, pygame.K_LEFT):
                    self._camp_adjust(1 if event.key == pygame.K_RIGHT else -1)
                elif self._camp_open and event.key == pygame.K_r:
                    self._profile.reset_allocation()
                    self._apply_meta_bonuses()
                    self._camp_message = "已重置全部分配（免费）"
                    self._save_progress()
                elif event.key == pygame.K_F4:
                    self._show_damage_stats = not self._show_damage_stats
                elif event.key == pygame.K_e and self._shop is not None:
                    self._close_shop()
                elif event.key == pygame.K_e and self._station_at_player() is not None:
                    self._use_station_at(self._station_at_player())
                elif (self._loot_panel and self._room_panel_pending
                      and event.key in (pygame.K_LEFT, pygame.K_RIGHT,
                                        pygame.K_UP, pygame.K_DOWN)):
                    # 结算面板：方向键在获得的物品之间移动（看右侧完整介绍）
                    total = len(self._loot_entries())
                    if total:
                        if event.key in (pygame.K_LEFT, pygame.K_UP):
                            self._loot_cursor = (self._loot_cursor - 1) % total
                        else:
                            self._loot_cursor = (self._loot_cursor + 1) % total
                elif (event.key in (pygame.K_e, pygame.K_ESCAPE)
                      and self._room_panel_pending):
                    # 面板收尾统一 ESC（E 仍然可用，交互习惯保留）
                    self._close_room_panel()

            elif event.type == pygame.WINDOWFOCUSLOST:
                # 失焦自动暂停，避免窗口在后台继续跑
                self.paused = True
                self._paused_by_focus = True
            elif event.type == pygame.WINDOWFOCUSGAINED:
                # 找回焦点时自动解除"因失焦产生的暂停"，玩家不用再按一次 F1
                if self._paused_by_focus:
                    self.paused = False
                    self._paused_by_focus = False
                self._click_guard_until = (pygame.time.get_ticks()
                                           + int(CLICK_FOCUS_GUARD * 1000))

    def _update(self, dt: float) -> None:
        # 只要在等玩家做选择（暂停 / 升级选卡 / 奖励四选一 / 事件 / 商店 / 小屋 / 面板），
        # 世界就必须完全冻结，否则"暂停了还能动"、"还没选就已经开打"。
        if self.paused:
            return
        if self._run_defeat or self._run_victory:
            return
        if (self._upgrade_pending or self._room_panel_pending
                or self._camp_open or self._title_open):
            return
        self._update_special_equipment(dt)
        if self._toast_timer > 0:
            self._toast_timer = max(0.0, self._toast_timer - dt)
        for effect in self._effect_cooldowns:
            self._effect_cooldowns[effect] = max(0.0, self._effect_cooldowns[effect] - dt)
        from dataclasses import replace
        move_speed = self._run_stats["move_speed"]
        move_config = replace(
            self.config,
            player_speed=self.config.player_speed * (1 + move_speed)
            * self._curse_mult("move_speed") * self._snail_slow_factor())
        previous_dodge_time = self._player.dodge_time
        self._player.update(dt, pygame.key.get_pressed(), move_config, self._room)
        if previous_dodge_time <= 0 < self._player.dodge_time:
            self._trigger_dodge_effects()
            self._on_dodge_curse_effects()
        cooldown_rate = 1.0 + abs(self._run_stats["dodge_cooldown"]) * 10.0
        self._player.dodge_cooldown = max(0.0, self._player.dodge_cooldown - dt * cooldown_rate)
        if self._player.shield > 0:
            # 空洞药剂：身体留不住护盾，护盾衰减翻倍。
            drain = 0.5 if has_hook(self._curses, "hollow_tonic") else 0.25
            self._player.shield = max(0.0, self._player.shield - dt * drain)
        # §7 中毒：无视无敌帧按秒掉血，护盾可以吸收。
        if self._portal_anim > 0:
            self._portal_anim = max(0.0, self._portal_anim - dt)
        if self._shake_cooldown > 0:
            self._shake_cooldown = max(0.0, self._shake_cooldown - dt)
        if self._shake_time > 0:
            self._shake_time = max(0.0, self._shake_time - dt)
            if self._shake_time == 0:
                self._shake_strength = 0.0
        if self._flash_time > 0:
            self._flash_time = max(0.0, self._flash_time - dt)
        if self._player_poison_time > 0:
            self._player_poison_time = max(0.0, self._player_poison_time - dt)
            tick = PLAYER_POISON_DPS * dt
            if self._player.shield > 0:
                absorbed = min(self._player.shield, tick)
                self._player.shield -= absorbed
                tick -= absorbed
            if tick > 0 and not self._dev.god_mode:
                self._player.health = max(0.0, self._player.health - tick)
                if self._player.health <= 0 and not self._run_defeat:
                    self._run_defeat = True
                    self._finish_run(victory=False)
        # 清场后走进传送门即自动传送（不需要按键，试玩反馈）
        if (self._room_cleared and not self._room_panel_pending
                and self._room.exit_rect.inflate(-6, -8).colliderect(self._player.hitbox)):
            self._enter_next_room()
            return
        if self._route.current.kind in BATTLE_KINDS:
            self._room_elapsed += dt
        self._update_spawns(dt)
        for enemy in self._enemies:
            enemy.speed = enemy.base_speed
        for banner in (item for item in self._enemies if item.kind == "banner"):
            # 提案 §15.3：旗手插旗后强化锥形范围盟友；破旗/击杀立刻失效
            if banner.rally_time <= 0:
                continue
            banner.rally_time = max(0.0, banner.rally_time - dt)
            for ally in self._enemies:
                if ally is banner:
                    continue
                offset = ally.position - banner.position
                if offset.length_squared() > 96 ** 2:
                    continue
                if banner.facing.length_squared() > 0 and offset.length_squared() > 0:
                    if banner.facing.normalize().dot(offset.normalize()) < 0.25:
                        continue          # 只强化旗面朝向的锥形
                ally.speed = ally.base_speed * 1.45
        for healer in (item for item in self._enemies
                       if item.kind in SUPPORT_HEAL_KINDS):
            healer.support_cooldown = max(0.0, healer.support_cooldown - dt)
            if healer.support_cooldown <= 0:
                wounded = [ally for ally in self._enemies if ally is not healer and ally.health < ally.max_health
                           and ally.position.distance_squared_to(healer.position) <= 72**2]
                if wounded:
                    target = min(wounded, key=lambda ally: ally.position.distance_squared_to(healer.position))
                    heal = 9.0 if healer.kind == "nun" else 6.0
                    target.health = min(target.max_health, target.health + heal)
                    if healer.kind == "nun":
                        # 维修修女额外给目标补护盾，逼玩家先打支援单位。
                        target.shield_time = max(target.shield_time, 1.5)
                    healer.support_cooldown = 2.4
        decoy_position = None
        if self._decoys:
            decoy_position = min(
                (decoy["position"] for decoy in self._decoys),
                key=lambda point: point.distance_squared_to(
                    pygame.Vector2(self._player.x, self._player.y)))
        self._ensure_nav()
        for enemy in self._enemies:
            if decoy_position is not None:
                # 诱饵吸引：把敌人临时朝诱饵方向拉（不改变玩家本体）。
                if (enemy.position.distance_squared_to(decoy_position) < 130 ** 2
                        and enemy.kind not in STATIONARY_KINDS):
                    to_decoy = decoy_position - enemy.position
                    if to_decoy.length_squared() > 4:
                        step = to_decoy.normalize() * enemy.speed * dt
                        enemy.x += step.x
                        enemy.y += step.y
            distance = enemy.position.distance_to(pygame.Vector2(self._player.x, self._player.y))
            self._apply_hunter_affix(enemy, distance)
            enemy.update(dt, self._player, self._room, self._enemy_projectiles, self._ground_strikes, self._drops)
            if enemy.phase_change_flash > 0:
                # 阶段切换过场（刚触发的那一帧）：金色冲击环 + 震屏 + 提示条
                if enemy.phase_change_flash >= PHASE_FLASH_TIME - 1e-6:
                    self._impact_pulses.append(ImpactPulse(
                        enemy.position.copy(), max_radius=48, color=HUD_LAYOUT.GOLD))
                    self._impact_pulses.append(ImpactPulse(
                        enemy.position.copy(), max_radius=30, color=HUD_LAYOUT.HP_LOW))
                    self._trigger_shake(2.0)
                    boss_name = BOSS_NAMES.get(getattr(enemy, "boss_sprite", ""), "首领")
                    stage = "一二三"[max(0, min(2, enemy.boss_phase))]
                    self._push_toast(f"{boss_name} · 进入第{stage}阶段", 2.0)
                enemy.phase_change_flash = max(0.0, enemy.phase_change_flash - dt)
            if enemy.spawn_adds:
                for add_kind, ax, ay in enemy.spawn_adds:
                    self._spawn_boss_add(enemy, add_kind, ax, ay)
                enemy.spawn_adds.clear()
            distance = enemy.position.distance_to(pygame.Vector2(self._player.x, self._player.y))
            if (enemy.kind in ("knight", "charger") and enemy.dash_active
                    and distance <= enemy.radius + self._player.radius + 4):
                enemy.strike_ready = True
            if enemy.kind == "leaper" and enemy.dash_active and distance <= enemy.radius + self._player.radius + 2:
                self._damage_player(12.0, enemy.position)
                enemy.dash_active = False
                enemy.dash_velocity.update(0, 0)
            if enemy.strike_ready:
                self._resolve_enemy_strike(enemy, distance)
            elif (self._followers
                  and min((ally.position.distance_to(enemy.position)
                           for ally in self._followers), default=999.0) < enemy.radius + 8):
                # 敌人先在近处找随从下手；随从死亡后才会继续威胁玩家。
                target_ally = min(self._followers,
                                  key=lambda ally: ally.position.distance_to(enemy.position))
                target_ally.take_damage(36.0 * dt)
            elif (self._phase_through_time <= 0
                  and enemy.kind not in STATIONARY_KINDS
                  and distance <= enemy.radius + self._player.radius + CONTACT_TOLERANCE):
                if "blazing" in enemy.affixes:
                    # 炽爆：贴身即点燃玩家（持续掉血，逼玩家拉开距离）
                    self._player_poison_time = max(self._player_poison_time, 1.4)
                if enemy.kind == "leech":
                    enemy.attack_cooldown = max(0.0, enemy.attack_cooldown - dt)
                    if enemy.attack_cooldown == 0:
                        self._damage_player(7.0, enemy.position)
                        enemy.health = min(enemy.max_health, enemy.health + 4.0)
                        enemy.attack_cooldown = 1.8
                elif enemy.kind == "parasite":
                    # §7 空壳寄生体：伤害很低，但每次吸附都吸走经验。
                    enemy.attack_cooldown = max(0.0, enemy.attack_cooldown - dt)
                    if enemy.attack_cooldown == 0:
                        self._damage_player(3.0, enemy.position)
                        stolen = min(self._player.experience, PARASITE_XP_DRAIN)
                        self._player.experience -= stolen
                        enemy.attack_cooldown = 1.2
                elif enemy.kind == "mantis":
                    # §7 毒针螳螂：刺击附带剧毒（持续掉血，逼迫玩家拉开距离）。
                    enemy.attack_cooldown = max(0.0, enemy.attack_cooldown - dt)
                    if enemy.attack_cooldown <= 0:
                        self._damage_player(9.0, enemy.position)
                        self._player_poison_time = PLAYER_POISON_TIME
                        enemy.attack_cooldown = 1.6
                elif enemy.kind == "hedgehog":
                    # §7 玻璃刺猬：贴身的尖晶扎人，接触伤害更高。
                    enemy.attack_cooldown = max(0.0, enemy.attack_cooldown - dt)
                    if enemy.attack_cooldown <= 0:
                        self._damage_player(9.0, enemy.position)
                        enemy.attack_cooldown = 0.9
                else:
                    # 普通贴身伤害：7（早期系数 0.45 下每下约 1.8 血，
                    # 试玩反馈前期怪打人没感觉，所以从 6 提到 7）
                    self._damage_player(7.0, enemy.position)
        claimed_targets: set[int] = set()
        if has_hook(self._curses, "cyclops_fire"):
            self._refresh_focus_target()
            # 把「集火目标以外的所有敌人」标记为已占用，四把武器就都会打同一个目标
            claimed_targets = {id(enemy) for enemy in self._live_enemies()
                               if enemy is not self._focus_target}
        else:
            self._focus_target = None
        self._refresh_spell_specialisation()
        # 过热弹仓满格：下一次射击换成高穿透弹并清空热量（标记给 AutoWeapon 读）
        overheated = (float(self._item_effects.get("overheat_mag", 0)) > 0
                      and self._overheat >= OVERHEAT_HITS)
        if overheated:
            # 只在「这一帧真的要开火」时才清热量：否则满格永远打不出去
            firing = any(weapon.cooldown <= 0 for weapon in self._slot_weapons)
            if firing:
                for weapon in self._slot_weapons:
                    weapon.pierce = max(weapon.pierce, OVERHEAT_PIERCE)
                    weapon.overheat_shot = True
                self._overheat = 0.0
        for index, weapon in enumerate(self._slot_weapons):
            profile = self._slot_weapon_def(index)
            # 每帧从武器定义同步弹体外观：换装/读档/开发者改 tag 都不会留下旧弹体
            weapon.bullet = str(profile.get("bullet", DEFAULT_BULLET))
            # 锻造模板（提案 §10.1）：Lv1→5 的累计伤害倍率
            # 12% / +10% / +10% / +13% ⇒ 满级约 +52%，落在提案要求的 +50–55%
            forge_multiplier = FORGE_DAMAGE_MULTIPLIER[
                min(self._forged_levels[index], len(FORGE_DAMAGE_MULTIPLIER) - 1)]
            if has_hook(self._curses, "rusted_oath"):
                # 锈蚀誓言：每级额外 +5%（诅咒代价是锻造成本 ×1.5）
                forge_multiplier *= 1.0 + RUSTED_FORGED_BONUS * self._forged_levels[index]
            # 属性软上限（提案 §10.3）：超出软上限的部分只按 50% 生效
            damage_stat = _soft_cap(self._run_stats["damage"], SOFT_CAP_DAMAGE)
            element_stat = _soft_cap(self._run_stats["element_power"], SOFT_CAP_DAMAGE)
            weapon.damage = (12.0 * (1 + damage_stat + element_stat)
                             * (1.0 + self._damage_bonus_for(weapon.tag))
                             * forge_multiplier
                             * (1.0 + HUNGRY_DAMAGE_PER_STACK * self._hungry_stacks)
                             * float(profile.get("damage_scale", 1.0))
                             * self._curse_mult("damage")
                             * (self._curse_mult("lightning_damage")
                                if self._weapon_elements[index] == "lightning" else 1.0))
            attack_speed = _soft_cap(self._run_stats["attack_speed"], SOFT_CAP_ATTACK_SPEED)
            attack_speed = min(MAX_ATTACK_SPEED_BONUS,
                               attack_speed * self._curse_mult("attack_speed"))
            weapon.interval = (BASE_ATTACK_INTERVAL / (1 + attack_speed)
                               / float(profile.get("interval_scale", 1.0)))
            weapon.range = float(profile.get("range", weapon.range))
            if weapon.tag == "melee":
                # 提案 §4：近战有效攻击距离提高 15–25%
                weapon.range *= MELEE_RANGE_BONUS
            weapon.crit_chance = min(0.60, _soft_cap(self._run_stats["crit_chance"],
                                                     SOFT_CAP_CRIT_CHANCE)
                                     * self._curse_mult("crit_chance"))
            weapon.crit_damage = self._run_stats["crit_damage"]
            weapon.knockback = self._run_stats["knockback"]
            weapon.pierce = int(self._item_effects.get("pierce", 0))
            forged = self._forged_levels[index]
            if weapon.tag == "ranged" and forged >= self.FORGE_MECHANIC_LEVEL:
                # 提案 §10.1：远程 Lv3 解锁穿透；Lv4 让穿透后的衰减更轻
                weapon.pierce += 1
            weapon.split = int(self._item_effects.get("split", 0))
            # 提案 §13.10-B 静步：完美闪避后 0.3 秒锁定闪避方向 + 下一发穿透 +1
            if self._quiet_step_time > 0 and self._item_effects.get("quiet_step", 0) > 0:
                weapon.aim_lock = pygame.Vector2(self._player.dodge_direction)
                if not self._quiet_step_consumed:
                    weapon.pierce += 1
            else:
                weapon.aim_lock = None
            # 提案 §13.10-B 寻脉：优先打「离玩家最远」的被标记目标（不加伤）
            weapon.preferred_target_id = -1
            if self._item_effects.get("far_mark", 0) > 0:
                living = self._live_enemies()
                if living:
                    player_pos = pygame.Vector2(self._player.x, self._player.y)
                    farthest = max(living, key=lambda enemy: enemy.position
                                   .distance_squared_to(player_pos))
                    weapon.preferred_target_id = id(farthest)
            # 提案 §13.8.2 星针：远程弹带「第 3 个目标插减速针」标记
            weapon.pierce_needle = (self._item_effects.get("pierce_needle", 0) > 0)
            # 提案 §13.8.2 深钻头：停火蓄势够久，这一发穿盾；蓄势期间攻速 −10%
            weapon.shield_pierce_ready = False
            if self._item_effects.get("shield_pierce", 0) > 0:
                if self._weapon_idle >= SHIELD_PIERCE_CHARGE:
                    weapon.shield_pierce_ready = True
                else:
                    weapon.interval *= (1.0 + SHIELD_PIERCE_SPEED_PENALTY)
            # 提案 §13.8.1 长管：只强化远程武器（弹速 +25%、发射间隔 +8%）
            if weapon.tag == "ranged" and self._item_effects.get("ranged_barrel", 0) > 0:
                weapon.velocity_scale = LONG_BARREL_SPEED_SCALE
                weapon.interval *= LONG_BARREL_INTERVAL_SCALE
            else:
                weapon.velocity_scale = 1.0
            # 提案 §13.8.1 弓弦：连续移动满 1 秒后，下一发远程攻击穿透 +1
            if (weapon.tag == "ranged"
                    and self._item_effects.get("movement_pierce", 0) > 0
                    and self._move_streak >= MOVEMENT_PIERCE_TIME):
                weapon.pierce += 1
            # 提案 §13.8.1 击发簧：停火超过 2 秒，下一次齐射间隔 −20%
            if (self._item_effects.get("idle_windup", 0) > 0
                    and self._weapon_idle >= IDLE_WINDUP_IDLE):
                weapon.interval *= IDLE_WINDUP_SCALE
            # 提案 §13.8.1 线圈：闪避后下一次装填 +15%
            if self._dodge_reload_ready and self._item_effects.get("dodge_reload", 0) > 0:
                weapon.interval *= DODGE_RELOAD_SCALE
            # 提案 §13.8.1 玻璃重炮：本房专精那把 +25%，其余 −10%
            if self._glass_cannon_slot >= 0:
                weapon.damage *= (GLASS_CANNON_FOCUS_BONUS
                                  if index == self._glass_cannon_slot
                                  else GLASS_CANNON_OTHER_SCALE)
            weapon.echo_pulse = self._item_effects.get("echo_pulse", 0) > 0
            weapon.homing_turn_rate = min(360.0, self._item_effects.get("homing", 0.0))
            weapon.ricochet = min(BOUNCE_MAX, int(self._item_effects.get("ricochet", 0)))
            if weapon.tag == "melee":
                # 提案 §4：近战单次可命中 2–5 敌（基础穿透 1 = 打到第 2 个）
                weapon.pierce = max(weapon.pierce, MELEE_BASE_PIERCE)
            if self._active_flow() != "混合":
                self._apply_flow_specialisation(weapon, index)
            # 空槽不攻击（没有安装武器）；被赌徒骰封锁的槽同样停火
            if (not self._slot_weapon_ids[index]
                    or self._slot_weapon_ids[index] not in self._weapon_defs
                    or index in self._locked_weapon_slots):
                weapon.last_target_ids = set()
                continue
            # 弹体从武器模块射出，而不是从玩家中心（策划案 §439 轨道模块）
            weapon.muzzle_position.update(self._weapon_module_position(index))
            weapon.muzzle_set = True
            weapon.forged_level = self._forged_levels[index]
            weapon.obstacles = list(self._room.obstacles)
            cooldown_before = weapon.cooldown
            projectiles_before = len(self._projectiles)
            weapon.update(dt, self._player, self._enemies, self._projectiles,
                          self._weapon_hit_callbacks[index], claimed=claimed_targets)
            if weapon.cooldown > cooldown_before:
                audio.play("shoot_heavy" if weapon.tag == "melee" else "shoot")
                # 蓄势类道具触发一次就重置（§13.8.1 弓弦 / 击发簧 / 线圈）
                self._move_streak = 0.0
                self._weapon_idle = 0.0
                self._dodge_reload_ready = False
                # 美术清单 §2：按武器记一次攻击特效（方向 = 本发瞄准方向）
                fx_style, fx_color, fx_scale = weapon_attack_fx(self._slot_weapon_ids[index])
                self._weapon_fx.append({
                    "position": pygame.Vector2(weapon.muzzle_position),
                    "direction": pygame.Vector2(weapon.aim_direction),
                    "style": fx_style, "color": fx_color, "scale": fx_scale,
                    "tag": weapon.tag, "age": 0.0,
                })
                if len(self._weapon_fx) > 24:
                    del self._weapon_fx[:-24]
                if self._quiet_step_time > 0:
                    self._quiet_step_consumed = True
                if weapon.tag == "spell":
                    # 提案 §13.8.2 雷瓶：每房第一次施法留水洼
                    self._spawn_spell_puddle(
                        pygame.Vector2(self._player.x, self._player.y),
                        str(getattr(weapon, "element", "none") or "none"))
            if (float(self._item_effects.get("twin_mirror", 0)) > 0
                    and self._effect_cooldowns.get("twin_mirror", 0.0) <= 0
                    and len(self._projectiles) > projectiles_before):
                # 提案 §13.8.2 双生灵魂：每次齐射只复制一枚，35% 伤害，0.8 秒一次
                self._effect_cooldowns["twin_mirror"] = TWIN_MIRROR_COOLDOWN
                source = self._projectiles[projectiles_before]
                self._projectiles.append(Projectile(
                    source.position.copy(), pygame.Vector2(source.velocity),
                    damage=source.damage * TWIN_MIRROR_RATIO, tag=source.tag,
                    radius=source.radius, pierce=source.pierce,
                    piercing=source.piercing, element=source.element,
                    bullet=source.bullet, split_shot=True))
            if weapon.pending_strikes:
                # 落雷符阵：先在目标脚下布阵（0.45s 预警），再落雷
                for point in weapon.pending_strikes:
                    self._ground_strikes.append(GroundStrike(
                        point.copy(), warning_time=0.45, radius=26,
                        damage=18.0 + 3.0 * self._upgrade_count, kind="rune"))
                weapon.pending_strikes.clear()
            claimed_targets |= weapon.last_target_ids
        self._update_projectiles(dt)
        self._update_special_casts(dt)
        self._update_meteors(dt)
        self._update_lane_sweeps(dt)
        self._update_skyfall_shells(dt)
        self._update_elemental_grounds(dt)
        self._update_corrosion_zones(dt)
        self._update_overload_fields(dt)
        self._update_player_anim(dt)
        self._update_dying_enemies(dt)
        self._update_lifesteal_window(dt)
        # 提案 §13.8.1：连续移动计时（弓弦）与停火计时（击发簧）
        player_now = pygame.Vector2(self._player.x, self._player.y)
        moved_now = player_now.distance_squared_to(self._last_player_pos) > 0.25
        if moved_now:
            self._move_streak += dt
            self._gale_charge = min(2.0, self._gale_charge + dt)
        else:
            if (self._gale_charge >= MOVEMENT_PIERCE_TIME
                    and float(self._item_effects.get("gale_push", 0)) > 0
                    and self._gale_push_ready <= 0):
                # 提案 §13.10-B 疾风靴：连续移动后停下 → 方向性推波（不造成伤害）
                self._gale_push_ready = GALE_PUSH_COOLDOWN
                direction = pygame.Vector2(self._player.dodge_direction)
                if direction.length_squared() <= 1e-6:
                    direction = pygame.Vector2(1, 0)
                direction = direction.normalize()
                for enemy in self._live_enemies():
                    if enemy.is_boss:
                        continue
                    offset = enemy.position - player_now
                    if offset.length_squared() > 70 ** 2:
                        continue
                    if offset.length_squared() <= 1e-6 or offset.normalize().dot(direction) < 0.2:
                        continue
                    enemy.x += direction.x * GALE_PUSH_FORCE
                    enemy.y += direction.y * GALE_PUSH_FORCE
                self._impact_pulses.append(ImpactPulse(player_now.copy(), max_radius=26,
                                                       color=(200, 230, 255)))
            self._move_streak = 0.0
            self._gale_charge = 0.0
        if self._gale_push_ready > 0:
            self._gale_push_ready = max(0.0, self._gale_push_ready - dt)
        self._last_player_pos = player_now
        self._weapon_idle += dt
        self._update_gambler_lock(dt)
        if self._shop_refresh_anim > 0:
            self._shop_refresh_anim = max(0.0, self._shop_refresh_anim - dt)
        if self._phase_through_time > 0:
            self._phase_through_time = max(0.0, self._phase_through_time - dt)
        if self._quiet_step_time > 0:
            self._quiet_step_time = max(0.0, self._quiet_step_time - dt)
            if self._quiet_step_time <= 0:
                self._quiet_step_consumed = True
        if self._cinder_shards_ready > 0:
            self._cinder_shards_ready = max(0.0, self._cinder_shards_ready - dt)
        if self._scout_targets:
            self._scout_targets = [enemy for enemy in self._scout_targets
                                   if enemy.health > 0]
            if len(self._scout_targets) < SCOUT_BEE_COUNT:
                known = {id(enemy) for enemy in self._scout_targets}
                for enemy in self._live_enemies():
                    if len(self._scout_targets) >= SCOUT_BEE_COUNT:
                        break
                    if id(enemy) not in known:
                        self._scout_targets.append(enemy)
        if self._weapon_fx:
            for fx in self._weapon_fx:
                fx["age"] = float(fx["age"]) + dt
            self._weapon_fx = [fx for fx in self._weapon_fx
                               if float(fx["age"]) < WEAPON_FX_TIME]
        if self._entry_cracks:
            for crack in self._entry_cracks:
                crack["age"] = float(crack["age"]) + dt
            self._entry_cracks = [crack for crack in self._entry_cracks
                                  if float(crack["age"]) < ENTRY_CRACK_TIME]
        if self._scope_magnet_time > 0:
            self._scope_magnet_time = max(0.0, self._scope_magnet_time - dt)
        if self._mirror_stand is not None:
            self._mirror_stand["charge"] = max(0.0, float(self._mirror_stand["charge"]) - dt)
            self._mirror_stand["flash"] = max(0.0, float(self._mirror_stand["flash"]) - dt)
        if self._mutable_spore is not None and float(self._mutable_spore["cover_time"]) > 0:
            self._mutable_spore["cover_time"] = max(0.0, float(self._mutable_spore["cover_time"]) - dt)
        if self._turret_mark_time > 0:
            self._turret_mark_time = max(0.0, self._turret_mark_time - dt)
            if self._turret_mark_time <= 0:
                self._turret_mark_target = None
        self._heal_on_kill_tick -= dt
        if self._heal_on_kill_tick <= 0:
            self._heal_on_kill_tick = HEAL_ON_KILL_TICK
            self._heal_on_kill_second = 0.0
            self._melee_heal_this_second = 0.0
        self._update_impact_pulses(dt)
        self._update_damage_numbers(dt)
        self._update_float_labels(dt)
        self._update_special_markers(dt)
        self._update_decoys(dt)
        self._rescue_stuck_enemies(dt)
        self._update_rescue_marks(dt)
        self._update_mines(dt)
        self._update_deploy_fx(dt)
        self._update_slow_field(dt)
        self._update_orbit_shards(dt)
        self._update_heal_spores(dt)
        self._update_followers(dt)
        self._update_new_item_effects(dt)
        self._update_rift_hazards(dt)
        self._update_terrain_hazards(dt)
        self._update_turrets(dt)
        self._update_static_tide(dt)
        self._update_enemy_projectiles(dt)
        self._apply_silent_bell_dim()
        self._update_ground_strikes(dt)
        self._update_sector_pulses(dt)
        self._update_boss_ring_shield()
        self._update_drops(dt)

    def _on_weapon_hit(
        self, weapon: AutoWeapon, enemy: Enemy, element: str, hit_damage: float, attack_kind: str
    ) -> None:
        """武器命中统一入口：先记统计，再走元素状态/反应。"""
        # 提案 §13.5 第二批：按命中触发的道具
        self._on_hit_new_items(weapon, enemy, element, hit_damage, attack_kind)
        # 过热弹仓（提案 §13.5）：连续命中积累热量，满格后下一次射击换成穿透弹
        if float(self._item_effects.get("overheat_mag", 0)) > 0:
            self._overheat = min(OVERHEAT_HITS + 1.0, self._overheat + 1.0)
        audio.play("hit")
        self._record_damage(f"武器:{weapon.tag}", hit_damage, weapon.last_critical, attack_kind)
        if attack_kind == "melee" and not enemy.is_boss:
            # 提案 §4：近战命中给 0.04 秒动作停顿；首领改吃短硬直/破甲
            enemy.hit_stun = max(enemy.hit_stun, MELEE_HIT_STOP)
        self._apply_element_hit(enemy, element, hit_damage, attack_kind)
        if weapon.last_critical:
            self._apply_crit_item_effects(enemy, hit_damage)
        if attack_kind == "melee":
            self._apply_melee_item_effects(enemy, hit_damage)
        if weapon.tag == "spell":
            # 提案 §4：法术不能只是「换了颜色的子弹」——按元素给结构性行为
            self._apply_spell_structure(weapon, enemy, element, hit_damage)
        self._apply_forge_mechanics(weapon, enemy, element, hit_damage, attack_kind)

    def _apply_spell_structure(self, weapon: "AutoWeapon", enemy: "Enemy", element: str,
                               hit_damage: float) -> None:
        """法术的元素结构性差异（与锻造等级无关，Lv3 之后再由机制放大）。

        - 火：命中点小范围爆燃（对周围溅射火焰伤害）
        - 毒：命中处留下短时毒云（ElementalGround）
        - 雷：命中后电弧跳到最近的 1 个敌人（弱化元素的连锁）
        - 冰：额外叠 1 层冰（配合减速更明显）
        - 水/金属/奥术：维持状态附着，不额外造地形
        """
        level = int(getattr(weapon, "forged_level", 0))
        scale = 1.0 + 0.15 * max(0, level - 3)
        if element == "fire":
            radius = 22.0 * scale
            self._impact_pulses.append(ImpactPulse(enemy.position.copy(),
                                                   max_radius=round(radius),
                                                   color=ELEMENT_COLORS["fire"]))
            for nearby in self._live_enemies():
                if nearby is enemy:
                    continue
                if nearby.position.distance_squared_to(enemy.position) > radius ** 2:
                    continue
                splash = hit_damage * 0.25
                nearby.take_damage(splash)
                self._record_damage("法术爆燃", splash, False, "fire")
        elif element == "poison":
            radius = (13 if level < self.FORGE_UPGRADE_LEVEL else 18)
            duration = 1.6 + 0.4 * max(0, level - 3)
            for zone in self._elemental_grounds:
                if (zone.element == "poison"
                        and zone.position.distance_squared_to(enemy.position)
                        <= (radius * 1.2) ** 2):
                    zone.time_left = max(zone.time_left, duration)
                    break
            else:
                self._elemental_grounds.append(ElementalGround(
                    enemy.position.copy(), "poison", radius=radius,
                    time_left=duration, tick_timer=0.0, intensity=hit_damage * 0.30))
        elif element == "lightning":
            targets = sorted((other for other in self._live_enemies()
                              if other is not enemy),
                             key=lambda other: other.position.distance_squared_to(enemy.position))
            chain_count = 1 if level < self.FORGE_FINALE_LEVEL else 2
            for other in targets[:chain_count]:
                if other.position.distance_squared_to(enemy.position) > 80 ** 2:
                    break
                arc_damage = hit_damage * 0.4
                other.take_damage(arc_damage)
                self._apply_element_hit(other, "lightning", arc_damage, "spell_chain")
                self._record_damage("法术电弧", arc_damage, False, "lightning")
                self._impact_pulses.append(ImpactPulse(other.position.copy(), max_radius=14,
                                                       color=ELEMENT_COLORS["lightning"]))
        elif element == "ice":
            enemy.apply_element("ice", 3.0, max_stacks=5)

    # ---- 提案 §10.1：锻造 Lv3 解锁机制、Lv4 加强、Lv5 改变攻击行为 ----
    FORGE_MECHANIC_LEVEL = 3
    FORGE_UPGRADE_LEVEL = 4
    FORGE_FINALE_LEVEL = 5

    def _apply_forge_mechanics(self, weapon: "AutoWeapon", enemy: "Enemy", element: str,
                               hit_damage: float, attack_kind: str) -> None:
        """按「流派 + 锻造等级」给武器加机制，而不是只加数字。

        - 近战 Lv3：命中带出刃弧（对附近敌人溅射）；Lv4 溅射范围/伤害提高；
          Lv5 刃弧变成回旋刃（朝两侧各飞一枚斩击弹）。
        - 远程 Lv3：+1 穿透；Lv4 穿透衰减从 0.75 提到 0.9；
          Lv5 命中处迸出一枚 45% 伤害的碎片弹。
        - 法术 Lv3：命中留下元素地面；Lv4 范围与持续提高；
          Lv5 额外把元素弹到最近的 2 个敌人（弱化一次）。
        """
        level = int(getattr(weapon, "forged_level", 0))
        if level < self.FORGE_MECHANIC_LEVEL:
            return
        tag = weapon.tag
        if tag == "melee":
            self._melee_arc_mechanic(weapon, enemy, hit_damage, level)
        elif tag == "ranged":
            self._ranged_pierce_mechanic(weapon, enemy, element, hit_damage, level)
        else:
            self._spell_ground_mechanic(weapon, enemy, element, hit_damage, level)

    def _melee_arc_mechanic(self, weapon: "AutoWeapon", enemy: "Enemy",
                            hit_damage: float, level: int) -> None:
        """近战刃弧：命中目标周围再切一刀（Lv4 变大、Lv5 变回旋刃）。"""
        radius = 26.0 if level < self.FORGE_UPGRADE_LEVEL else 34.0
        share = 0.30 if level < self.FORGE_UPGRADE_LEVEL else 0.45
        self._impact_pulses.append(ImpactPulse(enemy.position.copy(),
                                               max_radius=round(radius),
                                               color=MELEE_SPECIAL_COLOR))
        for nearby in self._live_enemies():
            if nearby is enemy:
                continue
            if nearby.position.distance_squared_to(enemy.position) > radius ** 2:
                continue
            splash = hit_damage * share
            nearby.take_damage(splash)
            self._record_damage(f"武器:{weapon.tag}·刃弧", splash, False, "melee")
        if level >= self.FORGE_FINALE_LEVEL:
            # Lv5：回旋刃 —— 朝左右两侧各甩出一枚斩击弹（走近战标签）
            for side in (-1, 1):
                direction = pygame.Vector2(1, 0).rotate(90 * side)
                self._projectiles.append(Projectile(
                    enemy.position.copy(), direction * 220.0,
                    damage=hit_damage * 0.55, tag="melee", radius=3,
                    element=weapon.element, bullet="boomerang", pierce=1))

    def _ranged_pierce_mechanic(self, weapon: "AutoWeapon", enemy: "Enemy", element: str,
                                hit_damage: float, level: int) -> None:
        """远程穿透与碎片弹：Lv3 +1 穿透，Lv4 提高穿透衰减，Lv5 迸出碎片。"""
        # Lv3/Lv4 的穿透在每帧的武器数值同步里生效（见 _update 里的 pierce 设置）
        if level < self.FORGE_FINALE_LEVEL:
            return
        self._impact_pulses.append(ImpactPulse(enemy.position.copy(), max_radius=18,
                                               color=HUD_LAYOUT.CYAN))
        for offset in (-35, 35):
            direction = pygame.Vector2(1, 0).rotate(offset)
            self._projectiles.append(Projectile(
                enemy.position.copy(), direction * 260.0,
                damage=hit_damage * 0.45, tag="ranged", radius=2,
                element=element, bullet="fragment"))

    def _spell_ground_mechanic(self, weapon: "AutoWeapon", enemy: "Enemy", element: str,
                               hit_damage: float, level: int) -> None:
        """法术：命中留地形；Lv4 更大更久；Lv5 把元素弹给附近敌人。"""
        if element in ("none", ""):
            return
        tuning = self.config.special
        radius = 14 if level < self.FORGE_UPGRADE_LEVEL else 20
        duration = 1.6 if level < self.FORGE_UPGRADE_LEVEL else 2.4
        status = ELEMENT_STATUS_FOR.get(element, element)
        # 同一位置已有同元素地形就只刷新时间，避免糊满地板
        for zone in self._elemental_grounds:
            if zone.element != element:
                continue
            if zone.position.distance_squared_to(enemy.position) <= (radius * 1.2) ** 2:
                zone.time_left = max(zone.time_left, duration)
                break
        else:
            self._elemental_grounds.append(ElementalGround(
                enemy.position.copy(), element, radius=radius, time_left=duration,
                tick_timer=0.0, intensity=hit_damage * 0.35))
        if level < self.FORGE_FINALE_LEVEL:
            return
        # Lv5：元素连锁 —— 朝最近的 2 个敌人弹一次弱化元素
        targets = sorted((other for other in self._live_enemies() if other is not enemy),
                         key=lambda other: other.position.distance_squared_to(enemy.position))
        for other in targets[:2]:
            if other.position.distance_squared_to(enemy.position) > 90 ** 2:
                break
            self._apply_element_hit(other, element, hit_damage * 0.5, "spell_chain")
            self._impact_pulses.append(ImpactPulse(other.position.copy(), max_radius=14,
                                                   color=ELEMENT_COLORS.get(element,
                                                                            HUD_LAYOUT.CYAN)))
        if targets:
            pass
        _ = tuning, status  # 保留引用，避免被误删

    def _refresh_spell_specialisation(self) -> None:
        """法术专精状态：四把同标签武器时由专精逻辑置位，换装后自动失效。"""
        self._spell_specialised = False

    def _apply_flow_specialisation(self, weapon, index: int) -> None:
        """四把同标签武器的专精奖励（提案 §4 / §10.2）。

        以前是统一 ×1.12 伤害 + 8% 攻速 —— 提案明确反对这种「统一乘区」，
        改成各流派强化自己的机制：近战击退/刃击、远程穿透/标记、法术反应范围。
        """
        if weapon.tag == "melee":
            weapon.knockback = (weapon.knockback + 1.0) * (1.0 + MELEE_SPECIALISED_KNOCKBACK)
            weapon.range *= 1.10
        elif weapon.tag == "ranged":
            weapon.pierce += RANGED_SPECIALISED_PIERCE
            weapon.ricochet += 0 if weapon.ricochet else 0
        else:
            self._spell_specialised = True

    def _spawn_hit_spark(self, position: pygame.Vector2, projectile: "Projectile") -> None:
        """§3：不同弹体给不同的命中火花（十字 / 环 / 碎屑 / 星点）。"""
        style_by_bullet = {
            "light_bolt": "cross", "pellet": "cross", "pierce_needle": "cross",
            "heavy_shell": "ring", "fireball": "ring", "water_drop": "ring",
            "frost_needle": "shards", "fragment": "shards", "poison_spore": "shards",
            "arcane_star": "star", "homing_bolt": "star", "boomerang": "star",
            "lightning_arrow": "star",
        }
        style = style_by_bullet.get(projectile.bullet, "cross")
        style_def = BULLET_LIBRARY.get(projectile.bullet, {})
        color = tuple(style_def.get("color", HUD_LAYOUT.TEXT))
        spark_element = str(projectile.element)
        if spark_element in ("", "none"):
            spark_element = "physical"
        elif spark_element in ("burning", "burn"):
            spark_element = "fire"
        elif spark_element in ("freeze", "frost"):
            spark_element = "ice"
        elif spark_element == "conductive":
            spark_element = "lightning"
        if projectile.element != "none":
            color = ELEMENT_COLORS.get(projectile.element, color)
        region_sprite = None
        hit_kind = getattr(self, "_last_hit_kind", "")
        if hit_kind:
            # §16.5：先试逐敌种逐元素矩阵，缺图再退回区域碎屑
            matrix_frames = enemy_hit_frames(hit_kind, spark_element)
            if matrix_frames:
                region_sprite = matrix_frames[0]
        if hit_kind:
            region_sprite = self._enemy_region_hit(hit_kind, self._enemy_region())
        self._hit_sparks.append(HitSpark(pygame.Vector2(position), style=style, color=color,
                                         element=spark_element if region_sprite is None else "",
                                         region_sprite=region_sprite))
        if len(self._hit_sparks) > 64:      # 上限，避免极端弹幕下无限增长
            del self._hit_sparks[:-64]

    def _spawn_damage_number(self, position: pygame.Vector2, amount: float,
                             critical: bool) -> None:
        """飘字：密度设置 0=关，1=只显示暴击，2=全部显示。"""
        density = int(self._settings.get("damage_numbers", 1))
        if density <= 0:
            return
        if density == 1 and not critical and amount < 25:
            return
        self._damage_numbers.append(DamageNumber(pygame.Vector2(position), amount, critical))
        if len(self._damage_numbers) > 40:
            del self._damage_numbers[:-40]

    def _spawn_float_label(self, position: pygame.Vector2, text: str,
                            color: tuple[int, int, int],
                            key: tuple[int, str] | None = None) -> None:
        """小字飘标签（元素附着 / 元素反应）。key 用于去重，避免同一只怪刷屏。"""
        if key is not None:
            if self._label_cooldowns.get(key, 0.0) > 0:
                return
            self._label_cooldowns[key] = FLOAT_LABEL_INTERVAL
        self._float_labels.append(FloatingLabel(
            position=pygame.Vector2(position.x, position.y - 14), text=text, color=color))
        if len(self._float_labels) > 24:
            del self._float_labels[:-24]

    def _update_float_labels(self, dt: float) -> None:
        for label in self._float_labels:
            label.update(dt)
        self._float_labels = [label for label in self._float_labels
                              if label.time_left > 0]
        if self._label_cooldowns:
            for key in list(self._label_cooldowns):
                remaining = self._label_cooldowns[key] - dt
                if remaining <= 0:
                    del self._label_cooldowns[key]
                else:
                    self._label_cooldowns[key] = remaining

    def _draw_float_labels(self, surface: pygame.Surface) -> None:
        font = self._small_font
        if font is None:
            return
        for label in self._float_labels:
            label.draw(surface, font)

    def _update_damage_numbers(self, dt: float) -> None:
        for number in self._damage_numbers:
            number.update(dt)
        self._damage_numbers = [number for number in self._damage_numbers
                                if number.time_left > 0]

    def _trigger_shake(self, strength: float) -> None:
        """屏幕震动。

        连续受击（一屋子怪同时打）时如果每次都能触发，画面会抖成闪光灯，
        所以这里加 0.35 秒冷却：抖动只用来强调「这一下很重」，不是背景噪音。
        """
        level = int(self._settings.get("shake", 1))
        if level <= 0 or strength <= 0:
            return
        if self._shake_cooldown > 0:
            return
        # 静止感受：0.9 秒内只抖一次、每次 0.10 秒——抖得少才叫「重击感」，
        # 一屋子怪连续打的时候抖成闪光灯那样反而看不清画面。
        self._shake_cooldown = 0.9
        self._shake_time = max(self._shake_time, 0.10)
        self._shake_strength = max(self._shake_strength, min(1.6, strength * level))

    def _record_damage(self, source: str, amount: float, critical: bool, damage_type: str) -> None:
        """Aggregate damage per source so the dex never grows without bound."""
        self._damage_by_source[source] = self._damage_by_source.get(source, 0.0) + amount
        self._hits_by_source[source] = self._hits_by_source.get(source, 0) + 1
        self._recent_damage.append(DamageEvent(source, amount, critical, damage_type))

    def _damage_player(self, amount: float, source: pygame.Vector2 | None = None,
                       *, terrain: bool = False, ignore_early_scale: bool = False) -> None:
        if self._dev.god_mode:
            return  # 开发者选项：无敌
        if self._player.invulnerability > 0:
            return
        # 早期阶段（首个商人房之前）敌人伤害整体下调，避免开局打不过。
        # 场地危害（策划案 A7）按「最大生命的固定百分比」结算，不吃这个系数。
        if not terrain and not ignore_early_scale:
            amount *= getattr(self, "_enemy_damage_scale", 1.0)
        audio.play("player_hurt")
        # 受击反馈：屏幕震一下（按这一下占最大生命的比例给强度，小擦伤不糊屏）
        ratio = amount / max(1.0, self._player.max_health)
        self._trigger_shake(1.0 + min(2.0, ratio * 24.0))
        self._player.health = max(0.0, self._player.health - amount)
        if self._player.health <= 0 and not self._run_defeat:
            self._run_defeat = True
            self._finish_run(victory=False)
        if float(self._item_effects.get("wound_battery", 0)) > 0 and not terrain:
            # 伤口电池：受击储能，上限 2 层（闪避时一次性释放）
            self._wound_charge = min(2, self._wound_charge + 1)
        if (float(self._item_effects.get("thorn_pyre", 0)) > 0 and not self._thorn_pyre_used):
            # 提案 §13.10-B 荆棘火堆：受击后下一次元素反应范围扩大（每房一次）
            self._thorn_pyre_ready = True
        if (float(self._item_effects.get("cinder_shards", 0)) > 0
                and self._cinder_shards_ready <= 0):
            # 提案 §13.10-B 灰烬护甲：外壳碎片沿受击方向弹出，击退近身敌人
            self._cinder_shards_ready = CINDER_SHARDS_COOLDOWN
            origin = pygame.Vector2(self._player.x, self._player.y)
            outward = ((origin - source) if isinstance(source, pygame.Vector2)
                       else pygame.Vector2(0, -1))
            if outward.length_squared() <= 1e-6:
                outward = pygame.Vector2(0, -1)
            outward = outward.normalize()
            for index in range(CINDER_SHARDS_COUNT):
                angle = -20.0 + index * 20.0
                self._projectiles.append(Projectile(
                    origin.copy(), outward.rotate(angle) * 240,
                    damage=CINDER_SHARDS_DAMAGE * (1 + self._run_stats["damage"]),
                    tag="summon", radius=2))
        if (float(self._item_effects.get("gold_loss_on_hit", 0)) > 0
                and not terrain and self._drops):
            # 提案 §13.8.1 贪财钱袋的代价：受击丢掉还没吸到的地上金币的 10%
            lost = 0
            for drop in list(self._drops):
                if drop.kind != "gold" or drop.amount <= 0:
                    continue
                cut = int(round(drop.amount * GOLD_LOSS_ON_HIT_RATIO))
                if cut <= 0:
                    continue
                drop.amount -= cut
                lost += cut
                if drop.amount <= 0:
                    self._drops.remove(drop)
            if lost:
                self._push_toast(f"钱袋破了：地上金币少了 {lost}", 1.4)
        self._player.invulnerability = 0.65
        self._player.hurt_flash = 0.16
        # §11.7 画面设置：受伤时震屏与边缘闪屏（强度由设置控制）
        # 已经致命的那一下不再触发：结算界面是静帧，抖起来很晃眼
        if not (self._run_defeat or self._run_victory):
            self._trigger_shake(2.0)
            if int(self._settings.get("flash", 1)) > 0:
                self._flash_time = 0.18
        # §8.2 C11 玻璃弹仓：受击后随机一把装了武器的槽停机 2 秒
        if has_hook(self._curses, "glass_magazine"):
            loaded = [index for index, weapon_id in enumerate(self._slot_weapon_ids) if weapon_id]
            if loaded:
                slot = self._upgrade_rng.choice(loaded)
                self._slot_weapons[slot].cooldown = max(
                    self._slot_weapons[slot].cooldown, GLASS_MAGAZINE_DOWNTIME)
                self._push_toast(f"玻璃弹仓：{slot + 1} 号武器停机 {GLASS_MAGAZINE_DOWNTIME:.0f} 秒")
        # 诅咒「失重靴」：受击后短时漂移（击退乘数已在别处，这里是额外滑行）。
        if has_hook(self._curses, "weightless_boots") and source is not None:
            drift = pygame.Vector2(self._player.x, self._player.y) - source
            if drift.length_squared() > 0:
                self._player.knockback_velocity += drift.normalize() * 90
        # 道具「受击触发」：受伤时对来源方向造成反伤。
        thorns = self._item_effects.get("hurt_thorns", 0.0)
        if thorns > 0 and source is not None:
            radius = 40.0
            self._impact_pulses.append(ImpactPulse(pygame.Vector2(source), max_radius=round(radius),
                                                   color=(200, 140, 255)))
            for enemy in self._live_enemies():
                if enemy.position.distance_squared_to(source) <= radius ** 2:
                    dealt = thorns * (1 + self._run_stats["damage"])
                    enemy.take_damage(dealt)
                    self._record_damage("荆棘反伤", dealt, False, "item")
        if source is not None:
            away = pygame.Vector2(self._player.x, self._player.y) - source
            if away.length_squared() > 0:
                self._player.knockback_velocity += away.normalize() * 105

    # ---- 场地危害（策划案 A7）----
    def _hazard_warn_time(self) -> float:
        """首领房/大型房的预告更长（策划案：0.65s 起，大型 0.85s 起）。"""
        if self._route.current.kind in (RoomKind.MINIBOSS, RoomKind.FINAL_BOSS):
            return HAZARD_WARN_TIME_BOSS
        return HAZARD_WARN_TIME

    def _hazard_kinds_for_progress(self) -> int:
        """按战斗进度决定本房最多几种危害（0/1/1/2）。"""
        battle = max(0, int(getattr(self._route.current, "battle_number", 0)))
        if battle < HAZARD_FIRST_BATTLE:
            return 0
        if battle < HAZARD_SECOND_BATTLE:
            return 1
        return 2

    def _hazard_tile_rect(self, center: pygame.Vector2) -> pygame.Rect:
        """把岩浆池锚到 16px 地砖网格上（方块地板才不会和房间美术错位）。"""
        size = HAZARD_TILE * HAZARD_TILE_SPAN
        left = round((center.x - size / 2) / HAZARD_TILE) * HAZARD_TILE
        top = round((center.y - size / 2) / HAZARD_TILE) * HAZARD_TILE
        return pygame.Rect(left, top, size, size)

    def _roll_hazard_spot(self, placed: list[pygame.Vector2]) -> pygame.Vector2 | None:
        """随机挑一个不给玩家添堵的岩浆池位置（每次都重掷，不固定）。"""
        bounds = self._room.bounds
        size = HAZARD_TILE * HAZARD_TILE_SPAN
        player_position = pygame.Vector2(self._player.x, self._player.y)
        exit_center = pygame.Vector2(self._room.exit_rect.center)
        margin = size // 2 + HAZARD_TILE
        for _attempt in range(40):
            candidate = pygame.Vector2(
                bounds.left + margin + self._upgrade_rng.random() * (bounds.width - margin * 2),
                bounds.top + margin + self._upgrade_rng.random() * (bounds.height - margin * 2))
            rect = self._hazard_tile_rect(candidate)
            if not bounds.contains(rect):
                continue
            if candidate.distance_to(player_position) < HAZARD_RADIUS + 46:
                continue
            if candidate.distance_to(exit_center) < HAZARD_RADIUS + 36:
                continue
            if any(candidate.distance_to(other) < HAZARD_RADIUS * 2 + 12 for other in placed):
                continue
            if any(rect.colliderect(obstacle) for obstacle in self._room.obstacles):
                continue
            return candidate
        return None

    def _spawn_terrain_hazards(self) -> None:
        """进房时按进度铺场地危害（策划案 A7：岩浆裂池 = 地板整块消失露出岩浆）。"""
        self._terrain_hazards = []
        count = self._hazard_kinds_for_progress()
        if count <= 0 or not self._room_kind_is_battle():
            return
        area = max(1, min(3, self._room_number and self._route.current.area or 1))
        name, color = HAZARD_AREA_THEMES[area]
        placed: list[pygame.Vector2] = []
        for index in range(count):
            spot = self._roll_hazard_spot(placed)
            if spot is None:
                continue
            placed.append(spot)
            self._terrain_hazards.append({
                "name": name, "color": color, "position": spot,
                "rect": self._hazard_tile_rect(spot),
                # 第一轮从「快要预告」的位置开始，玩家进房 1 秒内就看见它
                "phase": "idle", "timer": 0.6 + index * 1.2,
                "hit_cooldown": 0.0, "cycle": 0, "age": 0.0,
            })

    def _update_terrain_hazards(self, dt: float) -> None:
        """三段式：裂缝预警 → 地板消失露岩浆（真的打伤害）→ 结黑壳。

        策划案 A7.2 岩浆裂池：站入每 0.5 秒扣 3% 最大生命；
        每次重新开启都换一个位置（用户要求「每次出现位置随机」）。
        """
        if not self._terrain_hazards:
            return
        player_position = pygame.Vector2(self._player.x, self._player.y)
        max_hp = max(1.0, self._player.max_health)
        for index, hazard in enumerate(self._terrain_hazards):
            hazard["age"] = float(hazard["age"]) + dt
            hazard["hit_cooldown"] = max(0.0, float(hazard["hit_cooldown"]) - dt)
            hazard["timer"] = float(hazard["timer"]) - dt
            phase = str(hazard["phase"])
            if phase == "idle":
                if float(hazard["timer"]) <= 0:
                    hazard["phase"] = "warn"
                    hazard["timer"] = self._hazard_warn_time()
                    audio.play("boss_skill")
                continue
            if phase == "warn":
                if float(hazard["timer"]) <= 0:
                    hazard["phase"] = "active"
                    hazard["timer"] = HAZARD_ACTIVE_TIME
                    audio.play("explode")
                    self._trigger_shake(1.5)
                continue
            if phase == "active":
                center = hazard["position"]
                assert isinstance(center, pygame.Vector2)
                # 判定就是那块地板：站在方块里才算
                if hazard["rect"].collidepoint(player_position) and float(hazard["hit_cooldown"]) <= 0:
                    self._damage_player(max_hp * HAZARD_DAMAGE_RATIO, center,
                                        terrain=True, ignore_early_scale=True)
                    hazard["hit_cooldown"] = HAZARD_HIT_INTERVAL
                    self._push_toast("岩浆灼伤：快离开红色地板", 1.0)
                if float(hazard["timer"]) <= 0:
                    hazard["phase"] = "crust"
                    hazard["timer"] = HAZARD_CRUST_TIME
                continue
            # crust：黑壳慢慢裂开、变回普通地板
            if float(hazard["timer"]) <= 0:
                others = [item["position"] for item in self._terrain_hazards
                          if item is not hazard]
                assert all(isinstance(spot, pygame.Vector2) for spot in others)
                new_spot = self._roll_hazard_spot([spot for spot in others
                                                   if isinstance(spot, pygame.Vector2)])
                if new_spot is not None:
                    hazard["position"] = new_spot
                    hazard["rect"] = self._hazard_tile_rect(new_spot)
                hazard["phase"] = "idle"
                hazard["timer"] = 2.4
                hazard["cycle"] = int(hazard["cycle"]) + 1

    def _draw_terrain_hazards(self, surface: pygame.Surface) -> None:
        """岩浆裂池（策划案 A7.2）：**地砖整块消失、露出底下岩浆**。

        用户反馈旧版「看不出来、跟房间美术不搭」：旧版是在地面上画一个圆形喷口，
        现在是 3×3 块地板（48×48）真的被挖掉 ——
        - 预警：地板裂缝发红 + 实心暗红底板 + 外部警示虚线框；
        - 生效：地板没了，露出会冒泡的岩浆（橙黄渐变 + 上浮气泡 + 高热辉光）；
        - 退场：岩浆表面结黑壳，再慢慢裂回普通地板。
        """
        if not self._terrain_hazards:
            return
        tick = pygame.time.get_ticks()
        for hazard in self._terrain_hazards:
            rect = hazard["rect"]
            assert isinstance(rect, pygame.Rect)
            phase = str(hazard["phase"])
            if phase == "idle":
                # 平时只是普通地板，什么都不画（不能拿装饰假装危险）
                continue
            if phase == "warn":
                total = max(0.01, self._hazard_warn_time())
                progress = 1.0 - max(0.0, float(hazard["timer"])) / total
                # 地板先裂开：实心暗红底板 + 越来越亮的裂缝
                plate = pygame.Surface(rect.size, pygame.SRCALPHA)
                # progress 可能因为 timer 被外部改动而越界，这里夹一下，
                # 否则 alpha 会变成非法值直接抛 ValueError
                plate.fill((90, 26, 20, int(90 + 90 * max(0.0, min(1.0, progress)))))
                surface.blit(plate, rect.topleft)
                crack = (255, int(120 + 100 * progress), 60)
                for offset in range(0, rect.width, 8):
                    pygame.draw.line(surface, crack, (rect.left + offset, rect.top + 2),
                                     (rect.left + offset + 4, rect.centery - 2), 1)
                    pygame.draw.line(surface, crack, (rect.left + offset + 4, rect.centery - 2),
                                     (rect.left + offset, rect.bottom - 2), 1)
                boundary = (255, 210, 130) if int(progress * 12) % 2 == 0 else (255, 140, 70)
                pygame.draw.rect(surface, boundary, rect, 2)
                continue
            if phase == "active":
                # 地板消失了：先画洞壁（上沿最暗，越往下越被岩浆照亮）
                for step in range(4):
                    shade = (14 + step * 16, 8 + step * 8, 6 + step * 4)
                    pygame.draw.rect(surface, shade,
                                     (rect.left + step, rect.top + step,
                                      rect.width - step * 2, 4))
                pygame.draw.rect(surface, (18, 10, 8), rect, 1)
                inner = rect.inflate(-8, -10)
                lava = pygame.Surface(inner.size, pygame.SRCALPHA)
                lava.fill((196, 62, 16))
                # 上浮气泡：按时间错相位，看起来是在滚
                for index in range(9):
                    phase_shift = (tick / 420.0 + index * 0.37) % 1.0
                    bx = int(3 + (inner.width - 6) * ((index * 7 % 13) / 13.0))
                    by = int(inner.height - 2 - phase_shift * (inner.height - 4))
                    size = 2 if index % 3 else 3
                    pygame.draw.circle(lava, (255, 196, 90), (bx, by), size)
                pygame.draw.rect(lava, (255, 232, 150), (0, 0, inner.width, 2))
                surface.blit(lava, inner.topleft)
                # 高热辉光：外圈两层层层提亮
                pygame.draw.rect(surface, (255, 176, 84), rect.inflate(4, 4), 1)
                pygame.draw.rect(surface, (255, 236, 176), rect, 2)
                continue
            # crust：岩浆表面结黑壳，裂缝慢慢变红
            total = max(0.01, HAZARD_CRUST_TIME)
            progress = 1.0 - max(0.0, float(hazard["timer"])) / total
            pygame.draw.rect(surface, (34, 26, 22), rect)
            pygame.draw.rect(surface, (56, 44, 36), rect, 1)
            glow = int(60 + 150 * progress)
            for offset in range(0, rect.width, 10):
                pygame.draw.line(surface, (min(255, glow), 40, 20),
                                 (rect.left + offset, rect.top + 3),
                                 (rect.left + offset + 5, rect.bottom - 3), 1)
            if progress > 0.6:
                fade = int(255 * (progress - 0.6) / 0.4)
                plate = pygame.Surface(rect.size, pygame.SRCALPHA)
                plate.fill((60, 52, 44, min(200, fade)))
                surface.blit(plate, rect.topleft)

    def _echo_debt_retaliate(self, origin: pygame.Vector2) -> None:
        """§8.2 C13 回声债务：结算金币时向玩家射出一枚弱弹。"""
        direction = pygame.Vector2(self._player.x, self._player.y) - origin
        if direction.length_squared() <= 1e-6:
            return
        self._enemy_projectiles.append(
            EnemyProjectile(origin.copy(), direction.normalize() * 96, 4.0, radius=2,
                            art="arena"))

    def _refresh_focus_target(self) -> None:
        """§8.2 C21 单眼火控：锁定一个目标直到它死亡。"""
        current = self._focus_target
        if current is not None and current.health > 0:
            return
        alive = [enemy for enemy in self._live_enemies()
                 if enemy.position.distance_to(
                     pygame.Vector2(self._player.x, self._player.y)) <= 260]
        if not alive:
            self._focus_target = None
            return
        player_position = pygame.Vector2(self._player.x, self._player.y)
        self._focus_target = min(alive, key=lambda enemy: enemy.position.distance_squared_to(player_position))

    def _deploy_b_item_entities(self) -> None:
        """提案 §13.10-B 第三批：镜台 / 可改造孢子 / 落点预览（进房各来一份）。"""
        bounds = self._room.bounds if getattr(self, "_room", None) is not None else None
        if bounds is None:
            return
        if float(self._item_effects.get("mirror_stand", 0)) > 0:
            panel = pygame.Rect(0, 0, MIRROR_STAND_WIDTH, MIRROR_STAND_HEIGHT)
            panel.center = (bounds.centerx, bounds.centery + 40)
            self._mirror_stand = {"rect": panel, "charge": 0.0, "flash": 0.0}
        if float(self._item_effects.get("mutable_spore", 0)) > 0:
            spot = pygame.Vector2(bounds.centerx - 60, bounds.centery + 20)
            self._mutable_spore = {"position": spot, "timer": 0.0, "used": False,
                                   "cover_time": 0.0}
        if float(self._item_effects.get("scope_preview", 0)) > 0:
            ranged_kinds = ("artillery", "ranged", "sentry", "tripler", "pyromancer")
            target = next((enemy for enemy in self._live_enemies()
                           if enemy.kind in ranged_kinds), None)
            if target is not None:
                self._scope_preview = {"position": target.position.copy(), "radius": SCOPE_PREVIEW_RADIUS}

    def _spawn_entry_crack(self, enemy: "Enemy") -> None:
        """登记一次刷怪入口特效（带节流：数量、拥挤度、距离三重限制）。"""
        if len(self._entry_cracks) >= ENTRY_CRACK_MAX:
            return
        if len(self._enemies) > ENTRY_CRACK_CROWDED:
            return
        player_position = pygame.Vector2(self._player.x, self._player.y)
        if enemy.position.distance_to(player_position) > 190:
            return
        self._entry_cracks.append({"position": pygame.Vector2(enemy.x, enemy.y),
                                   "age": 0.0})

    def _pick_scout_targets(self) -> list["Enemy"]:
        """提案 §13.10-B 侦察蜂：挑最多 3 个不同敌人作为标记目标。"""
        living = self._live_enemies()
        living.sort(key=lambda enemy: enemy.position.distance_squared_to(
            pygame.Vector2(self._player.x, self._player.y)))
        return living[:SCOUT_BEE_COUNT]

    def _roll_gambler_lock(self) -> None:
        """提案 §13.8.2 赌徒骰：每房随机封锁一个已装武器的槽 6 秒。"""
        self._locked_weapon_slots = {}
        if float(self._item_effects.get("gambler_lock", 0)) <= 0:
            return
        loaded = [index for index in range(4) if self._slot_weapon_ids[index]]
        if not loaded:
            return
        slot = self._upgrade_rng.choice(loaded)
        self._locked_weapon_slots[slot] = GAMBLER_LOCK_TIME
        weapon_id = self._slot_weapon_ids[slot]
        name = str(self._weapon_defs.get(weapon_id, {}).get("name", weapon_id))
        self._push_toast(f"赌徒骰：{name} 被封 6 秒（拾取齿轮可解）", 2.2)

    def _update_gambler_lock(self, dt: float) -> None:
        if not self._locked_weapon_slots:
            return
        keep: dict[int, float] = {}
        for slot, left in self._locked_weapon_slots.items():
            left -= dt
            if left > 0:
                keep[slot] = left
        self._locked_weapon_slots = keep

    def _select_glass_cannon_focus(self) -> None:
        """提案 §13.8.1 玻璃重炮：每房开始选定一把武器 +25%，其余 −10%（进房后不改）。"""
        self._glass_cannon_slot = -1
        if float(self._item_effects.get("glass_cannon_focus", 0)) <= 0:
            return
        best_slot = -1
        best_damage = -1.0
        for index in range(4):
            if not self._slot_weapon_ids[index]:
                continue
            damage = float(self._slot_weapons[index].damage)
            if damage > best_damage:
                best_damage = damage
                best_slot = index
        if best_slot >= 0:
            self._glass_cannon_slot = best_slot
            weapon_id = self._slot_weapon_ids[best_slot]
            name = str(self._weapon_defs.get(weapon_id, {}).get("name", weapon_id))
            self._push_toast(f"玻璃重炮：本房专精 {name}（+25%，其余 −10%）", 2.2)

    def _dodge_item_effects(self) -> None:
        """闪避触发的道具：迁跃地雷图（§13.5）、连杀回血与闪避装填（§13.8.1）。"""
        if (float(self._item_effects.get("phase_through", 0)) > 0
                and self._phase_through_used < PHASE_THROUGH_ROOM_CAP):
            # 提案 §13.8.2 相位网：闪避后 0.35 秒可以穿过敌人与敌弹（不造成伤害）
            self._phase_through_used += 1
            self._phase_through_time = PHASE_THROUGH_TIME
        if (float(self._item_effects.get("dodge_fan_shards", 0)) > 0
                and self._dodge_fan_used < DODGE_FAN_ROOM_CAP):
            # 提案 §13.8.2 扇形挡板：闪避结束向身后甩三片低伤碎片
            self._dodge_fan_used += 1
            # 玩家没有 facing 字段，闪避方向就是「身后」；没在闪避就用朝向兜底
            facing = self._player.dodge_direction
            back = pygame.Vector2(-facing.x, -facing.y)
            if back.length_squared() <= 1e-6:
                back = pygame.Vector2(-1, 0)
            back = back.normalize()
            base_damage = DODGE_FAN_DAMAGE * (1 + self._run_stats["damage"])
            for offset in (-24.0, 0.0, 24.0):
                self._projectiles.append(Projectile(
                    pygame.Vector2(self._player.x, self._player.y),
                    back.rotate(offset) * 260, damage=base_damage,
                    tag="summon", radius=2))
        if (float(self._item_effects.get("ash_crown_line", 0)) > 0
                and self._ash_crown_ready > 0
                and self._ash_crown_used < ASH_CROWN_ROOM_CAP):
            # 提案 §13.10-B 灰烬王冠：这次闪避留下一道火线
            self._ash_crown_ready -= 1
            self._ash_crown_used += 1
            direction = pygame.Vector2(self._player.dodge_direction)
            if direction.length_squared() <= 1e-6:
                direction = pygame.Vector2(1, 0)
            direction = direction.normalize()
            for step in range(3):
                point = pygame.Vector2(self._player.x, self._player.y)                     + direction * (10 + step * 12)
                self._elemental_grounds.append(ElementalGround(
                    point, "fire", radius=12, time_left=1.2, tick_timer=0.0,
                    intensity=3.0))
        preview = self._scope_preview
        if preview is not None and float(self._item_effects.get("scope_preview", 0)) > 0:
            spot = preview["position"]
            assert isinstance(spot, pygame.Vector2)
            if spot.distance_to(pygame.Vector2(self._player.x, self._player.y)) > float(preview["radius"]):
                # 提案 §13.10-B 长镜：闪避离开标记区后获得 2 秒拾取吸附
                self._scope_magnet_time = SCOPE_MAGNET_TIME
                self._scope_preview = None
        if float(self._item_effects.get("quiet_step", 0)) > 0:
            # 提案 §13.10-B 静步：完美闪避 → 0.3 秒锁定方向 + 下一发穿透
            self._quiet_step_time = QUIET_STEP_TIME
            self._quiet_step_consumed = False
        if float(self._item_effects.get("dodge_reload", 0)) > 0:
            # 线圈：下一次装填 +15%（只作用于下一发，不与攻速乘区相乘）
            self._dodge_reload_ready = True
        if (float(self._item_effects.get("kill_streak_heal", 0)) > 0
                and self._kill_streak >= KILL_STREAK_TARGET
                and self._kill_streak_heals < KILL_STREAK_ROOM_CAP):
            # 玻璃棘轮：连续击杀 3 只后，这次闪避回 2 点
            healed = self._heal_player(KILL_STREAK_HEAL * self._curse_mult("healing"))
            if healed > 0:
                self._kill_streak_heals += 1
                self._push_toast(f"连杀回血：+{healed:.0f}", 1.2)
            self._kill_streak = 0
            return
        if float(self._item_effects.get("dash_mine", 0)) <= 0:
            return
        if self._dash_mine_count >= DASH_MINE_ROOM_CAP:
            return
        if len(self._mines) >= MAX_MINES * 2:
            return
        self._dash_mine_count += 1
        mine = Mine(position=pygame.Vector2(self._player.x, self._player.y),
                    damage=MINE_BLAST_DAMAGE * 0.8 + 1.0 * self._room_number,
                    warn_time=MINE_WARN_TIME)
        self._mines.append(mine)
        self._mark_deploy(mine, mine.position)

    def _on_dodge_curse_effects(self) -> None:
        """§8.2 C12 倒刺契约：闪避付出 1 点生命，换来下一击必暴。"""
        if not has_hook(self._curses, "barbed_contract"):
            return
        self._player.health = max(1.0, self._player.health - BARBED_HP_COST)
        self._guaranteed_crit_time = BARBED_CRIT_WINDOW

    def _trigger_dodge_effects(self) -> None:
        audio.play("dodge")
        # 弹幕捕手：闪避瞬间吸收附近非追踪敌弹（最多 3 枚），供下一次法术释放转护盾
        if float(self._item_effects.get("bullet_catcher", 0)) > 0:
            center = pygame.Vector2(self._player.x, self._player.y)
            absorbed = 0
            for bullet in list(self._enemy_projectiles):
                if absorbed >= BULLET_CATCHER_MAX:
                    break
                if getattr(bullet, "homing", 0.0) > 0:
                    continue
                if bullet.position.distance_squared_to(center) > 34 ** 2:
                    continue
                self._enemy_projectiles.remove(bullet)
                absorbed += 1
            if absorbed:
                self._bullet_caught = min(BULLET_CATCHER_MAX, self._bullet_caught + absorbed)
                self._impact_pulses.append(ImpactPulse(center.copy(), max_radius=30,
                                                       color=(140, 226, 255)))
        # 影位交换器（提案 §13.5）：每房一次，闪避穿过精英时与它交换位置并留下诱饵
        if (float(self._item_effects.get("shadow_swapper", 0)) > 0
                and not self._shadow_swap_used):
            player_position = pygame.Vector2(self._player.x, self._player.y)
            nearby = [enemy for enemy in self._live_enemies()
                      if enemy.is_elite
                      and enemy.position.distance_squared_to(player_position) <= 30 ** 2]
            if nearby:
                target = min(nearby, key=lambda enemy: enemy.position.distance_squared_to(
                    player_position))
                self._shadow_swap_used = True
                spot = pygame.Vector2(target.position)
                target.x, target.y = player_position.x, player_position.y
                self._player.x, self._player.y = spot.x, spot.y
                # 原地留一个诱饵把仇恨接过去
                self._decoys.append({"position": spot.copy(), "life": 6.0})
                self._mark_deploy(self._decoys[-1], spot)
                self._impact_pulses.append(ImpactPulse(spot.copy(), max_radius=26,
                                                       color=(180, 140, 255)))
                self._push_toast("影位交换：与精英换了位置", 1.4)
            elif any(enemy.is_boss and enemy.position.distance_squared_to(player_position) <= 40 ** 2
                     for enemy in self._live_enemies()):
                # 对首领只留下诱饵，不换位
                self._shadow_swap_used = True
                self._decoys.append({"position": player_position.copy(), "life": 6.0})
                self._push_toast("影位交换：对首领只留下诱饵", 1.4)
        # 迁跃地雷图：闪避落点埋雷（每房 6 枚上限）
        self._dodge_item_effects()
        # 伤口电池：受伤储的能量在闪避时释放成击退波
        self._release_wound_charge()
        stacks = self._item_effects.get("phase_burst", 0.0)
        if stacks <= 0 or self._effect_cooldowns.get("phase_burst", 0.0) > 0:
            return
        self._effect_cooldowns["phase_burst"] = self._effect_cooldown_duration.get("phase_burst", 0.0)
        center = pygame.Vector2(self._player.x, self._player.y)
        radius = 32.0
        self._impact_pulses.append(ImpactPulse(center.copy(), max_radius=round(radius), color=(102, 235, 255)))
        base_damage = 12.0 * (1 + self._run_stats["damage"] + self._run_stats["element_power"])
        base_damage *= stacks
        for enemy in self._enemies:
            offset = enemy.position - center
            if enemy.health <= 0 or offset.length_squared() > radius * radius:
                continue
            critical = self._upgrade_rng.random() < min(0.60, self._run_stats["crit_chance"])
            damage = base_damage * (1.5 + self._run_stats["crit_damage"] if critical else 1.0)
            enemy.take_damage(damage, offset.normalize() * (28 * (1 + self._run_stats["knockback"]))
                              if offset.length_squared() else None)
            self._record_damage("phase_coil", damage, critical, "dodge_burst")

    def _grant_core_bond(self) -> None:
        """炉心债券（提案 §13.5）：立刻给一件当前构筑标签的道具，随后进入债务期。"""
        flow = self._flow_key() or "ranged"
        tag = {"melee": "近战", "ranged": "远程", "spell": "法术", "summon": "召唤"}.get(flow, "")
        pool = [item_id for item_id in self._item_defs
                if item_id not in self._items
                and tag and tag in str(self._item_defs[item_id].get("description", ""))]
        if not pool:
            pool = [item_id for item_id in self._item_defs if item_id not in self._items]
        if pool:
            self._apply_item(self._upgrade_rng.choice(pool))
        self._core_bond_debt = True
        self._push_toast("炉心债券：立刻获得一件构筑道具，商人后续涨价并锁一格", 2.6)

    def _on_pickup_new_items(self, position: pygame.Vector2) -> None:
        """拾荒者回声：拾取金币/经验时留下短轨迹点（5 秒内有效）。"""
        if float(self._item_effects.get("scavenger_echo", 0)) <= 0:
            return
        self._scavenger_trail.append((pygame.Vector2(position), SCAVENGER_TRAIL_TIME))
        if len(self._scavenger_trail) > 8:
            del self._scavenger_trail[:-8]

    def _release_wound_charge(self) -> None:
        """伤口电池（提案 §13.5）：受伤存能量，闪避时释放一圈击退波。"""
        if self._wound_charge <= 0:
            return
        charges = self._wound_charge
        self._wound_charge = 0
        center = pygame.Vector2(self._player.x, self._player.y)
        radius = 46.0
        self._impact_pulses.append(ImpactPulse(center.copy(), max_radius=round(radius),
                                                color=(255, 156, 120)))
        for enemy in self._live_enemies():
            offset = enemy.position - center
            if offset.length_squared() > radius * radius:
                continue
            # 只击退、不返还伤害（提案要求：被吸收的能量只转为防护/位移，不回敬原伤害）
            enemy.take_damage(6.0 * charges * (1 + self._run_stats["damage"]) * 0.0,
                              offset.normalize() * (90 * charges) if offset.length_squared() else None)
            enemy.hit_stun = max(enemy.hit_stun, 0.12)

    def _apply_hunter_affix(self, enemy: "Enemy", distance: float) -> None:
        """猎手：离玩家远时加速（贴脸时恢复正常），制造"被追上"的压力。"""
        if "hunter" not in enemy.affixes:
            return
        if distance > 70:
            enemy.speed = enemy.base_speed * 1.45
        else:
            enemy.speed = enemy.base_speed

    def _resolve_enemy_strike(self, enemy: "Enemy", distance: float) -> None:
        """普通怪蓄力完毕的结算：自爆 / 砸地 / 冲撞。"""
        enemy.strike_ready = False
        player_position = pygame.Vector2(self._player.x, self._player.y)
        if enemy.kind == "bomber":
            radius = 34.0
            audio.play("explosion")
            self._explosions.append(ExplosionBurst(enemy.position.copy(), radius=round(radius),
                                                   color=(255, 122, 70)))
            if distance <= radius + self._player.radius:
                self._damage_player(16.0, enemy.position)
            if self._shake_time < 0.08:
                self._shake_time = 0.08
                self._shake_strength = max(self._shake_strength, 1.2)
            enemy.health = 0.0
            enemy.attack_cooldown = ENEMY_ATTACK_RECOVERY_WINDOW * 3.3   # ≈2.0s
            return
        if enemy.kind == "brute":
            radius = 34.0
            self._impact_pulses.append(ImpactPulse(enemy.position.copy(),
                                                   max_radius=round(radius),
                                                   color=(255, 96, 96)))
            if distance <= radius + self._player.radius:
                self._damage_player(12.0, enemy.position)
            enemy.attack_cooldown = ENEMY_ATTACK_RECOVERY_WINDOW * 4.0   # 2.4s
            return
        if enemy.kind == "charger" and enemy.dash_active:
            # 冲撞命中：高伤 + 击退，撞到就停（撞不到就继续冲完这段距离）
            if distance <= enemy.radius + self._player.radius + 6:
                self._damage_player(CHARGER_HIT_DAMAGE, enemy.position)
                self._impact_pulses.append(ImpactPulse(enemy.position.copy(),
                                                       max_radius=18,
                                                       color=(255, 150, 130)))
                self._trigger_shake(1.2)
                enemy.dash_active = False
                enemy.dash_velocity.update(0, 0)
                enemy.attack_cooldown = ENEMY_ATTACK_RECOVERY_WINDOW * 4.2
            return
        if enemy.kind == "knight" and enemy.dash_active:
            if distance <= enemy.radius + self._player.radius + 2:
                self._damage_player(14.0, enemy.position)
                enemy.dash_active = False
                enemy.dash_velocity.update(0, 0)
                enemy.attack_cooldown = ENEMY_ATTACK_RECOVERY_WINDOW * 5.7   # ≈3.4s
            return
        if enemy.kind == "swarm":
            # 扑击：命中有短击退；没扑到就只有撞墙（不会贴脸持续扣血）
            if distance <= enemy.radius + self._player.radius + 6:
                self._damage_player(4.0, enemy.position)
            enemy.attack_cooldown = ENEMY_ATTACK_RECOVERY_WINDOW * 2.5
            return
        if enemy.kind == "leech":
            # 吸附连线成功：吸血并回自身；拉开距离就能打断（判定距离 60）
            if distance <= 60:
                self._damage_player(7.0, enemy.position)
                enemy.health = min(enemy.max_health, enemy.health + 4.0)
                self._impact_pulses.append(ImpactPulse(enemy.position.copy(),
                                                       max_radius=16, color=(150, 96, 120)))
            enemy.attack_cooldown = ENEMY_ATTACK_RECOVERY_WINDOW * 3.0
            return
        if enemy.kind == "spawner" and enemy.spawn_pending > 0:
            self._spawn_minions(enemy, min(2, enemy.spawn_pending))
            enemy.spawn_pending = 0
            enemy.attack_cooldown = ENEMY_ATTACK_RECOVERY_WINDOW * 3.0
            return
        if enemy.kind == "healer":
            # 治疗最近的残血盟友（击杀治疗者即可切断续航）
            wounded = [ally for ally in self._live_enemies()
                       if ally is not enemy and ally.health < ally.max_health]
            if wounded:
                target = min(wounded, key=lambda ally: ally.health / max(1.0, ally.max_health))
                target.health = min(target.max_health, target.health + target.max_health * 0.18)
                self._impact_pulses.append(ImpactPulse(target.position.copy(),
                                                       max_radius=14, color=(110, 202, 133)))
            enemy.attack_cooldown = ENEMY_ATTACK_RECOVERY_WINDOW * 3.4
            return
        _ = player_position

    def _spawn_boss_add(self, boss: "Enemy", kind: str, x: float, y: float) -> None:
        """实例化首领的场景造物（策划案 §12），并绑定「击破 → 首领易伤」。"""
        if kind == "nest":
            add = Enemy(x, y, health=120.0, radius=8, speed=0.0, kind="sentry")
            add.summoned = True
            add.boss_add = "nest"
        elif kind == "pillar":
            add = Enemy(x, y, health=90.0, radius=7, speed=0.0, kind="sentry")
            add.summoned = True
            add.boss_add = "pillar"
        elif kind == "pipe":
            add = Enemy(x, y, health=70.0, radius=6, speed=0.0, kind="sentry")
            add.summoned = True
            add.boss_add = "pipe"
        else:
            add = Enemy(x, y, health=1.0, radius=6, speed=78.0, kind="shade")
            add.summoned = True
            add.boss_add = "clone"
            add.add_life = 8.0
        add.affixes = ()
        self._enemies.append(add)
        self._impact_pulses.append(ImpactPulse(pygame.Vector2(x, y), max_radius=20,
                                              color=(200, 140, 255)))
        self._boss_adds[id(boss)] = [enemy for enemy in self._enemies if enemy.boss_add]

    def _on_boss_add_defeated(self, add: "Enemy") -> None:
        """造物被击破：对应的首领进入易伤（策划案 §12：巢核 3 秒、冰柱破盾 1.5 秒）。"""
        boss = next((enemy for enemy in self._enemies
                     if enemy.is_boss and enemy.health > 0), None)
        if boss is None:
            return
        if add.boss_add == "nest":
            boss.vulnerable_time = max(boss.vulnerable_time, 3.0)
            self._push_toast("巢核击破：主脑易伤 3 秒", 1.6)
        elif add.boss_add == "pillar":
            # 策划案 §12：只有**火焰**融掉冰柱才算破盾；物理/其他元素只是把冰柱打碎，
            # 冰环散开会掉护盾，但不给额外易伤窗口。
            if add.last_hit_element == "fire":
                boss.vulnerable_time = max(boss.vulnerable_time, 1.5)
                self._push_toast("冰柱火融：贤者破盾 1.5 秒", 1.6)
            else:
                self._push_toast("冰柱崩碎（非火焰）：冰环散开，但没破盾", 1.8)
        elif add.boss_add == "pipe":
            # 策划案 §12：冷却蒸汽让熔炉守卫过热硬直 2 秒（不攻击、可全力输出）
            boss.boss_state = "stun"
            boss.boss_stun = 2.0
            boss.boss_windup = 0.0
            self._push_toast("管线破裂：熔炉守卫过热硬直 2 秒", 1.8)

    def _spawn_minions(self, source: "Enemy", count: int) -> None:
        """孵化囊投放幼体：受本房存活上限与刷怪预算约束，不会无限铺。"""
        for _ in range(max(0, count)):
            if len(self._live_enemies()) >= self._alive_limit:
                break
            offset = pygame.Vector2(self._upgrade_rng.uniform(-24, 24),
                                    self._upgrade_rng.uniform(-24, 24))
            spawn = pygame.Vector2(source.x + offset.x, source.y + offset.y)
            minion = Enemy(spawn.x, spawn.y, health=14.0, radius=5, speed=52.0,
                           kind="swarm")
            minion.summoned = True
            minion.spawn_anim = ELITE_SPAWN_ANIM * 0.5
            self._enemies.append(minion)
            self._impact_pulses.append(ImpactPulse(spawn, max_radius=14,
                                                   color=(150, 226, 120)))

    def _update_enemy_projectiles(self, dt: float) -> None:
        alive: list[EnemyProjectile] = []
        player_position = pygame.Vector2(self._player.x, self._player.y)
        region_now = self._enemy_region()
        for projectile in self._enemy_projectiles:
            projectile.region = region_now
            projectile.update(dt, player_position)
            # 敌方子弹同样被障碍物拦截
            if self._bullet_blocked(projectile.position):
                continue
            stand = self._mirror_stand
            if (stand is not None and float(stand["charge"]) <= 0
                    and projectile.ratio <= 0
                    and stand["rect"].collidepoint(projectile.position)):
                # 提案 §13.10-B 镜台：正面拦截并反射第一枚普通弹，之后每 4 秒充能
                stand["charge"] = MIRROR_STAND_CHARGE
                stand["flash"] = 0.12
                projectile.velocity = -projectile.velocity * 0.9
                self._impact_pulses.append(ImpactPulse(projectile.position.copy(),
                                                       max_radius=18,
                                                       color=(200, 170, 255)))
                alive.append(projectile)
                continue
            if (float(self._item_effects.get("block_projectile", 0)) > 0
                    and not self._aegis_block_used
                    and projectile.ratio <= 0
                    and projectile.position.distance_squared_to(player_position)
                    <= AEGIS_BLOCK_RADIUS ** 2):
                # 提案 §13.10-B 圣盾碎片：每房挡下第一枚可见弹幕，并把它弹开
                self._aegis_block_used = True
                projectile.velocity = -projectile.velocity * 0.6
                self._impact_pulses.append(ImpactPulse(projectile.position.copy(),
                                                       max_radius=20,
                                                       color=(180, 220, 255)))
                self._push_toast("圣盾碎片：挡下一枚弹幕", 1.4)
                alive.append(projectile)
                continue
            if (self._phase_through_time <= 0
                    and projectile.position.distance_squared_to(player_position)
                    <= (projectile.radius + self._player.radius) ** 2):
                if projectile.ratio > 0:
                    # 按最大生命比例结算的首领弹体：不吃「早期敌人伤害下调」系数
                    self._damage_player(self._player.max_health * projectile.ratio,
                                        projectile.position, ignore_early_scale=True)
                else:
                    self._damage_player(projectile.damage, projectile.position)
                continue
            if self._room.bounds.inflate(20, 20).collidepoint(projectile.position):
                alive.append(projectile)
        # 提案 §2：战场同时弹体上限（普通 48 / 精英 64 / 首领 72）。
        # 超限时优先清掉「低威胁慢弹」，让快弹/瞄准弹保留。
        cap = self._projectile_cap()
        if len(alive) > cap:
            alive.sort(key=lambda bullet: bullet.velocity.length(), reverse=True)
            alive = alive[:cap]
        self._enemy_projectiles = alive

    def _projectile_cap(self) -> int:
        """本房允许的同时敌方弹体上限（提案 §2）。"""
        kind = self._route.current.kind
        if kind in (RoomKind.MINIBOSS, RoomKind.FINAL_BOSS):
            return PROJECTILE_CAPS["boss"]
        if kind is RoomKind.ELITE:
            return PROJECTILE_CAPS["elite"]
        return PROJECTILE_CAPS["battle"]

    def _update_ground_strikes(self, dt: float) -> None:
        active: list[GroundStrike] = []
        player_position = pygame.Vector2(self._player.x, self._player.y)
        for strike in self._ground_strikes:
            strike.update(dt)
            if strike.warning_time <= 0 and not strike.resolved:
                if strike.kind == "portal":
                    free_slots = max(0, self._alive_limit - len(self._enemies))
                    for index in range(min(3, free_slots)):
                        offset = pygame.Vector2(10, 0).rotate(index * 120)
                        minion = Enemy(strike.position.x + offset.x, strike.position.y + offset.y,
                                       health=6, radius=3, speed=90.0, kind="swarm")
                        minion.summoned = True
                        self._enemies.append(minion)
                        self._total_enemies += 1
                elif strike.position.distance_to(player_position) <= strike.radius + self._player.radius:
                    if strike.ratio > 0:
                        self._damage_player(self._player.max_health * strike.ratio,
                                            strike.position, ignore_early_scale=True)
                    else:
                        self._damage_player(strike.damage, strike.position)
                strike.resolved = True
            if strike.warning_time > -0.2:
                active.append(strike)
        self._ground_strikes = active

    def _pick_spawn_point(self, min_gap: float = 24.0) -> tuple[float, float]:
        """在房间四周边缘随机取一个刷新点，并与已有点保持最小间距。

        优先避开玩家附近（不要让怪贴脸刷出），并避开障碍。
        """
        bounds = self._room.bounds
        margin = 18
        player_pos = pygame.Vector2(self._player.x, self._player.y)
        taken = [pygame.Vector2(enemy.x, enemy.y) for enemy in self._enemies]
        taken += [pygame.Vector2(*slot) for slot in self._spawn_reserved]
        best: tuple[float, float] = (float(bounds.left + margin), float(bounds.top + margin))
        best_score = -1.0
        for _ in range(24):
            edge = self._upgrade_rng.randrange(4)
            if edge == 0:      # 上边
                x = self._upgrade_rng.uniform(bounds.left + margin, bounds.right - margin)
                y = bounds.top + margin
            elif edge == 1:    # 下边
                x = self._upgrade_rng.uniform(bounds.left + margin, bounds.right - margin)
                y = bounds.bottom - margin
            elif edge == 2:    # 左边
                x = bounds.left + margin
                y = self._upgrade_rng.uniform(bounds.top + margin, bounds.bottom - margin)
            else:              # 右边
                x = bounds.right - margin
                y = self._upgrade_rng.uniform(bounds.top + margin, bounds.bottom - margin)
            point = pygame.Vector2(x, y)
            if self._room.obstacles and any(
                    obstacle.inflate(24, 24).collidepoint(x, y) for obstacle in self._room.obstacles):
                continue
            score = min((point.distance_to(other) for other in taken), default=999.0)
            # 离玩家太近要扣分，避免贴脸
            if point.distance_to(player_pos) < 60:
                score *= 0.3
            if score > best_score:
                best_score = score
                best = (x, y)
            if score >= min_gap:
                break
        # 采样没找到足够空的点（小房间挤满时）：在房间内随机找一个，并按最小间距推开
        if best_score < min_gap:
            for _ in range(12):
                x = self._upgrade_rng.uniform(bounds.left + margin, bounds.right - margin)
                y = self._upgrade_rng.uniform(bounds.top + margin, bounds.bottom - margin)
                if self._room.obstacles and any(
                        obstacle.inflate(20, 20).collidepoint(x, y)
                        for obstacle in self._room.obstacles):
                    continue
                point = pygame.Vector2(x, y)
                others = taken + [pygame.Vector2(*slot) for slot in self._spawn_reserved]
                if min((point.distance_to(other) for other in others), default=999.0) >= min_gap * 0.6:
                    return (x, y)
        return best




    def _update_spawns(self, dt: float) -> None:
        # 双保险：非战斗房永不刷怪
        if self._route.current.kind not in BATTLE_KINDS:
            return
        if self._enemies_to_spawn <= 0 or len(self._enemies) >= self._alive_limit:
            return
        self._spawn_timer -= dt
        if self._spawn_timer > 0:
            return
        # 刷怪位置：沿房间四周随机取点，不再用固定 5 个点（之前会让怪全挤在一处）。
        # 同波内刻意错开，避免叠在一起。
        count = min(5 + min(self._room_number // 4, 3), self._alive_limit - len(self._enemies), self._enemies_to_spawn)
        self._spawn_reserved: list[tuple[float, float]] = []
        spawn_slots = []
        for _ in range(count):
            slot = self._pick_spawn_point(min_gap=30.0)
            self._spawn_reserved.append(slot)
            spawn_slots.append(slot)
        self._spawn_reserved = []
        for slot in range(count):
            x, y = spawn_slots[slot]
            kind = self._roll_enemy_kind()
            health, growth, radius, speed, _weight, _min_area = ENEMY_PROFILE[kind]
            speed_scale = self._enemy_speed_scale()
            enemy = Enemy(float(x), float(y), health=health + growth * self._room_number,
                          radius=radius, speed=speed * speed_scale, kind=kind)
            enemy.attack_rate = float(getattr(self, "_enemy_attack_rate", 1.0))
            self._note_elite_tip(enemy)
            # 精英（带词缀）出现规则（玩家口径）：
            # ① 普通战斗房：越过 ELITE_NORMAL_ROOM_FROM_BATTLE 战之后，按小概率刷；
            # ② 精英房：高概率刷，其余仍是普通小怪（不是全员精英，保留节奏感）。
            elite_room = (self._route.current.kind is RoomKind.ELITE
                          and not self._is_early_game())
            if elite_room:
                roll_elite = self._upgrade_rng.random() < ELITE_CHANCE_ELITE_ROOM
            else:
                roll_elite = (self._room_number >= ELITE_NORMAL_ROOM_FROM_BATTLE
                              and self._upgrade_rng.random() < ELITE_CHANCE_NORMAL_ROOM)
            if roll_elite:
                picked = [self._upgrade_rng.choice(tuple(ENEMY_AFFIXES))]
                # 精英房有 25% 概率叠第二个词缀（词缀组合）。
                if elite_room and self._upgrade_rng.random() < ELITE_SECOND_AFFIX_CHANCE:
                    extra = [affix for affix in ENEMY_AFFIXES if affix not in picked]
                    if extra:
                        picked.append(self._upgrade_rng.choice(extra))
                # 过期档案（提案 §13.5）：跳过的档案选项会让下一只精英带抗性
                if self._expired_archive_skips > 0 and "armored" not in picked:
                    picked.append("armored")
                    self._expired_archive_skips -= 1
                attack_rate = enemy.attack_rate
                enemy = Enemy(enemy.x, enemy.y, health=enemy.max_health,
                              radius=enemy.radius, speed=enemy.base_speed,
                              kind=enemy.kind, affixes=tuple(picked))
                enemy.attack_rate = attack_rate     # 重建实例别把攻速加成丢了
                self._note_elite_tip(enemy)
            # 早期阶段敌人生命下调（对词缀重建后的实例也要生效）
            scale = getattr(self, "_enemy_health_scale", 1.0)
            if scale != 1.0:
                enemy.health = max(1.0, enemy.health * scale)
                enemy.max_health = max(1.0, enemy.max_health * scale)
            self._enemies.append(enemy)
            # 美术清单 §10：敌潮入口特效 —— 用户反馈「太夸张、后期糊屏」，所以：
            # ① 同屏最多 ENTRY_CRACK_MAX 道；② 场上怪多时不画；③ 出生点离玩家太远不画。
            self._spawn_entry_crack(enemy)
            self._seen_enemy_kinds.add(enemy.kind)
            self._enemies_to_spawn -= 1
            self._spawn_index += 1
        self._spawn_timer = self._spawn_interval

    def _kill_reward(self, enemy: "Enemy", summoned: bool = False) -> tuple[int, int]:
        """单只敌人的经验/金币产出（提案 §3：按每房预算摊分，不按怪物数量滚雪球）。"""
        credit = max(1, int(getattr(self, "_room_kill_credit", 1)))
        exp_share = float(getattr(self, "_room_exp_budget", 0)) / credit
        gold_share = float(getattr(self, "_room_gold_budget", 0)) / credit
        if summoned:
            # 召唤/分裂体：10% 经验、不给金币，也不消耗本房预算
            return max(1, round(exp_share * 0.10)), 0
        exp_share *= self._curse_mult("experience")
        # 已发出的整数部分从预算里扣掉，避免四舍五入后总量漂移
        self._exp_budget_left -= exp_share
        self._gold_budget_left -= gold_share
        exp_amount = max(1, round(exp_share))
        gold_amount = max(0, round(gold_share))
        return exp_amount, gold_amount

    def _alive_threat_count(self) -> int:
        """当前场上的高威胁攻击源数量（提案 §2 的槽位口径）。"""
        return sum(1 for enemy in self._enemies
                   if enemy.health > 0 and enemy.kind in HIGH_THREAT_KINDS)

    def _roll_enemy_kind(self) -> str:
        """按区域与难度进度抽敌种（§7 扩充名录后不再用固定取模阶梯）。

        权重来自 ENEMY_PROFILE；出现区域下限保证深层才见得到重装/阵地型，
        早期阶段（未过第一个商人）只出轻装，避免开局被重装堵死。
        """
        area = int(getattr(self._route.current, "area", 1))
        battle = max(1, self._room_number)
        # 1–2 战只出轻装（提案 §2：教学一类攻击）；之后按档位放开重装/特殊敌种
        early = battle <= 2
        # 高威胁攻击源受槽位限制（提案 §2）：槽位满了就不再抽高威胁敌种
        threat_full = self._alive_threat_count() >= self._threat_slots
        progress = min(1.0, (battle - 1) / 20.0)
        pool: list[tuple[str, float]] = []
        for kind, (_health, _growth, _radius, _speed, weight, min_area) in ENEMY_PROFILE.items():
            if min_area > area:
                continue
            if early and kind in HEAVY_KINDS:
                continue
            if threat_full and kind in HIGH_THREAT_KINDS:
                continue
            # 越往后重装/特殊敌种的权重越接近档案值
            effective = weight if kind == "swarm" else weight * (0.45 + 0.55 * progress)
            if effective > 0:
                pool.append((kind, effective))
        if not pool:
            return "swarm"
        total = sum(weight for _kind, weight in pool)
        roll = self._upgrade_rng.random() * total
        for kind, weight in pool:
            roll -= weight
            if roll <= 0:
                return kind
        return pool[-1][0]

    def _is_early_game(self) -> bool:
        """是否仍处于早期阶段（还没经过第一个商人房）。

        早期阶段战斗房大幅削弱：敌人更少、更慢聚拢、血量更低，
        让玩家在拿到第一批武器/道具前不至于被数量压死。
        """
        return not self._merchant_passed

    def _snail_slow_factor(self) -> float:
        """§7 霜壳蜗牛：附近有蜗牛时玩家移速乘一个固定系数。"""
        player_position = pygame.Vector2(self._player.x, self._player.y)
        for enemy in self._enemies:
            if (enemy.kind == "snail"
                    and enemy.position.distance_squared_to(player_position)
                    <= SNAIL_AURA_RADIUS ** 2):
                return SNAIL_SLOW_FACTOR
        return 1.0

    @staticmethod
    def _tide_profile(battle: int) -> tuple[int, int, int, int]:
        """战斗序号 →（普通房出生数, 同屏软上限, 高威胁槽位, 精英房出生数）。

        提案 §2 的目标表：数量在 21 战后封顶，压力改由招式组合承担。
        """
        for limit, spawn, cap, threat, elite in TIDE_TABLE:
            if battle <= limit:
                return spawn, cap, threat, elite
        return TIDE_TABLE[-1][1], TIDE_TABLE[-1][2], TIDE_TABLE[-1][3], TIDE_TABLE[-1][4]

    @staticmethod
    def _difficulty_phase(battle: int) -> tuple[float, float]:
        """战斗序号 →（生命倍率, 伤害倍率），按提案 §2 的五段阶梯。"""
        for limit, health, damage in DIFFICULTY_PHASES:
            if battle <= limit:
                return health, damage
        return DIFFICULTY_PHASES[-1][1], DIFFICULTY_PHASES[-1][2]

    def _note_elite_tip(self, enemy: "Enemy") -> None:
        """第一次刷出精英时提示一次它的标记含义（不重复打扰）。"""
        if not enemy.affixes or getattr(self, "_elite_tip_shown", False):
            return
        self._elite_tip_shown = True
        self._push_toast("精英怪：金色外框+王冠，血更厚、带词缀（图中徽记）", 3.0)

    def _player_power_index(self) -> float:
        """玩家当前强度指数 0–1：锻造等级 + 道具数量 + 已装武器数。

        用途：敌人强度跟着「玩家变强了多少」走（成长锚定），
        这样「四把未升级武器 + 几件分裂道具」也不能一路平推。
        """
        forge = min(20, sum(self._forged_levels)) / 20.0
        items = min(8, len(self._items)) / 8.0
        slots = sum(1 for weapon_id in self._slot_weapon_ids if weapon_id) / 4.0
        return max(0.0, min(1.0, 0.45 * forge + 0.35 * items + 0.20 * slots))

    def _power_health_bonus(self) -> float:
        """玩家强度带来的敌人血量补正（最多 +80%）。"""
        return 0.80 * self._player_power_index()

    def _power_damage_bonus(self) -> float:
        """玩家强度带来的敌人伤害补正（最多 +40%）。"""
        return 0.40 * self._player_power_index()

    def _enemy_speed_scale(self) -> float:
        """前期敌人移速系数（敌人和玩家同速时，低 DPS 期几乎无法走位）。"""
        battle = max(1, self._room_number)
        if battle <= 2:
            return 0.85
        if battle <= 5:
            return 0.92
        return 1.0

    def _attack_rate_bonus(self) -> float:
        """敌人攻击频率倍率：最多比基准快 8%（提案 §2 的硬上限）。"""
        battle = max(1, self._room_number)
        return 1.0 + min(MAX_ENEMY_ATTACK_SPEED_BONUS, 0.005 * max(0, battle - 4))

    def _room_budget(self, kind: RoomKind) -> tuple[int, int]:
        """本房的经验 / 金币预算（提案 §3：怪物数量不再线性决定总收益）。"""
        key = {RoomKind.ELITE: "elite", RoomKind.MINIBOSS: "miniboss",
               RoomKind.FINAL_BOSS: "final_boss"}.get(kind, "battle")
        exp_min, exp_max, gold_min, gold_max = ROOM_BUDGETS[key]
        # 每 5 战 +5%，20 战封顶 1.2 倍
        steps = min(20, max(0, self._room_number - 1)) // 5
        multiplier = min(BUDGET_CAP_MULTIPLIER, 1.0 + BUDGET_STEP_PER_5_BATTLES * steps)
        exp = self._upgrade_rng.randint(exp_min, exp_max)
        gold = self._upgrade_rng.randint(gold_min, gold_max)
        return max(1, round(exp * multiplier)), max(1, round(gold * multiplier))

    @staticmethod
    def _enemy_budget(room_number: int) -> int:
        """单房敌人出生数（提案 §2 的分阶段目标表，21 战后封顶）。"""
        return GameApp._tide_profile(room_number)[0]

    def resolve_item_id(self, item_id: str) -> str:
        """退役道具映射到「主留ID」（§13.10-A）；正式池里的 ID 原样返回。"""
        seen: set[str] = set()
        while item_id in self._retired_merge and item_id not in seen:
            seen.add(item_id)
            mapped = self._retired_merge.get(item_id, "")
            if not mapped or mapped == item_id:
                break
            item_id = mapped
        return item_id

    def _kill_burst_best_ratio(self) -> float:
        """提案 §13.8.3：击杀爆发只取拥有的最高一档（按该道具稀有度），不线性求和。"""
        best = 0.0
        for item_id in self._items:
            definition = self._item_defs.get(item_id, {})
            effects = definition.get("effects", {})
            if isinstance(effects, dict) and "kill_burst" in effects:
                best = max(best, KILL_BURST_TIERS.get(
                    str(definition.get("rarity", "common")), KILL_BURST_TIERS["common"]))
        return best

    def _quality_weights(self, base: dict[str, int]) -> dict[str, int]:
        """按「当前打到第几间房」抬高高品质权重（玩家要求：层级越高品质越高）。

        做法：高品质（rare/epic/legendary）每 8 间房 +1 档权重，
        普通/罕见按同比例下调，保持权重和不变，避免出现「只出传说」。
        """
        tier = max(0, self._room_number // 8)      # 0,1,2,3...
        if tier <= 0:
            return dict(base)
        weights = dict(base)
        boost = min(3, tier)                       # 最多抬 3 档
        weights["rare"] = weights.get("rare", 0) + boost * 3
        weights["epic"] = weights.get("epic", 0) + boost * 2
        weights["legendary"] = weights.get("legendary", 0) + boost
        # 从普通/罕见里扣掉同样多，保持总量不变
        drain = boost * 6
        common = weights.get("common", 0)
        take_common = min(common, drain)
        weights["common"] = common - take_common
        weights["uncommon"] = max(1, weights.get("uncommon", 0) - (drain - take_common))
        return weights

    def _roll_weapon_id(self) -> str:
        """按稀有度权重抽一把已解锁的武器。"""
        weights = self._quality_weights(
            {"common": 55, "uncommon": 26, "rare": 13, "epic": 6, "legendary": 2})
        candidates = []
        for weapon_id, definition in self._weapon_defs.items():
            if self._unlocked_weapons and weapon_id not in self._unlocked_weapons:
                continue
            weight = weights.get(str(definition.get("rarity")), 0)
            if weight > 0:
                candidates.append((weapon_id, weight))
        if not candidates:
            return ""
        ids = [item[0] for item in candidates]
        ws = [item[1] for item in candidates]
        return self._upgrade_rng.choices(ids, weights=ws, k=1)[0]

    def _roll_item_of_rarity(self, rarity: str) -> str:
        """按指定稀有度抽一件未持有的道具（抽不到就返回空串）。"""
        pool = [item_id for item_id, definition in self._item_defs.items()
                if definition.get("rarity") == rarity and item_id not in self._items]
        if not pool:
            return ""
        return self._upgrade_rng.choice(pool)

    def _item_display_name(self, item_id: str) -> str:
        definition = self._item_defs.get(item_id, {})
        return str(definition.get("name", item_id))

    def _roll_item_id(self) -> str:
        """Roll rarity first, then choose uniformly within the available tier."""
        weights = self._quality_weights(
            {"common": 60, "uncommon": 27, "rare": 10, "epic": 3, "legendary": 1})
        by_rarity: dict[str, list[str]] = {}
        for item_id, definition in self._item_defs.items():
            rarity = definition.get("rarity")
            if rarity in weights:
                by_rarity.setdefault(str(rarity), []).append(item_id)
        available = [rarity for rarity, weight in weights.items() if weight > 0 and by_rarity.get(rarity)]
        if not available:
            return self._upgrade_rng.choice(tuple(self._item_defs))
        rarity = self._upgrade_rng.choices(available, weights=[weights[item] for item in available], k=1)[0]
        return self._upgrade_rng.choice(by_rarity[rarity])

    @staticmethod
    def _alive_cap(room_number: int) -> int:
        """同屏软上限（提案 §2：8 / 10 / 12 / 14 / 16 封顶）。"""
        return GameApp._tide_profile(room_number)[1]

    @staticmethod
    def _spawn_rate(room_number: int) -> float:
        """刷怪间隔（秒）：越小越快。前期更慢，后期逐步加快。"""
        return max(0.26, 0.55 - (room_number - 1) * 0.020)

    def _build_loot_summary(self) -> list[str]:
        """生成「本关所得」的文本汇总；没有所得时返回空表。"""
        items = [str(name) for name in self._room_loot.get("items", [])]
        gold = int(self._room_loot.get("gold", 0))
        exp = int(self._room_loot.get("exp", 0))
        materials = [str(name) for name in self._room_loot.get("materials", [])]
        if not items and not materials and gold <= 0 and exp <= 0:
            return []
        lines = [f"第 {self._room_number} 间结算"]
        if items:
            lines.append("道具：" + "、".join(items[:4]) + ("…" if len(items) > 4 else ""))
        if materials:
            lines.append("材料：" + "、".join(materials[:3]))
        if gold:
            lines.append(f"金币 +{gold}")
        if exp:
            lines.append(f"经验 +{exp}")
        lines.append("按任意键继续")
        return lines

    # ---- 下一房可选（玩家要求：不要只显示下一关类型，要能自己选）----
    def _route_choice_options(self) -> list[tuple[str, str]]:
        """当前可以换成哪些房型；强制节点（区末休息/首领/收尾序列）不给选。"""
        if self._route.finished:
            return []
        index = self._route.index + 1
        if index >= len(self._route.nodes):
            return []
        node = self._route.nodes[index]
        if getattr(node, "forced", False):
            return []
        names = dict(ROOM_KIND_NAMES)
        if node.kind in BATTLE_KINDS:
            # 战斗类之间互换：普通战斗 / 精英（精英要等首个商人房之后）
            options: list[tuple[str, str]] = [("battle", names.get("battle", "普通战斗"))]
            if not self._is_early_game():
                options.append(("elite", names.get("elite", "精英战斗")))
            options.append(("event", names.get("event", "事件房")))
            return options
        return [(kind, names.get(kind, kind))
                for kind in ("reward", "rest", "forge", "merchant", "event")]

    def _open_route_choice(self) -> bool:
        """清场后按 E：如果能选下一房，就先弹选择面板。"""
        options = self._route_choice_options()
        if len(options) < 2:
            return False
        self._route_choice_options_cache = options
        self._route_choice = 0
        return True

    def _confirm_route_choice(self, index: int) -> None:
        """把下一节点的房型换成玩家选的那个，然后照常推进。"""
        options = self._route_choice_options_cache
        if not options:
            return
        chosen_kind = options[max(0, min(index, len(options) - 1))][0]
        node = self._route.nodes[self._route.index + 1]
        if not getattr(node, "forced", False):
            node.kind = chosen_kind
        self._route_choice_options_cache = []
        self._route_choice = -1
        self._enter_next_room()

    def _enter_next_room(self) -> None:
        """沿路线推进到下一个节点，并按房间类型准备本房。"""
        if self._route.finished:
            if not self._run_victory:
                self._run_victory = True
                self._finish_run(victory=True)
            return
        # 传送时先展示上一关的所得（试玩反馈：传送期间显示本关所得）
        # 注意：展示后立刻把所得清空，否则关掉面板再进会重复弹出（死循环）
        summary = self._build_loot_summary()
        if summary:
            self._loot_panel = True          # 结算走图形面板（图标 + 文本介绍）
            self._loot_cursor = 0
            self._pending_room_transition = True
            self._room_panel_title = "本关结算"
            self._room_panel_lines = summary
            self._room_panel_pending = True
            return
        # 传送时结算：先把排队的升级选完，再换房（不打断战斗）
        if self._queued_level_ups and not self._upgrade_pending:
            self._pending_room_transition = True
            self._show_next_upgrade()
            if self._upgrade_pending:
                return
        self._pending_room_transition = False
        self._route.mark_cleared()
        node = self._route.advance()
        self._room_number += 1
        self._room_loot = {"items": [], "gold": 0, "exp": 0, "entries": []}
        self._room_cleared = False
        self._enemies.clear()
        self._projectiles.clear()
        self._enemy_projectiles.clear()
        self._ground_strikes.clear()
        self._special_casts.clear()
        self._special_markers.clear()
        self._lane_sweeps.clear()
        self._skyfall_shells.clear()
        self._elemental_grounds.clear()
        self._player.x = self._room.bounds.centerx
        self._player.y = self._room.bounds.centery

        # 先落盘再结算：存档代表「本房开始前」，中断恢复时重进本房，
        # 本房的奖励/锻造/商人不会因为恢复而重复结算。
        self._has_run_snapshot = True
        self._save_progress()
        # 统一走 _prepare_current_route_room：功能房会先清空刷怪预算再结算
        self._prepare_current_route_room()

    def _ensure_nav(self) -> None:
        """每帧同步一次寻路网格。

        障碍会变（换房重建、演示脚本清空障碍、道具投影掩体墙），所以这里按
        「房间 + 障碍」的签名自动判断要不要重建；同时重置本帧的重算预算。

        伤害性地形（岩浆裂池）在「预警 / 活跃」阶段也算不可走：
        以前怪会直接踩进岩浆里，玩家看着就觉得它「不怕死」。预警阶段就绕开，
        玩家也能借地形把怪逼到一边。
        """
        blockers: list[pygame.Rect] = list(self._room.obstacles)
        for hazard in getattr(self, "_terrain_hazards", ()):
            if str(hazard.get("phase", "")) in ("warn", "active"):
                rect = hazard.get("rect")
                if isinstance(rect, pygame.Rect):
                    blockers.append(rect)
        self._nav.sync(self._room.bounds, blockers)
        self._room.nav = self._nav

    def _prepare_battle_room(self, node) -> None:
        """战斗类房间：按房型给敌群预算与首领。"""
        effective_kind = node.kind
        # 精英房只在「第一次遇到商人房之后」才真正生效：
        # 早期阶段按普通战斗处理（不加强度、不出词缀），路线本身不变。
        if effective_kind is RoomKind.ELITE and self._is_early_game():
            effective_kind = RoomKind.BATTLE
        # 提案 §2：规模直接取分阶段目标表，不再「基数 × 早期系数」叠两层。
        spawn, cap, threat_slots, elite_spawn = self._tide_profile(self._room_number)
        if effective_kind is RoomKind.ELITE:
            budget = elite_spawn
            alive = cap + 2
        elif effective_kind is RoomKind.MINIBOSS:
            budget = int(spawn * 1.3)
            alive = cap
        elif effective_kind is RoomKind.FINAL_BOSS:
            budget = int(spawn * 1.5)
            alive = cap
        else:
            budget = spawn
            alive = cap
        spawn_interval = self._spawn_rate(self._room_number)
        self._total_enemies = max(1, int(budget))
        self._enemies_to_spawn = self._total_enemies
        self._alive_limit = max(1, int(alive))
        self._spawn_interval = spawn_interval
        # 高威胁攻击源槽位（提案 §2）：追踪/锁定/冲锋/自爆/地面持续/强制位移
        # 都由槽位管，不同时铺满；构筑吃过亏时下一房自动少给一格。
        self._threat_slots = max(0, threat_slots + self._threat_slot_adjust)
        self._threat_slot_adjust = 0
        # 难度按战斗序号分阶段（生命/伤害两条独立曲线）
        health_scale, damage_scale = self._difficulty_phase(self._room_number)
        # 玩家越强，敌人越硬（成长锚定，不随时间）
        self._enemy_health_scale = health_scale * (1.0 + self._power_health_bonus())
        self._enemy_damage_scale = (damage_scale * ENEMY_DAMAGE_BASE_SCALE
                                    * (1.0 + self._power_damage_bonus()))
        self._enemy_attack_rate = self._attack_rate_bonus()
        # 本房资源预算：经验/金币不再由怪物数量线性决定（提案 §3）
        self._room_exp_budget, self._room_gold_budget = self._room_budget(effective_kind)
        self._exp_budget_left = float(self._room_exp_budget)
        self._gold_budget_left = float(self._room_gold_budget)
        self._room_kill_credit = max(1, self._total_enemies)
        # 每个战斗房重置「本房回血预算」
        self._room_healed = 0.0
        self._room_heal_capped = False
        # 进战斗房先安静一小段（玩家反馈：一进门就开刷太突然）
        self._spawn_timer = ROOM_SPAWN_GRACE
        self._spawn_index = 0
        self._room_elapsed = 0.0
        # 进战斗房必须重置清场标记：否则传送门会在有敌人时提前出现
        self._room_cleared = False
        self._hourglass_paid = False
        self._portal_anim = 0.0
        if effective_kind in (RoomKind.MINIBOSS, RoomKind.FINAL_BOSS):
            # §8.2 C22 破碎护符：首领战开始时护盾清零
            if has_hook(self._curses, "broken_talisman"):
                self._player.shield = 0.0
            # 首领：高生命、低移速、标记 is_boss 以启用首领限定规则。
            boss_health = 1500.0 if node.kind is RoomKind.MINIBOSS else 3800.0
            # 首领同样吃分阶段倍率 + 玩家强度补正
            boss_health *= self._enemy_health_scale
            # 附录清单 §14：首领必须用专属剪影，禁止放大普通怪
            boss_sprite = self._pick_boss_sprite(node.kind)
            # 提案 §14.1：小首领巡航移速 = 玩家基础移速的 0.80 倍（0.72–0.88 区间）。
            # 以前 speed=9 只有玩家的 1/10，首领根本追不上人，只能当靶子。
            boss_speed = self.config.player_speed * 0.80
            self._enemies.append(Enemy(self._room.bounds.centerx, self._room.bounds.top + 40,
                                       health=boss_health, radius=14, speed=boss_speed,
                                       kind="brute", is_boss=True,
                                       boss_sprite=boss_sprite))
        # §8.2 C18 裂隙疤痕：每房随机布置一道会伤人的裂隙
        self._rift_hazards = []
        self._rift_timer = RIFT_SCAR_TICK
        if has_hook(self._curses, "rift_scar"):
            bounds = self._room.bounds.inflate(-60, -60)
            self._rift_hazards.append({
                "position": pygame.Vector2(
                    self._upgrade_rng.randrange(bounds.left, bounds.right),
                    self._upgrade_rng.randrange(bounds.top, bounds.bottom)),
                "timed": 0.0,
            })
        self._spores.clear()
        self._chain_lines.clear()
        self._shadow_swap_used = False
        # 炉边矮灵（美术清单 §9）：每房开始给一把武器敲上临时模块（本房 +15% 伤害）
        self._forge_spirit_slot = -1
        if float(self._item_effects.get("forge_spirit", 0)) > 0:
            loaded = [index for index in range(4) if self._slot_weapon_ids[index]]
            if loaded:
                slot = self._upgrade_rng.choice(loaded)
                weapon = self._slot_weapons[slot]
                weapon.damage *= 1.15
                self._forge_spirit_slot = slot
                self._push_toast(
                    f"炉边矮灵：{self._weapon_defs.get(self._slot_weapon_ids[slot], {}).get('name', '')}"
                    f" 本房伤害 +15%",
                    2.2)
        # 掩体投影仪：进房投出一段墙（先虚线 0.25 秒后实体化，这里直接给 8 秒存活）
        self._cover_wall = None
        if float(self._item_effects.get("cover_projector", 0)) > 0:
            bounds = self._room.bounds
            wall_rect = pygame.Rect(bounds.centerx - 24, bounds.top + 70, 48, 12)
            self._cover_wall = {"rect": wall_rect, "timer": 8.0}
        # 盾菇孢子：每房长出 1–3 颗盾菇
        self._shield_spores = []
        self._shield_spore_used = 0
        spore_count = max(0, min(3, int(self._item_effects.get("shield_spore", 0))))
        for index in range(spore_count):
            self._shield_spores.append({
                "position": pygame.Vector2(self._room.bounds.centerx - 30 + index * 30,
                                           self._room.bounds.bottom - 60),
                "timer": 3.0 + index * 1.5,
                "mature": False,
            })
        # ---- 美术清单 §9 第五批：破片乌鸦 / 孢子温室 / 镜面堡垒 ----
        crow_count = min(int(self._item_effects.get("shrapnel_crow", 0)), 2)
        for index in range(crow_count):
            crow = Follower(
                position=pygame.Vector2(self._player.x - 20 - index * 10,
                                        self._player.y - 14 - index * 4),
                health=14.0, radius=3, attack_interval=1.3, range=150.0,
                damage=4.0 + 0.6 * self._room_number, speed=104.0,
                variant="crow", element=self._dominant_weapon_element())
            self._followers.append(crow)
            self._mark_deploy(crow, crow.position)
        self._greenhouse = None
        self._greenhouse_spore_timer = 0.0
        self._greenhouse_spores = []
        if float(self._item_effects.get("spore_greenhouse", 0)) > 0:
            bounds = self._room.bounds
            spot = pygame.Vector2(bounds.centerx + 54, bounds.top + 74)
            if self._bullet_blocked(spot, radius=12):
                spot = pygame.Vector2(bounds.centerx, bounds.top + 96)
            self._greenhouse = spot
            self._greenhouse_spore_timer = GREENHOUSE_SPORE_INTERVAL
            self._mark_deploy(spot, spot)
        self._mirror_bastion_panels = []
        if float(self._item_effects.get("mirror_bastion", 0)) > 0:
            bounds = self._room.bounds
            for index, offset in enumerate((-70, 70)):
                panel = pygame.Rect(0, 0, BASTION_PANEL_W, BASTION_PANEL_H)
                panel.center = (bounds.centerx + offset, bounds.top + 52 + index * 6)
                self._mirror_bastion_panels.append({"rect": panel, "flash": 0.0})
        self._heal_hive_timer = HEAL_HIVE_INTERVAL
        self._heal_hive_used = 0
        self._shield_ward_cooldown = 0.0
        self._heal_on_kill_room = 0.0
        self._heal_on_kill_second = 0.0
        self._heal_on_kill_tick = HEAL_ON_KILL_TICK
        self._kill_streak = 0
        self._kill_streak_heals = 0
        self._move_streak = 0.0
        self._weapon_idle = IDLE_WINDUP_IDLE
        self._coin_toss_used = 0
        self._spell_puddle_spawned = False
        self._ember_death_lines = 0
        self._phase_through_time = 0.0
        self._phase_through_used = 0
        self._burn_spread_used = False
        self._forge_slag_used = False
        self._dodge_fan_used = 0
        self._aegis_block_used = False
        self._cinder_shards_ready = 0.0
        self._low_hp_knock_used = False
        self._quiet_step_time = 0.0
        self._quiet_step_consumed = True
        self._turret_mark_target = None
        self._turret_mark_time = 0.0
        self._ash_crown_ready = 0
        self._ash_crown_used = 0
        self._blast_seeds = []
        self._gale_push_ready = 0.0
        self._gale_charge = 0.0
        self._gilded_choice_used = False
        self._lattice_lines = []
        self._scout_targets = self._pick_scout_targets() if self._item_effects.get("scout_bees", 0) > 0 else []
        self._discount_chip_used = False
        self._scope_magnet_time = 0.0
        self._mutable_spore = None
        self._mirror_stand = None
        self._scope_preview = None
        self._entry_cracks = []
        self._deploy_b_item_entities()
        self._roll_gambler_lock()
        self._select_glass_cannon_focus()
        self._supply_crate = None
        self._supply_crate_opened = False
        if float(self._item_effects.get("supply_drop", 0)) > 0:
            self._supply_crate = pygame.Vector2(self._room.bounds.centerx + 60,
                                                self._room.bounds.centery - 50)
            self._supply_crate_lands = 1.2
        self._prism_used = False
        self._tuning_used = False
        self._tuned_element = ""
        if float(self._item_effects.get("tuning_fork", 0)) > 0:
            # 元素调音叉：按「武器里出现最多的元素」定调（没有元素武器就不定调）
            self._tuned_element = self._dominant_weapon_element()
        self._mirrors = []
        if float(self._item_effects.get("mirror_array", 0)) > 0:
            for index in range(MIRROR_ARRAY_MAX):
                spot = pygame.Vector2(self._room.bounds.left + 70 + index * 140,
                                      self._room.bounds.bottom - 70)
                if self._bullet_blocked(spot, radius=8):
                    spot = pygame.Vector2(self._room.bounds.centerx,
                                          self._room.bounds.top + 70 + index * 40)
                self._mirrors.append({"position": spot, "angle": 45.0 * index,
                                      "used": False})
        self._beacon = None
        if float(self._item_effects.get("migration_beacon", 0)) > 0:
            # 迁徙信标：放在房间一角，附近敌人会被牵过去（每房一个）
            self._beacon = pygame.Vector2(self._room.bounds.centerx,
                                          self._room.bounds.top + 60)
        self._ember_marks.clear()
        self._frost_nets.clear()
        self._dash_mine_count = 0
        self._counter_core_used = 0
        self._counter_intercepts = 0
        self._repair_kit_used = 0
        self._repair_kit_timer = 0.0
        if self._price_coupon_marks > 0 and self._room_kind_is_battle():
            for _ in range(min(3, self._price_coupon_marks)):
                spot = self._open_spot_near_player(96.0)
                if spot is None:
                    break
                hunter = Enemy(spot.x, spot.y, health=60.0 + 8.0 * self._room_number,
                               radius=7, speed=64.0, kind="ranged")
                hunter.affixes = ["hunter"]
                hunter.spawn_anim = ELITE_SPAWN_ANIM
                self._enemies.append(hunter)
            self._push_toast(f"契券代价：{min(3, self._price_coupon_marks)} 名精英狙击者压境", 2.0)
            self._price_coupon_marks = 0
        self._spawn_terrain_hazards()
        # 道具「房间触发」：进房时部署一次（同一个道具一关只生效一次）
        self._deployed_this_room = set()
        self._deploy_room_summons()
        decoy_count = int(self._item_effects.get("decoy", 0))
        for _ in range(min(decoy_count, 2)):
            decoy = {
                "position": pygame.Vector2(self._room.bounds.centerx
                                           + self._upgrade_rng.randint(-70, 70),
                                           self._room.bounds.centery
                                           + self._upgrade_rng.randint(-50, 50)),
                "life": 12.0,
            }
            self._decoys.append(decoy)
            self._mark_deploy(decoy, decoy["position"])
        spore = float(self._item_effects.get("heal_spore", 0.0))
        if spore > 0:
            for _ in range(min(int(spore), MAX_HEAL_SPORES)):
                spore_point = pygame.Vector2(self._room.bounds.centerx,
                                             self._room.bounds.centery + 50)
                self._heal_spores.append(spore_point)
                self._mark_deploy(spore_point, spore_point)
        # 道具「爬行地雷」：每房补一枚（上限 MAX_MINES）
        for _ in range(min(int(self._item_effects.get("crawling_mine", 0)), MAX_MINES)):
            self._deploy_mine()
        # 道具「追火蜂巢」：每房放出 1 只蜂（蜂巢主机再多一只，上限 MAX_BEES）
        bee_count = min(int(self._item_effects.get("chase_bee", 0)), MAX_BEES)
        for index in range(bee_count):
            bee = Follower(
                position=pygame.Vector2(self._player.x + 24 + index * 8,
                                        self._player.y - 10 - index * 6),
                health=16.0, radius=3, attack_interval=0.95, range=124.0,
                damage=5.0 + 0.7 * self._room_number, speed=96.0,
                variant="bee", orbit_radius=26.0 + index * 7,
                orbit_angle=index * 2.0, orbit_speed=1.8,
                element=self._dominant_weapon_element())
            self._followers.append(bee)
            self._mark_deploy(bee, bee.position)
        drone_count = min(int(self._item_effects.get("collector_drone", 0)), 2)
        for index in range(drone_count):
            drone = Follower(
                position=pygame.Vector2(self._player.x - 26 - index * 8,
                                        self._player.y - 8),
                health=20.0, radius=3, attack_interval=99.0, range=0.0,
                damage=0.0, speed=110.0, variant="drone",
                orbit_radius=34.0 + index * 8, orbit_angle=3.0 + index * 1.6,
                orbit_speed=2.2)
            self._followers.append(drone)
            self._mark_deploy(drone, drone.position)
        # 诅咒「怨灵协议」：每房追加一名追猎者。
        if has_hook(self._curses, "wraith_pact"):
            for offset in range(2):
                self._enemies.append(Enemy(
                    self._room.bounds.left + 30 + offset * 20,
                    self._room.bounds.bottom - 30,
                    health=40.0 + 6.0 * self._room_number, radius=6, speed=58.0,
                    kind="leaper"))

    # 效果键 → 中文说明（用于道具完整介绍）
    EFFECT_LABELS = {
        "damage": "伤害", "attack_speed": "攻速", "move_speed": "移速",
        "max_health": "生命上限", "crit_chance": "暴击率", "crit_damage": "暴击伤害",
        "dodge_cooldown": "闪避冷却", "pickup_range": "拾取范围", "knockback": "击退",
        "element_power": "元素强度", "luck": "幸运", "pierce": "穿透",
        "split": "分裂弹", "homing": "追踪", "ricochet": "弹跳",
        "echo_pulse": "回声脉冲", "phase_burst": "闪避爆发", "kill_burst": "击杀爆炸",
        "hurt_thorns": "受击反伤", "gold_gain": "金币加成", "heal_on_kill": "击杀回血",
        "room_turret": "进房部署炮台", "heal_spore": "治疗孢子", "slow_on_hit": "命中减速",
        "burn_on_hit": "命中点燃", "explode_on_hit": "命中爆炸", "chain_hit": "命中连锁",
        "lifesteal": "命中吸血", "orbit_shard": "环绕碎片", "decoy": "诱饵",
        "slow_field": "减速场",
        "rune_tower": "符文塔", "repair_drone": "维修蜘蛛",
        "shadow_hound": "影犬契约", "crawling_mine": "爬行地雷",
        "chase_bee": "追火蜂", "collector_drone": "采集无人机",
        "overheat_mag": "过热弹仓", "repair_kit": "修复工具包",
        "dash_mine": "迁跃地雷图", "counter_core": "反相炮台核心",
        "wound_battery": "伤口电池",
        "ember_fuse": "余烬导火线", "frost_net": "冰棱捕网",
        "fault_javelin": "断层标枪", "returning_blade": "返刃轴承",
        "rail_calibrator": "轨道校准仪", "scavenger_echo": "拾荒者回声",
        "bullet_catcher": "弹幕捕手", "migration_beacon": "迁徙信标",
        "wall_nail": "凿壁钉", "spore_board": "孢子棋盘", "tuning_fork": "元素调音叉",
        "reaction_prism": "反应棱镜", "chain_etcher": "链路蚀刻器",
        "mirror_array": "小型镜阵", "tide_capacitor": "潮汐电容",
        "shadow_swapper": "影位交换器", "price_coupon": "代价契券",
        "expired_archive": "过期档案", "core_bond": "炉心债券",
        "shield_ward": "盾卫构件", "heal_hive": "治疗蜂箱",
        "supply_drop": "空投箱", "tracked_turret": "移动炮台底盘",
        "stationary_sentry": "静止哨兵", "forge_spirit": "炉边矮灵",
        "fault_cannon": "断层炮架", "cover_projector": "掩体投影仪",
        "shield_spore": "盾菇孢子", "shrapnel_crow": "破片乌鸦",
        "spore_greenhouse": "孢子温室", "mirror_bastion": "镜面堡垒",
        "twin_tower": "双生塔基", "nail_pin": "命中钉住", "armor_break": "近战破甲",
        "ranged_barrel": "远程强化", "melee_lifesteal": "近战回血",
        "kill_streak_heal": "连杀回血", "hunter_mark": "精英标记",
        "movement_pierce": "移动蓄势穿透", "idle_windup": "停火蓄势",
        "dodge_reload": "闪避装填", "coin_toss": "投币弹",
        "gold_loss_on_hit": "受击掉金币", "glass_cannon_focus": "单武器专精",
        "toxin_trail": "毒素拖痕", "storm_jump": "雷电跳跃",
        "crit_weak_point": "暴击破绽", "crit_illuminate": "暴击预兆",
        "crit_slow_bonus": "暴击减速", "gambler_lock": "赌徒锁槽",
        "reaction_explode": "反应爆燃", "spell_puddle": "施法水洼",
        "frost_reaction_explode": "冰反应爆裂", "ember_death_line": "燃烧死亡火线",
        "bounce_decay": "弹跳衰减", "pierce_needle": "穿透插针",
        "crit_windup_cut": "暴击削蓄力", "phase_through": "闪避穿越",
        "element_swap": "法术换相", "burn_spread": "火焰传播",
        "forge_slag": "炉渣币", "shield_pierce": "穿盾首击",
        "dodge_fan_shards": "闪避扇形碎片", "twin_mirror": "双生镜像",
        "element_swap_generic": "弹体换相", "gold_magnet": "金币自动吸取",
        "block_projectile": "挡弹", "cinder_shards": "受击碎片",
        "hook_snag": "钩挂减速", "low_hp_knockback": "残血重击退",
        "quiet_step": "静步锁定", "far_mark": "远程标记",
        "turret_mark": "炮台标记", "ash_crown_line": "击杀留火线",
        "blast_seed": "种子弹射", "ember_vein_mark": "燃烧引燃",
        "gale_push": "停下推波", "gilded_choice": "金币或材料",
        "lattice_line": "晶格连线", "scout_bees": "侦察蜂标记",
        "discount_chip": "折扣筹码", "scope_preview": "落点预览",
        "mirror_stand": "镜台反射", "mutable_spore": "可改造孢子",
        "thorn_pyre": "反应扩幅", "twin_sentry": "双管炮台",
        "vault_peek": "查看遮挡商品",
    }

    def _item_effect_text(self, item_id: str) -> list[str]:
        """把一件道具的 effects 翻译成可读的完整说明行。"""
        definition = self._item_defs.get(item_id, {})
        effects = definition.get("effects", {})
        if not isinstance(effects, dict) or not effects:
            return ["无额外效果"]
        lines: list[str] = []
        for key, value in effects.items():
            label = self.EFFECT_LABELS.get(str(key), str(key))
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                if key in ("damage", "attack_speed", "move_speed", "crit_chance",
                           "crit_damage", "element_power", "luck", "pickup_range",
                           "gold_gain", "dodge_cooldown"):
                    lines.append(f"{label} {'+' if value >= 0 else ''}{value:.0%}")
                elif key == "max_health":
                    lines.append(f"{label} {'+' if value >= 0 else ''}{value:.0f}")
                elif key in ("pierce", "split", "ricochet", "room_turret", "orbit_shard",
                             "decoy", "rune_tower", "repair_drone", "shadow_hound",
                             "crawling_mine", "chase_bee", "collector_drone",
                             "overheat_mag", "repair_kit", "dash_mine", "counter_core",
                             "ember_fuse", "frost_net", "fault_javelin", "returning_blade",
                             "rail_calibrator", "scavenger_echo", "bullet_catcher",
                             "migration_beacon", "wall_nail", "spore_board",
                             "tuning_fork", "reaction_prism", "chain_etcher",
                             "mirror_array", "tide_capacitor", "shadow_swapper",
                             "price_coupon", "expired_archive", "core_bond"):
                    lines.append(f"{label} +{int(value)}")
                elif key == "hurt_thorns":
                    lines.append(f"{label} {value:.0f} 点")
                else:
                    lines.append(f"{label} {'+' if value >= 0 else ''}{value:g}")
            else:
                lines.append(f"{label}：{value}")
        cooldowns = definition.get("cooldowns")
        if isinstance(cooldowns, dict):
            for key, value in cooldowns.items():
                short = self.EFFECT_LABELS.get(str(key), str(key))
                lines.append(f"{short}CD {value:g}s")
        return lines

    def _roll_reward_options(self, count: int = 4, guarantee_rare: bool = True) -> None:
        """生成 count 个奖励候选。

        顺序很关键：先抽道具 → 再按概率把末尾格子换成金币/神器碎片 →
        最后才补「至少一件罕见以上」，否则保底补出来的稀有可能被金币格子盖掉。
        """
        options: list[dict[str, object]] = []
        rarity_rank = {"common": 0, "uncommon": 1, "rare": 2, "epic": 3, "legendary": 4}
        for _ in range(max(1, count)):
            item_id = self._roll_item_id()
            rarity = str(self._item_defs.get(item_id, {}).get("rarity", "common"))
            options.append({"kind": "item", "ref_id": item_id,
                            "name": str(self._item_defs.get(item_id, {}).get("name", item_id)),
                            "rarity": rarity})

        # 金币与神器碎片：概率出现，不再固定占格
        if count >= 3:
            if self._upgrade_rng.random() < REWARD_GOLD_CHANCE:
                gold = self._upgrade_rng.randint(18, 34)
                options[-1] = {"kind": "gold", "ref_id": "", "name": f"{gold} 金币",
                               "gold": gold, "rarity": "common"}
            if self._upgrade_rng.random() < REWARD_MATERIAL_CHANCE:
                material = self._pick_material("奖励房", only_unowned=True)
                slot = -2 if options[-1].get("kind") == "gold" else -1
                options[slot] = {
                    "kind": "material", "ref_id": material,
                    "name": f"材料 {self._special_material_names.get(material, material)}",
                    "rarity": "rare"}

        # 保底：候选里至少一件罕见以上（只在道具格子里挑，避免覆盖金币/材料）
        if guarantee_rare:
            item_slots = [index for index, option in enumerate(options)
                          if option.get("kind") == "item"]
            has_rare = any(rarity_rank.get(str(options[index].get("rarity")), 0) >= 2
                           for index in item_slots)
            if item_slots and not has_rare:
                pool = [key for key, definition in self._item_defs.items()
                        if str(definition.get("rarity")) in ("rare", "epic")]
                if pool:
                    item_id = self._upgrade_rng.choice(pool)
                    options[item_slots[-1]] = {
                        "kind": "item", "ref_id": item_id,
                        "name": str(self._item_defs[item_id].get("name", item_id)),
                        "rarity": str(self._item_defs[item_id].get("rarity"))}
        self._reward_options = options
        self._reward_pending = True
        self._reward_taken = False

    def _take_reward(self, index: int) -> None:
        """领取第 index 个奖励；只能领一次。"""
        if not self._reward_pending or self._reward_taken:
            return
        if not 0 <= index < len(self._reward_options):
            return
        option = self._reward_options[index]
        kind = str(option.get("kind"))
        if kind == "item":
            self._apply_item(str(option.get("ref_id", "")))
        elif kind == "gold":
            self._player.currency += int(option.get("gold", 0) or 0)
        elif kind == "material":
            material = str(option.get("ref_id", ""))
            if material in self._special_materials:
                self._player.currency += MATERIAL_DUPLICATE_GOLD
                self._duplicate_material_count += 1
            else:
                self._special_materials.add(material)
                self._note_material_discovery(material)
        self._reward_taken = True
        self._reward_pending = False
        # 玩家要求：领完直接关面板，不要再弹一层"已领取 xxx"的说明
        self._room_panel_lines = []
        self._room_panel_pending = False

    def _resolve_functional_room(self, node) -> None:
        """功能房：铺好交互台，同时立刻开传送门。

        传送门一开始就开：玩家可以选择与台子交互，也可以直接走向传送门
        进入下一关（不再强制交互后才有出口）。
        """
        lines: list[str] = []
        self._room_cleared = True
        if node.kind is RoomKind.REST:
            self._room_station = "rest"
            self._stations = [{
                "kind": "rest",
                "rect": pygame.Rect(0, 0, 24, 26),
                "payload": 0,
                "done": False,
                "label": "休息台",
            }]
            # 策划案：休息区有概率出现一位商人（5 格货架、全场 -10%）。
            # 这里把它做成房间里可见的台子，而不是休息后弹面板。
            if self._upgrade_rng.random() < REST_MERCHANT_CHANCE:
                self._stations.append({
                    "kind": "merchant",
                    "rect": pygame.Rect(0, 0, 24, 26),
                    "payload": 0,
                    "done": False,
                    "label": "商人",
                    "rest_shop": True,
                })
            self._layout_stations()
            # 传送门一进门就开：玩家可以不交互直接离开（出生点已挪到房间下方，
            # 不会一进房就踩到中央传送门）
            self._room_cleared = True
            return
            restored = 0
            if self._player.health / max(1.0, self._player.max_health) >= 0.7:
                self._player.shield = min(12.0, self._player.shield + 15.0)
                lines.append("生命高于 70%：改为获得 15 点护盾")
            else:
                restored = min(self._player.max_health - self._player.health,
                               self._player.max_health * 0.30
                               * self._curse_mult("healing"))
                self._player.health += restored
                lines.append(f"回复最大生命的 30%（+{restored:.0f}）")
            # 休息房有概率额外刷新一位商人（策划案 §13：25%）。
            if self._upgrade_rng.random() < REST_MERCHANT_CHANCE:
                self._open_shop(is_rest_shop=True)
                return
        elif node.kind is RoomKind.REWARD:
            # 奖励房：房间里摆 4 个实体台子，各自放一件候选奖励
            self._roll_reward_options(5 if has_hook(self._curses, "broken_talisman") else 4)
            self._spawn_option_stations("reward")
            return
        elif node.kind is RoomKind.FORGE:
            # 锻造房是独立房间：放一台锻造台，玩家走过去自己选升级哪把武器（策划案 §锻造房）
            self._room_station = "forge"
            # 离开锻造房后玩家会变强，因此计一次成长机会
            self._upgrade_opportunities += 1
            self._stations = [{
                "kind": "forge",
                "rect": pygame.Rect(0, 0, 24, 26),
                "payload": 0,
                "done": False,
                "label": "锻造台",
            }]
            self._layout_stations()
            # 传送门一进门就开：玩家可以不交互直接离开（出生点已挪到房间下方，
            # 不会一进房就踩到中央传送门）
            self._room_cleared = True
            return
        elif node.kind is RoomKind.MERCHANT:
            # 经过商人房：结束早期阶段，并计一次成长机会
            self._merchant_passed = True
            self._upgrade_opportunities += 1
            self._room_station = "merchant"
            self._stations = [{
                "kind": "merchant",
                "rect": pygame.Rect(0, 0, 24, 26),
                "payload": 0,
                "done": False,
                "label": "商人",
            }]
            self._layout_stations()
            # 传送门一进门就开：玩家可以不交互直接离开（出生点已挪到房间下方，
            # 不会一进房就踩到中央传送门）
            self._room_cleared = True
            return
        elif node.kind is RoomKind.EVENT:
            self._open_event()
            if self._event is not None:
                self._spawn_option_stations("event")
            # 诅咒「崩坏罗盘」：事件房之后随机重排后续功能节点。
            if has_hook(self._curses, "broken_compass"):
                self._scramble_upcoming_nodes()
            return
        else:
            lines.append("这里空无一物")

        self._room_panel_title = f"{node.name}"
        self._room_panel_lines = lines
        self._room_panel_pending = True
        self._room_cleared = True

    def _scramble_upcoming_nodes(self) -> None:
        """崩坏罗盘：把后续一段路线里的功能房顺序打乱（战斗与首领位置不动）。"""
        start = self._route.index + 1
        window = self._route.nodes[start:start + 6]
        movable = [index for index, node in enumerate(window)
                   if node.kind in (RoomKind.REWARD, RoomKind.REST, RoomKind.FORGE,
                                    RoomKind.MERCHANT, RoomKind.EVENT)]
        if len(movable) < 2:
            return
        kinds = [window[index].kind for index in movable]
        self._upgrade_rng.shuffle(kinds)
        for index, kind in zip(movable, kinds):
            window[index].kind = kind

    def _open_event(self) -> None:
        """事件房：抽一个事件并列出选项。"""
        next_type = ""
        if self._route.index + 1 < len(self._route.nodes):
            next_type = self._route.nodes[self._route.index + 1].name
        # 同一局里不重复同一个事件（玩家反馈：窄路/宽路连着来两次）
        seen = getattr(self, "_seen_events", None)
        if seen is None:
            seen = self._seen_events = set()
        unseen = [event_id for event_id in EVENT_IDS if event_id not in seen]
        if not unseen:
            seen.clear()
            unseen = list(EVENT_IDS)
        event_id = self._upgrade_rng.choice(unseen)
        seen.add(event_id)
        payload, names = self._event_payload(event_id)
        self._event = build_event(
            event_id, self._upgrade_rng, revealed_next=next_type,
            payload=payload, names=names,
        )
        # 事件房也是实体房间：不弹全屏面板，摆台子，同时开门允许直接离开
        self._room_cleared = True

    # 事件效果 → 一句话说明（悬浮提示用，保证玩家知道会发生什么）
    EVENT_EFFECT_TEXT: dict[str, str] = {
        "rift_health": "获得一件稀有道具",
        "rift_gold": "获得一件稀有道具",
        "rift_shield": "获得一件稀有道具",
        "vault_a": "获得左侧那件，另一件折价成金币",
        "vault_b": "获得右侧那件，另一件折价成金币",
        "vault_gold": "两件都折价，直接拿金币",
        "gamble_heads": "五成机会赢 35 金币",
        "gamble_tails": "五成机会赢 35 金币",
        "reveal_next": "看到下一间房的类型",
        "purify_curse": "移除一件诅咒",
        "purify_heal": "回复 25% 最大生命",
        "hire_one": "获得 1 名随从（本局有效）",
        "hire_two": "获得 2 名随从（本局有效）",
        "lab_attach": "当前武器槽换随机元素并强化",
        "lab_heal": "回复 20% 最大生命",
        "lab_gold": "获得 20 金币",
        "space_narrow": "本房敌人更密，但额外给一件稀有道具",
        "space_wide": "本房敌人更稀疏，并给一笔金币",
        "none": "什么也不做",
    }

    def _event_effect_text(self, effect: str) -> str:
        return self.EVENT_EFFECT_TEXT.get(effect, effect)

    def _event_payload(self, event_id: str) -> tuple[dict[str, str], dict[str, str]]:
        """开房前把「结果不确定」的选项定下来，让玩家看得到实际内容。

        例：失物仓库原本两个选项都只写「取走一件旧物」，且结算结果完全相同，
        等于没有选择意义；现在会先抽出两件具体物品并写进文案。
        """
        payload: dict[str, str] = {}
        names: dict[str, str] = {}
        if event_id == "lost_vault":
            pool = [item_id for item_id, definition in self._item_defs.items()
                    if str(definition.get("rarity")) in ("rare", "epic", "legendary")]
            if len(pool) >= 2:
                first, second = self._upgrade_rng.sample(pool, 2)
                payload = {"take_a": first, "take_b": second}
                names = {
                    first: str(self._item_defs.get(first, {}).get("name", first)),
                    second: str(self._item_defs.get(second, {}).get("name", second)),
                }
        return payload, names

    def _choose_event(self, index: int) -> None:
        """结算事件选项；每个事件只能结算一次。"""
        event = self._event
        if event is None or event.resolved:
            return
        if not 0 <= index < len(event.options):
            return
        option = event.options[index]
        # 先检查代价，付不起就不结算（避免负金币或自杀式选择）。
        if option.cost_gold > self._player.currency:
            self._room_panel_lines = [f"金币不足（需要 {option.cost_gold}）", "ESC 退出"]
            return
        if option.cost_health >= self._player.health:
            self._room_panel_lines = ["生命不足，无法支付", "ESC 退出"]
            return

        result = "什么也没发生"
        effect = option.effect
        if effect == "rift_health":
            self._player.health -= option.cost_health
            # 策划案：付出血肉换的是「诅咒/稀有道具」，这里两者都给。
            result = self._grant_rare_item() + "；" + self._apply_curse(self._random_curse())
        elif effect == "rift_gold":
            self._player.currency -= option.cost_gold
            result = self._grant_rare_item()
        elif effect == "rift_shield":
            self._player.shield = 0.0
            result = self._grant_rare_item()
        elif effect in ("vault_a", "vault_b"):
            # 取走开房时已明示的那件；另一件折价成金币
            key = "take_a" if effect == "vault_a" else "take_b"
            chosen = event.payload.get(key, "")
            if chosen:
                self._apply_item(chosen)
                name = str(self._item_defs.get(chosen, {}).get("name", chosen))
                result = f"获得 {name}"
            else:
                result = self._grant_rare_item()
            bonus = self._upgrade_rng.randint(10, 22)
            self._player.currency += bonus
            result += f"，另一件折价 {bonus} 金币"
        elif effect == "vault_gold":
            bonus = self._upgrade_rng.randint(30, 55)
            self._player.currency += bonus
            result = f"全部折价，获得 {bonus} 金币"
        elif effect in ("gamble_heads", "gamble_tails"):
            self._player.currency -= option.cost_gold
            guess = "heads" if effect.endswith("heads") else "tails"
            flip = "heads" if self._upgrade_rng.random() < 0.5 else "tails"
            if guess == flip:
                self._player.currency += 35
                result = f"掷出{flip}，猜中，获得 35 金币"
            else:
                result = f"掷出{flip}，猜错，没有额外惩罚"
        elif effect == "reveal_next":
            if self._route.index + 1 < len(self._route.nodes):
                self._route.nodes[self._route.index + 1].revealed = True
                result = f"终端显示下一站：{self._route.nodes[self._route.index + 1].name}"
            else:
                result = "终端已无信号"
        elif effect == "purify_curse":
            result = "没有可净化的诅咒" if not self._curses else self._purify_one_curse()
        elif effect in ("hire_one", "hire_two"):
            count = 1 if effect == "hire_one" else 2
            results = [self._hire_follower(option.cost_gold)] if count == 1 else []
            if count == 2:
                # 两名一起付一次钱，避免重复检查金币。
                if self._player.currency >= option.cost_gold:
                    self._player.currency -= option.cost_gold
                    for _ in range(2):
                        hireling = Follower(
                            position=pygame.Vector2(self._player.x + 20, self._player.y - 12),
                            health=24.0, damage=6.0 + 0.8 * self._room_number)
                        self._followers.append(hireling)
                        self._mark_deploy(hireling, hireling.position)
                    results = [f"雇佣了 2 名随从（-{option.cost_gold} 金币）"]
                else:
                    results = [f"金币不足（需要 {option.cost_gold}）"]
            result = "；".join(results)
        elif effect == "lab_attach":
            # 玩家获得元素附着：当前槽位换成随机元素，并小幅强化。
            element = self._upgrade_rng.choice(("fire", "ice", "lightning"))
            self._weapon_elements[self._selected_slot] = element
            self._slot_weapons[self._selected_slot].element = element
            self._run_stats["element_power"] += 0.06
            names = {"fire": "火", "ice": "冰", "lightning": "雷"}
            result = f"第 {self._selected_slot + 1} 槽附着{names[element]}元素，元素强度 +6%"
        elif effect == "lab_heal":
            healed = min(self._player.max_health - self._player.health,
                         self._player.max_health * 0.2 * self._curse_mult("healing"))
            self._player.health += healed
            result = f"治疗 +{healed:.0f}"
        elif effect == "lab_gold":
            self._player.currency += 20
            result = "试剂换钱，+20 金币"
        elif effect in ("space_narrow", "space_wide"):
            # 压缩空间：调整本房敌群规模；窄路更密但奖励更好。
            if effect == "space_narrow":
                self._total_enemies = int(self._total_enemies * 1.35)
                self._grant_rare_item()
                result = "窄路：敌群更密，但拿到一件稀有道具"
            else:
                self._total_enemies = max(1, int(self._total_enemies * 0.7))
                bonus = self._upgrade_rng.randint(12, 24)
                self._player.currency += bonus
                result = f"宽路：敌群稀疏，+{bonus} 金币"
        elif effect == "purify_heal":
            self._player.currency -= option.cost_gold
            healed = min(self._player.max_health - self._player.health,
                         self._player.max_health * 0.25)
            self._player.health += healed
            result = f"治疗 +{healed:.0f}"
        event.resolved = True
        event.result_text = result
        # 事件结算后必须开门，否则玩家会被困在事件房
        self._room_cleared = True
        if self._stations:
            for station in self._stations:
                station["done"] = True
        self._room_panel_title = event.title
        self._room_panel_lines = [result, "按 E 继续"]
        self._room_panel_pending = True

    def _grant_rare_item(self) -> str:
        """给一件罕见以上的道具（祭坛/仓库类事件用）。"""
        pool = [key for key, definition in self._item_defs.items()
                if str(definition.get("rarity")) in ("rare", "epic")]
        if not pool:
            pool = list(self._item_defs)
        item_id = self._upgrade_rng.choice(pool)
        self._apply_item(item_id)
        return f"获得稀有道具：{self._item_defs.get(item_id, {}).get('name', item_id)}"

    def _purify_one_curse(self) -> str:
        curse = sorted(self._curses)[0]
        self._curses.discard(curse)
        return f"净化了诅咒：{curse}"

    def _open_shop(self, is_rest_shop: bool) -> None:
        """打开商店：6 格混合货架（休息房 5 格、价格 -10%）。"""
        area = self._route.current.area
        slots = self._shop_catalog.roll(
            self._upgrade_rng, area, rest=is_rest_shop,
            material_pick=lambda: self._pick_material("商人货架"),
            allowed_weapons=self._unlocked_weapons or None,
            allowed_items=self._unlocked_items or None,
        )
        # 材料货位显示成中文名，便于辨认。
        for slot in slots:
            if slot.kind == "material":
                slot.name = self._special_material_names.get(slot.ref_id, slot.ref_id)
        # 代价契券（提案 §13.5）：全场降价 20%
        # 注意要一起改 base_price：`apply_purchase_multiplier` 会用 base_price 重算价格，
        # 只改 price 会被覆盖掉（第一版就是这样，折扣等于没生效）。
        if float(self._item_effects.get("price_coupon", 0)) > 0:
            for slot in slots:
                discounted = max(1, round(slot.price * (1.0 - PRICE_COUPON_DISCOUNT)))
                slot.price = discounted
                slot.base_price = discounted
        self._shop = ShopStock(slots, area=area, is_rest_shop=is_rest_shop)
        self._shop.apply_purchase_multiplier(self._shop_purchases)
        # 炉心债券（提案 §13.5）：债务期内锁一格为「债务回收」
        if self._core_bond_debt and slots:
            locked = self._upgrade_rng.randrange(len(slots))
            slots[locked].locked = True
            slots[locked].name = f"债务回收·{slots[locked].name}"
        # §8.2 C20 诅咒契约书：随机锁一格商品
        if has_hook(self._curses, "cursed_ledger") and slots:
            locked = self._upgrade_rng.randrange(len(slots))
            slots[locked].locked = True
        self._shop_cursor = 0
        self._shop_message = "1-6 购买  R 刷新  S 卖出  ESC 退出"
        self._shop_sell_mode = False
        # 玩家要求：标题只写"商人"，价格折扣写在货架价格上就够，不再堆说明
        self._room_panel_title = "商人"
        self._room_panel_lines = []
        self._room_panel_pending = True
        self._room_cleared = True

    def _shop_buy(self, index: int) -> None:
        audio.play("shop_buy")
        if self._shop is None:
            return
        if 0 <= index < len(self._shop.slots) and self._shop.slots[index].locked:
            self._shop_message = "这一格被诅咒契约书锁住了"
            return
        ok, remaining, slot = self._shop.buy(index, self._player.currency)
        if not ok:
            self._shop_message = ("金币不足" if slot is not None and not slot.sold
                                  else "该格已售出")
            return
        self._player.currency = remaining
        self._shop_purchases += 1
        self._shop.apply_purchase_multiplier(self._shop_purchases)
        if slot.kind == "weapon":
            # 买到武器后进背包的待安装列表，商店保持打开（可以继续买）
            self._offer_weapon(slot.ref_id)
            self._shop_message = f"购买 {slot.name}（背包内安装到武器槽）"
        elif slot.kind == "material":
            if slot.ref_id in self._special_materials:
                self._player.currency += MATERIAL_DUPLICATE_GOLD
                self._duplicate_material_count += 1
                self._shop_message = f"{slot.name} 已拥有，转 {MATERIAL_DUPLICATE_GOLD} 金币"
            else:
                self._special_materials.add(slot.ref_id)
                self._note_material_discovery(slot.ref_id)
                self._shop_message = f"购买材料 {slot.name}"
        else:
            self._apply_item(slot.ref_id)
            self._shop_message = f"购买 {slot.name}"
        # 提案 §13.10-B 暗袋：每房第一次购买后给一枚只能抵锻造费的折扣筹码
        if (float(self._item_effects.get("discount_chip", 0)) > 0
                and not self._discount_chip_used):
            self._discount_chip_used = True
            self._forge_slag_credit += DISCOUNT_CHIP_VALUE
            self._shop_message += f"；暗袋折扣筹码：锻造价 −{DISCOUNT_CHIP_VALUE}"
        # 代价契券（提案 §13.5）：每次购买都会在下一房生成一个带预警的精英狙击者
        if float(self._item_effects.get("price_coupon", 0)) > 0:
            self._price_coupon_marks += 1
            self._shop_message += f"（契券：下一房多 1 名精英狙击者 ×{self._price_coupon_marks}）"
        # §8.2 C20 诅咒契约书：买完额外送一件普通道具
        if has_hook(self._curses, "cursed_ledger"):
            gift = self._roll_item_of_rarity("common")
            if gift:
                self._apply_item(gift)
                self._shop_message += f"；契约书附赠 {self._item_display_name(gift)}"

    def _shop_peek(self) -> None:
        """提案 §13.10-B 钥匙串：免费查看一件商品的完整说明（不能免费购买或刷新）。"""
        if self._shop is None:
            return
        if float(self._item_effects.get("vault_peek", 0)) <= 0:
            self._shop_message = "没有钥匙串：只能购买后才知道效果"
            return
        if self._vault_peek_used:
            self._shop_message = "钥匙串这一间商店已经用过了"
            return
        slots = getattr(self._shop, "slots", [])
        if not slots:
            return
        index = (self._shop_peek_slot + 1) % len(slots)
        self._shop_peek_slot = index
        slot = slots[index]
        self._vault_peek_used = True
        detail = self._item_effect_text(str(getattr(slot, "ref_id", "")))
        self._shop_message = f"[{slot.name}] " + "；".join(detail)

    def _shop_refresh(self) -> None:
        if self._shop is None:
            return
        cost = self._shop.refresh_cost
        if self._player.currency < cost:
            self._shop_message = f"刷新需要 {cost} 金币，金币不足"
            return
        self._player.currency -= cost
        self._shop.reroll(self._shop_catalog, self._upgrade_rng, self._shop_purchases)
        self._shop_message = f"已刷新（第 {self._shop.refresh_count} 次，花费 {cost}）"
        self._shop_refresh_anim = 0.2     # §18.7：新货从下方滑入

    def _shop_sellable(self) -> list[str]:
        """当前可卖的东西：持有道具 + 背包里待安装的武器。

        已装备的武器不可卖（策划案：不能出售当前装备的武器）。
        """
        entries: list[str] = sorted(self._items, key=lambda key: (-self._items[key], key))
        entries.extend(self._bag_weapons)
        return entries

    def _sell_entries(self) -> list[tuple[str, str, str, int]]:
        """卖出面板的数据：(类型, id, 显示名, 回收价)。"""
        rows: list[tuple[str, str, str, int]] = []
        for item_id in sorted(self._items, key=lambda key: (-self._items[key], key)):
            name = str(self._item_defs.get(item_id, {}).get("name", item_id))
            count = self._items[item_id]
            rows.append(("item", item_id, f"{name} x{count}", self._item_refund_value(item_id)))
        for weapon_id in self._bag_weapons:
            name = str(self._weapon_defs.get(weapon_id, {}).get("name", weapon_id))
            base = 35   # 武器按普通稀有度基础价折算
            refund = self._shop.refund_value(base) if self._shop is not None else 1
            rows.append(("weapon", weapon_id, name, refund))
        return rows

    def _sell_grid_rect(self, index: int) -> pygame.Rect:
        """卖出面板第 index 格的矩形（8 列）。"""
        col = index % 8
        row = index // 8
        return pygame.Rect(16 + col * 26, 60 + row * 26, 24, 24)

    def _shop_sell(self) -> None:
        """进入/退出卖出模式（每店 1 次，回收价为原价的 25%）。"""
        if self._shop is None:
            return
        if not self._shop.can_sell():
            self._shop_message = "本店已卖出过 1 次"
            return
        if not self._sell_entries():
            self._shop_message = "没有可卖的东西"
            return
        self._shop_sell_mode = not self._shop_sell_mode
        self._shop_sell_cursor = 0
        if self._shop_sell_mode:
            # 卖出改为图形网格，点格子即卖出
            self._shop_message = "点格子卖出（再按 S 取消）"
        else:
            self._shop_message = "已取消卖出"

    def _item_refund_value(self, item_id: str) -> int:
        """道具回收价：按稀有度查基础价后取 25%（与卖出逻辑共用）。"""
        if self._shop is None:
            return 1
        rarity = str(self._item_defs.get(item_id, {}).get("rarity", "common"))
        base = ITEM_PRICES.get(rarity, 30)
        return self._shop.refund_value(base)

    def _shop_sell_weapon(self, weapon_id: str) -> None:
        """卖出背包里待安装的武器（已装备的不可卖）。"""
        if self._shop is None or not self._shop_sell_mode:
            return
        if weapon_id not in self._bag_weapons:
            return
        refund = self._shop.refund_value(35)
        self._bag_weapons.remove(weapon_id)
        self._player.currency += refund
        self._shop.mark_sold_item()
        name = str(self._weapon_defs.get(weapon_id, {}).get("name", weapon_id))
        self._shop_message = f"卖出 {name}（+{refund} 金）"

    def _shop_sell_item(self, index: int) -> None:
        """卖出指定道具；每店仅 1 次。"""
        if self._shop is None or not self._shop_sell_mode:
            return
        entries = [row for row in self._sell_entries() if row[0] == "item"]
        if not 0 <= index < len(entries):
            return
        item_id = entries[index][1]
        refund = self._item_refund_value(item_id)
        self._items[item_id] -= 1
        if self._items[item_id] <= 0:
            del self._items[item_id]
        self._player.currency += refund
        self._shop.mark_sold_item()
        self._shop_sell_mode = False
        name = self._item_defs.get(item_id, {}).get("name", item_id)
        self._shop_message = f"卖出 {name}，回收 {refund} 金币"
        self._shop_sell_mode = False

    def _close_shop(self) -> None:
        self._shop = None
        self._shop_sell_mode = False
        self._close_room_panel()

    # 锻造费用（策划案 §武器：1→2→3→4→5 分别为 30/55/85/120）
    def _area_cost_multiplier(self) -> float:
        """层级系数：越深的区域，同一服务越贵。"""
        area = int(getattr(self._route.current, "area", 1))
        return 1.0 + AREA_COST_GROWTH * max(0, area - 1)

    # 提案 §3：休息费按区域 20/25/30，每次使用涨 35%，上限为基础价两倍
    REST_COSTS_BY_AREA = (20, 25, 30)
    REST_USAGE_GROWTH = 0.35

    def _rest_cost(self) -> int:
        """休息价 = 区域基价 × (1 + 0.35 × 已使用次数)，封顶基价两倍。"""
        area = max(1, int(getattr(self._route.current, "area", 1)))
        base = self.REST_COSTS_BY_AREA[min(area, len(self.REST_COSTS_BY_AREA)) - 1]
        multiplier = min(2.0, 1.0 + self.REST_USAGE_GROWTH * self._rest_uses)
        return max(1, round(base * multiplier))

    def _forge_cost(self, slot: int) -> int:
        """锻造价 = 该等级基础价 × 层级系数 × 次数系数。"""
        level = self._forged_levels[slot]
        base = self.FORGE_COSTS[min(level, len(self.FORGE_COSTS) - 1)]
        multiplier = (self._area_cost_multiplier()
                      * (1.0 + FORGE_USAGE_GROWTH * self._forge_uses))
        if has_hook(self._curses, "rusted_oath"):
            multiplier *= RUSTED_FORGE_COST_SCALE
        cost = max(1, round(base * multiplier))
        # 提案 §13.8.2 炉心余烬：炉渣币只能抵锻造价，不进入金币
        if self._forge_slag_credit > 0:
            cost = max(1, cost - self._forge_slag_credit)
        return cost

    # 提案 §3：锻造基础费用 30/50/75/105/140（对应 Lv1→2 … Lv5→6，实际 Lv5 封顶）
    FORGE_COSTS = (30, 50, 75, 105, 140)

    def _spawn_option_stations(self, kind: str) -> None:
        """按当前选项数量在房间里摆实体台子。"""
        if kind == "reward":
            count = len(self._reward_options)
        elif kind == "event" and self._event is not None:
            count = len(self._event.options)
        else:
            count = 0
        self._room_station = kind
        self._stations = []
        for index in range(count):
            self._stations.append({
                "kind": kind,
                "rect": pygame.Rect(0, 0, 24, 26),
                "payload": index,
                "done": False,
                "label": "",
            })
        self._layout_stations()
        # 台子摆好即开门：玩家可以不选任何奖励/选项直接去下一关
        self._room_cleared = True

    def _layout_stations(self) -> None:
        """台子优先，障碍物让路。

        顺序反了就会出问题：以前是「台子到处找不撞障碍的位置」，
        障碍物是随机撒的装饰，结果奖励台被挤到角落、休息台跟石头长在一起
        （玩家反馈：应该是障碍物给奖励台让位，不是奖励台去躲障碍物）。

        现在的规则：
        1) 台子先按设计位次（横向等距、房间中央偏上）落位，只为了不互相重叠
           和不出界做微调；
        2) 任何与台子视觉占位（交互框外扩一圈）相交的障碍物**直接移除** ——
           障碍物是氛围装饰，台子是可交互内容，后者优先级更高。
        """
        count = len(self._stations)
        if not count:
            return
        bounds = self._room.bounds
        spacing = min(60, max(30, bounds.width // (count + 1)))
        total = spacing * (count - 1)
        start_x = bounds.centerx - total // 2
        baseline = bounds.centery - 58
        # 每类台子的视觉占位（比交互框大一圈），用来判断"会不会看起来长在一起"
        footprints = {"merchant": (40, 24), "forge": (26, 20), "rest": (18, 18),
                      "reward": (26, 26), "event": (18, 16)}
        occupied: list[pygame.Rect] = []
        for index, station in enumerate(self._stations):
            rect = station["rect"]
            assert isinstance(rect, pygame.Rect)
            half_w, half_h = footprints.get(str(station["kind"]), (18, 18))
            # 判定框取「交互框外扩一圈」，和实际视觉占位一致（贴图比交互框大）
            probe_size = (max(half_w * 2, rect.width + 18),
                          max(half_h * 2, rect.height + 14))
            candidate = pygame.Rect(0, 0, *probe_size)
            candidate.center = (start_x + index * spacing, baseline)
            # 出界就往里推（障碍物不让位，但房间边界让不了）
            candidate.clamp_ip(bounds.inflate(-8, -8))
            # 和已经摆好的台子重叠就沿 x 推开，最多试四步
            for _ in range(4):
                clash = next((other for other in occupied
                              if candidate.colliderect(other)), None)
                if clash is None:
                    break
                shift = (clash.right - candidate.left) + 4 if candidate.centerx >= clash.centerx \
                    else -((candidate.right - clash.left) + 4)
                candidate.x += shift
                candidate.clamp_ip(bounds.inflate(-8, -8))
            # 障碍物让路：挡到台子的直接移除（再多留 6px 呼吸空间）
            clearance = candidate.inflate(12, 12)
            self._room.obstacles = [obstacle for obstacle in self._room.obstacles
                                    if not clearance.colliderect(obstacle)]
            rect.center = candidate.center
            occupied.append(candidate)

    def _station_at_player(self) -> dict[str, object] | None:
        """返回玩家当前可交互的台子（未处理完的）。"""
        for station in self._stations:
            rect = station["rect"]
            assert isinstance(rect, pygame.Rect)
            if not station["done"] and rect.inflate(26, 26).colliderect(self._player.hitbox):
                return station
        return None

    def _draw_station_tooltip(self, surface: pygame.Surface,
                              station: dict[str, object]) -> None:
        """靠近台子时在其上方显示图文介绍：图标 + 名称 + 稀有度 + 效果。"""
        rect = station["rect"]
        assert isinstance(rect, pygame.Rect)
        payload = int(station["payload"])
        kind = str(station["kind"])
        title = ""
        lines: list[str] = []
        icon: pygame.Surface | None = None
        title_color = HUD_LAYOUT.GOLD
        if kind == "reward" and payload < len(self._reward_options):
            option = self._reward_options[payload]
            title = str(option.get("name", ""))
            rarity_names = {"common": "普通", "uncommon": "罕见", "rare": "稀有",
                            "epic": "史诗", "legendary": "传说"}
            rarity = str(option.get("rarity", "common"))
            title_color = self._rarity_color(rarity)
            lines.append(rarity_names.get(rarity, rarity))
            if option.get("kind") == "item":
                icon = self._item_icon(str(option.get("ref_id", "")))
                lines.extend(self._item_effect_text(str(option.get("ref_id", ""))))
            elif option.get("kind") == "gold":
                lines.append(f"获得 {option.get('gold', 0)} 金币")
            else:
                lines.append("特殊装备材料")
        elif kind == "event" and self._event is not None and payload < len(self._event.options):
            option = self._event.options[payload]
            title = str(option.label)
            # 花费
            if option.cost_gold:
                affordable = option.cost_gold <= self._player.currency
                lines.append(f"花费 {option.cost_gold} 金币"
                             + ("" if affordable else "（不足）"))
            if option.cost_health:
                lines.append(f"代价 {option.cost_health:.0f} 生命")
            if option.pay and not (option.cost_gold or option.cost_health):
                lines.append(str(option.pay))
            # 结果：按 effect 给出明码说明
            lines.append(self._event_effect_text(option.effect))
        elif kind == "rest":
            title = "休息台"
            lines.append(f"{self._rest_cost()} 金币：回复生命")
        elif kind == "forge":
            title = "锻造台"
            lines.append("花费金币升级武器")
        elif kind == "merchant":
            title = "折价商人" if station.get("rest_shop") else "商人"
            lines.append("5 格货架，全场 -10%" if station.get("rest_shop")
                         else "6 格货架，可刷新")
        if not title:
            return

        # 宽度自适应：先量最长一行，再把整段折行（不再用「…」截断文案）
        font = self._small_font
        assert font is not None
        line_h = 14
        padding = 6
        widest = font.size(title)[0] + (24 if icon else 0)
        for line in lines:
            widest = max(widest, font.size(line)[0])
        box_w = max(132, min(300, widest + padding * 2))
        # 折行：标题最多 2 行，明细行各自折行；总行数封顶 12 行（再长就换行不够放）
        max_text_w = box_w - padding * 2
        title_lines = self._wrap_text(font, title, max_text_w - (20 if icon else 0))[:2]
        body_lines: list[str] = []
        for line in lines:
            body_lines.extend(self._wrap_text(font, line, max_text_w))
        body_lines = body_lines[:max(0, 12 - len(title_lines))]
        box_h = 6 + len(title_lines) * line_h + len(body_lines) * line_h + 4
        box_x = max(4, min(self.config.logical_width - box_w - 4,
                           rect.centerx - box_w // 2))
        box_y = max(26, rect.top - box_h - 10)
        plate = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
        plate.fill((*HUD_LAYOUT.PANEL, 242))
        surface.blit(plate, (box_x, box_y))
        pygame.draw.rect(surface, HUD_LAYOUT.GOLD, (box_x, box_y, box_w, box_h), 1)
        # 图标 + 名称（奖励台的名称按该候选的稀有度上色）
        if icon is not None:
            surface.blit(self._scale_sprite(icon, 16), (box_x + padding, box_y + 5))
        text_x = box_x + padding + (20 if icon else 0)
        cursor = box_y + 5
        for line in title_lines:
            self._blit_text(surface, line, (text_x, cursor), small=True,
                            max_width=max_text_w - (20 if icon else 0),
                            color_override=title_color)
            cursor += line_h
        cursor = box_y + 5 + len(title_lines) * line_h
        for line in body_lines:
            self._blit_text(surface, line, (box_x + padding, cursor), small=True,
                            max_width=max_text_w, color_override=HUD_LAYOUT.TEXT)
            cursor += line_h

    def _reward_option_icon(self, option: dict[str, object]) -> pygame.Surface | None:
        """奖励候选的图标：道具/武器/材料/金币/经验都要能在台面上看得见。"""
        kind = str(option.get("kind", "item"))
        ref_id = str(option.get("ref_id", ""))
        if kind == "weapon":
            return self._weapon_icon(ref_id)
        if kind == "material":
            return material_icon(ref_id) if ref_id else self._item_icon("")
        if kind == "gold":
            return self._station_sprite("icon_coin")
        if kind == "experience":
            return self._station_sprite("icon_exp")
        if kind == "heal":
            return self._station_sprite("icon_exp")
        return self._item_icon(ref_id)

    def _rarity_color(self, rarity: str) -> tuple[int, int, int]:
        """稀有度 → 颜色；未知稀有度按「普通」处理，不抛异常。"""
        return RARITY_COLORS.get(str(rarity), RARITY_COLORS["common"])

    def _item_rarity(self, item_id: str) -> str:
        definition = self._item_defs.get(item_id, {})
        return str(definition.get("rarity", "common")) if isinstance(definition, dict) else "common"

    def _weapon_rarity(self, weapon_id: str) -> str:
        definition = self._weapon_defs.get(weapon_id, {})
        return str(definition.get("rarity", "common")) if isinstance(definition, dict) else "common"

    def _item_color(self, item_id: str) -> tuple[int, int, int]:
        return self._rarity_color(self._item_rarity(item_id))

    def _weapon_color(self, weapon_id: str) -> tuple[int, int, int]:
        return self._rarity_color(self._weapon_rarity(weapon_id))

    def _station_sprite(self, name: str) -> pygame.Surface | None:
        """取 §10 的功能台贴图（assets/sprites/station_*.png），带缓存。"""
        cached = self._station_sprites.get(name)
        if cached is not None:
            return cached
        sprite = self._load_sprite(f"{name}.png")
        self._station_sprites[name] = sprite
        return sprite

    def _station_art_surface(self, station: dict[str, object]) -> pygame.Surface | None:
        """§10 按台子类型与状态取主视觉（优先用 PNG 贴图，缺图退回程序化绘制）。"""
        kind = str(station["kind"])
        done = bool(station["done"])
        payload = int(station["payload"])
        if kind == "rest":
            sprite = self._station_sprite("station_rest")
            if sprite is not None:
                if done:
                    # 已使用：压暗，读作"已经用过了"
                    dimmed = sprite.copy()
                    dimmed.fill((120, 128, 145, 255), special_flags=pygame.BLEND_RGBA_MULT)
                    return dimmed
                return sprite
            return station_art.rest_pod(done=done,
                                        pulse=station_art.breathe(pygame.time.get_ticks()))
        if kind == "merchant":
            sprite = self._station_sprite("station_merchant")
            if sprite is not None:
                if done:
                    dimmed = sprite.copy()
                    dimmed.fill((120, 128, 145, 255), special_flags=pygame.BLEND_RGBA_MULT)
                    return dimmed
                return sprite
            return station_art.merchant_counter(sold_out=done)
        if kind == "forge":
            sprite = self._station_sprite("station_forge")
            if sprite is not None:
                maxed = all(level >= 5 for level in self._forged_levels)
                if maxed:
                    sealed = sprite.copy()
                    sealed.fill((120, 128, 145, 255), special_flags=pygame.BLEND_RGBA_MULT)
                    return sealed
                return sprite
            maxed = all(level >= 5 for level in self._forged_levels)
            return station_art.forge_anvil(maxed=maxed, selected=self._forge_open)
        if kind == "reward" and payload < len(self._reward_options):
            rarity = str(self._reward_options[payload].get("rarity", "common"))
            sprite = (self._station_sprite(f"station_pedestal_{rarity}")
                      or self._station_sprite("station_pedestal_common"))
            if sprite is not None:
                if done:
                    dimmed = sprite.copy()
                    dimmed.fill((110, 118, 132, 255), special_flags=pygame.BLEND_RGBA_MULT)
                    return dimmed
                return sprite
            return station_art.reward_pedestal(rarity=rarity, taken=done)
        if kind == "event":
            sprite = self._station_sprite("station_spring")
            if sprite is not None:
                return sprite
            return station_art.crystal_spring(done=done)
        return None

    def _draw_stations(self, surface: pygame.Surface) -> None:
        """绘制所有实体台子：底座 + 图标 + 标签，可交互时高亮。"""
        for station in self._stations:
            rect = station["rect"]
            assert isinstance(rect, pygame.Rect)
            kind = str(station["kind"])
            done = bool(station["done"])
            payload = int(station["payload"])
            base = HUD_LAYOUT.GOLD if kind in ("reward", "forge") else HUD_LAYOUT.CYAN
            if done:
                base = (0x40, 0x4A, 0x58)
            near = (not done and rect.inflate(26, 26).colliderect(self._player.hitbox))
            # §10：台子是「立在地图上的实体」，不再套 UI 方框（用户口径：
            # 不要一堆框框）。可交互时只在地面加一圈提示环。
            art = self._station_art_surface(station)
            if kind == "merchant" and self._shop is not None and not done:
                # §18.6：场景里的商人柜台要真的开出 6 个商品舱，
                # 样式随稀有度、售罄则压暗加封条 —— 和 UI 货架一一对应
                bay_states: list[tuple[str, bool]] = []
                for slot in self._shop.slots:
                    rarity = (self._weapon_rarity(slot.ref_id) if slot.kind == "weapon"
                              else self._item_rarity(slot.ref_id) if slot.kind == "item"
                              else "legendary")
                    bay_states.append((rarity, bool(slot.sold)))
                if bay_states:
                    bays = station_art.merchant_bays(bay_states)
                    surface.blit(bays, bays.get_rect(midtop=(rect.centerx,
                                                            rect.centery + 8)))
            if kind == "reward" and not done and payload < len(self._reward_options):
                # 奖励以贴图摆在台面上（用户口径：奖励要放在台子上）
                # 领过之后不再悬浮图标：否则看起来还能再拿一次
                icon = self._reward_option_icon(self._reward_options[payload])
                if icon is not None:
                    # 顶板顶面在 art 顶部往下 10px 处；art 以 rect.center 为基准居中
                    art_top = rect.centery - 22
                    float_y = round(1.5 * pygame.math.Vector2(0, 1).rotate(
                        pygame.time.get_ticks() / 14 % 360).y)
                    surface.blit(self._scale_sprite(icon, 16),
                                 (rect.centerx - 8, art_top + float_y))
            if art is not None:
                # 主视觉按原生尺寸居中绘制（实体比交互框大一圈才对）：
                # 缩到交互框会把台子压成一个方块。
                surface.blit(art, art.get_rect(center=rect.center))
                if near:
                    # 可交互提示：脚下一圈呼吸光环，而不是整个方框描边
                    ring = pygame.Rect(0, 0, rect.width + 10, 12)
                    ring.center = (rect.centerx, rect.bottom - 4)
                    pygame.draw.ellipse(surface, base, ring, 1)
            else:
                pygame.draw.rect(surface, base, (rect.centerx - 4, rect.y + 6, 9, 9), 1)
            # 地上的名牌
            label = ""
            if kind == "reward" and payload < len(self._reward_options):
                label = str(self._reward_options[payload].get("name", ""))
            elif kind == "event" and self._event is not None and payload < len(self._event.options):
                label = str(self._event.options[payload].label)
            elif kind == "rest":
                label = "休息"
            elif kind == "merchant":
                label = "商人"
            if label:
                # 名牌放到主视觉正下方：主视觉比交互框高，按 art 高度算才不叠字。
                # 长文案（事件选项最长 19 个汉字）折成两行居中，不再被截成「雇佣 1…」。
                art_h = art.get_height() if art is not None else rect.height
                label_y = rect.centery + art_h // 2 + 1
                font = self._small_font
                label_color = HUD_LAYOUT.TEXT if not done else HUD_LAYOUT.DIM
                if font is not None and font.size(label)[0] > STATION_LABEL_WIDTH:
                    wrapped = self._wrap_text(font, label, STATION_LABEL_WIDTH + 6)[:2]
                    for row, part in enumerate(wrapped):
                        self._blit_text(surface, part,
                                        (rect.centerx, label_y + row * 13), center=True,
                                        small=True, max_width=STATION_LABEL_WIDTH + 6,
                                        color_override=label_color)
                else:
                    self._blit_text(surface, label, (rect.centerx, label_y),
                                    center=True, small=True,
                                    max_width=STATION_LABEL_WIDTH,
                                    color_override=label_color)
            if near:
                self._blit_text(surface, "E", (rect.centerx, rect.top - 12), center=True,
                                small=True, max_width=14, color_override=HUD_LAYOUT.GOLD)
                # 靠近时显示该台子的图文介绍（名称 + 稀有度 + 效果）
                self._draw_station_tooltip(surface, station)

    def _use_station_at(self, station: dict[str, object] | None) -> None:
        """与指定台子交互：奖励领取 / 事件选项 / 休息 / 商人开店 / 锻造。"""
        if station is None:
            return
        kind = str(station["kind"])
        payload = int(station["payload"])
        if kind == "reward":
            self._take_reward(payload)
            station["done"] = True
            self._check_stations_finished()
        elif kind == "event":
            self._choose_event(payload)
            station["done"] = True
            self._check_stations_finished()
        elif kind == "rest":
            self._apply_rest_heal()
            station["done"] = True
            self._check_stations_finished()
        elif kind == "merchant":
            # 商人可反复交互（可多次开店买卖）；开门但不标记 done
            is_rest_shop = bool(station.get("rest_shop", False))
            self._open_shop(is_rest_shop=is_rest_shop)
            self._room_cleared = True
        elif kind == "forge":
            # 锻造台同样可反复交互，开门但不标记 done
            self._open_forge_menu()
            self._room_cleared = True

    def _check_stations_finished(self) -> None:
        """处理完台子后是否开门。

        奖励房是「四选一」：选走一个就开门，其余台子随即失效。
        其它功能房（休息/锻造/商人）处理完自己的台子即开门。
        """
        if not self._stations:
            return
        if self._room_station == "reward":
            # 只允许选一个奖励
            if any(bool(station["done"]) for station in self._stations):
                for station in self._stations:
                    station["done"] = True
                self._room_cleared = True
            return
        if all(bool(station["done"]) for station in self._stations):
            self._room_cleared = True

    def _apply_rest_heal(self) -> None:
        """休息台：付费回血/补护盾。钱不够则不生效（用户口径：休息要花钱）。"""
        rest_cost = self._rest_cost()
        if self._player.currency < rest_cost:
            self._room_panel_title = "休息台"
            self._room_panel_lines = [f"需要 {rest_cost} 金币",
                                      f"当前只有 {self._player.currency} 金币"]
            self._room_panel_pending = True
            return
        self._player.currency -= rest_cost
        self._rest_uses += 1
        lines: list[str] = [f"支付 {rest_cost} 金币"]
        if self._player.health / max(1.0, self._player.max_health) >= 0.7:
            self._player.shield = min(12.0, self._player.shield + 15.0)
            lines.append("生命高于 70%：改为获得 15 点护盾")
        else:
            restored = min(self._player.max_health - self._player.health,
                           self._player.max_health * REST_HEAL_RATIO
                           * self._curse_mult("healing"))
            self._player.health += restored
            lines.append(f"回复最大生命的 30%（+{restored:.0f}）")
        self._room_panel_title = "休息"
        self._room_panel_lines = lines
        self._room_panel_pending = True

    def _open_forge_menu(self) -> None:
        """锻造菜单：列出四把武器与费用，玩家自选。"""
        # 图形化锻造界面：四张武器卡（图标 + 名称 + 等级 + 费用）
        self._forge_open = True
        self._forge_cursor = 0
        self._station_menu = "forge"

    def _forge_card_rect(self, index: int) -> pygame.Rect:
        """§11.5 锻造界面左列第 index 个武器槽（72×36，纵向四格）。"""
        x, y, w, h = FORGE_SLOTS
        return pygame.Rect(x, y + index * (h + 2), w, h)

    def _forge_confirm_rect(self) -> pygame.Rect:
        x, y, w, h = FORGE_COST_PANEL
        return pygame.Rect(x + 6, y + h - 26, w - 12, 20)

    def _draw_forge(self, surface: pygame.Surface) -> None:
        """§11.5 锻造界面：左列四槽 + 中央预览 + 右侧费用 + 底部说明。"""
        width, _height = surface.get_size()
        surface.fill(HUD_LAYOUT.PANEL)
        wx, wy, ww, wh = FORGE_WINDOW
        pygame.draw.rect(surface, HUD_LAYOUT.CARD, (wx, wy, ww, wh))
        pygame.draw.rect(surface, HUD_LAYOUT.LINE, (wx, wy, ww, wh), 1)
        pygame.draw.rect(surface, HUD_LAYOUT.PANEL, (wx + 1, wy + 1, ww - 2, 14))
        self._blit_text(surface, "锻造台", (wx + ww // 2, wy + 1), center=True,
                        max_width=ww - 40, color_override=HUD_LAYOUT.GOLD)
        self._blit_text(surface, f"金币 {self._player.currency}", (wx + 6, wy + 1),
                        small=True, max_width=90, color_override=HUD_LAYOUT.CYAN)

        tag_names = {"melee": "近战", "spell": "法术", "ranged": "远程"}
        element_names = {"none": "无", "wet": "水", "fire": "火", "ice": "冰",
                         "lightning": "雷", "poison": "毒", "metal": "金属",
                         "arcane": "奥术"}
        # ---- 左列：四个武器槽 ----
        for index in range(4):
            rect = self._forge_card_rect(index)
            focused = index == self._forge_cursor
            pygame.draw.rect(surface, HUD_LAYOUT.PANEL, rect)
            frame = HUD_LAYOUT.GOLD if focused else HUD_LAYOUT.LINE
            pygame.draw.rect(surface, frame, rect, 2 if focused else 1)
            weapon_id = self._slot_weapon_ids[index]
            level = self._forged_levels[index]
            icon = self._weapon_icon(weapon_id) if weapon_id else None
            if icon is not None:
                surface.blit(self._scale_sprite(icon, 16), (rect.x + 3, rect.y + 3))
            elif not weapon_id:
                pygame.draw.rect(surface, HUD_LAYOUT.DIM, (rect.x + 5, rect.y + 8, 12, 12), 1)
            name = str(self._weapon_defs.get(weapon_id, {}).get("name", "空槽")) if weapon_id else "空槽"
            self._blit_text_in_box(surface, f"{index + 1} {name}",
                                   pygame.Rect(rect.x + 19, rect.y + 1,
                                               rect.width - 21, 17),
                                   color_override=HUD_LAYOUT.TEXT)
            self._blit_text_in_box(surface, f"Lv{level}/5" + (" 满级" if level >= 5 else ""),
                                   pygame.Rect(rect.x + 19, rect.y + 18,
                                               rect.width - 21, 16),
                                   color_override=HUD_LAYOUT.CYAN)

        # ---- 中央：选中武器的预览与数值对照 ----
        px, py, pw, ph = FORGE_PREVIEW
        pygame.draw.rect(surface, HUD_LAYOUT.PANEL, (px, py, pw, ph))
        pygame.draw.rect(surface, HUD_LAYOUT.LINE, (px, py, pw, ph), 1)
        index = self._forge_cursor
        weapon_id = self._slot_weapon_ids[index]
        level = self._forged_levels[index]
        if weapon_id and weapon_id in self._weapon_defs:
            profile = self._weapon_defs[weapon_id]
            icon = self._weapon_icon(weapon_id)
            if icon is not None:
                big = self._scale_sprite(icon, 40)
                surface.blit(big, (px + pw // 2 - 20, py + 6))
            self._blit_text(surface, str(profile.get("name", weapon_id)),
                            (px + pw // 2, py + 50), center=True, small=True,
                            max_width=pw - 12, color_override=HUD_LAYOUT.GOLD)
            self._blit_text(surface,
                            f"{tag_names.get(str(profile.get('tag')), '?')}"
                            f" {element_names.get(str(profile.get('element')), '?')}",
                            (px + pw // 2, py + 64), center=True, small=True,
                            max_width=pw - 12, color_override=HUD_LAYOUT.DIM)
            # 等级条
            for pip in range(5):
                pip_x = px + 14 + pip * 32
                pygame.draw.rect(surface, HUD_LAYOUT.LINE, (pip_x, py + 76, 28, 5), 1)
                if pip < level:
                    pygame.draw.rect(surface, HUD_LAYOUT.CYAN, (pip_x, py + 76, 28, 5))
            scale = float(profile.get("damage_scale", 1.0))
            damage_now = 12.0 * (1.0 + 0.15 * level) * scale
            damage_next = 12.0 * (1.0 + 0.15 * (level + 1)) * scale
            if level >= 5:
                self._blit_text(surface, "已满级（灰蓝封条）", (px + pw // 2, py + 92),
                                center=True, small=True, max_width=pw - 12,
                                color_override=HUD_LAYOUT.DIM)
            else:
                self._blit_text(surface, f"伤害 {damage_now:.0f} → {damage_next:.0f}",
                                (px + pw // 2, py + 88), center=True, small=True,
                                max_width=pw - 12, color_override=HUD_LAYOUT.TEXT)
                self._blit_text(surface,
                                f"射程 {float(profile.get('range', 0)):.0f}   "
                                f"攻速×{float(profile.get('interval_scale', 1.0)):.2f}",
                                (px + pw // 2, py + 104), center=True, small=True,
                                max_width=pw - 12, color_override=HUD_LAYOUT.DIM)
        else:
            self._blit_text(surface, "空槽（先装武器）", (px + pw // 2, py + 50),
                            center=True, small=True, max_width=pw - 12,
                            color_override=HUD_LAYOUT.DIM)

        # ---- 右侧：费用与确认 ----
        cx, cy, cw, ch = FORGE_COST_PANEL
        pygame.draw.rect(surface, HUD_LAYOUT.PANEL, (cx, cy, cw, ch))
        pygame.draw.rect(surface, HUD_LAYOUT.LINE, (cx, cy, cw, ch), 1)
        self._blit_text(surface, "本次锻造", (cx + 6, cy + 2), small=True,
                        max_width=cw - 12, color_override=HUD_LAYOUT.GOLD)
        if weapon_id and level < 5:
            cost = self._forge_cost(index)
            affordable = cost <= self._player.currency
            self._blit_text(surface, f"费用 {cost} 金", (cx + 6, cy + 18), small=True,
                            max_width=cw - 12,
                            color_override=HUD_LAYOUT.GOLD if affordable else HUD_LAYOUT.MAGENTA)
            self._blit_text(surface, f"现有 {self._player.currency}", (cx + 6, cy + 32),
                            small=True, max_width=cw - 12, color_override=HUD_LAYOUT.TEXT)
            self._blit_text(surface, f"Lv{level} → Lv{level + 1}", (cx + 6, cy + 46),
                            small=True, max_width=cw - 12, color_override=HUD_LAYOUT.CYAN)
        else:
            self._blit_text(surface, "无可锻造", (cx + 6, cy + 18), small=True,
                            max_width=cw - 12, color_override=HUD_LAYOUT.DIM)
        confirm = self._forge_confirm_rect()
        can_forge = bool(weapon_id) and level < 5 and self._forge_cost(index) <= self._player.currency
        pygame.draw.rect(surface, HUD_LAYOUT.PANEL, confirm)
        pygame.draw.rect(surface, HUD_LAYOUT.GOLD if can_forge else HUD_LAYOUT.LINE,
                         confirm, 1)
        self._blit_text_in_box(surface, "确认锻造", confirm,
                               color_override=(HUD_LAYOUT.GOLD if can_forge
                                               else HUD_LAYOUT.DIM))

        # ---- 底部：说明与提示 ----
        bx, by, bw, bh = FORGE_FOOTER
        pygame.draw.rect(surface, HUD_LAYOUT.PANEL, (bx, by, bw, bh))
        pygame.draw.rect(surface, HUD_LAYOUT.LINE, (bx, by, bw, bh), 1)
        self._blit_text(surface, "选卡看预览，再点一次或按确认才扣金币",
                        (bx + 4, by + 2), small=True, max_width=bw - 8,
                        color_override=HUD_LAYOUT.TEXT)
        self._blit_text(surface, "点卡片选中 / 再点确认  1-4 选槽  ESC 退出",
                        (bx + 4, by + 16), small=True, max_width=bw - 8,
                        color_override=HUD_LAYOUT.DIM)

    def _forge_click(self, logical: tuple[int, int]) -> bool:
        """§11.5：点卡片先看预览，再点同一张或点「确认锻造」才扣金币。"""
        if self._forge_confirm_rect().collidepoint(logical):
            self._forge_choose(self._forge_cursor)
            return True
        for index in range(4):
            if self._forge_card_rect(index).collidepoint(logical):
                if index == self._forge_cursor:
                    self._forge_choose(index)
                else:
                    self._forge_cursor = index
                return True
        return False

    def _forge_choose(self, index: int) -> None:
        """锻造台选择某把武器升级，扣金币并生效。"""
        if not 0 <= index < 4:
            return
        level = self._forged_levels[index]
        if level >= 5:
            return
        cost = self._forge_cost(index)
        if self._player.currency < cost:
            return
        self._player.currency -= cost
        self._forged_levels[index] = level + 1
        self._forge_uses += 1
        # 停在锻造界面继续升级，不弹文字面板
        self._push_toast(f"槽{index + 1} 锻造到 Lv{level + 1}", 1.6)

    def _close_room_panel(self) -> None:
        self._room_panel_pending = False
        self._room_panel_lines = []
        if self._loot_panel:
            # 结算面板关掉即清空本关所得，否则关完会再次弹出（死循环）
            self._loot_panel = False
            self._loot_cursor = 0
            self._room_loot = {"items": [], "gold": 0, "exp": 0, "entries": []}
        # 传送途中关掉「本关所得」汇总后，继续走完传送流程
        if self._pending_room_transition:
            self._pending_room_transition = False
            self._enter_next_room()

    def _bullet_blocked(self, position: pygame.Vector2, radius: int = 2) -> bool:
        """子弹是否撞到障碍物（撞到就该消失，**任何情况下都不许穿墙**）。

        以前这里有一条「清场兜底」：剩 1–2 只怪且拖过 20 秒时允许子弹穿过障碍，
        免得躲柱子后面的怪把房间卡死。玩家反馈「子弹会穿墙」就是这条规则造成的 ——
        一条只在少数时候生效的物理例外，玩家眼里就是 bug，而且根本没法预期。
        现在改成不穿墙，卡怪改用 `_rescue_stuck_enemies`：残留敌人自己破土出来找你。
        """
        hitbox = pygame.Rect(round(position.x - radius), round(position.y - radius),
                             radius * 2, radius * 2)
        return any(hitbox.colliderect(obstacle) for obstacle in self._room.obstacles)

    def _rescue_stuck_enemies(self, dt: float) -> None:
        """清场兜底：剩下的 1–2 只敌人若一直打不到，就把它挪到玩家附近破土而出。

        这是「子弹不穿墙」之后替代方案 —— 房间仍然一定清得掉，但做法是敌人自己
        出来，而不是让玩家的子弹无视障碍物。
        """
        if not self._mopup_active() or not self._enemies:
            return
        self._mopup_rescue_timer += dt
        if self._mopup_rescue_timer < MOPUP_RESCUE_INTERVAL:
            return
        self._mopup_rescue_timer = 0.0
        queued = 0
        for enemy in self._enemies:
            if getattr(enemy, "health", 0) <= 0:
                continue
            if any(mark["enemy"] is enemy for mark in self._rescue_marks):
                continue
            spot = self._open_spot_near_player(70.0)
            if spot is None:
                continue
            # 先在地面留下「要钻出来」的标记（含 0.9 秒预警），到点才真的移动。
            # 以前是瞬间挪过去，玩家只看到提示条、看不到任何变化。
            self._rescue_marks.append({"enemy": enemy, "spot": spot,
                                       "timer": MOPUP_RESCUE_DIG_TIME})
            enemy.burrowed = True              # 钻地期间不可被索敌/打到
            enemy.knockback_velocity.update(0, 0)
            queued += 1
        if queued:
            self._push_toast("残留敌人破土而出！", 1.6)

    def _update_rescue_marks(self, dt: float) -> None:
        """破土预警推进：时间到就把敌人挪到标记点并播登场动画。"""
        if not self._rescue_marks:
            return
        survivors: list[dict[str, object]] = []
        for mark in self._rescue_marks:
            mark["timer"] = float(mark["timer"]) - dt
            enemy = mark["enemy"]
            if float(mark["timer"]) > 0:
                survivors.append(mark)
                continue
            if not isinstance(enemy, Enemy) or enemy.health <= 0:
                continue
            spot = mark["spot"]
            assert isinstance(spot, pygame.Vector2)
            enemy.x, enemy.y = spot.x, spot.y
            enemy.burrowed = False
            enemy.spawn_anim = ELITE_SPAWN_ANIM        # 破土而出的登场动画
            enemy.knockback_velocity.update(0, 0)
            self._impact_pulses.append(ImpactPulse(spot.copy(), max_radius=22,
                                                   color=(196, 176, 132)))
        self._rescue_marks = survivors

    def _draw_rescue_marks(self, surface: pygame.Surface) -> None:
        """破土预警：地面裂开圈 + 四块土屑，越接近钻出越亮。"""
        for mark in self._rescue_marks:
            spot = mark["spot"]
            assert isinstance(spot, pygame.Vector2)
            total = max(0.01, MOPUP_RESCUE_DIG_TIME)
            progress = 1.0 - max(0.0, float(mark["timer"])) / total
            center = (round(spot.x), round(spot.y))
            radius = round(6 + 10 * progress)
            color = (226, 196, 132) if int(progress * 10) % 2 else (255, 226, 168)
            pygame.draw.ellipse(surface, (60, 48, 34),
                                pygame.Rect(center[0] - radius, center[1] - radius // 2,
                                            radius * 2, radius))
            pygame.draw.ellipse(surface, color,
                                pygame.Rect(center[0] - radius, center[1] - radius // 2,
                                            radius * 2, radius), 1)
            for dx, dy in ((-radius, 0), (radius, -2), (-2, radius // 2), (3, radius // 2)):
                pygame.draw.rect(surface, (150, 124, 88),
                                 (center[0] + dx, center[1] + dy, 2, 2))

    def _open_spot_near_player(self, distance: float) -> pygame.Vector2 | None:
        """在玩家附近找一个不在障碍里、且与玩家之间没有墙的空位。"""
        player = pygame.Vector2(self._player.x, self._player.y)
        bounds = self._room.bounds
        for angle in range(0, 360, 20):
            direction = pygame.Vector2(1, 0).rotate(angle)
            for scale in (1.0, 1.5, 2.0):
                spot = player + direction * (distance * scale)
                if not bounds.inflate(-24, -24).collidepoint(spot):
                    continue
                if self._bullet_blocked(spot, radius=6):
                    continue
                blocked = any(self._bullet_blocked(player + direction * (distance * step / 8),
                                                   radius=2)
                              for step in range(1, 9))
                if blocked:
                    continue
                return spot
        return player + pygame.Vector2(distance, 0)

    def _mopup_active(self) -> bool:
        """清场兜底判定：不再刷怪、只剩极少数敌人、且本房已经打了很久。"""
        return (self._enemies_to_spawn <= 0
                and len(self._enemies) <= MOPUP_MAX_ENEMIES
                and self._room_elapsed >= MOPUP_AFTER_SECONDS)

    def _hit_mutable_spore(self, projectile: Projectile) -> None:
        """提案 §13.10-B 孢子孵化器：火炸开击退 / 冰结成掩护 / 雷传导一次。"""
        spore = self._mutable_spore
        if spore is None or bool(spore.get("used", False)):
            return
        spot = spore["position"]
        assert isinstance(spot, pygame.Vector2)
        if spot.distance_squared_to(projectile.position) > 16 ** 2:
            return
        element = str(projectile.element)
        if element in ("fire", "burning"):
            spore["used"] = True
            for enemy in self._live_enemies():
                offset = enemy.position - spot
                if offset.length_squared() > 44 ** 2:
                    continue
                direction = (offset.normalize() if offset.length_squared() > 1e-6
                             else pygame.Vector2(1, 0))
                enemy.take_damage(6.0, direction * (MELEE_KNOCKBACK * 1.6))
            self._impact_pulses.append(ImpactPulse(spot.copy(), max_radius=40,
                                                   color=(255, 140, 80)))
            self._push_toast("孢子爆开：击退周围敌人", 1.4)
        elif element in ("ice", "frost", "freeze"):
            spore["used"] = True
            spore["cover_time"] = 6.0
            self._push_toast("孢子结冰：变成一段掩护", 1.4)
        elif element == "lightning":
            spore["used"] = True
            victims = [enemy for enemy in self._live_enemies()
                       if enemy.position.distance_squared_to(spot) <= 70 ** 2]
            for enemy in victims[:3]:
                enemy.take_damage(8.0)
                enemy.apply_element("conductive", 2.0)
            self._impact_pulses.append(ImpactPulse(spot.copy(), max_radius=34,
                                                   color=(255, 226, 107)))
            self._push_toast("孢子导电：电到 3 个目标", 1.4)

    def _hit_blast_seed(self, projectile: Projectile) -> None:
        """提案 §13.10-B 爆裂种子：武器击中种子 → 种子沿弹道弹射并炸出弱冲击。"""
        if not self._blast_seeds:
            return
        for seed in list(self._blast_seeds):
            if seed.distance_squared_to(projectile.position) > 10 ** 2:
                continue
            self._blast_seeds.remove(seed)
            direction = (projectile.velocity.normalize()
                         if projectile.velocity.length_squared() > 0
                         else pygame.Vector2(1, 0))
            blast = seed + direction * 18
            self._impact_pulses.append(ImpactPulse(blast.copy(),
                                                   max_radius=round(BLAST_SEED_RADIUS),
                                                   color=(255, 168, 96)))
            for enemy in self._live_enemies():
                if enemy.position.distance_squared_to(blast) <= BLAST_SEED_RADIUS ** 2:
                    enemy.take_damage(BLAST_SEED_DAMAGE * (1 + self._run_stats["damage"]))
                    self._record_damage("种子弹射", BLAST_SEED_DAMAGE, False, "item")
            return

    def _maybe_cross_lattice(self, projectile: Projectile) -> None:
        """提案 §13.10-B 晶格连线：玩家弹穿过连线 → 小范围减速（不造成伤害）。"""
        for line in self._lattice_lines:
            if bool(line["used"]):
                continue
            start = line["start"]
            end = line["end"]
            assert isinstance(start, pygame.Vector2) and isinstance(end, pygame.Vector2)
            segment = end - start
            length_squared = segment.length_squared()
            if length_squared <= 1e-6:
                continue
            t = max(0.0, min(1.0, (projectile.position - start).dot(segment) / length_squared))
            closest = start + segment * t
            if closest.distance_squared_to(projectile.position) > 6 ** 2:
                continue
            line["used"] = True
            for enemy in self._live_enemies():
                if enemy.position.distance_squared_to(closest) <= LATTICE_SLOW_RADIUS ** 2:
                    enemy.slow_time = max(enemy.slow_time, LATTICE_SLOW_TIME)
                    enemy.slow_factor = min(enemy.slow_factor, 0.6)
            self._impact_pulses.append(ImpactPulse(closest.copy(), max_radius=16,
                                                   color=(200, 170, 255)))
            return

    def _maybe_swap_projectile_element(self, projectile: Projectile) -> None:
        """提案 §13.8.2 换相类道具：弹体穿过元素区域时换一次元素（不加伤害）。

        - `carve_rune`（`element_swap_generic`）：任何武器弹都换
        - `void_lens`（`element_swap`）：只有法术弹换
        """
        if projectile.element_swapped or not self._elemental_grounds:
            return
        wants = (float(self._item_effects.get("element_swap_generic", 0)) > 0
                 or (float(self._item_effects.get("element_swap", 0)) > 0
                     and projectile.tag == "spell"))
        if not wants:
            return
        for ground in self._elemental_grounds:
            if ground.position.distance_squared_to(projectile.position) > ground.radius ** 2:
                continue
            projectile.element = ground.element
            projectile.element_swapped = True
            self._impact_pulses.append(ImpactPulse(projectile.position.copy(),
                                                   max_radius=8,
                                                   color=ELEMENT_STATUS_COLORS.get(
                                                       ground.element, HUD_LAYOUT.CYAN)))
            return

    def _update_projectiles(self, dt: float) -> None:
        alive: list[Projectile] = []
        pending_shards: list[Projectile] = []
        for projectile in self._projectiles:
            projectile.update(dt, self._enemies)
            self._hit_mutable_spore(projectile)
            self._hit_blast_seed(projectile)
            self._maybe_swap_projectile_element(projectile)
            if self._lattice_lines:
                self._maybe_cross_lattice(projectile)
            # 撞到障碍物即消失（子弹不能穿墙）
            if self._bullet_blocked(projectile.position):
                continue
            target = next((enemy for enemy in self._enemies
                           if projectile.position.distance_squared_to(enemy.position) <= (projectile.radius + enemy.radius) ** 2), None)
            if target is not None:
                if (target.kind == "mirror"
                        and (-projectile.velocity.normalize()).dot(target.facing) > 0.35):
                    # 正面镜片是减伤而不是免疫：完全免疫会让一只镜面傀儡
                    # 把战斗房卡成永远清不掉（它会一直正面朝玩家）。
                    target.hit_flash = 0.04
                    glancing = projectile.damage * MIRROR_FRONT_DAMAGE_SCALE
                    self._record_damage("镜面正面", glancing, False, "projectile")
                    target.take_damage(glancing)
                    continue
                critical = self._upgrade_rng.random() < min(0.60, self._run_stats["crit_chance"])
                if self._guaranteed_crit_time > 0:
                    # §8.2 C12：闪避后的第一击必暴
                    critical = True
                    self._guaranteed_crit_time = 0.0
                damage = projectile.damage
                if critical:
                    damage *= 1.5 + self._run_stats["crit_damage"]
                if has_hook(self._curses, "cyclops_fire") and target is self._focus_target:
                    damage *= 1.0 + CYCLOPS_FOCUS_BONUS
                self._record_damage(f"武器:{projectile.tag}", damage, critical, "projectile")
                # 首领的击退削弱统一在 Enemy.take_damage 里做，这里不再重复缩放
                knockback = (projectile.velocity.normalize()
                             * (PROJECTILE_KNOCKBACK * (1 + self._run_stats["knockback"])))
                target.take_damage(damage, knockback,
                                   ignore_shield=projectile.ignore_shield)
                self._apply_element_hit(target, projectile.element, damage, "projectile")
                if projectile.freeze_on_hit:
                    target.apply_freeze(0.9)
                    self._impact_pulses.append(ImpactPulse(target.position.copy(),
                                                           max_radius=22,
                                                           color=(167, 236, 255)))
                if not projectile.split_shot:
                    # 提案 §13.8.2 split_prism：副弹不触发回声/命中爆炸/击杀经济等命中类效果
                    self._apply_hit_item_effects(target, damage)
                self._last_hit_kind = target.kind
                self._spawn_hit_spark(target.position, projectile)
                self._spawn_damage_number(target.position, damage, critical)
                echo_stacks = int(self._item_effects.get("echo_pulse", 0))
                if echo_stacks > 0 and self._effect_cooldowns.get("echo_pulse", 0.0) <= 0:
                    # 提案 §13.8.3：回声固定原伤害的 25%、0.8 秒内置冷却、不叠层
                    self._effect_cooldowns["echo_pulse"] = ECHO_COOLDOWN
                    pulse_damage = damage * ECHO_RATIO
                    self._impact_pulses.append(ImpactPulse(target.position.copy()))
                    for nearby in self._enemies:
                        if (nearby is not target and nearby.health > 0
                                and nearby.position.distance_squared_to(target.position) <= 22**2):
                            nearby.take_damage(pulse_damage)
                    self._record_damage("echo_shard", pulse_damage, critical, "splash")
                if projectile.tag == "spell":
                    target.slow_time = 1.5
                    target.slow_factor = 0.55
                elif projectile.tag == "summon":
                    for nearby in self._enemies:
                        if nearby is not target and nearby.position.distance_squared_to(target.position) <= 20**2:
                            nearby.take_damage(damage * 0.45)
                if projectile.spray_shards > 0:
                    # 破片乌鸦：命中喷出两片灰紫羽刃（每片 45% 伤害），
                    # 先收集到 pending_shards，循环结束才入场 —— 否则会在同一帧
                    # 里立刻二次判定，变成无限连锁。
                    shards = min(4, projectile.spray_shards)
                    base_angle = projectile.velocity.angle_to(pygame.Vector2(1, 0))
                    for index in range(shards):
                        spread = 24.0 * (index - (shards - 1) / 2.0)
                        pending_shards.append(Projectile(
                            target.position.copy(),
                            pygame.Vector2(1, 0).rotate(base_angle + spread) * 240,
                            damage=damage * 0.45, tag="summon", radius=2,
                            element=projectile.element))
                projectile.hits += 1
                if (projectile.pierce_needle
                        and projectile.hits >= PIERCE_NEEDLE_HITS):
                    # 提案 §13.8.2 星针：穿透到第 3 个目标后插一枚减速针，不再继续穿透
                    self._elemental_grounds.append(ElementalGround(
                        target.position.copy(), "ice", radius=14,
                        time_left=PIERCE_NEEDLE_TIME, tick_timer=0.0,
                        intensity=2.0))
                    self._impact_pulses.append(ImpactPulse(target.position.copy(),
                                                           max_radius=14,
                                                           color=(151, 229, 255)))
                    continue
                if projectile.pierce > 0:
                    projectile.pierce -= 1
                    # Lv4 起穿透衰减从 0.75 放宽到 0.9（机制升级，不是纯加伤）
                    projectile.damage *= (0.90 if projectile.forge_tier >= 4 else 0.75)
                    projectile.position += projectile.velocity.normalize() * 5
                    alive.append(projectile)
                elif projectile.ricochet > 0:
                    candidates = [enemy for enemy in self._enemies if enemy is not target and enemy.health > 0
                                 and enemy.position.distance_squared_to(target.position) <= 96**2]
                    if candidates:
                        next_target = min(candidates,
                                          key=lambda enemy: enemy.position.distance_squared_to(target.position))
                        direction = next_target.position - target.position
                        if direction.length_squared() > 0:
                            projectile.position = target.position.copy()
                            projectile.velocity = direction.normalize() * projectile.velocity.length()
                            # 提案 §13.8.2 折射晶核：每次弹跳衰减到前一跳的 65%，最多 2 跳
                            projectile.damage *= (BOUNCE_DECAY
                                                  if self._item_effects.get("bounce_decay", 0) > 0
                                                  else 0.72)
                            projectile.ricochet -= 1
                            alive.append(projectile)
                continue
            if self._room.bounds.inflate(40, 40).collidepoint(projectile.position):
                alive.append(projectile)
        self._projectiles = alive
        if pending_shards:
            self._projectiles.extend(pending_shards)
        survivors: list[Enemy] = []
        for enemy in self._enemies:
            if enemy.health > 0:
                survivors.append(enemy)
            else:
                # §7：普通敌人死亡要播碎解动画，而不是瞬间消失
                if not enemy.is_boss and (enemy.kind, "death") in self._enemy_frames:
                    self._dying_enemies.append((enemy, 0.0))
                # §7 玻璃刺猬：死亡时八向崩刺（玻璃碎裂的代价）
                if enemy.kind == "hedgehog":
                    for index in range(HEDGEHOG_SPIKE_COUNT):
                        angle = 360.0 / HEDGEHOG_SPIKE_COUNT * index
                        self._enemy_projectiles.append(EnemyProjectile(
                            enemy.position.copy(),
                            pygame.Vector2(1, 0).rotate(angle) * HEDGEHOG_SPIKE_SPEED,
                            HEDGEHOG_SPIKE_DAMAGE, radius=3, art="crystal"))
                # 提案 §13.8.2 炉心余烬：每房第一次击杀精英掉一枚炉渣币（只能抵锻造费）
                if (float(self._item_effects.get("forge_slag", 0)) > 0
                        and not self._forge_slag_used and enemy.is_elite):
                    self._forge_slag_used = True
                    self._forge_slag_credit += FORGE_SLAG_DISCOUNT
                    self._push_toast(
                        f"炉心余烬：获得炉渣币（锻造价 −{FORGE_SLAG_DISCOUNT}）", 2.0)
                # 提案 §13.10-B 灰烬王冠：击杀燃烧中的敌人 → 积累一次闪避火线
                if (float(self._item_effects.get("ash_crown_line", 0)) > 0
                        and (enemy.has_element("burning") or enemy.has_element("fire"))
                        and self._ash_crown_used + self._ash_crown_ready < ASH_CROWN_ROOM_CAP):
                    self._ash_crown_ready += 1
                # 提案 §13.10-B 爆裂种子：精英死亡留下 3 枚种子
                if (float(self._item_effects.get("blast_seed", 0)) > 0 and enemy.is_elite):
                    for index in range(BLAST_SEED_COUNT):
                        offset = pygame.Vector2(10, 0).rotate(120.0 * index)
                        self._blast_seeds.append(enemy.position + offset)
                # 提案 §13.10-B 镀金矿脉：首次击杀精英同时掉金币与材料，任由玩家挑
                if (float(self._item_effects.get("gilded_choice", 0)) > 0
                        and not self._gilded_choice_used and enemy.is_elite):
                    self._gilded_choice_used = True
                    self._drops.append(Drop(enemy.position + pygame.Vector2(-12, 0),
                                            "gold", 18))
                    material = next(iter(self._special_specs), "")
                    if material:
                        self._drops.append(Drop(enemy.position + pygame.Vector2(12, 0),
                                                "material", 1, item_id=material))
                    self._push_toast("镀金矿脉：金币和材料各掉一份，只能捡一个方向", 2.2)
                # 提案 §13.8.2 焚核：每房第一次击杀「燃烧中的精英」→ 火焰传到最多 2 个目标
                if (float(self._item_effects.get("burn_spread", 0)) > 0
                        and not self._burn_spread_used
                        and enemy.is_elite
                        and (enemy.has_element("burning") or enemy.has_element("fire"))):
                    self._burn_spread_used = True
                    neighbours = sorted(
                        (other for other in self._live_enemies()
                         if other is not enemy
                         and other.position.distance_squared_to(enemy.position) <= 90 ** 2),
                        key=lambda other: other.position.distance_squared_to(enemy.position))
                    for other in neighbours[:BURN_SPREAD_TARGETS]:
                        other.apply_element("burning", 3.0)
                        self._note_element_status(other, "burning")
                        self._impact_pulses.append(ImpactPulse(other.position.copy(),
                                                               max_radius=14,
                                                               color=(255, 140, 80)))
                    self._push_toast("焚核：火焰蔓延到邻近目标", 1.6)
                # 提案 §13.8.2 余烬结：燃烧中的敌人死亡留下短火线（每房 8 次）
                if (float(self._item_effects.get("ember_death_line", 0)) > 0
                        and self._ember_death_lines < EMBER_DEATH_LINE_ROOM_CAP
                        and (enemy.has_element("burning") or enemy.has_element("fire"))):
                    self._ember_death_lines += 1
                    self._elemental_grounds.append(ElementalGround(
                        enemy.position.copy(), "fire", radius=14,
                        time_left=EMBER_DEATH_LINE_TIME, tick_timer=0.0,
                        intensity=3.0))
                # 提案 §13.8.1 玻璃棘轮：连杀计数
                if float(self._item_effects.get("kill_streak_heal", 0)) > 0:
                    self._kill_streak += 1
                # 道具「击杀触发」：击杀爆炸 / 击杀回血。
                # 提案 §13.8.3：爆发只取「拥有的最高一档」，不吃伤害加成、不再叠乘，
                # 也不会再触发击杀爆炸/回血/金币/经验（这里直接 take_damage，不走命中入口）。
                burst_ratio = self._kill_burst_best_ratio()
                if burst_ratio > 0:
                    radius = KILL_BURST_RADIUS
                    self._impact_pulses.append(ImpactPulse(enemy.position.copy(),
                                                           max_radius=round(radius),
                                                           color=(255, 120, 90)))
                    burst = KILL_BURST_BASE * burst_ratio
                    for nearby in self._enemies:
                        if (nearby is not enemy and nearby.health > 0
                                and nearby.position.distance_squared_to(enemy.position) <= radius ** 2):
                            nearby.take_damage(burst)
                            self._record_damage("击杀爆炸", burst, False, "item")
                heal_on_kill = min(HEAL_ON_KILL_CAP,
                                   self._item_effects.get("heal_on_kill", 0.0))
                if heal_on_kill > 0:
                    # 提案 §13.8.3：每房最多回 6 点、同一秒最多 1 点
                    budget_left = HEAL_ON_KILL_ROOM_BUDGET - self._heal_on_kill_room
                    second_left = HEAL_ON_KILL_PER_SECOND - self._heal_on_kill_second
                    amount = min(heal_on_kill * self._curse_mult("healing"),
                                 budget_left, second_left)
                    if amount > 0:
                        healed = self._heal_player(amount)
                        self._heal_on_kill_room += healed
                        self._heal_on_kill_second += healed
                if "splitter" in enemy.affixes:
                    # 裂殖：死亡时在尸体两侧各生一只小怪（继承本体 30% 血量）
                    for offset in (-9, 9):
                        spawnling = Enemy(enemy.x + offset, enemy.y,
                                          health=max(6.0, enemy.max_health * 0.30),
                                          radius=max(4, enemy.radius - 2),
                                          speed=enemy.base_speed * 0.9, kind="swarm")
                        spawnling.summoned = True
                        self._enemies.append(spawnling)
                    self._impact_pulses.append(ImpactPulse(enemy.position.copy(),
                                                           max_radius=22,
                                                           color=(0xB4, 0x8C, 0xFF)))
                if "volatile" in enemy.affixes:
                    # 易爆词缀：死亡时对周围敌人与玩家各造成少量伤害。
                    self._impact_pulses.append(ImpactPulse(enemy.position.copy(),
                                                           max_radius=26,
                                                           color=(255, 150, 60)))
                    for nearby in self._enemies:
                        if (nearby is not enemy and nearby.health > 0
                                and nearby.position.distance_squared_to(enemy.position) <= 26 ** 2):
                            nearby.take_damage(8.0)
                    if (pygame.Vector2(self._player.x, self._player.y)
                            .distance_squared_to(enemy.position) <= 26 ** 2):
                        self._damage_player(6.0, enemy.position)
                if enemy.boss_add:
                    # 场景造物被击破：给首领易伤（策划案 §12）
                    self._on_boss_add_defeated(enemy)
                if enemy.kind == "thief" and enemy.carried_value > 0:
                    self._drops.append(Drop(enemy.position.copy(), "gold", enemy.carried_value))
                # 材料只从受控来源掉落；普通小怪与可破坏物不掉材料。
                if enemy.is_boss:
                    # 小首领/最终首领：首次保底一件未持有材料，之后 35%。
                    material = self._miniboss_material()
                    if material is not None:
                        self._drops.append(Drop(enemy.position.copy(), "material", 1,
                                                item_id=material))
                elif enemy.kind in ELITE_MATERIAL_KINDS:
                    material = self._roll_material("精英职责", MATERIAL_BASE_DROP_CHANCE)
                    if material is not None:
                        self._drops.append(Drop(enemy.position.copy(), "material", 1,
                                                item_id=material))
                audio.play("enemy_die")
                # 提案 §3：经验与金币来自「每房预算」，怪物数量不再线性决定总收益。
                # 召唤/分裂体只继承 10% 经验且不给金币（不能凭空造资源）。
                summoned = bool(getattr(enemy, "summoned", False))
                exp_amount, gold_amount = self._kill_reward(enemy, summoned=summoned)
                # §8.2 C14 饥饿核心：每 15 击杀叠 1 层伤害（最多 10 层）
                self._hungry_kill_count += 1
                if has_hook(self._curses, "hungry_core"):
                    self._hungry_stacks = min(HUNGRY_MAX_STACKS,
                                              self._hungry_kill_count // HUNGRY_KILL_STEP)
                drops_here = [Drop(enemy.position.copy(), "experience", exp_amount)]
                if gold_amount > 0:
                    drops_here.append(Drop(enemy.position + pygame.Vector2(8, 0), "gold",
                                           gold_amount))
                self._drops.extend(drops_here)
                # 幸运只提高奖励掉落概率，不参与任何伤害计算。
                # 幸运对掉率的乘数放大到 2.4 倍斜率：不堆幸运几乎不掉，堆了才明显
                item_chance = min(LUCK_DROP_CHANCE_CAP,
                                  ITEM_DROP_BASE_CHANCE
                                  * (1 + 1.5 * self._run_stats["luck"]))
                if self._upgrade_rng.random() < item_chance:
                    item_id = self._roll_item_id()
                    self._drops.append(Drop(enemy.position.copy(), "item", 1, item_id=item_id))
                # 精英/首领有概率直接掉武器（拾取后由玩家选槽位安装）
                weapon_chance = min(LUCK_DROP_CHANCE_CAP * 2,
                                    WEAPON_DROP_CHANCE
                                    * (1 + 1.6 * self._run_stats["luck"]))
                if ((enemy.is_boss or enemy.kind in ELITE_MATERIAL_KINDS)
                        and self._upgrade_rng.random() < weapon_chance):
                    weapon_id = self._roll_weapon_id()
                    if weapon_id:
                        self._drops.append(Drop(enemy.position.copy(), "weapon", 1,
                                                item_id=weapon_id))
                if enemy.kind == "spawner" and self._enemies_to_spawn > 0:
                    for offset in (pygame.Vector2(-7, 0), pygame.Vector2(7, 0), pygame.Vector2(0, 7)):
                        if len(survivors) < self._alive_limit:
                            spawnling = Enemy(enemy.x + offset.x, enemy.y + offset.y,
                                              health=6.0, radius=3, speed=90.0, kind="swarm")
                            spawnling.summoned = True
                            survivors.append(spawnling)
        self._enemies = survivors
        # 清场判定只对战斗房有效：功能房本来就没有敌人，
        # 若在这里也判清场会立刻开门，玩家一进功能房就被传送走。
        if (self._route.current.kind in BATTLE_KINDS
                and self._enemies_to_spawn == 0 and not self._enemies
                and not self._special_casts):
            # §8.2 C19 逆行沙漏：清场后再追加一小批敌人（每房只追加一次）
            if has_hook(self._curses, "reversed_hourglass") and not self._hourglass_paid:
                self._hourglass_paid = True
                self._enemies_to_spawn = HOURGLASS_EXTRA_ENEMIES
                self._spawn_timer = 0.0
                self._push_toast("逆行沙漏：敌人又涌上来了一批")
                return
            if not self._room_cleared:
                self._room_cleared = True
                self._portal_anim = PORTAL_OPEN_TIME
                self._grant_room_clear_reward()

    def _grant_room_clear_reward(self) -> None:
        """清场奖励：小首领/最终首领四选一（策划案：至少一件罕见）。"""
        node = self._route.current
        if node.kind not in (RoomKind.MINIBOSS, RoomKind.FINAL_BOSS):
            return
        if self._reward_pending or self._reward_taken:
            return
        self._roll_reward_options(4)
        self._room_panel_title = f"{node.name} 击破 · 四选一"
        self._room_panel_lines = []
        self._room_panel_pending = True

    def _apply_hit_item_effects(self, target: Enemy, damage: float) -> None:
        """命中触发的道具效果：减速、点燃、爆炸、连锁、吸血、钉住。"""
        self._apply_hunter_mark(target, damage)
        self._apply_turret_mark_hit(target)
        if (float(self._item_effects.get("ember_vein_mark", 0)) > 0
                and (target.has_element("burning") or target.has_element("fire"))
                and target.reaction_cooldowns.get("ember_vein", 0.0) <= 0):
            # 提案 §13.10-B 余烬导管：燃烧敌被命中时引燃脚下一小片油迹
            target.reaction_cooldowns["ember_vein"] = EMBER_VEIN_COOLDOWN
            self._elemental_grounds.append(ElementalGround(
                target.position.copy(), "fire", radius=12, time_left=1.0,
                tick_timer=0.0, intensity=2.0))
        if float(self._item_effects.get("hook_snag", 0)) > 0:
            # 提案 §13.10-B 钩刺：挂住 0.6 秒并拖慢身后的普通敌（首领只减速）
            target.slow_time = max(target.slow_time, HOOK_SNAG_TIME)
            target.slow_factor = min(target.slow_factor,
                                     HOOK_SNAG_BOSS_SLOW if target.is_boss else HOOK_SNAG_SLOW)
            behind = pygame.Vector2(-target.facing.x, -target.facing.y)
            for other in self._live_enemies():
                if other is target:
                    continue
                offset = other.position - target.position
                if offset.length_squared() > 26 ** 2:
                    continue
                other.slow_time = max(other.slow_time, HOOK_SNAG_TIME)
                other.slow_factor = min(other.slow_factor, 0.8)
        if float(self._item_effects.get("toxin_trail", 0)) > 0:
            # 提案 §13.8.1 毒瓶：改成毒素附着（不再点燃），同一目标 3 秒一次
            if target.reaction_cooldowns.get("toxin_hit", 0.0) <= 0:
                target.reaction_cooldowns["toxin_hit"] = TOXIN_TRAIL_COOLDOWN
                target.apply_element("poison", 4.0)
                self._note_element_status(target, "poison")
                self._elemental_grounds.append(ElementalGround(
                    target.position.copy(), "poison", radius=12,
                    time_left=TOXIN_TRAIL_TIME, tick_timer=0.0,
                    intensity=max(2.0, damage * 0.15)))
        if self._item_effects.get("nail_pin", 0.0) > 0:
            # 提案 §13.8.1 锈钉：钉住普通敌 0.25 秒，首领只减速 5%
            if target.reaction_cooldowns.get("nail_pin", 0.0) <= 0:
                target.reaction_cooldowns["nail_pin"] = NAIL_PIN_TARGET_COOLDOWN
                if target.is_boss:
                    target.slow_time = max(target.slow_time, NAIL_PIN_BOSS_TIME)
                    target.slow_factor = min(target.slow_factor, NAIL_PIN_BOSS_SLOW)
                else:
                    target.apply_freeze(NAIL_PIN_TIME)
                self._impact_pulses.append(ImpactPulse(target.position.copy(),
                                                       max_radius=10,
                                                       color=(0xC6, 0xD2, 0xE0)))
        slow = self._item_effects.get("slow_on_hit", 0.0)
        if slow > 0:
            if self._item_effects.get("crit_slow_bonus", 0) > 0:
                # 提案 §13.8.2 棱珠：命中减速固定 4%/0.7 秒（暴击另有 10%，见暴击钩子）
                target.slow_time = max(target.slow_time, PRISM_SLOW_TIME)
                target.slow_factor = min(target.slow_factor, 1.0 - PRISM_SLOW_BASE)
            else:
                target.slow_time = max(target.slow_time, 1.2)
                target.slow_factor = min(target.slow_factor, max(0.35, 1.0 - 0.12 * slow))
        if self._item_effects.get("burn_on_hit", 0.0) > 0:
            self._apply_element_hit(target, "fire", damage * 0.4, "item")
        explode = self._item_effects.get("explode_on_hit", 0.0)
        if explode > 0 and self._effect_cooldowns.get("explode_on_hit", 0.0) <= 0:
            # 提案 §13.8.3：0.8 秒一次、命中伤害的 20%、最多 3 个目标，且不再触发道具
            self._effect_cooldowns["explode_on_hit"] = EXPLODE_COOLDOWN
            radius = 24.0
            self._impact_pulses.append(ImpactPulse(target.position.copy(),
                                                   max_radius=round(radius),
                                                   color=(255, 168, 96)))
            victims = [enemy for enemy in self._live_enemies()
                       if enemy is not target
                       and enemy.position.distance_squared_to(target.position) <= radius ** 2]
            victims.sort(key=lambda enemy: enemy.position.distance_squared_to(target.position))
            burst = damage * EXPLODE_RATIO
            for nearby in victims[:EXPLODE_MAX_TARGETS]:
                nearby.take_damage(burst)
                self._record_damage("命中爆炸", burst, False, "item")
        chain = self._item_effects.get("chain_hit", 0.0)
        if chain > 0 and self._effect_cooldowns.get("chain_hit", 0.0) <= 0:
            # 提案 §13.8.3：0.8 秒一次、只跳一个新目标、伤害 25%（不随件数放大）
            self._effect_cooldowns["chain_hit"] = CHAIN_COOLDOWN
            candidates = [enemy for enemy in self._live_enemies()
                          if enemy is not target
                          and enemy.position.distance_squared_to(target.position) <= 90 ** 2]
            if candidates:
                linked = min(candidates,
                             key=lambda enemy: enemy.position.distance_squared_to(target.position))
                linked_damage = damage * CHAIN_RATIO
                linked.take_damage(linked_damage)
                linked.apply_element("conductive", 2.0)
                self._record_damage("连锁", linked_damage, False, "item")
                self._impact_pulses.append(ImpactPulse(linked.position.copy(), max_radius=16,
                                                       color=(255, 226, 107)))
        lifesteal = self._item_effects.get("lifesteal", 0.0)
        if lifesteal > 0:
            # 三道闸：单次封顶 + 每秒封顶，避免多武器同时命中时瞬间回满
            healed = min(damage * lifesteal * self._curse_mult("healing"),
                         LIFESTEAL_PER_HIT_CAP)
            per_second_budget = (self._player.max_health * LIFESTEAL_PER_SECOND_CAP
                                 - self._lifesteal_healed_this_second)
            healed = max(0.0, min(healed, per_second_budget))
            if healed > 0:
                healed = self._heal_player(healed)
                self._lifesteal_healed_this_second += healed

    def _apply_crit_item_effects(self, target: Enemy, damage: float) -> None:
        """提案 §13.8.2：暴击兑现类道具（破绽标记 / 照亮预兆 / 暴击减速）。"""
        if float(self._item_effects.get("crit_weak_point", 0)) > 0:
            # 冷透镜：首次暴击精英/首领 → 破绽 2 秒（期间受伤 +5%）
            if ((target.is_elite or target.is_boss)
                    and target.reaction_cooldowns.get("weak_point", 0.0) <= 0):
                target.reaction_cooldowns["weak_point"] = CRIT_WEAK_POINT_COOLDOWN
                target.weak_point_time = CRIT_WEAK_POINT_TIME
                self._spawn_float_label(target.position, "破绽", HUD_LAYOUT.GOLD)
                self._impact_pulses.append(ImpactPulse(target.position.copy(),
                                                       max_radius=18,
                                                       color=HUD_LAYOUT.GOLD))
        if float(self._item_effects.get("crit_illuminate", 0)) > 0:
            # 亮透镜：暴击时照亮对方的弹幕来源，只给信息不加伤
            if target.reaction_cooldowns.get("illuminate", 0.0) <= 0:
                target.reaction_cooldowns["illuminate"] = 1.0
                for bullet in self._enemy_projectiles:
                    if bullet.position.distance_squared_to(target.position) <= 120 ** 2:
                        self._impact_pulses.append(ImpactPulse(bullet.position.copy(),
                                                               max_radius=8,
                                                               color=(200, 230, 255)))
        if float(self._item_effects.get("lattice_line", 0)) > 0:
            # 提案 §13.10-B 晶格连线：暴击时在目标与最近的敌人之间拉一条线
            others = [enemy for enemy in self._live_enemies() if enemy is not target]
            if others:
                partner = min(others, key=lambda enemy: enemy.position
                              .distance_squared_to(target.position))
                self._lattice_lines.append({"start": target.position.copy(),
                                            "end": partner.position.copy(),
                                            "used": False})
                if len(self._lattice_lines) > 4:
                    del self._lattice_lines[:-4]
        if float(self._item_effects.get("crit_windup_cut", 0)) > 0:
            # 提案 §13.8.2 快速引信：暴击削减目标蓄力条（普通 15%、首领 8%）
            cut = CRIT_WINDUP_CUT_BOSS if target.is_boss else CRIT_WINDUP_CUT
            if target.boss_windup > 0:
                target.boss_windup = max(0.0, target.boss_windup * (1.0 - cut))
                self._spawn_float_label(target.position, "削蓄力", HUD_LAYOUT.CYAN)
            elif target.attack_windup > 0:
                target.attack_windup = max(0.0, target.attack_windup * (1.0 - cut))
                self._spawn_float_label(target.position, "削蓄力", HUD_LAYOUT.CYAN)
        if float(self._item_effects.get("crit_slow_bonus", 0)) > 0:
            # 棱珠：暴击把命中减速从 4% 抬到 10%（不加伤害）
            target.slow_time = max(target.slow_time, PRISM_SLOW_TIME)
            target.slow_factor = min(target.slow_factor, 1.0 - PRISM_SLOW_CRIT)

    def _apply_turret_mark_hit(self, target: Enemy) -> None:
        """提案 §13.10-B 哨兵之眼：命中被炮台标记的目标会削减它的蓄力条。"""
        if float(self._item_effects.get("turret_mark", 0)) <= 0:
            return
        if target is not self._turret_mark_target:
            return
        if target.boss_windup > 0:
            target.boss_windup = max(0.0, target.boss_windup * (1.0 - CRIT_WINDUP_CUT))
        elif target.attack_windup > 0:
            target.attack_windup = max(0.0, target.attack_windup * (1.0 - CRIT_WINDUP_CUT))
        self._turret_mark_target = None
        self._turret_mark_time = 0.0
        self._spawn_float_label(target.position, "削蓄力", HUD_LAYOUT.CYAN)

    def _apply_hunter_mark(self, target: Enemy, damage: float) -> None:
        """提案 §13.8.1 猎手标记：对精英/首领每 2 秒的首次命中追加一次 25% 基础伤害。"""
        if float(self._item_effects.get("hunter_mark", 0)) <= 0:
            return
        if not (target.is_elite or target.is_boss):
            return
        if target.reaction_cooldowns.get("hunter_mark", 0.0) > 0:
            return
        target.reaction_cooldowns["hunter_mark"] = HUNTER_MARK_COOLDOWN
        extra = max(1.0, damage * HUNTER_MARK_RATIO)
        target.take_damage(extra)
        self._record_damage("猎手标记", extra, False, "item")
        self._impact_pulses.append(ImpactPulse(target.position.copy(), max_radius=14,
                                              color=(255, 200, 96)))

    def _apply_melee_item_effects(self, target: Enemy, damage: float) -> None:
        """只有近战命中才生效的道具（提案 §13.8.1：磨石破甲、油布近战回血）。"""
        self._apply_hunter_mark(target, damage)
        self._apply_turret_mark_hit(target)
        if self._item_effects.get("armor_break", 0.0) > 0:
            # 磨石：对「同一目标」第 3 次近战命中破甲（首领只破 1 秒）
            streak = int(target.reaction_cooldowns.get("armor_break_hits", 0.0)) + 1
            if streak >= ARMOR_BREAK_HITS:
                target.reaction_cooldowns["armor_break_hits"] = 0.0
                target.vulnerable_time = max(
                    target.vulnerable_time,
                    ARMOR_BREAK_BOSS_TIME if target.is_boss else ARMOR_BREAK_TIME)
                self._impact_pulses.append(ImpactPulse(target.position.copy(),
                                                       max_radius=18,
                                                       color=(255, 200, 96)))
            else:
                target.reaction_cooldowns["armor_break_hits"] = float(streak)
                target.reaction_cooldowns["armor_break_timer"] = ARMOR_BREAK_WINDOW
        if (float(self._item_effects.get("low_hp_knockback", 0)) > 0
                and not self._low_hp_knock_used
                and self._player.max_health > 0
                and self._player.health / self._player.max_health <= LOW_HP_THRESHOLD):
            # 提案 §13.10-B 铁骨髓：残血时一次重击退（只保命，不加伤害）
            self._low_hp_knock_used = True
            offset = target.position - pygame.Vector2(self._player.x, self._player.y)
            direction = (offset.normalize() if offset.length_squared() > 1e-6
                         else pygame.Vector2(1, 0))
            push = MELEE_KNOCKBACK * LOW_HP_KNOCKBACK_SCALE
            target.x += direction.x * push
            target.y += direction.y * push
            self._push_toast("铁骨髓：残血重击退", 1.4)
        if (float(self._item_effects.get("storm_jump", 0)) > 0
                and self._effect_cooldowns.get("storm_jump", 0.0) <= 0
                and target.has_element("conductive")):
            # 提案 §13.8.1 雷结：雷附着的敌人被近战命中时向最近目标跳一次
            others = [enemy for enemy in self._live_enemies()
                      if enemy is not target
                      and enemy.position.distance_squared_to(target.position) <= 90 ** 2]
            if others:
                self._effect_cooldowns["storm_jump"] = STORM_JUMP_COOLDOWN
                linked = min(others, key=lambda enemy: enemy.position
                             .distance_squared_to(target.position))
                jump_damage = max(1.0, damage * STORM_JUMP_RATIO)
                linked.take_damage(jump_damage)
                linked.apply_element("conductive", 2.0)
                self._record_damage("雷电跳跃", jump_damage, False, "item")
                self._impact_pulses.append(ImpactPulse(linked.position.copy(),
                                                       max_radius=14,
                                                       color=(255, 226, 107)))
        melee_heal = self._item_effects.get("melee_lifesteal", 0.0)
        if melee_heal > 0:
            # 油布：单次 0.2、每秒最多 0.6，只看近战命中
            budget = MELEE_LIFESTEAL_PER_SECOND - self._melee_heal_this_second
            amount = min(MELEE_LIFESTEAL_PER_HIT * melee_heal, budget)
            if amount > 0:
                healed = self._heal_player(amount * self._curse_mult("healing"))
                self._melee_heal_this_second += healed

    def _note_element_status(self, target: "Enemy", status: str) -> None:
        """附着生效时在怪身上打一个小字标签（同一只怪同一种附着 0.5 秒内不重复）。"""
        label = ELEMENT_STATUS_LABELS.get(status)
        if label is None:
            return
        color = ELEMENT_STATUS_COLORS.get(status, HUD_LAYOUT.CYAN)
        self._spawn_float_label(target.position, label, color, key=(id(target), status))

    def _apply_element_hit(
        self, target: Enemy, element: str, hit_damage: float, attack_kind: str = "projectile"
    ) -> None:
        # 记住最后一击的元素：潮汐贤者的冰柱要「火融」才算破盾（策划案 §12）
        target.last_hit_element = element
        if target.trigger_element_node_stun(element):
            # 元素节点被正确元素命中：首领瘫痪 3 秒（策划案 §12 阶段三）
            self._push_toast("元素节点共鸣：裂界炉心瘫痪 3 秒", 1.8)
            self._impact_pulses.append(ImpactPulse(target.position.copy(), max_radius=40,
                                                  color=HUD_LAYOUT.GOLD))
        if element == "wet":
            target.apply_element("wet", 4.0)
            self._note_element_status(target, "wet")
            if target.has_element("conductive"):
                self._trigger_conductive_reaction(target, hit_damage)
        elif element == "lightning":
            if target.has_element("wet"):
                self._trigger_conductive_reaction(target, hit_damage)
            elif target.has_element("metalized"):
                self._trigger_overload_reaction(target, hit_damage)
            elif target.has_element("poison") or target.has_element("corroded"):
                # 毒素 + 雷电 = 腐蚀导电（美术清单 §5）
                self._trigger_corrode_conductive_reaction(target, hit_damage)
            else:
                target.apply_element("conductive", 3.0)
                self._note_element_status(target, "conductive")
        elif element == "metal":
            target.apply_element("metalized", 4.0)
            self._note_element_status(target, "metalized")
        elif element == "arcane":
            target.apply_element("arcane", 5.0)
            self._note_element_status(target, "arcane")
        elif element == "fire":
            if target.has_element("ice"):
                # 火 + 冰 = 蒸汽爆发（美术清单 §5）
                self._trigger_steam_reaction(target, hit_damage)
                target.apply_element("burning", 3.0, max_stacks=3, tick_damage=hit_damage * 0.20)
                self._note_element_status(target, "burning")
                return
            target.apply_element("burning", 3.0, max_stacks=3, tick_damage=hit_damage * 0.20)
            self._note_element_status(target, "burning")
            if target.has_element("poison"):
                self._trigger_blast_reaction(target, hit_damage)
        elif element == "poison":
            target.apply_element("poison", 5.0, max_stacks=5, tick_damage=hit_damage * 0.12)
            self._note_element_status(target, "poison")
            if target.has_element("burning"):
                self._trigger_blast_reaction(target, hit_damage)
        elif element == "ice":
            if target.has_element("burning"):
                # 冰打火焰目标：同样是蒸汽爆发（火 + 冰两种触发方向）
                self._trigger_steam_reaction(target, hit_damage)
                return
            previous_stacks = target.element_statuses.get("ice", ElementStatus(0, 0)).stacks
            target.apply_element("ice", 3.0, max_stacks=5)
            self._note_element_status(target, "ice")
            if target.has_element("wet"):
                if target.reaction_cooldowns.get("frost", 0.0) <= 0:
                    radius_scale, damage_scale = self._reaction_modifiers(target)
                    radius = 24 * radius_scale
                    # 湿润 + 冰霜 = 结霜：六角薄冰 + 边缘四枚短冰刺（美术清单 §5）
                    self.spawn_reaction_burst(target.position, "ice", radius=26,
                                              shape="hex", reaction="frost")
                    for enemy in self._enemies:
                        if (enemy.health > 0 and enemy.has_element("wet")
                                and enemy.position.distance_squared_to(target.position) <= radius**2):
                            enemy.element_statuses.pop("wet", None)
                            enemy.reaction_cooldowns["frost"] = self._reaction_cooldown(enemy)
                            enemy.apply_freeze(0.8 * damage_scale)
                    self._impact_pulses.append(ImpactPulse(target.position.copy(), max_radius=round(radius),
                                                           color=(151, 229, 255)))
            elif previous_stacks < 5 <= target.element_statuses["ice"].stacks:
                target.apply_freeze(0.8)
        if attack_kind == "melee" and target.has_element("ice"):
            self._trigger_shatter_reaction(target, hit_damage)

    def _trigger_shatter_reaction(self, primary: Enemy, weapon_damage: float) -> None:
        if primary.reaction_cooldowns.get("shatter", 0.0) > 0:
            return
        self.spawn_reaction_burst(primary.position, "ice", radius=28, shape="shards",
                                  reaction="melt")
        radius_scale, damage_scale = self._reaction_modifiers(primary)
        primary.element_statuses.pop("ice", None)
        primary.reaction_cooldowns["shatter"] = self._reaction_cooldown(primary)
        damage = weapon_damage * 0.80 * damage_scale
        radius = 28 * radius_scale
        for enemy in self._enemies:
            if enemy.health > 0 and enemy.position.distance_squared_to(primary.position) <= radius**2:
                dealt = damage * self._reaction_target_resistance(enemy)
                enemy.take_damage(dealt)
                self._record_damage("shatter_reaction", dealt, False, "ice_impact")
        self._impact_pulses.append(ImpactPulse(primary.position.copy(), max_radius=round(radius), color=(151, 229, 255)))

    def _trigger_overload_reaction(self, primary: Enemy, hit_damage: float) -> None:
        if primary.reaction_cooldowns.get("overload", 0.0) > 0:
            return
        self.spawn_reaction_burst(primary.position, "lightning", radius=26, shape="arc",
                                  reaction="overload")
        radius_scale, damage_scale = self._reaction_modifiers(primary)
        primary.element_statuses.pop("metalized", None)
        primary.reaction_cooldowns["overload"] = self._reaction_cooldown(primary)
        self._overload_fields.append(OverloadField(primary.position.copy(), hit_damage * 0.30 * damage_scale,
                                                   radius=round(26 * radius_scale)))
        self._impact_pulses.append(ImpactPulse(primary.position.copy(), max_radius=round(26 * radius_scale),
                                               color=(255, 226, 107)))

    def _update_overload_fields(self, dt: float) -> None:
        active: list[OverloadField] = []
        for field_effect in self._overload_fields:
            field_effect.time_left -= dt
            field_effect.tick_timer -= dt
            if field_effect.tick_timer <= 1e-9:
                for enemy in self._enemies:
                    if enemy.health > 0 and enemy.position.distance_squared_to(field_effect.position) <= field_effect.radius**2:
                        dealt = field_effect.damage * self._reaction_target_resistance(enemy)
                        enemy.take_damage(dealt)
                        enemy.apply_element("conductive", 3.0)
                        self._record_damage("overload_reaction", dealt, False, "lightning")
                field_effect.tick_timer += 0.5
            if field_effect.time_left > 0:
                active.append(field_effect)
        self._overload_fields = active

    def _trigger_blast_reaction(self, primary: Enemy, hit_damage: float) -> None:
        if primary.reaction_cooldowns.get("blast", 0.0) > 0:
            return
        self.spawn_reaction_burst(primary.position, "fire", radius=30,
                                  leaves_residue=True, residue_element="poison",
                                  shape="cross", reaction="blast")
        radius_scale, damage_scale = self._reaction_modifiers(primary)
        primary.element_statuses.pop("burning", None)
        primary.element_statuses.pop("poison", None)
        primary.reaction_cooldowns["blast"] = self._reaction_cooldown(primary)
        radius = 30 * radius_scale
        damage = hit_damage * damage_scale
        targets = [enemy for enemy in self._enemies
                   if enemy.health > 0 and enemy.position.distance_squared_to(primary.position) <= radius**2]
        for enemy in targets:
            dealt = damage * self._reaction_target_resistance(enemy)
            enemy.take_damage(dealt)
            enemy.apply_element("corroded", 3.0)
            self._record_damage("blast_reaction", dealt, False, "fire_poison")
        self._corrosion_zones.append(CorrosionZone(primary.position.copy(), radius=round(radius)))
        self._impact_pulses.append(ImpactPulse(primary.position.copy(), max_radius=round(radius), color=(255, 137, 64)))

    def _reaction_modifiers(self, primary: Enemy) -> tuple[float, float]:
        """元素反应的范围/伤害修正。

        奥术标记会放大一次反应（提案 §5「奥术标记→元素：复制一次 50% 伤害的弱反应」）；
        法术专精（四把法术武器）额外扩大反应范围 —— 这是机制效率，
        不是统一伤害乘区（提案 §4 / §10.2）。
        """
        radius_scale, damage_scale = 1.0, 1.0
        if primary.has_element("arcane"):
            primary.element_statuses.pop("arcane", None)
            radius_scale, damage_scale = 1.35, 1.20
            # 奥术 + 任一元素 = 折叠扩散：紫色菱形框住反应核心（紫框 0.12s）
            self.spawn_reaction_burst(primary.position, "arcane", radius=30, shape="fold")
        if getattr(self, "_spell_specialised", False):
            radius_scale *= SPELL_SPECIALISED_REACTION_RADIUS
        # 元素调音叉（提案 §13.5）：本房定调元素的**第一次**反应范围放大，
        # 之后同类反应冷却拉长（由 _reaction_cooldown 处理）。
        if (self._tuned_element and not self._tuning_used
                and primary.has_element(self._tuned_element)):
            radius_scale *= TUNING_FORK_RADIUS_BONUS
            self._tuning_used = True
        return radius_scale, damage_scale

    def _reaction_cooldown(self, target: Enemy) -> float:
        """同目标同反应的冷却（提案 §5）：普通 1 秒、首领 2 秒。

        元素调音叉（提案 §13.5）：定调元素用掉首次范围加成之后，
        同类反应的冷却拉长 —— 有明确取舍，不是无脑全收益。
        """
        base = 2.0 if target.is_boss else 1.0
        if (self._tuned_element and self._tuning_used
                and target.has_element(self._tuned_element)):
            base *= TUNING_FORK_COOLDOWN_SCALE
        return base

    @staticmethod
    def _chain_decay(jump: int) -> float:
        """连锁伤害衰减（提案 §5）：100% / 65% / 40%，最多 3 跳。"""
        return CHAIN_DAMAGE_DECAY[min(max(0, jump), len(CHAIN_DAMAGE_DECAY) - 1)]

    @staticmethod
    def _reaction_target_resistance(target: Enemy) -> float:
        return 0.5 if target.is_boss else 1.0

    def _update_corrosion_zones(self, dt: float) -> None:
        active: list[CorrosionZone] = []
        for zone in self._corrosion_zones:
            zone.time_left -= dt
            zone.tick_timer -= dt
            if zone.time_left <= 0:
                continue
            if zone.tick_timer <= 0:
                for enemy in self._enemies:
                    if enemy.health > 0 and enemy.position.distance_squared_to(zone.position) <= zone.radius**2:
                        enemy.apply_element("corroded", 0.6)
                zone.tick_timer = 0.5
            active.append(zone)
        self._corrosion_zones = active

    def _trigger_corrode_conductive_reaction(self, primary: Enemy, hit_damage: float) -> None:
        """毒素 + 雷电 = 腐蚀导电（美术清单 §5）。

        绿雾中亮起黄线，沿「湿润 / 中毒」目标跳链；黄弧只闪 2 帧，
        避免长线遮住弹道。连锁同样走 3 跳 / 100-65-40 衰减。
        """
        if primary.reaction_cooldowns.get("corrode_chain", 0.0) > 0:
            return
        radius_scale, damage_scale = self._reaction_modifiers(primary)
        radius = 40 * radius_scale
        targets = [enemy for enemy in self._live_enemies()
                   if enemy is not primary
                   and (enemy.has_element("poison") or enemy.has_element("wet")
                        or enemy.has_element("corroded"))
                   and enemy.position.distance_squared_to(primary.position) <= radius**2]
        targets.sort(key=lambda enemy: enemy.position.distance_squared_to(primary.position))
        self.spawn_reaction_burst(primary.position, "poison", radius=26, shape="corrode",
                                  reaction="corrode_conductive",
                                  links=[enemy.position for enemy in targets[:3]])
        primary.reaction_cooldowns["corrode_chain"] = self._reaction_cooldown(primary)
        primary.apply_element("corroded", 3.0)
        for jump, enemy in enumerate(targets[:CHAIN_MAX_JUMPS + 1]):
            enemy.apply_element("corroded", 3.0)
            enemy.apply_element("conductive", 2.0)
            dealt = (hit_damage * 0.55 * damage_scale * self._chain_decay(jump)
                     * self._reaction_target_resistance(enemy))
            enemy.take_damage(dealt)
            self._record_damage("corrode_chain_reaction", dealt, False, "poison_lightning")

    def _trigger_steam_reaction(self, primary: Enemy, hit_damage: float) -> None:
        """火 + 冰 = 蒸汽爆发（美术清单 §5）。

        冰面化水（冰状态转湿润）→ 白青蒸汽柱 → 只出现一帧的橙色冲击环；
        白青蒸汽不遮地面危险标记。
        """
        if primary.reaction_cooldowns.get("steam", 0.0) > 0:
            return
        radius_scale, damage_scale = self._reaction_modifiers(primary)
        radius = 28 * radius_scale
        self.spawn_reaction_burst(primary.position, "wet", radius=26, shape="steam",
                                  reaction="steam")
        primary.element_statuses.pop("ice", None)
        primary.element_statuses.pop("wet", None)
        primary.reaction_cooldowns["steam"] = self._reaction_cooldown(primary)
        primary.apply_element("wet", 3.0)
        damage = hit_damage * 0.55 * damage_scale
        for enemy in self._live_enemies():
            if enemy.position.distance_squared_to(primary.position) > radius**2:
                continue
            if enemy.has_element("ice"):
                enemy.element_statuses.pop("ice", None)
                enemy.element_statuses.pop("wet", None)
                enemy.apply_element("wet", 3.0)
            dealt = damage * self._reaction_target_resistance(enemy)
            enemy.take_damage(dealt)
            self._record_damage("steam_reaction", dealt, False, "fire_ice")
        self._impact_pulses.append(ImpactPulse(primary.position.copy(),
                                               max_radius=round(radius),
                                               color=(226, 248, 255)))

    def _trigger_conductive_reaction(self, primary: Enemy, hit_damage: float) -> None:
        if primary.reaction_cooldowns.get("conductive", 0.0) > 0:
            return
        radius_scale, damage_scale = self._reaction_modifiers(primary)
        chain_targets = [enemy for enemy in self._enemies
                         if enemy.health > 0 and enemy is not primary
                         and enemy.position.distance_squared_to(primary.position)
                         <= (36 * radius_scale)**2]
        chain_targets.sort(key=lambda enemy: enemy.position.distance_squared_to(primary.position))
        self.spawn_reaction_burst(primary.position, "lightning", radius=24, shape="arc",
                                  reaction="conductive",
                                  links=[enemy.position for enemy in chain_targets[:3]])
        primary.element_statuses.pop("wet", None)
        primary.apply_element("conductive", 3.0)
        primary.reaction_cooldowns["conductive"] = self._reaction_cooldown(primary)
        targets = [enemy for enemy in self._enemies
                   if enemy.health > 0
                   and enemy.position.distance_squared_to(primary.position) <= (36 * radius_scale)**2]
        targets.sort(key=lambda enemy: enemy.position.distance_squared_to(primary.position))
        # 提案 §5：湿润→雷最多跳 4 目标，但连锁最多 3 跳、伤害逐跳衰减 100/65/40
        for jump, enemy in enumerate(targets[:CHAIN_MAX_JUMPS + 1]):
            enemy.apply_element("conductive", 3.0)
            reaction_damage = (hit_damage * 0.60 * damage_scale
                               * self._chain_decay(jump)
                               * self._reaction_target_resistance(enemy))
            enemy.take_damage(reaction_damage)
            self._record_damage("conductive_reaction", reaction_damage, False, "lightning")
        self._impact_pulses.append(ImpactPulse(primary.position.copy(), max_radius=round(36 * radius_scale),
                                               color=(255, 224, 104)))

    def _update_dying_enemies(self, dt: float) -> None:
        """推进敌人死亡动画；播完即移除。"""
        total = ENEMY_ANIM_FPS["death"] * 6
        remaining: list[tuple[object, float]] = []
        for enemy, elapsed in self._dying_enemies:
            elapsed += dt
            if elapsed < total:
                remaining.append((enemy, elapsed))
        self._dying_enemies = remaining

    def _update_player_anim(self, dt: float) -> None:
        """死亡动画需要独立计时（生命归零后仍在播放碎解）。"""
        speed = (WEAPON_ORBIT_SPEED_MOVING if self._player.moving
                 else WEAPON_ORBIT_SPEED)
        if self._player.health > 0:
            self._weapon_orbit_angle = (self._weapon_orbit_angle + speed * dt) % (2 * 3.14159265)
        if self._player.health <= 0:
            self._death_anim_time += dt
        else:
            self._death_anim_time = 0.0

    def _heal_player(self, amount: float, *, count_against_cap: bool = True) -> float:
        """战斗内回血的唯一入口：受「每房回血上限」约束，返回实际回复量。

        升级卡治疗、休息台这类房外/主动选择不受此上限限制；
        吸血、击杀回血、孢子、道具回血都走这里。
        """
        if amount <= 0 or self._player.health <= 0:
            return 0.0
        room = self._route.current.kind
        if count_against_cap and room in BATTLE_KINDS:
            budget = self._player.max_health * ROOM_HEAL_CAP_RATIO
            remaining = budget - self._room_healed
            if remaining <= 0:
                if not self._room_heal_capped:
                    self._room_heal_capped = True
                    self._push_toast("本房回血已达上限", 1.6)
                return 0.0
            amount = min(amount, remaining)
            self._room_healed += amount
        before = self._player.health
        self._player.health = min(self._player.max_health, before + amount)
        return self._player.health - before

    def _update_lifesteal_window(self, dt: float) -> None:
        """吸血每秒预算按秒重置。"""
        self._lifesteal_tick += dt
        if self._lifesteal_tick >= 1.0:
            self._lifesteal_tick -= 1.0
            self._lifesteal_healed_this_second = 0.0

    def _update_impact_pulses(self, dt: float) -> None:
        for pulse in self._impact_pulses:
            pulse.time_left -= dt
        for spark in self._hit_sparks:
            spark.time_left -= dt
        self._hit_sparks = [spark for spark in self._hit_sparks if spark.time_left > 0]
        self._impact_pulses = [pulse for pulse in self._impact_pulses if pulse.time_left > 0]
        self._explosions = [burst for burst in self._explosions if burst.update(dt)]
        # 元素反应四段式特效
        self._reaction_bursts = [burst for burst in self._reaction_bursts
                                 if burst.update(dt)]

    def spawn_reaction_burst(self, position: pygame.Vector2, element: str,
                             radius: int = 26, leaves_residue: bool = False,
                             residue_element: str = "poison",
                             shape: str = "ring",
                             links: list[pygame.Vector2] | None = None,
                             reaction: str = "") -> None:
        """播放一次元素反应视觉（符号→闪光→扩散→残留），形状由反应种类决定。

        `reaction` 是反应名（conductive / overload / steam / blast / frost …），
        给了就在原地用小字写出对应的中文反应名（玩家要求「有元素反应时也写对应反应」）。
        """
        audio.play("reaction")
        scale = self._apply_thorn_pyre(position, radius)
        if scale > 1.0:
            radius = int(radius * scale)
            if reaction and reaction in self._effect_cooldowns:
                self._effect_cooldowns[reaction] += THORN_PYRE_COOLDOWN_BONUS
        self._on_reaction_new_items(position, element, radius, reaction)
        label = REACTION_LABELS.get(reaction)
        if label:
            color = ELEMENT_STATUS_COLORS.get(element, HUD_LAYOUT.GOLD)
            self._spawn_float_label(pygame.Vector2(position.x, position.y - 10),
                                    label, color)
        self._reaction_bursts.append(ReactionBurst(
            position=pygame.Vector2(position), element=element, radius=radius,
            leaves_residue=leaves_residue, residue_element=residue_element,
            shape=shape, links=[pygame.Vector2(point) for point in (links or [])],
        ))

    def _update_sector_pulses(self, dt: float) -> None:
        """最终首领阶段二的「安全扇区轮换」：预警到期后判定玩家在不在安全角里。"""
        if not self._sector_pulses:
            return
        player_position = pygame.Vector2(self._player.x, self._player.y)
        survivors: list[SectorPulse] = []
        for pulse in self._sector_pulses:
            pulse.update(dt)
            if not pulse.resolved and pulse.warning <= 0:
                pulse.resolved = True
                offset = player_position - pulse.position
                if offset.length_squared() <= pulse.radius ** 2:
                    angle = math.degrees(math.atan2(offset.y, offset.x))
                    delta = (angle - pulse.safe_angle + 180.0) % 360.0 - 180.0
                    if abs(delta) > pulse.half_width:
                        damage = self._player.max_health * pulse.ratio
                        self._damage_player(damage, pulse.position,
                                            terrain=True, ignore_early_scale=True)
                        self._push_toast("危险扇区灼伤：站进安全角再输出", 1.6)
                        self._impact_pulses.append(ImpactPulse(player_position.copy(),
                                                               max_radius=26,
                                                               color=(255, 82, 131)))
                pulse.beam_time = SECTOR_BEAM_TIME
            if pulse.resolved:
                pulse.beam_time -= dt
                if pulse.beam_time <= 0:
                    continue
            survivors.append(pulse)
        self._sector_pulses = survivors

    def _spawn_sector_pulse(self, boss: Enemy) -> None:
        """把首领这次的「安全扇区轮换」变成一次可躲的判定。"""
        self._sector_pulses.append(SectorPulse(
            pygame.Vector2(boss.position), safe_angle=float(boss.safe_sector_angle)))
        if len(self._sector_pulses) > 3:
            del self._sector_pulses[:-3]

    def _update_boss_ring_shield(self) -> None:
        """潮汐贤者的冰环：四根冰柱都在 → 护盾；少一根 → 护盾散开。"""
        for enemy in self._enemies:
            if enemy.is_boss and enemy.sector_trigger:
                enemy.sector_trigger = False
                if enemy.health > 0:
                    self._spawn_sector_pulse(enemy)
        boss = next((enemy for enemy in self._enemies
                     if enemy.is_boss and enemy.boss_sprite == "boss_tide"
                     and enemy.health > 0), None)
        if boss is None:
            return
        alive = sum(1 for enemy in self._enemies
                    if enemy.boss_add == "pillar" and enemy.health > 0)
        boss.ring_shield = alive >= BOSS_ICE_RING_SIZE

    def _update_rift_hazards(self, dt: float) -> None:
        """§8.2 C18 裂隙疤痕：裂隙按 tick 伤害其中的玩家，也会伤到敌人。"""
        if not self._rift_hazards:
            return
        self._rift_timer -= dt
        if self._rift_timer > 0:
            return
        self._rift_timer = RIFT_SCAR_TICK
        player_position = pygame.Vector2(self._player.x, self._player.y)
        for rift in self._rift_hazards:
            center = rift["position"]
            rift["timed"] = 0.18
            if center.distance_squared_to(player_position) <= RIFT_SCAR_RADIUS ** 2:
                self._damage_player(7.0, center)
            # 裂隙「可伤敌」：站进去的敌人也吃伤害
            for enemy in self._live_enemies():
                if enemy.position.distance_squared_to(center) <= RIFT_SCAR_RADIUS ** 2:
                    enemy.take_damage(10.0)
                    self._record_damage("裂隙", 10.0, False, "hazard")


    def _draw_rift_hazards(self, surface: pygame.Surface) -> None:
        for rift in self._rift_hazards:
            center = rift["position"]
            cx, cy = round(center.x), round(center.y)
            pulse = 1 if (pygame.time.get_ticks() // 220) % 2 == 0 else 0
            pygame.draw.lines(surface, HUD_LAYOUT.MAGENTA, False,
                              [(cx - 5, cy - RIFT_SCAR_RADIUS + pulse),
                               (cx + 3, cy - 4), (cx - 3, cy + 4),
                               (cx + 5, cy + RIFT_SCAR_RADIUS - pulse)], 1)
            if rift["timed"] > 0:
                pygame.draw.circle(surface, HUD_LAYOUT.MAGENTA, (cx, cy), RIFT_SCAR_RADIUS, 1)


    def _active_special_equipment(self) -> str:
        """当前**已组装且流派正确**的神器名；没有就返回空串。

        用户口径：左上角不要常驻材料/神器图标 —— 神器只有真的集齐三件、
        且四把武器正好是它对应的流派时才显示，其余时间一点都不占屏幕。
        """
        flow = self._active_flow()
        for name, spec in self._special_specs.items():
            if not bool(self._special_equipment[name]["assembled"]):
                continue
            if {"melee": "近战专精", "spell": "法术专精",
                    "ranged": "远程专精"}.get(spec.flow) == flow:
                return name
        return ""

    def _draw_weapon_fx(self, surface: pygame.Surface) -> None:
        """美术清单 §2：每把武器自己的攻击特效。

        形状按武器登记：扇形斩弧 / 双错层弧 / 宽弧冲击 / 直刺长条 /
        三连扇线 / 地面圆环 / 星点飞散。全部是**实心扇形**（不是细弧线），
        在混战里也读得出「这一下是往哪个方向挥的」。
        """
        for fx in self._weapon_fx:
            age = float(fx["age"])
            progress = min(1.0, age / WEAPON_FX_TIME)
            spot = fx["position"]
            direction = fx["direction"]
            assert isinstance(spot, pygame.Vector2) and isinstance(direction, pygame.Vector2)
            if direction.length_squared() <= 1e-6:
                direction = pygame.Vector2(1, 0)
            direction = direction.normalize()
            color = fx["color"]
            assert isinstance(color, tuple)
            scale = float(fx["scale"])
            alpha = int(150 * (1.0 - progress) ** 1.4)
            if alpha <= 8:
                continue
            style = str(fx["style"])
            base_angle = direction.angle_to(pygame.Vector2(1, 0))

            def wedge(half_degrees: float, reach: float, layer_alpha: int,
                      layer_color: tuple[int, int, int]) -> None:
                size = int(reach * 2 + 8)
                layer = pygame.Surface((size, size), pygame.SRCALPHA)
                mid = size // 2
                points = [(mid, mid)]
                for step in range(7):
                    angle = base_angle - half_degrees + (half_degrees * 2 / 6) * step
                    dot = pygame.Vector2(reach, 0).rotate(angle)
                    points.append((round(mid + dot.x), round(mid + dot.y)))
                if len(points) >= 3:
                    pygame.draw.polygon(layer, (*layer_color, layer_alpha), points)
                surface.blit(layer, (round(spot.x) - mid, round(spot.y) - mid))

            if style == "arc":
                reach = (22 + 20 * progress) * scale
                wedge(30.0, reach, alpha, color)
            elif style == "twin":
                reach = (20 + 16 * progress) * scale
                wedge(26.0, reach, alpha, color)
                wedge(14.0, reach * 0.6, min(255, alpha + 60),
                      tuple(min(255, channel + 50) for channel in color))
            elif style == "wave":
                reach = (26 + 26 * progress) * scale
                wedge(46.0, reach, max(40, alpha - 30), color)
            elif style == "line":
                length = (26 + 26 * progress) * scale
                tip = pygame.Vector2(length, 0).rotate(base_angle)
                layer = pygame.Surface((int(length * 2 + 8), 24), pygame.SRCALPHA)
                mid = layer.get_height() // 2
                origin = (int(length), mid)
                end_point = (int(length + tip.length() * 0.5), mid)
                pygame.draw.polygon(layer, (*color, alpha),
                                    [(origin[0], mid - 4), (end_point[0], mid - 1),
                                     (end_point[0], mid + 1), (origin[0], mid + 4)])
                rotated = pygame.transform.rotate(layer, base_angle)
                surface.blit(rotated, rotated.get_rect(center=(round(spot.x), round(spot.y))))
            elif style == "triple":
                reach = (20 + 18 * progress) * scale
                for offset in (-12.0, 0.0, 12.0):
                    saved = base_angle
                    base_angle = saved + offset
                    wedge(9.0, reach, alpha, color)
                    base_angle = saved
            elif style == "ring":
                radius = (10 + 22 * progress) * scale
                layer = pygame.Surface((int(radius * 2 + 8), int(radius * 2 + 8)),
                                       pygame.SRCALPHA)
                mid = layer.get_width() // 2
                for width, layer_alpha in ((6, max(30, alpha - 60)), (3, alpha)):
                    pygame.draw.circle(layer, (*color, layer_alpha), (mid, mid),
                                       int(radius), width)
                surface.blit(layer, (round(spot.x) - mid, round(spot.y) - mid))
            else:  # star
                reach = (10 + 18 * progress) * scale
                for step in range(4):
                    offset = pygame.Vector2(reach, 0).rotate(90 * step + progress * 60)
                    pygame.draw.rect(surface, color,
                                     (round(spot.x + offset.x) - 1,
                                      round(spot.y + offset.y) - 1, 3, 3))

    def _draw_material_display(self, surface: pygame.Surface) -> None:
        """美术清单 §10：只有**已激活**的神器才在角落显示，不再常驻材料台。

        用户明确要求：左上角不要一直挂着材料/神器展示；只有集齐三件材料、
        组装出神器、且当前四把武器就是该流派时才显示（显示神器本体 + 呼吸环）。
        """
        if getattr(self, "_room", None) is None:
            return
        name = self._active_special_equipment()
        if not name:
            return
        bounds = self._room.bounds
        pos = (bounds.left + 14, bounds.top + 14)
        if station_art.breathe(pygame.time.get_ticks(), 1100):
            pygame.draw.circle(surface, HUD_LAYOUT.GOLD, (pos[0] + 8, pos[1] + 8), 12, 1)
        surface.blit(special_icon(name, owned=3), pos)

    def _draw_curse_overlays(self, surface: pygame.Surface) -> None:
        """§8.2 C15 红雾滤镜：敌人密集时视野边缘变暗（不遮挡中心战斗区）。"""
        if not has_hook(self._curses, "red_fog_lens"):
            return
        if len(self._live_enemies()) < RED_FOG_CROWD:
            return
        width, height = surface.get_size()
        band = 26
        overlay = pygame.Surface((width, height), pygame.SRCALPHA)
        shadow = (0x40, 0x08, 0x14, 96)
        overlay.fill(shadow, pygame.Rect(0, 0, width, band))
        overlay.fill(shadow, pygame.Rect(0, height - band, width, band))
        overlay.fill(shadow, pygame.Rect(0, 0, band, height))
        overlay.fill(shadow, pygame.Rect(width - band, 0, band, height))
        surface.blit(overlay, (0, 0))


    def _apply_silent_bell_dim(self) -> None:
        """§8.2 C23 寂静铃：预警图形压暗（用来表达「失去听觉提示」）。"""
        if not has_hook(self._curses, "silent_bell"):
            return
        for strike in self._ground_strikes:
            strike.dimmed = True
            if not strike.extended:
                # 「预警时间 +25%」：延长一次，玩家更容易躲
                strike.warning_time *= SILENT_BELL_WARN_SCALE
                strike.extended = True


    def _update_drops(self, dt: float) -> None:
        remaining: list[Drop] = []
        player_position = pygame.Vector2(self._player.x, self._player.y)
        collector_alive = self._collector_drone_alive()
        for drop in self._drops:
            if drop.kind != "material":
                drop.time_left -= dt
                drop.age += dt
            if drop.kind != "material" and drop.time_left <= 0:
                continue
            thief = next((enemy for enemy in self._enemies if enemy.kind == "thief" and
                          enemy.position.distance_squared_to(drop.position) <= 10**2), None)
            if thief is not None:
                thief.carried_value += drop.amount
                continue
            offset = player_position - drop.position
            magnet_radius = drop.magnet_radius
            if self._scope_magnet_time > 0:
                magnet_radius *= 2.0
            if drop.kind == "gold" and float(self._item_effects.get("gold_magnet", 0)) > 0:
                # 提案 §13.10-B coin_sieve：场上金币自动被吸走（经验/道具仍需走位）
                magnet_radius = max(magnet_radius, 480.0)
            elif drop.kind == "gold" and collector_alive:
                # 采集无人机：金币吸力大幅提高（别的掉落不动，避免抢经验球）
                magnet_radius = max(magnet_radius, COLLECTOR_GOLD_RADIUS)
            if offset.length_squared() <= (magnet_radius * (1 + self._run_stats["pickup_range"]))**2:
                distance = offset.length()
                if distance > drop.pickup_radius:
                    drop.position += offset.normalize() * min(drop.magnet_speed * dt, distance)
                    offset = player_position - drop.position
            if offset.length_squared() <= drop.pickup_radius**2:
                if drop.kind == "experience":
                    self._on_pickup_new_items(drop.position)
                    self._player.experience += drop.amount
                    self._room_loot["exp"] = int(self._room_loot.get("exp", 0)) + int(drop.amount)
                    self._check_level_up()
                elif drop.kind == "weapon":
                    # 捡到武器后由玩家自己选槽位安装
                    self._offer_weapon(drop.item_id)
                elif drop.kind == "item":
                    self._apply_item(drop.item_id)
                elif drop.kind == "material":
                    # 已持有或该套已组装（组装时材料已被消耗）后重复获得，统一转金币。
                    if drop.item_id in self._special_materials or self._material_is_assembled(drop.item_id):
                        self._player.currency += MATERIAL_DUPLICATE_GOLD
                        self._duplicate_material_count += 1
                    else:
                        self._special_materials.add(drop.item_id)
                        self._note_material_discovery(drop.item_id)
                        self._record_loot("material", drop.item_id)
                else:
                    # 金币拾取受「金币乘数」影响（暗影税 / 怨灵协议）。
                    audio.play("pickup")
                    gold_gain = 1.0 + self._item_effects.get("gold_gain", 0.0)
                    self._on_pickup_new_items(drop.position)
                    gained = int(drop.amount * self._curse_mult("gold") * gold_gain)
                    self._player.currency += gained
                    self._room_loot["gold"] = int(self._room_loot.get("gold", 0)) + gained
                    # §8.2 C13 回声债务：每拾取 10 金币，额外 5 金币 + 一发敌方弱弹
                    if has_hook(self._curses, "echo_debt"):
                        self._echo_gold_counter += gained
                        while self._echo_gold_counter >= ECHO_GOLD_STEP:
                            self._echo_gold_counter -= ECHO_GOLD_STEP
                            self._player.currency += ECHO_GOLD_REWARD
                            self._echo_debt_retaliate(drop.position)
                    # 提案 §13.8.1 贪财钱袋：拾取金币甩出一枚低伤投币弹（每房 12 次）
                    if (float(self._item_effects.get("coin_toss", 0)) > 0
                            and self._coin_toss_used < COIN_TOSS_ROOM_CAP):
                        living = self._live_enemies()
                        if living:
                            target = min(living, key=lambda enemy: enemy.position
                                         .distance_squared_to(drop.position))
                            offset = target.position - drop.position
                            if offset.length_squared() > 1:
                                self._coin_toss_used += 1
                                self._projectiles.append(Projectile(
                                    drop.position.copy(), offset.normalize() * 300,
                                    damage=COIN_TOSS_DAMAGE * (1 + self._run_stats["damage"]),
                                    tag="summon", radius=2))
                    # 诅咒「贪婪火种」：拾取金币时爆炸伤敌，自己也受少量伤害。
                    if has_hook(self._curses, "greedy_ember"):
                        self._greedy_ember_burst(drop.position)
                continue
            remaining.append(drop)
        self._drops = remaining

    def _material_is_assembled(self, material: str) -> bool:
        for name, spec in self._special_specs.items():
            if material in spec.materials:
                return bool(self._special_equipment[name]["assembled"])
        return False

    def _material_weight(self, material: str) -> float:
        """追踪偏好：只在同一流派的三种材料之间挪权重，不改变总掉率。"""
        if self._material_is_assembled(material):
            return MATERIAL_WEIGHT_ASSEMBLED
        return (MATERIAL_WEIGHT_HELD if material in self._special_materials
                else MATERIAL_WEIGHT_UNCOLLECTED)

    def _note_material_discovery(self, material: str) -> None:
        """拿到某个材料后，把持有它的特殊装备标记为已发现。

        「已发现」只是解锁 HUD 上的名字显示，不等于可以组装：
        组装仍需集齐三件材料 + 四把武器流派匹配（策划案 §B3）。
        """
        for name, spec in self._special_specs.items():
            if material in spec.materials:
                self._discovered_equipment.add(name)

    def _pick_material(self, origin: str, only_unowned: bool = False) -> str:
        """选一件材料并登记来源。追踪偏好只挪类别权重，不改总掉率。"""
        # 候选范围：优先当前纯流派；没有流派时，若玩家在追踪某套装备则偏该套。
        flow = self._flow_key()
        tracked = self._special_specs.get(self._tracked_set) if self._tracked_set else None
        if flow is not None:
            sets = [spec for spec in self._special_specs.values() if spec.flow == flow]
        elif tracked is not None:
            sets = [tracked]
        else:
            sets = list(self._special_specs.values())
        candidates = [material for spec in sets for material in spec.materials]
        if not candidates:
            candidates = list(self._special_material_names)
        if only_unowned:
            unowned = [material for material in candidates
                       if material not in self._special_materials]
            if unowned:
                candidates = unowned
        weights = [self._material_weight(material) for material in candidates]
        material = self._upgrade_rng.choices(candidates, weights=weights, k=1)[0]
        origins = self._material_sources.setdefault(origin, {})
        origins[material] = origins.get(material, 0) + 1
        return material

    def _roll_material(self, origin: str, chance: float) -> str | None:
        """按给定概率掉材料；幸运在这里生效（只影响掉落，不影响伤害）。"""
        total_luck = self._run_stats["luck"] + self._item_effects.get("luck", 0.0)
        effective = min(LUCK_DROP_CHANCE_CAP * 4, chance * (1 + total_luck))
        if self._upgrade_rng.random() >= effective:
            return None
        return self._pick_material(origin)

    def _miniboss_material(self) -> str | None:
        """小首领：首次击败保证给一件尚未拥有的材料，之后 35%。"""
        if not self._miniboss_material_guaranteed:
            self._miniboss_material_guaranteed = True
            return self._pick_material("小首领保底", only_unowned=True)
        return self._roll_material("小首领", MATERIAL_MINIBOSS_CHANCE)

    def _update_decoys(self, dt: float) -> None:
        """诱饵：吸引附近敌人靠近，到时消失。"""
        if not self._decoys:
            return
        survivors: list[dict[str, object]] = []
        for decoy in self._decoys:
            decoy["life"] = float(decoy["life"]) - dt
            if float(decoy["life"]) > 0:
                survivors.append(decoy)
        self._decoys = survivors

    def _update_slow_field(self, dt: float) -> None:
        """减速场：玩家周围持续减速敌人。"""
        strength = self._item_effects.get("slow_field", 0.0)
        if strength <= 0:
            return
        center = pygame.Vector2(self._player.x, self._player.y)
        radius = 54.0
        for enemy in self._live_enemies():
            if enemy.position.distance_squared_to(center) <= radius ** 2:
                enemy.slow_time = max(enemy.slow_time, 0.25)
                enemy.slow_factor = min(enemy.slow_factor, max(0.4, 1.0 - 0.1 * strength))

    def _update_orbit_shards(self, dt: float) -> None:
        """环绕碎片：围绕玩家旋转，触碰敌人造成伤害（道具触发）。"""
        shards = int(self._item_effects.get("orbit_shard", 0))
        if shards <= 0:
            return
        self._orbit_angle = (self._orbit_angle + dt * 2.4) % 6.2832
        center = pygame.Vector2(self._player.x, self._player.y)
        radius = 26.0
        living = self._live_enemies()
        for index in range(min(shards, 4)):
            angle = self._orbit_angle + index * (6.2832 / max(1, shards))
            point = center + pygame.Vector2(radius, 0).rotate_rad(angle)
            for enemy in living:
                if (enemy.position.distance_squared_to(point) <= (enemy.radius + 4) ** 2
                        and self._effect_cooldowns.get(f"orbit_{id(enemy)}", 0.0) <= 0):
                    self._effect_cooldowns[f"orbit_{id(enemy)}"] = 0.6
                    damage = 5.0 * (1 + self._run_stats["damage"])
                    enemy.take_damage(damage)
                    self._record_damage("环绕碎片", damage, False, "item")

    def _update_heal_spores(self, dt: float) -> None:
        """治疗孢子：站在范围内每秒回血。

        注意：孢子的圈、环绕碎片、诱饵木偶的**绘制**不在这里 —— 它们以前混在
        这个 update 里画，导致「只渲染不更新」的帧（渲染自检、暂停画面）看不到诱饵。
        现在统一挪到 `_draw` 的绘制段（见 `_draw` 里 summon 那一段）。
        """
        if not self._heal_spores:
            return
        player_position = pygame.Vector2(self._player.x, self._player.y)
        for spore in self._heal_spores:
            if spore.distance_squared_to(player_position) <= 26 ** 2:
                heal = 4.0 * dt * self._curse_mult("healing")
                self._heal_player(heal)

    def _apply_thorn_pyre(self, position: pygame.Vector2, radius: int) -> float:
        """提案 §13.10-B 荆棘火堆：这一发反应的范围放大，并把该反应冷却 +1 秒。"""
        if not self._thorn_pyre_ready or self._thorn_pyre_used:
            return 1.0
        self._thorn_pyre_ready = False
        self._thorn_pyre_used = True
        self._impact_pulses.append(ImpactPulse(position.copy(),
                                               max_radius=round(radius * THORN_PYRE_RADIUS_SCALE),
                                               color=(255, 168, 96)))
        self._push_toast("荆棘火堆：反应范围扩大（冷却 +1 秒）", 1.6)
        return THORN_PYRE_RADIUS_SCALE

    def _on_reaction_new_items(self, position: pygame.Vector2, element: str,
                               radius: int, reaction: str) -> None:
        """提案 §13.5 第三批：元素反应触发的道具。"""
        if (float(self._item_effects.get("frost_reaction_explode", 0)) > 0
                and str(reaction) in FROST_REACTION_NAMES):
            # 提案 §13.8.2 霜灰：只有冻结/碎冰类反应才附带小爆炸
            chill = max(2.0, radius * REACTION_EXPLODE_RATIO)
            self._impact_pulses.append(ImpactPulse(position.copy(),
                                                   max_radius=REACTION_EXPLODE_RADIUS,
                                                   color=(151, 229, 255)))
            for enemy in self._live_enemies():
                if enemy.position.distance_squared_to(position) <= REACTION_EXPLODE_RADIUS ** 2:
                    enemy.take_damage(chill)
                    self._record_damage("冰反应爆裂", chill, False, "item")
        if float(self._item_effects.get("reaction_explode", 0)) > 0:
            # 提案 §13.8.2 电弧线圈：只有反应才炸，20% 反应强度、半径 16
            boom = max(2.0, radius * REACTION_EXPLODE_RATIO)
            self._impact_pulses.append(ImpactPulse(position.copy(),
                                                   max_radius=REACTION_EXPLODE_RADIUS,
                                                   color=(255, 168, 96)))
            for enemy in self._live_enemies():
                if enemy.position.distance_squared_to(position) <= REACTION_EXPLODE_RADIUS ** 2:
                    enemy.take_damage(boom)
                    self._record_damage("反应爆燃", boom, False, "item")
        # 链路蚀刻器：雷反应后留下可见短线（可被远程弹引爆一次）
        if float(self._item_effects.get("chain_etcher", 0)) > 0 and element == "lightning":
            targets = [enemy for enemy in self._live_enemies()
                       if enemy.position.distance_squared_to(position) <= (radius + 24) ** 2]
            if len(targets) >= 2:
                self._chain_lines.append({"start": targets[0].position.copy(),
                                          "end": targets[1].position.copy(), "used": False})
                if len(self._chain_lines) > 4:
                    del self._chain_lines[:-4]
        # 潮汐电容（提案 §13.5）：湿润目标被雷击时蓄电，3 层后在两个湿润目标间架线
        if (float(self._item_effects.get("tide_capacitor", 0)) > 0
                and element == "lightning" and self._tide_cooldown <= 0):
            wet_targets = [enemy for enemy in self._live_enemies()
                           if enemy.has_element("wet")][:3]
            if wet_targets:
                self._tide_charges = min(TIDE_CAPACITOR_STEPS, self._tide_charges + 1)
                if self._tide_charges >= TIDE_CAPACITOR_STEPS and len(wet_targets) >= 2:
                    self._tide_charges = 0
                    self._tide_cooldown = TIDE_CAPACITOR_COOLDOWN
                    a, b = wet_targets[0], wet_targets[1]
                    self.spawn_reaction_burst((a.position + b.position) / 2, "lightning",
                                              radius=20, shape="arc",
                                              links=[a.position, b.position],
                                              reaction="conductive")
                    for enemy in (a, b):
                        enemy.take_damage(8.0 * (1 + self._run_stats["damage"]))
        # 反应棱镜：每房第一次反应后把残余转成另一种元素场（只转换一次）
        if (float(self._item_effects.get("reaction_prism", 0)) > 0 and not self._prism_used):
            self._prism_used = True
            convert = {"fire": "ice", "ice": "lightning", "lightning": "poison",
                       "poison": "fire", "wet": "arcane", "arcane": "fire"}.get(
                element, "arcane")
            self._elemental_grounds.append(ElementalGround(
                position.copy(), convert, time_left=3.0, radius=max(14, radius)))

    def _on_hit_new_items(self, weapon: "AutoWeapon", enemy: "Enemy", element: str,
                          hit_damage: float, attack_kind: str) -> None:
        """提案 §13.5 第二批：命中触发的道具效果。"""
        # 余烬导火线：火焰命中在目标脚下留一段燃线
        if (float(self._item_effects.get("ember_fuse", 0)) > 0
                and element in ("fire", "burning")):
            self._ember_marks.append({"position": enemy.position.copy(), "timer": 1.6})
            if len(self._ember_marks) > 6:
                del self._ember_marks[:-6]
        # 冰棱捕网：冰法术命中铺一张三角网格（同屏最多 2 张）
        if (float(self._item_effects.get("frost_net", 0)) > 0
                and element == "ice" and attack_kind != "melee"):
            if len(self._frost_nets) < FROST_NET_MAX:
                self._frost_nets.append({"position": enemy.position.copy(), "timer": 6.0,
                                         "track": {}, "cross": {}})
        # 返刃轴承：近战挥砍后额外打出一枚返回刃片
        if (float(self._item_effects.get("returning_blade", 0)) > 0
                and attack_kind == "melee"):
            if self._effect_cooldowns.get("returning_blade", 0.0) <= 0:
                self._effect_cooldowns["returning_blade"] = 0.6
                offset = enemy.position - pygame.Vector2(self._player.x, self._player.y)
                if offset.length_squared() > 0:
                    self._projectiles.append(Projectile(
                        enemy.position.copy(), offset.normalize() * 240,
                        damage=hit_damage * 0.45, tag="melee", radius=3,
                        bullet="boomerang", pierce=1, element=element))
        # 断层标枪：近战把敌人撞向墙或另一敌人时，沿撞击方向生成剑气
        if (float(self._item_effects.get("fault_javelin", 0)) > 0
                and attack_kind == "melee" and self._fault_javelin_timer <= 0):
            near_wall = any(enemy.position.distance_to(
                pygame.Vector2(rect.center)) <= enemy.radius + rect.width * 0.5 + 18
                for rect in self._room.obstacles)
            near_other = any(ally is not enemy
                             and ally.position.distance_to(enemy.position) <= 32
                             for ally in self._live_enemies())
            if near_wall or near_other:
                self._fault_javelin_timer = FAULT_JAVELIN_COOLDOWN
                offset = enemy.position - pygame.Vector2(self._player.x, self._player.y)
                if offset.length_squared() > 0:
                    self._projectiles.append(Projectile(
                        enemy.position.copy(), offset.normalize() * 300,
                        damage=hit_damage * 0.35, tag="melee", radius=3,
                        pierce=2, piercing=True, element=element))
        # 拾荒者回声：远程命中轨迹终点时弱爆发
        if (float(self._item_effects.get("scavenger_echo", 0)) > 0
                and attack_kind == "projectile" and self._scavenger_trail):
            spot, _life = max(self._scavenger_trail,
                              key=lambda item: item[0].distance_squared_to(enemy.position))
            if spot.distance_squared_to(enemy.position) <= 40 ** 2:
                for other in self._live_enemies():
                    if other is enemy:
                        continue
                    if other.position.distance_squared_to(spot) <= 30 ** 2:
                        other.take_damage(hit_damage * 0.25)
                self._impact_pulses.append(ImpactPulse(spot.copy(), max_radius=30,
                                                       color=(255, 200, 96)))
                self._scavenger_trail.clear()
        # 凿壁钉：近战命中贴墙敌人时，伤害沿同一面墙传导给旁边的敌人
        if (float(self._item_effects.get("wall_nail", 0)) > 0
                and attack_kind == "melee"):
            for rect in self._room.obstacles:
                if enemy.position.distance_to(pygame.Vector2(rect.center)) >                         enemy.radius + max(rect.width, rect.height) * 0.5 + 20:
                    continue
                for other in self._live_enemies():
                    if other is enemy:
                        continue
                    if other.position.distance_to(pygame.Vector2(rect.center)) <=                             WALL_NAIL_RADIUS + max(rect.width, rect.height) * 0.5:
                        other.take_damage(hit_damage * 0.3)
                        self._impact_pulses.append(ImpactPulse(other.position.copy(),
                                                               max_radius=14,
                                                               color=(196, 176, 132)))
                break
        # 链路蚀刻器：远程命中短线会引爆一次电弧（每条线只引爆一次）
        if float(self._item_effects.get("chain_etcher", 0)) > 0:
            for line in self._chain_lines:
                if bool(line.get("used")):
                    continue
                start = line["start"]
                end = line["end"]
                assert isinstance(start, pygame.Vector2) and isinstance(end, pygame.Vector2)
                mid = (start + end) / 2
                if enemy.position.distance_to(mid) <= 26:
                    line["used"] = True
                    for other in self._live_enemies():
                        if other.position.distance_to(mid) <= 34:
                            other.take_damage(CHAIN_ETCHER_DAMAGE *
                                              (1 + self._run_stats["damage"]))
                    self._impact_pulses.append(ImpactPulse(mid, max_radius=34,
                                                            color=(255, 226, 102)))
                    break
        # 轨道校准仪：同向移动满 1 秒后，远程弹获得一次弹跳
        if (float(self._item_effects.get("rail_calibrator", 0)) > 0
                and attack_kind == "projectile" and self._rail_ready):
            weapon.ricochet = max(weapon.ricochet, 1)
            self._rail_ready = False
            self._rail_timer = 0.0
            self._rail_dir = pygame.Vector2(0, 0)

    def _update_new_item_effects(self, dt: float) -> None:
        """提案 §13.5 新增道具的每帧逻辑：过热散热 / 修复工具包 / 反相炮台核心。"""
        # 过热弹仓：停手时缓慢散热（命中在 _on_weapon_hit 里加热）
        if float(self._item_effects.get("overheat_mag", 0)) > 0 and self._overheat > 0:
            self._overheat = max(0.0, self._overheat - OVERHEAT_COOL_RATE * dt)
        # 修复工具包：每 10 秒修最近的召唤物，没有就给自己 1 点护盾（每房 4 次）
        if (float(self._item_effects.get("repair_kit", 0)) > 0
                and self._repair_kit_used < REPAIR_KIT_ROOM_CAP):
            self._repair_kit_timer -= dt
            if self._repair_kit_timer <= 0:
                self._repair_kit_timer = REPAIR_KIT_INTERVAL
                self._repair_kit_used += 1
                damaged_ally = [ally for ally in self._followers
                                if ally.alive and ally.health < ally.max_health]
                if damaged_ally:
                    target = min(damaged_ally,
                                 key=lambda ally: ally.position.distance_squared_to(
                                     pygame.Vector2(self._player.x, self._player.y)))
                    target.health = min(target.max_health,
                                        target.health + target.max_health * 0.25)
                    self._impact_pulses.append(ImpactPulse(target.position.copy(),
                                                           max_radius=16,
                                                           color=(110, 226, 180)))
                else:
                    self._player.shield = min(20.0, self._player.shield + 1.0)
                    self._impact_pulses.append(ImpactPulse(
                        pygame.Vector2(self._player.x, self._player.y),
                        max_radius=16, color=HUD_LAYOUT.CYAN))
        # 反相炮台核心：炮台拦截进入射程的敌弹（每房 8 次）
        if (float(self._item_effects.get("counter_core", 0)) > 0
                and self._counter_core_used < COUNTER_CORE_ROOM_CAP
                and self._turrets and self._enemy_projectiles):
            for turret in self._turrets:
                if not turret.alive:
                    continue
                blocked = [bullet for bullet in self._enemy_projectiles
                           if bullet.position.distance_squared_to(turret.position) <= turret.range ** 2]
                if not blocked:
                    continue
                target = min(blocked, key=lambda bullet: bullet.position.distance_squared_to(
                    turret.position))
                self._enemy_projectiles.remove(target)
                self._counter_intercepts += 1
                self._impact_pulses.append(ImpactPulse(target.position.copy(), max_radius=12,
                                                       color=HUD_LAYOUT.CYAN))
                if self._counter_intercepts >= COUNTER_CORE_INTERCEPT_GOAL:
                    self._counter_intercepts = 0
                    self._counter_core_used += 1
                    # 反制光束：朝最近敌人打一发高伤穿透弹
                    living = self._live_enemies()
                    if living:
                        enemy = min(living, key=lambda item: item.position.distance_squared_to(
                            turret.position))
                        direction = enemy.position - turret.position
                        if direction.length_squared() > 0:
                            self._projectiles.append(Projectile(
                                turret.position.copy(), direction.normalize() * 520,
                                damage=18.0 * (1 + self._run_stats["damage"]),
                                tag="summon", radius=3, pierce=3, piercing=True))
                break
        self._update_new_item_effects_batch2(dt)

    def _update_new_item_effects_batch2(self, dt: float) -> None:
        """提案 §13.5 第二批道具的每帧逻辑。"""
        player_position = pygame.Vector2(self._player.x, self._player.y)
        # ---- 余烬导火线：燃线到期消失；敌人踩上就爆燃 ----
        if self._ember_marks:
            alive_marks: list[dict[str, object]] = []
            for mark in self._ember_marks:
                mark["timer"] = float(mark["timer"]) - dt
                spot = mark["position"]
                assert isinstance(spot, pygame.Vector2)
                if float(mark["timer"]) > 0:
                    for enemy in self._live_enemies():
                        if enemy.position.distance_squared_to(spot) > EMBER_FUSE_RADIUS ** 2:
                            continue
                        if enemy.reaction_cooldowns.get("ember_fuse", 0.0) > 0:
                            continue
                        enemy.reaction_cooldowns["ember_fuse"] = EMBER_FUSE_COOLDOWN
                        damage = 9.0 * (1 + self._run_stats["damage"])
                        enemy.take_damage(damage)
                        enemy.apply_element("burning", 2.0, max_stacks=3,
                                            tick_damage=damage * 0.15)
                        self._impact_pulses.append(ImpactPulse(spot.copy(),
                                                               max_radius=EMBER_FUSE_RADIUS,
                                                               color=(255, 137, 64)))
                        mark["timer"] = 0.0
                        break
                if float(mark["timer"]) > 0:
                    alive_marks.append(mark)
            self._ember_marks = alive_marks
        # ---- 冰棱捕网：进出边线计数，第三次穿越冻结 ----
        for net in self._frost_nets:
            net["timer"] = float(net["timer"]) - dt
            center = net["position"]
            assert isinstance(center, pygame.Vector2)
            inside = center.distance_squared_to(player_position) <= FROST_NET_RADIUS ** 2
            for enemy in self._live_enemies():
                was_inside = bool(net["track"].get(id(enemy), False)) if isinstance(net["track"], dict) else False
                now_inside = (enemy.position.distance_squared_to(center)
                              <= FROST_NET_RADIUS ** 2)
                if isinstance(net["track"], dict):
                    net["track"][id(enemy)] = now_inside
                if now_inside:
                    enemy.slow_time = max(enemy.slow_time, 0.6)
                    enemy.slow_factor = min(enemy.slow_factor, 0.7)
                if was_inside != now_inside and isinstance(net["cross"], dict):
                    net["cross"][id(enemy)] = int(net["cross"].get(id(enemy), 0)) + 1
                    if int(net["cross"][id(enemy)]) >= FROST_NET_FREEZE_STEPS:
                        net["cross"][id(enemy)] = 0
                        if not enemy.is_boss:
                            enemy.apply_freeze(0.8)
            _ = inside
        self._frost_nets = [net for net in self._frost_nets if float(net["timer"]) > 0]
        # ---- 潮汐电容冷却 ----
        self._tide_cooldown = max(0.0, self._tide_cooldown - dt)
        # ---- 断层标枪 CD ----
        self._fault_javelin_timer = max(0.0, self._fault_javelin_timer - dt)
        # ---- 轨道校准仪：同向移动满 1 秒，下一发远程弹可弹跳 ----
        if float(self._item_effects.get("rail_calibrator", 0)) > 0:
            keys = pygame.key.get_pressed()
            move = pygame.Vector2((keys[pygame.K_d] or keys[pygame.K_RIGHT])
                                  - (keys[pygame.K_a] or keys[pygame.K_LEFT]),
                                  (keys[pygame.K_s] or keys[pygame.K_DOWN])
                                  - (keys[pygame.K_w] or keys[pygame.K_UP]))
            if move.length_squared() > 0:
                move = move.normalize()
                if self._rail_dir.length_squared() > 0 and move.dot(self._rail_dir) > 0.9:
                    self._rail_timer += dt
                else:
                    self._rail_dir = move
                    self._rail_timer = 0.0
                if self._rail_timer >= RAIL_CALIBRATOR_WINDOW:
                    self._rail_ready = True
            else:
                self._rail_dir = pygame.Vector2(0, 0)
                self._rail_timer = 0.0
        # ---- 拾荒者回声：轨迹点按时间淡出 ----
        if self._scavenger_trail:
            self._scavenger_trail = [(point, life - dt)
                                     for point, life in self._scavenger_trail
                                     if life - dt > 0]
        # ---- 孢子棋盘：走过元素地形就播下一枚中性孢子（最多 3 枚） ----
        if (float(self._item_effects.get("spore_board", 0)) > 0
                and len(self._spores) < SPORE_BOARD_MAX):
            for ground in self._elemental_grounds:
                if ground.position.distance_squared_to(player_position) <= ground.radius ** 2:
                    if all(spore.distance_to(player_position) > 12 for spore in self._spores):
                        self._spores.append(pygame.Vector2(player_position))
                    break
        # ---- 盾卫构件：两片浮盾公转，挡下进入护盾圈的敌弹 ----
        if float(self._item_effects.get("shield_ward", 0)) > 0:
            self._shield_ward_angle = (self._shield_ward_angle + 1.9 * dt) % 6.2832
            self._shield_ward_cooldown = max(0.0, self._shield_ward_cooldown - dt)
            if self._shield_ward_cooldown <= 0 and self._enemy_projectiles:
                for index in range(SHIELD_WARD_COUNT):
                    angle = self._shield_ward_angle + index * math.pi
                    guard = player_position + pygame.Vector2(SHIELD_WARD_RADIUS, 0).rotate(
                        math.degrees(angle))
                    blocked = next((bullet for bullet in self._enemy_projectiles
                                    if bullet.position.distance_squared_to(guard) <= 10 ** 2), None)
                    if blocked is not None:
                        self._enemy_projectiles.remove(blocked)
                        self._shield_ward_cooldown = SHIELD_WARD_COOLDOWN
                        self._impact_pulses.append(ImpactPulse(guard, max_radius=14,
                                                               color=HUD_LAYOUT.CYAN))
                        break
        # ---- 治疗蜂箱：定时派蜂回血（每房上限） ----
        if (float(self._item_effects.get("heal_hive", 0)) > 0
                and self._heal_hive_used < HEAL_HIVE_ROOM_CAP):
            self._heal_hive_timer -= dt
            if self._heal_hive_timer <= 0:
                self._heal_hive_timer = HEAL_HIVE_INTERVAL
                self._heal_hive_used += 1
                healed = self._heal_player(HEAL_HIVE_AMOUNT)
                if healed > 0:
                    self._impact_pulses.append(ImpactPulse(player_position.copy(),
                                                           max_radius=18, color=(101, 217, 139)))
        # ---- 空投箱：落地后开箱给道具 ----
        if self._supply_crate is not None and not self._supply_crate_opened:
            self._supply_crate_lands -= dt
            if self._supply_crate_lands <= 0:
                self._supply_crate_opened = True
                gift = self._roll_item_of_rarity("uncommon") or self._roll_item_of_rarity("common")
                if gift:
                    self._apply_item(gift)
                    self._push_toast(f"空投箱：{self._item_display_name(gift)}", 2.0)
                self._impact_pulses.append(ImpactPulse(self._supply_crate.copy(),
                                                       max_radius=26, color=HUD_LAYOUT.GOLD))
        # ---- 掩体投影仪：8 秒内投影一段墙，挡敌弹与移动 ----
        if self._cover_wall is not None:
            self._cover_wall["timer"] = float(self._cover_wall["timer"]) - dt
            if float(self._cover_wall["timer"]) <= 0:
                self._cover_wall = None
            else:
                rect = self._cover_wall["rect"]
                assert isinstance(rect, pygame.Rect)
                blocked = [bullet for bullet in self._enemy_projectiles
                           if rect.collidepoint(bullet.position)]
                for bullet in blocked:
                    self._enemy_projectiles.remove(bullet)
                    self._impact_pulses.append(ImpactPulse(bullet.position.copy(),
                                                           max_radius=12,
                                                           color=HUD_LAYOUT.CYAN))
        # ---- 盾菇孢子：成熟后给可拾取的盾孢 ----
        if float(self._item_effects.get("shield_spore", 0)) > 0:
            for spore in self._shield_spores:
                if bool(spore["mature"]):
                    continue
                spore["timer"] = float(spore["timer"]) - dt
                if float(spore["timer"]) <= 0:
                    spore["mature"] = True
            matured = [spore for spore in self._shield_spores if bool(spore["mature"])]
            for spore in matured:
                spot = spore["position"]
                assert isinstance(spot, pygame.Vector2)
                if spot.distance_squared_to(player_position) <= 22 ** 2:
                    self._player.shield = min(20.0, self._player.shield + 6.0)
                    self._shield_spores.remove(spore)
                    self._impact_pulses.append(ImpactPulse(spot.copy(), max_radius=20,
                                                           color=HUD_LAYOUT.CYAN))
        # ---- 孢子温室：罩内减速；每 5 秒冒一颗减速孢，踩上再降一档 ----
        if self._greenhouse is not None:
            zone = self._greenhouse
            for enemy in self._live_enemies():
                if enemy.position.distance_squared_to(zone) <= GREENHOUSE_ZONE_RADIUS ** 2:
                    current = max(0.2, float(getattr(enemy, "slow_factor", 1.0)))
                    enemy.slow_factor = min(current, GREENHOUSE_SLOW)
                    enemy.slow_time = max(float(getattr(enemy, "slow_time", 0.0)), 0.25)
            self._greenhouse_spore_timer -= dt
            if self._greenhouse_spore_timer <= 0:
                self._greenhouse_spore_timer = GREENHOUSE_SPORE_INTERVAL
                if len(self._greenhouse_spores) < 3:
                    angle = (self._greenhouse_spore_timer * 137.0) % 360.0
                    spot = zone + pygame.Vector2(GREENHOUSE_ZONE_RADIUS * 0.7, 0).rotate(angle)
                    self._greenhouse_spores.append({"position": spot,
                                                    "timer": GREENHOUSE_SPORE_LIFE})
            survivors: list[dict[str, object]] = []
            for spore in self._greenhouse_spores:
                spore["timer"] = float(spore["timer"]) - dt
                spot = spore["position"]
                assert isinstance(spot, pygame.Vector2)
                for enemy in self._live_enemies():
                    if enemy.position.distance_squared_to(spot) <= GREENHOUSE_SPORE_RADIUS ** 2:
                        current = max(0.2, float(getattr(enemy, "slow_factor", 1.0)))
                        enemy.slow_factor = min(current, GREENHOUSE_SPORE_SLOW)
                        enemy.slow_time = max(float(getattr(enemy, "slow_time", 0.0)), 0.6)
                if float(spore["timer"]) > 0:
                    survivors.append(spore)
            self._greenhouse_spores = survivors
        # ---- 镜面堡垒：敌弹撞上镜墙就原样弹回去打敌人 ----
        if self._mirror_bastion_panels:
            for panel in self._mirror_bastion_panels:
                panel["flash"] = max(0.0, float(panel["flash"]) - dt)
            reflected: list[EnemyProjectile] = []
            for bullet in self._enemy_projectiles:
                hit_panel = next((panel for panel in self._mirror_bastion_panels
                                  if panel["rect"].collidepoint(bullet.position)), None)
                if hit_panel is None:
                    continue
                reflected.append(bullet)
                hit_panel["flash"] = BASTION_FLASH_TIME
                speed = bullet.velocity.length()
                if speed <= 0:
                    continue
                direction = -bullet.velocity.normalize()
                self._projectiles.append(Projectile(
                    bullet.position.copy(), direction * BASTION_REFLECT_SPEED,
                    damage=max(4.0, getattr(bullet, "damage", 6.0) * BASTION_REFLECT_RATIO),
                    tag="summon", radius=3, pierce=1, piercing=True,
                    element=str(getattr(bullet, "element", "none") or "none")))
                self._impact_pulses.append(ImpactPulse(bullet.position.copy(),
                                                       max_radius=14,
                                                       color=(200, 170, 255)))
            for bullet in reflected:
                self._enemy_projectiles.remove(bullet)
        # ---- 迁徙信标：附近敌人会被牵引过去 ----
        if self._beacon is not None:
            for enemy in self._live_enemies():
                offset = self._beacon - enemy.position
                if 1.0 < offset.length() <= MIGRATION_BEACON_RADIUS:
                    step = offset.normalize() * min(28.0 * dt, offset.length())
                    enemy.x += step.x
                    enemy.y += step.y

    def _update_followers(self, dt: float) -> None:
        """随从更新：跟随玩家、定时开火；死亡的随从被移除。"""
        if not self._followers:
            return
        player_position = pygame.Vector2(self._player.x, self._player.y)
        berserk = has_hook(self._curses, "swarm_unbound")
        if berserk:
            for follower in self._followers:
                if follower.attack_timer <= 0 and self._upgrade_rng.random() < SWARM_BERSERK_CHANCE:
                    follower.damage *= 1.0      # 无副作用：仅作为「改打最近目标」的标记
                    follower.berserk = True
                else:
                    follower.berserk = False
        survivors: list[Follower] = []
        for follower in self._followers:
            shots = follower.update(dt, player_position, self._enemies, self._room.bounds,
                                    ignore_lock=bool(getattr(follower, "berserk", False)))
            for position, velocity, damage in shots:
                self._projectiles.append(Projectile(
                    position, velocity, damage=damage, tag="summon", radius=2,
                    element=getattr(follower, "element", "") or "none",
                    # 破片乌鸦的镖命中后会崩出两片羽刃
                    spray_shards=2 if follower.variant == "crow" else 0))
            if follower.alive:
                survivors.append(follower)
            else:
                self._queue_follower_revive(follower)
        self._followers = survivors
        self._update_follower_revives(dt)

    def _queue_follower_revive(self, follower: Follower) -> None:
        """随从阵亡：进复活队列（玩家要求「死亡后一定冷却时间再复活，并提示生命与攻击」）。"""
        if follower.variant in ("bee", "drone", "hound", "crow"):
            # 蜂/无人机/影犬/乌鸦来自道具，每房重新召唤即可，不走复活（避免道具效果无限续）
            return
        self._follower_revives.append({
            "variant": follower.variant,
            "health": follower.health,
            "max_health": follower.max_health,
            "damage": follower.damage,
            "interval": follower.attack_interval,
            "range": follower.range,
            "timer": FOLLOWER_REVIVE_TIME,
        })
        self._push_toast(f"随从阵亡，{FOLLOWER_REVIVE_TIME:.0f} 秒后复活", 1.8)

    def _update_follower_revives(self, dt: float) -> None:
        """复活倒计时：到点重新放出来，并在提示里写明它的生命与攻击。"""
        if not self._follower_revives:
            return
        remaining: list[dict[str, object]] = []
        for entry in self._follower_revives:
            entry["timer"] = float(entry["timer"]) - dt
            if float(entry["timer"]) > 0:
                remaining.append(entry)
                continue
            health = float(entry["max_health"])
            follower = Follower(
                position=pygame.Vector2(self._player.x - 18, self._player.y + 10),
                health=health * FOLLOWER_REVIVE_HEAL_RATIO,
                max_health=health,
                damage=float(entry["damage"]),
                attack_interval=float(entry["interval"]),
                range=float(entry["range"]),
                variant=str(entry["variant"]),
                invuln_time=FOLLOWER_REVIVE_INVULN,
            )
            self._followers.append(follower)
            self._mark_deploy(follower, follower.position)
            self._push_toast(
                f"随从复活：生命 {follower.max_health:.0f} / 攻击 {follower.damage:.0f}", 2.2)
        self._follower_revives = remaining

    def _collector_drone_alive(self) -> bool:
        """场上有没有活着的采集无人机。"""
        return any(follower.variant == "drone" and follower.health > 0
                   for follower in self._followers)

    def _nearest_gold_drop(self, origin: pygame.Vector2,
                            radius: float) -> "Drop | None":
        """离 origin 最近的、还没被吸走的金币掉落（采集无人机拉线用）。"""
        best: Drop | None = None
        best_distance = radius * radius
        for drop in self._drops:
            if drop.kind != "gold":
                continue
            distance = drop.position.distance_squared_to(origin)
            if distance <= best_distance:
                best = drop
                best_distance = distance
        return best

    def _dominant_weapon_element(self) -> str:
        """当前四把武器里出现最多的元素（追火蜂的针弹继承它）。

        没有元素武器时返回空串 —— 蜂就只是普通针弹，不假装有元素。
        """
        counts: dict[str, int] = {}
        for index in range(4):
            if not self._slot_weapon_ids[index]:
                continue
            weapon = self._slot_weapons[index]
            element = str(getattr(weapon, "element", "") or "")
            if element and element != "none":
                counts[element] = counts.get(element, 0) + 1
        if not counts:
            return ""
        return max(counts.items(), key=lambda item: item[1])[0]

    def _update_mines(self, dt: float) -> None:
        """爬行地雷：沿地面追最近的敌人，贴脸后先亮 0.35 秒警告再炸。"""
        if not self._mines:
            return
        survivors: list[Mine] = []
        for mine in self._mines:
            exploded = mine.update(dt, self._enemies, self._room.bounds)
            if exploded:
                self._explode_mine(mine)
                continue
            if mine.life > 0:
                survivors.append(mine)
        self._mines = survivors

    def _explode_mine(self, mine: Mine) -> None:
        """地雷爆炸结算：范围内敌人受伤，出火焰脉冲 + 爆炸音效。"""
        center = mine.position.copy()
        for enemy in self._enemies:
            if getattr(enemy, "health", 0) <= 0:
                continue
            distance = enemy.position.distance_to(center)
            if distance > mine.blast_radius + getattr(enemy, "radius", 6):
                continue
            # 边缘伤害衰减到 60%，让「贴脸才炸」和「擦边」有区别
            falloff = max(0.6, 1.0 - 0.4 * (distance / max(1.0, mine.blast_radius)))
            damage = mine.damage * falloff * (1 + self._run_stats["damage"])
            knockback = (enemy.position - center)
            if knockback.length_squared() > 1e-6:
                knockback = knockback.normalize() * (MELEE_KNOCKBACK * 0.5)
            enemy.take_damage(damage, knockback)
            self._record_damage("爬行地雷", damage, False, "summon")
        self._explosions.append(ExplosionBurst(
            center, radius=round(mine.blast_radius), color=(255, 138, 74)))
        self._impact_pulses.append(ImpactPulse(center, max_radius=round(mine.blast_radius),
                                               color=(0xFF, 0x8A, 0x4A)))
        audio.play("explosion")

    def _deploy_mine(self) -> None:
        """在玩家脚下放一枚爬行地雷（道具 crawling_mine）。"""
        if len(self._mines) >= MAX_MINES:
            return
        offset = pygame.Vector2(self._upgrade_rng.uniform(-22, 22),
                                self._upgrade_rng.uniform(10, 26))
        position = pygame.Vector2(self._player.x, self._player.y) + offset
        mine = Mine(position=position,
                    damage=MINE_BLAST_DAMAGE + 1.5 * self._room_number,
                    warn_time=MINE_WARN_TIME)
        self._mines.append(mine)
        self._mark_deploy(mine, mine.position)

    def _update_turrets(self, dt: float) -> None:
        """炮台更新：定时开火、到寿命或耐久归零后移除。

        **每房只在进房时部署一次**（玩家要求「一关同一个道具只刷新一次」）：
        以前这里每隔几秒就会补投一座，道具越堆越多、屏幕上全是炮塔。
        现在部署集中在 `_deploy_room_summons`，这里只跑更新。
        """
        survivors: list[Turret] = []
        for turret in self._turrets:
            if turret.variant == "repair":
                # 维修站：每隔一段时间给玩家补护盾（不输出伤害）
                turret.attack_timer = max(0.0, turret.attack_timer - dt)
                if turret.attack_timer <= 0:
                    turret.attack_timer = 6.0
                    if self._player.shield < 20:
                        self._player.shield = min(20, self._player.shield + 4)
                        self._impact_pulses.append(ImpactPulse(
                            pygame.Vector2(self._player.x, self._player.y),
                            max_radius=18, color=HUD_LAYOUT.CYAN))
                if turret.alive:
                    survivors.append(turret)
                continue
            if turret.variant == "tracked":
                # 移动炮台底盘（美术清单 §9）：跟随玩家，开火前会刹停
                desired = pygame.Vector2(self._player.x - 26, self._player.y + 18)
                offset = desired - turret.position
                if offset.length_squared() > 9 and not self._enemies:
                    turret.position += offset.normalize() * min(70 * dt, offset.length())
            turret_timer_before = turret.attack_timer
            for position, velocity, damage in turret.update(dt, self._enemies):
                if turret.variant == "cannon":
                    # 断层炮架：贯穿光矛（最多穿 4 个目标）
                    self._projectiles.append(Projectile(
                        position, velocity, damage=damage, tag="summon", radius=3,
                        pierce=4, piercing=True, bullet="rail_lance"))
                else:
                    self._projectiles.append(Projectile(position, velocity, damage=damage,
                                                        tag="summon", radius=2))
            if (float(self._item_effects.get("turret_mark", 0)) > 0
                    and turret.attack_timer > turret_timer_before and self._enemies):
                # 提案 §13.10-B 哨兵之眼：炮台本帧开火 → 标记它的目标
                living = [enemy for enemy in self._enemies if enemy.health > 0]
                if living:
                    self._turret_mark_target = min(
                        living, key=lambda enemy: enemy.position
                        .distance_squared_to(turret.position))
                    self._turret_mark_time = TURRET_MARK_TIME
            if turret.alive:
                survivors.append(turret)
        self._turrets = survivors

    def _room_kind_is_battle(self) -> bool:
        return self._route.current.kind in BATTLE_KINDS

    def _deploy_room_summons(self) -> None:
        """进房时按道具效果部署召唤物：**每种道具在本房只部署一次**。

        玩家要求「一关同一个道具只刷新一次」——以前炮台会周期性补投，
        雷/蜂/无人机则可能叠加，导致屏幕上越堆越多。
        """
        if not self._room_kind_is_battle():
            return
        plans: tuple[tuple[str, str], ...] = (
            ("room_turret", "turret"), ("rune_tower", "rune"), ("repair_drone", "repair"),
            ("tracked_turret", "tracked"), ("stationary_sentry", "sentry"),
            ("fault_cannon", "cannon"), ("twin_tower", "twin"),
            ("twin_sentry", "twin"))
        for effect_key, variant in plans:
            if variant in self._deployed_this_room:
                continue
            cap = 2 if variant == "sentry" else MAX_TURRETS   # 静止哨兵同屏最多两台
            count = max(0, min(int(self._item_effects.get(effect_key, 0)), cap))
            if count <= 0:
                continue
            # 件数照道具本身来（「双哨戒」就是一次给两座），但**一关只部署这一回**
            for _ in range(count):
                self._deploy_turret(variant)
            self._deployed_this_room.add(variant)

    def _deploy_turret(self, variant: str = "turret") -> None:
        """在玩家附近空位放一座炮台（variant: turret / rune / repair）。"""
        offset = pygame.Vector2(-26, 18)
        position = pygame.Vector2(self._player.x, self._player.y) + offset
        position.x = max(self._room.bounds.left + 6,
                         min(self._room.bounds.right - 6, position.x))
        position.y = max(self._room.bounds.top + 6,
                         min(self._room.bounds.bottom - 6, position.y))
        # 提案 §6：炮塔伤害 = 玩家单发武器的 55%、射程 +20%、间隔 0.72s
        base_damage = 12.0 * (1 + self._run_stats["damage"])
        weapon = next((self._slot_weapons[index] for index in range(4)
                       if self._slot_weapon_ids[index]), None)
        if weapon is not None:
            base_damage = max(base_damage, weapon.damage)
        # 美术清单 §9：不同变体的定位差别要看得出（射程/射速/伤害各自取舍）
        variant_stats = {
            "turret": (0.75, 1.0, 0.42),     # 标准
            "rune": (0.35, 1.0, 1.0),        # 符文塔（不输出，只减速）
            "repair": (0.35, 1.0, 1.0),      # 维修站（只补盾）
            "tracked": (0.60, 0.9, 0.55),    # 移动底盘：跟着你走，伤害略低
            "sentry": (0.85, 1.15, 0.85),    # 静止哨兵：更远、更疼，但更慢
            "cannon": (1.10, 1.30, 1.35),    # 断层炮架：最高单发，射速最慢
            "twin": (0.55, 0.95, 0.30),      # 双生塔基：两门交替打，单发轻但射速快
        }.get(variant, (0.55, 1.0, 0.6))
        damage_scale, range_scale, interval = variant_stats
        turret = Turret(
            position=position, health=40.0,
            # 玩家反馈「炮台打不到怪」：伤害与攻速一起提上来，
            # 配合 followers.py 里的预判提前量与 430 弹速。
            damage=base_damage * damage_scale,
            # 提案 §6：射程 +20%，但不能长到半屏（上限 210px）
            range=min(210.0, (weapon.range * 1.2 if weapon is not None else 168.0) * range_scale),
            life=30.0 if variant in ("turret", "tracked", "sentry") else 36.0,
            attack_interval=interval,
            variant=variant,
        )
        self._turrets.append(turret)
        self._mark_deploy(turret, position)

    # ---- §9 召唤物部署三段动画（轮廓圈 → 由下向上拼装 → 核心点亮）----
    def _mark_deploy(self, entity: object, position: pygame.Vector2) -> None:
        """登记一次部署动画。entity 是刚生成的召唤物对象，动画期间由这里代画。"""
        self._deploy_fx.append({"entity": entity,
                                "position": pygame.Vector2(position),
                                "age": 0.0})
        if len(self._deploy_fx) > 24:
            del self._deploy_fx[:-24]

    def _update_deploy_fx(self, dt: float) -> None:
        if not self._deploy_fx:
            return
        for marker in self._deploy_fx:
            marker["age"] = float(marker["age"]) + dt
        self._deploy_fx = [marker for marker in self._deploy_fx
                           if float(marker["age"]) < DEPLOY_TOTAL_TIME]

    def _deploy_assembling_ids(self) -> set[int]:
        """还在「拼装」阶段（前 0.42 秒）的实体：本体先不画，交给动画代笔。"""
        limit = DEPLOY_RING_TIME + DEPLOY_RAISE_TIME
        return {id(marker["entity"]) for marker in self._deploy_fx
                if float(marker["age"]) < limit}

    def _draw_deploy_fx(self, surface: pygame.Surface) -> None:
        for marker in self._deploy_fx:
            age = float(marker["age"])
            position = marker["position"]
            center = (round(position.x), round(position.y))
            if age < DEPLOY_RING_TIME:
                # 阶段 1：地面阵营色轮廓圈由小撑开
                progress = age / DEPLOY_RING_TIME
                pygame.draw.circle(surface, DEPLOY_ALLY_COLOR, center,
                                   max(2, round(12 * progress)), 1)
                continue
            if age < DEPLOY_RING_TIME + DEPLOY_RAISE_TIME:
                # 阶段 2：轮廓圈固定，部件由下向上逐层拼装（三层，底下先出现）
                progress = (age - DEPLOY_RING_TIME) / DEPLOY_RAISE_TIME
                pygame.draw.circle(surface, DEPLOY_ALLY_COLOR, center, 12, 1)
                for tier in range(3):
                    tier_progress = min(1.0, max(0.0, progress * 3 - tier))
                    if tier_progress <= 0:
                        continue
                    height = max(1, round(5 * tier_progress))
                    bottom = center[1] + 9 - tier * 6
                    rect = pygame.Rect(center[0] - 7, bottom - height, 14, height)
                    fill = pygame.Surface(rect.size, pygame.SRCALPHA)
                    fill.fill((*DEPLOY_ALLY_COLOR, 90 + 50 * (2 - tier)))
                    surface.blit(fill, rect.topleft)
                continue
            # 阶段 3：核心点亮（一圈快速扩散的光环）
            progress = ((age - DEPLOY_RING_TIME - DEPLOY_RAISE_TIME) / DEPLOY_CORE_TIME)
            pygame.draw.circle(surface, DEPLOY_ALLY_COLOR, center,
                               max(3, round(6 + 10 * progress)), 1)

    def _spawn_shadow_hound(self) -> None:
        """影犬契约：跟随玩家、优先扑向残血敌人的近战召唤物。"""
        hound = Follower(
            position=pygame.Vector2(self._player.x - 18, self._player.y + 12),
            health=30.0, radius=4, attack_interval=1.6,
            range=160.0, damage=10.0 + 1.0 * self._room_number,
            speed=78.0, variant="hound",
        )
        self._followers.append(hound)
        self._mark_deploy(hound, hound.position)

    def _hire_follower(self, cost: int) -> str:
        """雇佣一名随从（佣兵营地）。"""
        if self._player.currency < cost:
            return f"金币不足（需要 {cost}）"
        self._player.currency -= cost
        # 全远程配置时，随从获得额外伤害（用户口径：随从不是流派，但可受益于远程专精）
        follower_damage = 7.0 + 1.0 * self._room_number
        if self._all_ranged_loadout():
            follower_damage *= 1.4
        # §8.2 C17 失控蜂群：随从伤害 +30%，并额外多带 2 名
        extra = 0
        if has_hook(self._curses, "swarm_unbound"):
            follower_damage *= SWARM_FOLLOWER_DAMAGE_SCALE
            extra = SWARM_EXTRA_FOLLOWERS
        for index in range(1 + extra):
            # 玩家反馈「随从攻击和存活偏弱」：血量 24 → 42，伤害 +60%，攻速更快。
            follower = Follower(
                position=pygame.Vector2(self._player.x + 20 + index * 8,
                                        self._player.y - 12 + index * 6),
                health=FOLLOWER_HEALTH, max_health=FOLLOWER_HEALTH,
                damage=follower_damage * 1.6, attack_interval=0.85,
            )
            self._followers.append(follower)
            self._mark_deploy(follower, follower.position)
        suffix = f"，另加 {extra} 名（失控蜂群）" if extra else ""
        return f"雇佣了一名随从（-{cost} 金币），本局有效{suffix}"

    def _greedy_ember_burst(self, origin: pygame.Vector2) -> None:
        """贪婪火种：小范围爆炸伤害敌人，玩家自己也掉少量血。"""
        radius = 30.0
        self._impact_pulses.append(ImpactPulse(origin.copy(), max_radius=round(radius),
                                               color=(255, 138, 66)))
        for enemy in self._live_enemies():
            if enemy.position.distance_squared_to(origin) <= radius * radius:
                damage = 6.0 * (1 + self._run_stats["damage"])
                enemy.take_damage(damage)
                self._record_damage("贪婪火种", damage, False, "curse")
        # 自己也会受少量伤害（不触发无敌保护，避免变成免费护盾）。
        self._player.health = max(0.0, self._player.health - 2.0)
        if self._player.health <= 0 and not self._run_defeat:
            self._run_defeat = True
            self._finish_run(victory=False)

    def _update_static_tide(self, dt: float) -> None:
        """静电潮：周期性朝玩家发射一枚追踪弹。"""
        if not has_hook(self._curses, "static_tide") or self._run_defeat or self._run_victory:
            return
        self._static_tide_timer -= dt
        if self._static_tide_timer > 0:
            return
        self._static_tide_timer = 4.0
        player_position = pygame.Vector2(self._player.x, self._player.y)
        origin = pygame.Vector2(self._room.bounds.left + 6, self._room.bounds.top + 6)
        direction = player_position - origin
        if direction.length_squared() <= 0:
            return
        self._enemy_projectiles.append(
            EnemyProjectile(origin, direction.normalize() * 115, 8.0, radius=4,
                            art="arena"))

    def _record_loot(self, kind: str, ref_id: str, count: int = 1) -> None:
        """记录本关获得的道具/武器/材料，供结算面板画图标用。"""
        entries = self._room_loot.setdefault("entries", [])
        assert isinstance(entries, list)
        for entry in entries:
            if entry["kind"] == kind and entry["ref_id"] == ref_id:
                entry["count"] = int(entry["count"]) + count
                return
        entries.append({"kind": kind, "ref_id": ref_id, "count": count})

    def _apply_item(self, item_id: str) -> None:
        item_id = self.resolve_item_id(item_id)
        definition = self._item_defs.get(item_id)
        if definition is None:
            return
        self._items[item_id] = self._items.get(item_id, 0) + 1
        self._record_loot("item", item_id)
        effects = definition.get("effects", {})
        if not isinstance(effects, dict):
            return
        for effect, value in effects.items():
            amount = float(value)
            if effect == "max_health":
                self._player.max_health += amount
                self._player.health = min(self._player.max_health, self._player.health + amount)
            elif effect in self._run_stats:
                if effect in DIMINISHING_STATS:
                    taken = self._item_stat_counts.get(effect, 0)
                    amount *= ITEM_STAT_DIMINISH ** taken
                    self._item_stat_counts[effect] = taken + 1
                self._run_stats[effect] += amount
            else:
                total = self._item_effects.get(effect, 0.0) + amount
                if effect == "lifesteal":
                    # 吸血线性叠加会变成"打不死"：总量封顶 18%
                    total = min(LIFESTEAL_CAP, total)
                self._item_effects[effect] = total
                if effect == "shadow_hound":
                    self._spawn_shadow_hound()
                elif effect == "core_bond":
                    self._grant_core_bond()
        cooldowns = definition.get("cooldowns", {})
        if isinstance(cooldowns, dict):
            for effect, duration in cooldowns.items():
                self._effect_cooldown_duration[effect] = max(
                    self._effect_cooldown_duration.get(effect, 0.0), float(duration)
                )
        # 拿到召唤类道具立刻在本房部署一次（仍然是一关一次：靠 _deployed_this_room 去重）
        if any(key in effects for key in ("room_turret", "rune_tower", "repair_drone")):
            self._deploy_room_summons()

    # 升级曲线参数：一只普通怪掉 2 点经验，一房约 12-40 只。
    # 试玩反馈「升级太慢」，因此门槛下调、经验产出翻倍，
    # 目标节奏回到「前期一房约 1 级，后期逐渐放缓」。
    # 玩家实测「打到 40–50 关才 9 级」——升级太慢。门槛再降一档并把成长放缓，
    # 目标：前 10 房升 4–5 级，中期每 1–2 房一级。
    LEVEL_BASE_COST = 30
    LEVEL_GROWTH = 14
    LEVEL_COST_CAP = 190

    # 每项属性最多叠几层；等级提升界面用它画「已叠进度」条。
    UPGRADE_CAPS = {"damage": 6, "attack_speed": 5, "move_speed": 5, "max_health": 5,
                    "crit_chance": 4, "crit_damage": 4, "dodge_cooldown": 4,
                    "pickup_range": 4, "knockback": 5, "element_power": 6, "luck": 5}

    @classmethod
    def _upgrade_limit(cls, stat: str) -> float:
        """某项属性叠满时的累计值（闪避冷却是负数增量，取绝对值）。"""
        cap = cls.UPGRADE_CAPS.get(stat)
        if cap is None:
            return 0.0
        return abs(cap * UPGRADE_INCREMENTS[stat])

    @classmethod
    def _level_threshold(cls, level: int) -> int:
        """升到下一级所需经验。"""
        return min(cls.LEVEL_BASE_COST + cls.LEVEL_GROWTH * level, cls.LEVEL_COST_CAP)

    def _check_level_up(self) -> None:
        while True:
            threshold = self._level_threshold(self._upgrade_count)
            if self._player.experience < threshold:
                break
            self._player.experience -= threshold
            self._upgrade_count += 1
            self._queued_level_ups += 1
            audio.play("level_up")
            audio.play("level_up")
        # 升级选卡不在战斗中弹出：排队到玩家传送进下一房时统一选择（试玩反馈）

    def _show_next_upgrade(self) -> None:
        if self._queued_level_ups <= 0:
            return
        self._queued_level_ups -= 1
        choices = [
            ("伤害", "damage"), ("攻击速度", "attack_speed"), ("移动速度", "move_speed"),
            ("最大生命", "max_health"), ("暴击率", "crit_chance"), ("暴击伤害", "crit_damage"),
            ("闪避冷却", "dodge_cooldown"), ("拾取范围", "pickup_range"),
            ("击退", "knockback"), ("元素强度", "element_power"), ("幸运", "luck"),
        ]
        # 叠满就移出候选；闪避冷却是负增量，必须按绝对值比较，否则永远刷不出来。
        choices = [(label, stat) for label, stat in choices
                   if abs(self._run_stats[stat]) < self._upgrade_limit(stat) - 1e-9]
        if self._active_flow() == "法术专精":
            choices.sort(key=lambda option: option[1] != "element_power")
        rng = random.Random(self._upgrade_rng.getrandbits(32))
        rng.shuffle(choices)
        # 提案 §10.3：前三次升级保证至少出现一项基础属性
        # （伤害 / 攻速 / 最大生命 / 闪避之一），降低开局挫败感。
        if self._upgrade_picks < GUARANTEED_BASIC_PICKS:
            basics = [option for option in choices
                      if option[1] in GUARANTEED_BASIC_STATS]
            if basics:
                guaranteed = basics[0]
                choices = [guaranteed] + [option for option in choices
                                          if option is not guaranteed]
        self._upgrade_options = [("治疗：回复 18 生命（满血时获得 12 护盾）", "heal")]
        self._upgrade_options.extend(choices[:2])
        # 过期档案（提案 §13.5）：每 3 次升级多看到一个「档案选项」，
        # 不选它就会让下一房精英获得抗性 —— 升级质量与战斗代价绑定。
        self._expired_extra_index = -1
        if (float(self._item_effects.get("expired_archive", 0)) > 0
                and self._upgrade_picks > 0
                and self._upgrade_picks % EXPIRED_ARCHIVE_EVERY == 0
                and len(choices) > 2):
            extra = choices[2]
            self._upgrade_options.append(
                (f"档案：{extra[0]}（不选则下一房精英获得抗性）", extra[1]))
            self._expired_extra_index = len(self._upgrade_options) - 1
        self._upgrade_pending = True

    def _choose_upgrade(self, index: int) -> None:
        if not self._upgrade_pending or not 0 <= index < len(self._upgrade_options):
            return
        label, stat = self._upgrade_options[index]
        if stat == "heal":
            if self._player.health < self._player.max_health:
                heal = UPGRADE_HEAL_AMOUNT * self._curse_mult("healing")
                self._player.health = min(self._player.max_health, self._player.health + heal)
            else:
                self._player.shield = min(10, self._player.shield + 10)
        else:
            self._run_stats[stat] += UPGRADE_INCREMENTS[stat]
            if stat == "max_health":
                self._player.max_health += 6
                self._player.health = min(self._player.max_health, self._player.health + 6)
        if self._expired_extra_index >= 0 and index != self._expired_extra_index:
            # 没选档案选项：记一次，下一房精英带上抗性
            self._expired_archive_skips += 1
        self._expired_extra_index = -1
        self._upgrade_pending = False
        self._upgrade_options.clear()
        self._upgrade_picks += 1
        if self._queued_level_ups:
            self._show_next_upgrade()
        elif self._pending_room_transition:
            # 传送途中排队的升级都选完了 → 继续换房
            self._pending_room_transition = False
            self._enter_next_room()

    def _equipped_tags(self) -> list[str]:
        """已装武器的主流派标签（空槽不计入）。"""
        tags: list[str] = []
        for index, weapon_id in enumerate(self._slot_weapon_ids):
            if weapon_id and weapon_id in self._weapon_defs:
                tags.append(str(self._weapon_defs[weapon_id].get("tag", "ranged")))
        return tags

    def _active_flow(self) -> str:
        """流派专精：只认近战/法术/远程三种，且四把同类才成立。

        随从不算独立流派（用户口径）：带召唤武器时一律视为混合。
        """
        tags = self._equipped_tags()
        if len(tags) < 4 or len(set(tags)) != 1:
            return "混合"
        return {"melee": "近战专精", "spell": "法术专精",
                "ranged": "远程专精"}.get(tags[0], "混合")

    def _all_ranged_loadout(self) -> bool:
        """四把是否全是远程武器（用于给随从加伤害）。"""
        tags = self._equipped_tags()
        return len(tags) == 4 and all(tag == "ranged" for tag in tags)

    def _render(self) -> None:
        assert self._window is not None and self._canvas is not None
        assert self._font is not None and self._small_font is not None
        if self._title_open:
            self._draw_title(self._canvas)
            # 开始界面里可以叠加图鉴/设置，关闭后仍回到标题（不会误开局）
            if self._codex_open:
                self._draw_codex(self._canvas)
            if self._settings_open:
                self._draw_settings(self._canvas)
            self._blit_to_window()
            return
        self._canvas.fill((24, 22, 34))
        self._draw_grid(self._canvas)
        self._draw_room(self._canvas)
        self._draw_special_magic_array(self._canvas)
        if (self._route.current.kind is RoomKind.ELITE
                and self._room_elapsed < ELITE_FRAME_SHOW_TIME):
            # 精英入场标识：只在开场 1.2 秒提示一次，之后不再常驻
            # （玩家反馈：地图中央一直挂着黄框，不知道是什么）
            alpha = 255 - int(200 * min(1.0, self._room_elapsed / ELITE_FRAME_SHOW_TIME))
            frame = station_art.elite_frame(96, 72)
            frame.set_alpha(max(30, alpha))
            self._canvas.blit(frame, (self._room.bounds.centerx - 48,
                                      self._room.bounds.centery - 36))
        self._draw_rescue_marks(self._canvas)
        assembling = self._deploy_assembling_ids()
        shard_count = int(self._item_effects.get("orbit_shard", 0))
        if shard_count > 0:
            orbit_center = pygame.Vector2(self._player.x, self._player.y)
            for index in range(min(shard_count, 4)):
                angle = self._orbit_angle + index * (6.2832 / max(1, shard_count))
                point = orbit_center + pygame.Vector2(26.0, 0).rotate_rad(angle)
                pygame.draw.rect(self._canvas, (208, 168, 255),
                                 (round(point.x) - 2, round(point.y) - 2, 4, 4))
        for strike in self._ground_strikes:
            strike.draw(self._canvas)
        for pulse in self._sector_pulses:
            pulse.draw(self._canvas)
        # 美术清单 §10：材料展示台（24×24 悬浮菱晶架 × 3 个家族，只显示已收集刻度）
        self._draw_material_display(self._canvas)
        # 美术清单 §10：敌潮入口 —— 深红裂口 + 外圈警示环 + 冲天光柱，
        # 贴着敌人脚下画（用户反馈：之前的深红十字太暗、太小，还没对齐全就散了）
        for crack in self._entry_cracks:
            age = float(crack["age"])
            spot = crack["position"]
            assert isinstance(spot, pygame.Vector2)
            progress = min(1.0, age / ENTRY_CRACK_TIME)
            # 前 40% 撑开、后 60% 收拢：两端小、中段最大
            spread = 1.0 - abs(progress - 0.4) / 0.6
            radius = int(4 + (ENTRY_CRACK_MAX_RADIUS - 4) * max(0.0, spread))
            cx, cy = round(spot.x), round(spot.y)
            # 半透明实心底：深红 → 橙红，越接近消失越亮（不是越来越暗）
            plate = pygame.Surface((radius * 2 + 4, radius * 2 + 4), pygame.SRCALPHA)
            mid = radius + 2
            pygame.draw.circle(plate, (0xC8, 0x24, 0x2C, 80), (mid, mid), radius)
            pygame.draw.circle(plate, (0xFF, 0x6A, 0x3A, 140), (mid, mid), max(3, radius // 2))
            pygame.draw.circle(plate, (0xFF, 0xF0, 0xC0, 170), (mid, mid), 2)
            # 竖向裂口：一眼看出「它是从地缝里钻出来的」
            pygame.draw.polygon(plate, (0xFF, 0xB4, 0x6A, 240),
                                [(mid - 2, mid - radius), (mid + 2, mid - radius),
                                 (mid + 1, mid + radius), (mid - 1, mid + radius)])
            self._canvas.blit(plate, (cx - mid, cy - mid))
            # 外圈警示环 + 四道裂口，跟着半径张开
            pygame.draw.circle(self._canvas, (0xFF, 0x9A, 0x5A), (cx, cy), radius + 2, 1)
            for step in range(4):
                angle = 90.0 * step + progress * 45.0
                offset = pygame.Vector2(radius + 3, 0).rotate(angle)
                tip = pygame.Vector2(radius + 9, 0).rotate(angle)
                pygame.draw.line(self._canvas, (0xFF, 0xC0, 0x7A),
                                 (round(cx + offset.x), round(cy + offset.y)),
                                 (round(cx + tip.x), round(cy + tip.y)), 1)
            # 冲天光柱：一眼能看出「这里刚裂开」
            beam_height = int(10 * spread)
            if beam_height > 2:
                pygame.draw.rect(self._canvas, (0xFF, 0xD8, 0x9A),
                                 (cx - 1, cy - beam_height, 2, beam_height))
        # 提案 §13.10-B：镜台 / 可改造孢子 / 落点预览
        if self._mirror_stand is not None:
            stand_rect = self._mirror_stand["rect"]
            assert isinstance(stand_rect, pygame.Rect)
            ready = float(self._mirror_stand["charge"]) <= 0
            pygame.draw.rect(self._canvas,
                             (200, 170, 255) if ready else (90, 80, 120),
                             stand_rect, 1)
            if ready:
                pygame.draw.line(self._canvas, (231, 224, 255),
                                 (stand_rect.left + 4, stand_rect.bottom - 3),
                                 (stand_rect.right - 4, stand_rect.top + 2), 1)
        if self._mutable_spore is not None:
            spore_spot = self._mutable_spore["position"]
            assert isinstance(spore_spot, pygame.Vector2)
            spore_centre = (round(spore_spot.x), round(spore_spot.y))
            if float(self._mutable_spore["cover_time"]) > 0:
                pygame.draw.rect(self._canvas, (151, 229, 255),
                                 (spore_centre[0] - 14, spore_centre[1] - 6, 28, 12), 1)
            elif not bool(self._mutable_spore["used"]):
                pygame.draw.circle(self._canvas, (0x91, 0xE3, 0x6A), spore_centre, 6, 1)
                pygame.draw.circle(self._canvas, (0x4E, 0x8A, 0x3C), spore_centre, 3)
        if self._scope_preview is not None:
            preview_spot = self._scope_preview["position"]
            assert isinstance(preview_spot, pygame.Vector2)
            pygame.draw.circle(self._canvas, (255, 226, 107),
                               (round(preview_spot.x), round(preview_spot.y)),
                               round(float(self._scope_preview["radius"])), 1)
        # 提案 §13.10-B：种子 / 晶格连线 / 侦察标记（友方信息层，压在弹体之下）
        for seed in self._blast_seeds:
            centre = (round(seed.x), round(seed.y))
            pygame.draw.polygon(self._canvas, (255, 168, 96),
                                [(centre[0], centre[1] - 4), (centre[0] + 3, centre[1]),
                                 (centre[0], centre[1] + 4), (centre[0] - 3, centre[1])], 1)
        for line in self._lattice_lines:
            start = line["start"]
            end = line["end"]
            assert isinstance(start, pygame.Vector2) and isinstance(end, pygame.Vector2)
            color = (120, 120, 150) if bool(line["used"]) else (200, 170, 255)
            pygame.draw.line(self._canvas, color,
                             (round(start.x), round(start.y)),
                             (round(end.x), round(end.y)), 1)
        for enemy in self._scout_targets:
            centre = (round(enemy.position.x), round(enemy.position.y - 16))
            pygame.draw.circle(self._canvas, (140, 226, 255), centre, 5, 1)
            pygame.draw.line(self._canvas, (140, 226, 255),
                             (centre[0], centre[1] + 5), (centre[0], centre[1] + 8), 1)
        self._draw_rift_hazards(self._canvas)
        self._draw_terrain_hazards(self._canvas)
        self._draw_curse_overlays(self._canvas)
        for marker in self._special_markers:
            marker.draw(self._canvas, self._room.bounds)
        for drop in self._drops:
            drop.draw(self._canvas, self._drop_icon(drop))
        for enemy in self._enemies:
            frame = self._enemy_frame(enemy)
            enemy.draw(self._canvas, self._with_rim(frame) if frame is not None else None)
            # 提案 §16.2：招式族攻击帧叠一层（缺素材时什么都不画，不会报错）
            if not enemy.is_boss and getattr(enemy, "attack_cooldown", 0.0) > 2.0:
                family = ENEMY_ATTACK_FAMILY.get(enemy.kind, "")
                frames = enemy_attack_frames(family) if family else []
                if frames:
                    index = int(pygame.time.get_ticks() / 90) % len(frames)
                    self._canvas.blit(frames[index], frames[index].get_rect(
                        center=(round(enemy.x), round(enemy.y))))
            # 精英的识别靠金色外骨骼描边 + 词缀徽记（玩家要求去掉头顶的「精英」文字）
        if int(self._settings.get("show_enemy_hp", 0)) > 0:
            self._draw_enemy_health_bars(self._canvas)
        for dying, elapsed in self._dying_enemies:
            frames = self._enemy_frames.get((dying.kind, "death"))
            if not frames:
                continue
            index = min(len(frames) - 1, int(elapsed / ENEMY_ANIM_FPS["death"]))
            sprite = frames[index]
            self._canvas.blit(sprite, sprite.get_rect(
                center=(round(dying.x), round(dying.y))))
        # ---- 召唤/建筑实体（§9）：部署动画 → 环绕碎片 → 诱饵 → 治疗孢子 → 炮台 → 随从 ----
        self._player.draw(self._canvas, self._player_frame())
        self._draw_weapon_orbit(self._canvas)
        self._draw_weapon_fx(self._canvas)
        self._draw_deploy_fx(self._canvas)
        for decoy in self._decoys:
            if id(decoy) in assembling:
                continue
            point = decoy["position"]
            center = (round(point.x), round(point.y))
            sprite = self._station_sprite("summon_decoy")
            if sprite is not None:
                # 诱饵木偶贴图（assets/sprites/summon_decoy.png）：草人骨架 + 布片 + 黄灯
                self._canvas.blit(sprite, sprite.get_rect(
                    center=(center[0], center[1] - 1)))
            else:
                pygame.draw.circle(self._canvas, (240, 210, 120), center, 6, 1)
                pygame.draw.line(self._canvas, (240, 210, 120),
                                 (center[0] - 3, center[1]),
                                 (center[0] + 3, center[1]), 1)
        for spore in self._heal_spores:
            if id(spore) in assembling:
                continue
            center = (round(spore.x), round(spore.y))
            # 治疗半径提示：淡淡的绿圈，说明「站进来才回血」
            pygame.draw.circle(self._canvas, (60, 120, 76), center, 26, 1)
            sprite = self._station_sprite("summon_spore")
            if sprite is not None:
                # 孢子贴图（assets/sprites/summon_spore.png）：伞盖 + 罩内孢体
                self._canvas.blit(sprite, sprite.get_rect(
                    center=(center[0], center[1] - 1)))
            else:
                pygame.draw.circle(self._canvas, (140, 230, 160), center, 7, 1)
                pygame.draw.line(self._canvas, (140, 230, 160), (center[0] - 3, center[1]),
                                 (center[0] + 3, center[1]), 1)
        # 盾卫构件：两片浮盾
        if float(self._item_effects.get("shield_ward", 0)) > 0:
            ward_sprite = self._station_sprite("summon_shield_piece")
            for index in range(SHIELD_WARD_COUNT):
                angle = math.degrees(self._shield_ward_angle + index * math.pi)
                guard = pygame.Vector2(self._player.x, self._player.y) + pygame.Vector2(
                    SHIELD_WARD_RADIUS, 0).rotate(angle)
                if ward_sprite is not None:
                    self._canvas.blit(ward_sprite, ward_sprite.get_rect(
                        center=(round(guard.x), round(guard.y))))
                else:
                    pygame.draw.circle(self._canvas, HUD_LAYOUT.CYAN,
                                       (round(guard.x), round(guard.y)), 5, 1)
        # 治疗蜂箱：固定在玩家侧后方的蜂箱本体
        if float(self._item_effects.get("heal_hive", 0)) > 0:
            hive_sprite = self._station_sprite("summon_heal_hive")
            hive_pos = (round(self._player.x - 20), round(self._player.y + 18))
            if hive_sprite is not None:
                self._canvas.blit(hive_sprite, hive_sprite.get_rect(center=hive_pos))
            else:
                pygame.draw.rect(self._canvas, (255, 200, 87), (*hive_pos, 12, 10), 1)
        # 空投箱：落地前画虚线落点
        if self._supply_crate is not None and not self._supply_crate_opened:
            crate_pos = (round(self._supply_crate.x), round(self._supply_crate.y))
            crate_sprite = self._station_sprite("summon_supply_crate")
            if self._supply_crate_lands > 0:
                for step in range(0, 20, 4):
                    pygame.draw.rect(self._canvas, HUD_LAYOUT.GOLD,
                                     (crate_pos[0] - 10 + step, crate_pos[1] + 10, 2, 1))
            elif crate_sprite is not None:
                self._canvas.blit(crate_sprite, crate_sprite.get_rect(center=crate_pos))
        # 孢子温室：罩棚 + 绿色点状减速罩 + 地上滚出来的减速孢
        if self._greenhouse is not None:
            centre = (round(self._greenhouse.x), round(self._greenhouse.y))
            greenhouse_sprite = self._station_sprite("summon_spore_greenhouse")
            if greenhouse_sprite is not None:
                self._canvas.blit(greenhouse_sprite,
                                  greenhouse_sprite.get_rect(center=centre))
            else:
                pygame.draw.circle(self._canvas, (0x91, 0xE3, 0x6A), centre, 10, 1)
            # 减速罩用绿色点状轮廓（美术清单：不能画成实心伤害圈）
            for step in range(0, 24):
                angle = step * 15.0
                dot = pygame.Vector2(GREENHOUSE_ZONE_RADIUS, 0).rotate(angle)
                point = (round(self._greenhouse.x + dot.x), round(self._greenhouse.y + dot.y))
                if self._canvas.get_rect().collidepoint(point):
                    self._canvas.set_at(point, (0x4E, 0x8A, 0x3C))
            for spore in self._greenhouse_spores:
                spot = spore["position"]
                assert isinstance(spot, pygame.Vector2)
                spore_centre = (round(spot.x), round(spot.y))
                pygame.draw.circle(self._canvas, (0x91, 0xE3, 0x6A), spore_centre, 4, 1)
                pygame.draw.circle(self._canvas, (0x4E, 0x8A, 0x3C), spore_centre, 2)
        # 镜面堡垒：两面悬空镜墙（反弹瞬间镜面作 1 帧斜切）
        for panel in self._mirror_bastion_panels:
            panel_rect = panel["rect"]
            assert isinstance(panel_rect, pygame.Rect)
            bastion_sprite = self._station_sprite("summon_mirror_bastion")
            if bastion_sprite is not None:
                self._canvas.blit(bastion_sprite, panel_rect.topleft)
            else:
                pygame.draw.rect(self._canvas, (0xB5, 0x8C, 0xFF), panel_rect, 1)
            if float(panel["flash"]) > 0:
                pygame.draw.line(self._canvas, (0xE7, 0xE0, 0xFF),
                                 (panel_rect.left + 3, panel_rect.bottom - 2),
                                 (panel_rect.right - 3, panel_rect.top + 2))
        # 掩体投影仪：投影出的墙段（最后两秒闪烁，提示即将消失）
        if self._cover_wall is not None:
            wall_rect = self._cover_wall["rect"]
            assert isinstance(wall_rect, pygame.Rect)
            wall_sprite = self._station_sprite("summon_cover_wall")
            wall_left = float(self._cover_wall["timer"])
            if wall_sprite is not None:
                scaled = pygame.transform.scale(wall_sprite,
                                                (wall_rect.width, wall_rect.height))
                if wall_left > COVER_WALL_WARN or int(wall_left * 8) % 2 == 0:
                    self._canvas.blit(scaled, wall_rect.topleft)
            else:
                pygame.draw.rect(self._canvas, HUD_LAYOUT.CYAN, wall_rect, 1)
        # 盾菇孢子：成熟前一跳一跳地鼓包，成熟后亮起等玩家去捡
        for spore in self._shield_spores:
            spore_pos = spore["position"]
            assert isinstance(spore_pos, pygame.Vector2)
            spore_sprite = self._station_sprite("summon_shield_spore")
            centre = (round(spore_pos.x), round(spore_pos.y))
            if spore_sprite is not None:
                if not bool(spore["mature"]) and int(float(spore["timer"]) * 4) % 2 == 0:
                    centre = (centre[0], centre[1] - 1)
                self._canvas.blit(spore_sprite, spore_sprite.get_rect(center=centre))
            else:
                pygame.draw.circle(self._canvas, HUD_LAYOUT.CYAN, centre, 4, 1)
            if bool(spore["mature"]):
                glow = 10 + int(abs(pygame.time.get_ticks() % 1000 - 500) / 100)
                pygame.draw.circle(self._canvas, HUD_LAYOUT.CYAN, centre, glow, 1)
        for turret in self._turrets:
            if id(turret) in assembling:
                continue
            turret.draw(self._canvas,
                        self._station_sprite(_TURRET_SPRITE.get(turret.variant,
                                                                "turret_base")))
        for follower in self._followers:
            if id(follower) in assembling:
                continue
            follower.draw(self._canvas,
                          self._station_sprite(_FOLLOWER_SPRITE.get(follower.variant,
                                                                    "summon_follower")))
        for mine in self._mines:
            if id(mine) in assembling:
                continue
            mine.draw(self._canvas, self._station_sprite(MINE_SPRITE))
            if self._collector_drone_alive():
                # 采集无人机干活时画一条细金线：说明「钱是被它吸过来的」
                drone = next((f for f in self._followers if f.variant == "drone"), None)
                if drone is not None:
                    nearest = self._nearest_gold_drop(drone.position, 78.0)
                    if nearest is not None:
                        pygame.draw.line(self._canvas, (255, 200, 96),
                                         (round(drone.position.x), round(drone.position.y)),
                                         (round(nearest.position.x), round(nearest.position.y)), 1)
        for sweep in self._lane_sweeps:
            sweep.draw(self._canvas, self._room.bounds)
        for zone in self._corrosion_zones:
            zone.draw(self._canvas)
        for zone in self._elemental_grounds:
            zone.draw(self._canvas)
        for meteor in self._meteors:
            meteor.draw(self._canvas)
        for field_effect in self._overload_fields:
            field_effect.draw(self._canvas)
        # ---- 弹体与命中特效：严格按提案 §16.4 的图层顺序 ----
        # 玩家弹体 → 敌方弹体（必须盖过友方粒子）→ 命中特效 → 飘字/HUD
        for projectile in self._projectiles:
            projectile.draw(self._canvas)
        for projectile in self._enemy_projectiles:
            projectile.draw(self._canvas)
        for pulse in self._impact_pulses:
            pulse.draw(self._canvas)
        for burst in self._explosions:
            burst.draw(self._canvas)
        for spark in self._hit_sparks:
            spark.draw(self._canvas)
        for burst in self._reaction_bursts:
            burst.draw(self._canvas)
        for shell in self._skyfall_shells:
            shell.draw(self._canvas)
        for number in self._damage_numbers:
            number.draw(self._canvas)
        self._draw_float_labels(self._canvas)
        if self._flash_time > 0:
            # §11.7 闪光强度：只在画面边缘给一圈红，不整屏白闪
            level = int(self._settings.get("flash", 1))
            alpha = int(60 + 40 * level * (self._flash_time / 0.18))
            edge = pygame.Surface(self._canvas.get_size(), pygame.SRCALPHA)
            width, height = self._canvas.get_size()
            band = 14 + 4 * level
            tint = (200, 40, 60, min(180, alpha))
            edge.fill(tint, pygame.Rect(0, 0, width, band))
            edge.fill(tint, pygame.Rect(0, height - band, width, band))
            edge.fill(tint, pygame.Rect(0, 0, band, height))
            edge.fill(tint, pygame.Rect(width - band, 0, band, height))
            self._canvas.blit(edge, (0, 0))
        for weapon in self._slot_weapons:
            weapon.draw(self._canvas, self._player)
        if has_hook(self._curses, "blind_mirror"):
            # 诅咒「盲区镜」：屏幕边缘压暗，中间留出可视圈。
            self._draw_blind_vignette(self._canvas)
        if self._show_damage_stats:
            self._draw_damage_stats(self._canvas)
        # HUD 与所有面板放在最后画：否则玩家/子弹/敌人会盖住文字
        self._draw_hud(self._canvas)
        if self.paused:
            overlay = pygame.Surface(self._canvas.get_size(), pygame.SRCALPHA)
            overlay.fill((*HUD_LAYOUT.PANEL, 240))
            self._canvas.blit(overlay, (0, 0))
            self._draw_pause_panel(self._canvas)
        self._blit_to_window()

    # 窗口最小尺寸 = 逻辑分辨率（1 倍）。再小就只能裁剪画面，所以直接顶回去。
    MIN_WINDOW_SIZE = (480, 270)

    def _clamp_window_size(self, size: tuple[int, int]) -> None:
        """玩家把窗口拖得比 1 倍还小时，顶回最小尺寸 —— 避免画面被裁掉一块。

        没有最小尺寸限制时，480 宽的画面在 300 宽的窗口里会被左右各切一块，
        而且鼠标换算会把黑边当成画面外，玩家会觉得「点不中」。
        """
        width, height = size
        min_width, min_height = self.MIN_WINDOW_SIZE
        if width >= min_width and height >= min_height:
            return
        clamped = (max(min_width, width), max(min_height, height))
        try:
            self._window = pygame.display.set_mode(clamped, pygame.RESIZABLE)
        except pygame.error:
            # 没有显示设备（测试环境）时不动，别崩
            return

    def _window_to_logical(self, pos: tuple[int, int]) -> tuple[int, int] | None:
        """把鼠标的窗口坐标换算成逻辑画布坐标；点在黑边上则返回 None。"""
        if self._window is None:
            return None
        window_width, window_height = self._window.get_size()
        scale = max(1, min(window_width // self.config.logical_width,
                           window_height // self.config.logical_height))
        scaled_w = self.config.logical_width * scale
        scaled_h = self.config.logical_height * scale
        offset_x = (window_width - scaled_w) // 2
        offset_y = (window_height - scaled_h) // 2
        logical_x = (pos[0] - offset_x) // scale
        logical_y = (pos[1] - offset_y) // scale
        if not (0 <= logical_x < self.config.logical_width
                and 0 <= logical_y < self.config.logical_height):
            return None
        return (logical_x, logical_y)

    def _bag_weapon_slot_rect(self, index: int) -> pygame.Rect:
        """背包里第 index 个武器槽的矩形（§11.3：网格区上方一行四个）。"""
        return pygame.Rect(self.BAG_GRID[0] + index * (self.BAG_SLOT_W + self.BAG_SLOT_GAP),
                           self.BAG_SLOTS_Y, self.BAG_SLOT_W, self.BAG_SLOT_H)

    def _handle_mouse_release(self, pos: tuple[int, int]) -> bool:
        """松手：把正在拖的武器放进落点处的武器槽。"""
        if self._drag_weapon < 0:
            return False
        drag_index = self._drag_weapon
        self._drag_weapon = -1
        self._drag_pos = None
        logical = self._window_to_logical(pos)
        if logical is None:
            return True
        if not 0 <= drag_index < len(self._bag_weapons):
            return True
        weapon_id = self._bag_weapons[drag_index]
        for slot in range(4):
            if self._bag_weapon_slot_rect(slot).collidepoint(logical):
                self._install_weapon(slot, weapon_id)
                self._bag_weapons.pop(drag_index)
                self._bag_weapon_cursor = 0
                self._selected_slot = slot
                return True
        return True

    def _handle_mouse_motion(self, pos: tuple[int, int]) -> None:
        """鼠标移动：拖拽跟随 + 商店悬停高亮（显示该商品的详细文本）。"""
        logical = self._window_to_logical(pos)
        if self._drag_weapon >= 0:
            self._drag_pos = logical
            return
        if logical is None:
            return
        # 卖出模式：悬停更新选中格，右侧显示回收价
        if self._shop is not None and self._shop_sell_mode:
            entries = self._sell_entries()
            for index in range(min(40, len(entries))):
                if self._sell_grid_rect(index).collidepoint(logical):
                    self._shop_sell_cursor = index
                    return
            return
        # 商店：鼠标靠近哪一格就选中哪一格，详情卡随之显示完整说明
        if self._shop is not None:
            for index in range(len(self._shop.slots)):
                if self._shop_slot_rect(index).collidepoint(logical):
                    self._shop_cursor = index
                    return
        # 场景交互台与奖励卡：悬停时也给出提示
        self._hover_point = logical

    def _hovered_station(self) -> dict[str, object] | None:
        """鼠标悬停的交互台（用于在鼠标旁显示介绍）。"""
        point = getattr(self, "_hover_point", None)
        if point is None:
            return None
        for station in self._stations:
            if bool(station["done"]):
                continue
            rect = station["rect"]
            assert isinstance(rect, pygame.Rect)
            if rect.inflate(14, 14).collidepoint(point):
                return station
        return None

    def _modal_panel_open(self) -> bool:
        """是否有「会吃掉 ESC」的模态面板正开着（商店/结算/图鉴）。"""
        return (self._shop is not None or self._room_panel_pending
                or self._codex_open)

    def _panel_covers_world(self) -> bool:
        """是否有全屏面板正在遮挡场景（此时不应再响应场景台子的点击）。"""
        # 注意：奖励台子是场景的一部分（四选一直接在房里点台子），
        # 所以不能用 _reward_pending 判定遮挡。
        return (self._shop is not None or self._forge_open or self._bag_open
                or self._codex_open or self._room_panel_pending
                or self._upgrade_pending or self.paused or self._title_open)

    def _handle_mouse_click(self, pos: tuple[int, int]) -> bool:
        """鼠标点击：返回 True 表示已处理（不再走键盘逻辑）。"""
        logical = self._window_to_logical(pos)
        if logical is None:
            return False
        point = pygame.Vector2(logical)
        width = self.config.logical_width

        # 0a) 设置界面：点页签 / 点条目左右半区改值 / 点底栏关闭
        if self._settings_open:
            for index in range(len(SETTINGS_TABS)):
                if self._settings_tab_rect(index).collidepoint(logical):
                    self._settings_tab = index
                    self._settings_cursor = 0
                    return True
            tab_items = SETTINGS_ITEMS[SETTINGS_TABS[self._settings_tab]]
            for index in range(len(tab_items)):
                row = self._settings_row_rect(index)
                if row.collidepoint(logical):
                    self._settings_cursor = index
                    key = tab_items[index][0]
                    self._settings_adjust(key, 1 if logical[0] > row.centerx else -1)
                    self._save_progress()
                    return True
            return True      # 退出统一用 ESC，不再画单独的关闭按钮

        # 0a00) 本关结算面板：点格子看详情、点继续推进
        if self._loot_panel and self._room_panel_pending:
            if self._loot_continue_rect().collidepoint(logical):
                self._close_room_panel()
                return True
            for index in range(len(self._loot_entries()[:self.LOOT_PER_PAGE])):
                if self._loot_cell_rect(index).collidepoint(logical):
                    self._loot_cursor = index
                    return True
            return True

        # 0a0) 图鉴（可能叠加在标题页上）：点底部翻页/关闭
        if self._codex_open:
            if pygame.Rect(width // 2 - 60, 250, 120, 16).collidepoint(logical):
                if self._title_open:
                    self._codex_open = False
                else:
                    self._codex_page = (self._codex_page + 1) % 3
            return True

        # 0a) 标题菜单：点菜单项即选中并确认
        if self._title_open:
            for index in range(len(TITLE_MENU)):
                if self._title_rect(index).collidepoint(logical):
                    self._title_selection = index
                    self._confirm_title()
                    return True
            return True

        # 0a2) 锻造界面：点武器卡即锻造
        if self._forge_open:
            return self._forge_click(logical)

        # 0b) 背包：点武器槽选槽、点道具格选道具、点待安装武器切焦点
        if self._bag_open:
            # §11.3 页签优先判定（页签在左栏，和网格不重叠）
            for index in range(len(BAG_TAB_NAMES)):
                if self._bag_tab_rect(index).collidepoint(logical):
                    self._bag_tab = index
                    self._bag_cursor = 0
                    self._bag_weapon_cursor = 0
                    return True
            for index in range(4):
                if self._bag_weapon_slot_rect(index).collidepoint(logical):
                    self._selected_slot = index
                    return True
            # 网格区内容按页签区分：不同页签共用同一块矩形，不能无条件都判一遍
            if self._bag_tab == 1:
                for index in range(self.BAG_ITEMS_PER_PAGE):
                    if self._bag_grid_rect(index).collidepoint(logical):
                        self._bag_cursor = index
                        return True
            elif self._bag_tab == 0:
                per_page = self.BAG_WEAPONS_PER_PAGE
                weapon_start = self._bag_weapon_page_start()
                visible = len(self._bag_weapons[weapon_start:weapon_start + per_page])
                for index in range(visible):
                    if self._bag_pending_rect(index).collidepoint(logical):
                        # 焦点存绝对下标，翻页后 ENTER 装的就是点中的那件
                        self._bag_weapon_cursor = weapon_start + index
                        # 拖动实际索引 = 页起点 + 页内位置
                        self._drag_weapon = weapon_start + index
                        self._drag_pos = logical
                        return True
            # 道具页的道具格焦点也是页内下标，翻页要回到页首
            # 翻页：网格区右上角两个按钮（矩形与绘制共用一份，整块都能点中）
            prev_rect, next_rect = self._bag_page_arrow_rects()
            if prev_rect.collidepoint(logical) or next_rect.collidepoint(logical):
                self._flip_bag_page(-1 if prev_rect.collidepoint(logical) else 1)
                return True
            return True

        # 1) 场景里的交互台：只在没有面板遮挡时才响应，
        #    否则商店货架格等面板区域会被商人台子抢走点击。
        # 神器图标列盖在场景上，压在它下面的台子不该被点到
        if (self._discovered_equipment
                and pygame.Rect(HUD_LAYOUT.SPECIAL_COL).collidepoint(logical)):
            return False
        for station in ([] if self._panel_covers_world() else self._stations):
            if bool(station["done"]):
                continue
            rect = station["rect"]
            assert isinstance(rect, pygame.Rect)
            if rect.inflate(14, 14).collidepoint(logical):
                self._use_station_at(station)
                return True
        # 2) 升级三选一优先（升级与奖励可能同时在队列里，先处理更紧急的升级）
        if self._upgrade_pending:
            for index in range(min(3, len(self._upgrade_options))):
                if self._upgrade_card_rect(index).collidepoint(logical):
                    self._choose_upgrade(index)
                    return True
        # 3) 奖励四选一的横排卡片（几何与绘制共用 _reward_card_rect）
        if self._reward_pending:
            for index in range(min(4, len(self._reward_options))):
                if self._reward_card_rect(index).collidepoint(logical):
                    self._take_reward(index)
                    return True
        # 4) 事件选项
        if self._event is not None and not self._event.resolved:
            for index, _option in enumerate(self._event.options):
                if pygame.Rect(30, 92 + index * 16, self.config.logical_width - 60,
                               16).collidepoint(logical):
                    self._choose_event(index)
                    return True
        # 4.5) 卖出网格：点格子即卖出
        if self._shop is not None and self._shop_sell_mode:
            entries = self._sell_entries()
            for index in range(min(40, len(entries))):
                if self._sell_grid_rect(index).collidepoint(logical):
                    self._shop_sell_cursor = index
                    kind, ref_id, _label, _refund = entries[index]
                    if kind == "weapon":
                        self._shop_sell_weapon(ref_id)
                    else:
                        self._shop_sell_item(index)
                    return True
            return True

        # 5) 商店：先判右侧按钮，再判货架格
        if self._shop is not None:
            buttons = self._shop_button_rects()
            if buttons["buy"].collidepoint(logical):
                self._shop_sell_mode = False
                return True
            if buttons["sell"].collidepoint(logical):
                self._shop_sell()
                return True
            if buttons["refresh"].collidepoint(logical):
                self._shop_refresh()
                return True
            if buttons["leave"].collidepoint(logical):
                self._close_shop()          # 点提示区也能退出，但入口统一是 ESC
                return True
            for index in range(len(self._shop.slots)):
                if self._shop_slot_rect(index).collidepoint(logical):
                    self._shop_cursor = index
                    self._shop_buy(index)
                    return True
        return False

    def _blit_to_window(self) -> None:
        """把逻辑画布按整数倍缩放到窗口并居中显示。"""
        assert self._window is not None and self._canvas is not None
        window_width, window_height = self._window.get_size()
        scale = max(1, min(window_width // self.config.logical_width,
                           window_height // self.config.logical_height))
        scaled_size = (self.config.logical_width * scale, self.config.logical_height * scale)
        scaled = pygame.transform.scale(self._canvas, scaled_size)
        self._window.fill((8, 8, 12))
        offset_x = 0
        offset_y = 0
        if self._shake_time > 0 and self._shake_strength > 0:
            # 震屏只挪窗口里的贴图，不动逻辑坐标（鼠标判定不受影响）
            wobble = int(round(self._shake_strength * (self._shake_time / 0.16)))
            if wobble:
                seed = pygame.time.get_ticks() // 32
                offset_x = (seed % 2 * 2 - 1) * wobble
                offset_y = ((seed // 2) % 2 * 2 - 1) * wobble
        self._window.blit(scaled, ((window_width - scaled_size[0]) // 2 + offset_x,
                                   (window_height - scaled_size[1]) // 2 + offset_y))
        pygame.display.flip()

    def _draw_grid(self, surface: pygame.Surface) -> None:
        """网格只作辅助：有地砖时压到几乎看不见，避免抢障碍/单位的层级。"""
        color = (36, 34, 46) if self._floor_tile is not None else (30, 29, 43)
        for x in range(0, self.config.logical_width, 16):
            pygame.draw.line(surface, color, (x, 0), (x, self.config.logical_height))
        for y in range(0, self.config.logical_height, 16):
            pygame.draw.line(surface, color, (0, y), (self.config.logical_width, y))

    def _draw_room(self, surface: pygame.Surface) -> None:
        """房间绘制：地砖铺底 → 障碍 → 出口。

        视觉层级（按上一轮反馈）：地面最暗最平 → 障碍中低对比但硬轮廓 →
        出口高饱和发光，让"能走/不能走/去哪"一眼分开。
        """
        bounds = self._room.bounds
        if self._floor_tile is not None:
            tile = self._floor_tile
            tw, th = tile.get_size()
            for y in range(bounds.top, bounds.bottom, th):
                for x in range(bounds.left, bounds.right, tw):
                    surface.blit(tile, (x, y))
        else:
            pygame.draw.rect(surface, (30, 28, 38), bounds)
        pygame.draw.rect(surface, (57, 51, 62), bounds, 2)

        for obstacle in self._room.obstacles:
            if self._obstacle_tile is not None:
                # 按障碍尺寸平铺，避免拉伸变形
                tile = self._obstacle_tile
                tw, th = tile.get_size()
                for y in range(obstacle.top, obstacle.bottom, th):
                    for x in range(obstacle.left, obstacle.right, tw):
                        surface.blit(tile, (x, y))
            else:
                pygame.draw.rect(surface, (47, 55, 70), obstacle)
                pygame.draw.rect(surface, (78, 91, 112), obstacle, 1)

        # 功能房交互台（锻造台/商人/休息台）：独立房间里的可交互物件
        # 功能房的实体台子
        self._draw_stations(surface)

        # 传送门：清场前场地不留任何痕迹；清场后从 55% 放大淡入 + 金色冲击环
        if not self._room_cleared:
            return
        portal = self._station_sprite("portal_gate")
        center = self._room.exit_rect.center
        if portal is None:
            portal = station_art.portal_gate(True, pygame.time.get_ticks())
        if self._portal_anim > 0:
            progress = 1.0 - self._portal_anim / PORTAL_OPEN_TIME
            scale = 0.55 + 0.45 * min(1.0, progress)
            size = (max(8, round(portal.get_width() * scale)),
                    max(8, round(portal.get_height() * scale)))
            scaled = pygame.transform.scale(portal, size)
            scaled.set_alpha(int(80 + 175 * min(1.0, progress * 1.4)))
            surface.blit(scaled, scaled.get_rect(center=center))
            ring_radius = round(6 + 16 * progress)
            pygame.draw.circle(surface, HUD_LAYOUT.GOLD, center, ring_radius, 1)
            return
        surface.blit(portal, portal.get_rect(center=center))
        # 常态：外圈缓慢呼吸
        pulse = (pygame.time.get_ticks() // 320) % 2
        pygame.draw.circle(surface, HUD_LAYOUT.CYAN if pulse else HUD_LAYOUT.LINE,
                           center, 20, 1)

    def _draw_special_magic_array(self, surface: pygame.Surface) -> None:
        spell_cast = next((cast for cast in self._special_casts if cast.tag == "spell"), None)
        if spell_cast is None:
            return
        center = (self._room.bounds.centerx, self._room.bounds.centery)
        age = spell_cast.age
        color = (112, 76, 194) if int(age * 8) % 2 else (157, 112, 245)
        for width, height in ((self._room.bounds.width - 20, self._room.bounds.height - 24),
                              (self._room.bounds.width - 52, self._room.bounds.height - 54),
                              (self._room.bounds.width - 104, self._room.bounds.height - 90)):
            rect = pygame.Rect(0, 0, width, height)
            rect.center = center
            pygame.draw.ellipse(surface, color, rect, 1)
        outer_rx = (self._room.bounds.width - 20) // 2
        outer_ry = (self._room.bounds.height - 24) // 2
        for index in range(12):
            point = (center[0] + round(outer_rx * pygame.math.Vector2(1, 0).rotate(index * 30).x),
                     center[1] + round(outer_ry * pygame.math.Vector2(1, 0).rotate(index * 30).y))
            pygame.draw.line(surface, color, center, point, 1)
        pygame.draw.rect(surface, (220, 187, 255), (center[0] - 3, center[1] - 3, 7, 7), 1)

    def _special_hud_lines(self) -> list[str]:
        """每件特殊装备一行，避免中文长句挤在一行溢出画布。"""
        flow_key = self._flow_key()
        lines = []
        for name, spec in self._special_specs.items():
            count = sum(material in self._special_materials for material in spec.materials)
            equipment = self._special_equipment[name]
            if equipment["assembled"]:
                if flow_key != spec.flow:
                    status = "封存"
                elif equipment["cooldown"] > 0:
                    status = f"冷却{equipment['cooldown']:.0f}s"
                else:
                    status = "待命"
            else:
                status = ("可组装" if count == 3 and flow_key == spec.flow
                          else "缺流派" if count == 3 else "材料不足")
                status = f"{count}/3 {status}"
            lines.append(f"{name} {status}")
        return lines

    def _slot_weapon_def(self, index: int) -> dict[str, object]:
        """槽位当前武器的数值档案；未装备具体武器时返回空档案（沿用灰盒默认值）。"""
        weapon_id = self._slot_weapon_ids[index]
        if weapon_id and weapon_id in self._weapon_defs:
            return self._weapon_defs[weapon_id]
        return {}

    def _equip_weapon(self, index: int, weapon_id: str) -> bool:
        """把武器装到指定槽位（统一走 _install_weapon，避免两套逻辑不一致）。"""
        if weapon_id not in self._weapon_defs or not 0 <= index < 4:
            return False
        self._install_weapon(index, weapon_id)
        return True

    def _route_hud_text(self) -> str:
        """当前房型 + 下一节点（未知则不剧透）。"""
        node = self._route.current
        done, total = self._route.battles_in_area()
        parts = [f"区{node.area} {node.name}", f"{done}/{total}战"]
        tail = self._route.index + 1
        if tail < len(self._route.nodes):
            parts.append("下:?")
        return " ".join(parts)

    # ---- HUD 绘制（坐标取自 HUD_LAYOUT，对应策划案 §14 定稿表） ----

    @staticmethod
    def _draw_focus_marker(surface: pygame.Surface, rect: pygame.Rect,
                           color: tuple[int, int, int] | None = None) -> None:
        """§11.8 焦点图形：2px 青边 + 右上角白色三角（键盘/鼠标焦点同一个画法）。"""
        accent = color or HUD_LAYOUT.CYAN
        pygame.draw.rect(surface, accent, rect, 2)
        pygame.draw.polygon(surface, (255, 255, 255),
                            [(rect.right - 8, rect.y + 2), (rect.right - 2, rect.y + 2),
                             (rect.right - 2, rect.y + 8)])

    def _draw_card(self, surface: pygame.Surface, rect: tuple[int, int, int, int]) -> None:
        """画一张信息底板：夜蓝底 + 钢蓝 1px 外框。"""
        x, y, w, h = rect
        plate = pygame.Surface((w, h), pygame.SRCALPHA)
        plate.fill((*HUD_LAYOUT.CARD, 235))
        surface.blit(plate, (x, y))
        pygame.draw.rect(surface, HUD_LAYOUT.LINE, (x, y, w, h), 1)

    def _draw_hud(self, surface: pygame.Surface) -> None:
        """战斗 HUD：严格按定稿坐标表布局，战场区不放常驻文字。"""
        self._draw_status_card(surface)
        self._draw_room_card(surface)
        self._draw_resource_card(surface)
        if self._route.current.kind in (RoomKind.MINIBOSS, RoomKind.FINAL_BOSS):
            self._draw_boss_bar(surface)
        self._draw_toast(surface)
        # 注：§11.1 线框把四武器槽画在右下，但试玩反馈明确要求撤掉那排
        # （武器在背包里安装，HUD 不再重复一遍），这里以试玩结论为准。
        self._draw_stat_line(surface)
        # 试玩反馈：四周 HUD 挡战斗画面 —— 神器列不再常驻 HUD，
        # 神器进度在背包「材料」页与图鉴里看；诅咒只留一行小图标贴左下角。
        self._draw_active_special_hud(surface)
        if self._curses and not self._panel_covers_world():
            self._draw_curse_strip(surface)
        if self._room_panel_pending and not self._camp_open:
            self._draw_room_panel(surface)
        if self._upgrade_pending:
            self._draw_upgrade_panel(surface)
        if self._map_open and not self._camp_open:
            self._draw_route_map(surface)
        if self._codex_open and not self._camp_open:
            self._draw_codex(surface)
        if self._settings_open:
            self._draw_settings(surface)
        if self._camp_open:
            self._draw_camp(surface)
        elif self._run_victory or self._run_defeat:
            self._draw_run_result(surface)
        # 面板是全屏遮罩，会把左上状态卡盖住；这里重绘一次让血条始终可见。
        if self._room_panel_pending or self._camp_open:
            self._draw_status_card(surface)
        if self._forge_open:
            self._draw_forge(surface)
        if self._bag_open:
            self._draw_bag(surface)
        if int(self._settings.get("show_fps", 0)) > 0:
            self._draw_fps_counter(surface)
        if self._dev.show_debug:
            self._draw_dev_overlay(surface)
        if self._dev.open:
            self._draw_dev_panel(surface)

    def _draw_status_card(self, surface: pygame.Surface) -> None:
        """左上状态卡：生命条 + 护盾条 + 数字 + 状态图标。"""
        self._draw_card(surface, HUD_LAYOUT.STATUS_CARD)
        bar_x, bar_y, bar_w, bar_h = HUD_LAYOUT.HP_BAR
        ratio = 0.0 if self._player.max_health <= 0 else max(
            0.0, min(1.0, self._player.health / self._player.max_health))
        pygame.draw.rect(surface, (0x24, 0x1B, 0x24), (bar_x, bar_y, bar_w, bar_h))
        low = ratio < 0.25
        if low:
            blink = (pygame.time.get_ticks() // 180) % 2
            fill = HUD_LAYOUT.HP_LOW if blink else (0xC8, 0x48, 0x30)
        else:
            fill = HUD_LAYOUT.HP_GREEN
        pygame.draw.rect(surface, fill, (bar_x, bar_y, int(bar_w * ratio), bar_h))
        if self._player.shield > 0:
            sx, sy, sw, sh = HUD_LAYOUT.SHIELD_BAR
            shield_ratio = max(0.0, min(1.0, self._player.shield / 40.0))
            pygame.draw.rect(surface, (0x1E, 0x2A, 0x3A), (sx, sy, sw, sh))
            pygame.draw.rect(surface, HUD_LAYOUT.CYAN, (sx, sy, int(sw * shield_ratio), sh))
        self._blit_text_in_box(
            surface, f"{self._player.health:.0f}/{self._player.max_health:.0f}",
            pygame.Rect(HUD_LAYOUT.STATUS_CARD[0] + 2,
                        bar_y + bar_h + 1,
                        HUD_LAYOUT.STATUS_CARD[2] - 4 - 34,
                        HUD_LAYOUT.STATUS_CARD[1] + HUD_LAYOUT.STATUS_CARD[3]
                        - (bar_y + bar_h + 1) - 1),
            color_override=HUD_LAYOUT.TEXT)
        # 状态图标：玩家当前生效的状态（护盾/无敌帧/闪避冷却中），最多 4 个
        statuses: list[tuple[int, int, int]] = []
        if self._player.shield > 0:
            statuses.append(HUD_LAYOUT.CYAN)
        if self._player.invulnerability > 0:
            statuses.append(HUD_LAYOUT.GOLD)
        if self._player.dodge_cooldown > 0:
            statuses.append(HUD_LAYOUT.DIM)
        for index, color in enumerate(statuses[:4]):
            ix = HUD_LAYOUT.STATUS_ICON[0] + index * 11
            iy = HUD_LAYOUT.STATUS_ICON[1]
            # 状态图标要有形状，不能只是一个空心方块 —— 空方框会被读成「缺字」
            chip = pygame.Rect(ix, iy, 10, 10)
            pygame.draw.rect(surface, (*color, 255), chip, 2)
            if color == HUD_LAYOUT.CYAN:            # 护盾：内部小方块
                pygame.draw.rect(surface, color, chip.inflate(-6, -6))
            elif color == HUD_LAYOUT.GOLD:          # 无敌帧：十字
                pygame.draw.line(surface, color, (chip.centerx, chip.top + 2),
                                 (chip.centerx, chip.bottom - 2), 2)
                pygame.draw.line(surface, color, (chip.left + 2, chip.centery),
                                 (chip.right - 2, chip.centery), 2)
            else:                                   # 闪避冷却：斜杠
                pygame.draw.line(surface, color, (chip.left + 2, chip.bottom - 2),
                                 (chip.right - 2, chip.top + 2), 2)

    def _draw_room_card(self, surface: pygame.Surface) -> None:
        """§11.1 右上房间卡：房间序号、计时、存活/总敌数、精英标识。"""
        self._draw_card(surface, HUD_LAYOUT.ROOM_CARD)
        x, y, w, _ = HUD_LAYOUT.ROOM_CARD
        node = self._route.current
        elite = node.kind in (RoomKind.ELITE, RoomKind.MINIBOSS, RoomKind.FINAL_BOSS)
        kind_color = HUD_LAYOUT.MAGENTA if elite else HUD_LAYOUT.DIM
        # 两行：房间号 + 房型/计时，行高对半分，文字在行内垂直居中
        row_h = (HUD_LAYOUT.ROOM_CARD[3] - 2) // 2
        self._blit_text_in_box(surface, f"区{node.area}·第{self._room_number}间",
                               pygame.Rect(x + 2, y + 1, w - 4, row_h),
                               color_override=HUD_LAYOUT.TEXT)
        self._blit_text_in_box(surface, f"{node.name} {self._room_timer_text()}",
                               pygame.Rect(x + 2, y + 1 + row_h, w - 4, row_h),
                               color_override=kind_color)
        if elite:
            pygame.draw.lines(surface, HUD_LAYOUT.MAGENTA, False,
                              [(x, y + 8), (x, y), (x + 8, y)], 2)

    def _room_timer_text(self) -> str:
        """房间计时：本房已用时（战斗房有意义，功能房显示就绪）。"""
        if self._route.current.kind not in BATTLE_KINDS:
            return "就绪"
        return f"用时 {int(self._room_elapsed)}s"

    def _draw_resource_card(self, surface: pygame.Surface) -> None:
        """§11.1 左下资源卡：金币、经验条、等级与经验数值、拾取损失提示。"""
        self._draw_card(surface, HUD_LAYOUT.EXP_CARD)
        x, y, w, h = HUD_LAYOUT.EXP_CARD
        pygame.draw.rect(surface, HUD_LAYOUT.GOLD, (x + 5, y + 5, 7, 7))
        self._blit_text(surface, f"{self._player.currency}", (x + 15, y + 2), small=True,
                        max_width=52, color_override=HUD_LAYOUT.GOLD)
        if self._room_lost_gold > 0:
            self._blit_text(surface, f"-{self._room_lost_gold}", (x + w - 30, y + 2),
                            small=True, max_width=28, color_override=HUD_LAYOUT.HP_LOW)
        self._draw_exp_bar(surface)
        threshold = self._level_threshold(self._upgrade_count)
        self._blit_text(surface, f"LV{self._upgrade_count} {self._player.experience}/{threshold}",
                        (x + 5, y + 19), small=True, max_width=w - 10,
                        color_override=HUD_LAYOUT.CYAN)

    def _draw_fps_counter(self, surface: pygame.Surface) -> None:
        """§11.7「显示 FPS」开时，在右上角房间卡下方画一行真实帧率。

        之前这一项在设置里存在但没人读它 —— 玩家反馈「有些设置点不动」。
        现在它是真的：读 `_fps_history` 里最近 30 帧的平均值。
        """
        if not self._fps_history:
            return
        average = sum(self._fps_history) / len(self._fps_history)
        x, y, w, h = HUD_LAYOUT.ROOM_CARD
        text = f"{average:.0f} FPS"
        color = (150, 226, 150) if average >= 55 else (
            (255, 210, 120) if average >= 40 else (255, 130, 120))
        # 画在房间卡正下方（居中按墨迹对齐）：房间卡右边缘贴着画布边，
        # 右对齐会有一半文字跑出画布。
        self._blit_text(surface, text, (x + w // 2, y + h + 9), center=True,
                        small=True, color_override=color)

    def _sample_fps(self, frame_dt: float) -> None:
        """记录最近 30 帧的帧率（只在「显示 FPS」开着时才有意义，但代价可忽略）。"""
        if frame_dt <= 0:
            return
        self._fps_history.append(1.0 / frame_dt)
        if len(self._fps_history) > 30:
            del self._fps_history[:-30]

    def _draw_enemy_health_bars(self, surface: pygame.Surface) -> None:
        """§11.7「敌人血条」开时，给普通敌人头顶补一条 12×2 血条。

        默认关：本作原本靠「打几下就死」和受击闪白表达血量，
        有些玩家需要明确血量才敢贴脸，所以做成可选项而不是常驻。
        """
        for enemy in self._enemies:
            if getattr(enemy, "health", 0) <= 0 or getattr(enemy, "is_boss", False):
                continue
            max_health = max(1.0, getattr(enemy, "max_health", 1.0))
            ratio = max(0.0, min(1.0, enemy.health / max_health))
            bar_w = 14 if getattr(enemy, "is_elite", False) else 12
            x = round(enemy.x) - bar_w // 2
            y = round(enemy.y) - getattr(enemy, "radius", 6) - 12
            pygame.draw.rect(surface, (24, 18, 26), (x, y, bar_w, 2))
            pygame.draw.rect(surface, (238, 128, 108) if ratio > 0.3 else (255, 76, 76),
                             (x, y, max(1, round(bar_w * ratio)), 2))

    def _draw_boss_bar(self, surface: pygame.Surface) -> None:
        """首领血条（仅首领战显示）：名字 + 血条 + 阶段刻度。"""
        boss = next((enemy for enemy in self._enemies
                     if getattr(enemy, "is_boss", False)), None)
        if boss is None:
            return
        x, y, w, h = HUD_LAYOUT.BOSS_BAR
        pygame.draw.rect(surface, (0x24, 0x18, 0x22), (x, y, w, h))
        ratio = max(0.0, min(1.0, boss.health / max(1.0, boss.max_health)))
        pygame.draw.rect(surface, HUD_LAYOUT.HP_LOW, (x, y, int(w * ratio), h))
        pygame.draw.rect(surface, HUD_LAYOUT.LINE, (x, y, w, h), 1)
        for index in range(1, 3):
            tick = x + int(w * index / 3)
            pygame.draw.line(surface, HUD_LAYOUT.TEXT, (tick, y), (tick, y + h), 1)
        # 名字 + 当前招式：都放在血条正下方（右侧 366 起是房间卡，不能压过去）
        name = BOSS_NAMES.get(getattr(boss, "boss_sprite", ""), "首领")
        ability_names = {"burst": "环形弹幕", "aimed": "三连点射",
                         "homing": "追踪弹", "slam": "地面砸击", "charge": "冲锋"}
        label = name
        if getattr(boss, "boss_state", "") == "windup" and boss.boss_ability_name:
            label = f"{name} · {ability_names.get(boss.boss_ability_name, '')}"
        self._blit_text_in_box(surface, label,
                               pygame.Rect(x, y + h + 1, w, 14),
                               color_override=HUD_LAYOUT.HP_LOW)

    def _draw_special_column(self, surface: pygame.Surface) -> None:
        """特殊装备列：三行各 14px，就绪炉金脉冲、封存灰显。"""
        x, y, w, _ = HUD_LAYOUT.SPECIAL_COL
        self._draw_card(surface, HUD_LAYOUT.SPECIAL_COL)
        pulse = (pygame.time.get_ticks() // 400) % 2 == 0
        for index, name in enumerate(list(self._special_specs)[:3]):
            row_y = y + 2 + index * 14
            state = self._special_equipment[name]
            assembled = bool(state["assembled"])
            sealed = bool(state.get("sealed", False))
            cool = float(state.get("cooldown", 0.0))
            # 未发现（从未持有过任何对应材料）之前一律显示「？？？」，
            # 也不显示材料数量——三件神器靠玩家自行探索（试玩反馈）。
            discovered = name in self._discovered_equipment
            if not discovered:
                color = (0x40, 0x4A, 0x58)
                label = "？？？"
            elif assembled and not sealed:
                color = HUD_LAYOUT.GOLD if (cool <= 0 and pulse) else HUD_LAYOUT.TEXT
                label = name if cool <= 0 else f"{name} {cool:.0f}s"
            elif sealed:
                color = HUD_LAYOUT.DIM
                label = f"{name} 封存"
            else:
                color = HUD_LAYOUT.DIM
                label = name
            # §6：16×16 主视觉；外圈按材料进度点亮，冷却中叠灰化 + 环形进度
            owned = sum(1 for material in self._special_specs[name].materials
                        if material in self._special_materials)
            if not discovered:
                owned = 0
            cooldown_ratio = 0.0
            if assembled and cool > 0:
                base = max(1.0, self._special_specs[name].base_cooldown)
                cooldown_ratio = max(0.0, min(1.0, cool / base))
            icon = special_icon(name, owned=owned,
                                dim=(not discovered) or sealed,
                                cooldown_ratio=cooldown_ratio)
            surface.blit(icon, (x + 3, row_y))
            self._blit_text(surface, label, (x + 22, row_y), small=True,
                            max_width=w - 26, color_override=color)

    def _draw_active_special_hud(self, surface: pygame.Surface) -> None:
        """左侧神器 HUD：**激活时**出现对应神器图标 + 倒计时，冷却中也显示剩余秒数。

        为什么不是常驻三行：早期试玩反馈「四周 HUD 挡战斗画面」，
        所以神器不进常驻 HUD；但玩家又需要知道「刚放的那一发还剩多久 / 下一发还要多久」，
        于是改成「只在施放中或冷却中才出现在左边」。
        位置用 HUD_LAYOUT.SPECIAL_COL（左下 140×48，正好在诅咒条上方、经验卡上方）。
        """
        entries: list[tuple[str, float, bool]] = []
        casting = {cast.name: cast for cast in self._special_casts}
        flow_key = self._flow_key()
        for name, spec in self._special_specs.items():
            # 流派不匹配（换了武器）就不该挂在这里：玩家要求「不再符合对应流派时
            # 图标要消失或更换」，否则会一直顶着上一套流派的图标。
            if flow_key is None or spec.flow != flow_key:
                continue
            state = self._special_equipment[name]
            cast = casting.get(name)
            if cast is not None:
                remaining = max(0.0, cast.duration - cast.age)
                entries.append((name, remaining, True))
                continue
            if not bool(state["assembled"]) or bool(state.get("sealed", False)):
                continue
            cooldown = float(state.get("cooldown", 0.0))
            if cooldown > 0:
                entries.append((name, cooldown, False))
        if not entries:
            return
        x, y, w, _h = HUD_LAYOUT.SPECIAL_COL
        # 玩家反馈「神器图标太大挡视野」：图标 16px → 12px，行高 16 → 14，卡片跟着收窄
        icon_size = 12
        row_height = 14
        card_w = min(w, 104)
        height = 2 + row_height * len(entries)
        pygame.draw.rect(surface, HUD_LAYOUT.CARD, (x, y, card_w, height))
        pygame.draw.rect(surface, HUD_LAYOUT.GOLD, (x, y, card_w, height), 1)
        pulse = (pygame.time.get_ticks() // 180) % 2 == 0
        for index, (name, remaining, active) in enumerate(entries):
            row_y = y + 1 + index * row_height
            icon = special_icon(name, owned=3, dim=not active,
                                cooldown_ratio=(0.0 if active else
                                                min(1.0, remaining / max(1.0, float(
                                                    self._special_specs[name].base_cooldown)))))
            surface.blit(self._scale_sprite(icon, icon_size), (x + 2, row_y))
            color = (HUD_LAYOUT.GOLD if (active and pulse) else
                     HUD_LAYOUT.GOLD if active else HUD_LAYOUT.DIM)
            label = f"{name} {remaining:4.1f}s"
            self._blit_text(surface, label, (x + icon_size + 4, row_y - 1), small=True,
                            max_width=card_w - icon_size - 8, color_override=color)

    def _draw_curse_strip(self, surface: pygame.Surface) -> None:
        """§8.2 诅咒图标条：一行 16×16 洋红框图标，最多 8 枚，其余折成 +N。"""
        x, y, w, h = HUD_LAYOUT.CURSE_STRIP
        curses = sorted(self._curses)
        pygame.draw.rect(surface, HUD_LAYOUT.CARD, (x, y, w, h))
        pygame.draw.rect(surface, HUD_LAYOUT.MAGENTA, (x, y, w, h), 1)
        shown = curses[:CURSE_STRIP_MAX_ICONS]
        for index, curse_id in enumerate(shown):
            surface.blit(curse_icon(curse_id), (x + 2 + index * 16, y + 1))
        overflow = len(curses) - len(shown)
        if overflow > 0:
            self._blit_text(surface, f"+{overflow}", (x + 2 + len(shown) * 16, y + 1),
                            small=True, max_width=16, color_override=HUD_LAYOUT.MAGENTA)

    def _weapon_slot_rect(self, index: int) -> pygame.Rect:
        """§11.1 右下 2×2 武器槽：第 index 个槽的矩形（绘制与命中共用）。"""
        x, y, _, _ = HUD_LAYOUT.WEAPON_ROW
        slot_w = HUD_LAYOUT.WEAPON_SLOT_W
        slot_h = HUD_LAYOUT.WEAPON_SLOT_H
        gap = HUD_LAYOUT.WEAPON_SLOT_GAP
        return pygame.Rect(x + (index % 2) * (slot_w + gap),
                           y + (index // 2) * (slot_h + gap), slot_w, slot_h)

    def _draw_weapon_row(self, surface: pygame.Surface) -> None:
        """§11.1 右下四个武器槽（2×2）：焦点槽 2px 炉金框，含冷却弧与索敌箭头。"""
        slot_w = HUD_LAYOUT.WEAPON_SLOT_W
        slot_h = HUD_LAYOUT.WEAPON_SLOT_H
        tag_names = {"melee": "近", "spell": "法", "ranged": "远"}
        element_names = {"none": "", "wet": "水", "fire": "火", "ice": "冰",
                         "lightning": "雷", "poison": "毒", "metal": "金", "arcane": "奥"}
        for index in range(4):
            slot = self._weapon_slot_rect(index)
            sx, y = slot.x, slot.y
            focused = index == self._selected_slot
            pygame.draw.rect(surface, HUD_LAYOUT.CARD, (sx, y, slot_w, slot_h))
            frame = HUD_LAYOUT.GOLD if focused else HUD_LAYOUT.LINE
            pygame.draw.rect(surface, frame, (sx, y, slot_w, slot_h), 2 if focused else 1)
            weapon = self._slot_weapons[index]
            label = f"{index + 1}{tag_names.get(weapon.tag, '?')}"
            label += element_names.get(weapon.element, "")
            self._blit_text(surface, label, (sx + 3, y + 2), small=True,
                            max_width=slot_w - 6,
                            color_override=HUD_LAYOUT.GOLD if focused else HUD_LAYOUT.TEXT)
            interval = max(0.01, weapon.interval)
            ready = 1.0 - max(0.0, min(1.0, weapon.cooldown / interval))
            pygame.draw.rect(surface, HUD_LAYOUT.LINE,
                             (sx + 2, y + slot_h - 4, slot_w - 4, 2))
            pygame.draw.rect(surface, HUD_LAYOUT.CYAN,
                             (sx + 2, y + slot_h - 4, int((slot_w - 4) * ready), 2))
            aim = weapon.aim_direction
            if aim.length_squared() > 0:
                cx = sx + slot_w - 6
                cy = y + slot_h // 2
                tip = (round(cx + aim.x * 4), round(cy + aim.y * 4))
                pygame.draw.line(surface, HUD_LAYOUT.GOLD, (cx, cy), tip, 1)

    def _push_toast(self, text: str, duration: float = 2.0) -> None:
        """推入一条短提示（不覆盖升级/首领预警，只替换提示条内容）。"""
        self._toast_text = text[:30]
        self._toast_timer = duration

    def _draw_toast(self, surface: pygame.Surface) -> None:
        """状态/提示条：只显示当前一条重要短提示。"""
        if not self._toast_text or self._toast_timer <= 0:
            return
        x, y, w, _ = HUD_LAYOUT.TOAST_BAR
        self._draw_card(surface, HUD_LAYOUT.TOAST_BAR)
        self._blit_text(surface, self._toast_text, (x + 4, y), small=True,
                        max_width=w - 8, color_override=HUD_LAYOUT.TEXT)

    def _draw_exp_bar(self, surface: pygame.Surface) -> None:
        """经验条：青蓝填充。"""
        x, y, w, h = HUD_LAYOUT.EXP_BAR
        threshold = self._level_threshold(self._upgrade_count)
        ratio = 0.0 if threshold <= 0 else max(
            0.0, min(1.0, self._player.experience / threshold))
        pygame.draw.rect(surface, (0x18, 0x22, 0x30), (x, y, w, h))
        pygame.draw.rect(surface, HUD_LAYOUT.CYAN, (x, y, int(w * ratio), h))
        pygame.draw.rect(surface, HUD_LAYOUT.LINE, (x, y, w, h), 1)

    def _draw_stat_line(self, surface: pygame.Surface) -> None:
        """底栏属性摘要：常驻只显示伤害 / 暴击 / 攻速。"""
        x, y, w, _ = HUD_LAYOUT.STAT_LINE
        self._blit_text(
            surface,
            f"伤害 {self._run_stats['damage']:.0%}  暴击 "
            f"{self._run_stats['crit_chance']:.0%}  攻速 "
            f"{self._run_stats['attack_speed']:.0%}",
            (x, y), small=True, max_width=w, color_override=HUD_LAYOUT.DIM)

    def _reward_card_rect(self, index: int) -> pygame.Rect:
        """§11.6 奖励窗内第 index 张卡的矩形（与绘制共用）。"""
        rwx, rwy, rww, _rwh = REWARD_WINDOW
        card_w, gap = 92, 8
        total = card_w * 4 + gap * 3
        start_x = rwx + (rww - total) // 2
        font_h = self._small_font.get_height() if self._small_font else 14
        card_h = (font_h - 4) * 6 + 26
        return pygame.Rect(start_x + index * (card_w + gap), rwy + 18, card_w, card_h)

    def _upgrade_card_rect(self, index: int) -> pygame.Rect:
        """§11.6 升级窗：左侧固定治疗卡宽 96，右侧两张属性卡各 112。"""
        x, y, _w, _h = UPGRADE_WINDOW
        if index == 0:
            return pygame.Rect(x + 8, y + 30, 96, 118)
        first_attr = x + 8 + 96 + 8
        return pygame.Rect(first_attr + (index - 1) * 120, y + 30, 112, 118)

    def _draw_upgrade_panel(self, surface: pygame.Surface) -> None:
        """等级提升：三张图形卡片（图标 + 名称 + 数值增量），可鼠标点击。"""
        overlay = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        overlay.fill((*HUD_LAYOUT.PANEL, 235))
        surface.blit(overlay, (0, 0))
        wx, wy, ww, wh = UPGRADE_WINDOW
        pygame.draw.rect(surface, HUD_LAYOUT.CARD, (wx, wy, ww, wh))
        pygame.draw.rect(surface, HUD_LAYOUT.LINE, (wx, wy, ww, wh), 1)
        pygame.draw.rect(surface, HUD_LAYOUT.PANEL, (wx + 1, wy + 1, ww - 2, 14))
        self._blit_text(surface, "等级提升", (wx + ww // 2, wy + 1), center=True,
                        max_width=ww - 20, color_override=HUD_LAYOUT.GOLD)
        self._blit_text(surface, "点卡片或按 1 / 2 / 3 选择", (wx + ww // 2, wy + wh - 16),
                        center=True, small=True, max_width=ww - 20,
                        color_override=HUD_LAYOUT.DIM)

        # 属性 → 卡片配色与图标符号
        stat_colors = {
            "damage": HUD_LAYOUT.HP_LOW, "attack_speed": HUD_LAYOUT.CYAN,
            "move_speed": HUD_LAYOUT.HP_GREEN, "max_health": HUD_LAYOUT.HP_GREEN,
            "crit_chance": HUD_LAYOUT.GOLD, "crit_damage": HUD_LAYOUT.GOLD,
            "dodge_cooldown": HUD_LAYOUT.CYAN, "pickup_range": HUD_LAYOUT.CYAN,
            "knockback": HUD_LAYOUT.MAGENTA, "element_power": HUD_LAYOUT.MAGENTA,
            "luck": HUD_LAYOUT.GOLD, "heal": HUD_LAYOUT.HP_GREEN,
        }
        for index in range(min(3, len(self._upgrade_options))):
            label, stat = self._upgrade_options[index]
            rect = self._upgrade_card_rect(index)
            accent = stat_colors.get(stat, HUD_LAYOUT.CYAN)
            pygame.draw.rect(surface, HUD_LAYOUT.CARD, rect)
            pygame.draw.rect(surface, accent, rect, 2)
            self._draw_focus_marker(surface, rect, accent)
            # 序号角标
            self._blit_text_in_box(surface, str(index + 1),
                                   pygame.Rect(rect.x + 2, rect.y + 2, 14, 14),
                                   color_override=accent)
            # 图形：属性专属图标（stat_*.png），缺图时才退回色块徽记
            badge = pygame.Rect(rect.centerx - 13, rect.y + 14, 26, 26)
            plate = badge.inflate(4, 4)
            pygame.draw.rect(surface, HUD_LAYOUT.PANEL, plate)
            pygame.draw.rect(surface, accent, plate, 1)
            icon = self._station_sprite(f"stat_{stat}")
            if icon is not None:
                surface.blit(self._scale_sprite(icon, 26), badge.topleft)
            else:
                pygame.draw.rect(surface, accent, badge, 2)
                pygame.draw.rect(surface, accent, badge.inflate(-10, -10))
            # 名称 + 增量 + 当前进度条（治疗卡没有成长上限，只显示现状）
            if stat == "heal":
                title = "治疗"
                detail = "回复 18"
                extra = "满血时转护盾"
            else:
                title = label
                detail = f"+{self._upgrade_increment_text(stat)}"
                extra = self._stat_current_text(stat)
            self._blit_text(surface, title, (rect.x + 4, rect.y + 46), small=True,
                            max_width=rect.width - 8, color_override=HUD_LAYOUT.TEXT)
            self._blit_text(surface, detail, (rect.x + 4, rect.y + 60), small=True,
                            max_width=rect.width - 8, color_override=accent)
            self._blit_text(surface, extra, (rect.x + 4, rect.y + 76), small=True,
                            max_width=rect.width - 8, color_override=HUD_LAYOUT.DIM)
            # 底部进度条：属性卡=已叠满的比例，治疗卡=当前生命比例
            bar = pygame.Rect(rect.x + 6, rect.y + 94, rect.width - 12, 5)
            pygame.draw.rect(surface, HUD_LAYOUT.LINE, bar, 1)
            if stat == "heal":
                ratio = (0.0 if self._player.max_health <= 0 else
                         self._player.health / self._player.max_health)
                filled = int((bar.width - 2) * max(0.0, min(1.0, ratio)))
                if filled > 0:
                    pygame.draw.rect(surface, accent,
                                     (bar.x + 1, bar.y + 1, filled, bar.height - 2))
            else:
                limit = self._upgrade_limit(stat)
                if limit > 0:
                    filled = int((bar.width - 2) * min(1.0, abs(self._run_stats[stat]) / limit))
                    if filled > 0:
                        pygame.draw.rect(surface, accent,
                                         (bar.x + 1, bar.y + 1, filled, bar.height - 2))

    def _draw_pause_panel(self, surface: pygame.Surface) -> None:
        """图形化暂停面板：四把武器卡 + 属性条 + 真实按键提示。"""
        width, height = surface.get_size()
        self._blit_text(surface, "已暂停", (width // 2, 10), center=True,
                        max_width=width - 40, color_override=HUD_LAYOUT.GOLD)
        self._blit_text(surface, "F1 / ESC 继续   Q 退出", (width // 2, 24),
                        center=True, small=True, max_width=width - 40,
                        color_override=HUD_LAYOUT.CYAN)

        # ---- 四把武器卡（带图标） ----
        tag_names = {"melee": "近战", "spell": "法术", "ranged": "远程"}
        card_w, gap = 112, 6
        total = card_w * 4 + gap * 3
        start_x = (width - total) // 2
        for index in range(4):
            rect = pygame.Rect(start_x + index * (card_w + gap), 42, card_w, 46)
            pygame.draw.rect(surface, HUD_LAYOUT.CARD, rect)
            pygame.draw.rect(surface, HUD_LAYOUT.LINE, rect, 1)
            weapon_id = self._slot_weapon_ids[index]
            if weapon_id and weapon_id in self._weapon_defs:
                profile = self._weapon_defs[weapon_id]
                icon = self._weapon_icon(weapon_id)
                if icon is not None:
                    surface.blit(self._scale_sprite(icon, 20), (rect.x + 4, rect.y + 4))
                self._blit_text(surface, str(profile.get("name", weapon_id)),
                                (rect.x + 26, rect.y + 5), small=True,
                                max_width=card_w - 30, color_override=HUD_LAYOUT.TEXT)
                self._blit_text(surface, f"{tag_names.get(str(profile.get('tag')), '?')}"
                                         f" Lv{self._forged_levels[index]}",
                                (rect.x + 26, rect.y + 18), small=True,
                                max_width=card_w - 30, color_override=HUD_LAYOUT.CYAN)
                self._blit_text(surface, f"伤害×{float(profile.get('damage_scale', 1.0)):.2f}",
                                (rect.x + 26, rect.y + 31), small=True,
                                max_width=card_w - 30, color_override=HUD_LAYOUT.DIM)
            else:
                self._blit_text(surface, "空槽", (rect.x + 4, rect.y + 16), small=True,
                                max_width=card_w - 8, color_override=HUD_LAYOUT.DIM)

        # ---- 属性条 ----
        stats = [
            ("伤害", self._run_stats["damage"], 1.0, HUD_LAYOUT.HP_LOW),
            ("攻速", self._run_stats["attack_speed"], 1.0, HUD_LAYOUT.CYAN),
            ("暴击", self._run_stats["crit_chance"], 1.0, HUD_LAYOUT.GOLD),
            ("爆伤", self._run_stats["crit_damage"], 2.0, HUD_LAYOUT.GOLD),
            ("移速", self._run_stats["move_speed"], 1.0, HUD_LAYOUT.HP_GREEN),
            ("幸运", self._run_stats["luck"], 1.0, HUD_LAYOUT.MAGENTA),
        ]
        bar_x, bar_w = 96, 150
        for index, (label, value, full, color) in enumerate(stats):
            row_y = 96 + index * 13
            self._blit_text(surface, label, (18, row_y), small=True, max_width=40,
                            color_override=HUD_LAYOUT.DIM)
            pygame.draw.rect(surface, HUD_LAYOUT.LINE, (bar_x - 20, row_y + 2, bar_w, 7), 1)
            filled = int(bar_w * max(0.0, min(1.0, value / full)))
            if filled > 0:
                pygame.draw.rect(surface, color, (bar_x - 20, row_y + 2, filled, 7))
            self._blit_text(surface, f"{value:.0%}", (bar_x - 20 + bar_w + 4, row_y),
                            small=True, max_width=40, color_override=HUD_LAYOUT.TEXT)

        # ---- 背包概览 ----
        self._blit_text(surface, f"道具 {len(self._items)}   材料 "
                                 f"{len(self._special_materials)}   金币 "
                                 f"{self._player.currency}",
                        (18, 178), small=True, max_width=width - 40,
                        color_override=HUD_LAYOUT.CYAN)
        # ---- 真实按键（已去掉不存在的键） ----
        self._blit_text(surface, "WASD 移动   SPACE 闪避   E 交互", (18, 192), small=True,
                        max_width=width - 40, color_override=HUD_LAYOUT.DIM)
        self._blit_text(surface, "I 背包   C 图鉴   F4 统计   TAB 选槽",
                        (18, 204), small=True, max_width=width - 40,
                        color_override=HUD_LAYOUT.DIM)

    def _detail_lines(self) -> list[tuple[str, int, int, bool]]:
        """暂停面板里的详细信息：属性、道具、操作说明。"""
        lines: list[tuple[str, int, int, bool]] = [
            ("伤害" + f"{self._run_stats['damage']:.0%}", 20, 30, True),
            ("攻速" + f"{self._run_stats['attack_speed']:.0%}", 90, 30, True),
            ("暴击" + f"{self._run_stats['crit_chance']:.0%}", 160, 30, True),
            ("爆伤" + f"{self._run_stats['crit_damage']:.0%}", 230, 30, True),
            ("幸运" + f"{self._run_stats['luck']:.0%}", 300, 30, True),
            (self._inventory_text(), 20, 44, True),
        ]
        for index, name in enumerate(self._special_hud_lines()):
            lines.append((name, 20, 58 + index * 12, True))
        lines.append(("WASD移动 SPACE闪避 E出口", 20, 108, True))
        lines.append(("TAB选槽 F2换类 F3元素 F4统计", 20, 120, True))
        lines.append(("M路线图 C图鉴 P营地", 20, 132, True))
        return lines

    def _inventory_text(self) -> str:
        items = " ".join(f"{self._item_defs[item_id]['name']}x{count}"
                         for item_id, count in self._items.items() if item_id in self._item_defs)
        return f"道具 {items or '无'}"

    def _cycle_tracking(self, step: int) -> None:
        """切换「特殊装备追踪」：只挪材料类别权重，总掉率不变。"""
        names = [""] + list(self._special_specs)
        index = names.index(self._tracked_set) if self._tracked_set in names else 0
        self._tracked_set = names[(index + step) % len(names)]

    def _draw_title(self, surface: pygame.Surface) -> None:
        """§11.2 开始界面：标题标志 + 五项竖排菜单 + 主角立绘位 + 环轨背景。"""
        width, height = surface.get_size()
        surface.fill((12, 11, 18))
        # 背景：地砖 + 炉心环轨（低速呼吸，不闪烁）
        if self._floor_tile is not None:
            tile = self._floor_tile
            tw, th = tile.get_size()
            for y in range(0, height, th):
                for x in range(0, width, tw):
                    surface.blit(tile, (x, y))
        shade = pygame.Surface((width, height), pygame.SRCALPHA)
        shade.fill((8, 7, 12, 208))
        surface.blit(shade, (0, 0))
        tick = pygame.time.get_ticks()
        for radius, color in ((104, (46, 40, 58)), (82, (58, 50, 74)), (60, (72, 62, 92))):
            pygame.draw.circle(surface, color, TITLE_PORTRAIT_CENTER,
                               radius + (tick // 900) % 2, 1)

        # 标题标志（§11.2 (24,18) 210×52）
        lx, ly, lw, lh = TITLE_LOGO
        self._blit_text(surface, "裂 界 炉 心", (lx + lw // 2, ly + 4), center=True,
                        max_width=lw)
        self._blit_text(surface, "RIFTCORE · 开发原型", (lx + lw // 2, ly + 30),
                        center=True, small=True, max_width=lw,
                        color_override=HUD_LAYOUT.DIM)

        # 五项竖排菜单（§11.2：高 18、间隔 4）
        has_save = self._save_store.load() is not None
        for index, action in enumerate(TITLE_MENU):
            rect = self._title_rect(index)
            selected = index == self._title_selection
            disabled = action == "continue" and not has_save
            label = TITLE_MENU_LABELS[action]
            if disabled:
                label += "（无存档）"
            if selected and not disabled:
                pygame.draw.rect(surface, HUD_LAYOUT.CARD, rect)
                pygame.draw.rect(surface, HUD_LAYOUT.CYAN, rect, 2)
                pygame.draw.lines(surface, HUD_LAYOUT.CYAN, False,
                                  [(rect.right - 5, rect.y + 3), (rect.right - 2, rect.y + 9),
                                   (rect.right - 5, rect.bottom - 3)], 1)
            color = (HUD_LAYOUT.CYAN if selected and not disabled
                     else HUD_LAYOUT.DIM if disabled else HUD_LAYOUT.TEXT)
            self._blit_text(surface, label, (rect.x + 6, rect.y + 1), small=True,
                            max_width=rect.width - 14, color_override=color)

        # 主角立绘位（§11.2 (300,58) 120×120）：用玩家贴图占位，非人型
        px, py, pw, ph = TITLE_PORTRAIT
        pygame.draw.rect(surface, HUD_LAYOUT.CARD, (px, py, pw, ph))
        pygame.draw.rect(surface, HUD_LAYOUT.LINE, (px, py, pw, ph), 1)
        idle_frames = self._player_frames.get("idle") or []
        portrait = idle_frames[0] if idle_frames else None
        center = TITLE_PORTRAIT_CENTER
        if portrait is not None:
            big = pygame.transform.scale(portrait, (96, 96))
            surface.blit(big, big.get_rect(center=center))
        else:
            pygame.draw.rect(surface, HUD_LAYOUT.CYAN,
                             pygame.Rect(center[0] - 24, center[1] - 24, 48, 48), 1)

        # 底部：操作提示（按键文字由映射生成，不烘焙进背景）
        hints = ("WASD 移动   Space 闪避   E 交互   I 背包   Esc 暂停",
                 "↑↓ 选择   Enter 确认")
        for index, line in enumerate(hints):
            self._blit_text(surface, line, (lx, height - 34 + index * 14), small=True,
                            max_width=width - lx - 12, color_override=HUD_LAYOUT.DIM)

    def _settings_tab_rect(self, index: int) -> pygame.Rect:
        """页签矩形：绘制与鼠标命中共用，避免两边各写一套导致点不中。"""
        x, y, w, _h = SETTINGS_WINDOW
        tab_w = ((w - SETTINGS_PAD * 2 - 4 * (len(SETTINGS_TABS) - 1))
                 // len(SETTINGS_TABS))
        return pygame.Rect(x + SETTINGS_PAD + index * (tab_w + 4),
                           y + SETTINGS_TABS_TOP, tab_w, SETTINGS_TABS_HEIGHT)

    def _settings_row_rect(self, index: int) -> pygame.Rect:
        """设置条目行：左右留 SETTINGS_PAD 的内边距，保证整行都在面板框内。"""
        x, y, w, _h = SETTINGS_WINDOW
        return pygame.Rect(x + SETTINGS_PAD,
                           y + SETTINGS_ROWS_TOP + index * SETTINGS_ROW_PITCH,
                           w - SETTINGS_PAD * 2, SETTINGS_ROW_HEIGHT)

    def _settings_key_rect(self, index: int) -> pygame.Rect:
        """条目右侧的取值框 / 按键框（与条目行同一垂直位置）。"""
        x, y, w, _h = SETTINGS_WINDOW
        return pygame.Rect(x + w - SETTINGS_PAD - SETTINGS_VALUE_WIDTH,
                           y + SETTINGS_ROWS_TOP + index * SETTINGS_ROW_PITCH,
                           SETTINGS_VALUE_WIDTH, SETTINGS_ROW_HEIGHT)

    def _settings_action_rect(self, index: int) -> pygame.Rect:
        """「操作」页键位表：两列各 6 条（12 条单列会顶出面板）。"""
        x, y, w, _h = SETTINGS_WINDOW
        column, row = divmod(index, SETTINGS_TWO_COLUMN)
        column_width = (w - SETTINGS_PAD * 2 - 8) // 2
        return pygame.Rect(x + SETTINGS_PAD + column * (column_width + 8),
                           y + SETTINGS_ROWS_TOP + row * SETTINGS_ROW_PITCH,
                           column_width, SETTINGS_ROW_HEIGHT)

    def _settings_action_key_rect(self, index: int) -> pygame.Rect:
        """「操作」页每条动作右侧的按键框。"""
        row = self._settings_action_rect(index)
        width = 58
        return pygame.Rect(row.right - width, row.y, width, row.height)

    def _settings_rows_bottom(self, count: int) -> int:
        """第 count 行条目的底边（用来验证「全都装得进面板」）。"""
        if count <= 0:
            return SETTINGS_WINDOW[1] + SETTINGS_ROWS_TOP
        return self._settings_row_rect(count - 1).bottom

    def _settings_label_text(self, key: str) -> str:
        """条目名：标签里去掉最后一段取值（"显示 FPS 关" → "显示 FPS"）。

        以前用 split(" ")[0]，把「显示 FPS」截成了「显示」，玩家看不出这项是什么。
        """
        for items in SETTINGS_ITEMS.values():
            for item_key, labels in items:
                if item_key == key and labels:
                    return labels[0].rsplit(" ", 1)[0] or labels[0]
        return key

    @staticmethod
    def _settings_arrow_points(row: pygame.Rect, value_rect: pygame.Rect
                               ) -> list[tuple[int, int]]:
        """条目右侧「›」提示箭头的三个点，**必须整块落在条目框内**。

        之前是 `row.centery - 9` 起步，行高 17 时最上面那个点落在 y-1 ——
        箭头戳到方块外面（玩家反馈「选项中的 > 在方块外」）。
        高度取 8px、垂直居中，上下各留 4px 余量。
        """
        mid = row.centery
        tip_x = value_rect.x - 7
        points = [(tip_x - 2, mid - 4), (tip_x + 2, mid), (tip_x - 2, mid + 4)]
        # 兜底：以后若把取值框挪到贴边，也保证三个点都被收在行内（不外溢一个像素）
        return [(max(row.x + 1, min(row.right - 2, x)),
                 max(row.y + 1, min(row.bottom - 2, y))) for x, y in points]

    def _settings_value_text(self, key: str) -> str:
        for items in SETTINGS_ITEMS.values():
            for item_key, labels in items:
                if item_key == key:
                    value = int(self._settings.get(key, 0))
                    return labels[max(0, min(len(labels) - 1, value))]
        return "?"

    def _settings_adjust(self, key: str, delta: int) -> None:
        """调整一项设置：数值型按选项数量循环。"""
        for items in SETTINGS_ITEMS.values():
            for item_key, labels in items:
                if item_key == key:
                    value = int(self._settings.get(item_key, 0)) + delta
                    self._settings[item_key] = value % len(labels)
                    if item_key == "scale":
                        self._apply_window_scale()
                    elif item_key == "volume":
                        self._apply_audio_settings()
                    return

    VOLUME_LEVELS = (0.0, 0.35, 0.7, 1.0)

    def _apply_audio_settings(self) -> None:
        """把「音量」设置映射到音效模块（0 档 = 静音）。"""
        level = max(0, min(len(self.VOLUME_LEVELS) - 1,
                           int(self._settings.get("volume", 2))))
        audio.set_enabled(level > 0)
        audio.set_volume(self.VOLUME_LEVELS[level])

    def _apply_window_scale(self) -> None:
        """画面缩放：重建窗口并按新倍率显示（不改逻辑分辨率）。"""
        if self._window is None:
            return
        scale = int(self._settings.get("scale", 1)) + 1
        self._window_scale = scale
        try:
            self._window = pygame.display.set_mode(
                (self.config.logical_width * scale, self.config.logical_height * scale),
                pygame.RESIZABLE)
            pygame.display.set_caption(self.config.title)
        except pygame.error:
            # 没有显示设备（测试环境）时保持原样，不崩
            self._window_scale = max(1, scale)

    def _draw_settings(self, surface: pygame.Surface) -> None:
        """§11.7 设置界面：四页签 + 条目行 + 键位表。"""
        width, _height = surface.get_size()
        surface.fill(HUD_LAYOUT.PANEL)
        wx, wy, ww, wh = SETTINGS_WINDOW
        pygame.draw.rect(surface, HUD_LAYOUT.CARD, (wx, wy, ww, wh))
        pygame.draw.rect(surface, HUD_LAYOUT.LINE, (wx, wy, ww, wh), 1)
        # 标题条：高度按 16px 大字的墨迹给足，标题用「按墨迹居中」画在条内，
        # 否则标题会顶出面板上边框（玩家反馈「设置不在方框内」就是这个）。
        title_rect = pygame.Rect(wx + 1, wy + 1, ww - 2, SETTINGS_TITLE_HEIGHT)
        pygame.draw.rect(surface, HUD_LAYOUT.PANEL, title_rect)
        self._blit_text_in_box(surface, "设置", title_rect, small=False,
                               color_override=HUD_LAYOUT.GOLD)

        # 页签
        for index, label in enumerate(SETTINGS_TABS):
            rect = self._settings_tab_rect(index)
            focused = index == self._settings_tab
            pygame.draw.rect(surface, HUD_LAYOUT.PANEL, rect)
            pygame.draw.rect(surface, HUD_LAYOUT.CYAN if focused else HUD_LAYOUT.LINE,
                             rect, 2 if focused else 1)
            self._blit_text_in_box(surface, label, rect,
                                   color_override=HUD_LAYOUT.CYAN if focused else HUD_LAYOUT.TEXT)

        tab_name = SETTINGS_TABS[self._settings_tab]
        items = SETTINGS_ITEMS[tab_name]
        if tab_name == "操作":
            # 键位表（只读）：条目最多（12 条），行距压到 SETTINGS_ROW_PITCH 才全部装得下
            for index, (action, keys) in enumerate(ACTION_KEYS):
                row = self._settings_action_rect(index)
                pygame.draw.rect(surface, HUD_LAYOUT.PANEL, row)
                pygame.draw.rect(surface, HUD_LAYOUT.LINE, row, 1)
                key_rect = self._settings_action_key_rect(index)
                self._blit_text_in_row(
                    surface, action,
                    pygame.Rect(row.x + 3, row.y, key_rect.x - row.x - 10, row.height),
                    color_override=HUD_LAYOUT.TEXT)
                pygame.draw.rect(surface, HUD_LAYOUT.PANEL, key_rect)
                pygame.draw.rect(surface, HUD_LAYOUT.LINE, key_rect, 1)
                self._blit_text_in_box(surface, keys, key_rect,
                                       color_override=HUD_LAYOUT.CYAN)
        else:
            for index, (key, labels) in enumerate(items):
                row = self._settings_row_rect(index)
                focused = index == self._settings_cursor % max(1, len(items))
                pygame.draw.rect(surface, HUD_LAYOUT.PANEL, row)
                pygame.draw.rect(surface, HUD_LAYOUT.CYAN if focused else HUD_LAYOUT.LINE,
                                 row, 2 if focused else 1)
                value_rect = self._settings_key_rect(index)
                self._blit_text_in_row(
                    surface, self._settings_label_text(key),
                    pygame.Rect(row.x + 3, row.y, row.width - SETTINGS_VALUE_WIDTH - 16,
                                row.height),
                    color_override=HUD_LAYOUT.TEXT)
                self._blit_text_in_box(
                    surface, self._settings_value_text(key).rsplit(" ", 1)[-1],
                    value_rect, color_override=HUD_LAYOUT.CYAN)
                # 右侧「›」提示箭头：整块在条目框内（点位由 _settings_arrow_points 统一算）
                pygame.draw.lines(surface, HUD_LAYOUT.DIM, False,
                                  self._settings_arrow_points(row, value_rect), 1)
            if tab_name == "音频":
                # 诚实提示：音量只作用于音效，本作没有背景音乐
                note_y = self._settings_rows_bottom(len(items)) + 6
                self._blit_text(surface, "音量只影响音效（本作没有背景音乐）",
                                (wx + SETTINGS_PAD, note_y), small=True,
                                max_width=ww - SETTINGS_PAD * 2,
                                color_override=HUD_LAYOUT.DIM)

        # 底栏
        self._blit_text(surface, "设置立即生效并写入存档",
                        (wx + ww // 2, wy + wh - 32), center=True, small=True,
                        max_width=ww - SETTINGS_PAD * 2, color_override=HUD_LAYOUT.DIM)
        self._blit_text(surface, "上下选条目  左右改值  Enter 切换页签  Esc 关闭",
                        (wx + ww // 2, wy + wh - 18), center=True, small=True,
                        max_width=ww - SETTINGS_PAD * 2, color_override=HUD_LAYOUT.DIM)

    def _draw_codex(self, surface: pygame.Surface) -> None:
        """图鉴：三页（材料/道具/敌人），上下翻页、左右切追踪。"""
        overlay = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        # 叠在开始界面上时要完全不透明，否则标题页的按钮和按键提示会透出来
        overlay.fill((5, 6, 11, 255 if self._title_open else 250))
        surface.blit(overlay, (0, 0))
        width = self.config.logical_width
        titles = ("材料与追踪", "道具图鉴", "敌人图鉴")
        self._blit_text(surface, f"图鉴 · {titles[self._codex_page % len(titles)]}",
                        (width // 2, 8), center=True, max_width=width - 20)
        if self._codex_page == 0:
            self._draw_codex_materials(surface, width)
        elif self._codex_page == 1:
            self._draw_codex_items(surface, width)
        else:
            self._draw_codex_enemies(surface, width)
        self._blit_text(surface, "上下翻页  C 关闭", (width // 2, 262), center=True, small=True)

    def _draw_codex_materials(self, surface: pygame.Surface, width: int) -> None:
        """材料与神器页：三张神器卡片（图标 + 三格材料进度圆点）。"""
        card_w, gap = 148, 6
        total = card_w * 3 + gap * 2
        start_x = (width - total) // 2
        for index, (name, spec) in enumerate(self._special_specs.items()):
            rect = pygame.Rect(start_x + index * (card_w + gap), 26, card_w, 96)
            pygame.draw.rect(surface, HUD_LAYOUT.CARD, rect)
            discovered = name in self._discovered_equipment
            assembled = bool(self._special_equipment[name]["assembled"])
            accent = HUD_LAYOUT.GOLD if assembled else HUD_LAYOUT.LINE
            pygame.draw.rect(surface, accent, rect, 2 if assembled else 1)
            # §6 神器主视觉：16×16 图标放进徽记框，未发现则整枚压暗
            badge = pygame.Rect(rect.x + 6, rect.y + 6, 22, 22)
            pygame.draw.rect(surface, accent, badge, 1)
            owned = sum(1 for material in spec.materials if material in self._special_materials)
            icon = special_icon(name, owned=owned if discovered else 0,
                                dim=not discovered)
            surface.blit(icon, (badge.x + 3, badge.y + 3))
            title = name if discovered else "？？？"
            self._blit_text(surface, title, (rect.x + 32, rect.y + 8), small=True,
                            max_width=card_w - 38,
                            color_override=(HUD_LAYOUT.GOLD if assembled
                                            else HUD_LAYOUT.TEXT if discovered
                                            else (0x40, 0x4A, 0x58)))
            state = "已组装" if assembled else (
                f"{sum(1 for m in spec.materials if m in self._special_materials)}/3"
                if discovered else "")
            if state:
                self._blit_text(surface, state, (rect.x + 32, rect.y + 20), small=True,
                                max_width=card_w - 38, color_override=HUD_LAYOUT.CYAN)
            # 三格材料进度：圆点表示拥有状态，未发现则全暗
            for slot, material in enumerate(spec.materials[:3]):
                # §6：三格材料直接画成 16×16 洋红菱晶（未拥有则压暗）
                cell_x = rect.x + 8 + slot * 46
                cell_y = rect.y + 34
                owned = material in self._special_materials
                icon = material_icon(material, dim=(not owned) or not discovered)
                surface.blit(icon, (cell_x, cell_y))
                # 图标下不再写材料名：46px 放不下 4 个汉字会被截成「裂钢剑…」，
                # 名字在页面下方的「持有材料」一行里已经完整列出。
                if owned:
                    pygame.draw.circle(surface, HUD_LAYOUT.CYAN,
                                       (cell_x + 8, cell_y + 18), 2)
        # 材料来源统计（图形：一行小字，不再堆行）
        if self._material_sources:
            text = "  ".join(f"{origin} x{sum(entries.values())}"
                             for origin, entries in self._material_sources.items())
            self._blit_text(surface, f"来源 {text}", (14, 132), small=True,
                            max_width=width - 28, color_override=HUD_LAYOUT.DIM)
        else:
            self._blit_text(surface, "集齐三件材料可组装对应神器", (14, 132), small=True,
                            max_width=width - 28, color_override=HUD_LAYOUT.DIM)
        # 已持有材料清单
        if self._special_materials:
            owned = "  ".join(self._special_material_names.get(m, m)
                              for m in sorted(self._special_materials))
            self._blit_text(surface, f"持有材料 {owned}", (14, 146), small=True,
                            max_width=width - 28, color_override=HUD_LAYOUT.CYAN)

    def _draw_codex_items(self, surface: pygame.Surface, width: int) -> None:
        rarity_names = {"common": "普通", "uncommon": "罕见", "rare": "稀有",
                        "epic": "史诗", "legendary": "传说"}
        seen = [item_id for item_id in self._item_defs if item_id in self._items]
        self._blit_text(surface, f"已见 {len(seen)}/{len(self._item_defs)}"
                                 f"（未见条目只显示剪影）", (14, 22), small=True,
                        max_width=width - 28)
        for row, item_id in enumerate(sorted(self._item_defs)[:18]):
            definition = self._item_defs[item_id]
            if item_id in self._items:
                name = str(definition.get("name", item_id))
                color = (226, 220, 200)
            else:
                name = "？？？"
                color = (110, 106, 116)
            rarity = rarity_names.get(str(definition.get("rarity")), "?")
            if item_id in self._items:
                icon = self._item_icon(item_id)
                if icon is not None:
                    surface.blit(icon, (12, 31 + row * 12))
            self._blit_text(surface, f"{name}  [{rarity}]", (30, 34 + row * 12), small=True,
                            max_width=width - 44, color_override=color)

    def _draw_codex_enemies(self, surface: pygame.Surface, width: int) -> None:
        self._blit_text(surface, f"已见 {len(self._seen_enemy_kinds)}/{len(ENEMY_KIND_NAMES)}",
                        (14, 22), small=True, max_width=width - 28)
        row = 0
        for kind, name in ENEMY_KIND_NAMES.items():
            if row >= 13:
                break
            known = kind in self._seen_enemy_kinds
            self._blit_text(surface, name if known else "？？？", (14, 34 + row * 12),
                            small=True, max_width=width - 28,
                            color_override=(226, 220, 200) if known else (110, 106, 116))
            row += 1
        affix_line = "  ".join(f"{name}({note})" for name, note in ENEMY_AFFIXES.values())
        self._blit_text(surface, f"词缀：{affix_line}", (14, 206), small=True,
                        max_width=width - 28)

    def _draw_route_map(self, surface: pygame.Surface) -> None:
        """路线图：已走过的节点、当前节点与未知节点（进入才揭示）。"""
        overlay = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        overlay.fill((5, 6, 11, 246))
        surface.blit(overlay, (0, 0))
        width = self.config.logical_width
        self._blit_text(surface, "路线 · 按 M 关闭", (width // 2, 10), center=True,
                        max_width=width - 20)
        # 只显示当前区域附近，避免长路线溢出。
        current = self._route.index
        start = max(0, current - 6)
        shown = self._route.nodes[start:start + 12]
        for offset, node in enumerate(shown):
            index = start + offset
            if index > current:
                label = "？？？"
                color = (110, 106, 116)
            else:
                label = node.name
                color = (236, 226, 190) if index == current else (
                    (150, 176, 150) if node.cleared else (200, 196, 186))
            mark = "▶" if index == current else ("✓" if node.cleared else "·")
            self._blit_text(surface, f"{mark} 区{node.area} {label}", (16, 28 + offset * 12),
                            small=True, max_width=width - 32, color_override=color)
        done, total = self._route.battles_in_area()
        self._blit_text(surface, f"本区战斗 {done}/{total}   累计房间 {self._room_number}",
                        (16, 186), small=True, max_width=width - 32)
        self._blit_text(surface, "已走过的节点会显示类型；未进入的保持未知",
                        (16, 200), small=True, max_width=width - 32)

    def _draw_camp(self, surface: pygame.Surface) -> None:
        """局外营地：永久属性分配（上下选、左右加减、R 免费重置）。"""
        overlay = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        overlay.fill((6, 7, 12, 252))
        surface.blit(overlay, (0, 0))
        width = self.config.logical_width
        earned = min(self._profile.earned_points, PERMANENT_POINT_POOL)
        self._blit_text(surface, "营地 · 永久点数分配", (width // 2, 16), center=True,
                        max_width=width - 20)
        self._blit_text(surface, f"点数 {self._profile.spent_points}/{earned}"
                                 f"   可用 {self._profile.available_points}"
                                 f"   累计战斗 {self._profile.total_battles}",
                        (12, 30), small=True, max_width=width - 24)
        keys = list(META_STATS)
        for index, key in enumerate(keys):
            stat = META_STATS[key]
            points = self._profile.allocation.get(key, 0)
            selected = index == self._camp_cursor % len(keys)
            prefix = ">" if selected else " "
            line = f"{prefix}{stat.name} {points}/{stat.cap}  {stat.note}"
            color = (255, 238, 190) if selected else (208, 203, 194)
            self._blit_text(surface, line, (12, 44 + index * 12), small=True,
                            max_width=width - 24, color_override=color)
        self._blit_text(surface, self._camp_message, (12, 172), small=True,
                        max_width=width - 24)
        self._blit_text(surface, "上下选择  左右加减  R 重置  P 关闭",
                        (width // 2, 186), center=True, small=True)

    # ---- §11 图形化「本关结算」面板 ----
    LOOT_WINDOW = (34, 26, 412, 218)
    LOOT_CELL = (56, 52)
    LOOT_COLS = 4
    LOOT_PER_PAGE = 12

    def _loot_entries(self) -> list[dict]:
        entries = self._room_loot.get("entries", [])
        assert isinstance(entries, list)
        return [entry for entry in entries if isinstance(entry, dict)]

    def _loot_cell_rect(self, index: int) -> pygame.Rect:
        x, y, _w, _h = self.LOOT_WINDOW
        cell_w, cell_h = self.LOOT_CELL
        col = index % self.LOOT_COLS
        row = index // self.LOOT_COLS
        return pygame.Rect(x + 8 + col * (cell_w + 4), y + 34 + row * (cell_h + 4),
                           cell_w, cell_h)

    def _loot_continue_rect(self) -> pygame.Rect:
        x, y, w, h = self.LOOT_WINDOW
        return pygame.Rect(x + w - 78, y + h - 22, 70, 18)

    def _icon_large(self, cache_name: str, file_name: str) -> pygame.Surface | None:
        """取 32×32 高清图标（结算面板这类 2 倍放大的地方用，细节更多）。

        找不到高清版就退回普通版，保证任何路径都不会没图。
        """
        if cache_name in self._large_icons:
            return self._large_icons[cache_name]
        sprite = self._load_sprite(file_name)
        self._large_icons[cache_name] = sprite
        return sprite

    def _item_icon_large(self, item_id: str) -> pygame.Surface | None:
        return (self._icon_large(f"item:{item_id}", f"items/item_{item_id}_lg.png")
                or self._item_icon(item_id))

    def _weapon_icon_large(self, weapon_id: str) -> pygame.Surface | None:
        return (self._icon_large(f"weapon:{weapon_id}", f"weapon_{weapon_id}_lg.png")
                or self._weapon_icon(weapon_id))

    def _loot_entry_icon(self, entry: dict) -> pygame.Surface | None:
        kind = str(entry.get("kind", "item"))
        ref_id = str(entry.get("ref_id", ""))
        if kind == "weapon":
            return self._weapon_icon_large(ref_id)
        if kind == "material":
            return material_icon(ref_id)
        return self._item_icon_large(ref_id)

    def _loot_entry_color(self, entry: dict) -> tuple[int, int, int]:
        """结算条目按稀有度上色：武器/道具看自身稀有度，材料按传说档（金色）。"""
        kind = str(entry.get("kind", "item"))
        ref_id = str(entry.get("ref_id", ""))
        if kind == "weapon":
            return self._weapon_color(ref_id)
        if kind == "material":
            return RARITY_COLORS["legendary"]
        return self._item_color(ref_id)

    def _loot_entry_rarity(self, entry: dict) -> str:
        kind = str(entry.get("kind", "item"))
        ref_id = str(entry.get("ref_id", ""))
        if kind == "weapon":
            return self._weapon_rarity(ref_id)
        if kind == "material":
            return "legendary"
        return self._item_rarity(ref_id)

    def _loot_entry_name(self, entry: dict) -> str:
        kind = str(entry.get("kind", "item"))
        ref_id = str(entry.get("ref_id", ""))
        if kind == "weapon":
            return str(self._weapon_defs.get(ref_id, {}).get("name", ref_id))
        if kind == "material":
            return self._special_material_names.get(ref_id, ref_id)
        return str(self._item_defs.get(ref_id, {}).get("name", ref_id))

    def _loot_entry_lines(self, entry: dict) -> list[str]:
        kind = str(entry.get("kind", "item"))
        ref_id = str(entry.get("ref_id", ""))
        if kind == "weapon":
            profile = self._weapon_defs.get(ref_id, {})
            tag_names = {"melee": "近战", "spell": "法术", "ranged": "远程"}
            element_names = {"none": "无", "wet": "水", "fire": "火", "ice": "冰",
                             "lightning": "雷", "poison": "毒", "metal": "金属",
                             "arcane": "奥术"}
            return [
                f"{tag_names.get(str(profile.get('tag')), '?')}"
                f" · {element_names.get(str(profile.get('element')), '?')}",
                f"伤害 ×{float(profile.get('damage_scale', 1.0)):.2f}",
                f"射程 {float(profile.get('range', 0)):.0f}",
                "已放入背包，按 I 装到武器槽",
            ]
        if kind == "material":
            return ["特殊装备材料", "同套 3 件可组装神器"]
        return self._item_effect_text(ref_id)

    def _draw_loot_panel(self, surface: pygame.Surface) -> None:
        """本关结算：图形化展示获得的道具/武器/材料（图标 + 文本介绍）。"""
        overlay = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        overlay.fill((*HUD_LAYOUT.PANEL, 235))
        surface.blit(overlay, (0, 0))
        x, y, w, h = self.LOOT_WINDOW
        pygame.draw.rect(surface, HUD_LAYOUT.CARD, (x, y, w, h))
        pygame.draw.rect(surface, HUD_LAYOUT.LINE, (x, y, w, h), 1)
        pygame.draw.rect(surface, HUD_LAYOUT.PANEL, (x + 1, y + 1, w - 2, 14))
        self._blit_text_in_box(surface, f"本关结算 · 第 {self._room_number} 间",
                               pygame.Rect(x + 1, y + 1, w - 2, 14),
                               color_override=HUD_LAYOUT.GOLD)

        gold = int(self._room_loot.get("gold", 0))
        exp = int(self._room_loot.get("exp", 0))
        coin = self._station_sprite("icon_coin")
        orb = self._station_sprite("icon_exp")
        if coin is not None:
            surface.blit(self._scale_sprite(coin, 16), (x + 8, y + 16))
        self._blit_text(surface, f"金币 +{gold}", (x + 27, y + 18), small=True,
                        max_width=96, color_override=HUD_LAYOUT.GOLD)
        if orb is not None:
            surface.blit(self._scale_sprite(orb, 16), (x + 108, y + 16))
        self._blit_text(surface, f"经验 +{exp}", (x + 127, y + 18), small=True,
                        max_width=96, color_override=HUD_LAYOUT.CYAN)
        dropped = self._loot_entries()
        self._blit_text(surface, f"获得 {len(dropped)} 件", (x + 208, y + 18), small=True,
                        max_width=96, color_override=HUD_LAYOUT.TEXT)

        # 左侧：获得的物品格子
        grid_w = self.LOOT_COLS * (self.LOOT_CELL[0] + 4) + 4
        if not dropped:
            self._blit_text_in_box(surface, "本关没有掉落物品",
                                   pygame.Rect(x + 8, y + 34, grid_w, 60),
                                   color_override=HUD_LAYOUT.DIM)
        self._loot_cursor %= max(1, len(dropped)) if dropped else 1
        for index, entry in enumerate(dropped[:self.LOOT_PER_PAGE]):
            rect = self._loot_cell_rect(index)
            focused = index == self._loot_cursor
            entry_color = self._loot_entry_color(entry)
            pygame.draw.rect(surface, HUD_LAYOUT.PANEL, rect)
            pygame.draw.rect(surface, HUD_LAYOUT.GOLD if focused else entry_color, rect,
                             2 if focused else 1)
            icon = self._loot_entry_icon(entry)
            if icon is not None:
                # 优先用原生 32×32 高清图；只有 16px 版本时才做 2 倍整数放大
                if icon.get_width() == 32:
                    surface.blit(icon, (rect.centerx - 16, rect.y + 2))
                else:
                    surface.blit(self._scale_sprite(icon, 32), (rect.centerx - 16, rect.y + 2))
            count = int(entry.get("count", 1))
            if count > 1:
                self._blit_text(surface, f"x{count}", (rect.right - 14, rect.y + 2),
                                small=True, max_width=14, color_override=HUD_LAYOUT.GOLD)
            self._blit_text_in_box(surface, self._loot_entry_name(entry),
                                   pygame.Rect(rect.x + 1, rect.bottom - 17,
                                               rect.width - 2, 16),
                                   color_override=entry_color)
            if focused:
                self._draw_focus_marker(surface, rect)

        # 右侧：焦点物品的完整介绍
        detail = pygame.Rect(x + 8 + grid_w + 6, y + 34, w - grid_w - 22, h - 62)
        pygame.draw.rect(surface, HUD_LAYOUT.PANEL, detail)
        pygame.draw.rect(surface, HUD_LAYOUT.LINE, detail, 1)
        if dropped:
            entry = dropped[min(self._loot_cursor, len(dropped) - 1)]
            cursor = detail.y + 3
            detail_color = self._loot_entry_color(entry)
            self._blit_text(surface, self._loot_entry_name(entry), (detail.x + 4, cursor),
                            small=True, max_width=detail.width - 8,
                            color_override=detail_color)
            cursor += 15
            rarity = self._loot_entry_rarity(entry)
            self._blit_text(surface, RARITY_NAMES.get(rarity, rarity),
                            (detail.x + 4, cursor), small=True,
                            max_width=detail.width - 8, color_override=detail_color)
            cursor += 15
            for line in self._loot_entry_lines(entry)[:7]:
                self._blit_text(surface, line, (detail.x + 4, cursor), small=True,
                                max_width=detail.width - 8, color_override=HUD_LAYOUT.TEXT)
                cursor += 15
        else:
            self._blit_text_in_box(surface, "无", detail, color_override=HUD_LAYOUT.DIM)

        # 底栏：继续
        continue_rect = self._loot_continue_rect()
        pygame.draw.rect(surface, HUD_LAYOUT.PANEL, continue_rect)
        pygame.draw.rect(surface, HUD_LAYOUT.GOLD, continue_rect, 1)
        self._blit_text_in_box(surface, "继续 (E)", continue_rect,
                               color_override=HUD_LAYOUT.GOLD)
        self._blit_text(surface, "点格子看详情", (x + 10, continue_rect.y + 2), small=True,
                        max_width=120, color_override=HUD_LAYOUT.DIM)

    def _draw_room_panel(self, surface: pygame.Surface) -> None:
        if self._shop is not None:
            self._draw_shop(surface)
            return
        if self._loot_panel:
            self._draw_loot_panel(surface)
            return
        overlay = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        overlay.fill((7, 8, 15, 210))
        surface.blit(overlay, (0, 0))
        width = self.config.logical_width
        self._blit_text(surface, self._room_panel_title, (width // 2, 70), center=True,
                        max_width=width - 40)
        if self._event is not None and not self._event.resolved:
            # 事件房：标题下方列选项，按 1-4 结算。
            for index, option in enumerate(self._event.options):
                pay = f"  ({option.pay})" if option.pay else ""
                self._blit_text(surface, f"{index + 1}. {option.label}{pay}",
                                (36, 96 + index * 16), max_width=width - 72)
            self._blit_text(surface, "按数字键选择  ESC 退出", (width // 2, 172), center=True)
            return
        if self._reward_pending:
            # 奖励四选一：横排四张卡，每张下方直接给出文本介绍（不需要切换焦点）
            rarity_names = {"common": "普通", "uncommon": "罕见", "rare": "稀有",
                            "epic": "史诗", "legendary": "传说"}
            # 小字号实际高度 16px，卡片必须按真实字号排版，否则文字会溢出框外
            font_h = self._small_font.get_height() if self._small_font else 14
            line_h = font_h - 4          # 行距略小于字高，中文仍清晰
            # §11.6 奖励窗 400×194 居中，四张卡放在窗口内
            rwx, rwy, rww, rwh = REWARD_WINDOW
            pygame.draw.rect(surface, HUD_LAYOUT.CARD, (rwx, rwy, rww, rwh))
            pygame.draw.rect(surface, HUD_LAYOUT.LINE, (rwx, rwy, rww, rwh), 1)
            pygame.draw.rect(surface, HUD_LAYOUT.PANEL, (rwx + 1, rwy + 1, rww - 2, 14))
            self._blit_text(surface, "选择一份奖励", (rwx + rww // 2, rwy + 1),
                            center=True, max_width=rww - 20,
                            color_override=HUD_LAYOUT.GOLD)
            card_w = 92
            card_gap = 8
            total = card_w * 4 + card_gap * 3
            start_x = rwx + (rww - total) // 2
            card_y = rwy + 18
            # 卡片高度 = 序号行 + 图标行 + 名称行 + 稀有度行 + 最多 3 行效果 + 内边距
            card_h = line_h * 6 + 26
            for index, option in enumerate(self._reward_options[:4]):
                card_x = start_x + index * (card_w + card_gap)
                rarity = str(option.get("rarity", "common"))
                tag = rarity_names.get(rarity, rarity)
                option_color = self._rarity_color(rarity)
                pygame.draw.rect(surface, HUD_LAYOUT.CARD, (card_x, card_y, card_w, card_h))
                pygame.draw.rect(surface, option_color, (card_x, card_y, card_w, card_h), 1)
                inner_w = card_w - 8
                text_x = card_x + 4
                cursor = card_y + 3
                # 序号
                self._blit_text(surface, f"{index + 1}", (text_x, cursor), small=True,
                                max_width=12, color_override=HUD_LAYOUT.GOLD)
                cursor += line_h
                # 图标
                if option.get("kind") == "item":
                    icon = self._item_icon(str(option.get("ref_id", "")))
                    if icon is not None:
                        surface.blit(icon, (card_x + card_w // 2 - 6, cursor))
                cursor += 14
                # 名称与稀有度
                self._blit_text(surface, str(option.get("name", "")), (text_x, cursor),
                                small=True, max_width=inner_w,
                                color_override=option_color)
                cursor += line_h
                self._blit_text(surface, tag, (text_x, cursor), small=True,
                                max_width=inner_w, color_override=option_color)
                cursor += line_h
                # 效果说明：按真实字高逐行排，超出卡片就截断（不再溢出框外）
                if option.get("kind") == "item":
                    detail = self._item_effect_text(str(option.get("ref_id", "")))
                elif option.get("kind") == "gold":
                    detail = [f"获得 {option.get('gold', 0)} 金币"]
                else:
                    detail = ["特殊装备材料", "集齐三件可组装"]
                max_lines = max(0, (card_y + card_h - 3 - cursor) // line_h)
                for line_index, line in enumerate(detail[:max_lines]):
                    self._blit_text(surface, line, (text_x, cursor + line_index * line_h),
                                    small=True, max_width=inner_w,
                                    color_override=HUD_LAYOUT.DIM)
            self._blit_text(surface, "按 1 / 2 / 3 / 4 选择一项", (width // 2, 196),
                            center=True, small=True, color_override=HUD_LAYOUT.GOLD)
            return
        # 普通功能房/奖励领取后的确认面板：正文 + 关闭提示
        for index, line in enumerate(self._room_panel_lines):
            self._blit_text(surface, line, (36, 100 + index * 16), max_width=width - 72,
                            color_override=HUD_LAYOUT.TEXT)
        if self._room_panel_lines:
            self._blit_text(surface, "按 E 继续", (width // 2, 168), center=True,
                            small=True, color_override=HUD_LAYOUT.GOLD)

    def _shop_slot_rect(self, index: int) -> pygame.Rect:
        """§11.4 货架第 index 格：3 列 × 2 行，每格 88×78。"""
        col = index % 3
        row = index // 3
        x, y, _w, _h = SHOP_SHELF
        return pygame.Rect(x + col * 92, y + row * 84, 88, 78)

    def _shop_button_rects(self) -> dict[str, pygame.Rect]:
        """§11.4 右侧面板的「购买/出售」切换与「刷新」按钮。"""
        x, y, w, h = SHOP_DETAIL
        return {
            "buy": pygame.Rect(x + 4, y + h - 62, 64, 18),
            "sell": pygame.Rect(x + w - 68, y + h - 62, 64, 18),
            "refresh": pygame.Rect(x + 4, y + h - 40, w - 8, 18),
            "leave": pygame.Rect(x + 4, y + h - 20, w - 8, 18),
        }

    def _draw_shop_sell_panel(self, surface: pygame.Surface, width: int) -> None:
        """卖出面板：图形网格（道具 + 待安装武器）+ 右侧详情与回收价。"""
        entries = self._sell_entries()
        self._blit_text(surface, "卖出：点格子即卖出（再按 S 取消）", (10, 30),
                        small=True, max_width=width - 20, color_override=HUD_LAYOUT.GOLD)
        if not entries:
            self._blit_text(surface, "背包里没有可卖的东西", (10, 52), small=True,
                            max_width=width - 20, color_override=HUD_LAYOUT.DIM)
            return
        for index, (kind, ref_id, _label, _refund) in enumerate(entries[:40]):
            cell = self._sell_grid_rect(index)
            focused = index == self._shop_sell_cursor
            pygame.draw.rect(surface, HUD_LAYOUT.CARD, cell)
            sell_color = (self._weapon_color(ref_id) if kind == "weapon"
                          else self._item_color(ref_id))
            pygame.draw.rect(surface, HUD_LAYOUT.GOLD if focused else sell_color,
                             cell, 2 if focused else 1)
            icon = (self._weapon_icon(ref_id) if kind == "weapon"
                    else self._item_icon(ref_id))
            if icon is not None:
                surface.blit(self._scale_sprite(icon, 18), (cell.x + 3, cell.y + 3))
            else:
                pygame.draw.rect(surface, HUD_LAYOUT.CYAN,
                                 (cell.centerx - 5, cell.centery - 5, 10, 10), 1)
        # 右侧详情
        detail = pygame.Rect(240, 56, 232, 130)
        pygame.draw.rect(surface, HUD_LAYOUT.CARD, detail)
        pygame.draw.rect(surface, HUD_LAYOUT.LINE, detail, 1)
        index = min(self._shop_sell_cursor, len(entries) - 1)
        kind, ref_id, label, refund = entries[index]
        self._blit_text(surface, label, (detail.x + 5, detail.y + 5), small=True,
                        max_width=detail.width - 10, color_override=sell_color)
        lines = (["武器（待安装）", "卖出后从背包移除"]
                 if kind == "weapon" else self._item_effect_text(ref_id)[:6])
        for line_index, line in enumerate(lines):
            self._blit_text(surface, line, (detail.x + 5, detail.y + 20 + line_index * 11),
                            small=True, max_width=detail.width - 10,
                            color_override=HUD_LAYOUT.TEXT)
        self._blit_text(surface, f"回收价 +{refund} 金", (detail.x + 5, detail.bottom - 16),
                        small=True, max_width=detail.width - 10,
                        color_override=HUD_LAYOUT.CYAN)
        self._blit_text(surface, "可以连续卖出   再按 S 取消", (10, 200), small=True,
                        max_width=width - 20, color_override=HUD_LAYOUT.DIM)

    RARITY_FRAME_STYLE = {
        # 美术清单 §18.3：每档不只换颜色，形状/角标/底纹都不同
        "common": ("single", 1),
        "uncommon": ("double", 2),
        "rare": ("dashed", 3),
        "epic": ("quad", 4),
        "legendary": ("crown", 5),
    }

    def _draw_rarity_frame(self, surface: pygame.Surface, rect: pygame.Rect,
                           rarity: str) -> None:
        """美术清单 §18.3：外框按稀有度换形状，颜色只是辅助。"""
        color = self._rarity_color(rarity)
        style, _tier = self.RARITY_FRAME_STYLE.get(rarity, ("single", 1))
        if style == "single":
            pygame.draw.rect(surface, color, rect, 1)
            pygame.draw.line(surface, color, (rect.x + 2, rect.y + 2),
                             (rect.x + 8, rect.y + 2), 1)
            return
        if style == "double":
            pygame.draw.rect(surface, color, rect, 1)
            pygame.draw.rect(surface, color, rect.inflate(-6, -6), 1)
            pygame.draw.line(surface, color, (rect.x + 2, rect.y + 2),
                             (rect.x + 9, rect.y + 2), 1)
            pygame.draw.line(surface, color, (rect.x + 2, rect.y + 4),
                             (rect.x + 7, rect.y + 4), 1)
            return
        if style == "dashed":
            pygame.draw.rect(surface, color, rect, 1)
            for offset in range(0, rect.width, 6):
                pygame.draw.rect(surface, color, (rect.x + offset + 2, rect.y + 2, 3, 1))
                pygame.draw.rect(surface, color, (rect.x + offset + 2, rect.bottom - 3, 3, 1))
            pygame.draw.polygon(surface, color,
                                [(rect.x + 4, rect.y + 5), (rect.x + 7, rect.y + 8),
                                 (rect.x + 4, rect.y + 11), (rect.x + 1, rect.y + 8)], 1)
            return
        if style == "quad":
            pygame.draw.rect(surface, color, rect, 1)
            pygame.draw.rect(surface, color, rect.inflate(-4, -4), 1)
            for cx, cy, dx, dy in ((rect.x + 1, rect.y + 1, 1, 1),
                                   (rect.right - 2, rect.y + 1, -1, 1),
                                   (rect.x + 1, rect.bottom - 2, 1, -1),
                                   (rect.right - 2, rect.bottom - 2, -1, -1)):
                pygame.draw.polygon(surface, color,
                                    [(cx, cy), (cx + dx * 7, cy), (cx, cy + dy * 7)])
            return
        # crown：四层角框 + 顶部冠状角标
        pygame.draw.rect(surface, color, rect, 1)
        for inset in (2, 4, 6):
            pygame.draw.rect(surface, color, rect.inflate(-inset * 2, -inset * 2), 1)
        crown_y = rect.y + 1
        pygame.draw.polygon(surface, color,
                            [(rect.centerx - 7, crown_y + 5), (rect.centerx - 5, crown_y),
                             (rect.centerx - 2, crown_y + 3), (rect.centerx, crown_y - 1),
                             (rect.centerx + 2, crown_y + 3), (rect.centerx + 5, crown_y),
                             (rect.centerx + 7, crown_y + 5)])

    def _shop_synergy_tag(self, slot) -> str:
        """§18.8：商品与当前构筑匹配时返回短签文字（不匹配返回空串）。"""
        flow = self._active_flow()
        flow_tag = {"近战专精": "melee", "法术专精": "spell",
                    "远程专精": "ranged"}.get(flow, "")
        if not flow_tag:
            return ""
        if slot.kind == "weapon":
            tag = str(self._weapon_defs.get(slot.ref_id, {}).get("tag", ""))
            return "协同" if tag == flow_tag else ""
        if slot.kind != "item":
            return ""
        effects = self._item_defs.get(slot.ref_id, {}).get("effects", {}) or {}
        melee_keys = ("melee_lifesteal", "armor_break", "hook_snag", "returning_blade",
                      "fault_javelin", "wall_nail", "low_hp_knockback")
        ranged_keys = ("pierce", "ricochet", "split", "homing", "ranged_barrel",
                       "movement_pierce", "pierce_needle")
        spell_keys = ("element_power", "element_swap", "spell_puddle", "reaction_explode",
                      "frost_reaction_explode", "storm_jump")
        wanted = {"melee": melee_keys, "ranged": ranged_keys, "spell": spell_keys}[flow_tag]
        if any(key in effects for key in wanted):
            return "协同"
        return ""

    def _shop_detail_sections(self, slot) -> list[tuple[str, str]]:
        """§18.5：详情区固定分区（效果 / 适配 / 触发 / 价格与状态）。"""
        sections: list[tuple[str, str]] = []
        if slot.kind == "weapon":
            definition = self._weapon_defs.get(slot.ref_id, {})
            tag_names = {"melee": "近战", "spell": "法术", "ranged": "远程"}
            element_names = {"none": "无", "wet": "水", "fire": "火", "ice": "冰",
                             "lightning": "雷", "poison": "毒", "metal": "金属",
                             "arcane": "奥术"}
            sections.append(("效果", f"伤害 ×{float(definition.get('damage_scale', 1.0)):.2f}"
                                    f" 射程 {float(definition.get('range', 0)):.0f}"))
            sections.append(("适配", f"{tag_names.get(str(definition.get('tag')), '?')} · "
                                    f"{element_names.get(str(definition.get('element')), '?')}"))
            sections.append(("触发", f"攻速 ×{float(definition.get('interval_scale', 1.0)):.2f}"
                                    " · 自动索敌"))
        elif slot.kind == "item":
            lines = self._item_effect_text(slot.ref_id)
            definition = self._item_defs.get(slot.ref_id, {})
            cooldowns = definition.get("cooldowns", {}) or {}
            sections.append(("效果", lines[0] if lines else "无额外效果"))
            if len(lines) > 1:
                sections.append(("效果", lines[1]))
            sections.append(("适配", "稀有度 "
                                    f"{RARITY_NAMES.get(str(definition.get('rarity')), '?')}"))
            if cooldowns:
                first = next(iter(cooldowns.items()))
                sections.append(("触发", f"{self.EFFECT_LABELS.get(first[0], first[0])}"
                                        f" {float(first[1]):.1f}s 冷却"))
            else:
                sections.append(("触发", "常驻（持有即生效）"))
        else:
            sections.append(("效果", "神器材料：集齐三件组装对应神器"))
            sections.append(("适配", "特殊材料 · 不入常规稀有度"))
            sections.append(("触发", "拾取即计入收集进度"))
        if slot.price <= self._player.currency:
            state = f"{slot.price} 金 · 买后余 {self._player.currency - slot.price}"
        else:
            state = f"{slot.price} 金 · 还差 {slot.price - self._player.currency}"
        sections.append(("价格", state))
        return sections

    def _draw_shop_category_badge(self, surface: pygame.Surface, origin: tuple[int, int],
                                  kind: str, ref_id: str) -> None:
        """美术清单 §18.2：左上角 10×10 类别徽记。"""
        x, y = origin
        box = pygame.Rect(x, y, 10, 10)
        pygame.draw.rect(surface, HUD_LAYOUT.PANEL, box)
        pygame.draw.rect(surface, HUD_LAYOUT.LINE, box, 1)
        if kind == "material":
            pygame.draw.polygon(surface, HUD_LAYOUT.GOLD,
                                [(x + 5, y + 1), (x + 9, y + 5), (x + 5, y + 9),
                                 (x + 1, y + 5)], 1)
            return
        if kind == "weapon":
            tag = str(self._weapon_defs.get(ref_id, {}).get("tag", "ranged"))
            color = {"melee": HUD_LAYOUT.GOLD, "spell": HUD_LAYOUT.MAGENTA,
                     "ranged": HUD_LAYOUT.CYAN}.get(tag, HUD_LAYOUT.CYAN)
            if tag == "melee":
                pygame.draw.arc(surface, color, (x + 1, y + 1, 8, 8), 0.6, 4.2, 1)
            elif tag == "spell":
                pygame.draw.polygon(surface, color,
                                    [(x + 5, y + 1), (x + 8, y + 5), (x + 5, y + 9),
                                     (x + 2, y + 5)], 1)
            else:
                pygame.draw.circle(surface, color, (x + 5, y + 5), 3, 1)
                pygame.draw.line(surface, color, (x + 5, y + 1), (x + 5, y + 9), 1)
                pygame.draw.line(surface, color, (x + 1, y + 5), (x + 9, y + 5), 1)
            return
        effects = set(self._item_defs.get(ref_id, {}).get("effects", {}) or {})
        turret_like = any(key in effects for key in (
            "room_turret", "rune_tower", "repair_drone", "tracked_turret",
            "stationary_sentry", "twin_tower", "fault_cannon", "twin_sentry"))
        summon_like = any(key in effects for key in (
            "chase_bee", "collector_drone", "shadow_hound", "shrapnel_crow",
            "spore_greenhouse"))
        if turret_like:
            pygame.draw.rect(surface, HUD_LAYOUT.CYAN, (x + 2, y + 5, 6, 3), 1)
            pygame.draw.line(surface, HUD_LAYOUT.CYAN, (x + 5, y + 2), (x + 5, y + 5), 1)
        elif summon_like:
            pygame.draw.circle(surface, HUD_LAYOUT.ALLY, (x + 5, y + 5), 3, 1)
            pygame.draw.line(surface, HUD_LAYOUT.ALLY, (x + 1, y + 3), (x + 3, y + 5), 1)
            pygame.draw.line(surface, HUD_LAYOUT.ALLY, (x + 9, y + 3), (x + 7, y + 5), 1)
        else:
            pygame.draw.circle(surface, HUD_LAYOUT.TEXT, (x + 5, y + 5), 3, 1)
            pygame.draw.line(surface, HUD_LAYOUT.TEXT, (x + 5, y + 2), (x + 5, y + 8), 1)

    def _draw_shop_card(self, surface: pygame.Surface, index: int, slot,
                        focused: bool) -> None:
        """美术清单 §18.2：三层商品卡（底板 → 稀有度外框 → 内容）。"""
        rect = self._shop_slot_rect(index)
        if self._shop_refresh_anim > 0:
            # §18.7：刷新后 0.2 秒内新货从下方滑入
            rect = rect.move(0, round(8 * (self._shop_refresh_anim / 0.2)))
        if focused:
            rect = rect.move(0, -1)
        rarity = (self._weapon_rarity(slot.ref_id) if slot.kind == "weapon"
                  else self._item_rarity(slot.ref_id) if slot.kind == "item"
                  else "legendary")
        slot_color = self._rarity_color(rarity)
        pygame.draw.rect(surface, HUD_LAYOUT.CARD, rect)
        if rarity in ("rare", "epic", "legendary"):
            step = 8 if rarity == "rare" else 6 if rarity == "epic" else 5
            for offset in range(rect.x + 3, rect.right - 2, step):
                pygame.draw.line(surface, (52, 58, 70), (offset, rect.y + 16),
                                 (offset, rect.bottom - 16), 1)
        self._draw_rarity_frame(surface, rect, rarity)
        if focused:
            pygame.draw.rect(surface, HUD_LAYOUT.CYAN, rect.inflate(4, 4), 2)
            for cx, cy in ((rect.x - 1, rect.y - 1), (rect.right + 1, rect.y - 1),
                           (rect.x - 1, rect.bottom + 1), (rect.right + 1, rect.bottom + 1)):
                pygame.draw.rect(surface, (255, 255, 255), (cx - 1, cy - 1, 3, 3))
        self._draw_shop_category_badge(surface, (rect.x + 4, rect.y + 4),
                                       slot.kind, slot.ref_id)
        rarity_name = RARITY_NAMES.get(rarity, rarity)
        self._blit_text(surface, rarity_name, (rect.x + 16, rect.y + 3), small=True,
                        max_width=rect.width - 22, color_override=slot_color)
        # §18.8：与当前构筑匹配时给一条明确协同短签（不匹配就不显示，不替玩家下判断）
        synergy = self._shop_synergy_tag(slot)
        if synergy:
            chip = pygame.Rect(rect.right - 26, rect.y + 14, 22, 10)
            pygame.draw.rect(surface, HUD_LAYOUT.PANEL, chip)
            pygame.draw.rect(surface, HUD_LAYOUT.ALLY, chip, 1)
            self._blit_text_in_box(surface, synergy, chip, color_override=HUD_LAYOUT.ALLY)
        icon = (self._weapon_icon(slot.ref_id) if slot.kind == "weapon"
                else self._item_icon(slot.ref_id) if slot.kind == "item" else None)
        if slot.sold:
            if icon is not None:
                silhouette = self._scale_sprite(icon, 24).copy()
                silhouette.fill((150, 150, 160, 255), special_flags=pygame.BLEND_RGBA_MULT)
                surface.blit(silhouette, (rect.centerx - 12, rect.y + 18))
            for offset in range(-rect.height, rect.width, 8):
                pygame.draw.line(surface, (90, 92, 104),
                                 (rect.x + offset, rect.bottom),
                                 (rect.x + offset + rect.height, rect.y), 1)
            self._blit_text_in_box(surface, "已售", pygame.Rect(rect.x, rect.centery,
                                                               rect.width, 16),
                                   color_override=HUD_LAYOUT.DIM)
            return
        if slot.locked:
            self._blit_text_in_box(surface, "锁死",
                                   pygame.Rect(rect.x, rect.centery - 8, rect.width, 16),
                                   color_override=HUD_LAYOUT.MAGENTA)
            pygame.draw.line(surface, HUD_LAYOUT.MAGENTA,
                             (rect.x + 4, rect.bottom - 4), (rect.right - 4, rect.y + 4), 1)
            return
        if icon is not None:
            surface.blit(self._scale_sprite(icon, 24), (rect.centerx - 12, rect.y + 17))
        else:
            pygame.draw.rect(surface, HUD_LAYOUT.CYAN,
                             (rect.centerx - 8, rect.y + 21, 16, 16), 1)
        self._blit_text(surface, slot.name, (rect.x + 5, rect.y + 40), small=True,
                        max_width=rect.width - 10, color_override=slot_color)
        summary = ""
        if slot.kind == "weapon":
            tag = str(self._weapon_defs.get(slot.ref_id, {}).get("tag", "ranged"))
            summary = {"melee": "近战 · 挥砍自动攻击", "spell": "法术 · 元素弹",
                       "ranged": "远程 · 直线弹"}.get(tag, "远程武器")
        elif slot.kind == "item":
            lines = self._item_effect_text(slot.ref_id)
            summary = lines[0] if lines else ""
        else:
            summary = "神器材料 · 集齐三件组装"
        self._blit_text(surface, summary, (rect.x + 5, rect.y + 52), small=True,
                        max_width=rect.width - 10, color_override=HUD_LAYOUT.DIM)
        price_rect = pygame.Rect(rect.x + 5, rect.bottom - 12, rect.width - 10, 11)
        affordable = slot.price <= self._player.currency
        pygame.draw.rect(surface, (36, 30, 22) if affordable else (58, 22, 24), price_rect)
        edge = HUD_LAYOUT.GOLD if affordable else (255, 120, 90)
        pygame.draw.rect(surface, edge, price_rect, 1)
        pygame.draw.rect(surface, edge, (price_rect.x + 2, price_rect.centery - 3, 6, 6))
        label = (f"{slot.price} 金" if affordable
                 else f"差{slot.price - self._player.currency}")
        self._blit_text(surface, label, (price_rect.x + 11, price_rect.y - 2), small=True,
                        max_width=price_rect.width - 13,
                        color_override=HUD_LAYOUT.GOLD if affordable else (255, 150, 120))

    def _draw_shop(self, surface: pygame.Surface) -> None:
        """图形化商店：货架格（图标+名称+价格）+ 详情卡 + 底栏。"""
        shop = self._shop
        if shop is None:
            return
        width, _height = surface.get_size()
        surface.fill(HUD_LAYOUT.PANEL)
        wx, wy, ww, wh = SHOP_WINDOW
        pygame.draw.rect(surface, HUD_LAYOUT.CARD, (wx, wy, ww, wh))
        pygame.draw.rect(surface, HUD_LAYOUT.LINE, (wx, wy, ww, wh), 1)
        pygame.draw.rect(surface, HUD_LAYOUT.PANEL, (wx + 1, wy + 1, ww - 2, 14))

        # ---- 顶栏 ----
        # 左上角被生命卡占着（HUD 会被重绘一次），标题让开 124px
        self._blit_text(surface, self._room_panel_title, (wx + 124, wy + 1), small=True,
                        max_width=60, color_override=HUD_LAYOUT.GOLD)
        self._blit_text(surface,
                        f"金币 {self._player.currency}  刷新 {shop.refresh_cost}  "
                        f"第{shop.refresh_count}次",
                        (wx + 200, wy + 1), small=True, max_width=ww - 210,
                        color_override=HUD_LAYOUT.TEXT)

        # ---- 卖出模式：只画卖出面板（货架让位，避免两者重叠） ----
        if self._shop_sell_mode:
            self._draw_shop_sell_panel(surface, width)
            return

        # ---- 货架格（§18.2 三层卡：底板 → 稀有度外框 → 内容） ----
        for index, slot in enumerate(shop.slots):
            self._draw_shop_card(surface, index, slot, index == self._shop_cursor)

        # ---- 详情卡（§11.4 / §18.5：固定分区：效果 / 适配 / 触发 / 价格 / 操作） ----
        detail = pygame.Rect(*SHOP_DETAIL)
        pygame.draw.rect(surface, HUD_LAYOUT.CARD, detail)
        pygame.draw.rect(surface, HUD_LAYOUT.LINE, detail, 1)
        if 0 <= self._shop_cursor < len(shop.slots):
            slot = shop.slots[self._shop_cursor]
            detail_rarity = (self._weapon_rarity(slot.ref_id) if slot.kind == "weapon"
                             else self._item_rarity(slot.ref_id) if slot.kind == "item"
                             else "legendary")
            slot_color = self._rarity_color(detail_rarity)
            self._blit_text(surface, f"【{RARITY_NAMES.get(detail_rarity, detail_rarity)}】",
                            (detail.x + 4, detail.y + 4), small=True,
                            max_width=detail.width - 8, color_override=slot_color)
            self._blit_text(surface, slot.name, (detail.x + 4, detail.y + 15), small=True,
                            max_width=detail.width - 8, color_override=slot_color)
            row_y = detail.y + 29
            for label, text in self._shop_detail_sections(slot):
                self._blit_text(surface, label, (detail.x + 4, row_y), small=True,
                                max_width=30, color_override=HUD_LAYOUT.GOLD)
                self._blit_text(surface, text, (detail.x + 36, row_y), small=True,
                                max_width=detail.width - 40,
                                color_override=HUD_LAYOUT.TEXT)
                row_y += 12
                if row_y > detail.bottom - 16:
                    break
            self._blit_text(surface, "Enter 购买  S 出售  R 刷新  ESC 退出",
                            (detail.x + 4, detail.bottom - 13), small=True,
                            max_width=detail.width - 8, color_override=HUD_LAYOUT.DIM)

        # ---- 右侧按钮：购买/出售 切换 + 刷新 + 离开 ----
        buttons = self._shop_button_rects()
        for key, label in (("buy", "购买"), ("sell", "出售")):
            rect = buttons[key]
            active = (key == "sell") == bool(self._shop_sell_mode)
            pygame.draw.rect(surface, HUD_LAYOUT.PANEL, rect)
            pygame.draw.rect(surface, HUD_LAYOUT.CYAN if active else HUD_LAYOUT.LINE,
                             rect, 2 if active else 1)
            self._blit_text_in_box(surface, label, rect,
                                   color_override=HUD_LAYOUT.CYAN if active else HUD_LAYOUT.TEXT)
        refresh_rect = buttons["refresh"]
        affordable = shop.refresh_cost <= self._player.currency
        pygame.draw.rect(surface, HUD_LAYOUT.PANEL, refresh_rect)
        pygame.draw.rect(surface, HUD_LAYOUT.GOLD if affordable else HUD_LAYOUT.LINE,
                         refresh_rect, 1)
        self._blit_text_in_box(surface, f"刷新 {shop.refresh_cost} 金", refresh_rect,
                               color_override=(HUD_LAYOUT.GOLD if affordable
                                               else HUD_LAYOUT.DIM))
        # 退出统一用 ESC（不再给每个界面单独一块"离开"按钮）
        self._blit_text_in_box(surface, "ESC 退出", buttons["leave"],
                               color_override=HUD_LAYOUT.DIM)

        # ---- 底栏消息 ----
        self._blit_text(surface, self._shop_message, (SHOP_WINDOW[0] + 6,
                                                     SHOP_WINDOW[1] + SHOP_WINDOW[3] - 16),
                        small=True, max_width=SHOP_WINDOW[2] - 12,
                        color_override=HUD_LAYOUT.TEXT)


    def _draw_run_result(self, surface: pygame.Surface) -> None:
        """一局结束界面：战果统计 + 明确可操作选项。

        之前只画两行字且没有按键处理，玩家会永久卡在这个界面。
        """
        width, height = surface.get_size()
        overlay = pygame.Surface((width, height), pygame.SRCALPHA)
        overlay.fill((7, 8, 15, 236))
        surface.blit(overlay, (0, 0))

        victory = self._run_victory
        title = "炉心已平息" if victory else "你在裂界中倒下"
        color = (255, 232, 170) if victory else (226, 128, 128)
        self._blit_text(surface, title, (width // 2, 50), center=True,
                        max_width=width - 40, color_override=color)

        stats = [
            f"抵达区域    {self._route.current.area}",
            f"通过房间    {self._room_number}",
            f"角色等级    {self._upgrade_count}",
            f"累计战斗    {self._profile.total_battles}",
            f"历史最远    区域 {self._profile.best_area}",
        ]
        for index, line in enumerate(stats):
            self._blit_text(surface, line, (width // 2, 78 + index * 14), center=True,
                            small=True, max_width=width - 60)

        if self._special_materials:
            names = " ".join(self._special_material_names.get(material, material)
                             for material in sorted(self._special_materials))
            self._blit_text(surface, f"带回材料 {names}", (width // 2, 152), center=True,
                            small=True, max_width=width - 40)

        self._blit_text(surface, "ENTER 返回开始界面", (width // 2, 182), center=True,
                        small=True, max_width=width - 40,
                        color_override=(255, 238, 190))
        self._blit_text(surface, "ESC 退出游戏", (width // 2, 196), center=True,
                        small=True, max_width=width - 40)
        self._blit_text(surface, "局外点数与解锁已保存", (width // 2, 214), center=True,
                        small=True, max_width=width - 40)

    def _leave_run_result(self) -> None:
        """从结束界面返回开始界面，并清掉本局的残留状态。"""
        self._run_victory = False
        self._run_defeat = False
        self._run_settled = False
        self._has_run_snapshot = False
        self._room_panel_pending = False
        self._upgrade_pending = False
        self._title_open = True
        self._title_selection = 0

    def _draw_blind_vignette(self, surface: pygame.Surface) -> None:
        """盲区镜的视野压暗：四边渐变到黑，中间保持可见。"""
        width, height = surface.get_size()
        shade = pygame.Surface((width, height), pygame.SRCALPHA)
        edge = 10
        for step in range(edge):
            alpha = int(200 * (1 - step / edge) ** 2)
            if alpha <= 0:
                continue
            thickness = 4
            offset = step * thickness
            pygame.draw.rect(shade, (0, 0, 0, alpha),
                             (0, offset, width, thickness))
            pygame.draw.rect(shade, (0, 0, 0, alpha),
                             (0, height - offset - thickness, width, thickness))
            pygame.draw.rect(shade, (0, 0, 0, alpha),
                             (offset, 0, thickness, height))
            pygame.draw.rect(shade, (0, 0, 0, alpha),
                             (width - offset - thickness, 0, thickness, height))
        surface.blit(shade, (0, 0))

    def _draw_damage_stats(self, surface: pygame.Surface) -> None:
        """F4 调试面板：伤害来源占比，用于第 14 步的数值定位。"""
        total = sum(self._damage_by_source.values())
        lines = [f"伤害统计 合计{total:.0f}",
                 f"幸运{self._run_stats['luck']:.0%} 材料{len(self._special_materials)}/9 "
                 f"重复转金币{self._duplicate_material_count}"]
        top = sorted(self._damage_by_source.items(), key=lambda item: item[1], reverse=True)[:8]
        for source, amount in top:
            share = amount / total if total > 0 else 0.0
            lines.append(f"{source} {amount:.0f} ({share:.0%}) x{self._hits_by_source.get(source, 0)}")
        if self._material_sources:
            lines.append("材料来源 " + " ".join(
                f"{origin}x{sum(entries.values())}" for origin, entries in self._material_sources.items()))
        max_width = self.config.logical_width - 16
        for index, line in enumerate(lines):
            self._blit_text(surface, line, (8, 30 + index * 10), small=True, max_width=max_width)

    def _flow_key(self) -> str | None:
        """纯流派标识；混合配置与远程专精返回 None（远程没有对应特殊装备）。"""
        if len(set(self._weapon_tags)) != 1:
            return None
        tag = self._weapon_tags[0]
        return tag if tag in {"melee", "spell", "ranged"} else None

    def _special_hud_text(self) -> str:
        flow_key = self._flow_key()
        entries = []
        for name, spec in self._special_specs.items():
            count = sum(material in self._special_materials for material in spec.materials)
            equipment = self._special_equipment[name]
            if equipment["assembled"]:
                if flow_key != spec.flow:
                    status = "封存"
                elif equipment["cooldown"] > 0:
                    status = f"冷却{equipment['cooldown']:.0f}s"
                else:
                    status = "待命"
                entries.append(f"{name} {status}")
            else:
                status = ("可组装" if count == 3 and flow_key == spec.flow
                          else "缺流派" if count == 3 else "材料不足")
                entries.append(f"{name} {count}/3 {status}")
        return "特殊装备：" + " | ".join(entries)

    def _update_special_equipment(self, dt: float) -> None:
        flow_key = self._flow_key()
        for name, spec in self._special_specs.items():
            equipment = self._special_equipment[name]
            qualified = flow_key == spec.flow
            if (not equipment["assembled"] and qualified
                    and all(material in self._special_materials for material in spec.materials)):
                self._special_materials.difference_update(spec.materials)
                equipment["assembled"] = True
            # 冷却只在“已组装 + 流派符合 + 房内未清场”时推进：
            # 清房、升级选卡（_update 提前返回）与换流派都会暂停计时。
            if equipment["assembled"] and qualified and not self._room_cleared:
                equipment["cooldown"] = max(0.0, equipment["cooldown"] - dt)
                if equipment["cooldown"] <= 0 and self._special_ready():
                    self._launch_special(name)

    def _special_ready(self) -> bool:
        """冷却就绪还不够：场上要有足够目标，否则大招等于空放。"""
        tuning = self.config.special
        threshold = max(tuning.min_live_targets,
                        self._alive_limit // tuning.min_live_target_divisor)
        return len(self._live_enemies()) >= threshold

    def _live_enemies(self) -> list[Enemy]:
        """存活且可被索敌的敌人（潜地中的不算）。"""
        return [enemy for enemy in self._enemies
                if enemy.health > 0 and not enemy.burrowed]

    def _special_base_damage(self, tag: str) -> float:
        """通用伤害 + 纯流派增伤。幸运不加伤害：幸运只影响材料与奖励掉落。"""
        damage = 12.0 * (1 + self._run_stats["damage"])
        if tag == "spell":
            damage += 12.0 * self._run_stats["element_power"]
        return damage * 1.12

    def _safe_radius(self) -> float:
        return self.config.special_safe_zone_px

    def _safe_impact_point(
        self, point: pygame.Vector2, player_position: pygame.Vector2
    ) -> pygame.Vector2:
        """保住玩家脚下约 1.5 米的空地，让自己的大招不糊住自身位置。"""
        safe = self._safe_radius()
        offset = point - player_position
        if offset.length_squared() >= safe * safe:
            return point
        keep_out = self._room.bounds.inflate(-48, -48)
        direction = offset.normalize() if offset.length_squared() > 1e-6 else pygame.Vector2(0, -1)
        for angle in (0.0, 90.0, 180.0, 270.0, 45.0, 135.0, 225.0, 315.0):
            candidate = player_position + direction.rotate(angle) * safe
            if keep_out.collidepoint(candidate):
                return candidate
        return player_position + direction * safe

    def _random_impact_point(self, player_position: pygame.Vector2) -> pygame.Vector2:
        bounds = self._room.bounds
        for _ in range(12):
            point = pygame.Vector2(
                self._upgrade_rng.uniform(bounds.left + 24, bounds.right - 24),
                self._upgrade_rng.uniform(bounds.top + 24, bounds.bottom - 24),
            )
            if point.distance_to(player_position) >= self._safe_radius():
                return point
        return self._safe_impact_point(pygame.Vector2(bounds.centerx, bounds.top + 24),
                                       player_position)

    def _launch_special(self, name: str) -> None:
        spec = self._special_specs[name]
        tuning = self.config.special
        # 场上没有活目标时不消耗冷却，也不建立空批次（旧实现在落弹分支会除零崩溃）。
        if not self._live_enemies():
            return
        cooldown = spec.base_cooldown / (1 + self._run_stats["attack_speed"])
        # 神装发动：整屏震一下，让「大招真的放了」在画面上有分量
        self._trigger_shake(2.4)
        events: list[tuple[float, pygame.Vector2, int]] = []
        # 与 events 一一对应的"锁定的敌人"（只有远程分支会填）
        follows: list[Enemy | None] = []
        if spec.flow == "melee":
            cooldown *= tuning.melee_cooldown_scale
            for wave, wave_time in enumerate(tuning.melee_wave_times):
                for lane in range(tuning.melee_lane_count):
                    y = self._melee_lane_y(lane)
                    event_time = wave_time + lane * tuning.melee_lane_stagger
                    events.append((event_time, pygame.Vector2(self._room.bounds.centerx, y), wave))
                    # 每条剑路有自己的预警线，只在本波开扫前点亮。
                    self._special_markers.append(SpecialMarker(
                        pygame.Vector2(self._room.bounds.centerx, y),
                        tuning.melee_warning_window, 0, MELEE_SPECIAL_COLOR, "line",
                        start_after=max(0.0, event_time - tuning.melee_warning_window),
                    ))
        elif spec.flow == "spell":
            count = (tuning.spell_meteor_count_specialized
                     if self._active_flow() == "法术专精" else tuning.spell_meteor_count)
            player_position = pygame.Vector2(self._player.x, self._player.y)
            for index in range(count):
                impact_time = tuning.spell_cast_delay + index * tuning.spell_meteor_stagger
                point = self._random_impact_point(player_position)
                events.append((impact_time, point, 0))
                # 陨石提前 METEOR_FLIGHT 秒出现，落地那一刻正好对上事件时间
                self._meteors.append(Meteor(
                    target=point.copy(),
                    element=METEOR_ELEMENTS[index % len(METEOR_ELEMENTS)],
                    delay=max(0.0, impact_time - METEOR_FLIGHT),
                    flight=METEOR_FLIGHT,
                    impact_radius=spec.radius,
                ))
                self._special_markers.append(SpecialMarker(
                    point.copy(), tuning.spell_warning_window, spec.radius, SPELL_SPECIAL_COLOR,
                    "circle", start_after=max(0.0, impact_time - tuning.spell_warning_window),
                ))
        else:
            bombs = (tuning.summon_bombs_per_round_specialized
                     if int(self._item_effects.get("room_turret", 0)) >= 2
                     else tuning.summon_bombs_per_round)
            targets = sorted(self._live_enemies(),
                             key=lambda enemy: enemy.position.distance_squared_to(
                                 pygame.Vector2(self._player.x, self._player.y)))
            for index in range(bombs * tuning.summon_rounds):
                wave = index // bombs
                event_time = (tuning.summon_cast_delay + wave * tuning.summon_round_gap
                              + (index % bombs) * tuning.summon_bomb_stagger)
                locked = targets[index % len(targets)]
                point = locked.position.copy()
                events.append((event_time, point, wave))
                follows.append(locked)
                self._special_markers.append(SpecialMarker(
                    point.copy(), tuning.summon_warning_window, spec.radius, SUMMON_SPECIAL_COLOR,
                    "circle", start_after=max(0.0, event_time - tuning.summon_warning_window),
                    follow=locked,
                ))
        self._special_equipment[name]["cooldown"] = max(tuning.minimum_cooldown, cooldown)
        last_event = max((event[0] for event in events), default=0.0)
        # 弹幕捕手（提案 §13.5）：吸收过的敌弹在法术释放时转成护盾符片
        if float(self._item_effects.get("bullet_catcher", 0)) > 0 and self._bullet_caught > 0:
            self._player.shield = min(20.0, self._player.shield + 2.0 * self._bullet_caught)
            self._impact_pulses.append(ImpactPulse(
                pygame.Vector2(self._player.x, self._player.y),
                max_radius=26, color=(140, 226, 255)))
            self._bullet_caught = 0
        self._special_casts.append(SpecialCast(
            name=name, tag=spec.flow, events=events,
            base_damage=self._special_base_damage(spec.flow), follows=follows,
            duration=last_event + SPECIAL_CAST_TAIL,
        ))

    def _melee_lane_y(self, lane: int) -> float:
        tuning = self.config.special
        span = self._room.bounds.height - 20
        return self._room.bounds.top + 10 + lane * span / (tuning.melee_lane_count - 1)

    def _special_hit_allowed(
        self, cast: SpecialCast, enemy: Enemy, wave: int, spec: SpecialSpec
    ) -> bool:
        enemy_key = id(enemy)
        if cast.total_hits.get(enemy_key, 0) >= spec.per_enemy_cap:
            return False
        wave_hits = cast.wave_hits.get((enemy_key, wave), 0)
        if enemy.is_boss and spec.boss_per_wave_cap > 0:
            return wave_hits < spec.boss_per_wave_cap
        if spec.per_wave_cap > 0:
            return wave_hits < spec.per_wave_cap
        return True

    def _apply_special_damage(
        self,
        cast: SpecialCast,
        enemy: Enemy,
        spec: SpecialSpec,
        wave: int,
        knockback: pygame.Vector2 | None = None,
    ) -> None:
        enemy_key = id(enemy)
        if enemy_key not in cast.total_hits:
            cast.observed.append(enemy)
        cast.total_hits[enemy_key] = cast.total_hits.get(enemy_key, 0) + 1
        cast.wave_hits[(enemy_key, wave)] = cast.wave_hits.get((enemy_key, wave), 0) + 1
        damage = cast.base_damage * spec.damage_multiplier
        critical = self._upgrade_rng.random() < min(0.60, self._run_stats["crit_chance"])
        if critical:
            damage *= 1.5 + self._run_stats["crit_damage"]
        # take_damage 内部统一吃通用承伤/易伤规则（腐蚀 +10%）。
        enemy.take_damage(damage, knockback)
        self._record_damage(cast.name, damage, critical, cast.tag)

    def _update_special_casts(self, dt: float) -> None:
        tuning = self.config.special
        active: list[SpecialCast] = []
        for cast in self._special_casts:
            cast.age += dt
            spec = self._special_specs[cast.name]
            while cast.next_index < len(cast.events):
                event_time, position, wave = cast.events[cast.next_index]
                if cast.age < event_time:
                    break
                event_index = cast.next_index
                cast.next_index += 1
                if spec.flow == "melee":
                    # 剑路由“刀刃扫过”逐帧结算，而不是整条瞬发。
                    self._lane_sweeps.append(LaneSweep(
                        y=position.y, x=float(self._room.bounds.left), speed=tuning.melee_sweep_speed,
                        time_left=tuning.melee_sweep_life, half_width=tuning.melee_lane_half_width,
                        cast=cast, wave=wave,
                    ))
                    cast.pending_effects += 1
                elif spec.flow == "spell":
                    self._resolve_meteor_impact(cast, spec, position, event_index)
                else:
                    # 落点按锁定目标的当前位置起算，飞行途中还会继续修正
                    locked = (cast.follows[event_index]
                              if event_index < len(cast.follows) else None)
                    if locked is not None and locked.health > 0:
                        position = pygame.Vector2(locked.position)
                    self._skyfall_shells.append(SkyfallShell(
                        position=pygame.Vector2(position.x,
                                                position.y - tuning.summon_shell_drop_height),
                        target=position.copy(), time_left=tuning.summon_shell_flight,
                        total_time=tuning.summon_shell_flight,
                        cast=cast, wave=wave, follow=locked,
                        drop_height=tuning.summon_shell_drop_height,
                    ))
                    cast.pending_effects += 1
            if cast.next_index < len(cast.events) or cast.pending_effects > 0:
                active.append(cast)
        self._special_casts = active

    def _resolve_meteor_impact(
        self, cast: SpecialCast, spec: SpecialSpec, position: pygame.Vector2, event_index: int
    ) -> None:
        tuning = self.config.special
        element = METEOR_ELEMENTS[event_index % len(METEOR_ELEMENTS)]
        point = self._safe_impact_point(position,
                                        pygame.Vector2(self._player.x, self._player.y))
        for enemy in self._live_enemies():
            if enemy.position.distance_squared_to(point) > spec.radius**2:
                continue
            if not self._special_hit_allowed(cast, enemy, 0, spec):
                continue
            self._apply_special_damage(cast, enemy, spec, 0)
            self._apply_element_hit(enemy, element, cast.base_damage * spec.damage_multiplier,
                                    "special_spell")
        self._impact_pulses.append(ImpactPulse(point.copy(), max_radius=spec.radius,
                                               color=SPELL_SPECIAL_COLOR))
        # 同元素近距离不叠地形：24 发陨石会互相重叠，叠满会让地板糊成一片，
        # 改成"刷新已有那块的时间"更耐看，也不影响伤害/挂元素的规则。
        radius = tuning.spell_ground_radius
        for zone in self._elemental_grounds:
            if zone.element != element:
                continue
            if zone.position.distance_squared_to(point) > (radius * 1.2) ** 2:
                continue
            zone.time_left = tuning.spell_ground_duration
            return
        self._elemental_grounds.append(ElementalGround(
            point.copy(), element, radius=radius,
            time_left=tuning.spell_ground_duration, tick_timer=0.0,
            intensity=cast.base_damage * tuning.spell_ground_intensity_scale,
        ))
    def _spawn_spell_puddle(self, position: pygame.Vector2, element: str) -> None:
        """提案 §13.8.2 雷瓶：每房第一次施法留下元素水洼（同屏最多 1 处）。"""
        if float(self._item_effects.get("spell_puddle", 0)) <= 0 or self._spell_puddle_spawned:
            return
        self._spell_puddle_spawned = True
        self._elemental_grounds.append(ElementalGround(
            pygame.Vector2(position), element if element != "none" else "lightning",
            radius=SPELL_PUDDLE_RADIUS, time_left=SPELL_PUDDLE_TIME,
            tick_timer=0.0, intensity=4.0))
        self._push_toast("雷瓶：脚下留下一处元素水洼", 1.6)

    def _update_lane_sweeps(self, dt: float) -> None:

        """剑路横扫：墙体不阻挡剑路（策划口径），可破坏物待第 10 步接入。"""
        tuning = self.config.special
        bounds = self._room.bounds
        active: list[LaneSweep] = []
        for sweep in self._lane_sweeps:
            previous_x = sweep.x
            sweep.x += sweep.speed * dt
            sweep.time_left -= dt
            cast = sweep.cast
            spec = self._special_specs[cast.name]
            low, high = sorted((previous_x, sweep.x))
            for enemy in self._live_enemies():
                if abs(enemy.y - sweep.y) > sweep.half_width + enemy.radius:
                    continue
                if not low - enemy.radius <= enemy.x <= high + enemy.radius:
                    continue
                if not self._special_hit_allowed(cast, enemy, sweep.wave, spec):
                    continue
                if enemy.is_boss:
                    # 首领不吃横向击退，改为短暂硬直。
                    enemy.hit_stun = max(enemy.hit_stun, tuning.boss_stagger_stun)
                    knockback = None
                else:
                    knockback = pygame.Vector2(
                        tuning.melee_knockback * (1 + self._run_stats["knockback"]), 0)
                self._apply_special_damage(cast, enemy, spec, sweep.wave, knockback)
                self._impact_pulses.append(ImpactPulse(enemy.position.copy(), max_radius=14,
                                                      color=MELEE_SPECIAL_COLOR))
            if sweep.time_left > 0 and sweep.x <= bounds.right + 8:
                active.append(sweep)
            else:
                cast.pending_effects -= 1
        self._lane_sweeps = active

    def _update_skyfall_shells(self, dt: float) -> None:
        """天基炮批次：可见弹体飞行，落地才结算伤害并爆开。"""
        tuning = self.config.special
        active: list[SkyfallShell] = []
        for shell in self._skyfall_shells:
            # 飞行途中持续修正落点：敌人一直在跑，锁死施放瞬间的坐标就会空炸
            shell.sync_follow()
            shell.time_left -= dt
            if shell.time_left > 0:
                active.append(shell)
                continue
            cast = shell.cast
            spec = self._special_specs[cast.name]
            hit_any = False
            for enemy in self._live_enemies():
                if enemy.position.distance_squared_to(shell.target) > spec.radius**2:
                    continue
                if not self._special_hit_allowed(cast, enemy, shell.wave, spec):
                    continue
                offset = enemy.position - shell.target
                knockback = (offset.normalize() * tuning.summon_knockback
                             if offset.length_squared() > 1e-6 and not enemy.is_boss else None)
                self._apply_special_damage(cast, enemy, spec, shell.wave, knockback)
                hit_any = True
            # 爆炸表现：即使空炸也要有，否则玩家会以为大招没触发
            self._explosions.append(ExplosionBurst(
                shell.target.copy(), radius=spec.radius, color=SUMMON_SPECIAL_COLOR))
            self._impact_pulses.append(ImpactPulse(shell.target.copy(), max_radius=spec.radius,
                                                   color=SUMMON_SPECIAL_COLOR))
            if hit_any:
                # 命中才震屏：24 发齐落也不会晃到看不清
                self._shake_time = max(self._shake_time, 0.10)
                self._shake_strength = max(self._shake_strength, 1.6)
            cast.pending_effects -= 1
        self._skyfall_shells = active

    def _update_meteors(self, dt: float) -> None:
        """陨石下落推进；落地后由 cast 事件结算伤害并留下元素地形。"""
        active: list[Meteor] = []
        for meteor in self._meteors:
            if meteor.update(dt):
                active.append(meteor)
                continue
            # 落地表现：爆炸闪 + 元素色冲击波（伤害不在这里算，避免重复结算）
            palette = element_terrain.ELEMENT_PALETTE.get(
                meteor.element, element_terrain.ELEMENT_PALETTE["arcane"])
            self._explosions.append(ExplosionBurst(
                meteor.target.copy(), radius=meteor.impact_radius, color=palette[0]))
        self._meteors = active

    def _update_special_markers(self, dt: float) -> None:
        for marker in self._special_markers:
            # 先跟随再计时：锁定目标的预警框会一直贴在它脚下
            marker.sync_follow()
            marker.age += dt
            if marker.age >= marker.start_after:
                marker.warning_time -= dt
        self._special_markers = [marker for marker in self._special_markers
                                 if marker.warning_time > -0.18]

    def _update_elemental_grounds(self, dt: float) -> None:
        tuning = self.config.special
        active = []
        for zone in self._elemental_grounds:
            zone.time_left -= dt
            zone.tick_timer -= dt
            if zone.tick_timer <= 0:
                status = ELEMENT_STATUS_FOR.get(zone.element, zone.element)
                for enemy in self._live_enemies():
                    if enemy.position.distance_squared_to(zone.position) > zone.radius**2:
                        continue
                    # 只在目标身上没有该状态时附着：避免每 0.8 秒重复叠层把伤害成倍放大。
                    if enemy.has_element(status):
                        continue
                    self._apply_element_hit(enemy, zone.element, zone.intensity, "special_ground")
                zone.tick_timer += tuning.spell_ground_tick
            if zone.time_left > 0:
                active.append(zone)
        self._elemental_grounds = active

    def _upgrade_increment_text(self, stat: str) -> str:
        """只给数值，属性名由选项标签提供，避免出现“伤害 +4%伤害”这类重复。

        数值直接从 UPGRADE_INCREMENTS 推导，避免文案与实际生效值对不上。
        """
        value = UPGRADE_INCREMENTS.get(stat)
        if value is None:
            return "?"
        if stat == "dodge_cooldown":
            return f"{abs(value):.2f}秒"
        if stat == "max_health":
            return f"{value:.0f}"
        return f"{abs(value):.1%}".replace(".0%", "%")

    def _stat_current_text(self, stat: str) -> str:
        """等级提升卡第三行：这一项现在是多少（让玩家知道自己叠到哪了）。"""
        if stat == "heal":
            return f"生命 {self._player.health:.0f}/{self._player.max_health:.0f}"
        value = float(self._run_stats.get(stat, 0.0))
        if stat == "dodge_cooldown":
            # 与 _update_player 的冷却回复系数保持一致
            return f"当前恢复 ×{1.0 + abs(value) * 10.0:.1f}"
        if stat == "max_health":
            return f"当前 +{value:.0f}"
        return f"当前 {value:+.1%}".replace("+.0%", "%")

    def _blit_text(
        self,
        surface: pygame.Surface,
        text: str,
        position: tuple[int, int],
        *,
        small: bool = False,
        center: bool = False,
        max_width: int | None = None,
        color_override: tuple[int, int, int] | None = None,
    ) -> None:
        font = self._small_font if small else self._font
        assert font is not None
        color = color_override or (230, 225, 213)
        image = font.render(self._fit_text(font, text, max_width), False, color)
        if center:
            # 字体 surface 的上下留白不对称，按墨迹外框居中才是视觉居中
            ink = image.get_bounding_rect()
            rect = image.get_rect(topleft=(position[0] - ink.centerx,
                                           position[1] - ink.centery))
        else:
            rect = image.get_rect(topleft=position)
        surface.blit(image, rect)

    def _blit_text_in_row(
        self,
        surface: pygame.Surface,
        text: str,
        rect: pygame.Rect,
        *,
        small: bool = True,
        max_width: int | None = None,
        color_override: tuple[int, int, int] | None = None,
    ) -> None:
        """左对齐、但**按墨迹垂直居中**：和右侧取值框里的字对齐到同一条基线。

        直接用 `_blit_text(x, rect.y)` 的话，字体 surface 上下的留白不对称，
        标签看起来比右侧取值偏低，行内还会被 1px 边框压到笔画。
        """
        font = self._small_font if small else self._font
        assert font is not None
        color = color_override or (230, 225, 213)
        image = font.render(self._fit_text(font, text, max_width), False, color)
        ink = image.get_bounding_rect()
        surface.blit(image, (rect.x - ink.x, rect.centery - ink.centery))

    def _blit_text_in_box(
        self,
        surface: pygame.Surface,
        text: str,
        box: pygame.Rect,
        *,
        small: bool = True,
        padding: int = 2,
        color_override: tuple[int, int, int] | None = None,
    ) -> None:
        """在方框里做真正的水平+垂直居中（按墨迹外框，方框内边距 padding）。

        之前各处用「rect.centerx + 手写 y」凑位置，字号一变就偏上/偏下，
        方格里的文字看起来全都不居中 —— 统一走这个函数。
        """
        font = self._small_font if small else self._font
        assert font is not None
        color = color_override or (230, 225, 213)
        image = font.render(self._fit_text(font, text, box.width - padding * 2),
                            False, color)
        ink = image.get_bounding_rect()
        offset_x = box.x + (box.width - ink.width) // 2 - ink.x
        offset_y = box.y + (box.height - ink.height) // 2 - ink.y
        surface.blit(image, (offset_x, offset_y))


@dataclass(slots=True)
class DamageNumber:
    """飘字伤害数字：§11.7 的「伤害数字密度」设置控制它的数量。"""

    position: pygame.Vector2
    value: float
    critical: bool = False
    time_left: float = 0.55
    total: float = 0.55

    def update(self, dt: float) -> None:
        self.time_left -= dt
        self.position.y -= 26 * dt

    def draw(self, surface: pygame.Surface) -> None:
        if self.time_left <= 0:
            return
        text = str(int(round(self.value)))
        color = HUD_LAYOUT.GOLD if self.critical else HUD_LAYOUT.TEXT
        x = round(self.position.x)
        y = round(self.position.y)
        # 1px 深色描边保证在任何地板上都读得出来
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            pygame.draw.circle(surface, HUD_LAYOUT.INK, (x + dx, y + dy), 1)
        font = pygame.font.Font(None, 12)
        glyph = font.render(text, False, color)
        surface.blit(glyph, (x - glyph.get_width() // 2, y - glyph.get_height() // 2))


# 元素附着 / 元素反应的小字飘标签：玩家要求「附着到怪身上时用小字写出对应附着，
# 展示一会儿就消失；有元素反应时也写对应反应」。
ELEMENT_STATUS_LABELS: dict[str, str] = {
    "burning": "燃烧", "poison": "中毒", "ice": "冻结", "wet": "潮湿",
    "conductive": "感电", "metalized": "金属化", "arcane": "奥术", "corroded": "腐蚀",
}
ELEMENT_STATUS_COLORS: dict[str, tuple[int, int, int]] = {
    "burning": (255, 137, 64), "poison": (147, 230, 106), "ice": (151, 229, 255),
    "wet": (110, 190, 240), "conductive": (255, 226, 102), "metalized": (203, 211, 222),
    "arcane": (208, 134, 255), "corroded": (185, 255, 94),
}
REACTION_LABELS: dict[str, str] = {
    "conductive": "感电", "overload": "过载", "steam": "蒸汽爆发", "blast": "燃爆",
    "frost": "结霜", "corrode_conductive": "腐蚀导电", "melt": "融解",
    "vaporize": "汽化", "shatter": "碎冰",
}
FLOAT_LABEL_TIME = 0.85          # 小字标签停留时间
FLOAT_LABEL_INTERVAL = 0.5       # 同一只怪同一种附着的最小重发间隔（防刷屏）

@dataclass(slots=True)
class FloatingLabel:
    """元素附着 / 元素反应的小字飘标签：向上飘一点、淡出后自行消失。

    为什么不用 DamageNumber：数字用的是 `pygame.font.Font(None, 12)`（无汉字），
    而这些标签是中文（燃烧 / 感电 / 蒸汽爆发…），必须用项目的中文字体。
    """

    position: pygame.Vector2
    text: str
    color: tuple[int, int, int]
    time_left: float = FLOAT_LABEL_TIME
    total: float = FLOAT_LABEL_TIME

    def update(self, dt: float) -> None:
        self.time_left -= dt
        self.position.y -= 18 * dt

    def draw(self, surface: pygame.Surface, font: pygame.font.Font) -> None:
        if self.time_left <= 0:
            return
        # 后半段逐渐淡出（用 alpha 而不是直接消失，读起来不突兀）
        ratio = max(0.0, min(1.0, self.time_left / max(0.01, self.total)))
        glyph = font.render(self.text, False, self.color)
        alpha = int(255 * min(1.0, ratio * 1.6))
        glyph.set_alpha(alpha)
        ink = glyph.get_bounding_rect()
        x = round(self.position.x) - ink.centerx
        y = round(self.position.y) - ink.centery
        # 1px 深色描边：混战里小字也要读得出来
        shadow = font.render(self.text, False, HUD_LAYOUT.INK)
        shadow.set_alpha(alpha)
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            surface.blit(shadow, (x + dx, y + dy))
        surface.blit(glyph, (x, y))


@dataclass(slots=True)
class DamageEvent:
    source_id: str
    amount: float
    critical: bool
    damage_type: str


# 附录 H6：元素反应统一做「符号提示 → 命中闪 → 范围传播 → 残留退场」四段
# 提案 §5 的演出口径：主爆发 0.25–0.45s、残留 0.5–1.2s、强闪 ≤1 帧
REACTION_SYMBOL_TIME = 0.12     # 符号提示
REACTION_FLASH_TIME = 0.05      # 命中闪（≤1 帧多一点，不超过 0.08s）
REACTION_SPREAD_TIME = 0.26     # 范围传播（主爆发 0.25–0.45s）
REACTION_RESIDUE_TIME = 1.10    # 残留退场（0.5–1.2s）
# 连锁上限与伤害衰减（提案 §5：最多 3 跳、100%/65%/40%）
CHAIN_MAX_JUMPS = 2
CHAIN_DAMAGE_DECAY = (1.0, 0.65, 0.40)


@dataclass(slots=True)
class ReactionBurst:
    """一次元素反应的视觉表现（四段式，不含伤害逻辑）。"""

    position: pygame.Vector2
    element: str
    radius: int = 26
    elapsed: float = 0.0
    # 残留：只有爆燃/腐蚀这类会在地面留下痕迹
    leaves_residue: bool = False
    residue_element: str = "poison"
    # 粒子：位置偏移 + 速度 + 尺寸（构造时按位置确定性生成，不依赖随机源）
    particles: list[tuple[float, float, float, float, int]] = field(default_factory=list)
    # 反应种类决定形状语言（美术清单 §5：七种反应不能只换颜色）
    # arc=电弧跳链 / hex=六角薄冰 / cross=橙色十字 / shards=六片冰晶 /
    # corrode=绿雾黄线 / steam=蒸汽柱 / fold=紫菱框
    shape: str = "ring"
    # 连锁目标位置（最多 3 条连线，清单 §5 明确限制）
    links: list[pygame.Vector2] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.particles:
            return
        seed = int(abs(self.position.x) * 7 + abs(self.position.y) * 13) + len(self.element) * 5
        count = 12      # 提案 §5：单次 6–14 粒子
        for index in range(count):
            angle = (index / count) * 6.28318 + (seed % 17) / 17.0
            # 速度要够大，粒子才会飞出扩散环，玩家才看得见（试玩反馈）
            speed = 48 + ((seed >> (index % 5)) % 30)
            self.particles.append((0.0, 0.0, __import__("math").cos(angle) * speed,
                                   __import__("math").sin(angle) * speed,
                                   1 if index % 3 else 2))

    @property
    def total_time(self) -> float:
        return REACTION_RESIDUE_TIME if self.leaves_residue else (
            REACTION_SYMBOL_TIME + REACTION_FLASH_TIME + REACTION_SPREAD_TIME)

    def update(self, dt: float) -> bool:
        self.elapsed += dt
        return self.elapsed < self.total_time

    def draw(self, surface: pygame.Surface) -> None:
        color = ELEMENT_COLORS.get(self.element, HUD_LAYOUT.CYAN)
        cx, cy = round(self.position.x), round(self.position.y)
        t = self.elapsed
        # 粒子从命中闪那一刻开始飞散，并一直飞到整段结束：
        # 只画在 0.24s 的传播段里，玩家几乎看不到（试玩反馈）。
        particle_time = max(0.0, t - REACTION_SYMBOL_TIME)
        # --- 第一段：符号提示（元素符号在目标上方闪一下）---
        if t < REACTION_SYMBOL_TIME:
            Enemy._draw_element_symbol(surface, self.element, cx - 4, cy - self.radius - 8,
                                       color)
            return
        t -= REACTION_SYMBOL_TIME
        # --- 第二段：命中闪（短促白环）---
        if t < REACTION_FLASH_TIME:
            pygame.draw.circle(surface, (255, 255, 255), (cx, cy), 5, 1)
            self._draw_particles(surface, cx, cy, color, particle_time)
            return
        t -= REACTION_FLASH_TIME
        # --- 第三段：范围传播（按反应种类换形状语言）---
        if t < REACTION_SPREAD_TIME:
            progress = t / REACTION_SPREAD_TIME
            self._draw_shape(surface, cx, cy, color, progress)
            self._draw_particles(surface, cx, cy, color, particle_time)
            return
        # --- 第四段：残留退场（低亮度边缘，不做成爆炸高亮）---
        self._draw_particles(surface, cx, cy, color, particle_time)
        if self.leaves_residue:
            t -= REACTION_SPREAD_TIME
            fade = max(0.0, 1.0 - t / REACTION_RESIDUE_TIME)
            dim = tuple(round(channel * 0.45 * fade) for channel in color)
            if any(dim):
                pygame.draw.circle(surface, dim, (cx, cy), max(2, self.radius - 6), 1)
                for step in range(6):
                    angle = step / 6 * 6.28318
                    px = cx + int(self.radius * 0.55 * math.cos(angle))
                    py = cy + int(self.radius * 0.55 * math.sin(angle))
                    surface.set_at((px, py), dim)

    def _draw_shape(self, surface: pygame.Surface, cx: int, cy: int,
                    color: tuple[int, int, int], progress: float) -> None:
        """七种反应各自的形状语言（美术清单 §5）。"""
        radius = max(3, round(self.radius * progress))
        if self.shape == "arc":
            # 导电：水环先亮 → 黄色电弧跳到每个连锁目标
            pygame.draw.circle(surface, (100, 191, 255), (cx, cy), radius, 1)
            self._draw_links(surface, cx, cy, (255, 226, 102), progress, zigzag=True)
            pygame.draw.circle(surface, (255, 255, 210), (cx, cy), max(2, radius - 4), 1)
            return
        if self.shape == "hex":
            # 结霜：六角薄冰 + 边缘四枚短冰刺
            points = [(cx + math.cos(math.pi / 3 * step) * radius,
                       cy + math.sin(math.pi / 3 * step) * radius) for step in range(6)]
            pygame.draw.polygon(surface, (190, 240, 255), points, 1)
            for step in (0, 1, 3, 4):
                angle = math.pi / 3 * step
                inner = (cx + math.cos(angle) * radius * 0.82,
                         cy + math.sin(angle) * radius * 0.82)
                outer = (cx + math.cos(angle) * (radius + 4),
                         cy + math.sin(angle) * (radius + 4))
                pygame.draw.line(surface, (226, 248, 255), inner, outer, 1)
            return
        if self.shape == "cross":
            # 爆燃：橙色十字爆开（爆发帧很短，不做成大爆炸高亮）
            arm = max(3, radius)
            pygame.draw.line(surface, (255, 148, 72), (cx - arm, cy), (cx + arm, cy), 2)
            pygame.draw.line(surface, (255, 148, 72), (cx, cy - arm), (cx, cy + arm), 2)
            pygame.draw.circle(surface, (132, 192, 75), (cx, cy), max(2, arm // 2), 1)
            return
        if self.shape == "shards":
            # 碎冰：六片冰晶外飞 + 范围边界刻线
            pygame.draw.circle(surface, (167, 236, 255), (cx, cy), radius, 1)
            for step in range(6):
                angle = math.tau * step / 6 + progress
                dist = radius * 0.9
                px = cx + math.cos(angle) * dist
                py = cy + math.sin(angle) * dist
                pygame.draw.polygon(surface, (226, 248, 255),
                                    [(px, py - 2), (px + 2, py), (px, py + 2), (px - 2, py)])
            return
        if self.shape == "corrode":
            # 腐蚀导电：绿雾底环 + 黄线沿湿润/中毒目标跳链（黄弧只闪 2 帧）
            pygame.draw.circle(surface, (124, 224, 115), (cx, cy), radius, 1)
            if int(self.elapsed * 60) % 6 < 2:
                self._draw_links(surface, cx, cy, (255, 240, 140), progress, zigzag=True)
            return
        if self.shape == "steam":
            # 蒸汽爆发：白青蒸汽柱 + 只出现一帧的橙色冲击环
            height = round(self.radius * 1.4 * progress)
            for offset in (-3, 0, 3):
                pygame.draw.line(surface, (226, 248, 255),
                                 (cx + offset, cy), (cx + offset, cy - height), 2)
            if progress < 0.25:
                pygame.draw.circle(surface, (255, 148, 72), (cx, cy), radius, 1)
            return
        if self.shape == "fold":
            # 折叠扩散：紫色菱形框住核心，四角复制弱化元素符
            points = [(cx, cy - radius), (cx + radius, cy), (cx, cy + radius),
                      (cx - radius, cy)]
            pygame.draw.polygon(surface, (205, 141, 255), points, 1)
            for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
                px = cx + dx * radius
                py = cy + dy * radius
                pygame.draw.rect(surface, (176, 120, 230), (px - 1, py - 1, 3, 3))
            return
        # 默认：扩张双环（旧版表现）
        pygame.draw.circle(surface, color, (cx, cy), radius, 2)
        pygame.draw.circle(surface, HUD_LAYOUT.INK, (cx, cy), max(2, radius - 3), 1)

    def _draw_links(self, surface: pygame.Surface, cx: int, cy: int,
                    color: tuple[int, int, int], progress: float,
                    zigzag: bool = False) -> None:
        """连锁线：最多 3 条（美术清单 §5 的硬限制）。"""
        for target in self.links[:3]:
            tx, ty = round(target.x), round(target.y)
            if not zigzag:
                pygame.draw.line(surface, color, (cx, cy), (tx, ty), 1)
                continue
            # 折线电弧：中点偏移一个随 progress 抖动的量
            mx = (cx + tx) // 2
            my = (cy + ty) // 2
            wobble = round(4 * math.sin(progress * 24 + cx))
            pygame.draw.lines(surface, color, False,
                              [(cx, cy), (mx + wobble, my - wobble), (tx, ty)], 1)
            pygame.draw.rect(surface, color, (tx - 1, ty - 1, 3, 3))

    PARTICLE_TRAVEL_TIME = 0.34   # 粒子飞散到最远的用时
    PARTICLE_FADE_TIME = 0.52     # 从命中闪算起，粒子彻底淡出的用时

    def _draw_particles(self, surface: pygame.Surface, cx: int, cy: int,
                        color: tuple[int, int, int], travel_time: float) -> None:
        """四散粒子：按真实时间飞行，带一格拖尾，确保 1px 粒子也能被看见。"""
        if travel_time <= 0.0 or travel_time >= self.PARTICLE_FADE_TIME:
            return
        travel = min(travel_time, self.PARTICLE_TRAVEL_TIME)
        fade = max(0.0, 1.0 - travel_time / self.PARTICLE_FADE_TIME)
        for _px, _py, vx, vy, size in self.particles:
            x = round(cx + vx * travel)
            y = round(cy + vy * travel)
            # 刚出现时接近白色（元素色提亮），之后回落到元素本色再变暗
            tint = tuple(max(0, min(255, round(channel * (0.55 + 0.75 * fade)
                                               + 90 * max(0.0, fade - 0.65))))
                         for channel in color)
            trail = tuple(round(channel * 0.55 * fade) for channel in color)
            pygame.draw.rect(surface, tint, (x, y, size, size))
            if any(trail):
                surface.set_at((round(x - vx * 0.030), round(y - vy * 0.030)), trail)


@dataclass(slots=True)
class HitSpark:
    """§3 命中反馈：按弹体种类的不同火花，寿命很短（不参与伤害计算）。

    提案 §16.2：元素命中优先用 `hit_{element}_*.png` 分帧贴图，
    缺图时退回程序化火花（不会因为缺素材就什么都不画）。
    """

    position: pygame.Vector2
    style: str = "cross"
    color: tuple[int, int, int] = (218, 157, 255)
    time_left: float = 0.14
    total_time: float = 0.14
    element: str = ""
    # 美术清单 §17：区域受击碎屑素材（铁屑火星 / 水滴冰晶 / 孢子裂片）
    region_sprite: pygame.Surface | None = None

    def draw(self, surface: pygame.Surface) -> None:
        progress = 1.0 - max(0.0, self.time_left) / self.total_time
        cx, cy = round(self.position.x), round(self.position.y)
        if self.region_sprite is not None:
            sprite = self.region_sprite
            if progress < 0.75:
                surface.blit(sprite, sprite.get_rect(center=(cx, cy)))
            return
        if self.element:
            frames = hit_effect_frames(self.element)
            if frames:
                index = min(len(frames) - 1, int(progress * len(frames)))
                surface.blit(frames[index], frames[index].get_rect(center=(cx, cy)))
                return
        spread = 2 + round(3 * progress)
        if progress > 0.75:
            return
        if self.style == "cross":
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                pygame.draw.line(surface, self.color, (cx, cy),
                                 (cx + dx * spread, cy + dy * spread), 1)
        elif self.style == "ring":
            pygame.draw.circle(surface, self.color, (cx, cy), spread, 1)
            if progress < 0.5:
                pygame.draw.rect(surface, self.color,
                                 pygame.Rect(cx - spread + 1, cy - spread + 1,
                                             (spread - 1) * 2, (spread - 1) * 2), 1)
        elif self.style == "shards":
            for dx, dy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
                surface.set_at((cx + dx * spread, cy + dy * spread), self.color)
        elif self.style == "star":
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                surface.set_at((cx + dx * spread, cy + dy * spread), self.color)
            pygame.draw.rect(surface, self.color, pygame.Rect(cx - 1, cy - 1, 2, 2))
        else:  # spark：默认两像素亮点
            surface.set_at((cx, cy), self.color)
            surface.set_at((cx + 1, cy - 1), self.color)


@dataclass(slots=True)
class ExplosionBurst:
    """大招落地的爆炸：核心闪白 → 双层冲击波 → 飞散碎片 → 地面焦痕。

    苍穹裁决原来只是复用 0.16 秒的 ImpactPulse 细圆环，玩家反馈"特效太弱"，
    这里给足四段：闪光在 0.06 秒内爆开、冲击波外扩到 1.6 倍半径、
    碎片带重力抛物、残焰再烧 0.3 秒。
    """

    position: pygame.Vector2
    radius: int = 24
    color: tuple[int, int, int] = SUMMON_SPECIAL_COLOR
    elapsed: float = 0.0
    total_time: float = 0.62
    # (速度方向角度, 速度, 尺寸)：确定性生成，不吃随机源
    particles: list[tuple[float, float, int]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.particles:
            return
        seed = int(abs(self.position.x) * 11 + abs(self.position.y) * 17)
        for index in range(20):
            angle = math.tau * index / 20 + (seed % 13) / 13.0
            speed = 74 + ((seed >> (index % 5)) % 52)
            self.particles.append((angle, speed, 2 if index % 3 == 0 else 1))

    def update(self, dt: float) -> bool:
        self.elapsed += dt
        return self.elapsed < self.total_time

    def draw(self, surface: pygame.Surface) -> None:
        cx, cy = round(self.position.x), round(self.position.y)
        t = self.elapsed
        # 1) 核心闪白（0–0.08s）：实心白核 + 六向尖刺
        if t < 0.08:
            k = 1.0 - t / 0.08
            core = max(2, round(self.radius * (0.35 + 0.5 * k)))
            pygame.draw.circle(surface, (255, 255, 240), (cx, cy), core)
            pygame.draw.circle(surface, self.color, (cx, cy), core + 2, 1)
            for step in range(6):
                angle = math.tau * step / 6
                sx = round(cx + math.cos(angle) * (core + 8))
                sy = round(cy + math.sin(angle) * (core + 8))
                pygame.draw.line(surface, (255, 244, 210), (cx, cy), (sx, sy), 1)
        # 2) 双层冲击波（0.02–0.34s）
        if 0.02 <= t < 0.34:
            progress = (t - 0.02) / 0.32
            outer = max(3, round(self.radius * (0.5 + 1.1 * progress)))
            pygame.draw.circle(surface, self.color, (cx, cy), outer, 2)
            inner = max(2, round(outer * 0.62))
            pygame.draw.circle(surface, (255, 232, 190), (cx, cy), inner, 1)
        # 3) 飞散碎片（0–0.5s）：带重力，越飞越暗
        if t < 0.5:
            fade = 1.0 - t / 0.5
            gravity = 52.0 * t * t
            for angle, speed, size in self.particles:
                dist = speed * t
                px = round(cx + math.cos(angle) * dist)
                py = round(cy + math.sin(angle) * dist + gravity)
                if fade > 0.55:
                    tint = (255, 244, 214)
                else:
                    tint = tuple(max(0, min(255, round(channel * fade))) for channel in self.color)
                if any(tint):
                    pygame.draw.rect(surface, tint, (px, py, size, size))
        # 4) 地面焦痕 + 残焰（0.3–0.62s）
        if t >= 0.3:
            fade = 1.0 - (t - 0.3) / (self.total_time - 0.3)
            if fade > 0:
                ring = max(3, round(self.radius * 0.55))
                ash = tuple(max(0, round(channel * 0.4 * fade)) for channel in self.color)
                if any(ash):
                    pygame.draw.circle(surface, ash, (cx, cy), ring, 1)
                    for step in range(8):
                        angle = math.tau * step / 8
                        px = round(cx + math.cos(angle) * ring)
                        py = round(cy + math.sin(angle) * ring)
                        surface.set_at((px, py), ash)


@dataclass(slots=True)
class ImpactPulse:
    position: pygame.Vector2
    time_left: float = 0.16
    max_radius: int = 22
    color: tuple[int, int, int] = (218, 157, 255)

    def draw(self, surface: pygame.Surface) -> None:
        progress = 1.0 - self.time_left / 0.16
        radius = max(2, round(3 + (self.max_radius - 3) * progress))
        pygame.draw.circle(surface, self.color,
                           (round(self.position.x), round(self.position.y)), radius, 1)


@dataclass(slots=True)
class CorrosionZone:
    position: pygame.Vector2
    time_left: float = 2.0
    tick_timer: float = 0.5
    radius: int = 30

    def draw(self, surface: pygame.Surface) -> None:
        pygame.draw.circle(surface, (132, 192, 75),
                           (round(self.position.x), round(self.position.y)), self.radius, 1)


@dataclass(slots=True)
class OverloadField:
    position: pygame.Vector2
    damage: float
    time_left: float = 2.0
    tick_timer: float = 0.5
    radius: int = 26

    def draw(self, surface: pygame.Surface) -> None:
        pygame.draw.circle(surface, (255, 226, 107),
                           (round(self.position.x), round(self.position.y)), self.radius, 1)


@dataclass(slots=True)
class Drop:
    position: pygame.Vector2
    kind: str
    amount: int
    time_left: float = 5.0
    pickup_radius: float = 10.0
    magnet_radius: float = 48.0
    magnet_speed: float = 110.0
    item_id: str = ""
    age: float = 0.0

    def draw(self, surface: pygame.Surface, icon: pygame.Surface | None = None) -> None:
        """掉落物：有贴图就画贴图 + 亮光；没有则退回形状色块。"""
        color = ((110, 214, 240) if self.kind == "experience" else
                 (204, 126, 255) if self.kind == "item" else
                 (255, 100, 205) if self.kind == "material" else
                 (255, 200, 87) if self.kind == "weapon" else (246, 192, 75))
        if icon is not None:
            # 亮光：外圈一层半透明光晕 + 1px 高亮描边，便于在一堆掉落里辨认
            glow = pygame.Surface((icon.get_width() + 8, icon.get_height() + 8),
                                  pygame.SRCALPHA)
            pygame.draw.circle(glow, (*color, 60),
                               (glow.get_width() // 2, glow.get_height() // 2),
                               icon.get_width() // 2 + 3)
            rect = icon.get_rect(center=(round(self.position.x), round(self.position.y)))
            surface.blit(glow, glow.get_rect(center=rect.center))
            surface.blit(icon, rect)
            pygame.draw.rect(surface, color, rect.inflate(2, 2), 1)
            return
        # 附录 H7：掉落物统一在脚下上下浮动 1px、周期 0.6 秒
        bob = 1 if int(self.age * 3.3) % 2 else 0
        px = round(self.position.x)
        py = round(self.position.y) - bob
        if self.kind == "experience":
            # 经验：青色六角碎片 4x4
            pygame.draw.polygon(surface, HUD_LAYOUT.XP,
                                ((px, py - 2), (px + 2, py - 1), (px + 2, py + 1),
                                 (px, py + 2), (px - 2, py + 1), (px - 2, py - 1)))
        elif self.kind == "gold":
            # 金币：金色齿币 5x5（固定圆形币齿剪影）
            pygame.draw.circle(surface, HUD_LAYOUT.COIN, (px, py), 3)
            pygame.draw.circle(surface, HUD_LAYOUT.INK, (px, py), 3, 1)
            surface.set_at((px, py), HUD_LAYOUT.GOLD)
        elif self.kind == "material":
            # 特殊材料：洋红外框菱晶 8x8
            pts = ((px, py - 4), (px + 4, py), (px, py + 4), (px - 4, py))
            pygame.draw.polygon(surface, HUD_LAYOUT.INK, pts)
            pygame.draw.polygon(surface, HUD_LAYOUT.MAGENTA, pts, 1)
            pygame.draw.polygon(surface, color,
                                ((px, py - 2), (px + 2, py), (px, py + 2), (px - 2, py)))
        elif self.kind == "weapon":
            # 武器：炉金方匣 7x7（可辨认的武器剪影框）
            rect = pygame.Rect(px - 3, py - 3, 7, 7)
            pygame.draw.rect(surface, HUD_LAYOUT.INK, rect)
            pygame.draw.rect(surface, HUD_LAYOUT.GOLD, rect, 1)
            pygame.draw.line(surface, HUD_LAYOUT.GOLD, (px - 1, py + 2), (px + 2, py - 2), 1)
        else:
            # 普通道具：紫边方匣 7x7
            rect = pygame.Rect(px - 3, py - 3, 7, 7)
            pygame.draw.rect(surface, HUD_LAYOUT.INK, rect)
            pygame.draw.rect(surface, HUD_LAYOUT.MAGENTA, rect, 1)
            pygame.draw.rect(surface, color, (px - 1, py - 1, 3, 3))
        if self.time_left < 1.5 and int(self.time_left * 8) % 2 == 0:
            pygame.draw.rect(surface, (255, 255, 255), (round(self.position.x - 3), round(self.position.y - 3), 7, 7), 1)


@dataclass(slots=True)
class ElementStatus:
    stacks: int
    time_left: float
    tick_damage: float = 0.0
    tick_timer: float = 1.0


# 提案 §14.3：最终首领三个阶段各自的循环组合
# 封印外壳（100–70%）：直线激光扫射 → 环形脉冲；守卫出场 → 核心亮点开放
# 过载机体（70–35%）：机械臂砸击 → 追踪弹三连；安全扇区轮换 → 窄激光
# 裂界展开（35–0%）：元素节点 → 地面脉冲 → 折线突进
BOSS_FINAL_PHASE_COMBOS: dict[int, tuple[tuple[str, ...], ...]] = {
    0: (("aimed", "burst"), ("charge", "slam")),
    1: (("slam", "homing"), ("burst", "aimed")),
    2: (("homing", "burst", "charge"), ("slam", "aimed", "charge")),
}
# 提案 §14.2 / §14.3：每个首领有**两套循环**（每套 2–3 招），
# 一轮打完随机换另一套，且不能连着用同一套 —— 玩家要看得出「换招了」。
BOSS_COMBOS: dict[str, tuple[tuple[str, ...], ...]] = {
    # 熔炉守卫：A 双锤砸地→喷火；B 横扫→跳砸
    "boss_furnace": (("slam", "aimed"), ("burst", "slam")),
    # 潮汐贤者：A 水弹三连→冰矢横扫；B 水环→冰柱夹击
    "boss_tide": (("aimed", "burst"), ("homing", "slam")),
    # 蜂巢主脑：A 方向标记→扇射→蜂群冲；B 巢核护卫→扇射
    "boss_hive": (("aimed", "burst", "charge"), ("homing", "burst")),
    # 镜界剑士：三连（斜冲剑气→横斩→反射姿态）
    "boss_mirror": (("charge", "burst", "aimed"), ("aimed", "charge")),
    # 最终首领：按阶段给不同循环（封印外壳 / 过载机体 / 裂界展开）
    "boss_final": (("burst", "slam", "aimed"), ("homing", "charge", "burst")),
}
# 前摇之外，套内每招之间的短间隔与「整套打完」的破绽窗口（提案 §14.1/14.2）
BOSS_COMBO_GAP = 0.7
BOSS_COMBO_BREAK = 1.2
# 各首领的站位偏好（提案 §14.2：潮汐悬浮绕场、剑士贴身切入、蜂巢边缘迁移）
BOSS_PREFERRED_RANGE: dict[str, tuple[float, float]] = {
    "boss_furnace": (96.0, 150.0),
    "boss_tide": (120.0, 180.0),
    "boss_hive": (110.0, 170.0),
    "boss_mirror": (70.0, 120.0),
    "boss_final": (100.0, 160.0),
}


@dataclass(slots=True)
class Enemy:
    x: float
    y: float
    health: float = 30.0
    radius: int = 7
    speed: float = 18.0
    knockback_velocity: pygame.Vector2 = field(default_factory=pygame.Vector2)
    hit_flash: float = 0.0
    hit_stun: float = 0.0
    kind: str = "swarm"
    is_boss: bool = False
    # 首领专属精灵键（boss_furnace / boss_tide / boss_hive / boss_mirror / boss_final）
    boss_sprite: str = ""
    # 动画计时（§7 状态帧用）
    anim_time: float = 0.0
    attack_cooldown: float = 1.5
    attack_windup: float = 0.0
    support_cooldown: float = 1.0
    facing: pygame.Vector2 = field(default_factory=lambda: pygame.Vector2(1, 0))
    base_speed: float = field(init=False)
    max_health: float = field(init=False)
    dash_velocity: pygame.Vector2 = field(default_factory=pygame.Vector2)
    dash_active: bool = False
    target_x: float = 0.0
    target_y: float = 0.0
    slow_time: float = 0.0
    slow_factor: float = 1.0
    freeze_time: float = 0.0
    carried_value: int = 0
    # 收招窗口（提案 §16.1 的 recovery 状态）：招式放完后 >0，随时间递减
    recovery_time: float = 0.0
    # 首领的「场景造物」（策划案 §12）：nest 巢核 / pillar 冰柱 / clone 镜像剑士
    boss_add: str = ""
    add_life: float = 0.0
    # 首领易伤窗口（击破巢核/融掉冰柱后短暂受伤加成）
    vulnerable_time: float = 0.0
    # 潮汐贤者「冰柱成环」护盾：环完整时减伤（策划案 §12）
    ring_shield: bool = False
    # 最后一次命中它的元素（判断「火融」这类条件破防用）
    last_hit_element: str = ""
    # 提案 §13.8.2 冷透镜：破绽标记剩余时间（期间玩家伤害 +5%）
    weak_point_time: float = 0.0
    # 最终首领阶段二：安全扇区刚轮换（由 app 取走并生成一次扇区判定）
    sector_trigger: bool = False
    # 孵化囊待生成的幼体数量（由 Enemy.update 记，app 负责真正生成）
    spawn_pending: int = 0
    # 增益旗手的插旗剩余时间（>0 时强化锥形内盟友）
    rally_time: float = 0.0
    affixes: tuple[str, ...] = ()   # 词缀 id（见 ENEMY_AFFIXES），空表示普通怪
    shield_time: float = 0.0        # 持盾者/结界卫士的护盾剩余时间
    burrowed: bool = False          # 潜地兽是否在潜地
    burrow_time: float = 0.0
    element_statuses: dict[str, ElementStatus] = field(default_factory=dict)
    reaction_cooldowns: dict[str, float] = field(default_factory=dict)
    # §13 精英登场：0.6 秒的「暗影剪影 → 核心点亮 → 护甲闭合 → 地面金环」
    spawn_anim: float = 0.0
    # 卡墙检测：一段时间内没有靠近玩家，就强制绕行一小段（见 Enemy.update）
    stuck_time: float = 0.0
    detour_time: float = 0.0
    detour_dir: pygame.Vector2 = field(default_factory=pygame.Vector2)
    # 绕柱子（nav.py）：A* 路径点、重算计时、上次规划的目标位置
    nav_path: list[pygame.Vector2] = field(default_factory=list)
    nav_timer: float = 0.0
    nav_goal: pygame.Vector2 = field(default_factory=pygame.Vector2)
    # 攻击频率倍率：由战斗序号决定，硬上限 +8%（提案 §2）
    attack_rate: float = 1.0
    # ---- 首领专用：招式循环（以前 is_boss 的怪没有任何攻击逻辑，只会站着）----
    boss_state: str = "stalk"        # stalk / windup / recover
    boss_timer: float = 1.1          # 距下一次出手的时间
    boss_windup: float = 0.0         # 蓄力剩余时间
    boss_ability: int = 0            # 本轮招式下标（镜像到预警图形）
    boss_ability_name: str = ""      # 招式名（HUD/预警用）
    # 提案 §14.2：当前使用第几套循环 / 套内第几招 / 上一套（避免连用同一套）
    boss_combo_index: int = 0
    boss_step: int = 0
    boss_last_combo: int = -1
    # 待生成的首领造物（由 app 在下一帧真正实例化）
    spawn_adds: list[tuple[str, float, float]] = field(default_factory=list)
    boss_adds_spawned: bool = False
    # 过热硬直剩余时间（熔炉守卫被破坏管线后）
    boss_stun: float = 0.0
    # 最终首领三阶段机制状态（策划案 §12）
    core_weak_point: bool = False
    core_weak_point_timer: float = 0.0
    safe_sector_angle: float = 0.0
    safe_sector_timer: float = 0.0
    element_node_index: int = 0
    element_node_timer: float = 0.0
    # 元素节点当前要求的元素（由 app 在亮起时写入）
    element_node_element: str = ""
    boss_phase: int = 0              # 阶段 0/1/2，血量越低节奏越快
    # 阶段切换过场剩余时间：> 0 时首领身上叠一圈金色冲击环（App 每帧读取并画）
    phase_change_flash: float = 0.0
    boss_charge: bool = False        # 冲锋进行中
    boss_charge_time: float = 0.0
    boss_dodge_cooldown: float = 0.0  # 见弹侧闪的冷却
    # 蓄力完成后置位，由 GameApp 结算伤害（敌人类拿不到玩家引用）
    strike_ready: bool = False
    # 屏障词缀的护盾周期计时
    barrier_timer: float = 6.0
    # 召唤/分裂出来的敌人：只继承 10% 经验且不掉金币（提案 §3）
    summoned: bool = False

    def __post_init__(self) -> None:
        if self.affixes and not self.is_boss:
            self.spawn_anim = ELITE_SPAWN_ANIM
        for affix in self.affixes:
            if affix == "swift":
                self.speed *= 1.6
                self.health *= 0.8
            elif affix == "armored":
                self.health *= 1.8
                self.speed *= 0.75
            elif affix == "splitter":
                self.health *= 0.85          # 死后还会分裂，本体略脆
            elif affix == "barrier":
                self.health *= 0.9           # 护盾占一部分血量
            elif affix == "blazing":
                self.speed *= 0.95
            elif affix == "hunter":
                self.speed *= 1.15
        self.base_speed = self.speed
        self.max_health = self.health

    @property
    def position(self) -> pygame.Vector2:
        return pygame.Vector2(self.x, self.y)

    def trigger_element_node_stun(self, element: str) -> bool:
        """元素节点被对应元素命中 → 首领瘫痪 3 秒（策划案 §12 阶段三）。"""
        if not self.is_boss or self.boss_sprite != "boss_final":
            return False
        if self.boss_phase != 2 or not self.element_node_element:
            return False
        if element != self.element_node_element:
            return False
        self.element_node_element = ""
        self.element_node_timer = 6.0
        self.boss_state = "stun"
        self.boss_stun = 3.0
        return True

    def apply_element(
        self,
        element: str,
        duration: float,
        stacks: int = 1,
        max_stacks: int = 1,
        tick_damage: float = 0.0,
    ) -> None:
        current = self.element_statuses.get(element)
        if current is None:
            self.element_statuses[element] = ElementStatus(min(stacks, max_stacks), duration, tick_damage)
        else:
            current.stacks = min(max_stacks, current.stacks + stacks)
            current.time_left = max(current.time_left, duration)
            current.tick_damage = max(current.tick_damage, tick_damage)

    def has_element(self, element: str) -> bool:
        return element in self.element_statuses

    def apply_freeze(self, duration: float) -> None:
        if self.is_boss:
            if self.slow_time <= 0:
                self.slow_factor = 1.0
            self.slow_time = max(self.slow_time, 2.0)
            self.slow_factor = min(self.slow_factor, 0.85)
        else:
            self.freeze_time = max(self.freeze_time, duration)


    # 提案 §14.4：可躲高伤招的预警 —— 小首领 ≥0.55s、最终首领 ≥0.65s。
    # （普通敌人仍按玩家要求保持更快的预警；首领这条是硬性公平性要求。）
    BOSS_WINDUP_TIME = 0.55         # 小首领蓄力（预警）
    BOSS_WINDUP_FINAL = 0.65        # 最终首领蓄力（预警）
    # 提案 §14.1：每套组合结束给 0.9–1.4 秒明确输出窗口
    BOSS_RECOVER_TIME = 0.95        # 攻击后的低压窗口（玩家反馈出招太慢）
    # boss_sprite → 招式循环（每招都能用「弹体 / 地面预警」表达）
    def boss_rotation(self) -> tuple[str, ...]:
        """当前这一套循环的招式序列（兼容旧调用）。"""
        combos = self.boss_combos()
        index = min(self.boss_combo_index, len(combos) - 1) if combos else 0
        return combos[index] if combos else ("burst", "slam", "aimed")

    def boss_combos(self) -> tuple[tuple[str, ...], ...]:
        """当前可用循环。最终首领按阶段换（提案 §14.3：三阶段各有一套组合）。"""
        if self.boss_sprite == "boss_final":
            return BOSS_FINAL_PHASE_COMBOS[min(self.boss_phase, 2)]
        return BOSS_COMBOS.get(self.boss_sprite, (("burst", "slam", "aimed"),))

    def _update_boss(self, dt: float, player, room: "Room",
                     enemy_projectiles: list["EnemyProjectile"],
                     ground_strikes: list["GroundStrike"]) -> None:
        """首领招式循环：缓步压近 → 蓄力（画预警）→ 出手 → 0.6s 低压窗口。

        以前 is_boss 的敌人只会贴着玩家磨血，看起来就是站着不动；
        这里给它一套可读的招式：环形弹幕 / 三连点射 / 地面砸击 / 追踪弹 / 冲锋。
        血量每掉 1/3 进入下一阶段，出手间隔缩短。
        """
        ratio = self.health / max(1.0, self.max_health)
        previous_phase = self.boss_phase
        self.boss_phase = 0 if ratio > 0.66 else (1 if ratio > 0.33 else 2)
        # 阶段切换的过场：以前只有数值在变，玩家看不出「换题了」——
        # 现在切阶段时震一下屏、在首领脚下打一圈金色冲击环、并推一条提示。
        if self.boss_phase > previous_phase:
            self.phase_change_flash = 0.9
        # 策划案 §12：最终首领三阶段机制（亮点 / 安全扇区 / 元素节点）
        self._update_final_boss_mechanics(dt)
        # 策划案 §12：进入二阶段后召唤「场景造物」（巢核 / 冰柱 / 镜像剑士），只召唤一次
        if self.boss_phase >= 1 and not self.boss_adds_spawned:
            if self._spawn_boss_adds(room, player):
                self.boss_adds_spawned = True
        player_position = pygame.Vector2(player.x, player.y)
        to_player = player_position - self.position
        distance = to_player.length()
        if distance > 1e-6:
            self.facing = to_player / distance
        # 走位：保持一个"舒服的距离"，同时横向绕行 + 见弹就侧闪
        # （玩家反馈「首领几乎不会动」，所以它必须会压近、拉开、闪避）
        bounds = room.bounds
        speed = self.speed * (1.6 + 0.5 * self.boss_phase)
        # 提案 §14.2：各首领站位偏好不同（剑士贴身切入、潮汐悬浮绕场…）
        preferred_min, preferred_max = BOSS_PREFERRED_RANGE.get(
            self.boss_sprite, (96.0, 150.0))
        move = pygame.Vector2(0, 0)
        if distance > preferred_max:
            move += self.facing
        elif distance < preferred_min:
            move -= self.facing
        # 横向绕行：围绕玩家转圈（方向按 id 固定，便于玩家预判）
        strafe_sign = 1.0 if (id(self) % 2 == 0) else -1.0
        move += pygame.Vector2(-self.facing.y, self.facing.x) * strafe_sign * 0.8
        if move.length_squared() > 1e-6:
            move = move.normalize()
        if self.boss_state == "stalk":
            # 首领也走绕柱子：它以前直接穿过障碍，看起来像穿模
            if move.length_squared() > 1e-6:
                move = self._nav_direction(room, player, move, dt)
            self.x += move.x * speed * dt
            self.y += move.y * speed * dt
        # 见弹侧闪：附近有朝自己飞来的玩家弹体就横移一小段
        if self.boss_dodge_cooldown <= 0 and self._incoming_projectile(player_position):
            self.x += move.y * speed * 6.0 * dt
            self.y -= move.x * speed * 6.0 * dt
            self.boss_dodge_cooldown = 1.2
        self.boss_dodge_cooldown = max(0.0, self.boss_dodge_cooldown - dt)
        # 位移后夹回房间内：绝不能被推出可战斗区域
        margin = self.radius + 2
        self.x = max(bounds.left + margin, min(bounds.right - margin, self.x))
        self.y = max(bounds.top + margin, min(bounds.bottom - margin, self.y))
        if self.boss_state == "stun":
            # 过热硬直：站着不动、不出招，玩家可以全力输出（策划案 §12）
            self.boss_stun -= dt
            if self.boss_stun <= 0:
                self.boss_state = "stalk"
                self.boss_timer = BOSS_COMBO_BREAK
            return
        if self.boss_state == "stalk":
            self.boss_timer -= dt
            if self.boss_timer <= 0:
                # 提案 §14.2：套内逐招推进；一套打完换另一套（不连用同一套）
                combo = self.boss_rotation()
                if self.boss_step >= len(combo):
                    combos = self.boss_combos()
                    if len(combos) > 1:
                        choice = self.boss_combo_index
                        while choice == self.boss_last_combo:
                            choice = (choice + 1) % len(combos)
                        self.boss_last_combo = self.boss_combo_index
                        self.boss_combo_index = choice
                    self.boss_step = 0
                    combo = self.boss_rotation()
                self.boss_ability = self.boss_step
                self.boss_ability_name = combo[min(self.boss_step, len(combo) - 1)]
                self.boss_step += 1
                self.boss_state = "windup"
                base_windup = (self.BOSS_WINDUP_FINAL if self.boss_sprite.startswith("boss_final")
                               else self.BOSS_WINDUP_TIME)
                # 阶段推进只让节奏更紧，但不能低于 §14.4 的下限
                self.boss_windup = max(0.55, base_windup * (1.0 - 0.08 * self.boss_phase))
            return
        if self.boss_state == "windup":
            self.boss_windup -= dt
            if self.boss_windup <= 0:
                self._boss_release(player_position, enemy_projectiles, ground_strikes)
                self.boss_state = "recover"
                self.boss_windup = self.BOSS_RECOVER_TIME
            return
        # recover：低压窗口，不做任何攻击
        self.boss_windup -= dt
        if self.boss_windup <= 0:
            self.boss_state = "stalk"
            combo = self.boss_rotation()
            if self.boss_step >= len(combo):
                # 整套打完：给足 1.2 秒主输出窗口（提案 §14.1/§14.2）
                self.boss_timer = BOSS_COMBO_BREAK
            else:
                # 套内衔接：短间隔，不糊脸也不站桩
                interval = 2.0 - 0.25 * self.boss_phase
                self.boss_timer = max(1.4, min(interval, BOSS_COMBO_GAP + 0.9))

    def _update_final_boss_mechanics(self, dt: float) -> None:
        """最终首领三阶段的专属机制（策划案 §12）。

        阶段 0：外壳亮点 —— 周期性亮一个可击破亮点，击破则取消下一束激光并给 1.2 秒输出窗。
        阶段 1：安全扇区 —— 每隔一段时间轮换一个安全角，危险扇区方向落点会造成伤害。
        阶段 2：元素节点 —— 只同时亮一个元素节点，被对应元素命中则首领瘫痪 3 秒。
        """
        if self.boss_sprite != "boss_final":
            return
        self.core_weak_point_timer -= dt
        self.safe_sector_timer -= dt
        self.element_node_timer -= dt
        if self.boss_phase == 0:
            if self.core_weak_point_timer <= 0:
                self.core_weak_point_timer = 6.0
                self.core_weak_point = True     # 亮点亮起：命中即取消下一束激光
        elif self.boss_phase == 1:
            if self.safe_sector_timer <= 0:
                self.safe_sector_timer = 7.0
                self.safe_sector_angle = (self.safe_sector_angle + 90.0) % 360.0
                # 轮换即放一次「危险区扫过」：预警 0.72 秒，站错位置就灼伤
                self.sector_trigger = True
        else:
            if self.element_node_timer <= 0:
                self.element_node_timer = 6.0
                self.element_node_index = (self.element_node_index + 1) % 4
                # 四元素节点轮换：同时只亮一个，被对应元素命中即瘫痪 3 秒
                self.element_node_element = ("fire", "ice", "lightning", "poison")[
                    self.element_node_index]

    def _spawn_boss_adds(self, room: "Room", player) -> bool:
        """按首领身份召唤场景造物（策划案 §12）。

        - 蜂巢主脑：场地边缘三个巢核（持续制造寻猎蜂；击破 → 主脑易伤 3 秒）
        - 潮汐贤者：两侧冰柱（火融 → 贤者破盾 1.5 秒）
        - 镜界剑士：一面镜像剑士（一击即碎，8 秒自动消散）
        - 熔炉守卫 / 最终首领：本批不生成（管道与安全扇区见文档 §12 待办）
        """
        bounds = room.bounds
        if self.boss_sprite == "boss_hive":
            spots = [(bounds.left + 40, bounds.top + 40),
                     (bounds.right - 40, bounds.top + 40),
                     (bounds.centerx, bounds.bottom - 40)]
            for x, y in spots:
                self.spawn_adds.append(("nest", float(x), float(y)))
            return True
        if self.boss_sprite == "boss_tide":
            # 策划案 §12 阶段二：四根冰柱**成环**围住玩家（不是散在两侧），
            # 环完整时贤者有护盾；用火焰融化任意一根才算破盾。
            player_position = pygame.Vector2(player.x, player.y)
            for index in range(BOSS_ICE_RING_SIZE):
                direction = pygame.Vector2(BOSS_ICE_RING_RADIUS, 0).rotate(
                    90.0 * index + 45.0)
                spot = player_position + direction
                spot.x = max(bounds.left + 14, min(bounds.right - 14, spot.x))
                spot.y = max(bounds.top + 14, min(bounds.bottom - 14, spot.y))
                self.spawn_adds.append(("pillar", float(spot.x), float(spot.y)))
            return True
        if self.boss_sprite == "boss_furnace":
            # 策划案 §12：二阶段场景管线可被玩家攻击破坏 → 喷冷却蒸汽 → 首领过热硬直
            for x, y in ((bounds.left + 26, bounds.centery - 40),
                         (bounds.right - 26, bounds.centery + 40)):
                self.spawn_adds.append(("pipe", float(x), float(y)))
            return True
        if self.boss_sprite == "boss_mirror":
            self.spawn_adds.append(("clone", bounds.centerx - 70.0, float(bounds.centery)))
            return True
        return False

    def _incoming_projectile(self, player_position: pygame.Vector2) -> bool:
        """身边是否有朝自己飞来的玩家弹体（用来触发侧闪）。

        首领拿不到 app 的弹体列表，这里用「玩家最近是否在朝我开火」的近似：
        玩家与首领距离在武器射程内且朝向大致对着首领，就认为该闪。
        """
        if not hasattr(player_position, "x"):
            return False
        offset = pygame.Vector2(self.x - player_position.x, self.y - player_position.y)
        distance = offset.length()
        if distance < 30 or distance > 200:
            return False
        return True

    def _boss_release(self, player_position: pygame.Vector2,
                      enemy_projectiles: list["EnemyProjectile"],
                      ground_strikes: list["GroundStrike"]) -> None:
        """真正出手：不同招式用不同的可读形态。"""
        # 提案 §14.4：单次首领攻击 = 玩家最大生命的 6–10%。
        # 拿不到玩家对象时退回原来的固定基数（结算时按最大生命换算）。
        base_ratio = min(0.10, BOSS_HIT_RATIO + 0.015 * self.boss_phase)
        ability = self.boss_ability_name
        audio.play("boss_skill")
        if ability == "burst":
            # 环形弹幕：12 发均匀铺开，留出可以走位的缝
            count = 12 + 2 * self.boss_phase
            for index in range(count):
                angle = 360.0 / count * index
                enemy_projectiles.append(EnemyProjectile(
                    self.position.copy(), pygame.Vector2(1, 0).rotate(angle) * 92.0,
                    0.0, radius=4, ratio=base_ratio, shape="line", art="orb",
                    boss_shot=True))
        elif ability == "aimed":
            # 三连点射：朝玩家方向 ±10° 扇形
            for offset in (-10, 0, 10):
                direction = player_position - self.position
                if direction.length_squared() <= 1e-6:
                    continue
                velocity = direction.normalize().rotate(offset) * 150.0
                enemy_projectiles.append(EnemyProjectile(
                    self.position.copy(), velocity, 0.0, radius=4,
                    ratio=min(0.10, base_ratio * 1.2), shape="aimed",
                    color=(255, 220, 96), art="bolt", boss_shot=True))
        elif ability == "homing":
            # 追踪弹：慢速但会转向，靠绕柱甩脱
            for offset in (-14, 14):
                direction = player_position - self.position
                if direction.length_squared() <= 1e-6:
                    continue
                enemy_projectiles.append(EnemyProjectile(
                    self.position.copy(), direction.normalize().rotate(offset) * 78.0,
                    0.0, radius=5, homing=140.0,
                    ratio=min(0.10, base_ratio * 1.1), shape="homing", art="eye",
                    boss_shot=True))
        elif ability == "slam":
            # 地面砸击：先画预警圈，1.0s 后落点爆炸（可以躲开）
            ground_strikes.append(GroundStrike(player_position.copy(),
                                              warning_time=1.05, radius=44,
                                              damage=0.0,
                                              ratio=min(0.10, base_ratio * 1.3)))
        elif ability == "charge":
            # 冲锋：朝玩家方向突进一段（0.35s），撞到就掉血，之后进入低压窗口
            self.boss_charge = True
            self.boss_charge_time = 0.35

    def recovery_window(self, seconds: float) -> float:
        """攻击后的低压窗口：任何招式结束都必须至少留 0.6 秒（提案 §2）。"""
        return max(seconds, ENEMY_ATTACK_RECOVERY_WINDOW)

    def start_recovery(self, seconds: float = 0.45) -> None:
        """招式放完进入收招窗口（画 recovery 帧 + 给玩家输出窗口）。"""
        self.recovery_time = max(self.recovery_time, seconds)

    def tick_attack(self, dt: float) -> None:
        """攻击冷却推进：受 attack_rate 影响，倍率上限由提案 §2 钉死（+8%）。"""
        self.attack_cooldown = max(0.0, self.attack_cooldown - dt * self.attack_rate)

    def update(
        self,
        dt: float,
        player: Player,
        room: Room,
        enemy_projectiles: list[EnemyProjectile],
        ground_strikes: list[GroundStrike],
        drops: list[Drop],
    ) -> None:
        if "regen" in self.affixes and self.health < self.max_health:
            self.health = min(self.max_health, self.health + self.max_health * 0.05 * dt)
        if "barrier" in self.affixes:
            # 屏障：每 6 秒补一层可打破的护盾（护盾期间减伤 50%，见 take_damage）
            self.barrier_timer -= dt
            if self.barrier_timer <= 0:
                self.barrier_timer = 6.0
                self.shield_time = max(self.shield_time, 4.0)
        for element, status in list(self.element_statuses.items()):
            active_dt = min(dt, status.time_left)
            if status.tick_damage > 0:
                status.tick_timer -= active_dt
                while status.tick_timer <= 1e-9:
                    self.take_damage(status.tick_damage * status.stacks)
                    status.tick_timer += 1.0
            status.time_left -= dt
            if status.time_left <= 0:
                del self.element_statuses[element]
        for reaction, cooldown in list(self.reaction_cooldowns.items()):
            self.reaction_cooldowns[reaction] = max(0.0, cooldown - dt)
        self.anim_time += dt
        self.spawn_anim = max(0.0, self.spawn_anim - dt)
        self.freeze_time = max(0.0, self.freeze_time - dt)
        self.hit_flash = max(0.0, self.hit_flash - dt)
        self.hit_stun = max(0.0, self.hit_stun - dt)
        self.recovery_time = max(0.0, self.recovery_time - dt)
        self.vulnerable_time = max(0.0, self.vulnerable_time - dt)
        self.weak_point_time = max(0.0, self.weak_point_time - dt)
        if self.boss_add == "clone":
            # 只有镜像剑士有存活时限；巢核/冰柱要一直留着等玩家处理
            self.add_life -= dt
            if self.add_life <= 0:
                self.health = 0.0
        self.slow_time = max(0.0, self.slow_time - dt)
        self.x += self.knockback_velocity.x * dt
        self.y += self.knockback_velocity.y * dt
        self.knockback_velocity *= max(0.0, 1.0 - KNOCKBACK_DAMPING * dt)
        if self.hit_stun > 0 and not (self.kind == "charger" and self.dash_active):
            # 冲锋兵的冲刺是「已经压上去的承诺」：被自动武器打中不会取消冲刺，
            # 否则玩家火力越猛它越冲不过来（用户反馈「根本碰不到玩家」的元凶）。
            return
        if self.freeze_time > 0:
            return
        if self.boss_charge:
            # 冲锋帧：沿朝向冲刺，0.35 秒后结束（给玩家侧向躲位的时间差）
            charge_speed = 210.0
            self.x += self.facing.x * charge_speed * dt
            self.y += self.facing.y * charge_speed * dt
            self.boss_charge_time -= dt
            if self.boss_charge_time <= 0:
                self.boss_charge = False
            return
        if self.is_boss:
            self._update_boss(dt, player, room, enemy_projectiles, ground_strikes)
            return
        direction = pygame.Vector2(player.x - self.x, player.y - self.y)
        distance = direction.length()
        if self.kind == "thief" and drops:
            drop = min(drops, key=lambda item: item.position.distance_squared_to(self.position))
            if drop.position.distance_squared_to(self.position) < 100**2:
                direction = drop.position - self.position
                if direction.length_squared() <= 10**2:
                    self.carried_value += drop.amount
                    drops.remove(drop)
                    return
        if distance > 0:
            self.facing = direction.normalize()
        if self.kind == "leaper":
            self.tick_attack(dt)
            if self.attack_windup > 0:
                self.attack_windup = max(0.0, self.attack_windup - dt)
                if self.attack_windup == 0 and distance > 0:
                    self.dash_velocity = direction.normalize() * 112
                    self.dash_active = True
                return
            if self.dash_active:
                self.x += self.dash_velocity.x * dt
                self.y += self.dash_velocity.y * dt
                self.dash_velocity *= max(0.0, 1.0 - 4.0 * dt)
                if self.dash_velocity.length_squared() < 100:
                    self.dash_velocity.update(0, 0)
                    self.dash_active = False
                    self.attack_cooldown = self.recovery_window(2.2)
                return
            if self.attack_cooldown <= 0 and distance < 125:
                self.attack_windup = ENEMY_WINDUP["leaper"]
                return
        if self.kind == "artillery":
            self.tick_attack(dt)
            if self.attack_windup > 0:
                self.attack_windup -= dt
                if self.attack_windup <= 0:
                    aim_angle = math.degrees(math.atan2(self.target_y - self.y,
                                                       self.target_x - self.x))
                    ground_strikes.append(GroundStrike(
                        pygame.Vector2(self.target_x, self.target_y), shape="line",
                        angle=aim_angle, radius=16))
                    self.attack_cooldown = self.recovery_window(3.5)
            elif self.attack_cooldown <= 0 and distance < 220:
                self.target_x, self.target_y = player.x, player.y
                self.attack_windup = ENEMY_WINDUP["artillery"]
            # 不再 return：炮台也要缓慢移动，否则看起来像卡死
        if self.kind == "summoner":
            self.tick_attack(dt)
            if self.attack_windup > 0:
                self.attack_windup = max(0.0, self.attack_windup - dt)
                if self.attack_windup == 0:
                    ground_strikes.append(GroundStrike(self.position.copy(), warning_time=0.45,
                                                       radius=12, damage=0, kind="portal"))
                    self.attack_cooldown = self.recovery_window(4.0)
            elif self.attack_cooldown <= 0 and distance < 190:
                self.attack_windup = ENEMY_WINDUP["summoner"]
            # 同上：召唤者也会移动
        if self.kind == "bulwark":
            # 壁垒巨像：正面减伤（用护盾时间近似），移动很慢。
            self.tick_attack(dt)
            if self.attack_cooldown <= 0:
                self.shield_time = 3.0
                self.attack_cooldown = self.recovery_window(6.0)
            self.shield_time = max(0.0, self.shield_time - dt)
        if self.kind == "drone":
            # 浮游机蜂：环绕玩家快速骚扰，不保持距离。
            self.tick_attack(dt)
            if self.attack_cooldown <= 0 and distance < 120:
                self.attack_cooldown = self.recovery_window(1.6)
        if self.kind == "pyromancer":
            # 焰术士：抛出会在地面燃烧的弹体（用固定点火焰区近似）。
            self.tick_attack(dt)
            if self.attack_windup > 0:
                self.attack_windup -= dt
                if self.attack_windup <= 0 and distance > 0:
                    enemy_projectiles.append(
                        EnemyProjectile(self.position, direction.normalize() * 108, 9.0,
                                        radius=4, art="fireball"))
                    self.attack_cooldown = self.recovery_window(3.6)
            elif self.attack_cooldown <= 0 and distance < 190:
                self.attack_windup = ENEMY_WINDUP["pyromancer"]
            if distance < 90:
                direction = -direction
            elif distance <= 140:
                direction = pygame.Vector2(-direction.y, direction.x)
        if self.kind == "warden":
            # 结界卫士：周期性给周围友军加速与减伤（光环职责）。
            self.tick_attack(dt)
            if self.attack_cooldown <= 0:
                self.attack_cooldown = self.recovery_window(1.0)
                self.shield_time = 1.5
        if self.kind == "sparker":
            # 电痕兽：贴身冲刺极快，接触会短时致盲玩家（视觉干扰用闪屏代替）。
            if distance < 70 and self.attack_cooldown <= 0:
                self.dash_velocity = direction.normalize() * 180 if direction.length_squared() else pygame.Vector2()
                self.attack_cooldown = self.recovery_window(2.4)
            self.tick_attack(dt)
        if self.kind == "burrower":
            # 潜地兽：一段时间潜地（不可被索敌），然后从玩家附近冒出来。
            self.tick_attack(dt)
            if self.burrowed:
                self.burrow_time -= dt
                if self.burrow_time <= 0:
                    self.burrowed = False
                    self.x = player.x + 40
                    self.y = player.y
                    self.attack_cooldown = self.recovery_window(4.0)
                return
            if self.attack_cooldown <= 0 and distance > 100:
                self.burrowed = True
                self.burrow_time = 1.6
                return
        if self.kind == "shade":
            # 影行者：受击后短暂隐去并加速（难缠但可预判）。
            if self.hit_stun > 0:
                self.speed = self.base_speed * 1.8
        if self.kind == "shielder":
            # 持盾者：周期性获得护盾，护盾未破时减伤 50%。
            self.tick_attack(dt)
            if self.attack_cooldown <= 0:
                self.shield_time = 2.5
                self.attack_cooldown = self.recovery_window(5.0)
            self.shield_time = max(0.0, self.shield_time - dt)
        if self.kind == "tripler":
            # 三连射手：一次射三发扇形弹。
            self.tick_attack(dt)
            if self.attack_windup > 0:
                self.attack_windup -= dt
                if self.attack_windup <= 0 and distance > 0:
                    aim = direction.normalize()
                    for angle in (-14, 0, 14):
                        enemy_projectiles.append(
                            EnemyProjectile(self.position, aim.rotate(angle) * 120, 5.0,
                                            art="bolt"))
                    self.attack_cooldown = self.recovery_window(3.2)
            elif self.attack_cooldown <= 0 and distance < 170:
                self.attack_windup = ENEMY_WINDUP["tripler"]
            if distance < 100:
                direction = -direction
            elif distance <= 135:
                direction = pygame.Vector2(-direction.y, direction.x)
        if self.kind == "charger":
            # 冲锋兵：直线冲刺一次，冲到就停。
            self.tick_attack(dt)
            if self.dash_active:
                step_x = self.dash_velocity.x * dt
                step_y = self.dash_velocity.y * dt
                if self._dash_blocked(room, step_x, step_y):
                    # 撞上柱子：冲刺当场停住（以前是直接穿过去的），并眩晕 1 秒（策划案 §11）
                    self.dash_velocity.update(0, 0)
                    self.dash_active = False
                    self.hit_stun = max(self.hit_stun, CHARGER_WALL_STUN)
                    self.attack_cooldown = self.recovery_window(3.0)
                    return
                self.x += step_x
                self.y += step_y
                self.dash_velocity *= max(0.0, 1.0 - CHARGER_DASH_DECAY * dt)
                if self.dash_velocity.length_squared() < CHARGER_DASH_STOP ** 2:
                    self.dash_velocity.update(0, 0)
                    self.dash_active = False
                    self.attack_cooldown = self.recovery_window(3.0)
                return
            if self.attack_cooldown <= 0 and 0 < distance < 210:
                # 预警 0.4 秒后直线冲锋；贴身时先退半步，冲撞才有距离（可读性）
                if self.attack_windup <= 0:
                    self.attack_windup = ENEMY_WINDUP["charger"]
                else:
                    self.attack_windup -= dt
                    if distance < 34 and distance > 0:
                        self.x -= self.facing.x * 55 * dt
                        self.y -= self.facing.y * 55 * dt
                    if self.attack_windup <= 0:
                        # 用户反馈「方向锁不到、冲不到人」：出手瞬间按**当时**的玩家位置
                        # 重新锁一次方向，并把冲刺距离拉到能真正追到人的长度
                        aim = (pygame.Vector2(player.x, player.y) - self.position)
                        if aim.length_squared() <= 1e-6:
                            aim = pygame.Vector2(direction)
                        if aim.length_squared() <= 1e-6:
                            aim = pygame.Vector2(1, 0)
                        aim = aim.normalize()
                        self.facing = aim
                        self.dash_velocity = aim * CHARGER_DASH_SPEED
                        self.dash_active = True
                        self.strike_ready = False
                return
        if self.kind == "ranged":
            self.tick_attack(dt)
            if self.attack_windup > 0:
                self.attack_windup -= dt
                if self.attack_windup <= 0 and distance > 0:
                    aim = direction.normalize()
                    enemy_projectiles.append(EnemyProjectile(self.position, aim * 132, 6.0,
                                                              art="needle"))
                    self.attack_cooldown = self.recovery_window(2.8)
            elif self.attack_cooldown <= 0 and distance < 175:
                self.attack_windup = ENEMY_WINDUP["ranged"]
            if distance < 95:
                direction = -direction
            elif distance <= 130:
                # 射程内不再直线逼近，但保持侧向绕行（否则看起来像卡住不动）
                direction = pygame.Vector2(-direction.y, direction.x)
        if self.kind == "bomber":
            # 自爆者：停步蓄爆 0.8s（画扩散环），锁定方向后自爆；中途被打断就白蓄
            self.tick_attack(dt)
            if self.attack_windup > 0:
                self.attack_windup -= dt
                direction = pygame.Vector2(0, 0)      # 蓄爆时不移动
                if self.attack_windup <= 0:
                    self.strike_ready = True          # 由 app 结算爆炸
                    self.start_recovery(0.45)
                return
            if self.attack_cooldown <= 0 and distance < 96:
                self.attack_windup = ENEMY_WINDUP["bomber"]
                return
        if self.kind == "brute":
            # 重型：进入近身范围后抬手砸地（0.7s 预警），砸中才有伤害
            self.tick_attack(dt)
            if self.attack_windup > 0:
                self.attack_windup -= dt
                if self.attack_windup <= 0:
                    self.strike_ready = True
                    self.start_recovery(0.45)
                return
            if self.attack_cooldown <= 0 and distance < 46:
                self.attack_windup = ENEMY_WINDUP["brute"]
                return
        if self.kind == "knight":
            # 磁轨骑士：中等蓄力（ENEMY_WINDUP['knight']）+ 高速直冲，撞墙硬直
            self.tick_attack(dt)
            if self.dash_active:
                self.x += self.dash_velocity.x * dt
                self.y += self.dash_velocity.y * dt
                self.dash_velocity *= max(0.0, 1.0 - 2.4 * dt)
                # 突刺不能穿进玩家身体：贴到「自身半径 + 玩家半径」就停住，
                # 但保留 dash_active，让同一帧的 _resolve_enemy_strike 照常结算这一撞
                # （否则要么直接从玩家身上穿过去，要么停在玩家身上却不掉血）。
                offset = pygame.Vector2(self.x - player.x, self.y - player.y)
                min_gap = self.radius + getattr(player, "radius", 4)
                if 1e-6 < offset.length() < min_gap:
                    stop = offset.normalize() * min_gap
                    self.x, self.y = player.x + stop.x, player.y + stop.y
                    self.dash_velocity.update(0, 0)
                if self.dash_velocity.length_squared() < 200:
                    self.dash_velocity.update(0, 0)
                    self.dash_active = False
                    self.attack_cooldown = self.recovery_window(3.4)
                return
            if self.attack_cooldown <= 0 and 0 < distance < 240:
                if self.attack_windup <= 0:
                    self.attack_windup = ENEMY_WINDUP["knight"]
                else:
                    self.attack_windup -= dt
                    if distance < 40 and distance > 0:
                        self.x -= self.facing.x * 70 * dt
                        self.y -= self.facing.y * 70 * dt
                    if self.attack_windup <= 0:
                        self.dash_velocity = direction.normalize() * 210
                        self.dash_active = True
                return
        if self.kind == "spider":
            # 跳蛛：短促连续弹跳逼近，落地后短暂停顿再跳。
            self.tick_attack(dt)
            if self.dash_active:
                self.x += self.dash_velocity.x * dt
                self.y += self.dash_velocity.y * dt
                self.dash_velocity *= max(0.0, 1.0 - 6.0 * dt)
                if self.dash_velocity.length_squared() < 60:
                    self.dash_velocity.update(0, 0)
                    self.dash_active = False
                    self.attack_cooldown = self.recovery_window(0.55)
                return
            if self.attack_cooldown <= 0 and distance > 26 and distance > 0:
                self.dash_velocity = direction.normalize() * 150
                self.dash_active = True
                return
        if self.kind == "batswarm":
            # 以太蝠群：贴身时沿正弦左右摆，剪影小、难瞄准。
            self.attack_cooldown += dt
            if distance > 0:
                sway = pygame.Vector2(-direction.y, direction.x) * math.sin(
                    self.attack_cooldown * 9.0) * 0.85
                direction = direction + sway
        if self.kind == "swarm":
            # 群怪：先短暂后退再扑向玩家锁定位置（错峰起跳，不会整群同帧扑）。
            self.tick_attack(dt)
            if self.attack_windup > 0:
                self.attack_windup -= dt
                direction = -direction * 0.7          # 后退蓄力
                if self.attack_windup <= 0:
                    self.strike_ready = True
                    self.start_recovery(0.45)
                    self.knockback_velocity += self.facing * 150   # 扑出去
                    self.attack_cooldown = self.recovery_window(1.6)
            elif self.attack_cooldown <= 0 and distance < 70:
                # 错峰：每只的起手时间按 id 打散，避免整群同一帧扑上来
                offset = (abs(hash(id(self))) % 7) * 0.05
                self.attack_windup = ENEMY_WINDUP["swarm"] + offset
                self.facing = direction.normalize() if distance > 0 else self.facing
        if self.kind == "spawner":
            # 孵化囊：原地展开投放两只幼体（召唤占本房预算，由 app 侧结算）。
            self.tick_attack(dt)
            if self.attack_windup > 0:
                self.attack_windup -= dt
                if self.attack_windup <= 0:
                    self.strike_ready = True
                    self.start_recovery(0.45)
                    self.spawn_pending += 2
                    self.attack_cooldown = self.recovery_window(6.0)
            elif self.attack_cooldown <= 0 and distance < 260:
                self.attack_windup = ENEMY_WINDUP["spawner"]
        if self.kind == "leech":
            # 吸血者：先做 0.45 秒吸附连线，连上了才吸血（可被打断/拉开）。
            self.tick_attack(dt)
            if self.attack_windup > 0:
                self.attack_windup -= dt
                direction = pygame.Vector2(0, 0)      # 吸附期间不移动
                if self.attack_windup <= 0:
                    if distance <= 60:
                        self.strike_ready = True
                        self.start_recovery(0.45)
                    self.attack_cooldown = self.recovery_window(2.2)
                return
            if self.attack_cooldown <= 0 and distance < 56:
                self.attack_windup = ENEMY_WINDUP["leech"]
                return
        if self.kind == "hedgehog":
            # 玻璃刺猬：向八方向发慢速晶针（针线清晰，可穿过间隙）。
            self.tick_attack(dt)
            if self.attack_windup > 0:
                self.attack_windup -= dt
                if self.attack_windup <= 0:
                    for step in range(8):
                        angle = 45.0 * step
                        enemy_projectiles.append(EnemyProjectile(
                            self.position, pygame.Vector2(70, 0).rotate(angle), 6.0,
                            radius=3, color=(210, 236, 255), art="crystal"))
                    self.attack_cooldown = self.recovery_window(3.4)
            elif self.attack_cooldown <= 0 and distance < 190:
                self.attack_windup = ENEMY_WINDUP["hedgehog"]
        if self.kind == "snail":
            # 霜壳蜗牛：留冰轨 + 向前扇形三枚冰锥。
            self.tick_attack(dt)
            if self.attack_windup > 0:
                self.attack_windup -= dt
                direction = pygame.Vector2(0, 0)
                if self.attack_windup <= 0:
                    aim = self.facing if self.facing.length_squared() else pygame.Vector2(1, 0)
                    for offset in (-24, 0, 24):
                        enemy_projectiles.append(EnemyProjectile(
                            self.position, aim.rotate(offset) * 96, 6.0, radius=3,
                            color=(151, 229, 255), art="ice_shard"))
                    self.attack_cooldown = self.recovery_window(3.6)
            elif self.attack_cooldown <= 0 and distance < 170:
                self.attack_windup = ENEMY_WINDUP["snail"]
        if self.kind == "mirror":
            # 镜壳蜥蜴：举镜 0.45 秒（正面反射见 take_damage 的正面减伤），之后吐反射碎片。
            self.tick_attack(dt)
            if self.attack_windup > 0:
                self.attack_windup -= dt
                if self.attack_windup <= 0:
                    aim = self.facing if self.facing.length_squared() else pygame.Vector2(1, 0)
                    for offset in (-20, 20):
                        enemy_projectiles.append(EnemyProjectile(
                            self.position, aim.rotate(offset) * 120, 7.0, radius=3,
                            color=(205, 250, 255), art="crystal"))
                    self.attack_cooldown = self.recovery_window(3.8)
            elif self.attack_cooldown <= 0 and distance < 200:
                self.attack_windup = ENEMY_WINDUP["mirror"]
        if self.kind == "banner":
            # 增益旗手：插旗强化锥形内盟友（威胁来自被强化的敌人，不是旗手本体）。
            self.tick_attack(dt)
            if self.attack_windup > 0:
                self.attack_windup -= dt
                if self.attack_windup <= 0:
                    self.rally_time = 4.0
                    self.attack_cooldown = self.recovery_window(9.0)
            elif self.attack_cooldown <= 0 and distance < 240:
                self.attack_windup = ENEMY_WINDUP["banner"]
        if self.kind == "healer":
            # 治疗者：向一只残血盟友发治疗光束（击杀/打断可取消续航）。
            self.tick_attack(dt)
            if self.attack_windup > 0:
                self.attack_windup -= dt
                if self.attack_windup <= 0:
                    self.strike_ready = True
                    self.start_recovery(0.45)
                    self.attack_cooldown = self.recovery_window(5.0)
            elif self.attack_cooldown <= 0:
                self.attack_windup = ENEMY_WINDUP["healer"]
        if self.kind == "nun":
            # 维修修女：给盟友上盾；没有受伤盟友时改发低伤修理钉。
            self.tick_attack(dt)
            if self.attack_windup > 0:
                self.attack_windup -= dt
                if self.attack_windup <= 0:
                    self.strike_ready = True
                    self.start_recovery(0.45)
                    if distance > 0:
                        enemy_projectiles.append(EnemyProjectile(
                            self.position, direction.normalize() * 110, 5.0, radius=2,
                            color=(206, 200, 232), art="holy"))
                    self.attack_cooldown = self.recovery_window(4.4)
            elif self.attack_cooldown <= 0 and distance < 220:
                self.attack_windup = ENEMY_WINDUP["nun"]
        if self.kind == "parasite":
            # 空壳寄生体：从宿主体侧射出孢刺（不再只靠贴身扣血）。
            self.tick_attack(dt)
            if self.attack_windup > 0:
                self.attack_windup -= dt
                if self.attack_windup <= 0 and distance > 0:
                    enemy_projectiles.append(EnemyProjectile(
                        self.position, direction.normalize() * 105, 5.0, radius=2,
                        color=(150, 226, 120), art="spore"))
                    self.attack_cooldown = self.recovery_window(2.8)
            elif self.attack_cooldown <= 0 and distance < 150:
                self.attack_windup = ENEMY_WINDUP["parasite"]
        if self.kind == "beetle":
            # 炉渣甲虫：慢速重甲，每 2.6 秒在脚下留一片熔渣。
            self.tick_attack(dt)
            if self.attack_cooldown <= 0:
                ground_strikes.append(GroundStrike(self.position.copy(), warning_time=0.6,
                                                   radius=13, damage=7.0, shape="circle"))
                self.attack_cooldown = self.recovery_window(2.6)
        if self.kind == "weaver":
            # 符文织网者：在玩家周围布三个符文节点，同时炸开成网。
            self.tick_attack(dt)
            if self.attack_windup > 0:
                self.attack_windup -= dt
                if self.attack_windup <= 0:
                    center = pygame.Vector2(player.x, player.y)
                    spin = self.anim_time * 12.0
                    for angle in (0, 120, 240):
                        spot = center + pygame.Vector2(18, 0).rotate(angle + spin)
                        ground_strikes.append(GroundStrike(spot, warning_time=0.55,
                                                           radius=11, damage=8.0))
                    self.attack_cooldown = self.recovery_window(4.2)
            elif self.attack_cooldown <= 0 and distance < 165:
                self.attack_windup = ENEMY_WINDUP["weaver"]
            if distance < 70:
                direction = -direction
        if self.kind == "lantern":
            # 追魂灯：缓慢追踪的光芯弹，自己保持距离。
            self.tick_attack(dt)
            if self.attack_windup > 0:
                self.attack_windup -= dt
                if self.attack_windup <= 0 and distance > 0:
                    enemy_projectiles.append(EnemyProjectile(
                        self.position, direction.normalize() * 76, 7.0, radius=4, homing=1.8,
                        shape="homing", art="flame"))
                    self.attack_cooldown = self.recovery_window(3.4)
            elif self.attack_cooldown <= 0 and distance < 190:
                self.attack_windup = ENEMY_WINDUP["lantern"]
            if distance < 80:
                direction = -direction
        if self.kind == "mantis":
            # 毒针螳螂：侧绕到玩家近处再突然刺击。
            self.tick_attack(dt)
            if self.dash_active:
                self.x += self.dash_velocity.x * dt
                self.y += self.dash_velocity.y * dt
                self.dash_velocity *= max(0.0, 1.0 - 5.0 * dt)
                if self.dash_velocity.length_squared() < 100:
                    self.dash_velocity.update(0, 0)
                    self.dash_active = False
                    self.attack_cooldown = self.recovery_window(1.9)
                return
            if self.attack_cooldown <= 0 and distance < 95 and distance > 0:
                self.dash_velocity = direction.normalize() * 165
                self.dash_active = True
                return
            if distance < 110:
                direction = pygame.Vector2(-direction.y, direction.x)
        if self.kind == "drill":
            # 矿井钻头：潜地靠近，在玩家旁边钻出并高速钻击。
            self.tick_attack(dt)
            if self.burrowed:
                self.burrow_time -= dt
                if self.burrow_time <= 0:
                    self.burrowed = False
                    self.x = player.x - 38
                    self.y = player.y
                    self.attack_cooldown = self.recovery_window(4.5)
                    self.dash_velocity = pygame.Vector2(1, 0) * 120
                    self.dash_active = True
                return
            if self.dash_active:
                step_x = self.dash_velocity.x * dt
                step_y = self.dash_velocity.y * dt
                if self._dash_blocked(room, step_x, step_y):
                    # 落地撞柱子：直接停下，不要穿过去
                    self.dash_velocity.update(0, 0)
                    self.dash_active = False
                    self.attack_cooldown = self.recovery_window(1.6)
                    return
                self.x += step_x
                self.y += step_y
                self.dash_velocity *= max(0.0, 1.0 - 4.0 * dt)
                if self.dash_velocity.length_squared() < 100:
                    self.dash_velocity.update(0, 0)
                    self.dash_active = False
                return
            if self.attack_cooldown <= 0 and distance > 110:
                self.burrowed = True
                self.burrow_time = 1.4
                return
        if self.kind == "sentry":
            # 断电哨机：不移动的扇射炮台。
            self.tick_attack(dt)
            if self.attack_windup > 0:
                self.attack_windup -= dt
                if self.attack_windup <= 0 and distance > 0:
                    aim = direction.normalize()
                    for angle in (-18, 0, 18):
                        enemy_projectiles.append(EnemyProjectile(
                            self.position, aim.rotate(angle) * 118, 7.0, art="needle"))
                    self.attack_cooldown = self.recovery_window(3.4)
            elif self.attack_cooldown <= 0 and distance < 210:
                self.attack_windup = ENEMY_WINDUP["sentry"]
            # 固定炮台不位移，但仍要走完后面的贴身分离（否则会和玩家叠在一起）。
            direction = pygame.Vector2(0, 0)
        if direction.length_squared() > 0:
            direction = direction.normalize()
            # 远程类：太近就往后拉开（策划案 §11「远程尝试保持标注射程」）。
            # 以前它们和近战一样贴脸，结果远程怪站在玩家身上放预警，读不出来。
            if self.kind in KITER_KINDS and distance < KITER_PREFERRED_RANGE:
                direction = -direction
            # 绕柱子：视线被障碍挡住时改走 A* 路径（nav.py）。视线一通立刻恢复直线追击，
            # 所以「柱子后面绕出来」这一段是干净的折线，不是贴着障碍磨。
            direction = self._nav_direction(room, player, direction, dt)
            # 绕行：上一帧判定「卡住了」就沿垂直方向走一小段，绕开柱子/同伴堆。
            if self.detour_time > 0:
                self.detour_time = max(0.0, self.detour_time - dt)
                if self.detour_dir.length_squared() > 0:
                    direction = direction * 0.35 + self.detour_dir.normalize()
                    if direction.length_squared() > 0:
                        direction = direction.normalize()
            ice = self.element_statuses.get("ice")
            # 冰附着减速：每层 -18%，5 层封顶 -65%（原来每层只有 -10%，
            # 玩家反馈「完全看不出减速」——数值被稀释掉了）
            ice_slow = max(0.35, 1.0 - ICE_SLOW_PER_STACK * ice.stacks) if ice is not None else 1.0
            speed = self.speed * min(self.slow_factor if self.slow_time > 0 else 1.0, ice_slow)
            next_x = self.x + direction.x * speed * dt
            next_y = self.y + direction.y * speed * dt
            # 轴分离移动：先试整体位移，被挡则沿障碍切向滑行绕过去。
            before_distance = distance
            self._move_with_slide(
                room, next_x - self.x, next_y - self.y, direction)
            after_distance = pygame.Vector2(self.x - player.x,
                                            self.y - player.y).length()
            # 卡墙/卡同伴的判定：想靠近却几乎没靠近，就记一次「卡住」。
            if (self.attack_windup <= 0 and self.detour_time <= 0
                    and self.attack_cooldown > 0.15
                    and before_distance - after_distance < 0.25 * speed * dt):
                self.stuck_time += dt
                if self.stuck_time >= 0.55:
                    self.stuck_time = 0.0
                    self.detour_time = 0.45
                    # 撞住了就作废当前路径：下一帧从新位置重新规划（否则会一直贴着墙角抖）
                    self.nav_path.clear()
                    self.nav_timer = 0.0
                    # 绕行方向按 id 决定，左右交替，避免所有怪往同一边挤
                    side = 1.0 if (id(self) // 16) % 2 == 0 else -1.0
                    self.detour_dir = pygame.Vector2(-direction.y, direction.x) * side
            else:
                self.stuck_time = max(0.0, self.stuck_time - dt * 2.0)
        # 与玩家保持最小间距：否则敌人会走进玩家贴图正中央，
        # 位置重合后方向向量归零，敌人卡死且武器也瞄不到它。
        self._separate_from_player(player)

    def _separate_from_player(self, player) -> None:
        """把叠在玩家身上的敌人推到贴身圈外。

        敌人与玩家重合会导致：
        1) 贴图卡在玩家中央，看不清；
        2) 朝向向量归零，敌人停止移动；
        3) 武器瞄准方向退化，打不到它。
        """
        offset = pygame.Vector2(self.x - player.x, self.y - player.y)
        min_gap = self.radius + player.radius
        if offset.length_squared() >= min_gap * min_gap:
            return
        if offset.length_squared() < 1e-6:
            # 完全重合：按敌人 id 取一个确定方向推开，保证可复现
            angle = (abs(hash(self.kind)) % 360)
            offset = pygame.Vector2(1, 0).rotate(angle)
        offset = offset.normalize() * min_gap
        self.x = player.x + offset.x
        self.y = player.y + offset.y

    def _nav_direction(self, room, player, fallback: pygame.Vector2,
                       dt: float) -> pygame.Vector2:
        """视线被柱子挡住时，沿 A* 路径的下一段走；视线一通就恢复直线追击。

        以前只有「卡住了随机侧移一小段」（detour），遇到长墙或凹角会一直贴着柱子磨。
        这里用 nav.py 的网格寻路补上「往哪走」：只在视线被挡时才介入，
        而且每帧的重算次数有预算（NavCache.tokens），不会在怪多的时候爆 CPU。
        """
        cache = getattr(room, "nav", None)
        if cache is None or not room.obstacles:
            self.nav_path.clear()
            return fallback
        self.nav_timer = max(0.0, self.nav_timer - dt)
        goal = pygame.Vector2(player.x, player.y)
        grid = cache.grid(self.radius)
        if grid.has_line(self.position, goal):
            # 视线通了：直接追人，路径作废（也顺便让「绕完柱子」这一下很干脆）
            self.nav_path.clear()
            return fallback
        stale = (not self.nav_path or self.nav_timer <= 0.0
                 or self.nav_goal.distance_to(goal) > NAV_GOAL_DRIFT)
        if stale and cache.spend():
            self.nav_path = grid.path(self.position, goal)
            self.nav_goal.update(goal)
            self.nav_timer = NAV_REPLAN_INTERVAL
        while self.nav_path and self.position.distance_to(self.nav_path[0]) < self.radius + 6.0:
            self.nav_path.pop(0)
        if not self.nav_path:
            return fallback
        step = self.nav_path[0] - self.position
        if step.length_squared() <= 1e-6:
            return fallback
        return step.normalize()

    def _dash_blocked(self, room, dx: float, dy: float) -> bool:
        """冲刺位移会不会撞上柱子/撞出房间：会就停下（冲刺不穿墙）。"""
        next_x = self.x + dx
        next_y = self.y + dy
        margin = self.radius
        bounds = room.bounds
        if (next_x - margin < bounds.left or next_x + margin > bounds.right
                or next_y - margin < bounds.top or next_y + margin > bounds.bottom):
            return True
        rect = pygame.Rect(round(next_x - margin), round(next_y - margin),
                           margin * 2, margin * 2)
        return any(rect.colliderect(obstacle) for obstacle in room.obstacles)

    def _move_with_slide(self, room, dx: float, dy: float,
                         direction: pygame.Vector2) -> None:
        """带滑行的移动：撞到障碍时沿其边缘切向滑开，避免贴死。

        做法：分别尝试 x/y 轴位移（能过就过）；两个轴都被挡时，
        取与期望方向垂直的切向，绕障碍侧面走。
        """
        def collides(x: float, y: float) -> bool:
            rect = pygame.Rect(round(x - self.radius), round(y - self.radius),
                               self.radius * 2, self.radius * 2)
            return any(rect.colliderect(obstacle) for obstacle in room.obstacles)

        # 先把位移钳制在房间边界内（否则敌人会走出地图）
        bound_l = room.bounds.left + self.radius
        bound_r = room.bounds.right - self.radius
        bound_t = room.bounds.top + self.radius
        bound_b = room.bounds.bottom - self.radius
        target_x = max(bound_l, min(bound_r, self.x + dx))
        target_y = max(bound_t, min(bound_b, self.y + dy))
        dx = target_x - self.x
        dy = target_y - self.y
        if not collides(target_x, target_y):
            self.x = target_x
            self.y = target_y
            return

        # 只走 x
        if dx and not collides(target_x, self.y):
            self.x = target_x
            return
        # 只走 y
        if dy and not collides(self.x, target_y):
            self.y = target_y
            return

        # 两轴都被挡：沿切向绕行（选离玩家更近的那一侧）
        perpendicular = pygame.Vector2(-direction.y, direction.x)
        step = max(abs(dx), abs(dy))
        if step <= 0:
            return
        for sign in (1.0, -1.0):
            slide_x = max(bound_l, min(bound_r, self.x + perpendicular.x * step * sign))
            slide_y = max(bound_t, min(bound_b, self.y + perpendicular.y * step * sign))
            if not collides(slide_x, slide_y):
                self.x = slide_x
                self.y = slide_y
                return
        # 四面都被挡（极少数情况）：原地不动，等下一帧换方向
        return

    def take_damage(self, amount: float, knockback: pygame.Vector2 | None = None,
                    ignore_shield: bool = False) -> None:
        if self.is_boss and self.core_weak_point and self.boss_sprite == "boss_final":
            # 打中外壳亮点：取消这束激光，并给 1.2 秒输出窗（策划案 §12 阶段一）
            self.core_weak_point = False
            self.boss_state = "recover"
            self.boss_windup = 1.2
        if self.vulnerable_time > 0:
            amount *= 1.5      # 击破巢核 / 融掉冰柱后的短暂易伤（策划案 §12）
        if self.weak_point_time > 0:
            amount *= CRIT_WEAK_POINT_BONUS   # 冷透镜标出的破绽（提案 §13.8.2）
        if self.ring_shield:
            amount *= 0.40  # 潮汐贤者冰环完整时：护盾大幅减伤，先破环
        if self.shield_time > 0 and not ignore_shield:
            amount *= 0.5  # 持盾者：护盾未破时减伤（穿盾首击无视这一条）
        if self.has_element("corroded"):
            amount *= 1.10
        self.health = max(0.0, self.health - amount)
        self.hit_flash = 0.12
        # 受击硬直 0.08 → 0.16：硬直太短时敌人会在击退期间继续朝玩家走，
        # 位移被抵消掉，观感就是"打不动"
        self.hit_stun = 0.16 if not self.is_boss else 0.10
        # §7 固定炮台铆在地上：不吃击退，否则会被子弹一路推走。
        if knockback is not None and self.kind not in STATIONARY_TURRET_KINDS:
            if self.is_boss:
                # 首领几乎无法被推开：只留 4%，观感上就是"钉在原地"
                knockback = knockback * BOSS_KNOCKBACK_SCALE
            elif self.kind == "charger" and (self.attack_windup > 0 or self.dash_active):
                # 冲锋兵蓄力/冲刺期间「扎住马步」：完全不吃击退。
                # 否则自动武器每一发都把它顶回去 —— 蓄力时被推远、冲刺时被顶停，
                # 玩家看到的就是「它冲两下就停，根本碰不到人」。
                knockback = pygame.Vector2(0, 0)
            self.knockback_velocity += knockback
            # 多把武器同帧命中会叠加击退：封顶，避免敌人被一帧打飞半屏
            if self.knockback_velocity.length() > MAX_KNOCKBACK_SPEED:
                self.knockback_velocity.scale_to_length(MAX_KNOCKBACK_SPEED)

    def _draw_status_badges(self, surface: pygame.Surface) -> None:
        """附录 H4：元素状态用头顶 8x8 徽记表示，最多显示 2 个，其余以 +N 表示。

        徽记放在敌人头顶偏右 5px，不覆盖血条；每种状态用可区分的像素符号，
        即便灰度化也能凭形状辨别。
        """
        badges: list[tuple[str, tuple[int, int, int]]] = []
        if self.has_element("wet"):
            badges.append(("wet", (0x64, 0xBF, 0xFF)))
        if self.has_element("burning"):
            badges.append(("fire", (0xFF, 0x68, 0x47)))
        if self.has_element("ice"):
            badges.append(("ice", (0x76, 0xCF, 0xFF)))
        if self.has_element("conductive"):
            badges.append(("lightning", (0xFF, 0xE6, 0x6D)))
        if self.has_element("corroded") or self.has_element("poison"):
            badges.append(("poison", (0x91, 0xE3, 0x6A)))
        if self.has_element("metalized"):
            badges.append(("metal", (0xC5, 0xD0, 0xDC)))
        if self.has_element("arcane"):
            badges.append(("arcane", (0xB5, 0x8C, 0xFF)))
        if not badges:
            return
        shown = badges[:2]
        base_x = round(self.x) + 5
        base_y = round(self.y) - self.radius - 10
        for index, (kind, color) in enumerate(shown):
            bx = base_x + index * 9
            pygame.draw.rect(surface, HUD_LAYOUT.INK, (bx - 1, base_y - 1, 10, 10))
            self._draw_element_symbol(surface, kind, bx, base_y, color)
        # 超出 2 个的部分用 +N 表示，避免混战变成彩色噪点
        extra = len(badges) - len(shown)
        if extra > 0:
            # Enemy 无法访问字体，用像素画 "+N"：一个加号 + 若干像素点
            px = base_x + len(shown) * 9
            pygame.draw.line(surface, HUD_LAYOUT.DIM, (px, base_y + 3),
                             (px + 4, base_y + 3), 1)
            pygame.draw.line(surface, HUD_LAYOUT.DIM, (px + 2, base_y + 1),
                             (px + 2, base_y + 5), 1)
            for dot in range(min(extra, 4)):
                surface.set_at((px + 7 + dot * 2, base_y + 3), HUD_LAYOUT.DIM)

    @staticmethod
    def _draw_element_symbol(surface: pygame.Surface, kind: str, x: int, y: int,
                             color: tuple[int, int, int]) -> None:
        """在 8x8 区域内画元素符号：形状本身可区分，不依赖颜色。"""
        if kind == "wet":          # 水滴
            pygame.draw.polygon(surface, color, ((x + 4, y), (x + 7, y + 4),
                                                 (x + 4, y + 7), (x + 1, y + 4)))
        elif kind == "fire":       # 三角火焰
            pygame.draw.polygon(surface, color, ((x + 4, y), (x + 7, y + 7), (x + 1, y + 7)))
        elif kind == "ice":        # 四向雪晶
            pygame.draw.line(surface, color, (x + 4, y), (x + 4, y + 7), 1)
            pygame.draw.line(surface, color, (x, y + 4), (x + 7, y + 4), 1)
            pygame.draw.line(surface, color, (x + 1, y + 1), (x + 6, y + 6), 1)
            pygame.draw.line(surface, color, (x + 6, y + 1), (x + 1, y + 6), 1)
        elif kind == "lightning":  # 锯齿折线
            pygame.draw.lines(surface, color, False,
                              ((x + 5, y), (x + 2, y + 4), (x + 5, y + 4), (x + 3, y + 7)), 1)
        elif kind == "poison":     # 毒滴/气泡
            pygame.draw.circle(surface, color, (x + 4, y + 5), 2)
            pygame.draw.line(surface, color, (x + 4, y), (x + 4, y + 2), 1)
        elif kind == "metal":      # 六角铆钉
            pygame.draw.polygon(surface, color, ((x + 2, y + 1), (x + 5, y + 1),
                                                 (x + 7, y + 4), (x + 5, y + 7),
                                                 (x + 2, y + 7), (x, y + 4)), 1)
        else:                      # 奥术菱形
            pygame.draw.polygon(surface, color, ((x + 4, y), (x + 7, y + 4),
                                                 (x + 4, y + 8), (x + 1, y + 4)), 1)

    def sprite_size(self) -> int:
        """该敌人应使用的精灵尺寸（附录 H3 / §13）。首领按身份取大尺寸。"""
        if self.is_boss:
            return FINAL_BOSS_SPRITE_SIZE if self.kind == "warden" else MINIBOSS_SPRITE_SIZE
        base = ENEMY_SPRITE_SIZES.get(self.kind, ENEMY_SPRITE_SIZE)
        if self.affixes:
            # 玩家反馈「精英看不出变化」：体型从 1.25 倍提到 1.45 倍（封顶 48）
            return min(ELITE_MAX_SPRITE_SIZE, max(base + 6, round(base * 1.45)))
        return base

    @property
    def is_elite(self) -> bool:
        return bool(self.affixes) and not self.is_boss

    def _draw_spawn_anim(self, surface: pygame.Surface,
                         sprite: pygame.Surface | None) -> None:
        """§13 精英登场六帧：暗影剪影 → 核心点亮 → 护甲闭合 → 地面金环。"""
        progress = 1.0 - self.spawn_anim / ELITE_SPAWN_ANIM
        cx, cy = round(self.x), round(self.y)
        # 地面金色短环：由大到小收拢
        ring = round(self.radius + 12 - 10 * min(1.0, progress))
        pygame.draw.circle(surface, ELITE_OUTLINE, (cx, cy + self.radius), max(3, ring), 1)
        if sprite is not None:
            target = sprite.get_rect(center=(cx, cy))
            if progress < 0.45:
                # 暗影剪影
                shadow = sprite.copy()
                shadow.fill((20, 18, 30, 0), special_flags=pygame.BLEND_RGBA_MULT)
                surface.blit(shadow, target)
                return
            if progress < 0.8:
                # 核心点亮：先画剪影再叠一半亮的本体
                shadow = sprite.copy()
                shadow.fill((40, 36, 52, 0), special_flags=pygame.BLEND_RGBA_MULT)
                surface.blit(shadow, target)
                lit = sprite.copy()
                lit.set_alpha(int(255 * (progress - 0.45) / 0.35))
                surface.blit(lit, target)
                pygame.draw.circle(surface, ELITE_OUTLINE, (cx, cy), 2)
                return
            surface.blit(sprite, target)
        else:
            color = ELITE_OUTLINE if progress > 0.5 else (60, 54, 70)
            pygame.draw.rect(surface, color, (cx - self.radius, cy - self.radius,
                                              self.radius * 2, self.radius * 2), 1)

    def _draw_enemy_telegraph(self, surface: pygame.Surface) -> None:
        """普通怪蓄力预警：**每种会蓄力的敌人都画实心预警**，混战里才看得见。

        玩家反馈「一些怪物的蓄力特效看不清」—— 以前只有 bomber/brute/knight/charger
        有实心预警，artillery/summoner/pyromancer/tripler/ranged/weaver/lantern/sentry
        要么只有一圈空心细线、要么什么都没有。现在统一按「形状 = 这一招会打到的区域」：
        - 圆形（环）：范围攻击 / 自爆 / 召唤 / 织网 —— 实心环 + 高亮描边；
        - 长条（束）：冲锋 / 突刺 / 点射 / 喷火 —— 沿朝向的实心长条；
        - 落点（靶）：炮击 —— 目标点上实心圆，外圈随蓄力收拢。
        进度分母统一取 `ENEMY_WINDUP[kind]`，和真正出手的时刻严格对齐。
        """
        if self.attack_windup <= 0:
            return
        cx, cy = round(self.x), round(self.y)
        total = max(0.01, ENEMY_WINDUP.get(self.kind, 0.5))
        progress = max(0.0, min(1.0, 1.0 - self.attack_windup / total))
        # 蓄力中脉动：越接近出手越亮，别让玩家分不清「还在蓄」和「已经放完」
        blink = int(self.attack_windup * 14) % 2 == 0
        facing = self.facing if self.facing.length_squared() else pygame.Vector2(1, 0)

        def tint(color: tuple[int, int, int]) -> tuple[int, int, int]:
            if not blink:
                return color
            return tuple(min(255, channel + 45) for channel in color)

        warn_shape = FAMILY_WARN_SHAPE.get(ENEMY_ATTACK_FAMILY.get(self.kind, "aimed"),
                                           "circle")
        warn_sprite = enemy_warn_sprite(self.kind, warn_shape)
        if warn_sprite is not None:
            # §16.5：逐敌种预警素材压在地面形状之上（形状仍由下面那段画）
            surface.blit(warn_sprite, warn_sprite.get_rect(center=(cx, cy)))
        if self.kind in ("bomber",):
            # 自爆：爆心就是自己，环从 6px 涨到 34px
            radius = max(6, round(34 * progress))
            self._fill_ring(surface, (cx, cy), radius, tint((255, 150, 90)),
                            thickness=6, core=4)
            pygame.draw.line(surface, (255, 230, 160), (cx - 5, cy), (cx + 5, cy), 2)
            pygame.draw.line(surface, (255, 230, 160), (cx, cy - 5), (cx, cy + 5), 2)
        elif self.kind == "brute":
            radius = max(8, round(34 * (0.5 + 0.5 * progress)))
            self._fill_ring(surface, (cx, cy), radius, tint((255, 90, 90)),
                            thickness=6, core=4)
        elif self.kind in ("summoner", "weaver", "lantern"):
            # 召唤 / 织网 / 灯焰：自身周围的范围预警
            radius = max(10, round((22 + 20 * progress) if self.kind != "weaver" else 40))
            color = {"summoner": (200, 130, 255), "weaver": (170, 120, 230),
                     "lantern": (120, 196, 214)}[self.kind]
            self._fill_ring(surface, (cx, cy), radius, tint(color), thickness=5, core=3)
        elif self.kind == "artillery":
            # 炮击：预警画在**落点**上（不是自己脚下），外圈随蓄力收拢
            radius = max(8, round(26 * (0.35 + 0.65 * progress)))
            self._fill_ring(surface, (round(self.target_x), round(self.target_y)),
                            radius, tint((255, 94, 178)), thickness=6, core=4)
        elif self.kind == "tripler":
            # 三连射：三条实心束，扇形铺开
            for offset in (-16.0, 0.0, 16.0):
                direction = facing.rotate(offset)
                end = (round(cx + direction.x * 70), round(cy + direction.y * 70))
                self._fill_beam(surface, (cx, cy), end, 4, tint((255, 216, 120)))
        elif self.kind == "pyromancer":
            end = (round(cx + facing.x * 90), round(cy + facing.y * 90))
            self._fill_beam(surface, (cx, cy), end, 7, tint((255, 130, 96)))
        elif self.kind in ("knight",):
            # 突刺：长而窄的实心束，长度跟蓄力进度一起长
            length = 60 + 80 * progress
            end = (round(cx + facing.x * length), round(cy + facing.y * length))
            self._fill_beam(surface, (cx, cy), end, 7, tint((150, 210, 255)))
        elif self.kind in ("charger", "leaper"):
            if self.kind == "charger":
                # 预警长度 = 实际冲刺距离（≈ v0/decay），别画一条「说到做不到」的线
                full = CHARGER_DASH_SPEED / CHARGER_DASH_DECAY
                length = full * (0.45 + 0.55 * progress)
            else:
                length = 60
            end = (round(cx + facing.x * length), round(cy + facing.y * length))
            self._fill_beam(surface, (cx, cy), end, 6, tint((255, 170, 150)))
        elif self.kind in ("ranged", "sentry"):
            # 点射：细实心束 + 枪口亮点，看得出「他要打这边」
            length = 70 + 40 * progress
            end = (round(cx + facing.x * length), round(cy + facing.y * length))
            color = (255, 202, 94) if self.kind == "ranged" else (208, 190, 96)
            self._fill_beam(surface, (cx, cy), end, 5, tint(color))
            self._fill_ring(surface, (cx, cy), 7, tint(color), thickness=2, core=3)
        else:
            # 兜底：任何会蓄力的敌人都至少有一圈实心预警，不能出现「有蓄力没提示」
            self._fill_ring(surface, (cx, cy), max(8, round(self.radius + 8)),
                            tint((255, 190, 120)), thickness=4, core=2)

    def _draw_boss_telegraph(self, surface: pygame.Surface) -> None:
        """首领蓄力预警：**实心**色块 + 描边，形状按招式区分。

        玩家反馈"蓄力特效并不明显"，空心细线在混战里完全看不见，
        所以改成半透明实心铺底 + 高亮描边，颜色还跟随剩余时间脉动。
        """
        if self.boss_state != "windup":
            return
        cx, cy = round(self.x), round(self.y)
        total = max(0.01, self.BOSS_WINDUP_TIME * (1.0 - 0.15 * self.boss_phase))
        progress = 1.0 - max(0.0, self.boss_windup) / total
        color = {"burst": (255, 140, 80), "aimed": (255, 220, 110),
                 "homing": (200, 130, 255), "slam": (255, 70, 120),
                 "charge": (255, 210, 80)}.get(self.boss_ability_name, (255, 150, 110))
        if int(self.boss_windup * 14) % 2 == 0:
            color = tuple(min(255, channel + 45) for channel in color)
        ability = self.boss_ability_name
        if ability in ("burst", "homing"):
            radius = round(self.radius + 14 + 34 * progress)
            self._fill_ring(surface, (cx, cy), radius, color, thickness=8, core=5)
            # 首领专属：外圈八根放射尖刺（普通怪的预警没有这一层）
            for step in range(8):
                angle = 45.0 * step + progress * 30.0
                inner = pygame.Vector2(radius + 3, 0).rotate(angle)
                outer = pygame.Vector2(radius + 10, 0).rotate(angle)
                pygame.draw.line(surface, color,
                                 (round(cx + inner.x), round(cy + inner.y)),
                                 (round(cx + outer.x), round(cy + outer.y)), 2)
        elif ability in ("aimed", "charge"):
            # 首领的长条预警比普通怪更宽、更长，还多一条中线
            length = 200 if ability == "charge" else 170
            end = (cx + self.facing.x * length, cy + self.facing.y * length)
            self._fill_beam(surface, (cx, cy), end, 16 if ability == "charge" else 11, color)
            pygame.draw.line(surface, (255, 255, 240), (cx, cy), end, 1)
        elif ability == "slam":
            radius = round(48 * (0.55 + 0.45 * progress))
            self._fill_ring(surface, (cx, cy), radius, color, thickness=7, core=6)
            # 砸击的地面裂纹：首领四向、普通怪没有
            for step in range(4):
                angle = 90.0 * step + 20.0
                inner = pygame.Vector2(radius * 0.5, 0).rotate(angle)
                outer = pygame.Vector2(radius + 8, 0).rotate(angle)
                pygame.draw.line(surface, color,
                                 (round(cx + inner.x), round(cy + inner.y)),
                                 (round(cx + outer.x), round(cy + outer.y)), 1)
        # 提案 §16.2：逐招式蓄力帧叠在实心形状之上（形状给方向，素材给招式身份）
        frames = boss_windup_frames(self.boss_sprite, ability) if ability else []
        if frames:
            index = int(self.boss_windup * BOSS_WINDUP_FPS) % len(frames)
            sprite = frames[index]
            # 32×32 素材对首领（半径 14–20）太小：整数放大 2 倍再叠
            big = pygame.transform.scale(sprite, (sprite.get_width() * 2,
                                                  sprite.get_height() * 2))
            surface.blit(big, big.get_rect(center=(cx, cy)))

    def _fill_ring(self, surface: pygame.Surface, center: tuple[int, int], radius: int,
                   color: tuple[int, int, int], thickness: int = 6, core: int = 3) -> None:
        """实心圆环：半透明铺底 + 高亮描边（比空心线醒目得多）。"""
        size = max(8, radius * 2 + 8)
        layer = pygame.Surface((size, size), pygame.SRCALPHA)
        mid = size // 2
        pygame.draw.circle(layer, (*color, 120), (mid, mid), radius)
        pygame.draw.circle(layer, (0, 0, 0, 0), (mid, mid), max(1, radius - thickness))
        pygame.draw.circle(layer, (*color, 255), (mid, mid), radius, 2)
        if core > 0:
            pygame.draw.circle(layer, (*color, 200), (mid, mid), core)
        surface.blit(layer, (center[0] - mid, center[1] - mid))

    def _fill_beam(self, surface: pygame.Surface, start: tuple[int, int],
                   end: tuple[int, int], width: int,
                   color: tuple[int, int, int]) -> None:
        """实心长条预警（冲锋/点射方向线）。"""
        start_v = pygame.Vector2(start)
        end_v = pygame.Vector2(end)
        length = max(1.0, (end_v - start_v).length())
        direction = (end_v - start_v) / length
        normal = pygame.Vector2(-direction.y, direction.x)
        quad = [start_v + normal * width / 2, end_v + normal * width / 2,
                end_v - normal * width / 2, start_v - normal * width / 2]
        min_x = int(min(point.x for point in quad)) - 4
        min_y = int(min(point.y for point in quad)) - 4
        max_x = int(max(point.x for point in quad)) + 4
        max_y = int(max(point.y for point in quad)) + 4
        layer = pygame.Surface((max(2, max_x - min_x), max(2, max_y - min_y)), pygame.SRCALPHA)
        local = [(point.x - min_x, point.y - min_y) for point in quad]
        pygame.draw.polygon(layer, (*color, 130), local)
        pygame.draw.polygon(layer, (*color, 255), local, 2)
        surface.blit(layer, (min_x, min_y))

    def _draw_ice_crust(self, surface: pygame.Surface) -> None:
        """冰附着：淡蓝冰壳 + 四角冰晶 + 脚下冰面 + 层数点。

        减速是机制，但玩家必须**看得出来**：以前只有一条 4px 蓝线，
        完全不像"被冻住"，所以这里做成肉眼可辨的冰壳。
        """
        status = self.element_statuses.get("ice")
        stacks = status.stacks if status is not None else 1
        cx, cy = round(self.x), round(self.y)
        radius = self.radius + 2
        ice = (0x9E, 0xE0, 0xFF)
        deep = (0x4C, 0x9C, 0xC8)
        # 冰面：脚下椭圆（层数越高越亮）
        ring = pygame.Rect(0, 0, radius * 2 + 4, radius + 4)
        ring.center = (cx, cy + self.radius - 1)
        pygame.draw.ellipse(surface, deep, ring, 1)
        if stacks >= 2:
            pygame.draw.ellipse(surface, ice, ring.inflate(-4, -2), 1)
        # 冰壳方框 + 四角冰晶（1 层就有，5 层加粗）
        box = pygame.Rect(cx - radius, cy - radius, radius * 2, radius * 2)
        pygame.draw.rect(surface, ice, box, 2 if stacks >= 4 else 1)
        for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            px = cx + dx * radius
            py = cy + dy * radius
            pygame.draw.polygon(surface, ice,
                                [(px, py - 2), (px + 2, py), (px, py + 2), (px - 2, py)])
        # 头顶层数点：3 层起额外亮点，方便判断叠了几层
        for index in range(min(5, stacks)):
            surface.set_at((cx - 4 + index * 2, cy - self.radius - 13), ice)

    def _draw_shield_hex(self, surface: pygame.Surface) -> None:
        """六边形护盾罩：只看形状就知道是「有护盾」，不依赖颜色。

        护盾来源不同、大小不同：首领级的守住结界要多套一圈内六边形，
        否则玩家分不清「这个盾硬到打不动」还是「马上要破了」。
        """
        import math

        cx, cy = round(self.x), round(self.y)
        layers = 2 if self.kind == "warden" else 1
        for layer in range(layers):
            radius = self.radius + 4 + layer * 3
            points = [(cx + math.cos(math.pi / 3 * i) * radius,
                       cy + math.sin(math.pi / 3 * i) * radius) for i in range(6)]
            shade = (0x6E, 0xE2, 0xC8) if layer == 0 else (0x3E, 0xA8, 0x9A)
            pygame.draw.polygon(surface, shade, points, 1)
            # 顶点亮点，让护罩有"能量"感
            for point in points:
                surface.set_at((round(point[0]), round(point[1])), (0xE8, 0xFF, 0xFA))

    def _draw_elite_brackets(self, surface: pygame.Surface) -> None:
        """精英标识：四段金色断角 + 脚下金色光环 + 头顶王冠。

        玩家反馈「精英看不出有什么变化」—— 只加四角断角太不明显，
        现在三处同时标记：地面光环（远看）、金色外框（近看）、王冠（抬头看）。
        """
        cx, cy = round(self.x), round(self.y)
        radius = self.radius + 5
        # 脚下金色光环：椭圆，精英专属（首领有自己的剪影，不需要）
        ring = pygame.Rect(0, 0, radius * 2 + 8, (radius + 4))
        ring.center = (cx, cy + self.radius - 1)
        pygame.draw.ellipse(surface, ELITE_OUTLINE, ring, 1)
        inner = ring.inflate(-6, -4)
        pygame.draw.ellipse(surface, (0x8A, 0x6A, 0x22), inner, 1)
        # 四角断角（保留）
        for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            sx = cx + dx * radius
            sy = cy + dy * radius
            pygame.draw.line(surface, ELITE_OUTLINE, (sx, sy), (sx - dx * 4, sy), 2)
            pygame.draw.line(surface, ELITE_OUTLINE, (sx, sy), (sx, sy - dy * 4), 2)
        # 头顶王冠：三个金色尖齿 + 底座，一眼看出是精英
        crown_y = cy - self.radius - 12
        pygame.draw.rect(surface, ELITE_OUTLINE, (cx - 4, crown_y + 3, 9, 2))
        for offset in (-3, 0, 3):
            pygame.draw.polygon(surface, ELITE_OUTLINE,
                                [(cx + offset - 2, crown_y + 3),
                                 (cx + offset, crown_y - 2),
                                 (cx + offset + 2, crown_y + 3)])
        surface.set_at((cx, crown_y + 1), (0xFF, 0xF4, 0xC8))

    def draw(self, surface: pygame.Surface,
             sprite: pygame.Surface | None = None) -> None:
        if self.spawn_anim > 0:
            self._draw_spawn_anim(surface, sprite)
            return
        base = {
            "swarm": (142, 61, 83), "ranged": (95, 105, 177), "brute": (158, 99, 52),
            "bomber": (207, 91, 48), "spawner": (86, 150, 91), "artillery": (176, 98, 196),
            "leaper": (218, 118, 71), "banner": (214, 177, 66), "leech": (103, 159, 112),
            "healer": (110, 202, 133), "mirror": (123, 188, 207),
            "thief": (63, 186, 164), "summoner": (151, 92, 193),
            "shielder": (146, 158, 178), "tripler": (196, 132, 176),
            "charger": (206, 104, 92), "warden": (128, 168, 196),
            "sparker": (250, 214, 96), "burrower": (150, 122, 92),
            "shade": (110, 104, 138), "bulwark": (120, 118, 106),
            "drone": (176, 208, 176), "pyromancer": (238, 130, 96),
            # §7 扩充名录 E17–E30
            "beetle": (150, 112, 96), "spider": (150, 120, 196),
            "knight": (120, 140, 176), "weaver": (152, 104, 200),
            "lantern": (120, 196, 214), "snail": (140, 196, 226),
            "mantis": (126, 200, 96), "batswarm": (146, 112, 200),
            "nun": (206, 200, 232), "drill": (176, 140, 104),
            "hedgehog": (176, 210, 234), "parasite": (96, 148, 104),
            "sentry": (208, 190, 96),
        }.get(self.kind, (150, 140, 130))
        if sprite is not None:
            # 有贴图时用贴图；受击闪白用叠加表现，其余状态描边照常画。
            rect = sprite.get_rect(center=(round(self.x), round(self.y)))
            if self.hit_flash > 0:
                tint = sprite.copy()
                tint.fill((110, 110, 110, 0), special_flags=pygame.BLEND_RGBA_ADD)
                surface.blit(tint, rect)
            else:
                surface.blit(sprite, rect)
            if self.burrowed:
                pygame.draw.circle(surface, (120, 96, 72),
                                   (round(self.x), round(self.y)), self.radius + 2, 1)
        else:
            color = (245, 238, 220) if self.hit_flash > 0 else base
            pygame.draw.rect(surface, color, (round(self.x - self.radius), round(self.y - self.radius), self.radius * 2, self.radius * 2))
        # 元素状态改用四角像素角标（原来的细圆环在小尺寸下看不清、像噪点）
        self._draw_status_badges(surface)
        if self.has_element("burning"):
            pygame.draw.rect(surface, (255, 137, 64),
                             pygame.Rect(round(self.x - self.radius - 1), round(self.y - self.radius - 1),
                                         self.radius * 2 + 2, self.radius * 2 + 2), 1)
        if self.has_element("ice"):
            self._draw_ice_crust(surface)
        if self.has_element("poison"):
            pygame.draw.rect(surface, (147, 230, 106), (round(self.x - 1), round(self.y - 1), 3, 3))
        if self.has_element("corroded"):
            pygame.draw.line(surface, (185, 255, 94), (round(self.x - 3), round(self.y + 2)),
                             (round(self.x + 3), round(self.y + 2)), 2)
        if self.has_element("metalized"):
            pygame.draw.rect(surface, (203, 211, 222),
                             pygame.Rect(round(self.x - self.radius - 1), round(self.y - self.radius - 1),
                                         self.radius * 2 + 2, self.radius * 2 + 2), 1)
        if self.has_element("arcane"):
            pygame.draw.rect(surface, (208, 134, 255), (round(self.x - 1), round(self.y - 3), 3, 2))
        pygame.draw.rect(surface, (238, 128, 108), (round(self.x - 2), round(self.y - 3), 2, 2))
        # 蓄力预警统一由 _draw_enemy_telegraph 画实心图形（这里不再画空心细框，
        # 否则会和实心预警叠在一起，看起来像「多了一圈杂线」）
        if self.kind == "banner":
            pygame.draw.rect(surface, (255, 225, 112), (round(self.x - 2), round(self.y - 13), 4, 6))
        if self.kind == "healer":
            pygame.draw.rect(surface, (198, 255, 207), (round(self.x - 2), round(self.y - 2), 4, 4))
        if "blazing" in self.affixes:
            # 炽爆：身周一圈火环（持续脉动），提示"别贴身"
            phase = (pygame.time.get_ticks() % 900) / 900.0
            radius = round(self.radius + 4 + 2 * math.sin(phase * math.tau))
            pygame.draw.circle(surface, (255, 120, 60), (round(self.x), round(self.y)),
                               radius, 1)
        if self.affixes:
            # §13：金色「断角外骨骼」+ 血条旁最多两个词缀徽记（形状不同，不只靠颜色）
            self._draw_elite_brackets(surface)
            for slot, affix in enumerate(self.affixes[:2]):
                color, glyph = ELITE_AFFIX_LOOK.get(affix, ((220, 220, 220), "?"))
                bx = round(self.x - 5 + slot * 10)
                by = round(self.y - self.radius - 9)
                pygame.draw.rect(surface, color, (bx, by, 8, 6), 1)
                # 徽记内部一个形状：竖条 / 横条 / 三角 / 点
                if affix == "swift":
                    pygame.draw.line(surface, color, (bx + 2, by + 1), (bx + 2, by + 4), 1)
                    pygame.draw.line(surface, color, (bx + 5, by + 1), (bx + 5, by + 4), 1)
                elif affix == "armored":
                    pygame.draw.line(surface, color, (bx + 1, by + 3), (bx + 6, by + 3), 1)
                elif affix == "volatile":
                    # 易爆：倒三角（爆裂）
                    pygame.draw.polygon(surface, color,
                                        [(bx + 4, by + 1), (bx + 6, by + 5), (bx + 2, by + 5)])
                elif affix == "regen":
                    # 自愈：十字
                    pygame.draw.line(surface, color, (bx + 4, by + 1), (bx + 4, by + 4), 1)
                    pygame.draw.line(surface, color, (bx + 2, by + 3), (bx + 6, by + 3), 1)
                elif affix == "splitter":
                    # 裂殖：两个并排小方块（一分为二）
                    pygame.draw.rect(surface, color, (bx + 1, by + 2, 2, 2))
                    pygame.draw.rect(surface, color, (bx + 4, by + 2, 2, 2))
                elif affix == "barrier":
                    # 屏障：菱形护罩
                    pygame.draw.polygon(surface, color,
                                        [(bx + 4, by + 1), (bx + 6, by + 3),
                                         (bx + 4, by + 5), (bx + 2, by + 3)], 1)
                elif affix == "blazing":
                    # 炽爆：正三角（火焰尖朝上）
                    pygame.draw.polygon(surface, color,
                                        [(bx + 4, by + 1), (bx + 6, by + 4), (bx + 2, by + 4)])
                elif affix == "hunter":
                    # 猎手：向右箭头（追击）
                    pygame.draw.line(surface, color, (bx + 1, by + 3), (bx + 6, by + 3), 1)
                    pygame.draw.line(surface, color, (bx + 4, by + 1), (bx + 6, by + 3), 1)
                    pygame.draw.line(surface, color, (bx + 4, by + 5), (bx + 6, by + 3), 1)
                else:
                    pygame.draw.rect(surface, color, (bx + 3, by + 2, 2, 2))
        if self.burrowed:
            pygame.draw.circle(surface, (120, 96, 72), (round(self.x), round(self.y)),
                               self.radius + 2, 1)
        if self.shield_time > 0:
            # 护盾：六边形能量护罩（和「金色精英环」明显区分，不再是随手一圈）
            self._draw_shield_hex(surface)
        if self.kind == "charger" and self.dash_active:
            pygame.draw.line(surface, (255, 170, 150), (round(self.x), round(self.y)),
                             (round(self.x - self.facing.x * 8),
                              round(self.y - self.facing.y * 8)), 2)
        if self.is_boss:
            self._draw_boss_telegraph(surface)
        else:
            self._draw_enemy_telegraph(surface)
        if self.kind == "mirror":
            end = pygame.Vector2(self.x, self.y) + self.facing * (self.radius + 4)
            pygame.draw.line(surface, (205, 250, 255), (round(self.x), round(self.y)), (round(end.x), round(end.y)), 2)

    target_x: float = 0.0
    target_y: float = 0.0


@dataclass(slots=True)
class Projectile:
    position: pygame.Vector2
    velocity: pygame.Vector2
    radius: int = 2
    damage: float = 12.0
    tag: str = "ranged"
    pierce: int = 0
    # 过热弹仓：这一发是「满格穿透弹」（发射后由 app 清掉标记）
    overheat_shot: bool = False
    piercing: bool = False
    split_shot: bool = False
    echo_marked: bool = False
    homing_turn_rate: float = 0.0
    ricochet: int = 0
    previous_position: pygame.Vector2 | None = None
    element: str = "none"
    # §3 弹体库键（来自 weapons.json 的 bullet 字段），空串表示退回按 tag 画
    bullet: str = ""
    # 发射它的武器的锻造等级（Lv4 起穿透衰减更轻）
    forge_tier: int = 0
    # 冰牢：命中即冻结目标（普通怪定身，精英/首领只减速）
    freeze_on_hit: bool = False
    # 破片乌鸦：命中后喷出几片羽刃（0 表示没有）
    spray_shards: int = 0
    # 提案 §13.8.2：已命中的目标数（星针用它判断「第 3 个目标」）
    hits: int = 0
    pierce_needle: bool = False
    # 提案 §13.8.2 深钻头：这一发无视护盾
    ignore_shield: bool = False
    # 提案 §13.8.2 换相类道具：每发只换一次元素
    element_swapped: bool = False


    def update(self, dt: float, enemies: list[Enemy] | None = None) -> None:
        self.previous_position = self.position.copy()
        if self.homing_turn_rate > 0 and enemies:
            targets = [enemy for enemy in enemies if enemy.health > 0]
            if targets and self.velocity.length_squared() > 0:
                target = min(targets, key=lambda enemy: enemy.position.distance_squared_to(self.position))
                desired = target.position - self.position
                if desired.length_squared() > 0:
                    speed = self.velocity.length()
                    current_direction = self.velocity.normalize()
                    angle = current_direction.angle_to(desired)
                    max_turn = self.homing_turn_rate * dt
                    turn = max(-max_turn, min(max_turn, angle))
                    self.velocity = current_direction.rotate(turn) * speed
        self.position += self.velocity * dt

    def _draw_spell_orb(self, surface: pygame.Surface, cx: int, cy: int,
                        direction: pygame.Vector2,
                        core: tuple[int, int, int], edge: tuple[int, int, int]) -> None:
        """法术弹：分层光晕 + 元素核 + 两颗绕转符点 + 3px 拖尾。

        远程弹是小而快的直线梭弹；法术弹要做成「会飘的大法球」，
        玩家才能一眼分出这是法术流派（玩家反馈两者太像）。
        """
        ink = HUD_LAYOUT.INK
        tail = (round(cx - direction.x * 6), round(cy - direction.y * 6))
        pygame.draw.line(surface, edge, tail, (cx, cy), 2)
        pygame.draw.circle(surface, ink, (cx, cy), 5)
        pygame.draw.circle(surface, core, (cx, cy), 4)
        pygame.draw.circle(surface, edge, (cx, cy), 2)
        pygame.draw.circle(surface, (255, 255, 255), (cx, cy), 1)
        # 两颗绕转符点：按时间旋转，静止时也能看出它在「转」
        phase = (pygame.time.get_ticks() % 720) / 720.0 * math.tau
        for offset in (0.0, math.pi):
            px = round(cx + math.cos(phase + offset) * 5)
            py = round(cy + math.sin(phase + offset) * 5)
            pygame.draw.rect(surface, edge, (px - 1, py - 1, 2, 2))

    def draw(self, surface: pygame.Surface) -> None:
        """按附录 H5 绘制弹体：每类单一剪影 + 1px 深色描边。

        两层配色：武器色用于内核/形状，元素色用于外沿/尾迹。
        """
        weapon_colors = {"spell": (0xB5, 0x8C, 0xFF), "ranged": (0xC5, 0xD0, 0xDC),
                         "melee": (0xFF, 0xC8, 0x57)}
        core = weapon_colors.get(self.tag, (0xC5, 0xD0, 0xDC))
        edge = ELEMENT_COLORS.get(self.element, HUD_LAYOUT.CYAN)
        outline = HUD_LAYOUT.INK
        cx = round(self.position.x)
        cy = round(self.position.y)
        direction = (self.velocity.normalize() if self.velocity.length_squared()
                     else pygame.Vector2(1, 0))
        # 像素旋转只用 4 个方向（附录 H1）：弹体剪影按 90° 整数旋转，
        # 用屏幕坐标算角度（+y 向下），否则朝下的弹体会被画成朝上。
        angle = math.degrees(math.atan2(direction.y, direction.x))
        step = int(round(angle / 90.0)) % 4

        def rot(points: list[tuple[int, int]]) -> list[tuple[int, int]]:
            """按 90° 整数旋转，绝不做任意角平滑旋转。"""
            rotated: list[tuple[int, int]] = []
            for px, py in points:
                for _ in range(step):
                    px, py = -py, px
                rotated.append((cx + px, cy + py))
            return rotated

        def polygon(fill, pts) -> None:
            rotated = rot(pts)
            pygame.draw.polygon(surface, outline, rotated)
            if len(rotated) >= 3:
                pygame.draw.polygon(surface, fill, rotated)

        # ---- 法术弹专属外观：发光法球（和远程的直线小弹明显不同）----
        if self.tag == "spell":
            self._draw_spell_orb(surface, cx, cy, direction, core, edge)
            return

        # ---- 尾迹（元素色，2-4px）----
        tail_len = 4 if self.piercing else 2
        tail = (round(cx - direction.x * tail_len), round(cy - direction.y * tail_len))
        pygame.draw.line(surface, edge, tail, (cx, cy), 1)

        # ---- 弹体剪影：§3 弹体库优先 ----
        style = BULLET_LIBRARY.get(self.bullet)
        if style is not None:
            self._draw_library_bullet(surface, style, rot, cx, cy, direction, outline)
            return
        if self.piercing:
            # 高速穿透针：9x2 长针，尖端一像素亮白
            polygon(edge, [(-4, 0), (-2, -1), (4, -1), (4, 1), (-2, 1)])
            tip = rot([(4, 0)])[0]
            surface.set_at(tip, (255, 255, 255))
        elif self.homing_turn_rate > 0:
            # 霜针/追踪针：6x5 雪晶菱针
            polygon(edge, [(0, -3), (3, 0), (0, 3), (-3, 0)])
            polygon(core, [(0, -1), (1, 0), (0, 1), (-1, 0)])
        elif self.split_shot:
            # 分裂道具弹：紫色菱核
            polygon(HUD_LAYOUT.ARCANE, [(0, -3), (3, 0), (0, 3), (-3, 0)])
        elif self.tag == "spell":
            # 法术球：8x8 菱形内核，外圈四角缺口
            polygon(edge, [(0, -4), (3, -3), (4, 0), (3, 3), (0, 4), (-3, 3), (-4, 0), (-3, -3)])
            polygon(core, [(0, -2), (2, 0), (0, 2), (-2, 0)])
        else:
            # 普通远程点射：6x4 短梭形，青色前尖
            polygon(edge, [(-3, -1), (1, -2), (3, 0), (1, 2), (-3, 1)])
            polygon(core, [(-1, 0), (1, -1), (2, 0), (1, 1)])

        if self.echo_marked:
            pygame.draw.circle(surface, HUD_LAYOUT.ARCANE, (cx, cy), 5, 1)
        if self.ricochet > 0:
            pygame.draw.line(surface, HUD_LAYOUT.GOLD, (cx - 3, cy - 2), (cx + 3, cy + 2), 1)

            pygame.draw.line(surface, (255, 177, 76), (cx - 3, cy - 2), (cx + 3, cy + 2), 1)


    def _draw_library_bullet(self, surface: pygame.Surface, style: dict,
                             rot, cx: int, cy: int,
                             direction: pygame.Vector2,
                             outline: tuple[int, int, int]) -> None:
        """§3 弹体库绘制：先画尾迹，再按 shape 画实心/针/锯齿/菌帽。

        关键点：描边必须在填充**之后**用 width=1 画，否则会被填充整个盖掉
        （第一版就是这样，所有弹体都糊成一团色块）。
        """
        color = tuple(style["color"])
        if self.element != "none":
            color = ELEMENT_COLORS.get(self.element, color)
        rim = tuple(max(0, round(channel * 0.55)) for channel in color)
        bright = tuple(min(255, round(channel * 1.35)) for channel in color)
        body = [tuple(point) for point in style["body"]]
        tail = int(style.get("tail", 0))
        if tail > 0:
            tail_start = (round(cx - direction.x * tail), round(cy - direction.y * tail))
            pygame.draw.line(surface, rim, tail_start, (cx, cy), 1)
        shape = str(style.get("shape", "solid"))
        if shape == "arc":
            # 月牙/弧线：2px 折线，弯口保持镂空
            points = rot(body)
            pygame.draw.lines(surface, outline, False, points, 4)
            pygame.draw.lines(surface, color, False, points, 2)
            return
        if shape == "bolt":
            # 雷矢：锯齿折线，先粗描边再填色
            points = rot(body)
            pygame.draw.lines(surface, outline, False, points, 3)
            pygame.draw.lines(surface, color, False, points, 1)
            return
        points = rot(body)
        if shape == "needle":
            # 细长针：1px 高的主体 + 尖端亮度，避免画成小方块
            pygame.draw.polygon(surface, color, points)
            pygame.draw.polygon(surface, rim, points, 1)
            for point in rot([tuple(p) for p in style["core"]]):
                surface.set_at(point, (255, 255, 255))
            return
        pygame.draw.polygon(surface, color, points)
        pygame.draw.polygon(surface, rim, points, 1)
        core = [tuple(point) for point in style["core"]]
        if len(core) >= 2:
            for point in rot(core):
                surface.set_at(point, bright)
        elif core:
            surface.set_at(rot(core)[0], bright)
        accent = str(style.get("accent", ""))
        if accent == "pupil":
            pygame.draw.rect(surface, outline, pygame.Rect(cx - 1, cy - 1, 2, 2))
        elif accent == "spikes":
            for dx, dy in ((2, 0), (-2, 0), (0, 2), (0, -2)):
                surface.set_at(rot([(1 + dx, dy)])[0], bright)
        elif accent == "flame":
            flame = (round(cx - direction.x * (tail + 2)), round(cy - direction.y * (tail + 2)))
            pygame.draw.line(surface, HUD_LAYOUT.GOLD, (cx, cy), flame, 1)
        elif accent == "cap":
            # 毒孢：帽顶一点亮高光 + 下方一小段菌柄
            surface.set_at(rot([(-1, -2)])[0], (240, 255, 220))
            stem = rot([(0, 1), (0, 2)])[0]
            pygame.draw.line(surface, rim, (cx, cy), stem, 1)
        if self.echo_marked:
            pygame.draw.circle(surface, HUD_LAYOUT.ARCANE, (cx, cy), 5, 1)
        if self.ricochet > 0:
            pygame.draw.line(surface, HUD_LAYOUT.GOLD, (cx - 3, cy - 2), (cx + 3, cy + 2), 1)


# 提案 §16.2：敌方弹体分帧贴图（assets/sprites/enemy_proj_{art}_{frame}.png）。
# 缺图时 EnemyProjectile.draw 退回程序化轮廓，不会崩。
ENEMY_PROJ_FRAMES = 4
ENEMY_PROJ_FPS = 12.0
# 弹体美术族清单（tools/make_enemy_projectiles.py 生成，检查脚本按这份清单点图）
# 提案 §16.2：敌人逐招式攻击帧（assets/sprites/enemy_attack_{ability}_{frame}.png）
ENEMY_ATTACK_ABILITIES: tuple[str, ...] = ("burst", "aimed", "homing", "slam", "charge")
ENEMY_ATTACK_FRAMES = 4
_ENEMY_ATTACK_CACHE: dict[str, list[pygame.Surface]] = {}
# 每个敌种的招式 → 招式族（决定攻击帧用哪一套）
# 招式族 → 弹体族（与 tools/make_enemy_full_matrix.py 对齐）
FAMILY_PROJECTILE: dict[str, str] = {"burst": "orb", "aimed": "bolt",
                                     "homing": "eye", "slam": "spike",
                                     "charge": "needle"}
# 招式族 → 地面预警形状（§16.3：circle / line / cross）
FAMILY_WARN_SHAPE: dict[str, str] = {"burst": "circle", "aimed": "line",
                                     "homing": "circle", "slam": "cross",
                                     "charge": "line"}

ENEMY_ATTACK_FAMILY: dict[str, str] = {
    "leaper": "slam", "artillery": "charge", "summoner": "burst",
    "pyromancer": "homing", "tripler": "aimed", "charger": "charge",
    "ranged": "aimed", "bomber": "slam", "brute": "slam", "knight": "charge",
    "weaver": "burst", "lantern": "homing", "sentry": "aimed",
    "swarm": "slam", "spawner": "burst", "leech": "homing",
    "hedgehog": "burst", "snail": "aimed", "mirror": "aimed",
    "banner": "burst", "healer": "homing", "nun": "aimed", "parasite": "aimed",
}


def enemy_attack_frames(ability: str) -> list[pygame.Surface]:
    """取某一招式族的攻击帧；缺图返回空表（退回本体 attack 帧）。"""
    cached = _ENEMY_ATTACK_CACHE.get(ability)
    if cached is not None:
        return cached
    frames: list[pygame.Surface] = []
    for index in range(ENEMY_ATTACK_FRAMES):
        path = resource_path("assets") / "sprites" / f"enemy_attack_{ability}_{index}.png"
        if not path.exists():
            frames = []
            break
        try:
            frames.append(pygame.image.load(str(path)).convert_alpha())
        except (OSError, pygame.error):
            frames = []
            break
    _ENEMY_ATTACK_CACHE[ability] = frames
    return frames


# 提案 §16.2：命中特效分帧（assets/sprites/hit_{element}_{frame}.png）
HIT_ELEMENTS: tuple[str, ...] = ("fire", "ice", "lightning", "poison", "wet", "physical")
HIT_FRAMES = 4
_HIT_FRAME_CACHE: dict[str, list[pygame.Surface]] = {}


def hit_effect_frames(element: str) -> list[pygame.Surface]:
    """取某个元素的命中特效帧；缺图返回空表（退回程序化火花）。"""
    cached = _HIT_FRAME_CACHE.get(element)
    if cached is not None:
        return cached
    frames: list[pygame.Surface] = []
    for index in range(HIT_FRAMES):
        path = resource_path("assets") / "sprites" / f"hit_{element}_{index}.png"
        if not path.exists():
            frames = []
            break
        try:
            frames.append(pygame.image.load(str(path)).convert_alpha())
        except (OSError, pygame.error):
            frames = []
            break
    _HIT_FRAME_CACHE[element] = frames
    return frames


# 提案 §16.2：首领逐招式蓄力帧（assets/sprites/boss_{sprite}_windup_{ability}_{frame}.png）
BOSS_WINDUP_FRAMES = 4
BOSS_WINDUP_FPS = 10.0
BOSS_WINDUP_ABILITIES: tuple[str, ...] = ("burst", "aimed", "homing", "slam", "charge")
# 有独立蓄力素材的 5 个首领（与 make_boss_windup_frames.py 的 BOSS_COLORS 一致）
BOSS_WINDUP_SPRITES: tuple[str, ...] = ("boss_furnace", "boss_tide", "boss_hive",
                                        "boss_mirror", "boss_final")
_BOSS_WINDUP_CACHE: dict[tuple[str, str], list[pygame.Surface]] = {}


def boss_windup_frames(sprite: str, ability: str) -> list[pygame.Surface]:
    """取某个首领某个招式的蓄力帧；缺图返回空表（退回程序化预警形状）。"""
    key = (sprite, ability)
    cached = _BOSS_WINDUP_CACHE.get(key)
    if cached is not None:
        return cached
    frames: list[pygame.Surface] = []
    for index in range(BOSS_WINDUP_FRAMES):
        path = resource_path("assets") / "sprites" / f"{sprite}_windup_{ability}_{index}.png"
        if not path.exists():
            frames = []
            break
        try:
            frames.append(pygame.image.load(str(path)).convert_alpha())
        except (OSError, pygame.error):
            frames = []
            break
    _BOSS_WINDUP_CACHE[key] = frames
    return frames


# 美术清单 §17：区域弹体外壳（assets/sprites/enemy_{region}_proj_{ability}.png）
_REGION_PROJ_CACHE: dict[tuple[int, str], pygame.Surface | None] = {}
REGION_PROJ_ABILITY = {"line": "aimed", "aimed": "aimed", "homing": "homing",
                       "area": "burst"}


def enemy_region_projectile(region: int, shape: str) -> pygame.Surface | None:
    """取某个区域的弹体外壳；缺图返回 None（弹体照原样画）。"""
    ability = REGION_PROJ_ABILITY.get(shape, "aimed")
    key = (region, ability)
    if key in _REGION_PROJ_CACHE:
        return _REGION_PROJ_CACHE[key]
    path = resource_path("assets") / "sprites" / f"enemy_{region}_proj_{ability}.png"
    shell = None
    if path.exists():
        try:
            shell = pygame.image.load(str(path)).convert_alpha()
        except (OSError, pygame.error):
            shell = None
    _REGION_PROJ_CACHE[key] = shell
    return shell


# 提案 §16.5 / 美术清单 §17.4 的全矩阵素材：逐敌种 × 逐元素/招式/区域
_MATRIX_CACHE: dict[str, pygame.Surface | None] = {}


def _enemy_matrix_sprite(name: str) -> pygame.Surface | None:
    """按全矩阵命名取一张素材；缺图返回 None（调用方退回通用素材）。"""
    if name in _MATRIX_CACHE:
        return _MATRIX_CACHE[name]
    path = resource_path("assets") / "sprites" / f"{name}.png"
    sprite = None
    if path.exists():
        try:
            sprite = pygame.image.load(str(path)).convert_alpha()
        except (OSError, pygame.error):
            sprite = None
    _MATRIX_CACHE[name] = sprite
    return sprite


def enemy_hit_frames(kind: str, element: str) -> list[pygame.Surface]:
    """逐敌种逐元素命中特效帧（§16.5 的 enemy_{kind}_hit_{element}_{frame}）。"""
    frames: list[pygame.Surface] = []
    for index in range(4):
        sprite = _enemy_matrix_sprite(f"enemy_{kind}_hit_{element}_{index}")
        if sprite is None:
            return []
        frames.append(sprite)
    return frames


def enemy_kind_projectile_frames(kind: str, attack: str) -> list[pygame.Surface]:
    """逐敌种弹体帧（enemy_{kind}_proj_{attack}_{frame}）。"""
    frames: list[pygame.Surface] = []
    for index in range(4):
        sprite = _enemy_matrix_sprite(f"enemy_{kind}_proj_{attack}_{index}")
        if sprite is None:
            return []
        frames.append(sprite)
    return frames


def enemy_kind_region_shell(kind: str, region: int, ability: str) -> pygame.Surface | None:
    """逐敌种逐区域弹体外壳（enemy_{kind}_{region}_projectile_{ability}.png）。"""
    return _enemy_matrix_sprite(f"enemy_{kind}_{region}_projectile_{ability}")


def enemy_warn_sprite(kind: str, shape: str) -> pygame.Surface | None:
    """逐敌种地面预警形状（enemy_{kind}_warn_{shape}.png）。"""
    return _enemy_matrix_sprite(f"enemy_{kind}_warn_{shape}")


def enemy_state_frames(kind: str, state: str, attack: str,
                       count: int) -> list[pygame.Surface]:
    """逐敌种蓄力/出手/收招帧（enemy_{kind}_{state}_{attack}_{frame}）。"""
    frames: list[pygame.Surface] = []
    for index in range(count):
        sprite = _enemy_matrix_sprite(f"enemy_{kind}_{state}_{attack}_{index}")
        if sprite is None:
            return []
        frames.append(sprite)
    return frames


ENEMY_PROJECTILE_ARTS: tuple[str, ...] = (
    "arena", "orb", "bolt", "eye", "fireball", "needle",
    "crystal", "ice_shard", "holy", "spore", "flame")
_ENEMY_PROJ_CACHE: dict[str, list[pygame.Surface]] = {}


def enemy_projectile_frames(art: str) -> list[pygame.Surface]:
    """取一族弹体贴图（4 帧）。缺任何一帧就当整族没有，避免半套素材闪烁。"""
    cached = _ENEMY_PROJ_CACHE.get(art)
    if cached is not None:
        return cached
    frames: list[pygame.Surface] = []
    for index in range(ENEMY_PROJ_FRAMES):
        path = resource_path("assets") / "sprites" / f"enemy_proj_{art}_{index}.png"
        if not path.exists():
            frames = []
            break
        try:
            image = pygame.image.load(str(path))
            frames.append(image.convert_alpha())
        except (OSError, pygame.error):
            frames = []
            break
    _ENEMY_PROJ_CACHE[art] = frames
    return frames


@dataclass(slots=True)
class EnemyProjectile:
    """敌方弹体。boss_shot=True 时会额外画光环与尖刺（首领招式一眼可辨）。"""

    position: pygame.Vector2
    velocity: pygame.Vector2
    damage: float
    radius: int = 3
    # §7 追魂灯：>0 时弹体朝玩家缓慢转向（追踪弹），0 表示直线弹。
    homing: float = 0.0
    # 招式弹体颜色（提案 §16：不同招式弹体要能一眼区分）
    color: tuple[int, int, int] = (255, 170, 120)
    # >0 时按「玩家最大生命 × ratio」结算（提案 §14.4：首领单次命中 6–10% 最大生命）
    ratio: float = 0.0
    # 弹体轮廓（提案 §16.3）：直线弹 line / 预判弹 aimed / 追踪弹 homing / 区域弹 area
    shape: str = "line"
    # 首领招式弹：额外画旋转光环 + 四根尖刺（和普通小怪的弹一眼分开）
    boss_shot: bool = False
    # 美术清单 §17：区域弹体外壳（1 锈蚀 / 2 潮汐 / 3 温室），0 表示不套
    region: int = 0
    # 提案 §16.5：打出这发弹的敌种（用于逐敌种弹体帧 / 区域外壳）
    owner_kind: str = ""
    # 弹体美术族（提案 §16.2）：有 enemy_proj_{art}_*.png 就画分帧贴图，空串则画程序化形状
    art: str = ""
    # 已飞行时间：只用来挑动画帧
    age: float = 0.0

    def update(self, dt: float, target: pygame.Vector2 | None = None) -> None:
        if self.homing > 0 and target is not None:
            speed = self.velocity.length()
            desired = target - self.position
            if speed > 0 and desired.length_squared() > 1e-6:
                turn = min(1.0, self.homing * dt)
                steered = self.velocity.normalize().lerp(desired.normalize(), turn)
                if steered.length_squared() > 1e-6:
                    self.velocity = steered.normalize() * speed
        self.position += self.velocity * dt
        self.age += dt

    def draw(self, surface: pygame.Surface) -> None:
        """招式弹体：**按攻击含义区分轮廓**（提案 §16.3），不再所有弹一个方块。

        - line：沿飞行方向的细长条（直线瞄准/炮击）
        - aimed：带箭头的预判弹（方向一眼可读）
        - homing：带尾迹与「眼」的追踪弹
        - area：圆形区域弹
        统一 1px 深描边 + ≥2×2 白色核心，深色地板上也读得出。
        """
        cx = round(self.position.x)
        cy = round(self.position.y)
        r = max(2, self.radius)
        direction = (self.velocity.normalize() if self.velocity.length_squared()
                     else pygame.Vector2(1, 0))
        if self.region:
            # §17.4：优先用「逐敌种逐区域」外壳，缺图退回区域通用外壳
            ability = REGION_PROJ_ABILITY.get(self.shape, "aimed")
            shell = None
            if self.owner_kind:
                shell = enemy_kind_region_shell(self.owner_kind, self.region, ability)
            if shell is None:
                shell = enemy_region_projectile(self.region, self.shape)
            if shell is not None:
                surface.blit(shell, shell.get_rect(center=(cx, cy)))
        if self.owner_kind:
            # §16.5：逐敌种弹体帧（不覆盖元素核心时也能读出是谁打的）
            kind_frames = enemy_kind_projectile_frames(self.owner_kind, self.shape)
            if kind_frames:
                frame = kind_frames[int(self.age * ENEMY_PROJ_FPS) % len(kind_frames)]
                surface.blit(frame, frame.get_rect(center=(cx, cy)))
                return
        if self.boss_shot:
            # 首领招式弹：先铺一层旋转光环 + 四根尖刺，再做原本的弹体绘制
            halo = max(r + 3, r * 2)
            pygame.draw.circle(surface, HUD_LAYOUT.INK, (cx, cy), halo + 1, 1)
            angle_offset = (pygame.time.get_ticks() % 900) / 900.0 * 90.0
            for step in range(4):
                angle = 90.0 * step + angle_offset
                inner = pygame.Vector2(halo - 1, 0).rotate(angle)
                outer = pygame.Vector2(halo + 3, 0).rotate(angle)
                pygame.draw.line(surface, self.color,
                                 (round(cx + inner.x), round(cy + inner.y)),
                                 (round(cx + outer.x), round(cy + outer.y)), 1)
            pygame.draw.circle(surface, self.color, (cx, cy), halo, 1)
        if self.art:
            frames = enemy_projectile_frames(self.art)
            if frames:
                # 朝向按 45° 取整：像素贴图只转八个方向，斜 20° 会糊成一团
                angle = -direction.angle_to(pygame.Vector2(1, 0))
                snapped = round(angle / 45.0) * 45.0
                frame = frames[int(self.age * ENEMY_PROJ_FPS) % len(frames)]
                image = (pygame.transform.rotate(frame, snapped)
                         if abs(snapped) > 1 else frame)
                surface.blit(image, image.get_rect(center=(cx, cy)))
                return
        if self.shape == "line":
            tail = (round(cx - direction.x * r * 3), round(cy - direction.y * r * 3))
            pygame.draw.line(surface, HUD_LAYOUT.INK, tail, (cx, cy), r * 2 + 2)
            pygame.draw.line(surface, self.color, tail, (cx, cy), r * 2)
        elif self.shape == "aimed":
            tip = (round(cx + direction.x * r * 2), round(cy + direction.y * r * 2))
            left = pygame.Vector2(-direction.y, direction.x) * r
            points = [tip,
                      (round(cx - direction.x * r + left.x), round(cy - direction.y * r + left.y)),
                      (round(cx - direction.x * r - left.x), round(cy - direction.y * r - left.y))]
            pygame.draw.polygon(surface, HUD_LAYOUT.INK, points, 2)
            pygame.draw.polygon(surface, self.color, points)
        elif self.shape == "homing":
            pygame.draw.circle(surface, HUD_LAYOUT.INK, (cx, cy), r + 1)
            pygame.draw.circle(surface, self.color, (cx, cy), r)
            # 眼：朝向 + 尾迹
            eye = (round(cx + direction.x * r * 0.5), round(cy + direction.y * r * 0.5))
            pygame.draw.rect(surface, (255, 255, 255), (eye[0] - 1, eye[1] - 1, 2, 2))
            tail = (round(cx - direction.x * r * 3), round(cy - direction.y * r * 3))
            pygame.draw.line(surface, self.color, tail, (cx, cy), 1)
        else:      # area
            pygame.draw.circle(surface, HUD_LAYOUT.INK, (cx, cy), r + 2)
            pygame.draw.circle(surface, self.color, (cx, cy), r + 1)
            pygame.draw.circle(surface, (255, 255, 255), (cx, cy), max(2, r - 1), 1)


@dataclass(slots=True)
class SectorPulse:
    """最终首领阶段二的安全扇区（提案 §14.3 / 策划案 §12）。

    安全角内不受伤害；危险区（圆环的其余部分）在预警结束时灼伤玩家。
    预警 0.72 秒、半径 150、半角 42°，轮换后玩家有时间走进安全角。
    """

    position: pygame.Vector2
    safe_angle: float = 0.0
    half_width: float = SECTOR_HALF_WIDTH
    radius: float = SECTOR_RADIUS
    warning: float = SECTOR_WARNING
    ratio: float = SECTOR_DAMAGE_RATIO
    resolved: bool = False
    beam_time: float = 0.0

    def update(self, dt: float) -> None:
        if self.warning > 0:
            self.warning -= dt

    def draw(self, surface: pygame.Surface) -> None:
        """安全角画青绿实心扇 + 边界线；危险区画红橙虚线弧（不靠颜色也读得出）。"""
        centre = (round(self.position.x), round(self.position.y))
        points = [centre]
        for step in range(13):
            angle = self.safe_angle - self.half_width + (self.half_width * 2 / 12) * step
            dot = pygame.Vector2(self.radius, 0).rotate(angle)
            points.append((round(self.position.x + dot.x), round(self.position.y + dot.y)))
        if self.warning > 0:
            pygame.draw.polygon(surface, (36, 78, 68), points)
            pygame.draw.polygon(surface, (0x6E, 0xE2, 0xC8), points, 1)
            # 危险区：沿圆周画断续红弧。
            # 以前是「整片弧一帧亮一帧灭」（10Hz 硬闪），配上满屏小怪会闪得看不清；
            # 现在改成两档亮度呼吸，图形始终在，只是明暗在动。
            bright = int(self.warning * 6) % 2 == 0
            arc_color = (255, 82, 131) if bright else (168, 62, 88)
            for step in range(28):
                angle = self.safe_angle + self.half_width + 3.0 + step * 10.8
                if angle > self.safe_angle + 360.0 - self.half_width - 3.0:
                    break
                dot = pygame.Vector2(self.radius, 0).rotate(angle)
                pygame.draw.rect(surface, arc_color,
                                 (round(self.position.x + dot.x),
                                  round(self.position.y + dot.y), 2, 2))
        if self.beam_time > 0:
            # 结算余辉：危险区被扫过的一瞬间整片压暗红
            for step in range(13):
                angle = self.safe_angle + self.half_width + (360 - self.half_width * 2) / 12 * step
                dot = pygame.Vector2(self.radius, 0).rotate(angle)
                pygame.draw.line(surface, (255, 120, 96), centre,
                                 (round(self.position.x + dot.x),
                                  round(self.position.y + dot.y)), 1)


@dataclass(slots=True)
class GroundStrike:
    position: pygame.Vector2
    warning_time: float = 0.72
    radius: int = 14
    damage: float = 16.0
    # >0 时按「玩家最大生命 × ratio」结算（首领砸地 = 8% 最大生命）
    ratio: float = 0.0
    # 地面预警形状（提案 §16.3）：circle 落点 / line 直线 / cross 裂线
    shape: str = "circle"
    # 预警朝向（line/cross 用）
    angle: float = 0.0
    resolved: bool = False
    kind: str = "strike"
    # §8.2 C23 寂静铃：预警图形压暗（本作暂无音频，「失去听觉提示」用这个表达）
    dimmed: bool = False
    # 预警时长是否已被寂静铃延长过（只延长一次，避免每帧复利）
    extended: bool = False

    def update(self, dt: float) -> None:
        self.warning_time -= dt

    def draw(self, surface: pygame.Surface) -> None:
        """地面预警：形状按招式区分（提案 §16.3），且**不只靠颜色**表达危险。"""
        if self.warning_time > 0:
            color = (120, 60, 78) if self.dimmed else (255, 82, 131)
        else:
            color = (150, 130, 96) if self.dimmed else (255, 210, 130)
        cx, cy = round(self.position.x), round(self.position.y)
        # 用户口径：预警必须是「实心区域」，空心线在混战里看不清。
        filled = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        if self.shape == "line":
            # 直线炮击：实心长条 + 尖端箭头（区域与判定范围一致）
            direction = pygame.Vector2(1, 0).rotate(self.angle)
            normal = pygame.Vector2(-direction.y, direction.x)
            start = pygame.Vector2(cx, cy) - direction * 6
            end = pygame.Vector2(cx, cy) + direction * (self.radius * 2.2)
            half = self.radius * 0.5
            quad = [start + normal * half, end + normal * half,
                    end - normal * half, start - normal * half]
            pygame.draw.polygon(filled, (*color, 105), [(round(p.x), round(p.y)) for p in quad])
            tip_left = end + normal * half
            tip_right = end - normal * half
            tip = end + direction * self.radius * 0.5
            pygame.draw.polygon(filled, (*color, 150),
                                [(round(tip.x), round(tip.y)),
                                 (round(tip_left.x), round(tip_left.y)),
                                 (round(tip_right.x), round(tip_right.y))])
            surface.blit(filled, (0, 0))
            pygame.draw.polygon(surface, color, [(round(p.x), round(p.y)) for p in quad], 1)
            return
        if self.shape == "cross":
            # 裂线：实心十字带 + 中心方块
            arm = self.radius
            thick = max(4, self.radius // 2)
            pygame.draw.rect(filled, (*color, 110), (cx - arm, cy - thick // 2,
                                                     arm * 2, thick))
            pygame.draw.rect(filled, (*color, 110), (cx - thick // 2, cy - arm,
                                                     thick, arm * 2))
            pygame.draw.rect(filled, (*color, 200), (cx - 4, cy - 4, 8, 8))
            surface.blit(filled, (0, 0))
            pygame.draw.rect(surface, color, (cx - arm, cy - thick // 2, arm * 2, thick), 1)
            pygame.draw.rect(surface, color, (cx - thick // 2, cy - arm, thick, arm * 2), 1)
            return
        # 默认：实心落点圆 + 内圈刻度（区域即判定范围）
        pygame.draw.circle(filled, (*color, 105), (cx, cy), self.radius)
        pygame.draw.circle(filled, (*color, 170), (cx, cy), max(3, self.radius // 2))
        surface.blit(filled, (0, 0))
        pygame.draw.circle(surface, color, (cx, cy), self.radius, 2)
        if self.warning_time > 0:
            inner = max(3, self.radius // 2)
            pygame.draw.circle(surface, color, (cx, cy), inner, 1)


@dataclass(slots=True)
class SpecialMarker:
    position: pygame.Vector2
    warning_time: float
    radius: int
    color: tuple[int, int, int]
    shape: str = "circle"
    # 大招先建立全部预警，但只在自己的窗口内点亮（start_after 之前的 warning_time 不流逝）。
    start_after: float = 0.0
    age: float = 0.0
    total_warning: float = field(init=False)
    # 锁定跟随：远程大招的落点预警跟着目标走，预警框画在哪就炸在哪。
    follow: "Enemy | None" = None

    def __post_init__(self) -> None:
        self.total_warning = max(0.01, self.warning_time)

    def sync_follow(self) -> None:
        """目标还活着就把预警框挪到它脚下；死了就留在最后一次位置。"""
        target = self.follow
        if target is not None and target.health > 0 and not target.burrowed:
            self.position = pygame.Vector2(target.position)

    def draw(self, surface: pygame.Surface, bounds: pygame.Rect) -> None:
        if self.age < self.start_after:
            return
        if self.shape == "line":
            if self.warning_time <= 0:
                return
            color = (255, 255, 232) if int(self.warning_time * 12) % 2 == 0 else self.color
            pygame.draw.line(surface, color, (bounds.left + 4, round(self.position.y)),
                             (bounds.right - 4, round(self.position.y)), 2)
            return
        center = (round(self.position.x), round(self.position.y))
        if self.warning_time <= 0:
            pygame.draw.circle(surface, self.color, center, max(3, self.radius // 2), 1)
            pygame.draw.line(surface, self.color, (center[0] - 3, center[1] - 3),
                             (center[0] + 3, center[1] + 3), 1)
            pygame.draw.line(surface, self.color, (center[0] - 3, center[1] + 3),
                             (center[0] + 3, center[1] - 3), 1)
            return
        color = (255, 255, 232) if int(self.warning_time * 12) % 2 == 0 else self.color
        # 预警范围：方框 + 45 度斜线（比细圆环更容易读成"危险区"）
        radius = self.radius
        rect = pygame.Rect(center[0] - radius, center[1] - radius, radius * 2, radius * 2)
        pygame.draw.rect(surface, color, rect, 1)
        for offset in range(-radius * 2, radius * 2, 4):
            x1 = rect.left + max(0, offset)
            y1 = rect.top + max(0, -offset)
            x2 = rect.left + min(radius * 2, offset + radius * 2)
            y2 = rect.top + min(radius * 2, radius * 2 - offset)
            if x1 <= x2:
                pygame.draw.line(surface, color, (x1, y1), (x2, y2), 1)
        # 四角实心角标，强调边界
        for corner_x, corner_y, dx, dy in (
                (rect.left, rect.top, 1, 1), (rect.right, rect.top, -1, 1),
                (rect.left, rect.bottom, 1, -1), (rect.right, rect.bottom, -1, -1)):
            pygame.draw.line(surface, color, (corner_x, corner_y), (corner_x + 4 * dx, corner_y), 2)
            pygame.draw.line(surface, color, (corner_x, corner_y), (corner_x, corner_y + 4 * dy), 2)
        # 落弹指示：从上方落下的短竖线
        progress = max(0.0, min(1.0, 1.0 - self.warning_time / self.total_warning))
        falling_y = round(center[1] - 26 + progress * 26)
        pygame.draw.line(surface, (255, 245, 207), (center[0], falling_y - 6),
                         (center[0], falling_y), 2)


@dataclass(slots=True)
class SpecialCast:
    """一次大招释放：事件表 + 逐目标命中计数（替代原来的裸 dict）。"""

    name: str
    tag: str
    base_damage: float
    # (绝对触发时间, 落点/剑路锚点, 波次或轮次)
    events: list[tuple[float, pygame.Vector2, int]] = field(default_factory=list)
    age: float = 0.0
    next_index: int = 0
    total_hits: dict[int, int] = field(default_factory=dict)
    wave_hits: dict[tuple[int, int], int] = field(default_factory=dict)
    # 已经生成但尚未结算的剑路扫击 / 落弹批次，全部收尾后本次大招才结束。
    pending_effects: int = 0
    # 按 id(enemy) 计数期间必须持有引用，否则敌人被回收后 id 会复用到新敌人身上。
    observed: list[Enemy] = field(default_factory=list)
    # 落弹/预警要跟着锁定的敌人走（见 _launch_special 的远程分支）。
    follows: list["Enemy | None"] = field(default_factory=list)
    # 本次施放的预计总时长（最后一个事件 + 收尾尾巴），HUD 用它显示倒计时
    duration: float = 0.0


@dataclass(slots=True)
class LaneSweep:
    """一条横向剑路：刀刃自左向右扫过，逐帧判定经过的目标。"""

    y: float
    x: float
    cast: SpecialCast
    wave: int
    speed: float = 1500.0
    time_left: float = 0.32
    half_width: float = 6.0
    color: tuple[int, int, int] = MELEE_SPECIAL_COLOR

    def draw(self, surface: pygame.Surface, bounds: pygame.Rect) -> None:
        head = round(self.x)
        tail = max(bounds.left, head - 46)
        pygame.draw.line(surface, self.color, (tail, round(self.y)), (head, round(self.y)), 2)
        if bounds.left <= head <= bounds.right:
            pygame.draw.line(surface, (255, 255, 236), (head - 3, round(self.y) - 4),
                             (head, round(self.y)), 1)
            pygame.draw.line(surface, (255, 255, 236), (head - 3, round(self.y) + 4),
                             (head, round(self.y)), 1)


@dataclass(slots=True)
class Meteor:
    """天象元素仪的陨石本体：从高空斜砸下来，落地那一刻才由 cast 事件结算。

    旧实现没有下落过程 —— 预警框闪完就"凭空"炸一下，玩家看不到陨石。
    这里补上 0.32 秒的真实下落：拖尾、地面阴影、落点准星一起跟着走。
    """

    target: pygame.Vector2
    element: str
    delay: float = 0.0          # 距离开始下落的剩余时间
    flight: float = 0.32
    elapsed: float = 0.0
    impact_radius: int = 24

    @property
    def started(self) -> bool:
        return self.delay <= 0.0

    @property
    def progress(self) -> float:
        return 0.0 if not self.started else min(1.0, self.elapsed / max(0.01, self.flight))

    def update(self, dt: float) -> bool:
        """返回是否继续存在。"""
        if not self.started:
            self.delay -= dt
            if self.delay > 0:
                return True
            dt = -self.delay          # 把本帧多出来的时间补给它
            self.delay = 0.0
        self.elapsed += max(0.0, dt)
        return self.elapsed < self.flight

    def _height(self, progress: float) -> float:
        return 104.0 * (1.0 - progress)

    def draw(self, surface: pygame.Surface) -> None:
        if not self.started:
            return
        palette = element_terrain.ELEMENT_PALETTE.get(
            self.element, element_terrain.ELEMENT_PALETTE["arcane"])
        color, light, dark, ink = palette
        progress = self.progress
        tx, ty = round(self.target.x), round(self.target.y)
        # 地面落点：随下落实心化的准星（越近越亮）
        ring = max(6, round(self.impact_radius * (0.35 + 0.65 * progress)))
        pygame.draw.circle(surface, light, (tx, ty), ring, 1)
        pygame.draw.line(surface, light, (tx - ring - 3, ty), (tx - ring + 1, ty), 1)
        pygame.draw.line(surface, light, (tx + ring - 1, ty), (tx + ring + 3, ty), 1)
        pygame.draw.line(surface, light, (tx, ty - ring - 3), (tx, ty - ring + 1), 1)
        pygame.draw.line(surface, light, (tx, ty + ring - 1), (tx, ty + ring + 3), 1)
        # 地面阴影：越小越暗，制造"从天而降"的纵深
        shadow_w = max(4, round(self.impact_radius * 0.9 * (0.35 + 0.65 * progress)))
        shadow = pygame.Rect(0, 0, shadow_w * 2, max(3, shadow_w))
        shadow.center = (tx, ty)
        shade_surface = pygame.Surface((shadow.width, shadow.height), pygame.SRCALPHA)
        pygame.draw.ellipse(shade_surface, (*ink, 150), shade_surface.get_rect())
        surface.blit(shade_surface, shadow)
        # 陨石本体：斜向下落，带 5 段渐隐拖尾
        height = self._height(progress)
        head_x = self.target.x + height * 0.34
        head_y = self.target.y - height
        for index in range(9, 0, -1):
            back = index * 0.042
            tail_progress = max(0.0, progress - back)
            tail_height = self._height(tail_progress)
            tail_x = self.target.x + tail_height * 0.34
            tail_y = self.target.y - tail_height
            radius = max(1, 5 - index // 2)
            fade = 1.0 - index / 10.0
            tint = tuple(max(0, min(255, round(channel * (0.30 + 0.70 * fade))))
                         for channel in color)
            pygame.draw.circle(surface, tint, (round(tail_x), round(tail_y)), radius)
        pygame.draw.circle(surface, dark, (round(head_x), round(head_y)), 6)
        pygame.draw.circle(surface, color, (round(head_x), round(head_y)), 5)
        pygame.draw.circle(surface, light, (round(head_x), round(head_y)), 3)
        pygame.draw.circle(surface, (255, 255, 248), (round(head_x), round(head_y)), 1)


@dataclass(slots=True)
class SkyfallShell:
    """苍穹裁决的落弹：从高处飞向锁定落点，落地才结算。"""

    position: pygame.Vector2
    target: pygame.Vector2
    cast: SpecialCast
    wave: int
    time_left: float = 0.28
    color: tuple[int, int, int] = SUMMON_SPECIAL_COLOR
    total_time: float = 0.28
    # 锁定的敌人：飞行途中一直修正落点（旧版锁死施放瞬间的坐标，几乎必然落空）
    follow: "Enemy | None" = None
    drop_height: float = 34.0

    def sync_follow(self) -> None:
        """每帧修正落点，并让弹体真的从高空往落点掉下来。

        旧实现只在创建时算一次 position，弹体整段飞行都停在高空，
        看起来像"凭空在目标头顶消失"。
        """
        target = self.follow
        if target is not None and target.health > 0 and not target.burrowed:
            self.target = pygame.Vector2(target.position)
        progress = 1.0 - max(0.0, self.time_left) / max(0.01, self.total_time)
        self.position = pygame.Vector2(self.target.x,
                                       self.target.y - self.drop_height * (1.0 - min(1.0, progress)))

    def draw(self, surface: pygame.Surface) -> None:
        center = (round(self.position.x), round(self.position.y))
        # 下落光束：越接近落地越亮，让"天基炮砸下来"这件事看得见
        progress = 1.0 - max(0.0, self.time_left) / max(0.01, self.total_time)
        beam = 18 + round(22 * progress)
        pygame.draw.line(surface, (255, 214, 140), (center[0], center[1] - beam),
                         (center[0], center[1] - 3), 1)
        pygame.draw.line(surface, (255, 248, 220), (center[0], center[1] - beam // 2),
                         (center[0], center[1] - 3), 1)
        pygame.draw.rect(surface, self.color, (center[0] - 2, center[1] - 2, 4, 4))
        pygame.draw.rect(surface, (255, 248, 220), (center[0] - 1, center[1] - 1, 2, 2))
        # 地面落点提示：十字 + 方框，指出"砸这里"
        tx, ty = round(self.target.x), round(self.target.y)
        pygame.draw.line(surface, self.color, (tx - 4, ty - 4), (tx + 4, ty + 4), 1)
        pygame.draw.line(surface, self.color, (tx - 4, ty + 4), (tx + 4, ty - 4), 1)


@dataclass(slots=True)
class ElementalGround:
    position: pygame.Vector2
    element: str
    time_left: float = 5.0
    tick_timer: float = 0.8
    radius: int = 18
    intensity: float = 5.4

    def draw(self, surface: pygame.Surface) -> None:
        """元素地形：五种元素各自一套地貌美术（见 element_terrain）。

        以前只是一个色圆 + 一个叉，玩家反馈「看不出陨石留下了什么地形」。
        现在火=焦壳裂隙、冰=冰面冰刺、雷=焦痕电弧、毒=冒泡沼泽、奥术=符文环。
        """
        center = (round(self.position.x), round(self.position.y))
        # 剩余时间越少越暗（最后 1 秒淡出），并叠一层 0.7–1.0 的呼吸
        life = max(0.0, min(1.0, self.time_left / 1.0))
        breathe = 0.82 + 0.18 * math.sin(self.time_left * 5.0)
        element_terrain.draw_terrain(surface, self.element, center,
                                     self.radius, pulse=min(1.0, life) * breathe)


@dataclass(slots=True)
class AutoWeapon:
    cooldown: float = 0.0
    interval: float = 0.58
    range: float = 150.0
    projectile_speed: float = 420.0
    damage: float = 12.0
    attack_timer: float = 0.0
    # 弹速倍率：由道具（提案 §13.8.1 长管）按武器标签每帧设置，不改原表数值
    velocity_scale: float = 1.0
    # 提案 §13.8.2 星针：这一发穿透到第 3 个目标后插减速针
    pierce_needle: bool = False
    # 提案 §13.8.2 深钻头：蓄势完成后这一发穿盾
    shield_pierce_ready: bool = False
    # 提案 §13.10-B 静步：锁定开火方向（None 表示正常索敌）
    aim_lock: pygame.Vector2 | None = None
    # 提案 §13.10-B 寻脉：优先索敌这个 id
    preferred_target_id: int = -1
    aim_direction: pygame.Vector2 = field(default_factory=lambda: pygame.Vector2(1, 0))
    muzzle_position: pygame.Vector2 = field(default_factory=pygame.Vector2)
    muzzle_set: bool = False
    # 该槽位的锻造等级（1–5）：Lv3 起解锁机制、Lv5 改变攻击行为
    forged_level: int = 0
    # 法术武器的「施法」节奏：符文落雷 / 冰牢 / 火线各有自己的冷却与待结算列表
    special_timer: float = 0.0
    pending_strikes: list[pygame.Vector2] = field(default_factory=list)
    # 本房的障碍物（选目标时用来判断视线是否被挡住）
    obstacles: list[pygame.Rect] = field(default_factory=list)
    tag: str = "ranged"
    crit_chance: float = 0.0
    crit_damage: float = 0.0
    knockback: float = 0.0
    rng: random.Random = field(default_factory=random.Random)
    pierce: int = 0
    # 过热弹仓：这一发是「满格穿透弹」（发射后由 app 清掉标记）
    overheat_shot: bool = False
    split: int = 0
    echo_pulse: bool = False
    homing_turn_rate: float = 0.0
    ricochet: int = 0
    element: str = "none"
    # §3 弹体库键（来自 weapons.json），决定这颗弹怎么画
    bullet: str = ""
    last_critical: bool = False
    last_target_ids: set[int] = field(default_factory=set)
    # 提前量瞄准用的目标上一帧位置缓存
    last_seen: dict[int, pygame.Vector2] = field(default_factory=dict)
    # 目标退化时的兜底方向（按武器确定，保证可复现）
    rng_direction: float = 0.0

    def _lead_target(self, player_position: pygame.Vector2, enemy: "Enemy") -> pygame.Vector2:
        """估算目标提前量位置：目标越远、越快，提前越多。

        没有这个，就算弹速再高也追不上横向移动的快速怪。
        用「位置差分」估计目标速度向量（无需改动 Enemy 的字段）。
        """
        target = enemy.position - player_position
        distance = target.length()
        if distance <= 1.0:
            return enemy.position.copy()
        speed = max(1.0, self.projectile_speed)
        enemy_speed = float(getattr(enemy, "speed", 0.0))
        if enemy_speed <= 0.0:
            return enemy.position.copy()
        previous = self.last_seen.get(id(enemy))
        self.last_seen[id(enemy)] = pygame.Vector2(enemy.position)
        if previous is None:
            return enemy.position.copy()
        velocity = pygame.Vector2(enemy.position) - previous
        if velocity.length_squared() < 1e-6:
            return enemy.position.copy()
        velocity = velocity.normalize() * enemy_speed
        # 迭代两次求飞行时间，收敛更快
        flight = distance / speed
        for _ in range(2):
            aim = enemy.position + velocity * flight
            flight = max(0.0, (aim - player_position).length()) / speed
        return enemy.position + velocity * flight
    def update(
        self,
        dt: float,
        player: Player,
        enemies: list[Enemy],
        projectiles: list[Projectile],
        on_hit: Callable[[Enemy, str, float, str], None] | None = None,
        claimed: set[int] | None = None,
    ) -> None:
        """claimed: 本轮已被其它武器槽锁定的目标 id 集合，用来分散火力。"""
        self.cooldown = max(0.0, self.cooldown - dt)
        self.attack_timer = max(0.0, self.attack_timer - dt)
        self.last_target_ids = set()
        player_position = pygame.Vector2(player.x, player.y)
        if self.cooldown > 0:
            return
        attack_range = 38 if self.tag == "melee" else self.range
        candidates = [enemy for enemy in enemies
                      if enemy.health > 0
                      and enemy.position.distance_squared_to(player_position) <= attack_range * attack_range]
        if not candidates:
            return
        # 四把武器独立瞄准：优先挑还没被其它槽锁定的敌人，避免火力全砸同一个。
        off_limits = claimed or set()
        free = [item for item in candidates if id(item) not in off_limits]
        pool = free if free else candidates
        if self.preferred_target_id >= 0:
            marked = [item for item in pool if id(item) == self.preferred_target_id]
            if marked:
                pool = marked
        pool = self._prefer_clear_line(pool, player_position)
        enemy = min(pool, key=lambda item: item.position.distance_squared_to(player_position))
        self.last_target_ids = {id(enemy)}
        # 前置瞄准：按目标移速与弹速估算提前量，否则打不到横向移动的快速怪
        # 弹体从枪口（武器模块）射出，因此方向必须**从枪口算起**，
        # 否则轨迹会整体横向平移一个轨道半径，近距离目标就打不中。
        origin = (pygame.Vector2(self.muzzle_position) if self.muzzle_set
                  else pygame.Vector2(player_position))
        aim_point = self._lead_target(origin, enemy)
        target = aim_point - origin
        if target.length_squared() > 1e-6:
            direction = target.normalize()
        else:
            fallback = pygame.Vector2(enemy.x - origin.x, enemy.y - origin.y)
            direction = (fallback.normalize() if fallback.length_squared() > 1e-6
                         else pygame.Vector2(1, 0).rotate(self.rng_direction))
        if self.aim_lock is not None and self.aim_lock.length_squared() > 1e-6:
            # 静步（提案 §13.10-B）：锁定闪避方向开火，而不是继续自动索敌
            direction = self.aim_lock.normalize()
        self.aim_direction = direction
        # 枪口由外部（GameApp 按武器模块位置）设置；这里只做兜底，
        # 避免覆盖成玩家中心导致弹体从身体里冒出来。
        if not self.muzzle_set:
            self.muzzle_position.update(player.x, player.y)
            self.muzzle_set = True
        # 目标贴脸时（比枪口还近）不能从枪口出膛 —— 弹体会生成在目标背后直接飞走，
        # 玩家反馈「怪靠太近远程武器几乎打不中」就是这么来的。
        # 这里把出膛点拉回到玩家中心，保证弹体一定从目标前方飞出。
        if (pygame.Vector2(self.muzzle_position) - aim_point).length() < SPAWN_CLEARANCE:
            self.muzzle_position.update(player.x, player.y)
        if self.tag == "melee":
            for victim in candidates:
                to_victim = victim.position - player_position
                victim_direction = to_victim.normalize() if to_victim.length_squared() else direction
                if victim_direction.dot(direction) < 0.64:
                    continue
                critical = self.rng.random() < self.crit_chance
                self.last_critical = critical
                hit_damage = self.damage * (1.5 + self.crit_damage if critical else 1.0)
                victim.take_damage(hit_damage,
                                   victim_direction * (MELEE_KNOCKBACK * (1 + self.knockback)))
                if on_hit is not None:
                    on_hit(victim, self.element, hit_damage, "melee")
            self.last_target_ids = {id(victim) for victim in candidates}
            self.attack_timer = 0.16
        else:
            speed_scale = {"spell": 0.68, "ranged": 1.0, "summon": 0.82}.get(self.tag, 1.0)
            damage_scale = {"spell": 0.9, "ranged": 1.0, "summon": 0.75}.get(self.tag, 1.0)
            origin = pygame.Vector2(self.muzzle_position)
            # 法术弹与远程弹要能一眼分开（玩家反馈「法术子弹和远程子弹差不多」）：
            # 法术是**大颗、慢速、会拐弯的法球**（默认带轻微追踪），远程是**小而快的直线弹**。
            if self.tag == "spell":
                bullet_radius = 4
                homing = max(self.homing_turn_rate, SPELL_BASE_HOMING)
            else:
                bullet_radius = 2
                homing = self.homing_turn_rate
            if self.overheat_shot:
                # 满格那一发打出去：清掉标记（热量由 app 侧在下一帧统一清空）
                self.overheat_shot = False
            projectiles.append(Projectile(origin,
                                          direction * self.projectile_speed * speed_scale
                                          * self.velocity_scale,
                                          damage=self.damage * damage_scale, tag=self.tag,
                                          radius=bullet_radius,
                                          pierce=self.pierce,
                                          piercing=self.pierce > 0, echo_marked=self.echo_pulse,
                                          homing_turn_rate=homing,
                                          ricochet=self.ricochet, element=self.element,
                                          bullet=self.bullet, forge_tier=self.forged_level,
                                          pierce_needle=self.pierce_needle,
                                          ignore_shield=self.shield_pierce_ready))
            # 分裂弹：数量封顶 2 组、每发只给 35%（原来 55%，叠几件就能秒一切）
            for side in range(min(MAX_SPLIT_GROUPS, self.split)):
                angle = 12 * (side + 1)
                for sign in (-1, 1):
                    projectiles.append(Projectile(pygame.Vector2(origin),
                                                  direction.rotate(sign * angle) * self.projectile_speed,
                                                  damage=self.damage * SPLIT_FRAGMENT_DAMAGE, tag=self.tag,
                                                  pierce=self.pierce,
                                                  piercing=self.pierce > 0, split_shot=True,
                                                  echo_marked=self.echo_pulse,
                                                  homing_turn_rate=self.homing_turn_rate,
                                                  ricochet=self.ricochet, element=self.element,
                                                  bullet="fragment" if self.split else self.bullet,
                                                  forge_tier=self.forged_level))
            # ---- 法术武器的元素语法（提案 §4：火线 / 冰牢 / 落雷符阵）----
            if self.tag == "spell":
                self.special_timer = max(0.0, self.special_timer - self.interval)
                element = self.element
                if element == "fire" and self.special_timer <= 0:
                    # 火线：一发高速穿透光束，沿路烧穿一排敌人
                    self.special_timer = 3.0
                    projectiles.append(Projectile(
                        pygame.Vector2(origin),
                        direction * self.projectile_speed * 1.7,
                        damage=self.damage * 0.8, tag="spell", radius=4,
                        pierce=6, piercing=True, element="fire",
                        bullet=self.bullet, forge_tier=self.forged_level))
                elif element == "lightning" and self.special_timer <= 0:
                    # 落雷符阵：在目标脚下布阵，0.45 秒后落雷（app 负责生成）
                    self.special_timer = 3.2
                    self.pending_strikes.append(pygame.Vector2(enemy.position))
                elif element == "ice" and self.special_timer <= 0:
                    # 冰牢：这一发命中会把目标冻在原地
                    self.special_timer = 3.0
                    projectiles.append(Projectile(
                        pygame.Vector2(origin),
                        direction * self.projectile_speed * 0.9,
                        damage=self.damage * 0.6, tag="spell", radius=3,
                        element="ice", freeze_on_hit=True,
                        bullet=self.bullet, forge_tier=self.forged_level))
            self.attack_timer = 0.14
        self.cooldown = self.interval

    @staticmethod
    def _line_is_clear(origin: pygame.Vector2, target: pygame.Vector2,
                       obstacles: list[pygame.Rect]) -> bool:
        """直线是否被障碍物挡住（每 6px 采一个点，够快也够准）。"""
        if not obstacles:
            return True
        offset = target - origin
        length = offset.length()
        if length <= 1e-6:
            return True
        step = 6.0
        steps = max(1, int(length / step))
        for index in range(1, steps):
            point = origin + offset * (index / steps)
            for obstacle in obstacles:
                if obstacle.collidepoint(point.x, point.y):
                    return False
        return True

    def _prefer_clear_line(self, pool: list[Enemy],
                           player_position: pygame.Vector2) -> list[Enemy]:
        """优先打得到的目标：有直线通畅的就不打躲在障碍物后面的。

        玩家反馈「怪靠太近时远程武器几乎打不中」——其中一部分是
        武器一直在瞄被柱子挡住的怪，弹体全被障碍物吃掉。
        """
        obstacles = getattr(self, "obstacles", None) or []
        if not obstacles or len(pool) <= 1:
            return pool
        clear = [enemy for enemy in pool
                 if self._line_is_clear(player_position, enemy.position, obstacles)]
        return clear if clear else pool

    def draw(self, surface: pygame.Surface, player: Player) -> None:
        if self.attack_timer <= 0:
            return
        origin = pygame.Vector2(player.x, player.y)
        tip = origin + self.aim_direction * 13
        if self.tag == "melee":
            arc_points = [origin + self.aim_direction.rotate(angle) * 27 for angle in range(-50, 51, 10)]
            pygame.draw.lines(surface, (255, 239, 179), False,
                              [(round(point.x), round(point.y)) for point in arc_points], 3)
            pygame.draw.line(surface, (255, 255, 220),
                             (round(origin.x), round(origin.y)),
                             (round(tip.x), round(tip.y)), 2)
        else:
            color = {"spell": (151, 213, 255), "summon": (255, 151, 92)}.get(self.tag, (242, 210, 139))
            pygame.draw.line(surface, color, origin, tip, 3)
            pygame.draw.rect(surface, (255, 244, 191), (round(tip.x - 2), round(tip.y - 2), 4, 4))




