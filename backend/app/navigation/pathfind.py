"""A* pathfinding over a NavMesh with locomotion profiles.

Profiles mirror the UORIE locomotion families
(``app.services.model_registry``): each family maps to a primary
profile, and every profile defines which cells it may enter, how
slope/terrain affect cost, and its cruise altitude above ground.
Ground profiles are 8-connected with corner-cut prevention; fly/hover
ignore slope and obstacles; swim is confined to water (plus shore
cells so it can enter/leave); climb may use steep and obstacle cells
at high cost; burrow passes under obstacles slowly.
"""
from __future__ import annotations

import heapq
import math
from typing import Optional

from .mesh import HAS_GROUND, OBSTACLE, STEEP, VEGETATION, WALKABLE, WATER, NavMesh

# max_slope_deg: hard limit for ground movement (None = ignores slope).
# cost multipliers per terrain flag; altitude_m above ground surface.
PROFILES: dict[str, dict] = {
    "walk":   {"max_slope_deg": 35, "altitude_m": 0.0,
               "allow": ("walkable",), "slope_cost": 0.04,
               "description": "Ground walking on walkable cells."},
    "run":    {"max_slope_deg": 30, "altitude_m": 0.0,
               "allow": ("walkable",), "slope_cost": 0.07,
               "description": "Faster ground movement, slope-averse."},
    "slither": {"max_slope_deg": 40, "altitude_m": 0.0,
                "allow": ("walkable", "vegetation"), "slope_cost": 0.03,
                "description": "Serpentine ground movement."},
    "crawl":  {"max_slope_deg": 45, "altitude_m": 0.0,
               "allow": ("walkable", "vegetation"), "slope_cost": 0.05,
               "description": "Insectoid/multilimbed crawling."},
    "climb":  {"max_slope_deg": 75, "altitude_m": 0.0,
               "allow": ("walkable", "steep", "obstacle"),
               "slope_cost": 0.10,
               "description": "May traverse steep faces and obstacles "
                              "at high cost."},
    "swim":   {"max_slope_deg": None, "altitude_m": -0.3,
               "allow": ("water", "shore"), "slope_cost": 0.0,
               "description": "Confined to water cells plus adjacent "
                              "shore cells for entry/exit."},
    "fly":    {"max_slope_deg": None, "altitude_m": 12.0,
               "allow": ("any",), "slope_cost": 0.0,
               "description": "Ignores slope/obstacles; cruises above "
                              "the highest ground along the route."},
    "hover":  {"max_slope_deg": None, "altitude_m": 2.0,
               "allow": ("any",), "slope_cost": 0.0,
               "description": "Low hover/drift above ground surface."},
    "burrow": {"max_slope_deg": 60, "altitude_m": -1.0,
               "allow": ("walkable", "steep", "obstacle", "vegetation"),
               "slope_cost": 0.02, "obstacle_cost": 3.0,
               "description": "Passes under obstacles/steep ground "
                              "slowly; cannot cross water."},
}

# UORIE locomotion family -> primary navigation profile.
FAMILY_PROFILE = {
    "bipedal": "walk", "quadrupedal": "walk", "avian": "fly",
    "serpentine": "slither", "aquatic": "swim", "insectoid": "crawl",
    "multilimbed": "climb", "floating": "hover", "amorphous": "crawl",
    "plant": None,  # rooted: no traversal, honestly reported
}


def resolve_profile(name: str) -> Optional[str]:
    name = (name or "walk").strip().lower()
    if name in PROFILES:
        return name
    if name in FAMILY_PROFILE:
        return FAMILY_PROFILE[name]
    return None


def _traversable(mesh: NavMesh, ix: int, iz: int, profile: str) -> bool:
    if not mesh.in_bounds(ix, iz):
        return False
    spec = PROFILES[profile]
    if "any" in spec["allow"]:
        return True
    i = mesh.idx(ix, iz)
    mask = mesh.mask[i]
    if profile == "swim":
        if mask & WATER:
            return True
        # Shore: walkable cell adjacent to water (entry/exit).
        if mask & WALKABLE:
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                jx, jz = ix + dx, iz + dz
                if mesh.in_bounds(jx, jz) and mesh.mask[mesh.idx(jx, jz)] & WATER:
                    return True
        return False
    if mask & WATER:
        return False
    if spec["max_slope_deg"] is not None and \
            mesh.slope_deg[i] > spec["max_slope_deg"]:
        # Climb/burrow may still use flagged steep/obstacle cells.
        if not (profile in ("climb", "burrow") and mask & (STEEP | OBSTACLE)):
            return False
    if mask & WALKABLE:
        return True
    if profile in ("climb", "burrow") and mask & (STEEP | OBSTACLE) \
            and mask & HAS_GROUND:
        return True
    if profile in ("slither", "crawl", "burrow") and mask & VEGETATION \
            and mask & HAS_GROUND and not mask & OBSTACLE:
        return True
    return False


def _step_cost(mesh: NavMesh, ix: int, iz: int, profile: str,
               dist_cells: float) -> float:
    spec = PROFILES[profile]
    i = mesh.idx(ix, iz)
    mask = mesh.mask[i]
    cost = dist_cells * mesh.cell_m
    cost *= 1.0 + spec["slope_cost"] * float(mesh.slope_deg[i])
    if mask & OBSTACLE:
        cost *= spec.get("obstacle_cost", 4.0)
    elif mask & STEEP:
        cost *= 2.0
    if mask & VEGETATION and not mask & WALKABLE:
        cost *= 1.5
    return cost


