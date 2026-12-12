"""Social learning / cultural transmission (PPIL 1.1).

An observer's emergent traits and disposition move toward a companion
model's, scaled by the observer's sociability + empathy and by its
attachment to the model when a relationship exists. A trait can spread
through a group without breeding — cultural transmission alongside
heredity. Core traits and temperament never move; what spreads is
expressed emergent behaviour and current disposition.

Deterministic given inputs (no RNG). Unknown emergent labels seen on
the model are registered as governed candidates (source=
"social_learning") so transmission also builds promotion evidence.
"""
from __future__ import annotations

from typing import Any

from ..models.trait_registry import REGISTRY, TraitRegistry
from ..models.traits import IndividualPersonality

# Below this expressed value a newly copied trait is not recorded as
# expressed (avoids dust-level trait spam from weak observation).
ACQUISITION_FLOOR = 0.05


def _clamp(v: float) -> float:
    return round(max(0.0, min(1.0, v)), 4)


def learning_factor(observer: IndividualPersonality,
                    model: IndividualPersonality,
                    strength: float = 0.5) -> float:
    """How much of the gap to the model one observation closes.

    strength (caller-set exposure, 0..1) x social receptivity
    (mean of sociability and empathy, floored so even a shy observer
    learns a little) x attachment gate (0.5 with no relationship,
    up to 1.0 at full attachment)."""
    receptivity = 0.25 + 0.75 * (
        observer.traits["sociability"] + observer.traits["empathy"]) / 2
    rel = observer.attachments.get(model.individual_id)
    attachment_gate = 0.5 + 0.5 * (rel.attachment if rel else 0.0)
    return round(max(0.0, min(1.0, strength)) * receptivity
                 * attachment_gate, 4)


def learn_from_companion(observer: IndividualPersonality,
                         model: IndividualPersonality,
                         strength: float = 0.5,
                         registry: TraitRegistry | None = None
                         ) -> dict[str, Any]:
    """One social-learning step. Returns the updated observer (a copy;
    the input is not mutated) plus a change summary."""
    registry = registry if registry is not None else REGISTRY
    factor = learning_factor(observer, model, strength)
    updated = observer.model_copy(deep=True)
    acquired: list[str] = []
    shifted: dict[str, dict[str, float]] = {}

    for name, model_value in sorted(model.emergent_traits.items()):
        before = updated.emergent_traits.get(name)
        base = before if before is not None else 0.0
        after = _clamp(base + (model_value - base) * factor)
        if before is None and after < ACQUISITION_FLOOR:
            continue
        updated.emergent_traits[name] = after
        shifted[name] = {"before": before if before is not None else 0.0,
                         "after": after, "model": model_value}
        if before is None:
            acquired.append(name)
            registry.register_candidate(
                name, source="social_learning",
                context=f"{updated.individual_id} observed "
                        f"{model.individual_id}",
                species=updated.species)

    disposition_before = dict(updated.disposition)
    for key, model_value in model.disposition.items():
        if key in updated.disposition:
            updated.disposition[key] = _clamp(
                updated.disposition[key]
                + (model_value - updated.disposition[key]) * factor)

    return {"individual": updated, "factor": factor,
            "acquired_traits": acquired, "emergent_shifted": shifted,
            "disposition_before": disposition_before,
            "disposition_after": dict(updated.disposition),
            "traits_unchanged": updated.traits == observer.traits}
