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


# Parsed-state cache (2026-12-13 budget audit): world_state.json is
# multi-MB; the Observatory polls every ~20s and previously every
# request re-read, re-parsed and re-restored the whole social graph.
# Cache keyed by (mtime_ns, size) — a committed automation run
# changes both, so freshness is unchanged.
_CACHE: dict[str, Any] = {"key": None, "social": None, "living": None,
                          "engine": None}


def _load_state() -> tuple[dict[str, Any] | None, set[str] | None]:
    base = os.environ.get("POKEBIO_STATE_DIR", "/state")
    path = Path(base) / "automation" / "world_state.json"
    try:
        stat = path.stat()
        key = (stat.st_mtime_ns, stat.st_size)
    except Exception:
        return None, None
    if _CACHE["key"] == key:
        return _CACHE["social"], _CACHE["living"]
    try:
        state = json.loads(path.read_text())
    except Exception:
        return None, None
    dynamics = state.get("dynamics") if isinstance(state, dict) else None
    social = dynamics.get("social") if isinstance(dynamics, dict) else None
    agents = state.get("agents") or []
    living = ({str(a["id"]) for a in agents
               if isinstance(a, dict) and a.get("alive", True)
               and a.get("id")} if agents else None)
    social = social if isinstance(social, dict) else None
    _CACHE.update(key=key, social=social, living=living, engine=None)
    return social, living


def _social_payload() -> dict[str, Any] | None:
    return _load_state()[0]


def _engine():
    payload, _living = _load_state()
    if payload is None:
        return None
    if _CACHE["engine"] is not None:
        return _CACHE["engine"]
    from ..social_intelligence import SocialIntelligenceEngine
    engine = SocialIntelligenceEngine(seed=int(payload.get("seed", 42) or 42))
    result = engine.restore(payload)
    engine = engine if result.get("restored") else None
    _CACHE["engine"] = engine
    return engine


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
    _payload, living = _load_state()
    return {"enabled": True, **engine.network_view(living_ids=living)}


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
