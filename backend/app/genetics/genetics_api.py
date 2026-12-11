"""Evolutionary Intelligence API — Milestone 2 (Genetics & Heredity).

Prefix /api/v1/genetics. Synthetic diploid genome, Mendelian
segregation, genotype->phenotype map, tskit pedigree, measured
heritability. Milestone 2 only: no population-genetics statistics
(FST, drift, gene flow), no divergence/speciation thresholds, no
emergent-variant generation — those are Milestone 3 and are not
stubbed here.

Safety (same rules as v1.1/M1): no exec/eval; no keys; AI never
decides pairings or per-tick behavior; inheritance is deterministic
rules + seeded RNG; genotype affects physiology only — never a
behavior rule, utility weight, or behavior-tree node; social
learning stays non-genetic; no selection inside M2 (this module
records inheritance and measures heritability; selection stays in
the v1.1 shadow sim). Registries are in-memory and reset on server
restart. No GPL code or dependencies are imported here.
"""
from __future__ import annotations

import random
from typing import Any

from fastapi import APIRouter, HTTPException

from ..models import PhysiologyParams
from ..routers.habitats import _HABITATS
from ..services.organism_store import STORE
from ..simulation.ecosystem import EcosystemModel
from ..worldforge.living_forest import LIVING_FOREST_POPULATION
from . import genome as _genome
from . import traits as _traits
from .heritability import regression_from_records
from .models import LOCI, SyntheticGenome
from .pedigree import PEDIGREE
from .seed_data import seed_data_info
from .traits import registry

router = APIRouter(prefix="/genetics", tags=["genetics"])


def _genome_from_payload(payload: dict | None) -> SyntheticGenome:
    if not payload:
        raise HTTPException(status_code=400, detail="genotype payload required")
    try:
        return SyntheticGenome(**payload)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"invalid genotype: {exc}")


@router.get("")
def genetics_info():
    return {"module": "genetics", "milestone": 2,
            "name": "Evolutionary Intelligence — Milestone 2: Genetics and Heredity",
            "workspaces": ["genetic_laboratory", "pedigree_explorer"],
            "loci": LOCI,
            "not_in_milestone_2": ["population_genetics_statistics",
                                   "divergence_speciation_thresholds",
                                   "emergent_variant_generation",
                                   "slim_fwdpy11_population_engine"],
            "safety": "Genotype affects physiology only — never behavior rules, "
                      "utility weights, or behavior-tree nodes. Social learning "
                      "stays non-genetic. No selection inside M2: this module "
                      "records inheritance and measures heritability. Inheritance "
                      "is deterministic rules + seeded RNG. Registries are "
                      "in-memory and reset on server restart.",
            "caps": {"locus_mutation_rate_per_allele_per_birth": 1e-3,
                     "repro_cooldown_ticks": 50, "population_multiplier": 2.0,
                     "policy_mutations_per_organism": 5},
            "pedigree": PEDIGREE.stats()}


@router.get("/loci")
def loci():
    return {"loci": registry(),
            "note": "Eight loci, each mapping to exactly one existing "
                    "PhysiologyParams / Personality field. No ninth locus "
                    "for electrical output or specialized organs. No linkage "
                    "in M2 (independent assortment only). All values are "
                    "synthetic models, labelled speculative."}


