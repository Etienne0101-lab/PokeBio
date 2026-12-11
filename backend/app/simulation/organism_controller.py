"""Organism controller — navmesh movement + environmental responses.

An agent picks a target from its own physiology and capabilities (never
from the renderer): hunger -> food, thirst -> water, fatigue -> shelter,
photosynthesis + low light -> light zone, rain + shelter-seeking -> shelter.
It then follows an A* path on the nav grid (flying agents move directly;
aquatic agents may enter water cells). Weather and events feed in through
the world's weather dict.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any, Optional

from ..worldforge.models import World
from .environmental_interactions import CapabilitySet, derive_capabilities
from .navigation import NavGrid


@dataclass
class WorldAgent:
    id: str
    species: str
    x: float
    y: float
    z: float = 0.0
    caps: CapabilitySet = field(default_factory=CapabilitySet)
    behavior: str = "explore_territory"
    target: Optional[tuple[float, float]] = None
    target_resource: Optional[str] = None
    path: list[tuple[float, float]] = field(default_factory=list)
    path_index: int = 0
    alive: bool = True

    def position(self) -> tuple[float, float]:
        return self.x, self.z


class OrganismController:
    """Moves one agent per tick on the world's nav grid."""

    def __init__(self, world: World, rng: random.Random):
        self.world = world
        self.rng = rng
        sim = world.sim_geometry
        self.nav = NavGrid(sim.heightfield, sim.terrain_size_m,
                           water_level_m=sim.water_level_m)

    def choose_target(self, agent: WorldAgent, state: dict[str, Any]) -> None:
        """Need-driven target selection (physiology -> behaviour)."""
        world = self.world
        rain = float(world.weather.get("precipitation", 0.0))
        zones = world.sim_geometry.resource_zones

        def zone_center(resource: str) -> Optional[tuple[float, float, str]]:
            cands = [r for r in zones if r.resource == resource]
            if not cands:
                return None
            # nearest zone of that resource — crossing the whole map to eat
            # costs more energy than the meal returns (see physiology costs)
            r = min(cands, key=lambda z: (z.center[0] - agent.x) ** 2
                    + (z.center[2] - agent.z) ** 2)
            # target the nearest point of the zone, not its centre: the
            # centre of the river zone is mid-river, ~90 m from a thirsty
            # agent on the bank; the bank itself is the water
            dx, dz = agent.x - r.center[0], agent.z - r.center[2]
            d = math.hypot(dx, dz) or 1.0
            reach = max(0.0, r.radius_m * 0.7)
            tx = r.center[0] + dx / d * min(d, reach)
            tz = r.center[2] + dz / d * min(d, reach)
            return (tx, tz, resource)

        pick: Optional[tuple[float, float, str]] = None
        if rain > 0.5 and agent.caps.shelter_seeking:
            pick = zone_center("shelter")
            agent.behavior = "seek_shelter"
        elif state.get("hydration", 1.0) < 0.55:
            pick = zone_center("water")
            agent.behavior = "seek_water"
        elif state.get("hunger", 0.0) > 0.4 or state.get("energy", 1.0) < 0.65:
            # forage early: at full travel cost an agent burns its whole
            # energy budget in ~15 ticks, so waiting for hunger > 0.55
            # starves it before it ever eats
            pick = zone_center("food")
            agent.behavior = "seek_food"
        elif state.get("fatigue", 0.0) > 0.6:
            pick = zone_center("shelter")
            agent.behavior = "rest"
        elif agent.caps.photosynthesis and state.get("energy", 1.0) < 0.6:
            pick = zone_center("light")
            agent.behavior = "seek_light"
        if pick is None:
            # explore within the world's bounds, biased to own zones
            pick = (self.rng.uniform(-100, 100), self.rng.uniform(-100, 100),
                    "explore")
            agent.behavior = "explore_territory"
        agent.target = (pick[0], pick[1])
        agent.target_resource = pick[2]
        if agent.caps.flight:
            agent.path = [agent.target]
        else:
            agent.path = self.nav.find_path(
                agent.position(), agent.target,
                aquatic=agent.caps.aquatic, flying=False)
        agent.path_index = 0

    def step(self, agent: WorldAgent, state: dict[str, Any],
             speed_ms: float, dt: float = 1.0) -> float:
        """Advance the agent one tick; returns distance moved (activity)."""
        if not agent.alive:
            return 0.0
        # Urgent needs interrupt whatever the agent is doing: a path chosen
        # 30 ticks ago must not carry a starving agent past food and water.
        urgent = None
        if state.get("hydration", 1.0) < 0.55:
            urgent = "water"
        elif state.get("hunger", 0.0) > 0.4 or state.get("energy", 1.0) < 0.65:
            urgent = "food"
        elif state.get("fatigue", 0.0) > 0.6:
            urgent = "shelter"
        if urgent is not None and agent.target_resource != urgent \
                and agent.behavior != "escape_threat":
            self.choose_target(agent, state)
        if not agent.path or agent.path_index >= len(agent.path):
            self.choose_target(agent, state)
        if not agent.path:
            return 0.0
        tx, tz = agent.path[min(agent.path_index, len(agent.path) - 1)]
        dx, dz = tx - agent.x, tz - agent.z
        dist = math.hypot(dx, dz)
        step_len = speed_ms * dt
        if dist <= max(step_len, 0.5):
            agent.x, agent.z = tx, tz
            agent.path_index += 1
            moved = dist
        else:
            agent.x += dx / dist * step_len
            agent.z += dz / dist * step_len
            moved = step_len
        agent.y = self.world.sim_geometry.height_at(agent.x, agent.z)
        if agent.caps.flight:
            agent.y += 9.0
        return moved

    def at_resource(self, agent: WorldAgent, resource: str,
                    radius_m: float = 6.0) -> float:
        """Availability (0..1) of a resource at the agent's position."""
        for r in self.world.sim_geometry.resource_zones:
            if r.resource != resource:
                continue
            d = math.hypot(r.center[0] - agent.x, r.center[2] - agent.z)
            if d <= max(radius_m, r.radius_m):
                return r.amount
        return 0.0
