"""UORIE M1 — 3D model registry service (Gen 1, 151 species).

Licence policy (non-negotiable, same as official artwork): the 3D models
are Nintendo / Creatures / GAME FREAK IP; the source repository's MIT
licence covers its software only. Models are loaded by URL at runtime
only — never downloaded, bundled, or redistributed by PokeBio. Registry
entries carry licence_class="development_only_url_load" with source and
provenance. See docs/UORIE.md.

The manifest itself lives in backend/data/model_registry.json and is
built by backend/scripts/probe_model_registry.py (range-request probe of
GLB header + JSON chunk only; no model binaries are stored).
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
REGISTRY_FILE = DATA_DIR / "model_registry.json"

LICENCE_CLASS = "development_only_url_load"
MODEL_SOURCE = "Pokemon-3D-api/assets"
MODEL_URL_PRIMARY = ("https://cdn.jsdelivr.net/gh/Pokemon-3D-api/assets@main"
                     "/models/opt/regular/{dex}.glb")
MODEL_URL_FALLBACK = ("https://raw.githubusercontent.com/Pokemon-3D-api"
                      "/assets/main/models/opt/regular/{dex}.glb")

LOCOMOTION_FAMILIES = (
    "bipedal", "quadrupedal", "avian", "serpentine", "aquatic",
    "insectoid", "plant", "floating", "multilimbed", "amorphous",
)

# ---------------------------------------------------------------------------
# Locomotion classification
#
# Primary family is curated per species (body plan is not reliably
# derivable from type alone: Charizard is fire/flying but bipedal,
# Gyarados is water/flying but aquatic). A rule-based classifier over
# types/habitat/ecology is kept as the fallback for species beyond
# Gen 1 and as a cross-check; provenance records which path produced
# each assignment.
# ---------------------------------------------------------------------------

_PRIMARY: dict[str, tuple[int, ...]] = {
    "bipedal": (4, 5, 6, 7, 8, 9, 25, 26, 27, 28, 31, 34, 35, 36, 39, 40, 94, 137,
                54, 55, 56, 57, 61, 62, 63, 64, 65, 66, 67, 68, 76, 80,
                96, 97, 104, 105, 106, 107, 108, 112, 113, 115, 122, 124,
                125, 126, 141, 143, 149, 150),
    "quadrupedal": (1, 2, 3, 19, 20, 29, 30, 32, 33, 37, 38, 52, 53, 58,
                    59, 77, 78, 79, 111, 128, 133, 134, 135, 136),
    "avian": (16, 17, 18, 21, 22, 41, 42, 83, 84, 85, 142, 144, 145, 146),
    "serpentine": (23, 24, 50, 51, 95, 147, 148),
    "aquatic": (60, 86, 87, 90, 91, 116, 117, 118, 119, 129, 130, 131),
    "insectoid": (10, 11, 12, 13, 14, 15, 46, 47, 48, 49, 123, 127),
    "plant": (43, 44, 45, 69, 70, 71, 102, 103, 114),
    "floating": (74, 81, 82, 92, 93, 109, 110, 151),  # gengar/porygon: legged, grounded (2026-12-20)
    "multilimbed": (72, 73, 75, 98, 99, 120, 121, 138, 139, 140),
    "amorphous": (88, 89, 100, 101, 132),
}

_SECONDARY: dict[int, str] = {
    1: "plant", 2: "plant", 3: "plant", 6: "avian",
    7: "aquatic", 8: "aquatic", 9: "aquatic",
    12: "avian", 15: "avian", 27: "quadrupedal", 28: "quadrupedal",
    46: "plant", 47: "plant", 54: "aquatic", 55: "aquatic",
    61: "aquatic", 62: "aquatic", 63: "floating", 68: "multilimbed",
    72: "aquatic", 73: "aquatic", 74: "multilimbed", 75: "quadrupedal",
    79: "aquatic", 80: "aquatic", 94: "floating",
    98: "aquatic", 99: "aquatic", 102: "floating", 103: "bipedal",
    114: "multilimbed", 120: "aquatic", 121: "aquatic",
    123: "bipedal", 127: "bipedal", 130: "serpentine",
    134: "aquatic", 138: "aquatic", 139: "aquatic", 140: "aquatic",
    141: "multilimbed", 143: "quadrupedal",
    147: "aquatic", 148: "aquatic", 149: "avian", 151: "bipedal",
}

# Body plans where the family assignment is genuinely debatable.
_LOW_CONFIDENCE = {50, 51, 63, 74, 75, 100, 101, 102, 137, 151}

_CURATED_PRIMARY: dict[int, str] = {
    dex: family for family, dexes in _PRIMARY.items() for dex in dexes
}
assert len(_CURATED_PRIMARY) == 151, len(_CURATED_PRIMARY)
assert set(_CURATED_PRIMARY) == set(range(1, 152))


def classify_by_rules(types: list[str], habitat: Optional[str],
                      ecology: Optional[dict] = None) -> tuple[str, Optional[str], float]:
    """Rule fallback from types/habitat/ecology (future generations)."""
    t = set(types or [])
    ecology = ecology or {}
    if "bug" in t:
        return "insectoid", ("avian" if "flying" in t else None), 0.7
    if "flying" in t and "water" not in t:
        return "avian", None, 0.7
    if ecology.get("aquatic") or "water" in t or habitat == "sea":
        return "aquatic", ("serpentine" if "dragon" in t else None), 0.65
    if "grass" in t or ecology.get("photosynthetic"):
        return "plant", None, 0.6
    if "ghost" in t:
        return "floating", None, 0.7
    if "dragon" in t:
        return "serpentine", None, 0.55
    if "fighting" in t:
        return "bipedal", None, 0.7
    return "bipedal", None, 0.4


def classify_locomotion(dex: int, types: list[str],
                        habitat: Optional[str] = None,
                        ecology: Optional[dict] = None) -> dict[str, Any]:
    """Locomotion assignment with provenance + confidence."""
    if dex in _CURATED_PRIMARY:
        return {
            "family": _CURATED_PRIMARY[dex],
            "secondary_family": _SECONDARY.get(dex),
            "provenance": "curated_body_plan",
            "confidence": 0.6 if dex in _LOW_CONFIDENCE else 0.9,
        }
    family, secondary, confidence = classify_by_rules(types, habitat, ecology)
    return {"family": family, "secondary_family": secondary,
            "provenance": "rule_based_types_habitat_ecology",
            "confidence": confidence}


# ---------------------------------------------------------------------------
# Derived manifest fields
# ---------------------------------------------------------------------------

_FAMILY_CAPABILITIES: dict[str, tuple[str, ...]] = {
    "bipedal": ("walk", "run", "jump", "climb", "interact"),
    "quadrupedal": ("walk", "run", "jump"),
    "avian": ("walk", "fly", "land", "perch"),
    "serpentine": ("slither", "climb"),
    "aquatic": ("swim", "dive", "surface"),
    "insectoid": ("crawl", "climb"),
    "plant": ("sway", "root"),
    "floating": ("hover", "drift"),
    "multilimbed": ("crawl", "climb", "grasp"),
    "amorphous": ("deform", "ooze"),
}

# (vision_m, hearing_m, smell_m) family defaults, scaled by body size.
_FAMILY_SENSORY: dict[str, tuple[float, float, float]] = {
    "bipedal": (30, 25, 15), "quadrupedal": (35, 30, 40),
    "avian": (80, 30, 10), "serpentine": (15, 10, 35),
    "aquatic": (25, 20, 20), "insectoid": (20, 15, 45),
    "plant": (5, 5, 10), "floating": (25, 20, 10),
    "multilimbed": (20, 15, 30), "amorphous": (10, 10, 20),
}

_BURROWERS = {27, 28, 50, 51}


def interaction_capabilities(dex: int, family: str,
                             secondary: Optional[str],
                             types: list[str]) -> list[str]:
    caps = list(_FAMILY_CAPABILITIES[family])
    if secondary == "aquatic" and "swim" not in caps:
        caps += ["swim", "dive", "surface"]
    if secondary == "avian" and "fly" not in caps:
        caps += ["fly", "land"]
    if secondary == "bipedal" and "walk" not in caps:
        caps += ["walk", "interact"]
    if secondary == "multilimbed" and "grasp" not in caps:
        caps += ["grasp"]
    if dex in _BURROWERS:
        caps.append("burrow")
    return caps


def sensory_profile(family: str, height_m: float, types: list[str],
                    communication_channels: Optional[list[str]] = None) -> dict[str, Any]:
    vision, hearing, smell = _FAMILY_SENSORY[family]
    scale = min(2.5, max(0.5, math.sqrt(max(height_m, 0.05) / 0.5)))
    extra: list[str] = []
    if "electric" in types:
        extra.append("electroreception")
    if "psychic" in types:
        extra.append("extrasensory_speculative")
    return {
        "vision_m": round(vision * scale, 1),
        "hearing_m": round(hearing * scale, 1),
        "smell_m": round(smell * scale, 1),
        "extra_channels": extra,
        "communication_channels": communication_channels or [],
        "provenance": "family_default_scaled_by_height",
    }


def collider_profile(family: str, height_m: float) -> dict[str, Any]:
    factor = 0.18 if family in ("serpentine", "aquatic") else 0.35
    profile: dict[str, Any] = {
        "shape": "capsule",
        "radius_m": round(min(2.5, max(0.12, height_m * factor)), 3),
        "height_m": height_m,
        "provenance": "derived_from_canonical_height",
    }
    if family in ("serpentine", "aquatic"):
        # Canonical "height" for long-bodied species is body length.
        profile["length_m"] = height_m
    return profile


_CLIP_SEMANTICS = (
    ("idle", "idle"), ("walk", "walk"), ("run", "run"), ("jump", "jump"),
    ("ko", "ko"), ("faint", "ko"), ("fight", "attack"), ("attack", "attack"),
    ("damage", "react"), ("hurt", "react"), ("sleep", "sleep"),
    ("swim", "swim"), ("fly", "fly"), ("land", "land"), ("eat", "feed"),
    ("happy", "social"), ("greet", "social"),
)


def clip_semantic(name: str) -> str:
    lowered = name.lower().rsplit("|", 1)[-1]
    for keyword, semantic in _CLIP_SEMANTICS:
        if keyword in lowered:
            return semantic
    return "unknown"


# ---------------------------------------------------------------------------
# Registry loading / coverage
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def load_registry() -> dict[str, Any]:
    if not REGISTRY_FILE.exists():
        return {"species": [], "coverage": {"total": 0}}
    return json.loads(REGISTRY_FILE.read_text())


def registry_coverage(registry: Optional[dict] = None) -> dict[str, Any]:
    registry = registry if registry is not None else load_registry()
    species = registry.get("species", [])
    by_status: dict[str, int] = {}
    by_family: dict[str, int] = {}
    sizes = []
    for entry in species:
        by_status[entry["animation_status"]] = by_status.get(entry["animation_status"], 0) + 1
        fam = entry["locomotion"]["family"]
        by_family[fam] = by_family.get(fam, 0) + 1
        if entry.get("size_bytes"):
            sizes.append(entry["size_bytes"])
    return {
        "total": len(species),
        "by_animation_status": by_status,
        "by_locomotion_family": by_family,
        "missing": [e["name"] for e in species
                    if e["animation_status"] == "missing"],
        "size_bytes": {
            "min": min(sizes) if sizes else None,
            "max": max(sizes) if sizes else None,
            "mean": round(sum(sizes) / len(sizes)) if sizes else None,
            "total": sum(sizes),
        },
        "licence_class": LICENCE_CLASS,
        "source": MODEL_SOURCE,
    }


def get_species_entry(species: str) -> Optional[dict[str, Any]]:
    key = species.strip().lower()
    for entry in load_registry().get("species", []):
        if entry["name"] == key or str(entry["species_id"]) == key:
            return entry
    return None
