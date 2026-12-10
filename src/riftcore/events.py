"""事件房（策划案 §附录「事件房 8 种」）。

本模块只负责「生成选项文本 + 结算效果」这类纯逻辑，界面与按键在 `GameApp` 里。
已经能用现有系统完整实现的 5 种先做；其余 3 种依赖尚未实现的系统，明确标为占位，
不伪装成已完成：

- 已实现：裂隙祭坛、失物仓库、赌徒桌、旧存档终端、净化祭坛
- 待实现：废弃实验室（需元素附加到玩家的机制）、佣兵营地（需随从系统）、
  压缩空间（需房间尺寸随选择变化）
"""

from __future__ import annotations

from dataclasses import dataclass, field
import random


@dataclass(slots=True)
class EventOption:
    """事件房的一个可选项。`effect` 是给 GameApp 结算用的键。"""

    key: str
    label: str
    effect: str
    cost_gold: int = 0
    cost_health: float = 0.0
    pay: str = ""      # charm: 给付方式说明，仅用于展示


@dataclass(slots=True)
class EventRoom:
    """一次事件房：标题、说明与选项列表。"""

    event_id: str
    title: str
    description: str
    options: list[EventOption] = field(default_factory=list)
    resolved: bool = False
    result_text: str = ""
    # 开房时预先确定的内容（例如失物仓库的具体物品），供选项文案与结算共用
    payload: dict[str, str] = field(default_factory=dict)


EVENT_IDS = ("rift_altar", "lost_vault", "gambler", "save_terminal", "purify_altar",
             "merc_camp", "laboratory", "compressed_space")
PLACEHOLDER_EVENT_IDS: tuple[str, ...] = ()

EVENT_TITLES = {
    "rift_altar": "裂隙祭坛",
    "lost_vault": "失物仓库",
    "gambler": "赌徒桌",
    "save_terminal": "旧存档终端",
    "purify_altar": "净化祭坛",
    "laboratory": "废弃实验室",
    "merc_camp": "佣兵营地",
    "compressed_space": "压缩空间",
}


def roll_event(rng: random.Random, curse_count: int = 0,
               revealed_next: str = "",
               payload: dict[str, str] | None = None) -> EventRoom:
    """按可用条件抽一个事件房。诅咒/治疗相关事件按局势加权。"""
    candidates = list(EVENT_IDS)
    # 没有诅咒时净化祭坛价值低，降权但仍可出现（可换治疗）。
    weights = {event_id: 1.0 for event_id in candidates}
    if curse_count > 0:
        weights["purify_altar"] = 2.5
    else:
        weights["purify_altar"] = 0.6
    chosen = rng.choices(candidates, weights=[weights[c] for c in candidates], k=1)[0]
    return build_event(chosen, rng, revealed_next=revealed_next)


def build_event(event_id: str, rng: random.Random, revealed_next: str = "",
                payload: dict[str, str] | None = None,
                names: dict[str, str] | None = None) -> EventRoom:
    """构造具体事件房的选项。

    payload/names 用于把「结果不确定」的选项在开房时就写明具体内容
    （例：失物仓库显示真实物品名），避免玩家盲选。
    """
    title = EVENT_TITLES.get(event_id, event_id)
    if event_id == "rift_altar":
        return EventRoom(
            event_id, title, "三种代价换一件稀有道具，价格写在桌上。",
            [
                EventOption("pay_health", "付出血肉：-20 生命换稀有道具", "rift_health",
                            cost_health=20.0, pay="-20 生命"),
                EventOption("pay_gold", "付出金币：-40 金币换稀有道具", "rift_gold",
                            cost_gold=40, pay="-40 金币"),
                EventOption("pay_shield", "付出护盾：清空护盾换稀有道具", "rift_shield",
                            pay="全部护盾"),
                EventOption("leave", "离开祭坛", "none"),
            ],
        )
    if event_id == "lost_vault":
        payload = payload or {}
        names = names or {}
        first = names.get(payload.get("take_a", ""), "")
        second = names.get(payload.get("take_b", ""), "")
        label_a = f"取走 {first}" if first else "取走第一件旧物"
        label_b = f"取走 {second}" if second else "取走第二件旧物"
        description = ("货架上散落着旧物，取一件，剩下的一件化为金币。"
                       if not (first and second)
                       else f"货架上两件旧物：{first} / {second}。取一件，另一件折价成金币。")
        room = EventRoom(
            event_id, title, description,
            [
                EventOption("take_a", label_a, "vault_a"),
                EventOption("take_b", label_b, "vault_b"),
                EventOption("take_gold", "两件都折价成金币", "vault_gold"),
            ],
        )
        room.payload = dict(payload)
        return room
    if event_id == "gambler":
        return EventRoom(
            event_id, title, "赌徒摊开一枚硬币：猜中就翻倍。",
            [
                EventOption("heads", "押正面（15 金币）", "gamble_heads", cost_gold=15, pay="-15 金币"),
                EventOption("tails", "押反面（15 金币）", "gamble_tails", cost_gold=15, pay="-15 金币"),
                EventOption("leave", "不赌", "none"),
            ],
        )
    if event_id == "save_terminal":
        hint = revealed_next or "未知"
        return EventRoom(
            event_id, title, f"终端屏幕上滚动着下一站的信息：{hint}",
            [
                EventOption("read", "读取终端（揭示下一房类型）", "reveal_next"),
                EventOption("leave", "离开", "none"),
            ],
        )
    if event_id == "purify_altar":
        return EventRoom(
            event_id, title, "祭坛能洗去诅咒，也能换来一次治疗。",
            [
                EventOption("remove_curse", "净化一件诅咒", "purify_curse"),
                EventOption("heal", "换取一次治疗（-25 金币）", "purify_heal",
                            cost_gold=25, pay="-25 金币"),
                EventOption("leave", "离开", "none"),
            ],
        )
    if event_id == "merc_camp":
        return EventRoom(
            event_id, title, "佣兵蹲在火堆旁：付钱就跟你走，死了不退钱。",
            [
                EventOption("hire_one", "雇佣 1 名随从（-30 金币）", "hire_one",
                            cost_gold=30, pay="-30 金币"),
                EventOption("hire_two", "雇佣 2 名随从（-55 金币）", "hire_two",
                            cost_gold=55, pay="-55 金币"),
                EventOption("leave", "不雇佣", "none"),
            ],
        )
    if event_id == "laboratory":
        return EventRoom(
            event_id, title, "三瓶试剂在灯下冒泡，喝下去会改变现在的你。",
            [
                EventOption("drink_a", "喝下瓶中物：随机元素附着（火/冰/雷）", "lab_attach"),
                EventOption("drink_b", "喝下瓶中物：立即治疗", "lab_heal"),
                EventOption("trade", "不喝，把试剂换钱（+20 金币）", "lab_gold"),
            ],
        )
    if event_id == "compressed_space":
        return EventRoom(
            event_id, title, "房间被折叠成两种大小：窄路高奖励，或宽路保平安。",
            [
                EventOption("narrow", "窄路：敌群更密，但奖励更好", "space_narrow"),
                EventOption("wide", "宽路：敌群稀疏，奖励普通", "space_wide"),
            ],
        )
    # 理论上不该走到这里；保留兜底而不是抛异常。
    return EventRoom(
        event_id, title, "这里空无一物。",
        [EventOption("leave", "离开", "none")],
    )