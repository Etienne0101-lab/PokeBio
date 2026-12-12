"""Canonical-evolution personality carry (PPIL 1.2).

Closes the PPIL 1.1 limit: personality identity preservation across
canonical evolution was documented but not wired.

Canonical evolution is a lifecycle event for the SAME organism (M3
Part B): identity and lineage are preserved, the species stage
changes. Personality follows the organism:

- individual_id, seed/index, parent_ids: unchanged (memory records
  keyed by individual_id therefore carry automatically).
- emergent_traits, adaptation_pressure, disposition, preferences,
  attachments, inhibition, mood, experience_count: retained exactly —
  acquired adaptation and learned tendencies are the individual's,
  not the species stage's.
- core traits: shifted partway toward the evolved species' kernel
  baseline (KERNEL_SHIFT of the gap). The individual remains itself,
  expressed through a new species baseline — neither a reset to the
  new kernel nor frozen in the old stage. Reactivity/recovery shift
  likewise toward the new kernel's emotional characteristics.
- temperament: retained, with an evolution_history entry appended.
- If the target species has no kernel (outside Gen 1 coverage), core
  traits are retained unchanged and the summary says so.

Wiring: canonical_evolution/evolution.py calls this lazily when a
personality is present (facts["personality"] for the API record path,
agent.personality for live agents). With no personality attached,
evolution behaviour is byte-identical to before.
"""
from __future__ import annotations

from typing import Any

from ..models.traits import TRAITS, IndividualPersonality
from ..synthesis.kernels import get_kernel

# Fraction of the gap to the evolved species' kernel baseline that
# core traits move on evolution. Model parameter, not canon.
KERNEL_SHIFT = 0.35


def _clamp(v: float) -> float:
    return round(max(0.02, min(0.98, v)), 4)


def carry_personality_through_evolution(
        individual: IndividualPersonality,
        target_species: str) -> dict[str, Any]:
    """Carry one individual's personality across canonical evolution.

    Returns {"individual": carried, "summary": {...}}. The input is
    not mutated."""
    target = target_species.lower()
    carried = individual.model_copy(deep=True)
    from_species = carried.species
    kernel = get_kernel(target)
    traits_before = dict(carried.traits)
    if kernel is not None:
        carried.traits = {
            t: _clamp(carried.traits[t]
                      + KERNEL_SHIFT
                      * (kernel.baseline_traits[t] - carried.traits[t]))
            for t in TRAITS}
        emo = kernel.emotional_characteristics
        carried.reactivity = _clamp(
            carried.reactivity
            + KERNEL_SHIFT * (emo.reactivity - carried.reactivity))
        carried.recovery = _clamp(
            carried.recovery
            + KERNEL_SHIFT * (emo.recovery - carried.recovery))
    carried.species = target
    history = list(carried.temperament.get("evolution_history", []))
    history.append({"from_species": from_species, "to_species": target,
                    "kernel_shift": KERNEL_SHIFT if kernel else 0.0})
    carried.temperament = {**carried.temperament,
                           "evolution_history": history}
    summary = {
        "individual_id": carried.individual_id,
        "from_species": from_species,
        "to_species": target,
        "identity_preserved": True,
        "memory_key": carried.individual_id,
        "kernel_found": kernel is not None,
        "kernel_shift": KERNEL_SHIFT if kernel else 0.0,
        "traits_before": traits_before,
        "traits_after": dict(carried.traits),
        "emergent_traits_retained": dict(carried.emergent_traits),
        "disposition_retained": dict(carried.disposition),
        "experience_count_retained": carried.experience_count,
        "classification": "evidence_derived_model_parameters_not_canon",
    }
    return {"individual": carried, "summary": summary}