_DIRS = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
         (1, 1, math.sqrt(2)), (1, -1, math.sqrt(2)),
         (-1, 1, math.sqrt(2)), (-1, -1, math.sqrt(2))]


def find_path(mesh: NavMesh, start_xz: tuple[float, float],
              goal_xz: tuple[float, float], profile: str = "walk",
              smooth: bool = True) -> dict:
    """A* from start to goal (simulation metres). Returns a result dict;
    ``found`` False carries an honest ``reason`` instead of a fake path."""
    resolved = resolve_profile(profile)
    if resolved is None:
        return {"found": False, "profile": profile,
                "reason": f"unknown locomotion profile/family: {profile}"}
    profile = resolved
    spec = PROFILES[profile]

    start = mesh.nearest_cell(
        start_xz[0], start_xz[1],
        lambda ix, iz: _traversable(mesh, ix, iz, profile))
    goal = mesh.nearest_cell(
        goal_xz[0], goal_xz[1],
        lambda ix, iz: _traversable(mesh, ix, iz, profile))
    if start is None or goal is None:
        return {"found": False, "profile": profile,
                "reason": "no traversable cell near start or goal "
                          f"for profile {profile}"}

    # A*
    open_heap: list[tuple[float, int, int]] = []
    g_score: dict[tuple[int, int], float] = {start: 0.0}
    came_from: dict[tuple[int, int], tuple[int, int]] = {}
    heapq.heappush(open_heap, (0.0, start[0], start[1]))
    visited = 0
    found = start == goal
    while open_heap and not found:
        _, cx, cz = heapq.heappop(open_heap)
        visited += 1
        if (cx, cz) == goal:
            found = True
            break
        for dx, dz, dist in _DIRS:
            nx_, nz_ = cx + dx, cz + dz
            if not _traversable(mesh, nx_, nz_, profile):
                continue
            if dx and dz and "any" not in spec["allow"]:
                # No corner cutting through blocked orthogonal cells.
                if not (_traversable(mesh, cx + dx, cz, profile)
                        and _traversable(mesh, cx, cz + dz, profile)):
                    continue
            tentative = g_score[(cx, cz)] + _step_cost(
                mesh, nx_, nz_, profile, dist)
            if tentative < g_score.get((nx_, nz_), math.inf):
                g_score[(nx_, nz_)] = tentative
                came_from[(nx_, nz_)] = (cx, cz)
                heuristic = math.hypot(goal[0] - nx_, goal[1] - nz_) \
                    * mesh.cell_m
                heapq.heappush(open_heap,
                               (tentative + heuristic, nx_, nz_))
    if not found and goal not in came_from and goal != start:
        return {"found": False, "profile": profile,
                "reason": "no route: start and goal are in disconnected "
                          f"regions for profile {profile}",
                "start_cell": list(start), "goal_cell": list(goal),
                "visited_cells": visited}

    cells = [goal]
    while cells[-1] != start:
        cells.append(came_from[cells[-1]])
    cells.reverse()
    if smooth and len(cells) > 2:
        cells = _smooth(mesh, cells, profile)

    points = []
    max_ground = -math.inf
    for ix, iz in cells:
        x, z = mesh.centre_of(ix, iz)
        ground = float(mesh.heights[mesh.idx(ix, iz)])
        max_ground = max(max_ground, ground)
        points.append([round(x, 3), round(ground, 3), round(z, 3)])
    # Cruise altitude: fly clears the highest ground on the route;
    # other profiles ride at ground + their offset.
    altitude = spec["altitude_m"]
    for p in points:
        base = max_ground if profile == "fly" else p[1]
        p[1] = round(base + altitude, 3)
    length = sum(math.dist(points[i][:1] + points[i][2:],
                           points[i + 1][:1] + points[i + 1][2:])
                 for i in range(len(points) - 1))
    return {
        "found": True,
        "profile": profile,
        "points": points,  # [x, y, z] simulation metres
        "point_count": len(points),
        "length_m": round(length, 2),
        "cost": round(g_score.get(goal, 0.0), 2),
        "start_cell": list(start), "goal_cell": list(goal),
        "start_snapped_m": [round(mesh.centre_of(*start)[0], 3),
                            round(mesh.centre_of(*start)[1], 3)],
        "goal_snapped_m": [round(mesh.centre_of(*goal)[0], 3),
                           round(mesh.centre_of(*goal)[1], 3)],
        "visited_cells": visited,
        "smoothed": bool(smooth),
    }


def _los(mesh: NavMesh, a: tuple[int, int], b: tuple[int, int],
         profile: str) -> bool:
    steps = max(abs(b[0] - a[0]), abs(b[1] - a[1])) * 2
    if steps == 0:
        return True
    for s in range(steps + 1):
        t = s / steps
        ix = int(round(a[0] + (b[0] - a[0]) * t))
        iz = int(round(a[1] + (b[1] - a[1]) * t))
        if not _traversable(mesh, ix, iz, profile):
            return False
    return True


def _smooth(mesh: NavMesh, cells: list[tuple[int, int]],
            profile: str) -> list[tuple[int, int]]:
    """Greedy string-pulling: keep farthest visible waypoint."""
    out = [cells[0]]
    i = 0
    while i < len(cells) - 1:
        j = len(cells) - 1
        while j > i + 1 and not _los(mesh, cells[i], cells[j], profile):
            j -= 1
        out.append(cells[j])
        i = j
    return out
