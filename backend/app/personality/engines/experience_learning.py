"""Experience learning: personalities develop through experience.

Acquired changes (disposition, learned preferences, inhibition,
attachment) are kept strictly separate from generated traits and
temperament — a shy individual can learn to approach familiar others
without its underlying sociability trait being rewritten. This is the
seam where breeding/evolution can later connect inherited vs acquired.
"""
from __future__ import annotations

from typing import Any

from ..models.traits import Encounter, IndividualPersonality, Relationship
from .dynamics import apply_stimulus

LEARNING_RATE = 0.12


def _clamp(v: float, lo: float, hi: float) -> float:
    return round(max(lo, min(hi, v)), 4)


def record_experience(individual: IndividualPersonality, encounter: Encounter,
                      response: str, outcome_valence: float) -> dict[str, Any]:
    """Record one experience and return the updated individual plus a
    change summary. outcome_valence: -1 (bad) .. +1 (good)."""
    valence = max(-1.0, min(1.0, outcome_valence))
    # Adaptability gates how fast experience reshapes disposition.
    lr = LEARNING_RATE * (0.5 + individual.traits["adaptability"])
    updated = individual.model_copy(deep=True)
    before = dict(updated.disposition)

    social = encounter.social
    if social:
        updated.disposition["approach_tendency"] = _clamp(
            updated.disposition["approach_tendency"] + lr * valence, 0.0, 1.0)
        updated.disposition["social_openness"] = _clamp(
            updated.disposition["social_openness"] + lr * valence * 0.8, 0.0, 1.0)
        updated.inhibition["unfamiliar_organisms"] = _clamp(
            updated.inhibition["unfamiliar_organisms"] - lr * valence, 0.0, 1.0)
    updated.disposition["exploration_tendency"] = _clamp(
        updated.disposition["exploration_tendency"]
        + lr * valence * encounter.novelty, 0.0, 1.0)
    if valence < 0:
        updated.disposition["defensiveness"] = _clamp(
            updated.disposition["defensiveness"] - lr * valence * 0.7, 0.0, 1.0)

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
            "traits_unchanged": updated.traits == individual.traits}