@router.post("/genotype")
def genotype(payload: dict):
    """Genotype for one organism: alleles + provenance + phenotype trace.

    Accepts {"organism_id": ...} (looked up in the pedigree store),
    {"species": ..., "seed": ...} (a founder draw), or
    {"genotype": {...}} (validate + trace a supplied genotype).
    """
    if payload.get("organism_id"):
        rec = PEDIGREE.get(payload["organism_id"])
        if rec is None:
            raise HTTPException(status_code=404,
                                detail=f"unknown organism {payload['organism_id']}")
        g = rec.genotype
        base = STORE.get(rec.species)
        base_params = base.physiology_params if base else PhysiologyParams()
        base_pers = (base.personality.boldness
                     if base is not None and base.personality is not None else 0.5)
        params, personality, trace = _traits.map_genome_to_params(
            g, base_params, base_pers)
        return {"organism_id": rec.organism_id, "species": rec.species,
                "genotype": g.model_dump(), "summary": g.summary(),
                "lineage_id": rec.lineage_id, "generation": rec.generation,
                "inherited_params": params.model_dump(),
                "personality_overrides": personality, "trace": trace,
                "classification": "speculative"}
    if payload.get("genotype"):
        g = _genome_from_payload(payload["genotype"])
        species = (payload.get("species") or g.species or "").lower()
        base = STORE.get(species) if species else None
        base_params = base.physiology_params if base else PhysiologyParams()
        base_pers = (base.personality.boldness
                     if base is not None and base.personality is not None else 0.5)
        params, personality, trace = _traits.map_genome_to_params(
            g, base_params, base_pers)
        return {"genotype": g.model_dump(), "summary": g.summary(),
                "inherited_params": params.model_dump(),
                "personality_overrides": personality, "trace": trace,
                "classification": "speculative"}
    species = (payload.get("species") or "").lower()
    if not species:
        raise HTTPException(status_code=400,
                            detail="supply organism_id, genotype, or species")
    seed = int(payload.get("seed", 42))
    rng = random.Random(seed)
    g = _genome.founder_genotype(species, rng, seed=seed)
    base = STORE.get(species)
    base_params = base.physiology_params if base else PhysiologyParams()
    base_pers = (base.personality.boldness
                 if base is not None and base.personality is not None else 0.5)
    params, personality, trace = _traits.map_genome_to_params(
        g, base_params, base_pers)
    return {"species": species, "seed": seed, "founder": True,
            "genotype": g.model_dump(), "summary": g.summary(),
            "inherited_params": params.model_dump(),
            "personality_overrides": personality, "trace": trace,
            "classification": "speculative"}


@router.post("/cross")
def cross(payload: dict):
    """Predicted offspring genotype distribution for a pairing
    (Mendelian, no birth). Accepts genotype_a/genotype_b, or
    species_a/species_b + seed for founder draws. Returns per-locus
    genotype probabilities plus the expected phenotype distribution
    (mean/min/max per trait over the possible offspring)."""
    seed = int(payload.get("seed", 42))
    rng = random.Random(seed)
    if payload.get("genotype_a") and payload.get("genotype_b"):
        ga = _genome_from_payload(payload["genotype_a"])
        gb = _genome_from_payload(payload["genotype_b"])
    else:
        sa = (payload.get("species_a") or payload.get("species") or "").lower()
        sb = (payload.get("species_b") or payload.get("species") or "").lower()
        if not sa or not sb:
            raise HTTPException(status_code=400,
                                detail="supply genotype_a/genotype_b or species_a/species_b")
        ga = _genome.founder_genotype(sa, rng, seed=seed)
        gb = _genome.founder_genotype(sb, rng, seed=seed)
    probs = _genome.cross_probabilities(ga, gb)
    # Expected phenotype distribution: enumerate the 4 allele
    # combinations per locus is unnecessary — the trait mean follows
    # from the per-locus genotype probabilities and the trait map.
    base = STORE.get((payload.get("species") or ga.species or "").lower())
    base_params = base.physiology_params if base else PhysiologyParams()
    base_pers = (base.personality.boldness
                 if base is not None and base.personality is not None else 0.5)
    expected_traits: dict[str, dict[str, float]] = {}
    for locus in LOCI:
        vals = []
        for gt, p in probs[locus].items():
            gm = _genome.homozygous_genotype(
                ga.species or "pikachu", {locus: gt}, seed=seed)
            vals.append((_traits.locus_phenotype(locus, gm, base_params,
                                                 base_pers), p))
        mean = sum(v * p for v, p in vals)
        expected_traits[locus] = {
            "mean": round(mean, 4),
            "min": round(min(v for v, _ in vals), 4),
            "max": round(max(v for v, _ in vals), 4),
            "field": _traits.LOCUS_REGISTRY[locus]["field"]}
    return {"parent_a": ga.summary(), "parent_b": gb.summary(),
            "probabilities": probs,
            "expected_traits": expected_traits,
            "seed": seed,
            "note": "Mendelian prediction only — no birth is recorded. "
                    "Observed counts come from repeated /genetics/breed calls."}


