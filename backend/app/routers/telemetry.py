"""Motion telemetry API (RSI Lane 1).

POST /telemetry/motion          bounded aggregate ingestion
GET  /telemetry/motion/summary  scores + worst offenders + candidates
GET  /telemetry/motion/species/{id}

The platform API is currently unauthenticated (known limitation,
authentication required before public production). Ingestion is
therefore defensively bounded: 64 KB payload cap, <=64 entries,
strict species/state/metric vocabularies and value ranges,
aggregate-only data (no organism or user identifiers), and a
per-client rate limit. Worst case abuse pollutes proxy scores,
which are labelled as such and never auto-applied.
"""
from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from ..telemetry.motion_quality import MotionQualityStore, validate_batch

router = APIRouter(tags=["telemetry"])
_store = MotionQualityStore()

MAX_PAYLOAD_BYTES = 64 * 1024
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
    if len(_hits) > 4096:  # bound memory under address churn
        _hits.clear()
    return False


@router.post("/telemetry/motion")
async def ingest_motion(request: Request) -> dict[str, Any]:
    client = request.client.host if request.client else "unknown"
    if _rate_limited(client):
        raise HTTPException(status_code=429,
                            detail="telemetry rate limit (6/min)")
    body = await request.body()
    if len(body) > MAX_PAYLOAD_BYTES:
        raise HTTPException(status_code=413,
                            detail="telemetry payload too large (>64KB)")
    try:
        import json
        payload = json.loads(body or b"{}")
    except Exception:
        raise HTTPException(status_code=400, detail="invalid JSON")
    entries, error = validate_batch(payload)
    if error:
        raise HTTPException(status_code=422, detail=error)
    return {"ok": True, **_store.ingest(entries)}


@router.get("/telemetry/motion/summary")
def motion_summary() -> dict[str, Any]:
    return _store.summary()


@router.get("/telemetry/motion/species/{species}")
def motion_species(species: str) -> dict[str, Any]:
    view = _store.species_view(species)
    if view is None:
        raise HTTPException(
            status_code=404,
            detail=f"no motion telemetry for {species!r} yet")
    return view
