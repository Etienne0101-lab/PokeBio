"""Experience learning: personalities develop through experience.

Acquired changes (disposition, learned preferences, inhibition,
attachment) are kept strictly separate from generated traits and
temperament — a shy individual can learn to approach familiar others
without its underlying sociability trait being rewritten. This is the
seam where breeding/evolution can later connect inherited vs acquired.
"""
from __future__ import annotations

from typing import Any

from ..models.trait_registry import REGISTRY, TraitRegistry
from ..models.traits import Encounter, IndividualPersonality, Relationship
from .dynamics import apply_stimulus

LEARNING_RATE = 0.12

# PPIL 1.1 — adaptation crystallization (Baldwin-effect framing).
# Repeated experience pushing the same disposition accumulates
# adaptation pressure toward an emergent trait. Crossing
# CRYSTALLIZATION_THRESHOLD converts pressure into expressed emergent
# trait value (and registers the label as a governed candidate if new).
# Acquired adaptation lands in emergent_traits + disposition ONLY:
# core traits and temperament are never rewritten by experience.
# Hereditary assimilation happens later, if selection favours carriers
# and offspring inherit the trait (engines/heredity.py).
CRYSTALLIZATION_THRESHOLD = 0.5
CRYSTALLIZATION_STEP = 0.15
# Which emergent label each sustained disposition push pressures toward.
_PRESSURE_TARGETS = {
    "defensiveness": "defensively_reactive",
    "social_openness": "affiliative_openness",
    "exploration_tendency": "novelty_seeking",
}


def _clamp(v: float, lo: float, hi: float) -> float:
    return round(max(lo, min(hi, v)), 4)


def _apply_adaptation_pressure(
        updated: IndividualPersonality, disposition_key: str,
        amount: float, registry: TraitRegistry) -> dict[str, Any] | None:
    """Accumulate pressure; crystallize into emergent expression at the
    threshold. Returns a change record when crystallization occurs."""
    if amount <= 0:
        return None
    label = _PRESSURE_TARGETS[disposition_key]
    pressure = _clamp(
        updated.adaptation_pressure.get(label, 0.0) + amount, 0.0, 1.0)
    if pressure < CRYSTALLIZATION_THRESHOLD:
        updated.adaptation_pressure[label] = pressure
        return None
    # Crystallize: pressure converts to expressed emergent trait value.
    updated.adaptation_pressure[label] = _clamp(
        pressure - CRYSTALLIZATION_THRESHOLD, 0.0, 1.0)
    before = updated.emergent_traits.get(label)
    # First crystallization expresses at 0.5; later ones strengthen.
    updated.emergent_traits[label] = _clamp(
        (before if before is not None else 0.5 - CRYSTALLIZATION_STEP)
        + CRYSTALLIZATION_STEP, 0.0, 1.0)
    definition = registry.register_candidate(
        label, source="experience",
        context=f"sustained {disposition_key} pressure in "
                f"{updated.individual_id}",
        species=updated.species)
    return {"trait": label, "value_before": before,
            "value_after": updated.emergent_traits[label],
            "registry_status": definition.status if definition else None,
            "evidence_count": (definition.evidence_count
                               if definition else None)}


def record_experience(individual: IndividualPersonality, encounter: Encounter,
                      response: str, outcome_valence: float,
                      registry: TraitRegistry | None = None
                      ) -> dict[str, Any]:
    """Record one experience and return the updated individual plus a
    change summary. outcome_valence: -1 (bad) .. +1 (good)."""
    valence = max(-1.0, min(1.0, outcome_valence))
    registry = registry if registry is not None else REGISTRY
    # Adaptability gates how fast experience reshapes disposition.
    lr = LEARNING_RATE * (0.5 + individual.traits["adaptability"])
    updated = individual.model_copy(deep=True)
    before = dict(updated.disposition)
    crystallized: list[dict[str, Any]] = []

    social = encounter.social
    if social:
        updated.disposition["approach_tendency"] = _clamp(
            updated.disposition["approach_tendency"] + lr * valence, 0.0, 1.0)
        updated.disposition["social_openness"] = _clamp(
            updated.disposition["social_openness"] + lr * valence * 0.8, 0.0, 1.0)
        updated.inhibition["unfamiliar_organisms"] = _clamp(
            updated.inhibition["unfamiliar_organisms"] - lr * valence, 0.0, 1.0)
        if valence > 0:
            change = _apply_adaptation_pressure(
                updated, "social_openness", lr * valence * 2.0, registry)
            if change:
                crystallized.append(change)
    updated.disposition["exploration_tendency"] = _clamp(
        updated.disposition["exploration_tendency"]
        + lr * valence * encounter.novelty, 0.0, 1.0)
    if valence > 0 and encounter.novelty >= 0.5:
        change = _apply_adaptation_pressure(
            updated, "exploration_tendency",
            lr * valence * encounter.novelty * 2.0, registry)
        if change:
            crystallized.append(change)
    if valence < 0:
        updated.disposition["defensiveness"] = _clamp(
            updated.disposition["defensiveness"] - lr * valence * 0.7, 0.0, 1.0)
        change = _apply_adaptation_pressure(
            updated, "defensiveness", lr * -valence * 2.0, registry)
        if change:
            crystallized.append(change)

    key = encounter.kind
    updated.preferences[key] = _clamp(
        updated.preferences.get(key, 0.0) + lr * valence, -1.0, 1.0)
    if social:
        updated.preferences["social"] = _clamp(
            updated.preferences.get("social", 0.0) + lr * valence * 0.8, -1.0, 1.0)

    relationship = None
    if encounter.target_id:
        rel = updated.attachments.get(encounter.target_id) or Relationship(
            target_id=encounter.target_id)
        rel.encounters += 1
        rel.familiarity = _clamp(rel.familiarity + 0.2, 0.0, 1.0)
        rel.valence = _clamp(rel.valence + lr * valence, -1.0, 1.0)
        rel.trust = _clamp(rel.trust + lr * valence, 0.0, 1.0)
        capacity = float(updated.temperament.get("attachment_capacity", 0.5))
        if valence > 0:
            rel.attachment = _clamp(
                rel.attachment + lr * valence * capacity, 0.0, 1.0)
        updated.attachments[encounter.target_id] = rel
        relationship = rel.model_dump()

    mood_deltas = ({"happiness": 0.3 * valence, "trust": 0.25 * valence,
                    "affection": 0.2 * valence} if valence >= 0 else
                   {"fear": -0.35 * valence, "anxiety": -0.3 * valence,
                    "sadness": -0.2 * valence})
    updated = apply_stimulus(updated, mood_deltas)
    updated.experience_count += 1
    return {"individual": updated, "response": response,
            "outcome_valence": valence,
            "disposition_before": before,
            "disposition_after": dict(updated.disposition),
            "relationship": relationship,
            "adaptation": {
                "pressure": dict(updated.adaptation_pressure),
                "crystallized": crystallized,
                "emergent_traits": dict(updated.emergent_traits)},
            "traits_unchanged": updated.traits == individual.traits}