@router.post("/breed")
def breed(payload: dict):
    """M1 breed pipeline with genotype inheritance (same guards, 422
    if blocked). Delegates to the shared breed_core, then adds the
    genotype and pedigree detail for this offspring."""
    from ..evolution.evolution_api import breed_core
    result = breed_core(payload)
    oid = result["offspring_id"]
    rec = PEDIGREE.get(oid)
    result["pedigree"] = {
        "lineage_id": result["lineage_id"],
        "tskit_backed": rec is not None,
        "births_recorded": len(PEDIGREE)}
    if rec is not None:
        result["pedigree"]["parents"] = rec.parents
        result["pedigree"]["mode"] = rec.mode
    return result


@router.get("/pedigree/{lineage_id}")
def pedigree(lineage_id: str):
    try:
        return PEDIGREE.graph(lineage_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"unknown lineage {lineage_id}")


@router.get("/heritability")
def heritability():
    """h2 per trait from parent-offspring regression over all
    recorded births, with n and SE — never a bare number. h2 is None
    when too few births are recorded."""
    records = [r for r in PEDIGREE.records.values() if len(r.parents) == 2]
    results = regression_from_records(records)
    return {"traits": results, "n_births": len(records),
            "births_recorded": len(PEDIGREE.records),
            "note": "Narrow-sense heritability (parent-offspring regression "
                    "slope) measured on recorded births. Additive loci should "
                    "show h2 ~= 0.5 under random mating with no selection; "
                    "THERM (partial dominance) ~= 0.4-0.5. Outside 0.3-0.7 "
                    "for an additive locus is a failure of the inheritance "
                    "math, not a parameter to tune.",
            "classification": "speculative"}


@router.get("/seed-data")
def seed_data():
    return seed_data_info()


@router.post("/simulations/living-forest")
def living_forest_genetics(payload: dict | None = None):
    """Living Forest run with genetics on (M2): autonomous pairing,
    genotype inheritance, pedigree recording, stage-scaled juveniles.
    Deterministic per seed. Same 200-step / seed-42 reference as M1
    so the G-M2-4 behavior-parity gate can compare directly."""
    payload = payload or {}
    population = payload.get("population") or {
        s: c["count"] for s, c in LIVING_FOREST_POPULATION.items()}
    steps = max(1, min(2000, int(payload.get("steps", 200))))
    seed = int(payload.get("seed", 42))
    profiles = {}
    for species in population:
        p = STORE.get(species)
        if p is not None:
            profiles[species] = p
    if not profiles:
        raise HTTPException(status_code=400, detail="no known species in population")
    births_before = len(PEDIGREE)
    model = EcosystemModel(profiles, _HABITATS["temperate_forest"],
                           population, seed=seed, autopoiesis=True, evolution=True)
    result = model.run(steps)
    locus_mutations = sum(len(r.mutation_events)
                          for r in PEDIGREE.records.values())
    return {"steps_run": result["steps_run"], "metrics": result["metrics"],
            "autopoiesis": result.get("autopoiesis"),
            "evolution": result.get("evolution"),
            "genetics": {"births_recorded_in_run": len(PEDIGREE) - births_before,
                         "births_recorded_total": len(PEDIGREE),
                         "locus_mutations_total": locus_mutations,
                         "pedigree": PEDIGREE.stats()},
            "events": result["events"],
            "final_states": result["final_states"],
            "deterministic": True, "seed": seed}
