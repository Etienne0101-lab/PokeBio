"""PUCP species signal repertoires (layer 2).

Derived for all 151 Gen-1 species from the model registry
(locomotion family, types, sensory profile) with curated overrides
for the demo species. Every entry carries provenance + confidence and
is labelled a simulation mechanism, not canon.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

_DATA = Path(__file__).resolve().parents[2] / "data" / "model_registry.json"

FAMILY_MODALITIES: dict[str, list[str]] = {
    "bipedal": ["vocalization", "posture", "body_movement"],
    "quadrupedal": ["vocalization", "posture", "body_movement"],
    "avian": ["vocalization", "wing_display", "flight_pattern"],
    "serpentine": ["body_movement", "posture", "chemical"],
    "aquatic": ["acoustic", "aquatic_movement", "posture"],
    "insectoid": ["body_movement", "wing_display", "chemical"],
    "plant": ["visual_display", "chemical", "body_movement"],
    "floating": ["visual_display", "body_movement", "acoustic"],
    "multilimbed": ["body_movement", "posture", "chemical"],
    "amorphous": ["body_movement", "visual_display", "chemical"],
}

TYPE_MODALITIES: dict[str, list[str]] = {
    "electric": ["electrical"],
    "water": ["aquatic_movement", "acoustic"],
    "flying": ["wing_display", "flight_pattern"],
    "grass": ["visual_display", "chemical"],
    "poison": ["chemical"],
    "psychic": ["visual_display"],
    "ghost": ["visual_display", "acoustic"],
    "fire": ["visual_display"],
    "ice": ["visual_display"],
    "bug": ["wing_display", "chemical"],
}

# Modality -> sense a receiver needs to perceive it.
MODALITY_SENSE: dict[str, str] = {
    "vocalization": "hearing", "acoustic": "hearing",
    "posture": "vision", "body_movement": "vision",
    "visual_display": "vision", "wing_display": "vision",
    "flight_pattern": "vision", "aquatic_movement": "vision",
    "electrical": "electroreception", "chemical": "smell",
}

CURATED: dict[str, dict[str, Any]] = {
    "pikachu": {"modalities": ["vocalization", "posture", "body_movement",
                               "electrical"], "confidence": 0.85},
    "bulbasaur": {"modalities": ["vocalization", "posture", "body_movement",
                                 "visual_display"], "confidence": 0.85},
    "pidgeotto": {"modalities": ["vocalization", "wing_display",
                                 "flight_pattern", "posture"],
                  "confidence": 0.85},
    "squirtle": {"modalities": ["vocalization", "posture", "body_movement",
                                "aquatic_movement"], "confidence": 0.85},
    "gyarados": {"modalities": ["acoustic", "aquatic_movement", "posture",
                                "body_movement"], "confidence": 0.85},
}


@lru_cache(maxsize=1)
def _registry() -> dict[str, dict[str, Any]]:
    try:
        data = json.loads(_DATA.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return {str(s.get("name", "")).lower(): s
            for s in data.get("species") or []}


def repertoire_for(species: str) -> dict[str, Any]:
    name = str(species).lower()
    entry = _registry().get(name, {})
    locomotion = entry.get("locomotion") or {}
    family = locomotion.get("family") or "bipedal"
    types = [str(t).lower() for t in entry.get("types") or []]
    sensory = entry.get("sensory") or {}

    if name in CURATED:
        modalities = list(CURATED[name]["modalities"])
        provenance, confidence = "curated_demo_species", CURATED[name]["confidence"]
    else:
        modalities = list(FAMILY_MODALITIES.get(family, ["vocalization",
                                                        "posture"]))
        for t in types:
            for m in TYPE_MODALITIES.get(t, []):
                if m not in modalities:
                    modalities.append(m)
        provenance = "derived_locomotion_types_sensory"
        confidence = 0.55 if entry else 0.3

    senses = {"vision", "hearing", "smell"}
    for channel in sensory.get("extra_channels") or []:
        senses.add(str(channel))
    if "electric" in types:
        senses.add("electroreception")

    return {
        "species": name,
        "species_id": entry.get("species_id"),
        "locomotion_family": family,
        "types": types,
        "modalities": modalities,
        "perception_senses": sorted(senses),
        "sensory": {k: sensory.get(k) for k in
                    ("vision_m", "hearing_m", "smell_m")},
        "provenance": provenance,
        "confidence": confidence,
        "label": "simulation_mechanism_not_canon",
    }


def all_repertoires() -> list[dict[str, Any]]:
    return [repertoire_for(name) for name in sorted(_registry())]
