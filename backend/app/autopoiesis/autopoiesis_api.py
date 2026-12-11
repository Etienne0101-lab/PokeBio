"""Autopoiesis API — spec §19 (v1.1 expansion), prefix /api/v1/autopoiesis.

Tracked organisms live in an in-memory registry (same pattern as the
v1.0 simulation runs). Every endpoint returns measured state — counts
are real, adoption verdicts come from shadow sims, and every mutation
keeps its provenance and stays labelled speculative until validated.
The AI never controls per-tick behavior: mutations are proposed,
evaluated, and adopted only at lifecycle boundaries, through the
proposal/evaluate endpoints below.
"""
from __future__ import annotations

import random
import uuid
from dataclasses import dataclass, field
from typing import Any

from fastapi import APIRouter, HTTPException

from ..models import PhysiologyState
from ..services.behavior_engine import select_behavior
from ..services.organism_store import STORE
from ..services.physiology_engine import step_physiology
from ..simulation.ecosystem import EcosystemModel
from . import lifecycle as lc_mod
from .lineage import (
    LINEAGES, create_lineage, fork as fork_lineage, graph as lineage_graph,
    record_mutation, rollback as rollback_lineage, spawn_offspring_genome,
)
from .models import (
    MAX_MUTATIONS_PER_ORGANISM, AutopoiesisStats, LifecycleState, Phase,
    PolicyGenome,
)
from .mutation_engine import (
    build_proposal, effective_rules, propose_mutation,
)
from .selection import evaluate_mutation
from ..routers.habitats import _HABITATS
from ..worldforge.living_forest import LIVING_FOREST_POPULATION

router = APIRouter(prefix="/autopoiesis", tags=["autopoiesis"])

STATS = AutopoiesisStats()


@dataclass
class TrackedOrganism:
    id: str
    species: str
    profile: Any
    genome: PolicyGenome = field(default_factory=PolicyGenome)
    lc: LifecycleState | None = None
    lineage_id: str = ""
    state: PhysiologyState = field(default_factory=PhysiologyState)
    proposals: list[str] = field(default_factory=list)
    mutation_budget: int = MAX_MUTATIONS_PER_ORGANISM
    rng: random.Random = field(default_factory=lambda: random.Random(42))
    seed: int = 42

    def __post_init__(self) -> None:
        if self.lc is None:
            self.lc = LifecycleState(organism_id=self.id, species=self.species)


_ORGANISMS: dict[str, TrackedOrganism] = {}
_PROPOSALS: dict[str, Any] = {}


def _get(org_id: str) -> TrackedOrganism:
    org = _ORGANISMS.get(org_id)
    if org is None:
        raise HTTPException(status_code=404, detail=f"unknown organism {org_id}")
    return org


def _tick_organism(org: TrackedOrganism, steps: int) -> list[dict[str, Any]]:
    """Advance a tracked organism N ticks through physiology + lifecycle.

    Mirrors the EcosystemModel tick (state-driven behavior, behavior-
    gated intake, dormancy throttling) for a single organism, so the
    Studio can watch one lifecycle in detail.
    """
    events: list[dict[str, Any]] = []
    habitat = org.profile.habitat
    for _ in range(steps):
        org.lc.age_ticks += 1
        step_no = org.lc.age_ticks
        transition = lc_mod.evaluate_transition(
            org.lc, org.state, step_no, org.mutation_budget)
        if transition is not None:
            phase, reason = transition
            org.lc.record(phase, step_no, reason)
            events.append({"step": step_no, "type": "phase_transition",
                           "agent": org.id, "species": org.species,
                           "phase": phase, "reason": reason})
            if phase == Phase.MUTATE.value and org.mutation_budget > 0:
                patch, source = propose_mutation(
                    org.genome, org.state, org.rng, source="rule_based")
                pid = f"mut_{org.id}_{step_no}"
                try:
                    proposal = build_proposal(pid, org.id, org.lineage_id,
                                              patch, source, step_no,
                                              org.profile, org.genome)
                    _PROPOSALS[pid] = proposal
                    org.proposals.append(pid)
                    org.lc.mutations_proposed += 1
                    STATS.mutations_proposed += 1
                    events.append({"step": step_no, "type": "mutation_proposed",
                                   "agent": org.id, "proposal_id": pid,
                                   "patch": patch.model_dump(), "source": source})
                except ValueError as e:
                    events.append({"step": step_no, "type": "mutation_rejected",
                                   "agent": org.id, "reason": str(e)})
                org.mutation_budget -= 1
            elif phase == Phase.REPRODUCE.value:
                child = _reproduce(org, step_no)
                if child is not None:
                    events.append({"step": step_no, "type": "reproduction",
                                   "agent": org.id, "species": org.species,
                                   "offspring": child.id,
                                   "lineage_id": child.lineage_id})
        dormant = org.lc.phase == Phase.DORMANCY.value
        if dormant:
            org.lc.dormancy_ticks += 1
            STATS.dormancy_ticks += 1
        threat = False
        rules = effective_rules(org.profile.behavior_rules, org.genome,
                                org.state, threat=threat)
        decision = select_behavior(rules, org.state, current=None, threat=False)
        behavior = decision["selected"]
        intake = 0.10 if (behavior == "seek_food" and org.state.hunger > 0.5) else 0.0
        water_in = 0.03 if (behavior == "seek_water" and org.state.hydration < 0.7) else 0.0
        org.state = step_physiology(
            org.state, org.profile.physiology_params, habitat,
            intake=intake, water_intake=water_in,
            activity=0.0 if dormant else 0.3,
            specialized_use=0.0, resting=dormant)
        if org.state.energy > 0.7 and not dormant:
            org.state.reproductive_drive = min(1.0, org.state.reproductive_drive + 0.005)
    return events


