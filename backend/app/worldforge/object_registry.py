"""Object registry — queryable index over a world's environmental entities."""
from __future__ import annotations

import math
from typing import Optional

from .models import EnvironmentalEntity, World


class ObjectRegistry:
    """In-memory registry for one world; rebuilt on world load/analysis."""

    def __init__(self, world: World):
        self.world = world
        self.entities: list[EnvironmentalEntity] = list(world.entities)

    def by_category(self, category: str) -> list[EnvironmentalEntity]:
        return [e for e in self.entities if e.category == category.lower()]

    def by_role(self, role: str) -> list[EnvironmentalEntity]:
        return [e for e in self.entities if role in e.ecological_roles]

    def by_zone(self, zone_id: str) -> list[EnvironmentalEntity]:
        zone = next((z for z in self.world.zones if z.id == zone_id), None)
        if zone is None:
            return []
        x0, z0, x1, z1 = zone.bounds
        return [e for e in self.entities
                if x0 <= e.position[0] <= x1 and z0 <= e.position[2] <= z1]

    def nearest(self, x: float, z: float, category: Optional[str] = None,
                role: Optional[str] = None) -> Optional[EnvironmentalEntity]:
        best, best_d = None, float("inf")
        for e in self.entities:
            if category and e.category != category:
                continue
            if role and role not in e.ecological_roles:
                continue
            d = math.hypot(e.position[0] - x, e.position[2] - z)
            if d < best_d:
                best, best_d = e, d
        return best

    def nearest_resource(self, x: float, z: float,
                         resource: str) -> Optional[EnvironmentalEntity]:
        """Nearest entity that can supply a resource (food/water/shelter/nesting)."""
        role_map = {"food": "forage", "water": "freshwater_resource",
                    "shelter": "shelter", "nesting": "nesting_resource",
                    "light": "feeding"}
        return self.nearest(x, z, role=role_map.get(resource, resource))

    def counts_by_category(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for e in self.entities:
            counts[e.category] = counts.get(e.category, 0) + 1
        return counts
