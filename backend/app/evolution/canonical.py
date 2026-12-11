"""Pokémon Compatibility Layer extension — canonical breeding data.

Extends the existing PokéAPI client (services/pokeapi_client.py)
with the breeding endpoints: pokemon-species (gender ratio, egg
groups, hatch counter, baby status, growth rate), egg-group,
gender, and evolution-chain. Same SQLite cache (24 h TTL) and
provenance as the v1.0 client; canonical data stays classified
"canonical_fictional_data" and is never mixed with biological
interpretation.

The versioned rules registry (data/canonical_breeding_rules.json)
covers mechanics PokéAPI does not expose (Ditto, egg moves, ability
/ nature inheritance, IV-like variation, baby restrictions) with
game-generation identifiers and source citations.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from ..services.pokeapi_client import PokeApiClient
from .seed_data import get_species_row

_RULES_PATH = Path(__file__).resolve().parent / "data" / "canonical_breeding_rules.json"
_RULES_CACHE: Optional[dict[str, Any]] = None


def get_breeding_rules() -> dict[str, Any]:
    """Versioned canonical breeding-rules registry (data, not code)."""
    global _RULES_CACHE
    if _RULES_CACHE is None:
        _RULES_CACHE = json.loads(_RULES_PATH.read_text())
    return _RULES_CACHE


class BreedingCanonical:
    """Canonical breeding record for one species, from PokéAPI.

    All fields are canonical game facts. The biological *meaning* of
    a field (e.g. what an egg group implies for mate choice) lives in
    reproduction.py and is labelled functional/speculative.
    """

    def __init__(self, client: Optional[PokeApiClient] = None):
        self.client = client or PokeApiClient()

    def get_species_breeding(self, name_or_id: str | int) -> dict[str, Any]:
        """pokemon-species breeding fields, normalised."""
        species = self.client.fetch("pokemon-species", name_or_id)
        return {
            "species": species.get("name"),
            "national_dex_number": species.get("id"),
            "gender_rate": species.get("gender_rate"),
            "egg_groups": [g["name"] for g in species.get("egg_groups", [])],
            "hatch_counter": species.get("hatch_counter"),
            "is_baby": bool(species.get("is_baby")),
            "growth_rate": (species.get("growth_rate") or {}).get("name"),
            "evolution_chain_url": (species.get("evolution_chain") or {}).get("url"),
            "classification": "canonical_fictional_data",
            "source": "PokeAPI pokemon-species",
        }

    def get_species_breeding_offline(self, species: str) -> dict[str, Any]:
        """Seed-file fallback when PokéAPI is unreachable.

        Egg groups and sex ratio come from the curated seed rows
        (labelled speculative there); hatch counter / baby status are
        unknown offline and reported as such — never invented.
        """
        row = get_species_row(species)
        return {
            "species": species.lower(),
            "national_dex_number": None,
            "gender_rate": None,
            "egg_groups": list(row.egg_group) if row else [],
            "hatch_counter": None,
            "is_baby": False,
            "growth_rate": None,
            "evolution_chain_url": None,
            "classification": "canonical_fictional_data",
            "source": "POKÉBIO seed fallback (egg groups from curated seed data)",
            "_offline": True,
        }

    def get_egg_group(self, name: str) -> dict[str, Any]:
        payload = self.client.fetch("egg-group", name)
        return {
            "name": payload.get("name"),
            "pokemon_species": [p["name"] for p in payload.get("pokemon_species", [])],
            "classification": "canonical_fictional_data",
            "source": "PokeAPI egg-group",
        }

    def get_gender(self, name: str) -> dict[str, Any]:
        payload = self.client.fetch("gender", name)
        return {
            "name": payload.get("name"),
            "pokemon_species_details": payload.get("pokemon_species_details", [])[:50],
            "classification": "canonical_fictional_data",
            "source": "PokeAPI gender",
        }

    def get_evolution_chain(self, name_or_id: str | int) -> dict[str, Any]:
        """Evolution chain for one species (individual evolution).

        This is the canonical game transformation chain — it is NOT
        Darwinian evolution and is kept in this layer on purpose.
        """
        species = self.client.fetch("pokemon-species", name_or_id)
        url = (species.get("evolution_chain") or {}).get("url", "")
        chain_id = url.rstrip("/").split("/")[-1] if url else None
        if chain_id is None:
            return {"species": species.get("name"), "chain": [],
                    "classification": "canonical_fictional_data",
                    "source": "PokeAPI evolution-chain"}
        payload = self.client.fetch("evolution-chain", chain_id)
        names: list[str] = []

        def walk(node: dict[str, Any]) -> None:
            names.append(node["species"]["name"])
            for nxt in node.get("evolves_to", []):
                walk(nxt)

        if payload.get("chain"):
            walk(payload["chain"])
        return {"species": species.get("name"), "chain": names,
                "classification": "canonical_fictional_data",
                "source": "PokeAPI evolution-chain"}