def _reproduce(org: TrackedOrganism, step_no: int) -> TrackedOrganism | None:
    """Create an offspring tracked organism with inherited genome."""
    child_genome, _patches = spawn_offspring_genome(org.genome, org.rng)
    child_id = f"{org.species}_child_{uuid.uuid4().hex[:6]}"
    child = TrackedOrganism(id=child_id, species=org.species,
                            profile=org.profile, genome=child_genome,
                            state=org.profile.physiology.model_copy(deep=True),
                            rng=random.Random(org.seed + step_no), seed=org.seed)
    child_rec = create_lineage(child_id, org.species, child_genome, step=step_no,
                               parent_lineage_id=org.lineage_id, generation=1)
    child.lineage_id = child_rec.lineage_id
    _ORGANISMS[child_id] = child
    org.lc.last_repro_step = step_no
    org.lc.offspring += 1
    org.state.reproductive_drive = 0.2
    STATS.offspring_produced += 1
    STATS.organisms_tracked += 1
    STATS.lineages += 1
    return child


def _org_dict(org: TrackedOrganism) -> dict[str, Any]:
    return {"id": org.id, "species": org.species, "lineage_id": org.lineage_id,
            "phase": org.lc.phase, "age_ticks": org.lc.age_ticks,
            "genome": org.genome.model_dump(),
            "physiology": org.state.model_dump(),
            "mutation_budget": org.mutation_budget,
            "history": [t.model_dump() for t in org.lc.history],
            "mutations_proposed": org.lc.mutations_proposed,
            "mutations_adopted": org.lc.mutations_adopted,
            "mutations_rejected": org.lc.mutations_rejected,
            "offspring": org.lc.offspring,
            "dormancy_ticks": org.lc.dormancy_ticks,
            "proposals": list(org.proposals)}


# ---------------------------------------------------------------- endpoints
@router.get("")
def autopoiesis_info():
    return {"module": "autopoiesis", "version": "1.1",
            "phases": ["initialize", "grow", "mature", "mutate", "reproduce",
                       "dormancy", "recycle"],
            "caps": {"max_mutations_per_organism": MAX_MUTATIONS_PER_ORGANISM,
                     "repro_cooldown_ticks": 50, "maturity_ticks": 40},
            "safety": "Mutations are validated data (JSON patches), never code. "
                      "No exec/eval. AI never drives per-tick behavior; adoption "
                      "requires a measured fitness improvement in a shadow sim.",
            "stats": STATS.model_dump()}


@router.get("/stats")
def get_stats():
    return STATS.model_dump()


@router.get("/organisms")
def list_organisms():
    return {"organisms": [_org_dict(o) for o in _ORGANISMS.values()]}


