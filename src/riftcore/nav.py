"""网格寻路：让敌人绕开柱子，而不是贴着障碍磨。

为什么单独一个模块：敌人移动的「往哪走」和「能不能走」是两件事。
`Enemy._move_with_slide` 只负责后者（撞墙时沿边缘滑开），
前者以前只有「朝玩家直线走 + 卡住了就随机侧移一小段」，
遇到长墙或凹角会一直贴着柱子磨。这里把「往哪走」换成 A*：

- 房间是 480×270，地砖 16px，所以网格只要 30×17，纯 Python 也够快；
- 障碍按敌人半径「膨胀」，小怪能过的缝大怪过不去；
- A* 用 8 邻接 + 禁止贴角穿越，避免斜着从两根柱子的缝里切过去；
- 路径再做一次「拉直」：视线能直达就跳过中间点，走起来是直线，不是一格一格折。

调用方只需要：每帧 `cache.sync(...)` 一次，然后 `cache.grid(半径).path(起点, 终点)`。
"""

from __future__ import annotations

import heapq
from collections.abc import Iterable

import pygame

NAV_CELL = 8                   # 半格：柱子之间 30px 的缝也要能过
NAV_INFLATE_STEP = 2.0         # 半径分档：6/8/10/12/14 共用一个网格
NAV_CLEARANCE = 8.0            # 除了半径再留 8px 余量：路径不会贴着墙角，怪不会磨着转
NAV_REPLAN_TOKENS = 2          # 每帧允许重算几条路径（把开销摊平到多帧）
NAV_REPLAN_INTERVAL = 0.40     # 同一条路径至少隔这么久才重算（秒）
NAV_GOAL_DRIFT = 24.0          # 目标移动超过这个距离就立刻重算

