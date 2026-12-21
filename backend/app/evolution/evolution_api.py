"""Evolutionary Intelligence API — Milestone 1 (Reproduction & Breeding).

Prefix /api/v1/evolution. Milestone 1 only: compatibility, mate
selection, breeding, development, parental care. No genetics lab,
no pedigree explorer, no population-evolution simulation, no
speciation lab — those are Milestones 2/3 and are not stubbed here.

Safety (same rules as v1.1): no exec/eval; no keys; AI never decides
pairings or per-tick behavior; compatibility/inheritance are
deterministic rules + seeded RNG; every breeding event records its
seed; the user-initiated /breed endpoint passes through the same
compatibility and physiology guards as autonomous breeding, so it
can never force an incompatible or immature pairing.
"""
from __future__ import annotations

import random
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException

from ..autopoiesis.lineage import create_lineage, recombine
from ..autopoiesis.models import PolicyGenome
from ..autopoiesis.selection import random_mutation
from ..models import PhysiologyParams
from ..routers.habitats import _HABITATS
from ..services.organism_store import STORE
from ..simulation.ecosystem import EcosystemModel
from ..worldforge.living_forest import LIVING_FOREST_POPULATION
from .canonical import BreedingCanonical, get_breeding_rules
from .development import (
    advance_development, developmental_summary, juvenile_state, new_development,
)
from .models import BreedingEvent, OrganismDescriptor
from .parental_care import new_care_record, select_nest_site
from .reproduction import (
    check_compatibility, fertility_window, inherit_params, select_mate,
    universal_breeder_species,
)
from .seed_data import all_species_rows, get_species_row

router = APIRouter(prefix="/evolution", tags=["evolution"])

_CANONICAL = BreedingCanonical()

# In-memory registries (same pattern as v1.0 simulation runs and the
# v1.1 organism registry: reset on server restart; persistence is a
# follow-up, not a silent loss — the API says so in the info payload).
_DEVELOPMENT: dict[str, Any] = {}
_CARE: dict[str, Any] = {}
_BREEDING_EVENTS: list[dict[str, Any]] = []
_STATS = {"breed_events": 0, "pairings": 0, "hatchings": 0,
          "offspring_produced": 0, "maturations": 0}


def _desc(payload: dict) -> OrganismDescriptor:
    return OrganismDescriptor(**payload)


def _sex_for(species: str, rng: random.Random) -> str:
    row = get_species_row(species)
    p_male = row.sex_ratio_male if row and row.sex_ratio_male is not None else 0.5
    return "male" if rng.random() < p_male else "female"


def _genome_from(payload: dict | None) -> PolicyGenome:
    if not payload:
        return PolicyGenome()
    return PolicyGenome(
        utility_weights={k: float(v) for k, v in payload.get("utility_weights", {}).items()},
        behavior_costs={k: float(v) for k, v in payload.get("behavior_costs", {}).items()},
        personality={k: float(v) for k, v in payload.get("personality", {}).items()})


@router.get("")
def evolution_info():
    return {"module": "evolution", "milestone": 1,
            "name": "Evolutionary Intelligence — Milestone 1: Reproduction and Breeding",
            "workspaces": ["breeding_laboratory", "offspring_development"],
            "not_in_milestone_1": ["genetic_laboratory", "pedigree_explorer",
                                   "evolutionary_simulation", "speciation_laboratory"],
            "safety": "Compatibility and inheritance are deterministic rules + "
                      "seeded RNG. No AI decides pairings. User-initiated breeding "
                      "passes the same guards as autonomous breeding and can never "
                      "force an incompatible or immature pairing. Registries are "
                      "in-memory and reset on server restart.",
            "caps": {"repro_cooldown_ticks": 50, "population_multiplier": 2.0,
                     "mutations_per_offspring": 2},
            "stats": dict(_STATS)}


@router.get("/breeding-rules")
def breeding_rules():
    return get_breeding_rules()


@router.get("/seed-data")
def seed_data():
    return {"species": all_species_rows(),
            "note": "Reference values for the analytical model, not measured "
                    "Pokémon biology. See docs/EVOLUTION_M1.md for provenance."}


@router.get("/canonical/{species}")
def canonical_breeding(species: str):
    """Canonical breeding record (PokéAPI) with offline seed fallback."""
    try:
        return _CANONICAL.get_species_breeding(species)
    except Exception:
        return _CANONICAL.get_species_breeding_offline(species)


