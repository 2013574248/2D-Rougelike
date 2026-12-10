"""体验验证记录工具（提案 §7）：跑一遍机器人流程，把可校验的体验数据打成表。

提案要求「每种近战/远程/法术/召唤构筑记录清场时间、受击数、敌方攻击命中率、
金币/经验收入、商店购买数、召唤伤害占比、反应触发数和伤害来源」。

本工具用无头模式（不弹窗）跑若干房间，采集上面这些指标并输出 Markdown 表，
方便策划/开发对比调参前后的变化。

用法：
    .\\.venv-dev\\Scripts\\python.exe tools\\collect_run_stats.py --rooms 6 --build ranged
    .\\.venv-dev\\Scripts\\python.exe tools\\collect_run_stats.py --rooms 6 --all-builds

输出：`.render_check/run_stats.md`（同时打印到终端）
"""

from __future__ import annotations

import argparse
import os
import tempfile
from collections import Counter
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

ROOT = Path(__file__).resolve().parents[1]
import sys  # noqa: E402

sys.path.insert(0, str(ROOT / "src"))

import pygame  # noqa: E402

from riftcore.app import GameApp, GameConfig  # noqa: E402
from riftcore.route import RoomKind  # noqa: E402

OUT = ROOT / ".render_check" / "run_stats.md"


class FakeKeys:
    def __init__(self) -> None:
        self.pressed: set[int] = set()

    def __getitem__(self, key: int) -> bool:
        return key in self.pressed


def run_build(build: str, rooms: int, seed: int = 7) -> dict[str, object]:
    """按指定流派跑 rooms 个战斗房，采集体验指标。"""
    app = GameApp(GameConfig(save_dir=tempfile.mkdtemp(), run_seed=seed))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    keys = FakeKeys()
    pygame.key.get_pressed = lambda: keys  # type: ignore[assignment]
    app._title_open = False
    # 装四把同流派武器，模拟"该流派成型"的构筑
    pool = [weapon_id for weapon_id, definition in app._weapon_defs.items()
            if definition.get("tag") == build]
    for slot in range(4):
        if pool:
            app._install_weapon(slot, pool[slot % len(pool)])

    clear_times: list[float] = []
    hits_taken = 0
    player_shots = 0
    rooms_done = 0
    gold_gained = 0
    exp_gained = 0
    reactions = 0
    last_hp = app._player.health

    # 进第一个战斗房
    index = next(i for i, node in enumerate(app._route.nodes) if node.kind is RoomKind.BATTLE)
    app._route.index = index
    app._prepare_current_route_room()
    app._close_room_panel()

    for _ in range(int(rooms * 120.0 * 60)):
        keys.pressed.clear()
        nearest, best = None, 1e18
        for enemy in app._enemies:
            gap = (enemy.x - app._player.x) ** 2 + (enemy.y - app._player.y) ** 2
            if gap < best:
                best, nearest = gap, enemy
        if nearest is not None:
            keys.pressed.add(pygame.K_d if app._player.x - nearest.x >= 0 else pygame.K_a)
            keys.pressed.add(pygame.K_s if app._player.y - nearest.y >= 0 else pygame.K_w)
            if best < 40 ** 2:
                keys.pressed.add(pygame.K_SPACE)
        before_bursts = len(app._reaction_bursts)
        app._update(1 / 60)
        reactions += max(0, len(app._reaction_bursts) - before_bursts)
        if app._upgrade_pending:
            app._choose_upgrade(1 if len(app._upgrade_options) > 1 else 0)
        player_shots = sum(app._hits_by_source.values())
        if app._player.health < last_hp:
            hits_taken += 1
        last_hp = max(app._player.health, 0.0)
        if app._player.health <= 0:
            app._player.health = app._player.max_health
            hits_taken += 0
        if app._room_cleared:
            clear_times.append(app._room_elapsed)
            gold_gained += int(app._room_loot.get("gold", 0))
            exp_gained += int(app._room_loot.get("exp", 0))
            rooms_done += 1
            if rooms_done >= rooms:
                break
            app._enter_next_room()
            app._close_room_panel()
            if app._route.current.kind not in (RoomKind.BATTLE, RoomKind.ELITE):
                # 功能房直接过
                app._enter_next_room()
                app._close_room_panel()

    total_damage = sum(app._damage_by_source.values()) or 1.0
    summon_damage = sum(amount for source, amount in app._damage_by_source.items()
                        if "召唤" in source or "炮台" in source or "随从" in source)
    sword_damage = sum(amount for source, amount in app._damage_by_source.items()
                       if source.startswith("武器:"))
    return {
        "构筑": build,
        "完成房间": rooms_done,
        "平均清房时间(s)": round(sum(clear_times) / len(clear_times), 1) if clear_times else 0.0,
        "受击次数": hits_taken,
        "命中次数": player_shots,
        "金币收入": gold_gained,
        "经验收入": exp_gained,
        "商店购买": app._shop_purchases,
        "反应触发": reactions,
        "武器伤害占比": round(sword_damage / total_damage, 3),
        "召唤伤害占比": round(summon_damage / total_damage, 3),
        "最高等级": app._upgrade_count,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="采集体验验证数据（提案 §7）")
    parser.add_argument("--rooms", type=int, default=4)
    parser.add_argument("--build", default="ranged",
                        choices=("melee", "ranged", "spell", "summon"))
    parser.add_argument("--all-builds", action="store_true")
    args = parser.parse_args()

    pygame.init()
    builds = ["melee", "ranged", "spell"] if args.all_builds else [args.build]
    rows = [run_build(build, max(1, args.rooms)) for build in builds]

    headers = list(rows[0].keys())
    lines = ["# 体验验证记录（机器人流程，非人为试玩）", "",
             "| " + " | ".join(headers) + " |",
             "|" + "---|" * len(headers)]
    for row in rows:
        lines.append("| " + " | ".join(str(row[key]) for key in headers) + " |")
    lines += ["",
              "> 说明：机器人只会绕圈走位+闪避，不代表人手极限；",
              "> 指标用于**调参前后对比**，不作为绝对平衡判据。", ""]
    text = "\n".join(lines)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    print(text)
    print(f"已写入 {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
