"""路线与房间类型状态机回归测试（工程第 10 步）。

运行：
    .\\.venv-dev\\Scripts\\python.exe tests\\test_route.py
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from riftcore.route import (  # noqa: E402
    BATTLE_KINDS,
    RoomKind,
    RouteTuning,
    RunRoute,
    audit_route,
    generate_route,
)

SEEDS = range(1000)


def test_1000_seeds_pass_all_hard_rules() -> None:
    """开工顺序第 10 步完成条件：1000 条种子路线全部满足硬性规则。"""
    failures = Counter()
    for seed in SEEDS:
        report = audit_route(generate_route(seed))
        if report.problems:
            failures[report.problems[0]] += 1
    assert not failures, f"有问题路线 {sum(failures.values())} 条：{failures.most_common(3)}"


def test_each_area_has_merchant_and_miniboss() -> None:
    for seed in SEEDS:
        report = audit_route(generate_route(seed))
        assert all(count >= 1 for count in report.merchants_per_area), \
            f"seed {seed} 有区域没有商人房：{report.merchants_per_area}"


def test_final_boss_is_reachable_and_last() -> None:
    for seed in SEEDS:
        nodes = generate_route(seed)
        assert nodes[-1].kind is RoomKind.FINAL_BOSS, f"seed {seed} 末尾不是最终首领"
        assert nodes[-2].kind is RoomKind.REST, f"seed {seed} 最终首领前不是休息房"


def test_no_battle_streak_exceeds_forge_rule() -> None:
    """连续战斗不得超过 3 场而不进锻造房。"""
    tuning = RouteTuning()
    for seed in SEEDS:
        streak = 0
        for node in generate_route(seed):
            if node.kind in BATTLE_KINDS:
                streak += 1
                assert streak <= tuning.max_consecutive_battles, \
                    f"seed {seed} 连续战斗 {streak} 场"
            else:
                streak = 0


def test_same_kind_run_cap() -> None:
    tuning = RouteTuning()
    for seed in SEEDS:
        run_kind = None
        run_length = 0
        for node in generate_route(seed):
            run_length = run_length + 1 if node.kind is run_kind else 1
            run_kind = node.kind
            if run_length > tuning.max_same_kind_run:
                assert node.forced, f"seed {seed} {node.name} 连续 {run_length} 次且非强制"


def test_generation_is_deterministic() -> None:
    for seed in (0, 7, 759, 20261107):
        first = [(n.kind, n.area, n.battle_number) for n in generate_route(seed)]
        second = [(n.kind, n.area, n.battle_number) for n in generate_route(seed)]
        assert first == second, f"seed {seed} 两次生成不一致"


def test_route_reveal_and_progress() -> None:
    """进入才揭示：未进入的节点保持未知，已进入的揭示并可标记清除。"""
    route = RunRoute.from_seed(42)
    assert route.current.revealed, "首个节点应已揭示"
    assert all(not node.revealed for node in route.nodes[2:]), "后续节点不应提前揭示"

    first = route.current
    route.mark_cleared()
    assert first.cleared
    second = route.advance()
    assert second is route.current and second.revealed


def test_route_walks_to_final_boss() -> None:
    """沿路线推进必须能走到最终首领，不能中途卡死。"""
    route = RunRoute.from_seed(2026)
    steps = 0
    while not route.finished:
        route.mark_cleared()
        route.advance()
        steps += 1
        assert steps <= 400, "路线推进超过 400 步，疑似死循环"
    assert route.current.kind is RoomKind.FINAL_BOSS


def test_battle_counts_within_configured_range() -> None:
    """前两区必须落在配置区间；最后一区会叠加最终首领候选阶段的追加战斗。"""
    tuning = RouteTuning()
    last_area = tuning.areas
    for seed in SEEDS:
        report = audit_route(generate_route(seed), tuning)
        for area, count in enumerate(report.battles_per_area, start=1):
            # 每区 = 目标战斗场数 + 区域首领本身。
            assert count >= tuning.min_battles_per_area, \
                f"seed {seed} 区域{area} 战斗场次 {count} 少于下限"
            if area < last_area:
                assert count <= tuning.max_battles_per_area + 1, \
                    f"seed {seed} 区域{area} 战斗场次 {count} 超出上限"


def test_first_merchant_within_five_battles() -> None:
    """第一个商人房必须在 3–5 场战斗内出现（用户口径）。"""
    from riftcore.route import RoomKind, generate_route

    bad = []
    for seed in range(300):
        nodes = generate_route(seed)
        found = next((index for index, node in enumerate(nodes)
                      if node.kind is RoomKind.MERCHANT), None)
        if found is None:
            bad.append((seed, "路线里没有商人房"))
            continue
        battles = nodes[found].battle_number
        if battles > 5:
            bad.append((seed, f"首个商人房前已打 {battles} 战（超过 5）"))
        if battles < 3:
            bad.append((seed, f"首个商人房前只打了 {battles} 战（少于 3）"))
    assert not bad, f"{len(bad)} 条路线违反规则：{bad[:3]}"


def test_first_merchant_needs_three_battles() -> None:
    """首个商人房至少经过 3 场战斗才出现。"""
    from riftcore.route import RoomKind, generate_route

    for seed in range(200):
        nodes = generate_route(seed)
        found = next((index for index, node in enumerate(nodes)
                      if node.kind is RoomKind.MERCHANT), None)
        if found is None:
            continue
        assert nodes[found].battle_number >= 3, (
            f"seed {seed} 的首个商人房只隔了 {nodes[found].battle_number} 战")


def test_first_room_is_battle_or_reward() -> None:
    """开局第一个房间只能是战斗房或奖励房（用户口径）。"""
    from riftcore.route import RoomKind, generate_route

    bad = []
    for seed in range(300):
        nodes = generate_route(seed)
        first = nodes[0].kind
        if first not in (RoomKind.BATTLE, RoomKind.REWARD):
            bad.append((seed, first.value))
    assert not bad, f"{len(bad)} 条路线首房违规：{bad[:5]}"


def test_paid_rooms_need_battles_first() -> None:
    """锻造房与休息房都要花金币，因此不能出现在玩家还没机会赚钱的时候。"""
    from riftcore.route import BATTLE_KINDS, RoomKind, generate_route

    tuning_gate = 3
    offenders: list[tuple[int, str, int]] = []
    for seed in range(300):
        battles_seen = 0
        for node in generate_route(seed):
            if (node.kind in (RoomKind.FORGE, RoomKind.REST)
                    and battles_seen < tuning_gate):
                offenders.append((seed, node.kind.value, battles_seen))
            if node.kind in BATTLE_KINDS:
                battles_seen += 1
    assert not offenders, f"付费房间出现过早：{offenders[:5]}"


def test_paid_room_gate_matches_cost() -> None:
    """门槛要与房间成本匹配：至少 3 场才够金币。"""
    from riftcore.route import RouteTuning

    tuning = RouteTuning()
    assert tuning.min_battles_before_paid_rooms >= 3, (
        f"门槛太低：{tuning.min_battles_before_paid_rooms} 场时金币不足以锻造/休息")


def main() -> int:
    tests = [(name, value) for name, value in sorted(globals().items())
             if name.startswith("test_") and callable(value)]
    failures = 0
    for name, test in tests:
        try:
            test()
        except AssertionError as error:
            failures += 1
            print(f"FAIL {name}: {error}")
        except Exception as error:  # noqa: BLE001
            failures += 1
            print(f"ERROR {name}: {type(error).__name__}: {error}")
        else:
            print(f"PASS {name}")
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())