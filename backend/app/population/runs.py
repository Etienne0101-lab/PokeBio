"""Population run harness (M3, runs.py).

Runs EcosystemModel with evolution=True and, when configured,
climate zones (demes) and canonical-evolution trigger contexts.
The harness is a MEASUREMENT wrapper: it clears the global
pedigree before the run, steps the model, and computes
frequencies / FST / selection / divergence / migration from the
records the run produced. It never writes a behavior rule,
utility weight, or selection pressure into the sim — the only
causal chain stays genotype -> physiology -> survival /
reproduction -> next generation.

Migration blocking ("blocked") is an experimental treatment
implemented as a clamp: after each step, agents are kept at
least `margin` inside their deme's x range, where margin is
derived from the run species' maximum per-tick movement
(max_speed_ms * 0.35 + 0.5), so no agent can cross a boundary
in one tick and no spurious migration event is recorded. The
clamp is a property of the split treatment, not of the sim.

Variant introduction happens between steps: every
variant_every_n_births-th birth receives one bounded variant
(see variants.py) and has its physiology re-derived before its
first tick.
"""
from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, Field

from ..genetics.models import LOCI, BirthRecord
from ..genetics.pedigree import PEDIGREE
from ..routers.habitats import _HABITATS
from ..services import organism_store
from ..simulation.ecosystem import EcosystemModel
from .divergence import divergence_from_records, hybrid_compatibility
from .frequencies import all_frequency_series
from .geneflow import fst_report, migration_matrix_from_events
from .models import AlleleFrequencySeries, Deme, DivergenceReport
from .selection import selection_responses
from .variants import VARIANT_BUDGET_PER_RUN, apply_variant_to_birth

DEFAULT_HABITAT = "temperate_forest"

_RUNS: dict[str, "PopulationRunResult"] = {}
_LATEST_RUN_ID: str | None = None


class PopulationRunConfig(BaseModel):
    """Configuration for one population run (all fields are
    experimental treatments, recorded with the run)."""
    species: str = "caterpie"
    # {deme_id: founder count}. A single key = one deme.
    counts_per_deme: dict[str, int] = Field(default_factory=lambda: {"forest": 16})
    zones: list[dict[str, Any]] | None = None
    steps: int = 600
    seed: int = 42
    migration: str = "open"  # open | blocked
    habitat: str = DEFAULT_HABITAT
    variant_budget: int = 0
    variant_every_n_births: int = 25
    canonical_evolution: dict[str, dict[str, Any]] | None = None
    # Genotype-blind demographic turnover at the M1 seed-data
    # lifespan (senescence). Off by default; long multi-generation
    # runs need it, or the 2x population cap freezes breeding.
    senescence: bool = False
    classification: str = "speculative"


class PopulationRunResult(BaseModel):
    """Everything a population run measured, for the API and the
    Studio. Frequencies are snapshots per generation; the final
    FST / divergence / selection reports are computed from the
    run's pedigree records."""
    run_id: str
    config: PopulationRunConfig
    demes: list[Deme] = Field(default_factory=list)
    steps_run: int = 0
    final_census: dict[str, int] = Field(default_factory=dict)
    max_generation: int = 0
    births_total: int = 0
    behavior: dict[str, int] = Field(default_factory=dict)
    frequency_series: dict[str, dict[str, AlleleFrequencySeries]] = Field(default_factory=dict)
    fst_final: dict[str, dict[str, float]] = Field(default_factory=dict)
    divergence: list[DivergenceReport] = Field(default_factory=list)
    migration: dict[str, Any] = Field(default_factory=dict)
    selection_responses: list[dict[str, Any]] = Field(default_factory=list)
    variants_introduced: list[dict[str, Any]] = Field(default_factory=list)
    bottlenecks: list[dict[str, Any]] = Field(default_factory=list)
    canonical_evolution_events: list[dict[str, Any]] = Field(default_factory=list)
    hybrid_compatibility: dict[str, Any] = Field(default_factory=dict)


def default_zones(deme_ids: list[str], temperature_by_deme: dict[str, float] | None = None
                  ) -> list[dict[str, Any]]:
    """Split the x axis [0, 100) into equal zones, one per deme.
    temperature_by_deme overrides the default 18 C per deme."""
    temps = temperature_by_deme or {}
    n = len(deme_ids)
    zones: list[dict[str, Any]] = []
    for i, deme_id in enumerate(deme_ids):
        zones.append({
            "id": deme_id,
            "x_min": i * 100.0 / n,
            "x_max": (i + 1) * 100.0 / n,
            "temperature_c": temps.get(deme_id, 18.0),
            "food_available": 1.0})
    return zones


def _blocking_margin(profiles: dict[str, Any]) -> float:
    """Per-tick movement bound: max_speed_ms * 0.35 (activity
    0.7 * 0.5) + 0.5 safety. Agents clamped this far inside their
    deme cannot cross a boundary in one tick."""
    speeds = [p.physiology_params.max_speed_ms
              for p in profiles.values() if p is not None]
    return (max(speeds) * 0.35 + 0.5) if speeds else 2.0


