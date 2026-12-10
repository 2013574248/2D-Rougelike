"""裂界炉心 无窗口整局模拟（灰盒压力检查，不是试玩）。

用法：
    .\\.venv-dev\\Scripts\\python.exe tests\\simulate_room.py --seconds 120

它只做一件事：在没有图形窗口的条件下把真实 `GameApp._update` 跑满指定时长，
检查新增的大招实体（剑路扫击 / 落弹 / 元素地面 / 预警）不会崩溃、不会无限增长，
并统计清房、升级与伤害来源，供后续数值步骤定位。

注意：这不是“游戏测试通过”。它验证的是逻辑不崩与计数有界，
手感、可读性与平衡仍必须由人在窗口里试玩确认。
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

# 测试用临时存档目录，避免读到真实存档、也避免测试之间互相污染。
_TEST_SAVE_DIR = tempfile.mkdtemp(prefix="riftcore-test-")

import pygame  # noqa: E402

from riftcore.app import GameConfig, GameApp  # noqa: E402


class FakeKeys:
    """替代 pygame.key.get_pressed()，让 Player.update 无需显示设备即可运行。"""

    def __init__(self) -> None:
        self.pressed: set[int] = set()

    def __getitem__(self, key: int) -> bool:
        return key in self.pressed


FLOW_LABEL = {"melee": "近战专精", "spell": "法术专精", "summon": "召唤/建筑专精"}


def run(seconds: float, seed: int | None = None, force_special: bool = True,
        flow: str = "melee") -> int:
    app = GameApp(GameConfig(save_dir=_TEST_SAVE_DIR))
    if seed is not None:
        app._upgrade_rng = __import__("random").Random(seed)
    # 四把同流派，确保能走到组装与大招路径。
    app._weapon_tags = [flow] * 4
    for weapon, tag in zip(app._slot_weapons, app._weapon_tags):
        weapon.tag = tag

    if force_special:
        # 测试注入：直接把材料塞满，强迫走完“组装 → 大招 → 剑路/落弹/元素地面”全路径。
        # 真实掉率下的收集速度不归这个脚本管（那是第 6/10 步的来源系统）。
        for spec in app._special_specs.values():
            if spec.flow == flow:
                app._special_materials.update(spec.materials)

    # 必须先真正开局：`_update` 在标题页会提前返回，否则整段模拟都是空跑
    app.initialize()
    app._title_selection = 0
    app._confirm_title()

    keys = FakeKeys()
    pygame.key.get_pressed = lambda: keys  # type: ignore[assignment]

    dt = app.fixed_dt
    frames = int(seconds / dt)
    max_counts = {"enemies": 0, "projectiles": 0, "drops": 0, "sweeps": 0, "shells": 0,
                  "markers": 0, "casts": 0, "grounds": 0}
    rooms_cleared = 0

    for frame in range(frames):
        keys.pressed.clear()
        # 简单的绕圈走位 + 周期闪避，只为让移动/碰撞/掉落在跑动中被触发。
        keys.pressed.add(pygame.K_d if (frame // 90) % 2 == 0 else pygame.K_a)
        keys.pressed.add(pygame.K_s if (frame // 60) % 2 == 0 else pygame.K_w)
        if frame % 150 == 0:
            keys.pressed.add(pygame.K_SPACE)

        app._update(dt)

        if app._upgrade_pending:
            app._choose_upgrade(0)

        if app._room_cleared:
            rooms_cleared += 1
            app._enter_next_room()

        max_counts["enemies"] = max(max_counts["enemies"], len(app._enemies))
        max_counts["projectiles"] = max(max_counts["projectiles"], len(app._projectiles))
        max_counts["drops"] = max(max_counts["drops"], len(app._drops))
        max_counts["sweeps"] = max(max_counts["sweeps"], len(app._lane_sweeps))
        max_counts["shells"] = max(max_counts["shells"], len(app._skyfall_shells))
        max_counts["markers"] = max(max_counts["markers"], len(app._special_markers))
        max_counts["casts"] = max(max_counts["casts"], len(app._special_casts))
        max_counts["grounds"] = max(max_counts["grounds"], len(app._elemental_grounds))

        if app._player.health <= 0:
            print(f"玩家在 {frame * dt:.1f}s 死亡（第 {app._room_number} 房）")
            app._player.health = app._player.max_health

    total_damage = sum(app._damage_by_source.values())
    print(f"模拟 {seconds:.0f}s（{FLOW_LABEL.get(flow, flow)}）：房间 {app._room_number}，清房 {rooms_cleared} 次，"
          f"等级 {app._upgrade_count}，生命 {app._player.health:.0f}/{app._player.max_health:.0f}")
    print("实体内峰值：" + "  ".join(f"{name}={value}" for name, value in max_counts.items()))
    print(f"总伤害 {total_damage:.0f}")
    for source, amount in sorted(app._damage_by_source.items(), key=lambda item: -item[1])[:8]:
        share = amount / total_damage if total_damage else 0.0
        print(f"  {source:<20} {amount:>9.0f} {share:>6.1%}  x{app._hits_by_source.get(source, 0)}")
    print(app._special_hud_text())
    print(f"材料来源：{app._material_sources}")

    # 有界性断言：正常战斗下这些列表不应无上限增长。
    assert max_counts["sweeps"] <= 60, max_counts["sweeps"]
    assert max_counts["shells"] <= 40, max_counts["shells"]
    assert max_counts["grounds"] <= 60, max_counts["grounds"]
    assert max_counts["casts"] <= 3, max_counts["casts"]
    print("有界性检查通过")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="裂界炉心无窗口整局模拟")
    parser.add_argument("--seconds", type=float, default=120.0)
    parser.add_argument("--seed", type=int, default=20261107)
    parser.add_argument("--no-force-special", action="store_true",
                        help="不注入材料，按真实掉率观察收集速度")
    parser.add_argument("--flow", choices=("melee", "spell", "summon", "mixed"),
                        default="melee", help="四槽流派，mixed 表示不触发专精")
    args = parser.parse_args()
    flow = "ranged" if args.flow == "mixed" else args.flow
    return run(args.seconds, args.seed, force_special=not args.no_force_special, flow=flow)


if __name__ == "__main__":
    sys.exit(main())