"""路线与房间类型状态机（工程第 10 步）。

规则口径来自《裂界炉心 完整游戏策划案》§9「关卡、房间与路线生成」：

- 一局三个区域，每区 10–16 场战斗（可在 `RouteTuning` 改），区域首领为小首领。
- 无强制规则时普通节点权重：普通战斗 43、精英 12、奖励 12、休息 10、锻造 10、商人 8、事件 5。
- 最多连续 3 场战斗后保证锻造房；最多连续 5 场战斗后保证休息房。
- 小首领前、最终首领前必须是休息房。
- 同一房型不得连续出现超过 2 次（强制节点除外）。
- 每个区域至少有 1 个商人房。
- 第 30 场战斗后，每完成一场以 22% 起、每场 +4%、最高 50% 的概率安排最终首领事件；
  抽中后下一非功能节点转为「最终首领前休息房」，休息后进入最终首领房。
- 强制冲突优先顺序：最终首领前休息 > 小首领前休息 > 五战休息 > 三战锻造 > 区域节奏随机房。
- 首领后必须安排锻造或奖励房之一。

节点采用「进入后揭示」：生成时全部未知，进入该节点才公布类型。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
import random


class RoomKind(StrEnum):
    """房间类型。强制规则按「战斗类 / 功能类」两组判断。"""

    BATTLE = "battle"
    ELITE = "elite"
    MINIBOSS = "miniboss"
    FINAL_BOSS = "final_boss"
    REWARD = "reward"
    REST = "rest"
    FORGE = "forge"
    MERCHANT = "merchant"
    EVENT = "event"


BATTLE_KINDS = frozenset({
    RoomKind.BATTLE, RoomKind.ELITE, RoomKind.MINIBOSS, RoomKind.FINAL_BOSS,
})
FUNCTIONAL_KINDS = frozenset({
    RoomKind.REWARD, RoomKind.REST, RoomKind.FORGE, RoomKind.MERCHANT, RoomKind.EVENT,
})

# 开局第一个房间只能是战斗房或奖励房（用户口径）
FIRST_ROOM_KINDS = frozenset({RoomKind.BATTLE, RoomKind.REWARD})

ROOM_KIND_NAMES = {
    RoomKind.BATTLE: "普通战斗",
    RoomKind.ELITE: "精英战",
    RoomKind.MINIBOSS: "小首领",
    RoomKind.FINAL_BOSS: "最终首领",
    RoomKind.REWARD: "奖励房",
    RoomKind.REST: "休息房",
    RoomKind.FORGE: "锻造房",
    RoomKind.MERCHANT: "商人房",
    RoomKind.EVENT: "事件房",
}


@dataclass(frozen=True, slots=True)
class RouteTuning:
    """路线生成调参表：第 10 步的节奏数值集中在此。"""

    areas: int = 3
    min_battles_per_area: int = 10
    max_battles_per_area: int = 16

    max_consecutive_battles: int = 3
    max_battles_without_rest: int = 5
    max_same_kind_run: int = 2
    # 第一个商人房的出现窗口（用户口径：至少 3 战、最多 5 战）
    first_merchant_min_battles: int = 3
    first_merchant_max_battles: int = 5
    # 锻造房与休息房都要花金币，开局 0 金时出现毫无意义。
    # 实测：打完 1 场约 4 金、2 场约 28 金、3 场约 38 金；
    # 锻造要 30 金、休息要 25 金，因此要求至少 3 场才出现。
    min_battles_before_paid_rooms: int = 3

    weights: dict[RoomKind, int] = field(default_factory=lambda: {
        RoomKind.BATTLE: 43,
        RoomKind.ELITE: 12,
        RoomKind.REWARD: 7,
        RoomKind.REST: 10,
        RoomKind.FORGE: 10,
        RoomKind.MERCHANT: 8,
        RoomKind.EVENT: 5,
    })

    final_boss_start_battle: int = 30
    final_boss_base_chance: float = 0.22
    final_boss_chance_step: float = 0.04
    final_boss_chance_cap: float = 0.50
    # 保底上限：概率一直没抽中时的强制安排场数，保证路线一定收尾。
    final_boss_hard_cap: int = 60


@dataclass(slots=True)
class RouteNode:
    """路线节点。`battle_number` 是进入该节点前已完成的战斗场数。"""

    kind: RoomKind
    area: int
    battle_number: int
    forced: bool = False
    revealed: bool = False
    cleared: bool = False

    @property
    def name(self) -> str:
        return ROOM_KIND_NAMES[self.kind]

    @property
    def is_battle(self) -> bool:
        return self.kind in BATTLE_KINDS


class RouteGenerator:
    """按种子生成一条完整路线：同一 seed 必须得到完全一致的路线。"""

    def __init__(self, tuning: RouteTuning | None = None, rng: random.Random | None = None) -> None:
        self.tuning = tuning or RouteTuning()
        self.rng = rng or random.Random(0)

    def build(self) -> list[RouteNode]:
        tuning = self.tuning
        nodes: list[RouteNode] = []
        battles_total = 0
        consecutive_battles = 0
        battles_without_rest = 0
        last_kind: RoomKind | None = None
        same_run = 0
        # 是否已经出现过商人房（用于「首个商人房最多 N 战必出」）
        merchant_seen = False

        def append_guarded(area: int) -> RoomKind:
            """放一个节点：优先放必须的强制房，否则按权重抽普通房型。"""
            nonlocal consecutive_battles, battles_without_rest, battles_total, last_kind, same_run
            nonlocal merchant_seen
            forced_kind = None
            # 强制冲突优先顺序：五战休息 > 三战锻造 > 首个商人房。
            if battles_without_rest >= tuning.max_battles_without_rest:
                forced_kind = RoomKind.REST
            elif consecutive_battles >= tuning.max_consecutive_battles:
                forced_kind = RoomKind.FORGE
            elif (not merchant_seen
                  and battles_total >= tuning.first_merchant_max_battles):
                # 还没出过商人房，且已经打了足够多战斗 → 强制安排商人
                forced_kind = RoomKind.MERCHANT
            kind = forced_kind if forced_kind is not None else self._weighted_kind(
                last_kind, same_run, True, 0.0,
                battles_total=battles_total, first_merchant_seen=merchant_seen,
                first_room=not nodes)
            node = RouteNode(kind=kind, area=area, battle_number=battles_total,
                             forced=forced_kind is not None)
            nodes.append(node)
            same_run = same_run + 1 if last_kind is kind else 1
            last_kind = kind
            if kind is RoomKind.MERCHANT:
                merchant_seen = True
            if kind in BATTLE_KINDS:
                consecutive_battles += 1
                battles_without_rest += 1
                battles_total += 1
            else:
                consecutive_battles = 0
                if kind is RoomKind.REST:
                    battles_without_rest = 0
            return kind

        for area in range(1, tuning.areas + 1):
            target = self.rng.randint(tuning.min_battles_per_area, tuning.max_battles_per_area)
            placed_battles = 0
            merchant_placed = False

            while placed_battles < target:
                # 首个商人房保底：还没出过商人且已打满上限场战斗 → 立刻安排。
                # 放在最前面，避免被休息/锻造保底一直挤掉。
                if (not merchant_seen
                        and tuning.first_merchant_min_battles
                        <= battles_total >= tuning.first_merchant_max_battles):
                    nodes.append(RouteNode(kind=RoomKind.MERCHANT, area=area,
                                           battle_number=battles_total, forced=True))
                    merchant_placed = True
                    merchant_seen = True
                    last_kind, same_run = RoomKind.MERCHANT, 1
                    continue
                # 立即满足硬性节奏，避免连续战斗超限。
                if (battles_without_rest >= tuning.max_battles_without_rest
                        or consecutive_battles >= tuning.max_consecutive_battles):
                    append_guarded(area)
                    continue
                # 本区还没有商人：临近区末强制补一个，保证「每区至少 1 个商人房」。
                if (not merchant_placed and placed_battles >= target - 1
                        and battles_total >= tuning.first_merchant_min_battles):
                    nodes.append(RouteNode(kind=RoomKind.MERCHANT, area=area,
                                           battle_number=battles_total, forced=True))
                    merchant_placed = True
                    merchant_seen = True
                    last_kind, same_run = RoomKind.MERCHANT, 1
                    continue
                kind = self._weighted_kind(last_kind, same_run, merchant_placed,
                                           placed_battles / max(1, target),
                                           battles_total=battles_total,
                                           first_merchant_seen=merchant_seen,
                                           first_room=not nodes)
                nodes.append(RouteNode(kind=kind, area=area, battle_number=battles_total))
                same_run = same_run + 1 if last_kind is kind else 1
                last_kind = kind
                if kind in BATTLE_KINDS:
                    consecutive_battles += 1
                    battles_without_rest += 1
                    battles_total += 1
                    placed_battles += 1
                else:
                    consecutive_battles = 0
                    if kind is RoomKind.REST:
                        battles_without_rest = 0
                    if kind is RoomKind.MERCHANT:
                        merchant_placed = True

            # 区末固定序列：休息 → 小首领 → 锻造或奖励（强制节点不受同房型上限）。
            nodes.append(RouteNode(kind=RoomKind.REST, area=area,
                                   battle_number=battles_total, forced=True))
            consecutive_battles = 0
            battles_without_rest = 0
            nodes.append(RouteNode(kind=RoomKind.MINIBOSS, area=area,
                                   battle_number=battles_total, forced=True))
            consecutive_battles = 0
            battles_without_rest = 0
            battles_total += 1
            last_kind, same_run = RoomKind.MINIBOSS, 1
            aftermath = self.rng.choice((RoomKind.FORGE, RoomKind.REWARD))
            nodes.append(RouteNode(kind=aftermath, area=area,
                                   battle_number=battles_total, forced=True))
            last_kind, same_run = aftermath, 1

        # 最终首领候选阶段：第三区首领之后，每完成一场战斗按概率抽。
        # 概率从 22% 起、每场 +4%、最高 50%；超过硬上限直接安排，保证路线必然收尾。
        last_area = tuning.areas
        while True:
            kind = append_guarded(last_area)
            if kind not in BATTLE_KINDS:
                continue
            extra = battles_total - tuning.final_boss_start_battle
            chance = min(tuning.final_boss_chance_cap,
                         tuning.final_boss_base_chance + tuning.final_boss_chance_step * extra)
            if (battles_total >= tuning.final_boss_start_battle
                    and (self.rng.random() < chance
                         or battles_total >= tuning.final_boss_hard_cap)):
                # 抽中后下一非功能节点转为最终首领前休息房，休息后进首领房。
                nodes.append(RouteNode(kind=RoomKind.REST, area=last_area,
                                       battle_number=battles_total, forced=True))
                nodes.append(RouteNode(kind=RoomKind.FINAL_BOSS, area=last_area,
                                       battle_number=battles_total, forced=True))
                return nodes

    def _weighted_kind(
        self,
        last_kind: RoomKind | None,
        same_run: int,
        merchant_placed: bool,
        area_progress: float,
        battles_total: int = 99,
        first_merchant_seen: bool = True,
        first_room: bool = False,
    ) -> RoomKind:
        """在普通节点权重里抽房型，并按「避免重复」与商人保底修正权重。"""
        tuning = self.tuning
        weights = {kind: float(weight) for kind, weight in tuning.weights.items()}
        # 开局第一个房间只能是战斗房或奖励房
        if first_room:
            for kind in list(weights):
                if kind not in FIRST_ROOM_KINDS:
                    weights[kind] = 0.0

        # 商人稀缺/充足调整必须先做，否则会覆盖后面的“避免重复”清零。
        if not merchant_placed:
            weights[RoomKind.MERCHANT] *= 1.0 + 2.0 * area_progress
        else:
            weights[RoomKind.MERCHANT] = max(1.0, weights[RoomKind.MERCHANT] / 3.0)
        # 首个商人房有下限：没打够最少场数前，完全不参与随机抽取
        if (not first_merchant_seen
                and battles_total < tuning.first_merchant_min_battles):
            weights[RoomKind.MERCHANT] = 0.0
        # 付费房间（锻造/休息）在玩家还没机会赚到金币时不出现
        if battles_total < tuning.min_battles_before_paid_rooms:
            weights[RoomKind.FORGE] = 0.0
            weights[RoomKind.REST] = 0.0

        # 功能房之后必须先打一场：玩家反馈「休息房/锻造房会连着刷，中间没打怪」。
        # 以前只禁「同一种功能房连出」，锻造→休息这种照样能连着来。
        if last_kind in FUNCTIONAL_KINDS:
            for kind in FUNCTIONAL_KINDS:
                if kind in weights:
                    weights[kind] = 0.0
        if last_kind in weights and same_run >= tuning.max_same_kind_run:
            weights[last_kind] = 0.0

        available = [kind for kind, weight in weights.items() if weight > 0]
        if not available:
            return RoomKind.BATTLE
        return self.rng.choices(available, weights=[weights[k] for k in available], k=1)[0]


def generate_route(seed: int, tuning: RouteTuning | None = None) -> list[RouteNode]:
    """按种子生成整条路线（确定性）。"""
    return RouteGenerator(tuning, random.Random(seed)).build()


class RunRoute:
    """一局路线的运行态：当前节点、揭示与推进。"""

    def __init__(self, nodes: list[RouteNode]) -> None:
        if not nodes:
            raise ValueError("route needs at least one node")
        self.nodes = nodes
        self.index = -1
        self.advance()

    @classmethod
    def from_seed(cls, seed: int, tuning: RouteTuning | None = None) -> RunRoute:
        return cls(generate_route(seed, tuning))

    @property
    def finished(self) -> bool:
        return self.index >= len(self.nodes) - 1

    @property
    def current(self) -> RouteNode:
        return self.nodes[max(0, self.index)]

    def reveal(self, index: int) -> None:
        if 0 <= index < len(self.nodes):
            self.nodes[index].revealed = True

    def advance(self) -> RouteNode:
        """推进到下一节点并揭示它；已是最后一个节点时原地返回。

        只揭示「当前」节点：未进入的后续节点保持未知（策划案：进入后揭示）。
        """
        if not self.finished:
            self.index += 1
        self.reveal(self.index)
        return self.current

    def mark_cleared(self) -> None:
        self.current.cleared = True

    def explored(self) -> list[RouteNode]:
        return self.nodes[: self.index + 1]

    def battles_in_area(self) -> tuple[int, int]:
        """返回（本区已完成战斗场数, 本区战斗节点总数）。"""
        area = self.current.area
        in_area = [node for node in self.nodes if node.area == area and node.is_battle]
        done = sum(1 for node in in_area if node.cleared)
        return done, len(in_area)


@dataclass(frozen=True, slots=True)
class RouteReport:
    """一条路线的校验结论，供 1000 seed 批量检查使用。"""

    battles_per_area: tuple[int, ...]
    max_consecutive_battles: int
    merchants_per_area: tuple[int, ...]
    ends_with_final_boss: bool
    problems: tuple[str, ...]


def audit_route(nodes: list[RouteNode], tuning: RouteTuning | None = None) -> RouteReport:
    """按策划案 §9 的硬性规则校验一条路线，返回问题清单。"""
    tuning = tuning or RouteTuning()
    problems: list[str] = []

    if not nodes:
        return RouteReport((), 0, (), False, ("路线为空",))
    if nodes[-1].kind is not RoomKind.FINAL_BOSS:
        problems.append("路线没有以最终首领结束")

    battles = [0] * tuning.areas
    merchants = [0] * tuning.areas
    minibosses = [0] * tuning.areas
    for node in nodes:
        if not 1 <= node.area <= tuning.areas:
            problems.append(f"节点区域越界：{node.area}")
            continue
        if node.is_battle:
            battles[node.area - 1] += 1
        if node.kind is RoomKind.MINIBOSS:
            minibosses[node.area - 1] += 1
        if node.kind is RoomKind.MERCHANT:
            merchants[node.area - 1] += 1

    for index in range(tuning.areas):
        if merchants[index] == 0:
            problems.append(f"区域{index + 1}没有商人房")
        if minibosses[index] == 0:
            problems.append(f"区域{index + 1}没有区域首领")

    # 连续战斗 → 必须紧跟对应强制房
    consecutive = 0
    battles_without_rest = 0
    max_consecutive = 0
    for index, node in enumerate(nodes):
        if node.is_battle:
            consecutive += 1
            battles_without_rest += 1
            max_consecutive = max(max_consecutive, consecutive)
            continue
        if consecutive > tuning.max_consecutive_battles and node.kind is not RoomKind.FORGE:
            problems.append(f"节点{index}：连续{consecutive}场战斗后未安排锻造房")
        if (battles_without_rest > tuning.max_battles_without_rest
                and node.kind is not RoomKind.REST):
            problems.append(f"节点{index}：连续{battles_without_rest}场战斗后未安排休息房")
        consecutive = 0
        if node.kind is RoomKind.REST:
            battles_without_rest = 0
    if consecutive > tuning.max_consecutive_battles:
        problems.append(f"路线末尾连续{consecutive}场战斗未安排强制房")

    # 首领前必须是休息房
    for index, node in enumerate(nodes):
        if node.kind in (RoomKind.MINIBOSS, RoomKind.FINAL_BOSS):
            if index == 0 or nodes[index - 1].kind is not RoomKind.REST:
                problems.append(f"节点{index}：{node.name}之前不是休息房")

    # 同房型连续上限（强制节点除外）
    run_kind: RoomKind | None = None
    run_length = 0
    for node in nodes:
        run_length = run_length + 1 if node.kind is run_kind else 1
        run_kind = node.kind
        if run_length > tuning.max_same_kind_run and not node.forced:
            problems.append(f"{node.name}连续出现{run_length}次超过上限")

    return RouteReport(
        battles_per_area=tuple(battles),
        max_consecutive_battles=max_consecutive,
        merchants_per_area=tuple(merchants),
        ends_with_final_boss=nodes[-1].kind is RoomKind.FINAL_BOSS,
        problems=tuple(problems),
    )