def _descriptors_for_deme(model: EcosystemModel, deme: str) -> list:
    """Live-agent OrganismDescriptors for one deme (hybrid
    compatibility sampling). Built the same way the sim builds
    them for mate selection, with the deme's temperature."""
    from ..evolution.models import OrganismDescriptor
    out = []
    for agent in model.agents:
        if not agent.alive or agent.deme != deme:
            continue
        if agent.dev_stage != "adult":
            continue
        out.append(OrganismDescriptor(
            id=agent.id, species=agent.species, sex=agent.sex,
            age_ticks=agent.age_ticks, mature=True,
            energy=agent.state.energy, injury=agent.state.injury,
            reproductive_drive=agent.state.reproductive_drive,
            lineage_id=agent.lineage_id,
            temperature_c=model._temperature_for(agent),
            temp_tolerance_c=agent.params.temp_tolerance_c))
    return out


def run_population(config: PopulationRunConfig) -> PopulationRunResult:
    """Run one population experiment and measure it. Deterministic
    per (config, seed): same config + seed => identical result
    (the pedigree is cleared first, so runs never leak into each
    other)."""
    global _LATEST_RUN_ID
    PEDIGREE.clear()
    run_id = f"pop_{uuid.uuid4().hex[:8]}"
    species = config.species
    population: dict[str, int] = {}
    for deme_id, count in config.counts_per_deme.items():
        population[species] = population.get(species, 0) + count
    profiles = {species: organism_store.STORE.get(species)}
    habitat = _HABITATS.get(config.habitat, _HABITATS[DEFAULT_HABITAT])
    zones = config.zones
    if zones is None and len(config.counts_per_deme) > 1:
        zones = default_zones(list(config.counts_per_deme))
    model = EcosystemModel(
        profiles, habitat, population, seed=config.seed,
        autopoiesis=True, evolution=True, climate_zones=zones,
        canonical_evolution=config.canonical_evolution,
        senescence=config.senescence)

    # Founders were placed by uniform x; re-assign them to their
    # configured demes deterministically (round-robin by agent
    # order) so a split run starts with the configured founder
    # counts per deme, and record the assignment in the pedigree.
    deme_ids = list(config.counts_per_deme)
    if len(deme_ids) == 1:
        # Single deme: founders belong to it. Without this their
        # pedigree deme stays "" and the frequency/selection
        # panels (which filter by deme id) come back empty for a
        # single-deme run — found by the live smoke test.
        for agent in model.agents:
            agent.deme = deme_ids[0]
            PEDIGREE.set_deme(agent.id, deme_ids[0])
    elif zones is not None and len(deme_ids) > 1:
        counts = {d: 0 for d in deme_ids}
        targets = dict(config.counts_per_deme)
        for agent in model.agents:
            # First unfilled deme in order.
            for d in deme_ids:
                if counts[d] < targets[d]:
                    chosen = d
                    break
            else:
                chosen = deme_ids[-1]
            counts[chosen] += 1
            zone = next(z for z in zones if z["id"] == chosen)
            agent.x = model.rng.uniform(zone["x_min"] + 2.0, zone["x_max"] - 2.0)
            agent.deme = chosen
            PEDIGREE.set_deme(agent.id, chosen)

    margin = _blocking_margin(profiles) if config.migration == "blocked" else 0.0
    zone_by_id = {z["id"]: z for z in (zones or [])}

    variants: list[dict[str, Any]] = []
    bottlenecks: list[dict[str, Any]] = []
    births_seen = 0
    prev_census = {d: c for d, c in config.counts_per_deme.items()}
    founder_hetero: dict[str, float] = {}
    for step in range(config.steps):
        model.step()
        # Migration blocking: clamp agents inside their deme.
        if config.migration == "blocked" and zones:
            for agent in model.agents:
                if not agent.alive:
                    continue
                zone = zone_by_id.get(agent.deme)
                if zone is None:
                    continue
                lo = zone["x_min"] + margin
                hi = zone["x_max"] - margin
                if hi <= lo:
                    agent.x = (zone["x_min"] + zone["x_max"]) / 2.0
                else:
                    agent.x = max(lo, min(hi, agent.x))
        # Variant introduction: every Nth birth since the last one.
        new_births = [r for r in PEDIGREE.records.values()
                      if r.mode == "sexual" and r.birth_step == model.step_count]
        for rec in new_births:
            births_seen += 1
            if (len(variants) < config.variant_budget
                    and births_seen % config.variant_every_n_births == 0):
                agent = next((a for a in model.agents if a.id == rec.organism_id), None)
                if agent is None:
                    continue
                var = apply_variant_to_birth(agent, rec, model.rng,
                                             config.variant_budget - len(variants))
                if var is not None:
                    variants.append(var.model_dump())
        # Bottleneck watch: a deme's live census falling below half
        # its founder count.
        if zones:
            census_now: dict[str, int] = {d: 0 for d in deme_ids}
            for agent in model.agents:
                if agent.alive and agent.deme in census_now:
                    census_now[agent.deme] += 1
            for d in deme_ids:
                if (prev_census.get(d, 0) > 0
                        and census_now.get(d, 0) < prev_census[d] // 2
                        and census_now.get(d, 0) > 0):
                    bottlenecks.append({
                        "deme": d, "step": model.step_count,
                        "before": prev_census[d], "after": census_now[d]})
                    prev_census[d] = census_now[d]

    records: list[BirthRecord] = list(PEDIGREE.records.values())
    demes = [Deme(id=d, x_min=(zone_by_id[d]["x_min"] if d in zone_by_id else 0.0),
                  x_max=(zone_by_id[d]["x_max"] if d in zone_by_id else 100.0),
                  temperature_c=(zone_by_id[d].get("temperature_c", 18.0)
                                 if d in zone_by_id else 18.0),
                  founder_count=config.counts_per_deme.get(d, 0))
             for d in deme_ids]
    census: dict[str, int] = {d: 0 for d in deme_ids}
    for agent in model.agents:
        if agent.alive:
            census[agent.deme if agent.deme else deme_ids[0]] = \
                census.get(agent.deme if agent.deme else deme_ids[0], 0) + 1
    max_gen = max((r.generation for r in records), default=0)

    # Measurements.
    series = all_frequency_series(records, demes=deme_ids)
    fst_final: dict[str, dict[str, float]] = {}
    divergence: list[DivergenceReport] = []
    hybrid: dict[str, Any] = {}
    if len(deme_ids) == 2:
        a, b = deme_ids
        rep = fst_report(records, a, b)
        fst_final[f"{a}__{b}"] = rep.fst_per_locus
        desc_a = _descriptors_for_deme(model, a)
        desc_b = _descriptors_for_deme(model, b)
        hyb = hybrid_compatibility(desc_a, desc_b, n_samples=40,
                                   seed=config.seed)
        hybrid = {"deme_a": a, "deme_b": b, **hyb}
        mig_rate = 0.0
        matrix = migration_matrix_from_events(
            model.population_events, deme_ids, census, config.steps)
        mig_rate = matrix.rates.get(a, {}).get(b, 0.0)
        divergence.append(divergence_from_records(
            records, a, b, generations_since_split=max_gen,
            hybrid=hyb, migration_rate=mig_rate))
    matrix = migration_matrix_from_events(
        model.population_events, deme_ids, census, config.steps)
    sel: list[dict[str, Any]] = []
    for d in deme_ids:
        sel.extend(s.model_dump() for s in selection_responses(records, deme=d))

    result = PopulationRunResult(
        run_id=run_id, config=config, demes=demes,
        steps_run=model.step_count, final_census=census,
        max_generation=max_gen,
        births_total=len([r for r in records if r.mode == "sexual"]),
        behavior={k: int(v) for k, v in model.evolution_stats.items()},
        frequency_series=series, fst_final=fst_final,
        divergence=divergence,
        migration=matrix.model_dump(),
        selection_responses=sel, variants_introduced=variants,
        bottlenecks=bottlenecks,
        canonical_evolution_events=list(model.canonical_evolution_events),
        hybrid_compatibility=hybrid)
    _RUNS[run_id] = result
    _LATEST_RUN_ID = run_id
    return result


