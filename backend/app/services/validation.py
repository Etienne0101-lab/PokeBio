"""Validation & plausibility scoring (spec §16).

Five explainable categories, each 0..1; no single opaque AI score.
The score is model plausibility, NOT proof the organism could exist.
"""
from __future__ import annotations

from ..models import OrganismProfile, ValidationReport


def validate_organism(profile: OrganismProfile) -> ValidationReport:
    warnings: list[str] = []
    phys = profile.physiology
    params = profile.physiology_params

    # --- physiological coherence --------------------------------------
    phys_score = 1.0
    for field in ("energy", "hunger", "hydration", "fatigue", "stress",
                  "injury", "thermal_stress", "social_need", "reproductive_drive"):
        v = getattr(phys, field)
        if not 0.0 <= v <= 1.0:
            phys_score -= 0.2
            warnings.append(f"physiological variable {field} out of bounds: {v}")
    if params.basal_metabolic_cost < 0 or params.activity_cost < 0:
        phys_score -= 0.2
        warnings.append("negative metabolic cost")
    if params.preferred_temp_c < -20 or params.preferred_temp_c > 60:
        phys_score -= 0.1
        warnings.append("preferred temperature outside plausible biological range")
    if phys.energy < 0.15:
        warnings.append("organism starts near energy exhaustion")
    phys_score = max(0.0, phys_score)

    # --- evidence support ----------------------------------------------
    if profile.analogues:
        ev = sum(a.evidence_quality for a in profile.analogues) / len(profile.analogues)
        speculative = sum(1 for a in profile.analogues
                          if a.classification.value == "speculative")
        ev_score = max(0.0, ev - 0.1 * speculative / max(len(profile.analogues), 1))
    else:
        ev_score = 0.0
        warnings.append("no biological analogues mapped")
    if any(a.classification.value == "speculative" for a in profile.analogues):
        warnings.append("contains speculative mechanisms — labelled, not established fact")

    # --- behavioural coherence ------------------------------------------
    from .behavior_engine import validate_behavior_tree
    tree_problems = validate_behavior_tree(profile.behavior_tree)
    beh_score = 1.0 if not tree_problems else max(0.0, 1.0 - 0.15 * len(tree_problems))
    warnings += [f"behavior tree: {p}" for p in tree_problems]
    behaviours = {n.name for n in _flatten(profile.behavior_tree)}
    if phys.hunger > 0.6 and "seek_food" not in behaviours:
        beh_score -= 0.1
        warnings.append("hungry organism has no seek_food behavior")

    # --- ecological coherence -------------------------------------------
    eco_score = 1.0
    hab = profile.habitat
    if hab.temperature_c < -30 or hab.temperature_c > 50:
        eco_score -= 0.2
        warnings.append("habitat temperature outside modelled tolerance")
    if profile.ecology.get("aquatic") and hab.water_available < 0.3:
        eco_score -= 0.2
        warnings.append("aquatic organism in a habitat with little water")
    if profile.ecology.get("photosynthetic") and hab.light_level < 0.2:
        eco_score -= 0.2
        warnings.append("photosynthetic organism in low-light habitat")

    # --- canonical consistency -------------------------------------------
    canon_score = 1.0
    c = profile.canonical_data
    if not c.types:
        canon_score -= 0.3
        warnings.append("no canonical types recorded")
    if c.height_m is None or c.weight_kg is None:
        canon_score -= 0.2
        warnings.append("missing canonical height/weight")

    scores = {
        "evidence_support": round(ev_score, 3),
        "physiological_coherence": round(phys_score, 3),
        "behavioral_coherence": round(beh_score, 3),
        "ecological_coherence": round(eco_score, 3),
        "canonical_consistency": round(canon_score, 3),
    }
    overall = round(sum(scores.values()) / len(scores), 3)
    return ValidationReport(
        organism=profile.pokemon,
        scores=scores,
        overall=overall,
        warnings=warnings,
        passed=overall >= 0.6 and not tree_problems,
    )


def _flatten(node):
    yield node
    for child in node.children:
        yield from _flatten(child)


def check_contradictions(profile: OrganismProfile) -> list[str]:
    """Spec §23.3 contradiction detection."""
    out: list[str] = []
    phys, hab, eco = profile.physiology, profile.habitat, profile.ecology
    if eco.get("photosynthetic") and hab.light_level < 0.1:
        out.append("photosynthetic organism receives almost no light")
    if eco.get("aquatic") and hab.water_available < 0.2:
        out.append("aquatic organism lacks a viable water habitat")
    if phys.energy <= 0.0:
        out.append("organism has zero energy — cannot act")
    if abs(phys.temperature_c - profile.physiology_params.preferred_temp_c) \
            > profile.physiology_params.temp_tolerance_c:
        out.append("organism exceeds its modelled thermal tolerance")
    max_cost = profile.physiology_params.basal_metabolic_cost \
        + profile.physiology_params.activity_cost
    if max_cost > 0.5:
        out.append("per-tick metabolic cost exceeds half the energy reserve — unsustainable")
    return out
