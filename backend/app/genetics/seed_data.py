"""Founder allele-frequency seed data (Milestone 2).

Per-species frequencies for the uppercase allele at each locus,
loaded from data/genetic_seed_data.json. Default p = 0.5 (no skew).
These are SEED VALUES with provenance for the analytical model —
not measured Pokémon genetics (none exists). Every row is labelled
speculative. Self-contained: this module imports nothing from
backend/app/evolution (the genetics package must not create an
import cycle with the evolution package that depends on it).
"""
from __future__ import annotations

import json
import os
from typing import Any

_DATA_PATH = os.path.join(os.path.dirname(__file__), "data",
                          "genetic_seed_data.json")

_DEFAULT_P = 0.5


def _load() -> dict[str, Any]:
    try:
        with open(_DATA_PATH, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"species": {}}


_DATA = _load()


def allele_frequency(species: str, locus: str) -> float:
    """Frequency of the uppercase allele at this locus for this
    species' founder population. Default 0.5."""
    row = _DATA.get("species", {}).get(species.lower(), {})
    p = row.get(locus, _DEFAULT_P)
    return max(0.0, min(1.0, float(p)))


def all_species_frequencies() -> dict[str, dict[str, float]]:
    return {s: dict(row) for s, row in _DATA.get("species", {}).items()}


def seed_data_info() -> dict[str, Any]:
    return {"note": _DATA.get("note", ""),
            "sources": _DATA.get("sources", []),
            "classification": _DATA.get("classification", "speculative"),
            "species": all_species_frequencies()}