def get_run(run_id: str | None = None) -> PopulationRunResult | None:
    """Latest run by default."""
    if run_id is None:
        run_id = _LATEST_RUN_ID
    if run_id is None:
        return None
    return _RUNS.get(run_id)


def list_runs() -> list[str]:
    return list(_RUNS)


# -- persistence hooks (automation layer, additive) --------------------
def export_runs() -> dict[str, Any]:
    """Serialize the in-memory run registry for durable storage."""
    return {
        "latest_run_id": _LATEST_RUN_ID,
        "runs": {run_id: result.model_dump(mode="json")
                 for run_id, result in _RUNS.items()},
    }


def import_runs(data: dict[str, Any]) -> int:
    """Restore exported runs into the registry. Returns count restored.

    Existing in-process runs win on id collision (a live run in this
    container is newer than the persisted snapshot)."""
    global _LATEST_RUN_ID
    if not isinstance(data, dict):
        return 0
    restored = 0
    for run_id, raw in (data.get("runs") or {}).items():
        if run_id in _RUNS or not isinstance(raw, dict):
            continue
        try:
            _RUNS[str(run_id)] = PopulationRunResult.model_validate(raw)
            restored += 1
        except Exception:
            continue
    latest = data.get("latest_run_id")
    if _LATEST_RUN_ID is None and latest in _RUNS:
        _LATEST_RUN_ID = str(latest)
    return restored
