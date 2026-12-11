"""Physiology APIs — spec §19.5."""
from fastapi import APIRouter, HTTPException
from ..models import Habitat, PhysiologyParams, PhysiologyState
from ..services.organism_store import STORE
from ..services.physiology_engine import (energy_balance_check,
                                           simulate_physiology, step_physiology,
                                           thermal_risk)

router = APIRouter(prefix="/physiology", tags=["physiology"])

@router.post("/generate")
def generate_physiology(payload: dict):
    profile = STORE.get(payload.get("pokemon", ""))
    if profile is None:
        raise HTTPException(status_code=404, detail="organism not found")
    return {"organism": profile.pokemon,
            "state": profile.physiology.model_dump(mode="json"),
            "params": profile.physiology_params.model_dump(mode="json"),
            "specialized_organs": [o.model_dump(mode="json") for o in profile.specialized_organs]}

@router.get("/{organism_id}")
def get_physiology(organism_id: str):
    profile = STORE.get(organism_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="not found")
    return {"organism": organism_id, "state": profile.physiology.model_dump(mode="json"),
            "params": profile.physiology_params.model_dump(mode="json"),
            "thermal_risk": thermal_risk(profile.physiology, profile.physiology_params)}

@router.patch("/{organism_id}")
def update_physiology(organism_id: str, payload: dict):
    profile = STORE.get(organism_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="not found")
    if "state" in payload:
        profile.physiology = PhysiologyState(**{**profile.physiology.model_dump(), **payload["state"]})
    if "params" in payload:
        profile.physiology_params = PhysiologyParams(**{**profile.physiology_params.model_dump(), **payload["params"]})
    return STORE.upsert(profile).model_dump(mode="json")

@router.post("/{organism_id}/simulate")
def simulate(organism_id: str, payload: dict):
    profile = STORE.get(organism_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="not found")
    steps = int(payload.get("steps", 24))
    habitat = Habitat(**payload["habitat"]) if payload.get("habitat") else profile.habitat
    traj = simulate_physiology(profile.physiology, profile.physiology_params,
                               habitat, steps)
    before, after = traj[0], traj[-1]
    return {"organism": organism_id, "steps": steps,
            "trajectory": [t.model_dump(mode="json") for t in traj],
            "energy_balance": energy_balance_check(before, after, 0.0,
                                                   profile.physiology_params)}