@router.get("/canonical/{species}/evolution-chain")
def canonical_evolution_chain(species: str):
    try:
        return _CANONICAL.get_evolution_chain(species)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"PokéAPI unreachable: {exc}")


@router.post("/compatibility")
def compatibility(payload: dict):
    try:
        a, b = _desc(payload["a"]), _desc(payload["b"])
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"invalid organism descriptors: {exc}")
    result = check_compatibility(
        a, b, egg_groups_a=payload.get("egg_groups_a"),
        egg_groups_b=payload.get("egg_groups_b"))
    return result.model_dump()


@router.post("/mate-selection")
def mate_selection(payload: dict):
    try:
        seeker = _desc(payload["seeker"])
        candidates = [(_desc(c["organism"]), float(c.get("distance", 10.0)))
                      for c in payload["candidates"]]
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"invalid payload: {exc}")
    rng = random.Random(int(payload.get("seed", 42)))
    picked = select_mate(seeker, candidates, rng,
                         competition=int(payload.get("competition", 0)))
    from .reproduction import mate_utility
    scored = []
    for c, d in candidates:
        s = mate_utility(seeker, c, d)
        scored.append({"candidate_id": c.id, "species": c.species,
                       "utility": s.utility, "components": s.components,
                       "compatible": s.compatible, "reasons": s.reasons})
    return {"seeker": seeker.id, "selected": picked.model_dump() if picked else None,
            "candidates": scored, "seed": int(payload.get("seed", 42)),
            "note": "Autonomous selection: highest utility wins; seeded tie-break. "
                    "None means no candidate cleared the utility floor."}


def _synth_genome_from(payload: dict | None, species: str,
                       rng: random.Random) -> "SyntheticGenome":
    """Parent synthetic genotype: from the payload when supplied,
    else a founder draw for the species (seeded)."""
    from ..genetics import genome as _genome
    from ..genetics.models import SyntheticGenome
    if payload:
        try:
            return SyntheticGenome(**payload)
        except Exception:
            pass
    return _genome.founder_genotype(species, rng)


