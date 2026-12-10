"""裂界炉心（Riftcore）启动入口。

三种用法：
1. 双击 `run_game.pyw` 或运行 `python main.py` —— 正常开局。
2. `python main.py --selftest` —— 无头跑 120 帧并自检资源是否齐全，
   结果同时打印到屏幕并写入 `selftest_report.txt`（打包成 exe 后没有控制台，
   靠这个文件与退出码判断）。
3. `python main.py --frames N` —— 只跑 N 帧，用于快速冒烟。
"""

from __future__ import annotations

import os
from pathlib import Path
import sys


def _ensure_source_root() -> None:
    """源码运行时把 src/ 加进 import 路径；打包后资源已在 sys.path 里。"""
    if getattr(sys, "frozen", False):
        return
    root = Path(__file__).resolve().parent / "src"
    if root.is_dir() and str(root) not in sys.path:
        sys.path.insert(0, str(root))


def _run_selftest(frames: int) -> int:
    """无头自检：跑若干帧 + 逐项检查资源，返回 0 表示通过。"""
    from riftcore import GameApp
    from riftcore.app import GameApp as _GameApp  # noqa: F401 - 便于读取 FONT_SOURCE
    from riftcore.paths import is_frozen, resource_root, user_root

    report: list[str] = []
    failures: list[str] = []

    def check(label: str, ok: bool, detail: str = "") -> None:
        report.append(f"{'OK  ' if ok else 'FAIL'} {label}{(' ' + detail) if detail else ''}")
        if not ok:
            failures.append(label)

    check("打包运行", True, "是" if is_frozen() else "否（源码模式）")
    root = resource_root()
    check("资源根目录", root.is_dir(), str(root))
    for relative in ("data/items.json", "data/weapons.json", "data/item_icons.json",
                     "assets/sprites/player.png", "assets/sprites/turret_base.png",
                     "assets/sprites/summon_hound.png", "assets/tiles/floor.png",
                     "assets/audio"):
        check(relative, (root / relative).exists())
    check("可写目录", user_root().is_dir(), str(user_root()))

    try:
        import pygame

        app = GameApp()
        app.initialize()
        # 1) 开始界面若干帧
        for _ in range(frames):
            app._update(1 / 60)
            app._render()
        check("开始界面跑帧", True, f"{frames} 帧无异常")
        check("中文字体", bool(app._cjk_font_available), GameApp.FONT_SOURCE or "未找到")
        check("敌种动画", len(app._enemy_frames) > 0, f"{len(app._enemy_frames)} 组")
        check("武器定义", len(app._weapon_defs) > 0, f"{len(app._weapon_defs)} 把")
        check("道具定义", len(app._item_defs) > 0, f"{len(app._item_defs)} 件")

        # 2) 开局并真的打一场：验证战斗循环、刷怪、渲染整条链路
        app._title_selection = 0
        app._confirm_title()
        check("开局", not app._title_open)
        # 路线是随机生成的：首个房间可能是休息/事件房，那样 300 帧内根本不会有怪。
        # 自检必须确定性地落在战斗房，否则「刷怪」这项会偶发失败。
        from riftcore.route import BATTLE_KINDS as _BATTLE_KINDS

        battle_index = next((index for index, node in enumerate(app._route.nodes)
                             if node.kind in _BATTLE_KINDS), None)
        if battle_index is not None:
            app._route.index = battle_index
            app._prepare_current_route_room()
            app._close_room_panel()
            app._room_cleared = False
        for _ in range(300):
            app._update(1 / 60)
            app._render()
        enemies = sum(1 for enemy in app._enemies if enemy.health > 0)
        check("战斗跑帧", True, "300 帧无异常")
        check("刷怪", enemies > 0, f"场上 {enemies} 只")
        shot = user_root() / "selftest_battle.png"
        pygame.image.save(pygame.transform.scale(app._canvas, (960, 540)), str(shot))
        check("战斗截图", shot.is_file(), str(shot))
        pygame.quit()
    except Exception as error:  # noqa: BLE001 - 自检要报告任何异常
        failures.append(f"运行异常：{type(error).__name__}: {error}")
        report.append(f"FAIL 运行异常：{type(error).__name__}: {error}")

    report.append("")
    report.append("SELFTEST PASS" if not failures else "SELFTEST FAIL: " + "、".join(failures))
    text = "\n".join(report)
    print(text)
    try:
        (user_root() / "selftest_report.txt").write_text(text + "\n", encoding="utf-8")
    except OSError:
        pass
    return 0 if not failures else 1


def main(argv: list[str]) -> int:
    _ensure_source_root()
    selftest = "--selftest" in argv
    frames = 120
    if "--frames" in argv:
        try:
            frames = max(1, int(argv[argv.index("--frames") + 1]))
        except (IndexError, ValueError):
            print("--frames 需要一个正整数")
            return 2
    if selftest:
        # 自检必须能跑在无显示器 / 无声卡的机器上（打包验证、CI）。
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
        return _run_selftest(frames)

    from riftcore import GameApp

    app = GameApp()
    if "--frames" in argv:
        app.run(max_frames=frames)
        return 0
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
