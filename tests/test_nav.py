"""绕柱子寻路（nav.py）回归测试：网格、A*、视线、拉直，以及「敌人真的能绕过柱子」。

运行：
    .\\.venv-dev\\Scripts\\python.exe tests\\test_nav.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

_TEST_SAVE_DIR = tempfile.mkdtemp(prefix="riftcore-nav-")

import pygame  # noqa: E402

pygame.init()

from riftcore.app import Enemy, GameApp, GameConfig  # noqa: E402
from riftcore.nav import NAV_REPLAN_TOKENS, NavCache, NavGrid  # noqa: E402
from riftcore.route import RoomKind  # noqa: E402

ROOM = pygame.Rect(0, 0, 480, 270)


class QuietKeys:
    """无窗口环境下的「没按键」。"""

    def __getitem__(self, _index: int) -> bool:
        return False


def make_app(obstacles: tuple[pygame.Rect, ...] = ()) -> GameApp:
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=3))
    app.initialize()
    app._title_open = False
    app._close_room_panel()
    app._start_new_run()
    index = next(index for index, node in enumerate(app._route.nodes)
                 if node.kind in (RoomKind.BATTLE,))
    app._route.index = index
    app._prepare_current_route_room()
    app._slot_weapon_ids = ["", "", "", ""]     # 关掉自动开火：只验证移动
    app._enemies = []
    app._enemies_to_spawn = 0
    app._room.obstacles = tuple(obstacles)
    return app


def walk_until_close(app: GameApp, enemy: Enemy, frames: int = 1800,
                     tolerance: float = 14.0) -> tuple[int | None, int]:
    """跑到敌人贴上玩家为止，返回（用了几帧, 穿模帧数）。"""
    overlaps = 0
    for frame in range(frames):
        app._update(1 / 60)
        box = pygame.Rect(round(enemy.x - enemy.radius), round(enemy.y - enemy.radius),
                          enemy.radius * 2, enemy.radius * 2)
        if any(box.colliderect(obstacle) for obstacle in app._room.obstacles):
            overlaps += 1
        if enemy.position.distance_to(
                pygame.Vector2(app._player.x, app._player.y)) < tolerance:
            return frame, overlaps
    return None, overlaps


# ---------------------------------------------------------------- 网格与 A*

def test_grid_marks_obstacle_cells() -> None:
    grid = NavGrid(ROOM, [pygame.Rect(200, 100, 32, 32)], inflate=8)
    assert grid.blocked_at(pygame.Vector2(216, 116)), "障碍中心必须被标成不可走"
    assert not grid.blocked_at(pygame.Vector2(80, 80)), "空地不该被标成不可走"


def test_line_of_sight_respects_pillar() -> None:
    grid = NavGrid(ROOM, [pygame.Rect(220, 60, 24, 150)], inflate=6)
    assert not grid.has_line(pygame.Vector2(120, 135), pygame.Vector2(360, 135)), \
        "柱子正中间挡着，视线必须被判定为不通"
    assert grid.has_line(pygame.Vector2(120, 40), pygame.Vector2(360, 40)), \
        "柱子上面是空的，视线应当通"


def test_path_goes_around_pillar() -> None:
    pillar = pygame.Rect(220, 60, 24, 150)
    grid = NavGrid(ROOM, [pillar], inflate=6)
    start, goal = pygame.Vector2(120, 135), pygame.Vector2(360, 135)
    path = grid.path(start, goal)
    assert path, "有路就必须求出路径"
    assert not any(pillar.inflate(2, 2).collidepoint((point.x, point.y)) for point in path), \
        "路点不能落在柱子里"
    length = start.distance_to(path[0])
    for index in range(len(path) - 1):
        length += path[index].distance_to(path[index + 1])
    assert length > start.distance_to(goal), "绕过柱子，路径一定比直线长"


def test_path_is_smoothed() -> None:
    """拉直之后不该是一格一格的锯齿：8px 网格下 240px 直线最多 3 个路点。"""
    grid = NavGrid(ROOM, [], inflate=6)
    path = grid.path(pygame.Vector2(40, 40), pygame.Vector2(400, 220))
    assert len(path) == 1, f"空地直线应当只有 1 个路点，实际 {len(path)} 个"


def test_unreachable_goal_returns_empty() -> None:
    walls = [pygame.Rect(300, 80, 16, 110), pygame.Rect(380, 80, 16, 110),
             pygame.Rect(300, 80, 96, 16), pygame.Rect(300, 174, 96, 16)]
    grid = NavGrid(ROOM, walls, inflate=6)
    assert grid.path(pygame.Vector2(60, 135), pygame.Vector2(348, 135)) == [], \
        "被墙围死的目标应当返回空路径（调用方回退到原来的走法）"


def test_narrow_gap_is_passable() -> None:
    """柱子之间 30px 的缝：小怪必须能过（以前按「格子与障碍相交」判定会把缝堵死）。"""
    walls = [pygame.Rect(200, 60, 20, 150), pygame.Rect(200, 150, 20, 150)]
    grid = NavGrid(ROOM, walls, inflate=7)
    path = grid.path(pygame.Vector2(120, 135), pygame.Vector2(320, 135))
    assert path, "30px 的缝应当能穿过去"


def test_replan_budget_is_limited() -> None:
    cache = NavCache()
    cache.sync(ROOM, (pygame.Rect(200, 100, 32, 32),))
    granted = sum(1 for _ in range(10) if cache.spend())
    assert granted == NAV_REPLAN_TOKENS, f"每帧重算次数应被预算限制为 {NAV_REPLAN_TOKENS}"


def test_cache_rebuilds_when_obstacles_change() -> None:
    cache = NavCache()
    cache.sync(ROOM, (pygame.Rect(200, 100, 32, 32),))
    with_pillar = cache.grid(7)
    assert with_pillar.blocked_at(pygame.Vector2(216, 116))
    cache.sync(ROOM, ())          # 演示脚本和换房都会直接改 obstacles
    assert not cache.grid(7).blocked_at(pygame.Vector2(216, 116)), \
        "障碍清空后网格必须重建"


# ---------------------------------------------------------------- 敌人真的绕过柱子

def test_enemy_reaches_player_around_pillar() -> None:
    app = make_app()
    bounds = app._room.bounds
    pillar = pygame.Rect(bounds.centerx - 10, bounds.top + 40, 20, 120)
    app._room.obstacles = (pillar,)
    app._player.x, app._player.y = bounds.right - 48, bounds.centery
    enemy = Enemy(bounds.left + 40, bounds.centery, health=99999, radius=7,
                  speed=52, kind="beetle")
    app._enemies = [enemy]
    assert not app._nav.grid(7).has_line(enemy.position,
                                         pygame.Vector2(app._player.x, app._player.y)), \
        "测试前提：柱子必须正好挡在中间"
    frames, overlaps = walk_until_close(app, enemy)
    assert frames is not None, "敌人应当绕过柱子贴上玩家"
    assert overlaps == 0, f"绕行过程中不能穿进柱子（穿模 {overlaps} 帧）"


def test_enemy_passes_through_wall_gap() -> None:
    app = make_app()
    bounds = app._room.bounds
    app._room.obstacles = (pygame.Rect(bounds.centerx, bounds.top, 14, 130),
                           pygame.Rect(bounds.centerx, bounds.top + 160, 14, bounds.height))
    app._player.x, app._player.y = bounds.right - 48, bounds.centery
    enemy = Enemy(bounds.left + 40, bounds.centery, health=99999, radius=7,
                  speed=52, kind="beetle")
    app._enemies = [enemy]
    frames, overlaps = walk_until_close(app, enemy)
    assert frames is not None, "长墙留缺口时，敌人应当从缺口绕过去"
    assert overlaps == 0, "绕行时不能穿墙"


def test_no_obstacle_room_keeps_direct_chase() -> None:
    """没有障碍的房间必须保持原来的直线追击（不额外绕路，也不多算路径）。"""
    app = make_app()
    bounds = app._room.bounds
    app._player.x, app._player.y = bounds.right - 48, bounds.centery
    enemy = Enemy(bounds.left + 40, bounds.centery, health=99999, radius=7,
                  speed=52, kind="beetle")
    app._enemies = [enemy]
    frames, _overlaps = walk_until_close(app, enemy)
    assert frames is not None, "空房间必须直线贴上玩家"
    assert frames < 450, f"空房间不该绕路（用了 {frames} 帧）"
    assert not enemy.nav_path, "空房间不该留下寻路路径"


def test_enclosed_player_falls_back_instead_of_freezing() -> None:
    """玩家被围死（真的没有路）时，敌人不能卡死——回退到原来的走法继续动。"""
    app = make_app()
    bounds = app._room.bounds
    app._room.obstacles = (
        pygame.Rect(bounds.centerx, bounds.centery - 70, 16, 140),
        pygame.Rect(bounds.centerx + 96, bounds.centery - 70, 16, 140),
        pygame.Rect(bounds.centerx, bounds.centery - 70, 112, 16),
        pygame.Rect(bounds.centerx, bounds.centery + 54, 112, 16),
    )
    app._player.x, app._player.y = bounds.centerx + 52, bounds.centery
    enemy = Enemy(bounds.left + 40, bounds.centery, health=99999, radius=7,
                  speed=52, kind="beetle")
    app._enemies = [enemy]
    start = pygame.Vector2(enemy.x, enemy.y)
    for _ in range(240):
        app._update(1 / 60)
    assert pygame.Vector2(enemy.x, enemy.y).distance_to(start) > 40, \
        "没有可行路径时也要动起来（回退到贴墙滑行），不能原地卡住"


def test_charger_dash_stops_at_pillar() -> None:
    """冲锋兵的冲刺撞到柱子要当场停下，不能穿过去。"""
    app = make_app()
    bounds = app._room.bounds
    app._player.x, app._player.y = bounds.centerx + 120, bounds.centery
    charger = Enemy(bounds.centerx - 60, bounds.centery, health=99999, radius=8,
                    speed=52, kind="charger")
    pillar = pygame.Rect(bounds.centerx - 6, bounds.centery - 40, 18, 80)
    app._room.obstacles = (pillar,)
    app._enemies = [charger]
    charger.attack_cooldown = 0.0
    charger.attack_windup = 0.0
    charger.facing = pygame.Vector2(1, 0)
    for _ in range(120):
        app._update(1 / 60)
        box = pygame.Rect(round(charger.x - charger.radius), round(charger.y - charger.radius),
                          charger.radius * 2, charger.radius * 2)
        assert not box.colliderect(pillar), "冲刺不能穿进柱子"
    assert charger.x < pillar.left, "撞墙后应当停在柱子这一侧，而不是穿到另一边"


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