def breed_core(payload: dict) -> dict:
    """User-initiated breeding — an override that still passes every
    guard. Runs compatibility -> fertility -> fertilization ->
    incubation -> development record. The offspring is an embryo:
    it hatches through the development engine, never as an adult.

    Milestone 2: inheritance is the synthetic genotype path
    (reproduction.inherit_params). The birth is recorded in the
    tskit pedigree store, and the offspring's genotype + trace are
    stored with its development record. Shared by /evolution/breed
    and /genetics/breed (the latter adds genotype/pedigree detail
    on top of this same dict).
    """
    from ..genetics import traits as _traits
    from ..genetics.models import BirthRecord
    from ..genetics.pedigree import PEDIGREE
    species = (payload.get("species") or "").lower()
    profile = STORE.get(species)
    if profile is None:
        raise HTTPException(status_code=404, detail=f"unknown species {species}")
    try:
        a = _desc(payload["parent_a"])
        b = _desc(payload["parent_b"]) if payload.get("parent_b") else None
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"invalid parent descriptors: {exc}")
    seed = int(payload.get("seed", 42))
    rng = random.Random(seed)
    row = get_species_row(species)

    # Asexual / parthenogenesis: one parent is enough.
    strategy = row.reproductive_strategy if row else "sexual"
    mode = "sexual"
    if b is None:
        if strategy not in ("asexual", "parthenogenesis"):
            raise HTTPException(status_code=400,
                                detail=f"{strategy} reproduction needs two parents")
        result = check_compatibility(a, a)
        result.compatible = True
        result.reasons = [f"{strategy}: single-parent reproduction"]
        result.blocks = []
        mode = "clonal"
    else:
        result = check_compatibility(a, b)
        if result.ditto_involved:
            mode = "universal"
    if not result.compatible:
        raise HTTPException(status_code=422,
                            detail={"compatible": False, "blocks": result.blocks,
                                    "reasons": result.reasons})
    for parent, label in ((a, "parent_a"), (b, "parent_b") if b else ()):
        ok, why = fertility_window(parent, step=0)
        if not ok:
            raise HTTPException(status_code=422,
                                detail=f"{label} not in a fertility window: {why}")

    # Inheritance (M2): synthetic genotype segregates; the trait map
    # computes the offspring's physiology parameters. The policy
    # genome continues to be recombined exactly as in v1.1.
    genome_a = _genome_from(payload.get("genome_a"))
    genome_b = _genome_from(payload.get("genome_b")) if b else genome_a
    synth_a = _synth_genome_from(payload.get("genotype_a"), a.species, rng)
    synth_b = _synth_genome_from(payload.get("genotype_b"), b.species, rng) if b else synth_a
    child_genome = recombine(genome_a, genome_b, rng)
    patches = []
    for _ in range(2):
        patch = random_mutation(rng, reason="inherited variation")
        child_genome = patch.apply_to(child_genome)
        patches.append(patch.model_dump())
    params_a = profile.physiology_params
    params_b = profile.physiology_params
    if payload.get("params_a"):
        params_a = PhysiologyParams(**payload["params_a"])
    if payload.get("params_b"):
        params_b = PhysiologyParams(**payload["params_b"])
    pers_a = (payload.get("genome_a") or {}).get("personality") or None
    pers_b = (payload.get("genome_b") or {}).get("personality") or None
    # Personality baselines are the parents' species profiles (0.6
    # for every benchmark) when the payload supplies no personality
    # — the genotype effect applies on top of the profile, it does
    # not reset it to the registry's generic 0.5 reference.
    if pers_a is None and profile.personality is not None:
        pers_a = {"boldness": profile.personality.boldness,
                  "sociability": profile.personality.sociability}
    if pers_b is None and b is not None:
        pb_profile = STORE.get(b.species)
        if pb_profile is not None and pb_profile.personality is not None:
            pers_b = {"boldness": pb_profile.personality.boldness,
                      "sociability": pb_profile.personality.sociability}
    child_params, child_genome_synth, locus_events, pers_overrides, trace = inherit_params(
        synth_a, synth_b, params_a, params_b, rng, mode=mode,
        personality_a=pers_a, personality_b=pers_b)
    # Genotype writes boldness/sociability only — never utility
    # weights or behavior costs.
    child_genome.personality.update(pers_overrides)

    offspring_id = f"{species}_offspring_{uuid.uuid4().hex[:6]}"
    sex = _sex_for(species, rng)
    parent_ids = [a.id] + ([b.id] if b else [])
    lineage_ids = [p for p in (a.lineage_id, b.lineage_id if b else None) if p]
    rec = create_lineage(offspring_id, species, child_genome, step=0,
                         parent_lineage_id=lineage_ids[0] if lineage_ids else None,
                         generation=1)
    child_genome_synth.organism_id = offspring_id
    child_genome_synth.generation = 1
    # Trait values are single-locus phenotypes against the SPECIES
    # BASELINE (profile.physiology_params) — never against realized
    # params, which already contain the genotype effect and would
    # double-count it. params_a/params_b default to the baseline
    # but a caller may supply realized parent params; the baseline
    # is the reference here either way.
    baseline_params = profile.physiology_params
    baseline_pers = (profile.personality.boldness
                     if profile.personality is not None else 0.5)
    parent_traits = {
        a.id: _traits.trait_values(synth_a, baseline_params, baseline_pers),
        **({b.id: _traits.trait_values(synth_b, baseline_params,
                                        baseline_pers)} if b else {})}
    PEDIGREE.record_birth(BirthRecord(
        organism_id=offspring_id, species=species, parents=parent_ids,
        lineage_id=rec.lineage_id, generation=1, birth_step=0, seed=seed,
        genotype=child_genome_synth,
        trait_values=_traits.trait_values(child_genome_synth, baseline_params,
                                          baseline_pers),
        parent_traits=parent_traits, mutation_events=locus_events, mode=mode))
    dev = new_development(offspring_id, species, parent_ids, rec.lineage_id,
                          seed, sex)
    nest = select_nest_site(species, row.nest_type if row else None)
    dev.nest_site = nest
    care_level = {"none": 0.0, "low": 0.3, "moderate": 0.6, "high": 0.9}.get(
        row.parental_care if row else "moderate", 0.5)
    care = new_care_record(offspring_id, parent_ids, care_level)
    _DEVELOPMENT[offspring_id] = {"record": dev, "genome": child_genome,
                                  "params": child_params,
                                  "genotype": child_genome_synth,
                                  "genotype_trace": trace,
                                  "personality_overrides": pers_overrides,
                                  "juvenile_state": juvenile_state(profile.physiology).model_dump()}
    _CARE[offspring_id] = care
    event = BreedingEvent(event_id=f"br_{uuid.uuid4().hex[:8]}", type="fertilization",
                          step=0, seed=seed, parent_ids=parent_ids,
                          offspring_id=offspring_id, species=species,
                          details={"nest_site": nest, "sex": sex,
                                   "inherited_temp_tolerance_c": round(child_params.temp_tolerance_c, 2),
                                   "inherited_max_speed_ms": round(child_params.max_speed_ms, 2),
                                   "genotype": child_genome_synth.summary(),
                                   "locus_mutations": len(locus_events),
                                   "patches": patches})
    _BREEDING_EVENTS.append(event.model_dump())
    _STATS["breed_events"] += 1
    _STATS["offspring_produced"] += 1
    return {"offspring_id": offspring_id, "species": species, "sex": sex,
            "compatibility": result.model_dump(),
            "development": developmental_summary(dev),
            "inherited_params": child_params.model_dump(),
            "genotype": child_genome_synth.model_dump(),
            "genotype_summary": child_genome_synth.summary(),
            "genotype_trace": trace,
            "personality_overrides": pers_overrides,
            "locus_mutations": locus_events,
            "predicted_offspring_ranges": {
                "temp_tolerance_c": [round(child_params.temp_tolerance_c * 0.95, 2),
                                     round(child_params.temp_tolerance_c * 1.05, 2)],
                "max_speed_ms": [round(child_params.max_speed_ms * 0.95, 2),
                                 round(child_params.max_speed_ms * 1.05, 2)],
                "preferred_temp_c": [round(child_params.preferred_temp_c * 0.95, 2),
                                     round(child_params.preferred_temp_c * 1.05, 2)]},
            "nest_site": nest, "care_level": care_level,
            "lineage_id": rec.lineage_id, "seed": seed,
            "event": event.model_dump(),
            "note": "Offspring is an embryo: it hatches through the development "
                    "engine (POST /offspring/{id}/advance). It is never an adult. "
                    "Inheritance is the M2 synthetic genotype; see genotype_trace."}


