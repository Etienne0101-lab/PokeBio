"""Population API (M3, /api/v1/population/).

Read endpoints compute from the latest population run's stored
result (or the global pedigree when no run has been stored);
the simulation endpoint runs a multi-generation experiment and
stores it. Population statistics are measurements — nothing here
feeds back into a run, selects, culls, or breeds. The
WorldForge-native simulation endpoint is DEFERRED to a gated
follow-on (see docs/EVOLUTION_M3.md); 2D demes only in M3.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from ..genetics.models import LOCI
from ..genetics.pedigree import PEDIGREE
from . import runs as _runs
from .drift import (drift_report, drift_variance_across_replicates,
                    effective_size_from_pedigree,
                    simulate_drift_replicates, wright_fisher_variance)
from .frequencies import all_frequency_series, demes_in_records
from .geneflow import fst_report, migration_matrix_from_events
from .divergence import divergence_from_records, hybrid_compatibility
from .models import Deme
from .selection import (CONTROLLED_H2, energy_trait_selection_report,
                        selection_responses)
from .variants import VARIANT_BUDGET_PER_RUN, VARIANT_EFFECT_RANGE

router = APIRouter(prefix="/population", tags=["population"])


@router.get("")
def population_info() -> dict[str, Any]:
    return {
        "module": "population",
        "milestone": "M3 — Evolution and Speciation",
        "classification": "speculative",
        "demes": "2D habitat zones (climate_zones); WorldForge-native "
                 "spatial layer deferred to a gated follow-on",
        "linkage": "deferred to M3.x — independent assortment in M3",
        "variant_budget_per_run": VARIANT_BUDGET_PER_RUN,
        "variant_effect_range": f"+-{VARIANT_EFFECT_RANGE:.0%}",
        "safety": ("Population statistics are measurements that never "
                   "feed back into a run. No selection, culling, or "
                   "breeder pick lists in this package. A speciation "
                   "candidate is a report only — it never creates a "
                   "species."),
        "endpoints": [
            "GET /population/frequencies",
            "GET /population/selection",
            "GET /population/drift",
            "GET /population/fst",
            "GET /population/divergence/{deme_a}/{deme_b}",
            "POST /population/simulations/living-forest",
            "GET /population/runs/{run_id}",
        ],
        "latest_run": _runs._LATEST_RUN_ID,
    }


def _records_for(run_id: str | None):
    """Records for a run (latest by default); empty list when no
    run has been stored yet — never mock data."""
    run = _runs.get_run(run_id)
    if run is not None:
        return list(PEDIGREE.records.values()), run
    return list(PEDIGREE.records.values()), None


@router.get("/frequencies")
def frequencies(run_id: str | None = None) -> dict[str, Any]:
    run = _runs.get_run(run_id)
    if run is not None:
        return {"run_id": run.run_id,
                "frequencies": {d: {l: s.model_dump()
                                    for l, s in series.items()}
                                for d, series in run.frequency_series.items()}}
    records = list(PEDIGREE.records.values())
    demes = demes_in_records(records) or [""]
    series = all_frequency_series(records, demes=demes)
    return {"run_id": None,
            "frequencies": {d: {l: s.model_dump()
                                for l, s in srs.items()}
                            for d, srs in series.items()}}


@router.get("/selection")
def selection(run_id: str | None = None,
              locus: str | None = None) -> dict[str, Any]:
    records, run = _records_for(run_id)
    if run is not None and run.selection_responses:
        reps = run.selection_responses
    else:
        reps = [s.model_dump() for s in selection_responses(records)]
    if locus:
        reps = [r for r in reps if r["locus"] == locus.upper()]
    return {"run_id": run.run_id if run else None,
            "h2_controlled_cross": CONTROLLED_H2,
            "responses": reps}


@router.get("/drift")
def drift(run_id: str | None = None, locus: str = "THERM",
          n_replicates: int = 8, n_generations: int = 5) -> dict[str, Any]:
    records, run = _records_for(run_id)
    deme = ""
    if run is not None and run.demes:
        deme = run.demes[0].id
    ne, census, kbar = effective_size_from_pedigree(records, 0)
    freqs = simulate_drift_replicates(
        (run.config.species if run else "caterpie"), locus.upper(),
        n_founders=max(census, 8), n_replicates=n_replicates,
        n_generations=n_generations, seed=(run.config.seed if run else 42))
    var_traj = drift_variance_across_replicates(freqs)
    obs = var_traj[-1] if var_traj else 0.0
    rep = drift_report(records, locus.upper(), deme,
                       observed_variance=obs, generations=n_generations)
    return {"run_id": run.run_id if run else None,
            "ne_measured": rep.ne_measured, "census_n": rep.census_n,
            "mean_offspring_kbar": kbar,
            "expected_variance_per_generation":
                rep.expected_variance_per_generation,
            "observed_variance_across_replicates": rep.observed_variance,
            "ratio_observed_expected": rep.ratio_observed_expected,
            "within_band": rep.within_band,
            "variance_trajectory": [round(v, 6) for v in var_traj]}


@router.get("/fst")
def fst(run_id: str | None = None, deme_a: str | None = None,
        deme_b: str | None = None) -> dict[str, Any]:
    records, run = _records_for(run_id)
    demes = [d.id for d in run.demes] if run is not None and run.demes \
        else demes_in_records(records)
    if len(demes) < 2:
        return {"run_id": run.run_id if run else None,
                "fst": None,
                "note": "FST needs two demes — run a split simulation first."}
    a = deme_a or demes[0]
    b = deme_b or demes[1]
    rep = fst_report(records, a, b)
    return {"run_id": run.run_id if run else None, **rep.model_dump()}


@router.get("/divergence/{deme_a}/{deme_b}")
def divergence(deme_a: str, deme_b: str, run_id: str | None = None
               ) -> dict[str, Any]:
    records, run = _records_for(run_id)
    if run is not None:
        for rep in run.divergence:
            if rep.deme_a == deme_a and rep.deme_b == deme_b:
                return {"run_id": run.run_id, **rep.model_dump()}
    rep = divergence_from_records(
        records, deme_a, deme_b,
        generations_since_split=max((r.generation for r in records), default=0))
    return {"run_id": run.run_id if run else None, **rep.model_dump()}


@router.get("/g-m3-0")
def g_m3_0(run_id: str | None = None, locus: str = "METAB") -> dict[str, Any]:
    """The G-M3-0 energy-trait selection measurement (forest
    METAB/RECOV deviation, pathway named by measurement). The
    20-trial permutation null is computed and supplied, because
    the variance_calibration verdict is defined by it — without
    the null the pathway is (correctly) 'unresolved'."""
    from .selection import permutation_null_check
    records, run = _records_for(run_id)
    null = permutation_null_check(records, locus.upper(), n_trials=20)
    rep = energy_trait_selection_report(records, locus.upper(),
                                        permutation=null)
    return {"run_id": run.run_id if run else None, **rep.model_dump()}


@router.post("/simulations/living-forest")
def simulate_living_forest(payload: dict[str, Any]) -> dict[str, Any]:
    """Multi-generation forest run with the population layer on.
    Body: PopulationRunConfig fields. Deterministic per seed.
    A run with > 3000 steps is rejected (long runs belong in the
    test harness, not the API)."""
    steps = int(payload.get("steps", 600))
    if steps > 3000:
        raise HTTPException(status_code=400,
                            detail="steps > 3000: run long experiments "
                                   "in the test harness, not the API")
    config = _runs.PopulationRunConfig(**payload)
    result = _runs.run_population(config)
    return result.model_dump()


@router.get("/runs/{run_id}")
def get_run_endpoint(run_id: str) -> dict[str, Any]:
    run = _runs.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"no run {run_id}")
    return run.model_dump()


@router.get("/runs")
def list_runs_endpoint() -> dict[str, Any]:
    return {"runs": _runs.list_runs(), "latest": _runs._LATEST_RUN_ID}
