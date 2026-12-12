"""Personality dynamics: mood decay, encounter responses, and the
utility modifier that plugs into the existing behavior engine.

PERSONALITY_ADJUSTED_UTILITY = BASE_UTILITY x PERSONALITY_AFFINITY
    x MOOD_MODIFIER x RELATIONSHIP_MODIFIER x LEARNED_PREFERENCE_MODIFIER

Neutral (exactly x1.0) when no personality is attached, so existing
simulations are bit-identical until an individual opts in. Personality
never overrides hard physiological constraints: instinct behaviors are
unmodified, and exertion behaviors are capped at x1.0 when the organism
is exhausted/injured.
"""
from __future__ import annotations

from typing import Any

from ..models.trait_registry import infer_locus_link
from ..models.traits import EMOTIONS, Encounter, EmotionalState, IndividualPersonality
from ...services.behavior_engine import INSTINCTS

_BASELINE = {e: (0.3 if e == "contentment" else 0.0) for e in EMOTIONS}
_EXERTION = {"play", "explore_territory", "investigate_environment",
             "seek_food", "communicate"}

# Behavior -> trait affinity weights (existing behavior names).
_AFFINITY: dict[str, dict[str, float]] = {
    "play": {"playfulness": 0.7, "sociability": 0.3},
    "communicate": {"sociability": 0.6, "empathy": 0.4},
    "investigate_environment": {"curiosity": 0.7, "courage": 0.3},
    "explore_territory": {"curiosity": 0.4, "courage": 0.3, "persistence": 0.3},
    "seek_food": {"persistence": 0.6, "curiosity": 0.4},
    "seek_water": {"persistence": 0.5, "adaptability": 0.5},
    "recover_energy": {"independence": 0.5, "adaptability": 0.5},
    "seek_shelter": {"independence": 0.6, "adaptability": 0.4},
    "approach": {"sociability": 0.4, "curiosity": 0.3, "courage": 0.3},
    "defend_territory": {"aggression": 0.6, "courage": 0.4},
    "cooperate": {"sociability": 0.5, "empathy": 0.5},
}
_SOCIAL_BEHAVIORS = {"play", "communicate", "approach", "cooperate"}

# PPIL 1.2 — expressed emergent traits modulate behaviour (closing the
# 1.1 limit where they were expressed/transmitted but inert). Known
# labels carry documented response weights; unknown labels fall back
# generically by their M2 locus link (BOLD-linked -> defensive/cautious,
# SOC-linked -> social/approach; unlinked -> no effect). Influence is
# bounded: per-response emergent shift is clamped to +-0.15 and the
# utility factor to 0.85..1.15, so emergent traits tilt choices but
# never dominate core traits, mood, or physiology. Individuals with
# no emergent traits score bit-identically to PPIL 1.1.
EMERGENT_RESPONSE_WEIGHTS: dict[str, dict[str, float]] = {
    "defensively_reactive": {"defensive_display": 0.12,
                             "cautious_assess": 0.06,
                             "approach": -0.04,
                             "enthusiastic_investigate": -0.04,
                             "playful_approach": -0.03},
    "vigilant": {"cautious_assess": 0.08, "observe_from_distance": 0.06,
                 "defensive_display": 0.05, "playful_approach": -0.03},
    "territorial": {"defensive_display": 0.12, "approach": -0.05,
                    "retreat": -0.05},
    "affiliative_openness": {"approach": 0.08, "playful_approach": 0.06,
                             "enthusiastic_investigate": 0.04,
                             "retreat": -0.05, "defensive_display": -0.05},
    "social_bonding": {"approach": 0.07, "playful_approach": 0.05,
                       "retreat": -0.04, "defensive_display": -0.04},
    "nurturing": {"approach": 0.06, "cautious_assess": 0.03,
                  "defensive_display": -0.03},
    "novelty_seeking": {"enthusiastic_investigate": 0.10,
                        "approach": 0.05, "observe_from_distance": 0.03,
                        "retreat": -0.04},
    "playful_disposition": {"playful_approach": 0.10, "approach": 0.04,
                            "defensive_display": -0.04},
}
_EMERGENT_LOCUS_WEIGHTS: dict[str, dict[str, float]] = {
    "BOLD": {"defensive_display": 0.08, "cautious_assess": 0.05,
             "approach": -0.03, "playful_approach": -0.02},
    "SOC": {"approach": 0.07, "playful_approach": 0.05,
            "retreat": -0.04, "defensive_display": -0.04},
}
_EMERGENT_SHIFT_CAP = 0.15

