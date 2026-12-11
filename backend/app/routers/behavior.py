"""Behavior APIs — spec §19.6."""
from fastapi import APIRouter, HTTPException
from ..services.behavior_engine import (behavior_utility, select_behavior,
                                         validate_behavior_tree)
from ..services.organism_store import STORE

router = APIRouter(prefix="/behavior", tags=["behavior"])

@router.post("/generate")
def generate_behavior(payload: dict):
    profile = STORE.get(payload.get("pokemon", ""))
    if profile is None:
        raise HTTPException(status_code=404, detail="organism not found")
    return {"organism": profile.pokemon,
            "behavior_tree": profile.behavior_tree.model_dump(mode="json"),
            "behavior_rules": [r.model_dump(mode="json") for r in profile.behavior_rules]}

@router.get("/{organism_id}")
def get_behavior(organism_id: str):
    profile = STORE.get(organism_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="not found")
    return {"organism": organism_id,
            "behavior_tree": profile.behavior_tree.model_dump(mode="json"),
            "behavior_rules": [r.model_dump(mode="json") for r in profile.behavior_rules]}

@router.patch("/{organism_id}")
def update_behavior(organism_id: str, payload: dict):
    profile = STORE.get(organism_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="not found")
    return {"organism": organism_id, "updated": list(payload.keys()),
            "note": "Behavior edits are applied via the organism profile PATCH endpoint in v1.0."}

@router.post("/{organism_id}/validate")
def validate_behavior(organism_id: str):
    profile = STORE.get(organism_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="not found")
    problems = validate_behavior_tree(profile.behavior_tree)
    return {"organism": organism_id, "valid": not problems, "problems": problems}

@router.post("/{organism_id}/test")
def test_behavior(organism_id: str, payload: dict):
    profile = STORE.get(organism_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="not found")
    rules = profile.behavior_rules
    for r in rules:
        r.utility = behavior_utility(r)
    decision = select_behavior(rules, profile.physiology,
                               current=payload.get("current_behavior"),
                               threat=bool(payload.get("threat", False)))
    return {"organism": organism_id, "decision": decision,
            "utilities": [{"behavior": r.behavior, "utility": r.utility} for r in rules]}
