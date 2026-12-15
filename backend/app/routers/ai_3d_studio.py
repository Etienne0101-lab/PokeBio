"""P3DES API: status, agents, PQI ranking, species record,
diagnose, refinement plan. Bounded + rate-limited; no auto-apply.
API is unauthenticated (known limitation) — worst case abuse is
bounded DeepSeek spend, capped by rate limit + payload bounds."""
from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..ai_3d_studio import agents as agents_mod
from ..ai_3d_studio.studio import Studio

router = APIRouter(tags=["ai_3d_studio"])
_studio = Studio()

RATE_LIMIT_PER_MIN = 6
_hits: dict[str, deque] = defaultdict(deque)


def _rate_limited(client: str) -> bool:
    now = time.time()
    q = _hits[client]
    while q and q[0] < now - 60:
        q.popleft()
    if len(q) >= RATE_LIMIT_PER_MIN:
        return True
    q.append(now)
    if len(_hits) > 4096:
        _hits.clear()
    return False


class StudioRequest(BaseModel):
    species: str = Field(min_length=1, max_length=40,
                         pattern=r"^[a-z0-9-]+$")
    instruction: str = Field(default="", max_length=500)


@router.get("/studio/status")
def studio_status() -> dict[str, Any]:
    return _studio.status()


@router.get("/studio/agents")
def studio_agents() -> dict[str, Any]:
    return {"agents": agents_mod.AGENTS,
            "orchestration": "Chief 3D Architect assigns each defect "
                             "to exactly one specialist; roles share "
                             "deterministic tools"}


@router.get("/studio/pqi")
def studio_pqi(limit: int = 20) -> dict[str, Any]:
    return {"ranking_worst_first": _studio.pqi_ranking(limit),
            "label": "evidence-based PQI proxy; see docs/P3DES.md"}


@router.get("/studio/species/{species}")
def studio_species(species: str) -> dict[str, Any]:
    try:
        return _studio.species_record(species.lower())
    except KeyError:
        raise HTTPException(status_code=404,
                            detail=f"unknown species: {species}")


def _bounded(request: Request, body: StudioRequest) -> None:
    client = request.client.host if request.client else "unknown"
    if _rate_limited(client):
        raise HTTPException(status_code=429,
                            detail="studio rate limit (6/min)")


@router.post("/studio/diagnose")
def studio_diagnose(body: StudioRequest,
                    request: Request) -> dict[str, Any]:
    _bounded(request, body)
    try:
        return _studio.diagnose(body.species.lower(), body.instruction)
    except KeyError:
        raise HTTPException(status_code=404,
                            detail=f"unknown species: {body.species}")


@router.post("/studio/plan")
def studio_plan(body: StudioRequest,
                request: Request) -> dict[str, Any]:
    _bounded(request, body)
    try:
        return _studio.refinement_plan(body.species.lower(),
                                       body.instruction)
    except KeyError:
        raise HTTPException(status_code=404,
                            detail=f"unknown species: {body.species}")
