"""LWEE API: /api/v1/living-world/* (+ companions/discoveries aliases).

Player requests, organism decides. No endpoint writes authoritative
simulation state; bonds/memories/journal persist in LWEE's own store.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..living_world.core import LivingWorldStore

router = APIRouter(tags=["living-world"])
_store = LivingWorldStore()


class SessionIn(BaseModel):
    player_id: str = Field("player", max_length=64)
    biome: str = Field("grassland", max_length=64)
    position: list[float] | None = None


class InteractIn(BaseModel):
    player_id: str = Field("player", max_length=64)
    organism: dict[str, Any]
    action: str = Field(..., max_length=32)
    distance_m: float = Field(3.0, ge=0, le=1000)
    weather: str | None = Field(None, max_length=32)
    seed: int = 42


class HabitatIn(BaseModel):
    player_id: str = Field("player", max_length=64)
    kind: str = Field(..., max_length=48)
    biome: str = Field("grassland", max_length=64)
    species: str | None = Field(None, max_length=64)


class AiIn(BaseModel):
    organism: dict[str, Any]
    action: str = Field("greet", max_length=32)
    use_ai: bool = False


@router.get("/living-world/status")
def status() -> dict[str, Any]:
    return _store.status()


@router.get("/living-world/roster")
def roster(limit: int = 24) -> dict[str, Any]:
    return _store.roster(max(1, min(limit, 60)))


@router.post("/living-world/session")
def session(body: SessionIn) -> dict[str, Any]:
    return _store.session(body.player_id, body.biome, body.position)


@router.post("/living-world/interact")
def interact(body: InteractIn) -> dict[str, Any]:
    try:
        return _store.interact(body.player_id, body.organism, body.action,
                               body.distance_m, body.weather, body.seed)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.get("/living-world/companions/{organism_id}")
@router.get("/companions/{organism_id}")
def companion(organism_id: str) -> dict[str, Any]:
    return _store.companion(organism_id)


@router.get("/living-world/journal")
@router.get("/discoveries")
def journal(player_id: str = "player") -> dict[str, Any]:
    return _store.journal(player_id)


@router.get("/living-world/initiative")
def initiative(player_id: str = "player", seed: int = 42) -> dict[str, Any]:
    return _store.initiative(player_id, seed)


@router.post("/living-world/habitat")
def habitat(body: HabitatIn) -> dict[str, Any]:
    try:
        return _store.habitat_modify(body.player_id, body.kind,
                                     body.biome, body.species)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.post("/living-world/ai-propose")
def ai_propose(body: AiIn) -> dict[str, Any]:
    return _store.ai_propose(body.organism, body.action, body.use_ai)
