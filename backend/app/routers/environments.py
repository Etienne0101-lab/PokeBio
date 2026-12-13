"""Virtual-environment APIs (2026-12-12).

Read-only views over the compartment system: biome catalogue,
compartment microclimate/resources/scene specs, and species niche
profiles. When the persistent automation state carries environment
dynamics (dynamics.environment), compartments reflect that live
state and occupancy comes from the persisted agents; otherwise the
biome-base default layout is served and labelled as such. Nothing
here mutates simulation or automation state.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException

from ..environment import (
    biome_catalogue, comfort_score, default_environment, niche_for,
)

router = APIRouter(prefix="/environments", tags=["environments"])


def _persistent_state() -> dict[str, Any] | None:
    base = os.environ.get("POKEBIO_STATE_DIR", "/state")
    path = Path(base) / "automation" / "world_state.json"
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        return state if isinstance(state, dict) else None
    except Exception:
        return None


def _live_system() -> tuple[Any, str, dict[str, Any]]:
    """EnvironmentSystem reflecting persistent state when present."""
    system = default_environment()
    state = _persistent_state()
    meta: dict[str, Any] = {"source": "biome_base_default",
                            "world_tick": None}
    if state is None:
        return system, meta["source"], meta
    dynamics = state.get("dynamics") or {}
    env_state = dynamics.get("environment") if isinstance(
        dynamics, dict) else None
    if isinstance(env_state, dict) and env_state.get("compartments"):
        system.restore(env_state)
        meta["source"] = "persistent_automation"
        meta["world_tick"] = state.get("world_tick")
    # Occupancy from persisted agents (position-derived, so it is
    # correct even for pre-environment states).
    for comp in system.compartments.values():
        comp.occupancy = 0
    for agent in state.get("agents") or []:
        if not isinstance(agent, dict) or not agent.get("alive", True):
            continue
        try:
            comp = system.compartment_at(float(agent.get("x", 50.0)),
                                         float(agent.get("y", 50.0)))
        except (TypeError, ValueError):
            continue
        comp.occupancy += 1
    return system, meta["source"], meta


@router.get("")
def get_environments():
    """Biome catalogue + compartment summary (live when persisted)."""
    system, source, meta = _live_system()
    return {
        "source": source,
        "world_tick": meta["world_tick"],
        "classification":
            "evidence_derived_model_parameters_not_canon",
        "biomes": biome_catalogue(),
        "compartments": [c.to_dict()
                         for c in system.compartments.values()],
        "summary": system.summary(),
    }


@router.get("/compartments/{compartment_id}")
def get_compartment(compartment_id: str):
    system, source, meta = _live_system()
    comp = system.get(compartment_id)
    if comp is None:
        raise HTTPException(
            status_code=404,
            detail=f"no compartment {compartment_id!r}")
    payload = comp.to_dict()
    payload["source"] = source
    payload["world_tick"] = meta["world_tick"]
    payload["adjacent_compartments"] = [
        {"id": adj, "biome": system.compartments[adj].biome_id}
        for adj in comp.adjacent]
    return payload


@router.get("/niche/{species}")
def get_niche(species: str):
    """Species niche profile + compartment comfort ranking."""
    niche = niche_for(species)
    if niche is None:
        raise HTTPException(
            status_code=404,
            detail=f"no niche profile for {species!r} "
                   f"(profiles cover Gen 1 dex 1-151)")
    system, source, meta = _live_system()
    ranking = sorted(
        ({"compartment_id": c.id, "biome": c.biome_id,
          "comfort": system.comfort_for(niche["species"], c),
          "occupancy": c.occupancy, "capacity": c.biome.capacity}
         for c in system.compartments.values()),
        key=lambda row: -row["comfort"])
    return {"niche": niche, "source": source,
            "world_tick": meta["world_tick"],
            "compartment_ranking": ranking,
            "best_compartment": ranking[0] if ranking else None}
