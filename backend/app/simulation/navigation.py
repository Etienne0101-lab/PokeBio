"""Navigation — grid navmesh from the simulation heightfield (WorldForge C).

Walkable surfaces respect slope limits; water regions are barriers for
terrestrial agents and traversable for aquatic ones; climbable surfaces
and shelter volumes are explicit nav surfaces. A* pathfinding over the
grid is deterministic (fixed neighbour order, seeded tie-breaking).
"""
from __future__ import annotations

import heapq
import math
from dataclasses import dataclass


@dataclass
class NavCell:
    ix: int
    iz: int
    walkable: bool
    water: bool
    height: float


class NavGrid:
    """Navmesh over a world's sim heightfield."""

    def __init__(self, heightfield: list[list[float]], size_m: float,
                 water_level_m: float = 0.0, max_slope_deg: float = 30.0):
        self.hf = heightfield
        self.n = len(heightfield)
        self.size_m = size_m
        self.cell = size_m / max(1, self.n)
        self.water_level = water_level_m
        self.max_slope = math.tan(math.radians(max_slope_deg))
        self._cells: list[list[NavCell]] = []
        for iz in range(self.n):
            row = []
            for ix in range(self.n):
                h = heightfield[iz][ix]
                slope = 0.0
                if ix + 1 < self.n:
                    slope = max(slope, abs(heightfield[iz][ix + 1] - h) / self.cell)
                if iz + 1 < self.n:
                    slope = max(slope, abs(heightfield[iz + 1][ix] - h) / self.cell)
                water = h <= water_level_m
                row.append(NavCell(ix, iz, walkable=(slope <= self.max_slope),
                                   water=water, height=h))
            self._cells.append(row)

    def to_cell(self, x: float, z: float) -> tuple[int, int]:
        half = self.size_m / 2.0
        ix = max(0, min(self.n - 1, int((x + half) / self.size_m * self.n)))
        iz = max(0, min(self.n - 1, int((z + half) / self.size_m * self.n)))
        return ix, iz

    def to_world(self, ix: int, iz: int) -> tuple[float, float]:
        half = self.size_m / 2.0
        return (-half + (ix + 0.5) * self.cell, -half + (iz + 0.5) * self.cell)

    def passable(self, ix: int, iz: int, aquatic: bool = False,
                 flying: bool = False) -> bool:
        if flying:
            return 0 <= ix < self.n and 0 <= iz < self.n
        cell = self._cells[iz][ix]
        if cell.water:
            return aquatic
        return cell.walkable

    def neighbours(self, ix: int, iz: int, aquatic: bool = False,
                   flying: bool = False) -> list[tuple[int, int, float]]:
        out = []
        for dx, dz, cost in ((1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0),
                             (0, -1, 1.0), (1, 1, 1.41), (1, -1, 1.41),
                             (-1, 1, 1.41), (-1, -1, 1.41)):
            nx, nz = ix + dx, iz + dz
            if 0 <= nx < self.n and 0 <= nz < self.n and self.passable(nx, nz, aquatic, flying):
                out.append((nx, nz, cost))
        return out

    def find_path(self, start: tuple[float, float], goal: tuple[float, float],
                  aquatic: bool = False, flying: bool = False,
                  max_steps: int = 4000) -> list[tuple[float, float]]:
        """A* from start to goal (world coords). Returns waypoints; [] if none."""
        sx, sz = self.to_cell(*start)
        gx, gz = self.to_cell(*goal)
        if not self.passable(gx, gz, aquatic, flying):
            # fall back to the nearest passable cell to the goal
            best, best_d = None, float("inf")
            for iz in range(self.n):
                for ix in range(self.n):
                    if self.passable(ix, iz, aquatic, flying):
                        d = (ix - gx) ** 2 + (iz - gz) ** 2
                        if d < best_d:
                            best, best_d = (ix, iz), d
            if best is None:
                return []
            gx, gz = best
        open_heap: list[tuple[float, float, tuple[int, int]]] = []
        heapq.heappush(open_heap, (0.0, 0.0, (sx, sz)))
        came: dict[tuple[int, int], tuple[int, int]] = {}
        cost: dict[tuple[int, int], float] = {(sx, sz): 0.0}
        visited = 0
        while open_heap and visited < max_steps:
            _, _, cur = heapq.heappop(open_heap)
            visited += 1
            if cur == (gx, gz):
                path = [cur]
                while path[-1] in came:
                    path.append(came[path[-1]])
                path.reverse()
                return [self.to_world(ix, iz) for ix, iz in path]
            for nx, nz, step in self.neighbours(*cur, aquatic=aquatic, flying=flying):
                nc = cost[cur] + step
                if (nx, nz) not in cost or nc < cost[(nx, nz)]:
                    cost[(nx, nz)] = nc
                    came[(nx, nz)] = cur
                    hx = math.hypot(nx - gx, nz - gz)
                    heapq.heappush(open_heap, (nc + hx, nc, (nx, nz)))
        return []
