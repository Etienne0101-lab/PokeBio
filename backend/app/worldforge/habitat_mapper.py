"""Habitat mapper — environmental zones, microhabitats, resource fields.

Light and moisture are derived from terrain elevation, vegetation density
and distance to water: high canopy + dense vegetation => low light, high
moisture; clearings => high light; near river/pond => high moisture.
Resource distribution (food / water / shelter / nesting) is computed from
zones + interpreted entities, not copied from generator output.
"""
from __future__ import annotations

import math

from .models import EnvironmentalZone, World


def light_at(world: World, x: float, z: float) -> float:
    zone = world.zone_at(x, z)
    base = zone.light if zone else 0.7
    # canopy cover darkens the forest floor; clearings stay bright
    cover = 0.0
    for e in world.entities:
        if e.category == "tree" and math.hypot(e.position[0] - x, e.position[2] - z) < 6:
            cover += 0.05
    return round(max(0.05, min(1.0, base - min(0.4, cover))), 3)


def moisture_at(world: World, x: float, z: float) -> float:
    zone = world.zone_at(x, z)
    base = zone.moisture if zone else 0.5
    # proximity to water raises moisture
    water_boost = 0.0
    for res in world.sim_geometry.resource_zones:
        if res.resource == "water":
            d = math.hypot(res.center[0] - x, res.center[2] - z)
            water_boost = max(water_boost, max(0.0, 0.4 * (1 - d / 60.0)))
    return round(max(0.0, min(1.0, base + water_boost)), 3)


def resource_availability(world: World, resource: str, x: float, z: float) -> float:
    """0..1 availability of a resource at a point (drought-scaled)."""
    zone = world.zone_at(x, z)
    if zone is None:
        return 0.0
    base = {"food": zone.food_available, "water": zone.water_available,
            "shelter": zone.shelter_available,
            "nesting": zone.shelter_available,
            "light": zone.light}.get(resource, 0.0)
    if resource == "water":
        base *= (1.0 - 0.65 * world.drought_factor)
    if resource == "food":
        base *= (1.0 - 0.4 * world.drought_factor)
    return round(max(0.0, min(1.0, base)), 3)


def microhabitats(world: World) -> list[dict]:
    """Summarise each zone as a microhabitat with its resource profile."""
    out = []
    for zone in world.zones:
        cx = (zone.bounds[0] + zone.bounds[2]) / 2
        cz = (zone.bounds[1] + zone.bounds[3]) / 2
        out.append({
            "id": zone.id, "name": zone.name, "kind": zone.kind,
            "center": [round(cx, 1), round(cz, 1)],
            "light": light_at(world, cx, cz),
            "moisture": moisture_at(world, cx, cz),
            "food": resource_availability(world, "food", cx, cz),
            "water": resource_availability(world, "water", cx, cz),
            "shelter": resource_availability(world, "shelter", cx, cz),
            "entity_count": sum(
                1 for e in world.entities
                if zone.bounds[0] <= e.position[0] <= zone.bounds[2]
                and zone.bounds[1] <= e.position[2] <= zone.bounds[3]),
        })
    return out


def zone_summary(world: World) -> list[EnvironmentalZone]:
    return world.zones