@router.post("/breed")
def breed(payload: dict):
    return breed_core(payload)


@router.get("/offspring/{offspring_id}/development")
def offspring_development(offspring_id: str):
    entry = _DEVELOPMENT.get(offspring_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"unknown offspring {offspring_id}")
    return {"development": developmental_summary(entry["record"]),
            "inherited_params": entry["params"].model_dump(),
            "juvenile_state": entry["juvenile_state"],
            "genome": entry["genome"].model_dump(),
            "genotype": entry.get("genotype").model_dump()
            if entry.get("genotype") else None,
            "genotype_summary": entry.get("genotype").summary()
            if entry.get("genotype") else None,
            "genotype_trace": entry.get("genotype_trace"),
            "personality_overrides": entry.get("personality_overrides")}


@router.post("/offspring/{offspring_id}/advance")
def advance_offspring(offspring_id: str, payload: dict | None = None):
    """Advance an offspring's development by N ticks (stage machine)."""
    entry = _DEVELOPMENT.get(offspring_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"unknown offspring {offspring_id}")
    steps = max(1, min(500, int((payload or {}).get("steps", 1))))
    events = advance_development(entry["record"], steps)
    for ev in events:
        if ev["stage"] == "hatching":
            _STATS["hatchings"] += 1
            _BREEDING_EVENTS.append(
                {"event_id": f"br_{uuid.uuid4().hex[:8]}", "type": "hatching",
                 "step": entry["record"].total_age_ticks, "seed": entry["record"].seed,
                 "parent_ids": entry["record"].parents, "offspring_id": offspring_id,
                 "species": entry["record"].species, "details": ev,
                 "classification": "speculative"})
        if ev["stage"] == "adult":
            _STATS["maturations"] += 1
    return {"development": developmental_summary(entry["record"]), "events": events}


@router.get("/parental-care/{offspring_id}")
def parental_care(offspring_id: str):
    care = _CARE.get(offspring_id)
    if care is None:
        raise HTTPException(status_code=404, detail=f"unknown offspring {offspring_id}")
    return care.model_dump()


@router.get("/events")
def breeding_events():
    return {"events": _BREEDING_EVENTS, "count": len(_BREEDING_EVENTS)}


@router.post("/simulations/living-forest")
def living_forest_evolution(payload: dict | None = None):
    """Living Forest run with evolution (M1) enabled: autonomous
    pairing, fertilization, incubation, hatching, stage-scaled
    juveniles, parental care. Deterministic per seed."""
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
                           population, seed=seed, autopoiesis=True, evolution=True)
    result = model.run(steps)
    return {"steps_run": result["steps_run"], "metrics": result["metrics"],
            "autopoiesis": result.get("autopoiesis"),
            "evolution": result.get("evolution"),
            "events": result["events"],
            "final_states": result["final_states"],
            "deterministic": True, "seed": seed}
