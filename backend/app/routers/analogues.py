"""Analogue APIs — spec §19.3."""
from fastapi import APIRouter
from ..services.analogue_engine import (analogue_coverage, discover_analogues,
                                        discover_for_characteristics)

router = APIRouter(prefix="/analogues", tags=["analogues"])
_CUSTOM: list[dict] = []

@router.get("/coverage")
def get_coverage():
    """Seeded vs generated vs explicit no-analogue coverage (Gen 1)."""
    return analogue_coverage()

@router.post("/discover")
def discover(payload: dict):
    pokemon = payload.get("pokemon", "")
    chars = payload.get("characteristics", [])
    if chars:
        return {"pokemon": pokemon,
                "analogues": [a.model_dump(mode="json") for a in
                              discover_for_characteristics(pokemon, chars)]}
    return {"pokemon": pokemon,
            "analogues": [a.model_dump(mode="json") for a in
                          discover_analogues(pokemon, payload.get("min_score", 0.0))]}

@router.get("/{pokemon_id}")
def get_analogues(pokemon_id: str):
    return {"pokemon": pokemon_id,
            "analogues": [a.model_dump(mode="json") for a in discover_analogues(pokemon_id)]
            + [c for c in _CUSTOM if c.get("pokemon") == pokemon_id]}

@router.post("")
def create_analogue(payload: dict):
    _CUSTOM.append(payload)
    return {"created": True, "analogue": payload}

@router.patch("/{analogue_id}")
def update_analogue(analogue_id: str, payload: dict):
    return {"updated": analogue_id, "changes": payload}

@router.delete("/{analogue_id}")
def delete_analogue(analogue_id: str):
    return {"deleted": analogue_id}