# Emergent label -> behaviour utility weights (existing behaviour names).
EMERGENT_BEHAVIOR_WEIGHTS: dict[str, dict[str, float]] = {
    "defensively_reactive": {"defend_territory": 0.14, "approach": -0.08,
                             "communicate": -0.05, "play": -0.05},
    "vigilant": {"defend_territory": 0.08, "investigate_environment": 0.05,
                 "play": -0.04},
    "territorial": {"defend_territory": 0.14, "explore_territory": 0.05,
                    "approach": -0.06},
    "affiliative_openness": {"communicate": 0.10, "cooperate": 0.10,
                             "play": 0.08, "approach": 0.08},
    "social_bonding": {"communicate": 0.09, "cooperate": 0.09,
                       "approach": 0.06},
    "nurturing": {"cooperate": 0.08, "communicate": 0.05},
    "novelty_seeking": {"investigate_environment": 0.12,
                        "explore_territory": 0.10},
    "playful_disposition": {"play": 0.12, "communicate": 0.05},
}
_EMERGENT_LOCUS_BEHAVIOR: dict[str, dict[str, float]] = {
    "BOLD": {"defend_territory": 0.10, "approach": -0.04},
    "SOC": {"communicate": 0.08, "cooperate": 0.08, "approach": 0.06,
            "play": 0.05},
}


def emergent_response_shifts(
        individual: IndividualPersonality) -> dict[str, float]:
    """Bounded per-response score shifts from expressed emergent
    traits. Empty dict when the individual expresses none (parity)."""
    if not individual.emergent_traits:
        return {}
    shifts: dict[str, float] = {}
    for label, value in individual.emergent_traits.items():
        weights = EMERGENT_RESPONSE_WEIGHTS.get(label)
        if weights is None:
            locus = infer_locus_link(label)
            weights = _EMERGENT_LOCUS_WEIGHTS.get(locus or "", {})
        for response, weight in weights.items():
            shifts[response] = shifts.get(response, 0.0) + weight * value
    return {r: _clamp(v, -_EMERGENT_SHIFT_CAP, _EMERGENT_SHIFT_CAP)
            for r, v in shifts.items()}


def emergent_utility_factor(individual: IndividualPersonality,
                            behavior: str) -> float:
    """Bounded multiplicative utility factor (0.85..1.15) from
    expressed emergent traits. Exactly 1.0 with none expressed."""
    if not individual.emergent_traits:
        return 1.0
    delta = 0.0
    for label, value in individual.emergent_traits.items():
        weights = EMERGENT_BEHAVIOR_WEIGHTS.get(label)
        if weights is None:
            locus = infer_locus_link(label)
            weights = _EMERGENT_LOCUS_BEHAVIOR.get(locus or "", {})
        delta += weights.get(behavior, 0.0) * value
    return _clamp(1.0 + delta, 0.85, 1.15)


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def decay_mood(mood: EmotionalState, recovery: float,
               steps: int = 1) -> EmotionalState:
    """Mood(t+1) = baseline + (Mood(t)-baseline) x persistence, where
    persistence falls as recovery rises. Resilient individuals settle
    faster; slow-recovery individuals stay aroused longer."""
    persistence = _clamp(1.0 - 0.45 * recovery, 0.05, 0.98)
    intensities = dict(mood.intensities)
    for _ in range(max(0, steps)):
        intensities = {e: round(_BASELINE[e]
                                + (intensities[e] - _BASELINE[e]) * persistence, 4)
                       for e in EMOTIONS}
    return EmotionalState(intensities=intensities)


