"""量一下 A* 的账：单次求解耗时、以及同一张图上 A* 比 Dijkstra/BFS 少扩多少格。

路演里引用的数字（单次 ≈1ms、BFS 要扩几倍）都由这个脚本实测，改了 nav.py 就重跑一遍。

用法：
    ./.venv-dev/Scripts/python.exe tools/measure_nav.py
"""

from __future__ import annotations

import heapq
import statistics
import sys
import time
from pathlib import Path

import pygame

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from riftcore.nav import NavGrid  # noqa: E402

BOUNDS = pygame.Rect(18, 28, 444, 224)          # 真实的房间可战斗区域（480×270 去掉 HUD 边）
OBSTACLES = [pygame.Rect(120, 60, 24, 120),     # 一根竖墙
             pygame.Rect(280, 110, 24, 140),    # 另一根竖墙（错开，逼出一次绕行）
             pygame.Rect(180, 190, 48, 22)]     # 一段横台
STEPS = ((1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
         (1, 1, 1.4142135), (1, -1, 1.4142135), (-1, 1, 1.4142135), (-1, -1, 1.4142135))


def dijkstra_pops(grid: NavGrid, start: pygame.Vector2, goal: pygame.Vector2) -> int:
    """同图、同代价规则的 Dijkstra（只看 g），返回出队格数。"""
    s = grid.nearest_walkable(start)
    g = grid.nearest_walkable(goal)
    if s is None or g is None:
        return 0
    cols, rows, blocked = grid.cols, grid.rows, grid.blocked
    total = cols * rows
    dist = [float("inf")] * total
    begin, target = s[1] * cols + s[0], g[1] * cols + g[0]
    dist[begin] = 0.0
    heap = [(0.0, begin)]
    popped = 0
    while heap:
        current, index = heapq.heappop(heap)
        if current > dist[index] + 1e-9:
            continue
        popped += 1
        if index == target:
            break
        col, row = index % cols, index // cols
        for dcol, drow, step in STEPS:
            ncol, nrow = col + dcol, row + drow
            if ncol < 0 or nrow < 0 or ncol >= cols or nrow >= rows:
                continue
            nindex = nrow * cols + ncol
            if blocked[nindex]:
                continue
            if dcol and drow and (blocked[row * cols + ncol] or blocked[nrow * cols + col]):
                continue
            candidate = current + step
            if candidate < dist[nindex] - 1e-9:
                dist[nindex] = candidate
                heapq.heappush(heap, (candidate, nindex))
    return popped


def main() -> int:
    pygame.init()
    grid = NavGrid(BOUNDS, OBSTACLES, inflate=15)
    start = pygame.Vector2(50, 60)
    goal = pygame.Vector2(430, 210)

    visited: list = []
    path = grid.path(start, goal, visit_log=visited, ignore_line_of_sight=True)
    pops = dijkstra_pops(grid, start, goal)
    print(f"网格 {grid.cols}×{grid.rows}（{grid.cols * grid.rows} 格）")
    print(f"路径点数 {len(path)}  A* 出队 {len(visited)} 格  "
          f"Dijkstra 出队 {pops} 格  →  {pops / max(1, len(visited)):.2f} 倍")

    samples = []
    for _ in range(200):
        begin = time.perf_counter()
        grid.path(start, goal, ignore_line_of_sight=True)
        samples.append((time.perf_counter() - begin) * 1000.0)
    samples.sort()
    print(f"单次求解 中位 {statistics.median(samples):.2f} ms  "
          f"均值 {statistics.fmean(samples):.2f} ms  P95 {samples[int(len(samples) * 0.95)]:.2f} ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
