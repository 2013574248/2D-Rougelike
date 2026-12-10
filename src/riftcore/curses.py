"""诅咒（策划案 §附录 A，风险/收益对换的自愿减益）。

诅咒是可选高风险池，不混入常规道具池；持有后能在净化祭坛花金币移除。
本模块只放数据与纯计算，行为钩子由 `GameApp` 按 `hook` 字段实现。
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class CurseDef:
    """一条诅咒：正面收益 + 明确代价。"""

    curse_id: str
    name: str
    rarity: str
    upside: str
    downside: str
    # stat -> 乘数（1.0 表示不变）；作用于局内数值。
    modifiers: dict[str, float] = field(default_factory=dict)
    # 需要代码钩子的特殊行为；空表示纯数值。
    hook: str = ""


CURSE_DEFS: dict[str, CurseDef] = {
    "shadow_tax": CurseDef(
        "shadow_tax", "暗影税", "rare",
        "伤害 +18%", "金币掉落 -35%",
        {"damage": 1.18, "gold": 0.65},
    ),
    "brittle_core": CurseDef(
        "brittle_core", "脆晶心", "rare",
        "暴击率 +20%", "生命上限 -25%",
        {"crit_chance": 1.20, "max_health": 0.75},
    ),
    "static_tide": CurseDef(
        "static_tide", "静电潮", "epic",
        "雷电伤害 +40%", "周期性出现追踪弹",
        {"lightning_damage": 1.40}, hook="static_tide",
    ),
    "sluggish_gear": CurseDef(
        "sluggish_gear", "迟缓齿轮", "rare",
        "攻速 +25%", "移速 -15%",
        {"attack_speed": 1.25, "move_speed": 0.85},
    ),
    "greedy_ember": CurseDef(
        "greedy_ember", "贪婪火种", "epic",
        "拾取金币时爆炸伤敌", "自己也会受少量伤害",
        {}, hook="greedy_ember",
    ),
    "weightless_boots": CurseDef(
        "weightless_boots", "失重靴", "rare",
        "击退 +50%", "受击后短时漂移",
        {"knockback": 1.50}, hook="weightless_boots",
    ),
    "blind_mirror": CurseDef(
        "blind_mirror", "盲区镜", "rare",
        "幸运 +15%", "视野边缘变暗",
        {"luck": 1.15}, hook="blind_mirror",
    ),
    "hollow_tonic": CurseDef(
        "hollow_tonic", "空洞药剂", "epic",
        "所有主动治疗翻倍", "护盾衰减翻倍（当前系统无自然回血）",
        {"healing": 2.0}, hook="hollow_tonic",
    ),
    "wraith_pact": CurseDef(
        "wraith_pact", "怨灵协议", "epic",
        "金币 +50%", "每房追加追猎者",
        {"gold": 1.50}, hook="wraith_pact",
    ),
    "broken_compass": CurseDef(
        "broken_compass", "崩坏罗盘", "rare",
        "稀有档出现权重提升", "事件房后打乱后续功能房顺序",
        {"rare_boost": 1.25}, hook="broken_compass",
    ),
    # ---- §8.2 C11–C24：图标已备好（curse_art.py），这里补齐玩法口径 ----
    "glass_magazine": CurseDef(
        "glass_magazine", "玻璃弹仓", "epic",
        "全武器伤害 +30%", "受击后随机一把武器停机 2 秒",
        {"damage": 1.30}, hook="glass_magazine",
    ),
    "barbed_contract": CurseDef(
        "barbed_contract", "倒刺契约", "rare",
        "闪避后下一击必暴击", "每次闪避损失 1 生命",
        {}, hook="barbed_contract",
    ),
    "echo_debt": CurseDef(
        "echo_debt", "回声债务", "rare",
        "每 10 金币额外 +5 金币", "每 10 金币生成一枚敌方弱弹",
        {}, hook="echo_debt",
    ),
    "hungry_core": CurseDef(
        "hungry_core", "饥饿核心", "epic",
        "每击杀 15 只敌人 +1 层伤害（最多 10 层）", "道具治疗效果 -50%",
        {"healing": 0.5}, hook="hungry_core",
    ),
    "red_fog_lens": CurseDef(
        "red_fog_lens", "红雾滤镜", "rare",
        "近战伤害 +35%，生命 +10%", "高密度战斗时视野边缘变暗",
        {"max_health": 1.10}, hook="red_fog_lens",
    ),
    "rusted_oath": CurseDef(
        "rusted_oath", "锈蚀誓言", "rare",
        "武器每锻造等级额外 +5% 伤害", "锻造成本 +50%",
        {}, hook="rusted_oath",
    ),
    "swarm_unbound": CurseDef(
        "swarm_unbound", "失控蜂群", "epic",
        "随从 +2 名、伤害 +30%", "随从偶尔失控、改打最近目标",
        {}, hook="swarm_unbound",
    ),
    "rift_scar": CurseDef(
        "rift_scar", "裂隙疤痕", "epic",
        "闪避冷却 -25%，裂隙可伤敌", "每房随机出现一道危险裂隙",
        {"dodge_cooldown": 0.75}, hook="rift_scar",
    ),
    "reversed_hourglass": CurseDef(
        "reversed_hourglass", "逆行沙漏", "rare",
        "经验与金币 +30%", "清场后仍追加一小批敌人",
        {"gold": 1.30, "experience": 1.30}, hook="reversed_hourglass",
    ),
    "cursed_ledger": CurseDef(
        "cursed_ledger", "诅咒契约书", "epic",
        "购买后额外获得一件普通道具", "商人库存随机锁定一格",
        {}, hook="cursed_ledger",
    ),
    "cyclops_fire": CurseDef(
        "cyclops_fire", "单眼火控", "rare",
        "集火目标受到 +25% 伤害", "所有武器只攻击同一目标，直到它死亡",
        {}, hook="cyclops_fire",
    ),
    "broken_talisman": CurseDef(
        "broken_talisman", "破碎护符", "rare",
        "首领奖励多一个选项", "首领战开始时失去全部护盾",
        {}, hook="broken_talisman",
    ),
    "silent_bell": CurseDef(
        "silent_bell", "寂静铃", "rare",
        "预警时间 +25%，经验 +15%", "攻击预警失去听觉提示（本作暂无音频，改为预警图形压暗）",
        {"experience": 1.15}, hook="silent_bell",
    ),
    "core_gamble": CurseDef(
        "core_gamble", "炉心赌注", "epic",
        "立刻获得一件随机史诗道具", "获得时当前生命减半",
        {}, hook="core_gamble",
    ),
}

CURSE_IDS = tuple(CURSE_DEFS)


def curse_names() -> dict[str, str]:
    return {curse_id: definition.name for curse_id, definition in CURSE_DEFS.items()}


def stat_multiplier(active: set[str], stat: str) -> float:
    """把当前持有的诅咒对某项数值合成为乘数（同类相乘）。"""
    multiplier = 1.0
    for curse_id in active:
        definition = CURSE_DEFS.get(curse_id)
        if definition is None:
            continue
        multiplier *= definition.modifiers.get(stat, 1.0)
    return multiplier


def has_hook(active: set[str], hook: str) -> bool:
    return any(CURSE_DEFS.get(curse_id) is not None and CURSE_DEFS[curse_id].hook == hook
               for curse_id in active)