def apply_stimulus(individual: IndividualPersonality,
                   deltas: dict[str, float]) -> IndividualPersonality:
    """Emotional response = stimulus x reactivity, added to current mood."""
    intensities = dict(individual.mood.intensities)
    for emotion, delta in deltas.items():
        if emotion in intensities:
            intensities[emotion] = round(_clamp(
                intensities[emotion] + delta * individual.reactivity, 0.0, 1.0), 4)
    updated = individual.model_copy(deep=True)
    updated.mood = EmotionalState(intensities=intensities)
    return updated


# Response archetypes as trait prototypes (sociability, curiosity,
# courage, aggression, playfulness, independence). The response is the
# nearest prototype, shifted by context — so different individuals
# genuinely land in different archetypes instead of one dominating.
_PROTOTYPES = {
    "enthusiastic_investigate": (0.90, 0.95, 0.80, 0.30, 0.80, 0.30),
    "playful_approach": (0.80, 0.60, 0.55, 0.15, 0.95, 0.40),
    "approach": (0.85, 0.50, 0.65, 0.20, 0.45, 0.35),
    "cautious_assess": (0.45, 0.65, 0.40, 0.30, 0.35, 0.60),
    "observe_from_distance": (0.25, 0.80, 0.30, 0.15, 0.30, 0.85),
    "defensive_display": (0.25, 0.35, 0.80, 0.90, 0.15, 0.75),
    "retreat": (0.20, 0.25, 0.10, 0.10, 0.15, 0.70),
}
_PROTO_TRAITS = ("sociability", "curiosity", "courage", "aggression",
                 "playfulness", "independence")


def encounter_scores(individual: IndividualPersonality,
                     encounter: Encounter) -> dict[str, float]:
    """Continuous scores per response archetype; the response emerges
    from traits/disposition/mood/inhibition — nothing is hard-coded
    per individual."""
    t = individual.traits
    fear = individual.mood.get("fear") + individual.mood.get("anxiety") * 0.5
    inhib = individual.inhibition.get("unfamiliar_organisms", 0.5)
    fam = encounter.familiarity
    if encounter.target_id and encounter.target_id in individual.attachments:
        fam = max(fam, individual.attachments[encounter.target_id].familiarity)
    threat = encounter.threat_level * (1 - 0.6 * fam)
    pref = individual.preferences.get(encounter.kind, 0.0)
    approach_shift = (0.10 * fam + 0.08 * pref
                      + 0.08 * (individual.disposition["approach_tendency"] - 0.5)
                      - 0.12 * fear - 0.15 * threat - 0.06 * (inhib - 0.5))
    shifts = {
        "enthusiastic_investigate": approach_shift + 0.05 * encounter.novelty,
        "playful_approach": approach_shift,
        "approach": approach_shift,
        "cautious_assess": 0.08 * threat + 0.05 * fear,
        "observe_from_distance": 0.05 * threat + 0.04 * (inhib - 0.5),
        "defensive_display": 0.18 * threat + 0.08 * individual.disposition["defensiveness"],
        "retreat": 0.20 * threat + 0.15 * fear + 0.06 * (inhib - 0.5),
    }
    # PPIL 1.2: expressed emergent traits tilt response scores
    # (bounded; empty for individuals without emergent traits).
    for response, shift in emergent_response_shifts(individual).items():
        shifts[response] = shifts.get(response, 0.0) + shift
    scores = {}
    for response, proto in _PROTOTYPES.items():
        dist = (sum((t[trait] - proto[i]) ** 2
                    for i, trait in enumerate(_PROTO_TRAITS))
                / len(_PROTO_TRAITS)) ** 0.5
        scores[response] = round(1.0 - dist + shifts[response], 4)
    return scores


