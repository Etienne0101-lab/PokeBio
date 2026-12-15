"""Virtual-environment compartments: microclimate, resources, roaming.

A compartment is a bounded cell of the 100x100 simulation world with
a biome, a live microclimate state (temperature / humidity / light /
water / vegetation), resource levels (food / water / shelter) that
deplete with use and regenerate toward biome equilibrium, a soft
carrying capacity, and adjacency to neighbouring compartments.
Organisms roam the adjacency graph toward compartments whose
microclimate matches their species niche (see niches.py), subject to
hysteresis so they settle rather than oscillate.

Determinism: no RNG of its own — movement jitter draws from the
model's seeded RNG, microclimate is a pure function of tick/light/
season/occupancy. Snapshot/restore is plain JSON (additive schema;
pre-environment states simply start fresh).
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from .biomes import BIOMES, Biome
from .niches import comfort_score, niche_for

ENV_SCHEMA = 1
WORLD_SIZE = 100.0

# Default compartment layout: 5 cols x 4 rows over the world.
# Rows listed north (y=75..100) to south (y=0..25): cold/high ground
# in the north, forest heartland, wetland/river, warm/dry + water
# in the south-east. Every biome in the catalogue appears at least
# once, so every species niche has a reachable home compartment.
_LAYOUT: list[list[str]] = [
    ["tundra", "rocky_highland", "cave", "volcanic", "rocky_highland"],
    ["temperate_forest", "canopy", "temperate_forest", "grassland",
     "urban_edge"],
    ["grassland", "temperate_forest", "wetland", "river", "coastal"],
    ["desert", "grassland", "pond_lake", "coastal", "deep_water"],
]


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


@dataclass
class Compartment:
    id: str
    biome_id: str
    bounds: dict[str, float]           # x_min/x_max/y_min/y_max
    adjacent: list[str] = field(default_factory=list)
    # Live microclimate / resource state (starts at biome base).
    temperature_c: float = 20.0
    humidity: float = 0.5
    light_level: float = 0.6
    water_coverage: float = 0.1
    vegetation_density: float = 0.5
    food: float = 0.6
    water: float = 0.5
    shelter: float = 0.5
    occupancy: int = 0
    species_counts: dict[str, int] = field(default_factory=dict)

    @property
    def biome(self) -> Biome:
        return BIOMES[self.biome_id]

    @property
    def center(self) -> tuple[float, float]:
        b = self.bounds
        return ((b["x_min"] + b["x_max"]) / 2.0,
                (b["y_min"] + b["y_max"]) / 2.0)

    @property
    def crowding_pressure(self) -> float:
        return self.occupancy / max(1, self.biome.capacity)

    def conditions(self) -> dict[str, Any]:
        """Microclimate dict consumed by niche comfort scoring."""
        biome = self.biome
        return {
            "biome": self.biome_id,
            "temperature_c": self.temperature_c,
            "humidity": self.humidity,
            "light_level": self.light_level,
            "water_coverage": self.water_coverage,
            "water_depth_m": biome.water_depth_m
                * (0.5 + 0.5 * self.water_coverage
                   / max(0.05, biome.water_coverage))
                if biome.water_coverage > 0 else 0.0,
            "vegetation_density": self.vegetation_density,
            "altitude_m": biome.altitude_m,
            "salinity_ppt": biome.salinity_ppt,
            "food": self.food, "water": self.water,
            "shelter": self.shelter,
        }

    def to_dict(self) -> dict[str, Any]:
        biome = self.biome
        return {
            "id": self.id, "biome": self.biome_id,
            "biome_name": biome.name, "bounds": dict(self.bounds),
            "center": {"x": self.center[0], "y": self.center[1]},
            "adjacent": list(self.adjacent),
            "capacity": biome.capacity,
            "occupancy": self.occupancy,
            "crowding_pressure": round(self.crowding_pressure, 3),
            "microclimate": {
                "temperature_c": round(self.temperature_c, 2),
                "humidity": round(self.humidity, 3),
                "light_level": round(self.light_level, 3),
                "water_coverage": round(self.water_coverage, 3),
                "water_depth_m": round(
                    self.conditions()["water_depth_m"], 2),
                "vegetation_density": round(self.vegetation_density, 3),
                "altitude_m": biome.altitude_m,
                "salinity_ppt": biome.salinity_ppt,
                "terrain": biome.terrain},
            "resources": {
                "food": round(self.food, 3),
                "water": round(self.water, 3),
                "shelter": round(self.shelter, 3)},
            "scene_spec": self.scene_spec(),
        }

    def scene_spec(self) -> dict[str, Any]:
        """Rendering contract for the per-compartment environment
        phase: everything the frontend needs to build a miniaturized
        compartment scene without re-deriving ecology."""
        biome = self.biome
        return {
            "compartment_id": self.id, "biome": self.biome_id,
            "bounds": dict(self.bounds),
            "palette": dict(biome.scene.get("palette", {})),
            "fog": dict(biome.scene.get("fog", {})),
            "props": list(biome.scene.get("props", [])),
            "canopy_density": biome.scene.get("canopy_density", 0.0),
            "particles": list(biome.scene.get("particles", [])),
            "terrain": biome.terrain,
            "water_coverage": round(self.water_coverage, 3),
            "water_depth_m": round(self.conditions()["water_depth_m"], 2),
            "vegetation_density": round(self.vegetation_density, 3),
            "light_factor": biome.light_factor,
            "temperature_c": round(self.temperature_c, 2),
            "humidity": round(self.humidity, 3),
        }


class EnvironmentSystem:
    """Compartment graph + microclimate/resource dynamics + roaming."""

    def __init__(self, layout: list[list[str]] | None = None,
                 biodiversity: bool = False):
        # Biodiversity rebalance (2026-12-15, Stephen directive):
        # demand-scaled resource regeneration + conspecific crowding.
        # Default False = legacy dynamics bit-identical.
        self.biodiversity = bool(biodiversity)
        grid = layout or _LAYOUT
        rows, cols = len(grid), len(grid[0])
        cell_w, cell_h = WORLD_SIZE / cols, WORLD_SIZE / rows
        self.compartments: dict[str, Compartment] = {}
        self._grid: list[list[str]] = []
        for r, row in enumerate(grid):
            ids = []
            # Row 0 is the northernmost band.
            y_max = WORLD_SIZE - r * cell_h
            y_min = y_max - cell_h
            for c, biome_id in enumerate(row):
                cid = f"comp_{r}_{c}"
                biome = BIOMES[biome_id]
                comp = Compartment(
                    id=cid, biome_id=biome_id,
                    bounds={"x_min": c * cell_w, "x_max": (c + 1) * cell_w,
                            "y_min": y_min, "y_max": y_max},
                    temperature_c=biome.temperature_c,
                    humidity=biome.humidity,
                    light_level=0.6 * biome.light_factor,
                    water_coverage=biome.water_coverage,
                    vegetation_density=biome.vegetation_density,
                    food=biome.food_base, water=biome.water_base,
                    shelter=biome.shelter_base)
                self.compartments[cid] = comp
                ids.append(cid)
            self._grid.append(ids)
        for r in range(rows):
            for c in range(cols):
                comp = self.compartments[self._grid[r][c]]
                for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    nr, nc = r + dr, c + dc
                    if 0 <= nr < rows and 0 <= nc < cols:
                        comp.adjacent.append(self._grid[nr][nc])
        self.tick_count = 0
        self._comfort_cache: dict[tuple, float] = {}
        self.stats = {"migrations": 0, "roam_decisions": 0,
                      "comfort_sum": 0.0, "comfort_samples": 0}

    # -- lookup ---------------------------------------------------------
    def compartment_at(self, x: float, y: float) -> Compartment:
        rows, cols = len(self._grid), len(self._grid[0])
        c = min(cols - 1, max(0, int(x / WORLD_SIZE * cols)))
        # y=100 is the northern edge (row 0).
        r = min(rows - 1, max(0, int((WORLD_SIZE - y) / WORLD_SIZE * rows)))
        return self.compartments[self._grid[r][c]]

    def get(self, compartment_id: str) -> Compartment | None:
        return self.compartments.get(compartment_id)

    # -- comfort --------------------------------------------------------
    def comfort_for(self, species: str, comp: Compartment) -> float:
        # Exact-key cache (budget audit): comfort is pure given the
        # compartment's live conditions + crowding, and is queried
        # per agent per tick plus ~17 roam scores per agent. Keying
        # on the rounded live conditions keeps results identical.
        key = (species, comp.id, comp.occupancy,
               round(comp.temperature_c, 3), round(comp.humidity, 4),
               round(comp.light_level, 4),
               round(comp.water_coverage, 4),
               round(comp.vegetation_density, 4),
               round(comp.food, 4), round(comp.water, 4),
               round(comp.shelter, 4),
               comp.species_counts.get(species, 0)
               if self.biodiversity else 0)
        cached = self._comfort_cache.get(key)
        if cached is not None:
            return cached
        niche = niche_for(species)
        if niche is None:
            return 0.5
        comfort = comfort_score(niche, comp.conditions())["comfort"]
        if self.biodiversity:
            # Niche differentiation: sharpen comfort around the
            # midpoint so a genuinely matched niche is clearly
            # better than a merely tolerable one (generalists no
            # longer win everywhere), and conspecific crowding —
            # not total occupancy — is the strong density cost:
            # a compartment packed with your own species erodes
            # comfort far more than a mixed community does.
            comfort = _clamp(0.5 + (comfort - 0.5) * 1.5)
            conspecific = comp.species_counts.get(species, 0)
            share = conspecific / max(1, comp.occupancy)
            conspecific_pressure = conspecific / max(1, comp.biome.capacity)
            if conspecific_pressure > 0.7:
                comfort *= 1.0 - 0.45 * min(
                    1.0, (conspecific_pressure - 0.7) / 1.3) * (0.4 + 0.6 * share)
            pressure = comp.crowding_pressure
            if pressure > 0.7:
                comfort *= 1.0 - 0.10 * min(1.0, (pressure - 0.7) / 1.3)
            result = round(_clamp(comfort), 4)
            if len(self._comfort_cache) > 8192:
                self._comfort_cache.clear()
            self._comfort_cache[key] = result
            return result
        # Crowding: soft capacity — pressure above 0.7 erodes comfort
        # by up to 25% at double capacity. Never lethal by itself.
        pressure = comp.crowding_pressure
        if pressure > 0.7:
            comfort *= 1.0 - 0.25 * min(1.0, (pressure - 0.7) / 1.3)
        result = round(_clamp(comfort), 4)
        if len(self._comfort_cache) > 8192:
            self._comfort_cache.clear()
        self._comfort_cache[key] = result
        return result

    # -- per-tick dynamics ----------------------------------------------
    def tick(self, agents: list[Any], ambient_light: float,
             season_phase: float = 0.0) -> None:
        """Advance microclimate + resources one tick.

        ambient_light: 0..1 day/night light (fluid cycle or legacy).
        season_phase: 0..1 through the year; temperature/vegetation
        modulate sinusoidally. Occupancy is recomputed from agent
        positions so crowding reflects reality.
        """
        self.tick_count += 1
        for comp in self.compartments.values():
            comp.occupancy = 0
            comp.species_counts = {}
        for agent in agents:
            if getattr(agent, "alive", True):
                comp = self.compartment_at(agent.x, agent.y)
                comp.occupancy += 1
                comp.species_counts[agent.species] = \
                    comp.species_counts.get(agent.species, 0) + 1
        # Comfort sampler: per-tick aggregate so summary mean_comfort
        # populates even when summary() is called without agents
        # (e.g. the /environments router over persisted state).
        # comfort_for is pure (no RNG) — sampling cannot perturb
        # simulation dynamics or determinism.
        for agent in agents:
            if getattr(agent, "alive", True):
                comp = self.compartment_at(agent.x, agent.y)
                self.stats["comfort_sum"] += self.comfort_for(
                    agent.species, comp)
                self.stats["comfort_samples"] += 1
        season = math.sin(2.0 * math.pi * season_phase)
        for comp in self.compartments.values():
            biome = comp.biome
            # Temperature: biome base + diurnal swing with light +
            # seasonal swing. Cave/volcanic amplitudes are small /
            # geothermal-dominated by catalogue design.
            comp.temperature_c = (
                biome.temperature_c
                + biome.diurnal_temp_amplitude_c
                * (ambient_light - 0.45) * 1.6
                + biome.seasonal_temp_amplitude_c * season)
            comp.light_level = _clamp(ambient_light * biome.light_factor)
            # Humidity drifts inverse to temperature anomaly, bounded
            # near biome base.
            comp.humidity = _clamp(
                biome.humidity
                - 0.012 * (comp.temperature_c - biome.temperature_c)
                + 0.04 * season * biome.humidity)
            # Water coverage breathes with season/humidity around base.
            comp.water_coverage = _clamp(
                biome.water_coverage
                * (1.0 + 0.18 * season + 0.1 * (comp.humidity
                                                - biome.humidity)))
            # Resources regenerate toward equilibrium; crowding and
            # winter slow food/vegetation recovery. Floors keep a
            # compartment from becoming a death trap: organisms can
            # always leave, and always find *something*.
            crowd = min(1.0, comp.crowding_pressure)
            if self.biodiversity:
                # Resource abundance (labelled parameters): stock is
                # a per-capita availability index, so regeneration
                # scales with occupancy demand and equilibrium is
                # raised — a compartment holding 50 organisms
                # regenerates ~9x faster than an empty one instead
                # of pinning at the floor while everyone starves.
                # Floors raised so recovery is always achievable.
                demand = 1.0 + comp.occupancy / 6.0
                food_eq = min(1.0, biome.food_base + 0.30) \
                    * (0.85 + 0.15 * (season * 0.5 + 0.5))
                comp.food += (food_eq - comp.food) * min(
                    0.30, biome.food_regen_rate * demand)
                comp.food = _clamp(comp.food, 0.35, 1.0)
                water_eq = min(1.0, biome.water_base + 0.30)
                comp.water += (water_eq - comp.water) * min(
                    0.35, biome.water_regen_rate * demand)
                comp.water = _clamp(comp.water, 0.30, 1.0)
            else:
                food_eq = biome.food_base * (0.75 + 0.25 * (season * 0.5 + 0.5))
                comp.food += (food_eq - comp.food) * biome.food_regen_rate \
                    * (1.0 - 0.5 * crowd)
                comp.food = _clamp(comp.food, 0.12, 1.0)
                comp.water += (biome.water_base - comp.water) \
                    * biome.water_regen_rate
                comp.water = _clamp(comp.water, 0.1, 1.0)
            veg_eq = biome.vegetation_density \
                * (0.8 + 0.2 * (season * 0.5 + 0.5))
            comp.vegetation_density += (
                veg_eq - comp.vegetation_density) \
                * biome.vegetation_regen_rate * (1.0 - 0.4 * crowd)
            comp.vegetation_density = _clamp(comp.vegetation_density)
            comp.shelter += (biome.shelter_base - comp.shelter) * 0.01
            comp.shelter = _clamp(comp.shelter, 0.05, 1.0)

    def consume(self, comp: Compartment, food: float = 0.0,
                water: float = 0.0) -> None:
        """Resource draw from feeding/drinking (bounded, floored)."""
        if food > 0:
            draw = 0.006 * food
            if self.biodiversity:
                # Per-capita index: one meal draws less of the
                # shared stock when the compartment is populous
                # (demand-scaled regen above does the heavy lifting).
                draw /= 1.0 + comp.occupancy / 25.0
            comp.food = _clamp(comp.food - draw,
                               0.35 if self.biodiversity else 0.12, 1.0)
            # Grazing/browsing pressure on vegetation, very light.
            comp.vegetation_density = _clamp(
                comp.vegetation_density - 0.001 * food)
        if water > 0:
            draw = 0.004 * water
            if self.biodiversity:
                draw /= 1.0 + comp.occupancy / 25.0
            comp.water = _clamp(comp.water - draw,
                                0.30 if self.biodiversity else 0.1, 1.0)

    # -- roaming ----------------------------------------------------------
    def _reachable(self, start_id: str,
                   max_hops: int = 4) -> dict[str, tuple[int, str]]:
        """BFS: compartment id -> (hops, next_hop_id from start)."""
        seen: dict[str, tuple[int, str]] = {start_id: (0, start_id)}
        queue = deque([start_id])
        while queue:
            current = queue.popleft()
            hops, first_hop = seen[current]
            if hops >= max_hops:
                continue
            for nxt in self.compartments[current].adjacent:
                if nxt not in seen:
                    seen[nxt] = (hops + 1,
                                 nxt if current == start_id else first_hop)
                    queue.append(nxt)
        return seen

    def choose_roam_target(self, agent: Any) -> Compartment | None:
        """Preference-driven compartment selection.

        Scores reachable compartments (<=4 hops) by niche comfort,
        need-weighted resources (food when hungry, water when
        thirsty, shelter when fatigued), minus travel cost. Returns
        the next-hop compartment only when the best destination beats
        staying by a hysteresis margin — organisms settle in good
        habitat instead of oscillating. None = stay.
        """
        current = self.compartment_at(agent.x, agent.y)
        state = getattr(agent, "state", None)
        hunger = getattr(state, "hunger", 0.3)
        hydration = getattr(state, "hydration", 0.8)
        fatigue = getattr(state, "fatigue", 0.1)

        def score(comp: Compartment, hops: int) -> float:
            value = self.comfort_for(agent.species, comp)
            if hunger > 0.5:
                value += 0.18 * comp.food * (hunger - 0.5) * 2
            if hydration < 0.6:
                value += 0.18 * comp.water * (0.6 - hydration) / 0.6
            if fatigue > 0.6:
                value += 0.10 * comp.shelter
            return value - 0.04 * hops

        current_score = score(current, 0)
        best_id, best_score, best_hop = current.id, current_score, current.id
        for cid, (hops, next_hop) in self._reachable(current.id).items():
            if cid == current.id:
                continue
            value = score(self.compartments[cid], hops)
            if value > best_score:
                best_id, best_score, best_hop = cid, value, next_hop
        # Curiosity lowers the settling threshold slightly.
        hysteresis = 0.06
        personality = getattr(agent, "personality", None)
        if personality is not None:
            curiosity = personality.traits.get("curiosity", 0.5)
            hysteresis = 0.08 - 0.04 * curiosity
        self.stats["roam_decisions"] += 1
        if best_id != current.id and best_score > current_score + hysteresis:
            return self.compartments[best_hop]
        return None

    def roam_step(self, agent: Any, activity: float, rng: Any) -> bool:
        """Move one tick toward the chosen compartment (same speed
        budget as the legacy random walk; only direction is
        purposeful). Returns True when directed movement happened."""
        target = self.choose_roam_target(agent)
        if target is None:
            return False
        before = self.compartment_at(agent.x, agent.y).id
        tx, ty = target.center
        # Aim inside the compartment, not just its centre line.
        tx += rng.uniform(-4.0, 4.0)
        ty += rng.uniform(-4.0, 4.0)
        speed = agent.params.max_speed_ms * activity * 0.5
        dx, dy = tx - agent.x, ty - agent.y
        norm = max(1e-6, abs(dx) + abs(dy))
        agent.x = max(0.0, min(WORLD_SIZE, agent.x + speed * dx / norm))
        agent.y = max(0.0, min(WORLD_SIZE, agent.y + speed * dy / norm))
        after = self.compartment_at(agent.x, agent.y).id
        if after != before:
            self.stats["migrations"] += 1
        return True

    # -- summary / persistence -------------------------------------------
    def summary(self, agents: list[Any] | None = None) -> dict[str, Any]:
        occupancy: dict[str, int] = {}
        comforts: list[float] = []
        if agents:
            for agent in agents:
                if not getattr(agent, "alive", True):
                    continue
                comp = self.compartment_at(agent.x, agent.y)
                occupancy[comp.id] = occupancy.get(comp.id, 0) + 1
                comforts.append(self.comfort_for(agent.species, comp))
        samples = int(self.stats.get("comfort_samples") or 0)
        if comforts:
            mean_comfort = round(sum(comforts) / len(comforts), 4)
        elif samples > 0:
            # No live agents supplied (persisted-state view): fall
            # back to the per-tick sampler aggregate.
            mean_comfort = round(
                float(self.stats.get("comfort_sum") or 0.0) / samples, 4)
        else:
            mean_comfort = None
        return {
            "schema": ENV_SCHEMA, "tick": self.tick_count,
            "compartments": len(self.compartments),
            "biomes_present": sorted({c.biome_id
                                      for c in self.compartments.values()}),
            "occupancy": occupancy,
            "mean_comfort": mean_comfort,
            "comfort_samples": samples,
            "stats": dict(self.stats),
        }

    def serialize(self) -> dict[str, Any]:
        return {
            "schema": ENV_SCHEMA, "tick": self.tick_count,
            "stats": dict(self.stats),
            "compartments": [
                {"id": c.id, "biome": c.biome_id,
                 "temperature_c": round(c.temperature_c, 3),
                 "humidity": round(c.humidity, 4),
                 "light_level": round(c.light_level, 4),
                 "water_coverage": round(c.water_coverage, 4),
                 "vegetation_density": round(c.vegetation_density, 4),
                 "food": round(c.food, 4), "water": round(c.water, 4),
                 "shelter": round(c.shelter, 4),
                 "occupancy": c.occupancy}
                for c in self.compartments.values()],
        }

    def restore(self, data: dict[str, Any] | None) -> dict[str, Any]:
        """Apply a serialized snapshot. Missing/old data = fresh
        biome-base state (backward compatible, never fatal)."""
        if not isinstance(data, dict) or not data.get("compartments"):
            return {"restored": False, "reason": "no environment state"}
        restored = 0
        for row in data["compartments"]:
            if not isinstance(row, dict):
                continue
            comp = self.compartments.get(str(row.get("id")))
            if comp is None:
                continue
            for field_name in ("temperature_c", "humidity", "light_level",
                               "water_coverage", "vegetation_density",
                               "food", "water", "shelter"):
                if row.get(field_name) is not None:
                    try:
                        setattr(comp, field_name, float(row[field_name]))
                    except (TypeError, ValueError):
                        pass
            restored += 1
        self.tick_count = int(data.get("tick") or 0)
        if isinstance(data.get("stats"), dict):
            for key, value in data["stats"].items():
                if key in self.stats and isinstance(value, (int, float)):
                    self.stats[key] = value
        return {"restored": restored > 0, "compartments": restored}


def default_environment() -> EnvironmentSystem:
    return EnvironmentSystem()