@router.post("/organisms")
def create_organism(payload: dict):
    species = (payload.get("species") or "").lower()
    profile = STORE.get(species)
    if profile is None:
        raise HTTPException(status_code=404, detail=f"unknown species {species}")
    seed = int(payload.get("seed", 42))
    org_id = f"{species}_{uuid.uuid4().hex[:6]}"
    org = TrackedOrganism(id=org_id, species=species, profile=profile,
                          state=profile.physiology.model_copy(deep=True),
                          rng=random.Random(seed), seed=seed)
    rec = create_lineage(org_id, species, org.genome, step=0)
    org.lineage_id = rec.lineage_id
    _ORGANISMS[org_id] = org
    STATS.organisms_tracked += 1
    STATS.lineages += 1
    return _org_dict(org)


@router.get("/organisms/{org_id}")
def get_organism(org_id: str):
    return _org_dict(_get(org_id))


@router.get("/organisms/{org_id}/lifecycle")
def get_lifecycle(org_id: str):
    return _org_dict(_get(org_id))


@router.post("/organisms/{org_id}/tick")
def tick_organism(org_id: str, payload: dict | None = None):
    org = _get(org_id)
    payload = payload or {}
    if "physiology" in payload:
        org.state = PhysiologyState(**payload["physiology"])
    steps = max(1, min(500, int(payload.get("steps", 1))))
    events = _tick_organism(org, steps)
    return {"organism": _org_dict(org), "events": events}


@router.post("/organisms/{org_id}/mutations/propose")
def propose(org_id: str, payload: dict | None = None):
    org = _get(org_id)
    source = (payload or {}).get("source", "rule_based")
    if source not in ("rule_based", "ai"):
        raise HTTPException(status_code=400, detail="source must be rule_based or ai")
    patch, effective = propose_mutation(org.genome, org.state, org.rng, source=source)
    pid = f"mut_{org.id}_{org.lc.age_ticks}_{uuid.uuid4().hex[:4]}"
    try:
        proposal = build_proposal(pid, org.id, org.lineage_id, patch,
                                  effective, org.lc.age_ticks, org.profile, org.genome)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    _PROPOSALS[pid] = proposal
    org.proposals.append(pid)
    org.lc.mutations_proposed += 1
    STATS.mutations_proposed += 1
    return proposal.model_dump()


@router.post("/organisms/{org_id}/mutations/{mutation_id}/evaluate")
def evaluate(org_id: str, mutation_id: str, payload: dict | None = None):
    org = _get(org_id)
    proposal = _PROPOSALS.get(mutation_id)
    if proposal is None:
        raise HTTPException(status_code=404, detail=f"unknown mutation {mutation_id}")
    if proposal.organism_id != org_id:
        raise HTTPException(status_code=400, detail="mutation belongs to another organism")
    if proposal.status != "proposed":
        raise HTTPException(status_code=409, detail=f"mutation already {proposal.status}")
    payload = payload or {}
    verdict = evaluate_mutation(org.profile, org.genome, proposal.patch,
                                steps=int(payload.get("steps", 60)),
                                seed=int(payload.get("seed", org.seed)))
    proposal.fitness = {"control": verdict["control"], "mutant": verdict["mutant"]}
    proposal.fitness_delta = verdict["fitness_delta"]
    proposal.reason = verdict["reason"]
    if verdict["adopted"]:
        org.genome = proposal.patch.apply_to(org.genome)
        proposal.status = "adopted"
        org.lc.mutations_adopted += 1
        STATS.mutations_adopted += 1
        record_mutation(org.lineage_id, mutation_id, org.genome,
                        org.lc.age_ticks, label="adopted")
    else:
        proposal.status = "rejected"
        org.lc.mutations_rejected += 1
        STATS.mutations_rejected += 1
    return {"proposal": proposal.model_dump(), "verdict": verdict}


@router.get("/organisms/{org_id}/lineage")
def get_lineage(org_id: str):
    org = _get(org_id)
    return lineage_graph(org.lineage_id)


@router.post("/organisms/{org_id}/lineage/rollback")
def rollback(org_id: str, payload: dict):
    org = _get(org_id)
    mutation_id = payload.get("mutation_id")
    if not mutation_id:
        raise HTTPException(status_code=400, detail="mutation_id required")
    try:
        result = rollback_lineage(org.lineage_id, mutation_id)
    except (KeyError, ValueError) as e:
        raise HTTPException(status_code=400, detail=str(e))
    org.genome = PolicyGenome(**result["restored_genome"])
    proposal = _PROPOSALS.get(mutation_id)
    if proposal is not None:
        proposal.status = "rolled_back"
    STATS.mutations_rolled_back += 1
    return result