def respond_to_encounter(individual: IndividualPersonality,
                         encounter: Encounter) -> dict[str, Any]:
    """Present an encounter; return the emergent response and the
    individual with updated mood (disposition learning is separate —
    see experience_learning.record_experience)."""
    scores = encounter_scores(individual, encounter)
    response = max(scores, key=scores.get)
    stimulus = {
        "enthusiastic_investigate": {"excitement": 0.45, "curiosity": 0.4, "happiness": 0.25},
        "playful_approach": {"excitement": 0.35, "happiness": 0.35, "curiosity": 0.2},
        "approach": {"curiosity": 0.25, "trust": 0.15, "happiness": 0.15},
        "cautious_assess": {"curiosity": 0.3, "anxiety": 0.2, "surprise": 0.2},
        "observe_from_distance": {"curiosity": 0.35, "anxiety": 0.1},
        "defensive_display": {"anger": 0.4, "excitement": 0.25, "fear": 0.1},
        "retreat": {"fear": 0.45, "anxiety": 0.35, "surprise": 0.25},
    }[response]
    updated = apply_stimulus(individual, stimulus)
    return {"response": response, "scores": scores, "stimulus": stimulus,
            "individual": updated}


def personality_utility_modifier(
        individual: IndividualPersonality | None, behavior: str,
        target_id: str | None = None,
        physiology: dict[str, float] | None = None) -> dict[str, Any]:
    """Multiplicative modifier breakdown. Exactly 1.0 with no personality
    attached or for instinct behaviors (hard constraints win)."""
    neutral = {"modifier": 1.0, "personality_affinity": 1.0,
               "mood_modifier": 1.0, "relationship_modifier": 1.0,
               "learned_preference_modifier": 1.0,
               "emergent_modifier": 1.0, "behavior": behavior,
               "note": "neutral: no personality attached"}
    if individual is None:
        return neutral
    if behavior in INSTINCTS:
        return {**neutral, "note": "neutral: instinct bypasses personality"}
    weights = _AFFINITY.get(behavior)
    if weights:
        affinity_score = sum(individual.traits[t] * w for t, w in weights.items())
        affinity = 0.6 + 0.8 * affinity_score          # 0.6 .. 1.4
    else:
        affinity = 1.0
    fear = individual.mood.get("fear") + individual.mood.get("anxiety") * 0.5
    excitement = individual.mood.get("excitement")
    if behavior in _SOCIAL_BEHAVIORS or behavior == "investigate_environment":
        mood_mod = _clamp(1.0 - 0.35 * fear + 0.20 * excitement, 0.6, 1.25)
    elif behavior == "recover_energy":
        mood_mod = _clamp(1.0 + 0.25 * fear, 1.0, 1.25)
    else:
        mood_mod = 1.0
    rel_mod = 1.0
    if target_id and target_id in individual.attachments:
        rel = individual.attachments[target_id]
        rel_mod = _clamp(1.0 + 0.3 * rel.attachment * rel.valence
                         + 0.15 * (rel.trust - 0.5), 0.7, 1.35)
    pref = individual.preferences.get(behavior,
                                      individual.preferences.get("social", 0.0)
                                      if behavior in _SOCIAL_BEHAVIORS else 0.0)
    pref_mod = _clamp(1.0 + 0.25 * pref, 0.75, 1.25)
    emergent_mod = emergent_utility_factor(individual, behavior)
    modifier = _clamp(affinity * mood_mod * rel_mod * pref_mod
                      * emergent_mod, 0.4, 1.8)
    note = "personality-adjusted"
    if physiology and behavior in _EXERTION and (
            physiology.get("energy", 1.0) < 0.15
            or physiology.get("injury", 0.0) > 0.7):
        modifier = min(modifier, 1.0)
        note = "capped at 1.0: physiological constraint overrides personality"
    return {"modifier": round(modifier, 4),
            "personality_affinity": round(affinity, 4),
            "mood_modifier": round(mood_mod, 4),
            "relationship_modifier": round(rel_mod, 4),
            "learned_preference_modifier": round(pref_mod, 4),
            "emergent_modifier": round(emergent_mod, 4),
            "behavior": behavior, "note": note}


def adjusted_utility(base_utility: float,
                     individual: IndividualPersonality | None, behavior: str,
                     target_id: str | None = None,
                     physiology: dict[str, float] | None = None) -> dict[str, Any]:
    breakdown = personality_utility_modifier(individual, behavior,
                                             target_id, physiology)
    return {"base_utility": base_utility, **breakdown,
            "adjusted_utility": round(base_utility * breakdown["modifier"], 4)}
