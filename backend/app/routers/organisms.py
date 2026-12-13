"""Organism APIs — spec §19.4."""
from fastapi import APIRouter, HTTPException
from ..models import OrganismProfile
from ..services.organism_store import STORE
from ..services.pokeapi_client import PokeApiClient
from ..services.validation import validate_organism, check_contradictions

router = APIRouter(prefix="/organisms", tags=["organisms"])
_client = PokeApiClient()

@router.post("/generate")
def generate_organism(payload: dict):
    pokemon = payload.get("pokemon", "").lower()
    if not pokemon:
        raise HTTPException(status_code=400, detail="pokemon is required")
    canonical = _client.get_species(pokemon)
    profile = STORE.generate(pokemon, canonical)
    return profile.model_dump(mode="json")

@router.get("")
def list_organisms():
    return {"organisms": [p.model_dump(mode="json") for p in STORE.list()],
            "count": len(STORE.list())}

@router.get("/{pokemon_id}")
def get_organism(pokemon_id: str):
    profile = STORE.get(pokemon_id) or STORE.get_clone(pokemon_id)
    if profile is None:
        raise HTTPException(status_code=404, detail=f"no organism profile for {pokemon_id}")
    return profile.model_dump(mode="json")

@router.patch("/{pokemon_id}")
def update_organism(pokemon_id: str, payload: dict):
    profile = STORE.get(pokemon_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="not found")
    updated = profile.model_copy(update={k: v for k, v in payload.items()
                                         if k in profile.model_fields})
    updated.version = profile.version + 1
    return STORE.upsert(updated).model_dump(mode="json")

@router.post("/{pokemon_id}/validate")
def validate(pokemon_id: str):
    profile = STORE.get(pokemon_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="not found")
    report = validate_organism(profile)
    return {**report.model_dump(mode="json"),
            "contradictions": check_contradictions(profile)}

@router.post("/{pokemon_id}/clone")
def clone(pokemon_id: str):
    profile = STORE.get(pokemon_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="not found")
    clone_p = profile.model_copy(deep=True)
    # Unique clone id; stored apart from the species catalogue so
    # the original profile is never overwritten.
    n = 1
    while STORE.get_clone(f"org_user_{pokemon_id}_clone{n}") is not None:
        n += 1
    clone_p.id = f"org_user_{pokemon_id}_clone{n}"
    clone_p.version = 1
    return STORE.add_clone(clone_p).model_dump(mode="json")

@router.get("/{pokemon_id}/versions")
def versions(pokemon_id: str):
    profile = STORE.get(pokemon_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="not found")
    return {"organism": pokemon_id, "versions": [{"version": profile.version,
            "updated_at": profile.updated_at}]}
