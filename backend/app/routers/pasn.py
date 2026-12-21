"""PASN API: /api/v1/pasn/* (+ /adoption aliases).

Conservation assessment, mutual adoption, egg incubation, lifecycle,
standalone sanctuary package/sync, conservation network. No endpoint
writes authoritative persistent-world state or force-extracts anyone.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from ..pasn.core import PasnStore

router = APIRouter(tags=["pasn"])
_store = PasnStore()


class AdoptIn(BaseModel):
    player_id: str = Field("player", max_length=64)
    organism_id: str = Field(..., max_length=128)
    species: str = Field(..., max_length=64)
    context: dict[str, Any] | None = None
    interactions: int = Field(0, ge=0, le=1000)
    seed: int = 42


class SanctuaryIn(BaseModel):
    player_id: str = Field("player", max_length=64)
    biome: str | None = Field(None, max_length=64)


class EggIn(BaseModel):
    player_id: str = Field("player", max_length=64)
    species: str = Field(..., max_length=64)
    parents: list[str] | None = None
    source: str = Field("conservation_program", max_length=64)


class IncubateIn(BaseModel):
    steps: float = Field(..., ge=0, le=20000)
    source: str = Field("exploration", max_length=32)
    environment: str | None = Field(None, max_length=64)
    incubator_quality: float = Field(0.0, ge=0, le=1)


class SyncIn(BaseModel):
    player_id: str = Field("player", max_length=64)
    client_version: int = 1
    events: list[dict[str, Any]] = []


def _guard(fn):
    try:
        return fn()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.get("/pasn/status")
@router.get("/adoption/status")
def status() -> dict[str, Any]:
    return _store.status()


@router.get("/pasn/assessment")
@router.get("/adoption/assessment")
def assessment() -> dict[str, Any]:
    return _store.assessment()


@router.get("/pasn/network")
def network() -> dict[str, Any]:
    return _store.network()


@router.get("/pasn/player/{player_id}")
def player(player_id: str) -> dict[str, Any]:
    return _store.player_state(player_id)


@router.post("/pasn/sanctuary")
def sanctuary(body: SanctuaryIn) -> dict[str, Any]:
    return _store.sanctuary(body.player_id, body.biome)


@router.get("/pasn/suitability")
def suitability(player_id: str, species: str) -> dict[str, Any]:
    return _store.suitability(player_id, species)


@router.post("/pasn/adopt")
@router.post("/adoption/adopt")
def adopt(body: AdoptIn) -> dict[str, Any]:
    return _guard(lambda: _store.adopt(
        body.player_id, body.organism_id, body.species, body.context,
        body.interactions, body.seed))


@router.post("/pasn/return/{organism_id}")
def return_(organism_id: str, player_id: str = "player") -> dict[str, Any]:
    return _guard(lambda: _store.return_to_conservation(
        player_id, organism_id))


@router.post("/pasn/eggs")
def create_egg(body: EggIn) -> dict[str, Any]:
    return _store.create_egg(body.player_id, body.species, body.parents,
                             body.source)


@router.post("/pasn/eggs/{egg_id}/incubate")
def incubate(egg_id: str, body: IncubateIn) -> dict[str, Any]:
    return _guard(lambda: _store.incubate(
        egg_id, body.steps, body.source, body.environment,
        body.incubator_quality))


@router.post("/pasn/eggs/{egg_id}/hatch")
def hatch(egg_id: str) -> dict[str, Any]:
    return _guard(lambda: _store.hatch(egg_id))


@router.post("/pasn/lifecycle/{organism_id}")
def lifecycle(organism_id: str, ticks: float = 96) -> dict[str, Any]:
    return _guard(lambda: _store.advance_lifecycle(organism_id, ticks))


@router.get("/pasn/sanctuary/{player_id}/package")
def package(player_id: str) -> dict[str, Any]:
    return _store.sanctuary_package(player_id)


@router.get("/pasn/sanctuary/{player_id}/download",
            response_class=HTMLResponse)
def download(player_id: str) -> HTMLResponse:
    return HTMLResponse(
        _store.sanctuary_html(player_id),
        headers={"Content-Disposition":
                 f'attachment; filename="pokebio-sanctuary-{player_id}.html"'})


@router.post("/pasn/sanctuary/sync")
def sync(body: SyncIn) -> dict[str, Any]:
    return _store.sync(body.player_id, body.client_version, body.events)
