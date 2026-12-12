"""Tick-by-tick personality learning inside the simulation (PPIL 1.3).

Stephen's directive (2026-12-12): "some personalities learn tick by
tick" — sim agents with personalities develop continuously from what
actually happens to them each tick (feeding, threat, injury, social
proximity, rest quality, circadian activity outcomes), not only from
discrete API encounters.

Efficiency contract: this is the hot path. One call mutates the
individual IN PLACE with small bounded deltas — no deep copies, no
full encounter construction, no RNG. Cost is a handful of float ops
plus a mood decay over 12 emotions. Significant events only
(|valence| >= threshold, crystallization, threat/injury) are written
to personality memory, which persists via PPIL_DATA_DIR when set.

Learning rules mirror experience_learning.record_experience at tick
scale: disposition / preferences / inhibition / attachment drift,
adaptation pressure accumulates toward emergent traits and
crystallizes through the same governed registry path. Core traits
and temperament are never rewritten.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any

from ..memory.store import PersonalityMemory
from ..models.trait_registry import REGISTRY, TraitRegistry
from ..models.traits import EMOTIONS, IndividualPersonality, Relationship
from .dynamics import _BASELINE
from .experience_learning import _apply_adaptation_pressure

# Per-tick learning rate at adaptability 0.5. Deliberately ~10x
# smaller than a discrete encounter (0.12): hundreds of ticks shape
# disposition gradually and boundedly.
TICK_LEARNING_RATE = 0.012
SIGNIFICANT_VALENCE = 0.5


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return round(max(lo, min(hi, v)), 4)


@dataclass
class TickSignals:
    """What happened to one agent this tick (all optional/defaulted)."""
    behavior: str = ""
    fed: bool = False                # intake succeeded this tick
    drank: bool = False
    hungry: bool = False             # hunger above threshold
    threat: bool = False             # predator/threat nearby
    injured: float = 0.0             # injury delta this tick (>=0)
    social_ids: list[str] = field(default_factory=list)  # nearby conspecifics
    rested: bool = False             # asleep/drowsy/resting behaviour
    rest_quality: float = 0.0        # 0..1, energy recovery while resting
    activity_drive: float = 0.5      # circadian drive 0..1 (1.0 = peak)
    phase: str = ""                  # dawn|day|dusk|night ("" = no cycle)
    explored: bool = False           # investigate/explore behaviour


def learns_this_run(agent_id: str, fraction: float) -> bool:
    """Deterministic 'some personalities' selection: a stable hash
    slice of attached agents learns tick-by-tick. fraction 1.0 = all
    attached agents; 0.0 = none."""
    if fraction >= 1.0:
        return True
    if fraction <= 0.0:
        return False
    bucket = int(hashlib.md5(agent_id.encode()).hexdigest()[:6], 16) % 10000
    return bucket < fraction * 10000


def _decay_mood_in_place(individual: IndividualPersonality) -> None:
    persistence = max(0.05, min(0.98, 1.0 - 0.45 * individual.recovery))
    intensities = individual.mood.intensities
    for emotion in EMOTIONS:
        base = _BASELINE[emotion]
        intensities[emotion] = round(
            base + (intensities[emotion] - base) * persistence, 4)


def apply_tick_learning(
        individual: IndividualPersonality, signals: TickSignals,
        tick: int = 0, registry: TraitRegistry | None = None,
        memory: PersonalityMemory | None = None) -> dict[str, Any]:
    """One tick of learning, in place. Returns a compact summary;
    ``significant`` events are recorded to memory when provided."""
    registry = registry if registry is not None else REGISTRY
    lr = TICK_LEARNING_RATE * (0.5 + individual.traits["adaptability"])
    disposition = individual.disposition
    crystallized: list[dict[str, Any]] = []
    valence = 0.0
    reasons: list[str] = []

    # --- feeding / foraging outcome -----------------------------------
    if signals.fed:
        valence += 0.35
        reasons.append("fed")
        disposition["exploration_tendency"] = _clamp(
            disposition["exploration_tendency"] + lr * 0.6)
        individual.preferences["seek_food"] = _clamp(
            individual.preferences.get("seek_food", 0.0) + lr, -1.0, 1.0)
        change = _apply_adaptation_pressure(
            individual, "exploration_tendency", lr * 0.5, registry)
        if change:
            crystallized.append(change)
    elif signals.hungry and signals.behavior == "seek_food":
        valence -= 0.15
        reasons.append("forage_failed")
        disposition["exploration_tendency"] = _clamp(
            disposition["exploration_tendency"] + lr * 0.3)  # persistence
    if signals.drank:
        valence += 0.15
        reasons.append("drank")

    # --- threat / injury: defensiveness pressure ----------------------
    if signals.threat:
        valence -= 0.45
        reasons.append("threat")
        disposition["defensiveness"] = _clamp(
            disposition["defensiveness"] + lr * 1.4)
        disposition["approach_tendency"] = _clamp(
            disposition["approach_tendency"] - lr * 0.8)
        individual.inhibition["unfamiliar_organisms"] = _clamp(
            individual.inhibition["unfamiliar_organisms"] + lr)
        change = _apply_adaptation_pressure(
            individual, "defensiveness", lr * 0.9, registry)
        if change:
            crystallized.append(change)
    if signals.injured > 0:
        valence -= min(0.6, signals.injured * 2.0)
        reasons.append("injured")
        disposition["defensiveness"] = _clamp(
            disposition["defensiveness"] + lr * 2.0)
        change = _apply_adaptation_pressure(
            individual, "defensiveness", lr * 1.4, registry)
        if change:
            crystallized.append(change)

    # --- social proximity: openness + attachment ----------------------
    if signals.social_ids:
        valence += 0.12
        reasons.append("social")
        disposition["social_openness"] = _clamp(
            disposition["social_openness"] + lr * 0.7)
        disposition["approach_tendency"] = _clamp(
            disposition["approach_tendency"] + lr * 0.4)
        individual.inhibition["unfamiliar_organisms"] = _clamp(
            individual.inhibition["unfamiliar_organisms"] - lr * 0.5)
        change = _apply_adaptation_pressure(
            individual, "social_openness", lr * 0.5, registry)
        if change:
            crystallized.append(change)
        capacity = float(individual.temperament.get(
            "attachment_capacity", 0.5))
        for target_id in signals.social_ids[:3]:  # bounded hot path
            rel = individual.attachments.get(target_id)
            if rel is None:
                rel = Relationship(target_id=target_id)
                individual.attachments[target_id] = rel
            rel.encounters += 1
            rel.familiarity = _clamp(rel.familiarity + 0.02)
            rel.valence = _clamp(rel.valence + lr * 0.5, -1.0, 1.0)
            rel.trust = _clamp(rel.trust + lr * 0.4)
            rel.attachment = _clamp(
                rel.attachment + lr * capacity * 0.6)

    # --- exploration outcome ------------------------------------------
    if signals.explored and not signals.threat:
        valence += 0.08
        disposition["exploration_tendency"] = _clamp(
            disposition["exploration_tendency"] + lr * 0.4)
        individual.inhibition["novel_environments"] = _clamp(
            individual.inhibition["novel_environments"] - lr * 0.4)

    # --- rest quality + circadian alignment ----------------------------
    if signals.rested:
        valence += 0.25 * signals.rest_quality
        if signals.rest_quality > 0.5:
            reasons.append("good_rest")
            individual.preferences["recover_energy"] = _clamp(
                individual.preferences.get("recover_energy", 0.0)
                + lr * 0.5, -1.0, 1.0)
    # Acting in phase with one's chronotype is mildly reinforcing;
    # forced activity far out of phase is mildly aversive. This is
    # how waking routines become learned preferences over time.
    if signals.phase:
        if signals.activity_drive >= 0.7 and not signals.rested:
            valence += 0.05
            key = f"active_{signals.phase}"
            individual.preferences[key] = _clamp(
                individual.preferences.get(key, 0.0) + lr * 0.4, -1.0, 1.0)
        elif signals.activity_drive <= 0.25 and signals.rested:
            valence += 0.05
            key = f"rest_{signals.phase}"
            individual.preferences[key] = _clamp(
                individual.preferences.get(key, 0.0) + lr * 0.4, -1.0, 1.0)

    # --- mood: decay every tick, stimulus from valence -----------------
    _decay_mood_in_place(individual)
    if valence:
        intensities = individual.mood.intensities
        if valence > 0:
            intensities["happiness"] = _clamp(
                intensities["happiness"]
                + 0.05 * valence * individual.reactivity)
            intensities["contentment"] = _clamp(
                intensities["contentment"]
                + 0.04 * valence * individual.reactivity)
        else:
            intensities["fear"] = _clamp(
                intensities["fear"]
                - 0.06 * valence * individual.reactivity)
            intensities["anxiety"] = _clamp(
                intensities["anxiety"]
                - 0.05 * valence * individual.reactivity)

    significant = (abs(valence) >= SIGNIFICANT_VALENCE
                   or bool(crystallized) or signals.injured > 0)
    if significant:
        individual.experience_count += 1
        if memory is not None:
            memory.record(individual.individual_id, {
                "kind": "tick_learning", "tick": tick,
                "valence": round(valence, 4), "reasons": reasons,
                "behavior": signals.behavior, "phase": signals.phase,
                "crystallized": crystallized,
                "disposition": dict(disposition),
                "emergent_traits": dict(individual.emergent_traits)})
    return {"valence": round(valence, 4), "reasons": reasons,
            "significant": significant, "crystallized": crystallized}
