"""生成 README 里用的游戏截图（docs/images/*.png）。

和项目里其它美术一样，截图也是脚本生成的：开一个无窗口实例，跑真实主循环若干帧，
把逻辑画布按 2 倍整数放大存成 PNG。改完画面想更新截图，重跑一次就行。

用法：
    ./.venv-dev/Scripts/python.exe tools/make_readme_shots.py
产物：
    docs/images/battle.png   普通战斗房（武器自动开火、小怪压上来）
    docs/images/boss.png     最终首领（三阶段机制 + 小怪潮 + 召唤物）
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import pygame

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

from demo_capture import ScriptedKeys, boot_app, equip, grow_enemy  # noqa: E402

OUT_DIR = ROOT / "docs" / "images"


def _shoot(app, frames: int, out: Path, scale: int = 2) -> None:
    """跑 frames 帧真实主循环，然后把逻辑画布按整数倍放大存盘。"""
    from PIL import Image

    app._render()
    for index in range(frames):
        app._update(1 / 60)
        app._render()
    raw = OUT_DIR / f".{out.stem}_raw.png"
    pygame.image.save(app._canvas, raw)
    with Image.open(raw) as image:
        big = image.resize((image.width * scale, image.height * scale), Image.NEAREST)
    big.save(out)
    raw.unlink()
    print(f"  {out.relative_to(ROOT)}  {big.width}×{big.height}")


def shot_battle() -> None:
    app, keys = boot_app(room_number=6)
    keys.down = set()
    equip(app, ["iron_cleaver", "repeater_crossbow", "arc_bolt", "zero_ice_nail"])
    app._player.max_health = 9999.0
    app._player.health = 9999.0
    bounds = app._room.bounds
    app._player.x, app._player.y = bounds.centerx, bounds.centery + 40
    for offset, kind in (((-104, -58), "crawler"), ((96, -62), "ranged"),
                         ((-78, 34), "charger"), ((92, 44), "bomber"),
                         ((4, -84), "pyromancer"), ((-30, -30), "skitter"),
                         ((56, -16), "brute"), ((-96, 10), "artillery")):
        grow_enemy(app, kind, offset, health=150.0)
    _shoot(app, 240, OUT_DIR / "battle.png")


def shot_boss() -> None:
    from riftcore.route import RoomKind

    app, keys = boot_app(room_number=12, keep_spawner=True)
    keys.down = set()
    app._route.current.kind = RoomKind.FINAL_BOSS
    # 必须在「进房」之前就把房型改成首领房：boot_app 已经按普通战斗房准备过一次，
    # 只改 kind 不会再生成首领（上一版截图里没有首领就是这个原因），所以要重新准备一次。
    app._prepare_current_route_room()
    equip(app, ["repeater_crossbow", "coil_cannon", "rail_needle", "zero_ice_nail"])
    app._total_enemies = 40
    app._enemies_to_spawn = 40
    app._alive_limit = 7
    for key in ("chain_hit", "explode_on_hit", "room_turret", "mirror_bastion",
                "orbit_shard", "decoy"):
        app._item_effects[key] = 1
    app._deploy_room_summons()
    bounds = app._room.bounds
    # 玩家压在底部：首领在房间上方，截图时两者都在画面里、不会被特效糊住
    app._player.x, app._player.y = bounds.centerx, bounds.bottom - 30
    app._player.max_health = 9999.0
    app._player.health = 9999.0
    # 手动摆几只小怪：比等刷怪器快，而且不会弹出「精英怪：金色外框…」的新手提示条，
    # 截出来的画面干净、首领不被文字挡住。
    for offset, kind in (((-150, -40), "ranged"), ((140, -60), "bomber"),
                         ((-120, 30), "charger"), ((150, 20), "pyromancer")):
        grow_enemy(app, kind, offset, health=200.0)
    _shoot(app, 75, OUT_DIR / "boss.png")


def main() -> int:
    pygame.init()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tempfile.mkdtemp(prefix="riftcore-shot-")
    shot_battle()
    shot_boss()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
