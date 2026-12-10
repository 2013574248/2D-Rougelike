"""局外成长（第 11 步）：永久属性点池、里程碑与分配规则。

规则来自《裂界炉心 完整游戏策划案》§4：

- 永久点数总池 **60 点**：初始可分配 12 点，其余 48 点由永久里程碑逐步发放。
- 每局开始前可免费重置并重新分配；局内不可重置。
- 每级成本 1 点，每个属性有等级上限。
- 达到 60 点后不再增加永久点数（多余里程碑只给档案/外观/金币）。
"""

from __future__ import annotations

from dataclasses import dataclass, field

PERMANENT_POINT_POOL = 60
INITIAL_POINTS = 12
MILESTONE_POINTS = PERMANENT_POINT_POOL - INITIAL_POINTS  # 48

# 里程碑所需的累计战斗场数（策划案 §4 列表的前 48 个）。
MILESTONE_BATTLES = (
    2, 4, 7, 10, 14, 18, 22, 26, 30, 34, 38, 42, 46, 50, 55, 60,
    65, 70, 76, 82, 88, 94, 100, 108, 116, 124, 132, 140, 148, 156,
    164, 172, 180, 190, 200, 210, 220, 230, 240, 250, 260, 270,
    280, 290, 300, 315, 330, 345,
)


@dataclass(frozen=True, slots=True)
class MetaStat:
    """一项永久属性：每点效果、点数上限、说明。"""

    key: str
    name: str
    per_point: float
    cap: int
    note: str = ""


META_STATS: dict[str, MetaStat] = {
    "max_health": MetaStat("max_health", "生命", 8.0, 10, "+8 最大生命"),
    "move_speed": MetaStat("move_speed", "移速", 0.015, 8, "+1.5%"),
    "attack_speed": MetaStat("attack_speed", "攻速", 0.02, 10, "+2%"),
    "melee_damage": MetaStat("melee_damage", "近战伤害", 0.03, 8, "+3%"),
    "ranged_damage": MetaStat("ranged_damage", "远程伤害", 0.03, 8, "+3%"),
    "spell_power": MetaStat("spell_power", "法术强度", 0.03, 8, "+3%"),
    "dodge_cooldown": MetaStat("dodge_cooldown", "闪避", 0.08, 6, "冷却 -0.08 秒"),
    "luck": MetaStat("luck", "幸运", 0.015, 8, "+1.5%，只影响奖励掉落"),
    "crit_chance": MetaStat("crit_chance", "暴击率", 0.015, 8, "+1.5%"),
    "crit_damage": MetaStat("crit_damage", "暴击伤害", 0.05, 8, "+5%"),
}


@dataclass(slots=True)
class MetaProfile:
    """一份局外档案：已获得的永久点数、分配方案与累计统计。"""

    earned_points: int = INITIAL_POINTS
    allocation: dict[str, int] = field(default_factory=dict)
    total_battles: int = 0
    milestones_claimed: int = 0
    unlocked_weapons: set[str] = field(default_factory=set)
    unlocked_codex: set[str] = field(default_factory=set)
    best_area: int = 1

    # ---- 点数 ----
    @property
    def spent_points(self) -> int:
        return sum(self.allocation.values())

    @property
    def available_points(self) -> int:
        return max(0, min(self.earned_points, PERMANENT_POINT_POOL) - self.spent_points)

    def can_allocate(self, key: str, points: int = 1) -> bool:
        stat = META_STATS.get(key)
        if stat is None or points <= 0:
            return False
        if self.allocation.get(key, 0) + points > stat.cap:
            return False
        return self.available_points >= points

    def allocate(self, key: str, points: int = 1) -> bool:
        if not self.can_allocate(key, points):
            return False
        self.allocation[key] = self.allocation.get(key, 0) + points
        return True

    def reset_allocation(self) -> None:
        """局外可在每局开始前免费重置（策划案 §4）。"""
        self.allocation.clear()

    # ---- 里程碑 ----
    def claim_milestones(self) -> int:
        """按累计战斗场数发放里程碑点数，返回本次新增点数。"""
        reached = sum(1 for battles in MILESTONE_BATTLES if self.total_battles >= battles)
        if reached <= self.milestones_claimed:
            return 0
        gained = min(reached - self.milestones_claimed, MILESTONE_POINTS
                     - (self.earned_points - INITIAL_POINTS))
        gained = max(0, gained)
        self.milestones_claimed = reached
        self.earned_points = min(PERMANENT_POINT_POOL, self.earned_points + gained)
        return gained

    def record_battles(self, battles: int = 1) -> int:
        """结算一局：累加战斗场数并尝试发放里程碑。"""
        self.total_battles += max(0, battles)
        return self.claim_milestones()

    # ---- 加成换算 ----
    def bonus(self, key: str) -> float:
        """某项属性的当前加成值（未分配时为 0）。"""
        stat = META_STATS.get(key)
        if stat is None:
            return 0.0
        return stat.per_point * self.allocation.get(key, 0)

    def summary(self) -> str:
        parts = [f"点数 {self.spent_points}/{min(self.earned_points, PERMANENT_POINT_POOL)}"]
        for key, points in sorted(self.allocation.items()):
            if points > 0 and key in META_STATS:
                parts.append(f"{META_STATS[key].name}{points}")
        return " ".join(parts)

    def to_dict(self) -> dict[str, object]:
        return {
            "earned_points": self.earned_points,
            "allocation": dict(self.allocation),
            "total_battles": self.total_battles,
            "milestones_claimed": self.milestones_claimed,
            "unlocked_weapons": sorted(self.unlocked_weapons),
            "unlocked_codex": sorted(self.unlocked_codex),
            "best_area": self.best_area,
        }

    @classmethod
    def from_dict(cls, data: object) -> MetaProfile:
        """从存档恢复；字段缺失或类型不对时退回默认值，不抛异常。"""
        profile = cls()
        if not isinstance(data, dict):
            return profile
        earned = data.get("earned_points")
        if isinstance(earned, int) and not isinstance(earned, bool):
            profile.earned_points = max(0, min(PERMANENT_POINT_POOL, earned))
        allocation = data.get("allocation")
        if isinstance(allocation, dict):
            for key, value in allocation.items():
                stat = META_STATS.get(key) if isinstance(key, str) else None
                if stat is None or isinstance(value, bool) or not isinstance(value, int):
                    continue
                profile.allocation[key] = max(0, min(stat.cap, value))
        battles = data.get("total_battles")
        if isinstance(battles, int) and not isinstance(battles, bool):
            profile.total_battles = max(0, battles)
        claimed = data.get("milestones_claimed")
        if isinstance(claimed, int) and not isinstance(claimed, bool):
            profile.milestones_claimed = max(0, claimed)
        for field_name in ("unlocked_weapons", "unlocked_codex"):
            values = data.get(field_name)
            if isinstance(values, list):
                target: set[str] = getattr(profile, field_name)
                target.update(str(item) for item in values if isinstance(item, str))
        best = data.get("best_area")
        if isinstance(best, int) and not isinstance(best, bool):
            profile.best_area = max(1, best)
        # 分配不得超过实际可用点数（防止改档直接超模）：多出的从最高项开始削。
        overflow = profile.spent_points - min(profile.earned_points, PERMANENT_POINT_POOL)
        while overflow > 0 and profile.allocation:
            key = max(profile.allocation, key=lambda item: profile.allocation[item])
            take = min(overflow, profile.allocation[key])
            profile.allocation[key] -= take
            overflow -= take
            if profile.allocation[key] <= 0:
                del profile.allocation[key]
        return profile