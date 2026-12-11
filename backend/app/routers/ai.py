"""AI Research Assistant APIs (spec §12) — structured local reasoning by default."""
from fastapi import APIRouter, HTTPException
from ..services.ai_assistant import explain_model, interpret_species, provider_info
from ..services.organism_store import STORE
from ..services.pokeapi_client import PokeApiClient

router = APIRouter(prefix="/ai", tags=["ai"])
_client = PokeApiClient()

@router.get("/status")
def ai_status():
    return provider_info()

@router.post("/interpret")
def interpret(payload: dict):
    pokemon = payload.get("pokemon", "").lower()
    if not pokemon:
        raise HTTPException(status_code=400, detail="pokemon is required")
    canonical = _client.get_species(pokemon)
    return interpret_species(pokemon, canonical)

@router.post("/explain/{pokemon_id}")
def explain(pokemon_id: str):
    profile = STORE.get(pokemon_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="organism not found")
    return explain_model(profile.model_dump(mode="json"))