_SQRT2 = 2.0 ** 0.5
_NEIGHBORS = (
    (1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
    (1, 1, _SQRT2), (1, -1, _SQRT2), (-1, 1, _SQRT2), (-1, -1, _SQRT2),
)
_UNREACHABLE = float("inf")


def _octile(dx: int, dy: int) -> float:
    """A* 的启发式：八方向移动下的真实最短距离（可采纳，不会高估）。"""
    ax, ay = abs(dx), abs(dy)
    return (ax + ay) + (_SQRT2 - 2.0) * min(ax, ay)


class NavGrid:
    """一间房的栅格：哪些格子能走、两点之间有没有直线、A* 怎么绕。"""

    __slots__ = ("bounds", "cell", "cols", "rows", "inflate", "blocked")

    def __init__(self, bounds: pygame.Rect, obstacles: Iterable[pygame.Rect],
                 inflate: float = 10.0) -> None:
        self.bounds = pygame.Rect(bounds)
        self.cell = NAV_CELL
        self.inflate = float(inflate)
        self.cols = max(1, self.bounds.width // self.cell)
        self.rows = max(1, self.bounds.height // self.cell)
        blocked = [False] * (self.cols * self.rows)
        pad = max(1, int(round(self.inflate)))
        for obstacle in obstacles:
            # 按「格子中心是否落在膨胀后的障碍里」判定，而不是「格子跟障碍有交叠」：
            # 后者会让 30px 的缝在两格宽的格子上被判成不可通行（怪就只能贴着柱子磨）。
            inflated = obstacle.inflate(pad * 2, pad * 2)
            col0 = max(0, self.col(inflated.left))
            col1 = min(self.cols - 1, self.col(inflated.right))
            row0 = max(0, self.row(inflated.top))
            row1 = min(self.rows - 1, self.row(inflated.bottom))
            for row in range(row0, row1 + 1):
                base = row * self.cols
                for col in range(col0, col1 + 1):
                    center = self.center(col, row)
                    if inflated.collidepoint((center.x, center.y)):
                        blocked[base + col] = True
            # 兜底：比格子还小的障碍，至少把它中心那一格堵上
            core_col = self.col(obstacle.centerx)
            core_row = self.row(obstacle.centery)
            if 0 <= core_col < self.cols and 0 <= core_row < self.rows:
                blocked[core_row * self.cols + core_col] = True
        self.blocked = blocked

    # ---- 坐标换算 -----------------------------------------------------
    def col(self, x: float) -> int:
        return int((x - self.bounds.left) // self.cell)

    def row(self, y: float) -> int:
        return int((y - self.bounds.top) // self.cell)

    def center(self, col: int, row: int) -> pygame.Vector2:
        return pygame.Vector2(self.bounds.left + (col + 0.5) * self.cell,
                              self.bounds.top + (row + 0.5) * self.cell)

    def walkable(self, col: int, row: int) -> bool:
        if col < 0 or row < 0 or col >= self.cols or row >= self.rows:
            return False
        return not self.blocked[row * self.cols + col]

    def blocked_at(self, point: pygame.Vector2) -> bool:
        return not self.walkable(self.col(point.x), self.row(point.y))

    # ---- 视线 ---------------------------------------------------------
    def has_line(self, start: pygame.Vector2, end: pygame.Vector2) -> bool:
        """两点之间有没有一段走得通的直线（沿线段按半格采样）。"""
        delta = end - start
        distance = delta.length()
        if distance < 1e-6:
            return not self.blocked_at(start)
        steps = int(distance / (self.cell * 0.5)) + 1
        for index in range(1, steps + 1):
            if self.blocked_at(start + delta * (index / steps)):
                return False
        return True

    def nearest_walkable(self, point: pygame.Vector2) -> tuple[int, int] | None:
        """点落在被膨胀的格子里时，找最近的能走的格子（最多绕 4 格）。"""
        col, row = self.col(point.x), self.row(point.y)
        if self.walkable(col, row):
            return col, row
        for radius in range(1, 5):
            best = None
            best_distance = _UNREACHABLE
            for drow in range(-radius, radius + 1):
                for dcol in range(-radius, radius + 1):
                    if max(abs(dcol), abs(drow)) != radius:
                        continue
                    if not self.walkable(col + dcol, row + drow):
                        continue
                    candidate = self.center(col + dcol, row + drow)
                    gap = candidate.distance_squared_to(point)
                    if gap < best_distance:
                        best_distance = gap
                        best = (col + dcol, row + drow)
            if best is not None:
                return best
        return None

    # ---- 路径 ---------------------------------------------------------
    def path(self, start: pygame.Vector2, goal: pygame.Vector2,
             visit_log: list | None = None,
             ignore_line_of_sight: bool = False) -> list[pygame.Vector2]:
        """A* 求一条从 start 到 goal 的折线（世界坐标，已拉直）。走不通就返回空表。

        visit_log 用来调试/讲解：把「扩展过的格子 + 它的 g 值」按顺序塞进去，
        演示时就能把搜索过程画出来（正常游戏逻辑不传这个参数，零开销）。
        """
        start_cell = self.nearest_walkable(start)
        goal_cell = self.nearest_walkable(goal)
        if start_cell is None or goal_cell is None:
            return []
        if start_cell == goal_cell:
            return [pygame.Vector2(goal)]
        if not ignore_line_of_sight and self.has_line(start, goal):
            return [pygame.Vector2(goal)]

        cols, rows, blocked = self.cols, self.rows, self.blocked
        start_index = start_cell[1] * cols + start_cell[0]
        goal_index = goal_cell[1] * cols + goal_cell[0]
        # 用定长数组而不是 dict：格子数是固定的，数组下标比哈希快一倍多
        total = cols * rows
        came_from = [-1] * total
        cost = [_UNREACHABLE] * total
        cost[start_index] = 0.0
        goal_col, goal_row = goal_cell
        heap: list[tuple[float, int]] = [(_octile(goal_col - start_cell[0],
                                                  goal_row - start_cell[1]), start_index)]
        found = False
        while heap:
            _, current = heapq.heappop(heap)
            if current == goal_index:
                found = True
                break
            cx, cy = current % cols, current // cols
            current_cost = cost[current]
            if visit_log is not None:
                visit_log.append((cx, cy, current_cost))
            for dcol, drow, step in _NEIGHBORS:
                ncol, nrow = cx + dcol, cy + drow
                if ncol < 0 or nrow < 0 or ncol >= cols or nrow >= rows:
                    continue
                nindex = nrow * cols + ncol
                if blocked[nindex]:
                    continue
                # 禁止贴着柱子斜穿：两个正交格都必须能走
                if dcol and drow and (blocked[cy * cols + ncol] or blocked[nrow * cols + cx]):
                    continue
                candidate = current_cost + step
                if candidate >= cost[nindex]:
                    continue
                cost[nindex] = candidate
                came_from[nindex] = current
                heapq.heappush(heap, (candidate + _octile(goal_col - ncol, goal_row - nrow),
                                      nindex))
        if not found:
            return []
        cells: list[tuple[int, int]] = []
        walker = goal_index
        while walker != -1:
            cells.append((walker % cols, walker // cols))
            walker = came_from[walker]
        cells.reverse()
        points = [self.center(col, row) for col, row in cells[1:]]
        points.append(pygame.Vector2(goal))
        return self.simplify(start, points)

    def simplify(self, start: pygame.Vector2, points: list[pygame.Vector2]) -> list[pygame.Vector2]:
        """拉直：从当前位置能直接看到更远的点，就跳过中间的路点。"""
        if len(points) <= 1:
            return points
        result: list[pygame.Vector2] = []
        anchor = start
        index = 0
        while index < len(points):
            chosen = index
            for probe in range(len(points) - 1, index - 1, -1):
                if self.has_line(anchor, points[probe]):
                    chosen = probe
                    break
            result.append(points[chosen])
            anchor = points[chosen]
            index = chosen + 1
        return result


class NavCache:
    """每间房一份网格缓存：障碍变了（含演示脚本清空障碍）就自动重建。"""

    __slots__ = ("_key", "_bounds", "_obstacles", "_grids", "tokens")

    def __init__(self) -> None:
        self._key: tuple | None = None
        self._bounds = pygame.Rect(0, 0, 1, 1)
        self._obstacles: tuple[pygame.Rect, ...] = ()
        self._grids: dict[float, NavGrid] = {}
        self.tokens = NAV_REPLAN_TOKENS

    def sync(self, bounds: pygame.Rect, obstacles: Iterable[pygame.Rect]) -> None:
        """每帧调一次：房间或障碍变了就丢掉旧网格，并重置本帧的重算预算。"""
        obstacles = tuple(obstacles)
        key = (bounds.left, bounds.top, bounds.width, bounds.height,
               tuple((rect.x, rect.y, rect.width, rect.height) for rect in obstacles))
        if key != self._key:
            self._key = key
            self._bounds = pygame.Rect(bounds)
            self._obstacles = obstacles
            self._grids.clear()
        self.tokens = NAV_REPLAN_TOKENS

    def grid(self, radius: float) -> NavGrid:
        """按敌人半径取对应膨胀档位的网格（半径相近的共用一张）。

        膨胀 = 半径 + NAV_CLEARANCE：只按半径膨胀的话，路径会正好贴着墙角走，
        怪物转向时被墙角挡住、来回抖（实测会卡在缺口口子上）。
        """
        step = max(NAV_INFLATE_STEP,
                   round((max(4.0, radius) + NAV_CLEARANCE) / NAV_INFLATE_STEP) * NAV_INFLATE_STEP)
        cached = self._grids.get(step)
        if cached is None:
            cached = NavGrid(self._bounds, self._obstacles, inflate=step)
            self._grids[step] = cached
        return cached

    def spend(self) -> bool:
        """本帧还能不能重算一条路径。"""
        if self.tokens <= 0:
            return False
        self.tokens -= 1
        return True
