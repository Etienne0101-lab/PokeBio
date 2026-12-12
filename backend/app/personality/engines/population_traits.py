"""Population / selection visibility for emergent traits (PPIL 1.1).

Reports only. These functions make emergent-trait frequencies and
selection differentials visible to callers (and, through them, to M3
population dynamics) without modifying any population state, applying
speciation, or touching M3 code. Whether a differential becomes
evolutionary change is the caller's / selection's business; PPIL just
measures honestly.

Fitness may be a list aligned with `individuals` or a dict of
individual_id -> fitness.
"""
from __future__ import annotations

import statistics
from typing import Any

from ..models.traits import TRAITS, IndividualPersonality


def _emergent_labels(individuals: list[IndividualPersonality]
                     ) -> list[str]:
    return sorted({label for ind in individuals
                   for label in ind.emergent_traits})


def emergent_trait_report(
        individuals: list[IndividualPersonality]) -> dict[str, Any]:
    """Per-emergent-trait frequency, mean, and variance across a group.

    Frequency = fraction expressing the trait at all. Mean/variance are
    over expressing individuals; population_mean counts non-expressers
    as 0 so selection can see the trait's overall weight."""
    n = len(individuals)
    report: dict[str, Any] = {}
    for label in _emergent_labels(individuals):
        values = [ind.emergent_traits[label] for ind in individuals
                  if label in ind.emergent_traits]
        report[label] = {
            "expressers": len(values),
            "frequency": round(len(values) / n, 4) if n else 0.0,
            "mean": round(statistics.fmean(values), 4),
            "variance": round(statistics.pvariance(values), 4)
            if len(values) > 1 else 0.0,
            "population_mean": round(sum(values) / n, 4) if n else 0.0,
        }
    return {"population_size": n, "emergent_traits": report,
            "classification":
                "evidence_derived_model_parameters_not_canon"}


def _fitness_list(individuals: list[IndividualPersonality],
                  fitness: list[float] | dict[str, float]) -> list[float]:
    if isinstance(fitness, dict):
        return [float(fitness.get(ind.individual_id, 0.0))
                for ind in individuals]
    if len(fitness) != len(individuals):
        raise ValueError("fitness list must align with individuals")
    return [float(f) for f in fitness]


def selection_differential(
        individuals: list[IndividualPersonality],
        fitness: list[float] | dict[str, float],
        selection_fraction: float = 0.25) -> dict[str, Any]:
    """Mean of the selected (top fitness fraction) minus population
    mean, per emergent trait and per core trait. Positive differential
    = selection currently favours higher expression. Report only."""
    if not individuals:
        return {"population_size": 0, "selected_size": 0,
                "emergent_traits": {}, "core_traits": {}}
    scores = _fitness_list(individuals, fitness)
    ranked = sorted(zip(scores, individuals),
                    key=lambda pair: -pair[0])
    k = max(1, round(len(individuals)
                     * max(0.0, min(1.0, selection_fraction))))
    selected = [ind for _, ind in ranked[:k]]

    def differential(getter) -> dict[str, Any]:
        pop = [getter(ind) for ind in individuals]
        sel = [getter(ind) for ind in selected]
        pop_mean = statistics.fmean(pop)
        sel_mean = statistics.fmean(sel)
        return {"population_mean": round(pop_mean, 4),
                "selected_mean": round(sel_mean, 4),
                "differential": round(sel_mean - pop_mean, 4)}

    return {
        "population_size": len(individuals),
        "selected_size": k,
        "selection_fraction": selection_fraction,
        "emergent_traits": {
            label: differential(
                lambda ind, label=label:
                ind.emergent_traits.get(label, 0.0))
            for label in _emergent_labels(individuals)},
        "core_traits": {
            trait: differential(lambda ind, trait=trait: ind.traits[trait])
            for trait in TRAITS},
        "note": "Report only: no population state was modified and no "
                "speciation or selection was applied.",
    }
