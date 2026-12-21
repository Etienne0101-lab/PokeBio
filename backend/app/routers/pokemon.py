"""Pokémon APIs — spec §19.1. Canonical data only."""
from fastapi import APIRouter, HTTPException
from ..services.pokeapi_client import PokeApiClient
from ..services.organism_store import STORE

router = APIRouter(prefix="/pokemon", tags=["pokemon"])
_client = PokeApiClient()
# Original hand-seeded benchmarks (kept for reference/back-compat).
BENCHMARKS = ["pikachu", "bulbasaur", "charmander", "squirtle", "pidgeotto",
              "caterpie", "gyarados", "machop", "oddish", "abra"]


def _seed_species_names() -> list[str]:
    """All seeded species (151 Gen 1), dex order. Offline fallback
    and default sync set — no longer just the original 10."""
    import json
    from pathlib import Path
    seed = Path(__file__).resolve().parent.parent.parent / "data" / "seed_benchmarks.json"
    try:
        entries = json.loads(seed.read_text()).get("benchmarks", [])
        entries.sort(key=lambda e: e.get("national_dex_number", 9999))
        names = [e["pokemon"] for e in entries]
        if names:
            return names
    except Exception:
        pass
    return list(BENCHMARKS)


@router.get("")
def list_pokemon(limit: int = 151, offset: int = 0):
    try:
        return _client.list_pokemon(limit=limit, offset=offset)
    except Exception as exc:
        names = _seed_species_names()[offset:offset + limit]
        return {"results": [{"name": n} for n in names],
                "count": len(_seed_species_names()),
                "offline_fallback": True, "error": str(exc)}

@router.get("/species-coverage")
def species_coverage_endpoint():
    """All-151 first-class coverage audit (2026-12-21)."""
    from ..simulation.coverage import species_coverage
    return species_coverage()


@router.get("/{name_or_id}")
def get_pokemon(name_or_id: str):
    try:
        return _client.get_species(name_or_id)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"PokéAPI unavailable: {exc}")

@router.get("/{name_or_id}/forms")
def get_forms(name_or_id: str):
    return {"species": name_or_id, "forms": [name_or_id]}

@router.get("/{name_or_id}/abilities")
def get_abilities(name_or_id: str):
    data = _client.get_species(name_or_id)
    return {"species": name_or_id, "abilities": data["canonical_data"]["abilities"],
            "hidden_abilities": data["canonical_data"]["hidden_abilities"]}

@router.get("/{name_or_id}/evolution")
def get_evolution(name_or_id: str):
    """Canonical evolution chain (seeded for all 151 Gen 1 species;
    later-generation chain members flagged generation_1=False)."""
    from ..canonical_evolution import chains as _chains
    from ..canonical_evolution import stages as _stages
    profile = STORE.get(name_or_id)
    ecology_chain = profile.ecology.get("evolution_chain", []) if profile else []
    chain = _chains.get_chain(name_or_id)
    if chain is None:
        return {"species": name_or_id, "evolution_chain": ecology_chain,
                "canonical_chain": None,
                "classification": "canonical_fictional_data"}
    return {"species": name_or_id,
            "evolution_chain": _chains.chain_species(chain),
            "canonical_chain": chain,
            "stage": _stages.stage_for(name_or_id),
            "classification": "canonical_fictional_data"}

@router.post("/sync")
def sync_pokemon(payload: dict):
    names = payload.get("names", _seed_species_names())
    return _client.sync_incremental(names)
