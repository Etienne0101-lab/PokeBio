"""Live ecosystem synchronisation (WorldForge component E).

The SIMULATION is authoritative. ``run_world_simulation`` advances
physiology, navigation and interactions on the world's simulation
geometry and returns a render-state DTO (positions, physiology,
behaviour, events) plus metrics. The Three.js renderer displays that
state; it never decides behaviour. Deterministic: same seed + config =>
identical render state (SHA-256 of the canonical final state).
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from typing import Any

from ..models import Habitat
from ..services.organism_store import STORE
from ..services.physiology_engine import step_physiology
from ..worldforge.habitat_mapper import resource_availability
from ..worldforge.living_forest import LIVING_FOREST_CAPABILITIES, LIVING_FOREST_POPULATION
from ..worldforge.models import World
from .ecosystem import COMPETITION, PREDATOR_PREY
from .environmental_interactions import derive_capabilities, preferred_resources
from .organism_controller import OrganismController, WorldAgent
# Autopoiesis (v1.1, opt-in): lifecycle guards + genome live in the
# autopoiesis package; this module only imports the guard functions
# (no cycle: autopoiesis does not import world_sync).
from ..autopoiesis import lifecycle as _alc
from ..autopoiesis.models import (
    MAX_MUTATIONS_PER_ORGANISM, MAX_POPULATION_MULTIPLIER, LifecycleState,
    Phase, PolicyGenome,
)
from ..autopoiesis.mutation_engine import propose_mutation
from ..autopoiesis.selection import evaluate_mutation

LIVING_FOREST_DEFAULT_POPULATION = {
    s: c["count"] for s, c in LIVING_FOREST_POPULATION.items()}


def _habitat_for(world: World, drought: float) -> Habitat:
    return Habitat(
        id=world.id, name=world.name, biome=world.biome,
        temperature_c=float(world.weather.get("temperature_c", 18.0)),
        humidity=0.6, precipitation=float(world.weather.get("precipitation", 0.2)),
        wind_ms=float(world.weather.get("wind_ms", 2.0)),
        light_level=float(world.weather.get("light", 0.7)),
        water_available=max(0.0, 0.6 * (1.0 - 0.65 * drought)),
        food_available=max(0.0, 0.6 * (1.0 - 0.4 * drought)),
        shelter_available=0.6, vegetation_density=0.7)


def run_world_simulation(world: World, population: dict[str, int],
                         steps: int = 100, seed: int = 42,
                         drought: float = 0.0, autopoiesis: bool = False) -> dict[str, Any]:
    """Deterministic nav-aware world simulation. Returns metrics + render state.

    autopoiesis=True (v1.1, opt-in) attaches the lifecycle to every agent:
    phases emerge from physiology guards, dormant agents rest in place,
    mutations are evaluated at lifecycle boundaries, reproduction spawns
    inheriting juveniles, and deaths recycle biomass into a nutrient pool
    that boosts food intake. Default False: WorldForge v1.0 behavior is
    unchanged (the published drought numbers still reproduce exactly).
    """
    rng = random.Random(seed)
    habitat = _habitat_for(world, drought)
    controller = OrganismController(world, rng)
    agents: list[dict[str, Any]] = []
    n = 0
    for species, count in population.items():
        profile = STORE.get(species)
        if profile is None:
            continue
        caps = derive_capabilities(
            profile, overrides=LIVING_FOREST_CAPABILITIES.get(species))
        pref_zones = LIVING_FOREST_POPULATION.get(species, {}).get("zones", [])
        for _ in range(count):
            n += 1
            # spawn near a resource the organism actually uses (food / water /
            # light): organisms live by resources, and crossing the whole
            # 240 m map to eat costs more energy than the meal returns
            x = z = None
            want = [r for r in preferred_resources(caps)]
            for res_name in want:
                cands = [r for r in world.sim_geometry.resource_zones
                         if r.resource == res_name]
                if not cands:
                    continue
                rz = rng.choice(cands)
                for _try in range(6):
                    ang = rng.uniform(0, 6.283)
                    rr = rng.uniform(0, max(5.0, rz.radius_m * 0.6))
                    cx, cz = rz.center[0] + rr * math.cos(ang), rz.center[2] + rr * math.sin(ang)
                    if controller.nav.passable(*controller.nav.to_cell(cx, cz),
                                               aquatic=caps.aquatic, flying=caps.flight):
                        x, z = cx, cz
                        break
                if x is not None:
                    break
            if x is None:
                for _try in range(8):
                    cand = next((zn for zn in world.zones if zn.kind in pref_zones), None)
                    if cand is None:
                        break
                    x = rng.uniform(cand.bounds[0] + 5, cand.bounds[2] - 5)
                    z = rng.uniform(cand.bounds[1] + 5, cand.bounds[3] - 5)
                    if controller.nav.passable(*controller.nav.to_cell(x, z),
                                               aquatic=caps.aquatic, flying=caps.flight):
                        break
            if x is None:
                x, z = rng.uniform(-100, 100), rng.uniform(-100, 100)
            agents.append({
                "agent": WorldAgent(id=f"{species}_{n:03d}", species=species,
                                    x=x, y=0.0, z=z, caps=caps),
                "profile": profile, "caps": caps,
                "state": profile.physiology.model_copy(deep=True),
                "params": profile.physiology_params.model_copy(deep=True),
                # Autopoiesis state (inert unless autopoiesis=True).
                "lc": LifecycleState(organism_id=f"{species}_{n:03d}", species=species)
                      if autopoiesis else None,
                "genome": PolicyGenome() if autopoiesis else None,
                "budget": MAX_MUTATIONS_PER_ORGANISM,
                "recycled": False,
            })

    events: list[dict[str, Any]] = []
    competition_events = 0
    predation_events = 0
    satiated_until: dict[str, int] = {}  # predator id -> step until it hunts again
    metrics_history: list[dict[str, Any]] = []
    # Autopoiesis bookkeeping (inert when disabled).
    apo_events: list[dict[str, Any]] = []
    apo_stats = {"phase_transitions": 0, "mutations_proposed": 0,
                 "mutations_adopted": 0, "mutations_rejected": 0,
                 "offspring": 0, "dormancy_ticks": 0, "recycled_biomass_kg": 0.0}
    nutrient_pool = 0.0
    initial_population = len(agents)
    newborns: list[dict[str, Any]] = []
    for step in range(1, steps + 1):
        for item in agents:
            agent, state = item["agent"], item["state"]
            if not agent.alive:
                continue
            # --- autopoiesis: lifecycle phase from physiology guards ----
            dormant = False
            if autopoiesis and item["lc"] is not None:
                item["lc"].age_ticks += 1
                transition = _alc.evaluate_transition(
                    item["lc"], state, step, item["budget"])
                if transition is not None:
                    phase, reason = transition
                    item["lc"].record(phase, step, reason)
                    apo_stats["phase_transitions"] += 1
                    apo_events.append({"step": step, "type": "phase_transition",
                                       "agent": agent.id, "species": agent.species,
                                       "phase": phase, "reason": reason})
                    if phase == Phase.MUTATE.value and item["budget"] > 0:
                        patch, source = propose_mutation(
                            item["genome"], state, rng, source="rule_based")
                        verdict = evaluate_mutation(
                            item["profile"], item["genome"], patch,
                            steps=60, seed=seed + step)
                        item["budget"] -= 1
                        apo_stats["mutations_proposed"] += 1
                        if verdict["adopted"]:
                            item["genome"] = patch.apply_to(item["genome"])
                            item["lc"].mutations_adopted += 1
                            apo_stats["mutations_adopted"] += 1
                            status = "adopted"
                        else:
                            item["lc"].mutations_rejected += 1
                            apo_stats["mutations_rejected"] += 1
                            status = "rejected"
                        apo_events.append({"step": step, "type": "mutation_evaluated",
                                           "agent": agent.id, "species": agent.species,
                                           "status": status,
                                           "patch": patch.model_dump(),
                                           "fitness_delta": verdict["fitness_delta"],
                                           "reason": verdict["reason"]})
                    elif phase == Phase.REPRODUCE.value:
                        alive_now = sum(1 for a in agents if a["agent"].alive)
                        if alive_now < int(initial_population * MAX_POPULATION_MULTIPLIER):
                            from ..autopoiesis.lineage import spawn_offspring_genome
                            child_genome, _ = spawn_offspring_genome(item["genome"], rng)
                            n += 1
                            child_id = f"{agent.species}_{n:03d}"
                            newborns.append({
                                "agent": WorldAgent(id=child_id, species=agent.species,
                                                    x=agent.x, y=0.0, z=agent.z,
                                                    caps=item["caps"]),
                                "profile": item["profile"], "caps": item["caps"],
                                "state": item["profile"].physiology.model_copy(deep=True),
                                "params": item["profile"].physiology_params.model_copy(deep=True),
                                "lc": LifecycleState(organism_id=child_id, species=agent.species),
                                "genome": child_genome,
                                "budget": MAX_MUTATIONS_PER_ORGANISM,
                                "recycled": False})
                            item["lc"].last_repro_step = step
                            item["lc"].offspring += 1
                            apo_stats["offspring"] += 1
                            state.reproductive_drive = 0.2
                            apo_events.append({"step": step, "type": "reproduction",
                                               "agent": agent.id, "species": agent.species,
                                               "offspring": child_id})
                if item["lc"].phase == Phase.DORMANCY.value:
                    dormant = True
                    item["lc"].dormancy_ticks += 1
                    apo_stats["dormancy_ticks"] += 1
                    agent.behavior = "rest"
            # flee: a nearby predator overrides the need-driven target
            threat = None
            for other in agents:
                o = other["agent"]
                if o is agent or not o.alive:
                    continue
                if agent.species in PREDATOR_PREY.get(o.species, set()) \
                        and step > satiated_until.get(o.id, 0):
                    if math.hypot(o.x - agent.x, o.z - agent.z) < 12:
                        threat = o
                        break
            if threat is not None:
                agent.behavior = "escape_threat"
                shelter = next((r for r in world.sim_geometry.resource_zones
                                if r.resource == "shelter"), None)
                if shelter is not None:
                    agent.target = (shelter.center[0], shelter.center[2])
                    agent.target_resource = "shelter"
                    agent.path = controller.nav.find_path(
                        agent.position(), agent.target,
                        aquatic=agent.caps.aquatic, flying=agent.caps.flight)
                    agent.path_index = 0
            # move on the navmesh toward the need-driven target
            # (exploration is a slow amble, not a sprint — full-speed
            # wandering burns the energy budget before any foraging).
            # A dormant organism does not move: it rests in place.
            if dormant:
                moved = 0.0
            else:
                speed = item["params"].max_speed_ms
                if agent.behavior == "explore_territory":
                    speed *= 0.4
                moved = controller.step(agent, state.model_dump(),
                                        speed_ms=speed, dt=1.0)
            # intake depends on actually reaching a resource (drought-scaled)
            # Recycled biomass boosts food intake (autopoiesis only).
            food_boost = 1.0 + min(0.3, nutrient_pool * 0.02) if autopoiesis else 1.0
            intake, water_in = 0.0, 0.0
            for res in preferred_resources(agent.caps):
                avail = controller.at_resource(agent, res)
                if avail > 0:
                    if res == "water":
                        water_in = 0.06 * avail * (1.0 - 0.65 * drought)
                    elif res in ("food", "light"):
                        intake = 0.12 * avail * (1.0 - 0.4 * drought) * food_boost
            item["state"] = step_physiology(
                state, item["params"], habitat,
                intake=intake, water_intake=water_in,
                # exertion normalised by the species' own speed: a fast
                # flyer covering 25 m/tick is not working 5x harder than a
                # slow walker covering 5 m/tick
                activity=0.0 if dormant else min(1.0, moved / (2.0 * max(1.0, item["params"].max_speed_ms))),
                specialized_use=0.2 if (state.electrical_reserve or 0) > 0.8 else 0.0,
                resting=dormant or agent.behavior == "rest")
            if item["state"].energy <= 0.0:
                agent.alive = False
                events.append({"step": step, "type": "death", "agent": agent.id,
                               "species": agent.species})
                if autopoiesis and not item["recycled"] and item["lc"] is not None:
                    item["recycled"] = True
                    biomass = _alc.recycled_biomass_kg(
                        item["profile"].canonical_data.weight_kg, state.energy)
                    nutrient_pool += biomass
                    item["lc"].recycled_biomass_kg = biomass
                    item["lc"].record(Phase.RECYCLE.value, step,
                                      f"recycled {biomass} kg biomass to nutrient pool")
                    apo_stats["recycled_biomass_kg"] = round(
                        apo_stats["recycled_biomass_kg"] + biomass, 3)
                    apo_events.append({"step": step, "type": "recycle",
                                       "agent": agent.id, "species": agent.species,
                                       "biomass_kg": biomass,
                                       "nutrient_pool_kg": round(nutrient_pool, 3)})
        # newborns join the population after this tick's agent loop
        if newborns:
            agents.extend(newborns)
            newborns = []
        # competition: two competing species sharing a scarce resource zone
        # (food / water) — competition rises as drought shrinks the resource,
        # even if fewer agents are alive to encounter each other.
        alive = [a for a in agents if a["agent"].alive]
        for zone_res in world.sim_geometry.resource_zones:
            if zone_res.resource not in ("food", "water"):
                continue
            in_zone = [a for a in alive
                       if math.hypot(a["agent"].x - zone_res.center[0],
                                     a["agent"].z - zone_res.center[2])
                       <= zone_res.radius_m]
            scarcity = 1.0 - zone_res.amount * (1.0 - 0.65 * drought
                                                if zone_res.resource == "water"
                                                else 1.0 - 0.4 * drought)
            for i, a in enumerate(in_zone):
                for b in in_zone[i + 1:]:
                    sa, sb = a["agent"].species, b["agent"].species
                    # sharing a finite resource zone with a competitor is a
                    # competition event; stress scales with scarcity, so
                    # drought (which shrinks the resource and crowds the
                    # survivors onto what is left) raises competition
                    if sb in COMPETITION.get(sa, set()):
                        competition_events += 1
                        bump = 0.02 + 0.05 * scarcity
                        a["state"].stress = min(1.0, a["state"].stress + bump)
                        b["state"].stress = min(1.0, b["state"].stress + bump)
                        if competition_events % 10 == 1:
                            events.append({"step": step, "type": "competition",
                                           "agents": [a["agent"].id, b["agent"].id],
                                           "resource": zone_res.resource})
        # predation (distance-based)
        for i, a in enumerate(alive):
            for b in alive[i + 1:]:
                d = math.hypot(a["agent"].x - b["agent"].x,
                               a["agent"].z - b["agent"].z)
                if d > 6:
                    continue
                sa, sb = a["agent"].species, b["agent"].species
                if sb in PREDATOR_PREY.get(sa, set()) \
                        and step > satiated_until.get(a["agent"].id, 0):
                    predation_events += 1
                    # satiation: a fed predator stops hunting for 15 ticks
                    satiated_until[a["agent"].id] = step + 15
                    b["state"].injury = min(1.0, b["state"].injury + 0.1)
                    b["state"].energy = max(0.0, b["state"].energy - 0.08)
                    a["state"].energy = min(1.0, a["state"].energy + 0.1)
                    events.append({"step": step, "type": "predation",
                                   "predator": a["agent"].id, "prey": b["agent"].id})
        metrics_history.append(_metrics(agents, world, competition_events,
                                        predation_events, step))
    final = metrics_history[-1] if metrics_history else _metrics(
        agents, world, competition_events, predation_events, steps)
    render_state = build_render_state(world, agents, steps)
    out: dict[str, Any] = {"world_id": world.id, "steps_run": steps, "seed": seed,
            "drought": drought, "metrics": final,
            "metrics_history": metrics_history, "events": events,
            "final_states": render_state["agents"],
            "render_state": render_state, "deterministic": True}
    if autopoiesis:
        out["autopoiesis"] = {
            "stats": apo_stats, "events": apo_events,
            "nutrient_pool_kg": round(nutrient_pool, 3),
            "final_phases": {a["agent"].id: a["lc"].phase
                             for a in agents if a.get("lc") is not None},
        }
    return out


def _metrics(agents, world, competition_events, predation_events, step):
    alive = [a for a in agents if a["agent"].alive]
    def avg(key):
        return round(sum(a["state"].model_dump()[key] for a in alive) / len(alive), 3) if alive else 0.0
    by_species: dict[str, int] = {}
    for a in alive:
        by_species[a["agent"].species] = by_species.get(a["agent"].species, 0) + 1
    def occupancy(kind: str) -> float:
        if not alive:
            return 0.0
        hits = 0
        for a in alive:
            zone = world.zone_at(a["agent"].x, a["agent"].z)
            if zone and zone.kind == kind:
                hits += 1
        return round(hits / len(alive), 3)
    return {"step": step, "population": len(agents), "alive": len(alive),
            "by_species": by_species, "avg_energy": avg("energy"),
            "avg_hydration": avg("hydration"), "avg_hunger": avg("hunger"),
            "avg_stress": avg("stress"), "avg_fatigue": avg("fatigue"),
            "competition_events": competition_events,
            "predation_events": predation_events,
            "water_zone_occupancy": occupancy("riverine") + occupancy("pond"),
            "shelter_zone_occupancy": occupancy("burrow_field"),
            "zone_occupancy": {z.kind: occupancy(z.kind) for z in world.zones}}


def build_render_state(world: World, agents: list[dict[str, Any]],
                       step: int) -> dict[str, Any]:
    """Sim-authoritative render DTO. The renderer displays it verbatim."""
    agent_states = []
    for item in agents:
        agent, state = item["agent"], item["state"]
        agent_states.append({
            "id": agent.id, "species": agent.species,
            "position": [round(agent.x, 2), round(agent.y, 2), round(agent.z, 2)],
            "behavior": agent.behavior, "alive": agent.alive,
            "energy": round(state.energy, 3), "hydration": round(state.hydration, 3),
            "hunger": round(state.hunger, 3), "stress": round(state.stress, 3),
            "capabilities": item["caps"].as_list(),
            # Autopoiesis phase surfaces in-world when enabled (dormant
            # organisms render in shelter, juveniles render as offspring).
            "lifecycle_phase": item["lc"].phase if item.get("lc") is not None else None,
        })
    canonical = json.dumps(agent_states, sort_keys=True)
    return {"world_id": world.id, "step": step,
            "agents": agent_states,
            "weather": world.weather,
            "drought_factor": world.drought_factor,
            "state_hash": hashlib.sha256(canonical.encode()).hexdigest()[:16],
            "note": "Simulation-authoritative: the renderer displays this "
                    "state and never decides behaviour."}
