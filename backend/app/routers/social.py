"""OSIA social intelligence API (read-only).

Serves emotions / relationships / groups / traditions / recent
social events from the persistent automation world's persisted
``dynamics.social`` payload when OSIA is enabled there. When the
state file or the social payload is absent (OSIA off — the default
until Stephen flips it with the Observatory), endpoints say so
honestly instead of inventing a social world.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query

router = APIRouter(tags=["social-intelligence"])


def _social_payload() -> dict[str, Any] | None:
    base = os.environ.get("POKEBIO_STATE_DIR", "/state")
    path = Path(base) / "automation" / "world_state.json"
    try:
        state = json.loads(path.read_text())
    except Exception:
        return None
    dynamics = state.get("dynamics") if isinstance(state, dict) else None
    social = dynamics.get("social") if isinstance(dynamics, dict) else None
    return social if isinstance(social, dict) else None


def _engine():
    payload = _social_payload()
    if payload is None:
        return None
    from ..social_intelligence import SocialIntelligenceEngine
    engine = SocialIntelligenceEngine(seed=int(payload.get("seed", 42) or 42))
    result = engine.restore(payload)
    return engine if result.get("restored") else None


def _unavailable() -> dict[str, Any]:
    return {"enabled": False,
            "reason": "OSIA social state not present in persistent "
                      "world (automation flag off or no state file)"}


@router.get("/social/organisms/{organism_id}")
def social_organism(organism_id: str) -> dict[str, Any]:
    engine = _engine()
    if engine is None:
        return _unavailable()
    view = engine.organism_view(organism_id)
    if view is None:
        raise HTTPException(status_code=404,
                            detail=f"unknown organism {organism_id!r}")
    return {"enabled": True, **view}


@router.get("/social/network")
def social_network() -> dict[str, Any]:
    engine = _engine()
    if engine is None:
        return _unavailable()
    return {"enabled": True, **engine.network_view()}


@router.get("/social/groups")
def social_groups() -> dict[str, Any]:
    engine = _engine()
    if engine is None:
        return _unavailable()
    return {"enabled": True, "groups": list(engine.groups.values()),
            "traditions": list(engine.traditions.values())}


@router.get("/social/events")
def social_events(limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
    engine = _engine()
    if engine is None:
        return _unavailable()
    return {"enabled": True,
            "events": [e.to_dict() for e in engine.events[-limit:]],
            "stats": dict(engine.stats)}
