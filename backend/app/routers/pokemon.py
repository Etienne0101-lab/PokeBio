"""Pokémon APIs — spec §19.1. Canonical data only."""
from fastapi import APIRouter, HTTPException
from ..services.pokeapi_client import PokeApiClient
from ..services.organism_store import STORE

router = APIRouter(prefix="/pokemon", tags=["pokemon"])
_client = PokeApiClient()
BENCHMARKS = ["pikachu", "bulbasaur", "charmander", "squirtle", "pidgeotto",
              "caterpie", "gyarados", "machop", "oddish", "abra"]

@router.get("")
def list_pokemon(limit: int = 151, offset: int = 0):
    try:
        return _client.list_pokemon(limit=limit, offset=offset)
    except Exception as exc:
        return {"results": [{"name": n} for n in BENCHMARKS],
                "count": len(BENCHMARKS), "offline_fallback": True, "error": str(exc)}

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
    profile = STORE.get(name_or_id)
    chain = profile.ecology.get("evolution_chain", []) if profile else []
    return {"species": name_or_id, "evolution_chain": chain}

@router.post("/sync")
def sync_pokemon(payload: dict):
    names = payload.get("names", BENCHMARKS)
    return _client.sync_incremental(names)