@router.post("/organisms/{org_id}/lineage/fork")
def fork(org_id: str, payload: dict | None = None):
    org = _get(org_id)
    child_id = f"{org.species}_fork_{uuid.uuid4().hex[:6]}"
    rec = fork_lineage(org.lineage_id, child_id, step=org.lc.age_ticks)
    child = TrackedOrganism(id=child_id, species=org.species, profile=org.profile,
                            genome=rec.genome.model_copy(deep=True),
                            state=org.state.model_copy(deep=True),
                            rng=random.Random(org.seed + 1), seed=org.seed)
    child.lineage_id = rec.lineage_id
    _ORGANISMS[child_id] = child
    STATS.organisms_tracked += 1
    STATS.lineages += 1
    return {"forked_organism": _org_dict(child), "lineage": lineage_graph(rec.lineage_id)}


@router.post("/organisms/{org_id}/reproduce")
def reproduce(org_id: str):
    org = _get(org_id)
    child = _reproduce(org, org.lc.age_ticks)
    if child is None:
        raise HTTPException(status_code=400, detail="reproduction failed")
    return {"parent": _org_dict(org), "offspring": _org_dict(child),
            "note": "Offspring inherits a recombined genome + 1-2 seeded mutations."}


@router.post("/organisms/{org_id}/dormancy")
def dormancy(org_id: str, payload: dict):
    org = _get(org_id)
    action = payload.get("action")
    if action == "enter":
        if org.lc.phase == Phase.DORMANCY.value:
            raise HTTPException(status_code=409, detail="already dormant")
        org.lc.record(Phase.DORMANCY.value, org.lc.age_ticks,
                      payload.get("reason", "manual dormancy"))
        return _org_dict(org)
    if action == "exit":
        if org.lc.phase != Phase.DORMANCY.value:
            raise HTTPException(status_code=409, detail="not dormant")
        nxt = Phase.GROW.value if org.lc.age_ticks < 40 else Phase.MATURE.value
        org.lc.record(nxt, org.lc.age_ticks, payload.get("reason", "manual wake"))
        return _org_dict(org)
    raise HTTPException(status_code=400, detail="action must be enter or exit")


@router.post("/organisms/{org_id}/recycle")
def recycle(org_id: str):
    org = _get(org_id)
    if org.lc.phase == Phase.RECYCLE.value:
        raise HTTPException(status_code=409, detail="already recycled")
    biomass = lc_mod.recycled_biomass_kg(org.profile.canonical_data.weight_kg,
                                         org.state.energy)
    org.lc.record(Phase.RECYCLE.value, org.lc.age_ticks,
                  f"recycled {biomass} kg biomass to nutrient pool")
    org.lc.recycled_biomass_kg = biomass
    STATS.recycled_biomass_kg = round(STATS.recycled_biomass_kg + biomass, 3)
    return {"organism": _org_dict(org), "biomass_kg": biomass,
            "nutrient_pool_kg": STATS.recycled_biomass_kg}


@router.post("/simulations/living-forest")
def living_forest_run(payload: dict | None = None):
    """Living Forest population run with autopoiesis enabled: phases
    emerge, mutations are evaluated at boundaries, offspring inherit,
    deaths recycle biomass. Deterministic per seed."""
    payload = payload or {}
    population = payload.get("population") or {
        s: c["count"] for s, c in LIVING_FOREST_POPULATION.items()}
    steps = max(1, min(2000, int(payload.get("steps", 120))))
    seed = int(payload.get("seed", 42))
    profiles = {}
    for species in population:
        p = STORE.get(species)
        if p is not None:
            profiles[species] = p
    if not profiles:
        raise HTTPException(status_code=400, detail="no known species in population")
    model = EcosystemModel(profiles, _HABITATS["temperate_forest"],
                           population, seed=seed, autopoiesis=True)
    result = model.run(steps)
    return {"steps_run": result["steps_run"], "metrics": result["metrics"],
            "autopoiesis": result["autopoiesis"],
            "events": result["events"],
            "final_states": result["final_states"],
            "deterministic": True, "seed": seed}
