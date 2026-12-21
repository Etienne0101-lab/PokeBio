"""Species-independent ecological relations.

The base simulation never hard-codes which species eat or compete
with which. Relations come from, in order:

1. explicit profile data (``ecology.prey`` / ``ecology.competitors``);
2. curated profile-layer data (``backend/data/ecology_relations.json``)
   for known species — replaceable without touching code;
3. generic derivation from profile traits for any other species:
   a declared carnivore/omnivore diet plus a mass advantage and
   shared habitat implies potential prey; a shared declared diet
   plus shared habitat implies competition.

A novel species therefore participates fully by supplying a profile;
no core code change is required. Derivation is conservative: species
with no declared diet get no derived relations, so existing curated
dynamics are unchanged.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_DATA = Path(__file__).resolve().parents[2] / "data" / "ecology_relations.json"


def _curated() -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    try:
        raw = json.loads(_DATA.read_text())
    except Exception:
        return {}, {}
    pred = {k.lower(): {str(x).lower() for x in v}
            for k, v in (raw.get("predator_prey") or {}).items()}
    comp = {k.lower(): {str(x).lower() for x in v}
            for k, v in (raw.get("competition") or {}).items()}
    return pred, comp


CURATED_PREDATOR_PREY, CURATED_COMPETITION = _curated()

_PREDATORY_DIETS = {"carnivore", "omnivore", "insectivore", "piscivore"}


def _ecology(profile: Any) -> dict[str, Any]:
    eco = getattr(profile, "ecology", None)
    return eco if isinstance(eco, dict) else {}


def _mass(profile: Any) -> float:
    cd = getattr(profile, "canonical_data", None)
    return float(getattr(cd, "weight_kg", 0.0) or 0.0)


def _habitat_key(profile: Any) -> str:
    hab = getattr(profile, "habitat", None)
    return str(getattr(hab, "biome", "") or "").lower()


def derive_relations(
    profiles: dict[str, Any],
) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """(predator_prey, competition) for the given species profiles."""
    pred: dict[str, set[str]] = {k: set(v) for k, v in
                                 CURATED_PREDATOR_PREY.items()}
    comp: dict[str, set[str]] = {k: set(v) for k, v in
                                 CURATED_COMPETITION.items()}
    names = {str(k).lower(): v for k, v in profiles.items()}
    for name, profile in names.items():
        eco = _ecology(profile)
        for prey in eco.get("prey") or []:
            pred.setdefault(name, set()).add(str(prey).lower())
        for rival in eco.get("competitors") or []:
            comp.setdefault(name, set()).add(str(rival).lower())
    for name, profile in names.items():
        eco = _ecology(profile)
        diet = str(eco.get("diet") or "").lower()
        if not diet:
            continue
        for other_name, other in names.items():
            if other_name == name:
                continue
            same_habitat = (_habitat_key(profile)
                            and _habitat_key(profile) == _habitat_key(other))
            if not same_habitat:
                continue
            if diet in _PREDATORY_DIETS and _mass(profile) >= 2.0 * max(
                    _mass(other), 0.01):
                # Explicit/curated relations already added above; a
                # declared diet is profile data, so derivation is
                # species-independent.
                pred.setdefault(name, set()).add(other_name)
            other_diet = str(_ecology(other).get("diet") or "").lower()
            if other_diet and other_diet == diet:
                comp.setdefault(name, set()).add(other_name)
    return pred, comp


def is_predator_of(predator_profile: Any, prey_profile: Any,
                   predator_species: str, prey_species: str) -> bool:
    pred, _ = derive_relations({predator_species: predator_profile,
                                prey_species: prey_profile})
    return prey_species.lower() in pred.get(predator_species.lower(), set())
