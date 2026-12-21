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
from ..telemetry.param_evolution import (
    FAMILIES, MAX_GENERATIONS, MAX_POPULATION, ParamEvolutionStore)
from ..telemetry.auto_apply import CorrectionOverlayStore, evaluate_gates
from ..telemetry.rsi_orchestrator import (
    build_proposals, load_visual_qa_candidates)

router = APIRouter(tags=["telemetry"])
_store = MotionQualityStore()
_evolution = ParamEvolutionStore()
_corrections = CorrectionOverlayStore()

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


# --- RSI Lane 3: parameter evolution (shadow only) -------------------
# Evolved sets are candidates; approve/reject is Stephen's promotion
# action and is never invoked internally. If POKEBIO_ADMIN_TOKEN is
# configured, decisions require it via X-Admin-Token; otherwise the
# known unauthenticated-API limitation applies (overlay is visual
# parameters only and fully reversible via revert).

def _require_admin(request: Request) -> None:
    import os
    token = os.environ.get("POKEBIO_ADMIN_TOKEN")
    if token and request.headers.get("x-admin-token") != token:
        raise HTTPException(status_code=403,
                            detail="admin token required")


@router.get("/telemetry/evolution")
def evolution_status() -> dict[str, Any]:
    return _evolution.status()


@router.get("/telemetry/evolution/overlay")
def evolution_overlay() -> dict[str, Any]:
    """Approved parameter overlay the frontend animation reads.
    Families absent here use shipped defaults."""
    status = _evolution.status()
    return {"overlay": status["overlay"],
            "overlay_version": status["overlay_version"],
            "label": "Stephen-approved parameter sets only"}


@router.post("/telemetry/evolution/run")
async def evolution_run(request: Request) -> dict[str, Any]:
    client = request.client.host if request.client else "unknown"
    if _rate_limited(client):
        raise HTTPException(status_code=429,
                            detail="telemetry rate limit (6/min)")
    body = await request.body()
    if len(body) > MAX_PAYLOAD_BYTES:
        raise HTTPException(status_code=413, detail="payload too large")
    try:
        import json
        payload = json.loads(body or b"{}")
    except Exception:
        raise HTTPException(status_code=400, detail="invalid JSON")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="object required")
    seed = payload.get("seed", 42)
    population = payload.get("population", 24)
    generations = payload.get("generations", 12)
    families = payload.get("families")
    qa_rate = payload.get("visual_qa_pass_rate")
    label = str(payload.get("label", "manual"))[:40]
    if not isinstance(seed, int) or isinstance(seed, bool):
        raise HTTPException(status_code=422, detail="seed must be int")
    if not isinstance(population, int) \
            or not (4 <= population <= MAX_POPULATION):
        raise HTTPException(status_code=422,
                            detail="population out of bounds")
    if not isinstance(generations, int) \
            or not (1 <= generations <= MAX_GENERATIONS):
        raise HTTPException(status_code=422,
                            detail="generations out of bounds")
    if families is not None and (
            not isinstance(families, list)
            or any(f not in FAMILIES for f in families)):
        raise HTTPException(status_code=422,
                            detail="families must be known families")
    if qa_rate is not None and (
            isinstance(qa_rate, bool)
            or not isinstance(qa_rate, (int, float))
            or not (0.0 <= qa_rate <= 1.0)):
        raise HTTPException(status_code=422,
                            detail="visual_qa_pass_rate out of bounds")
    summary = {"species_rows": _store.all_species_rows()}
    return {"ok": True, **_evolution.run_evolution(
        summary, seed=seed, population=population,
        generations=generations, families=families,
        visual_qa_pass_rate=qa_rate, label=label)}


@router.post("/telemetry/evolution/candidates/{candidate_id}/approve")
def evolution_approve(candidate_id: str,
                      request: Request) -> dict[str, Any]:
    _require_admin(request)
    result = _evolution.decide_candidate(candidate_id, approve=True)
    if result is None:
        raise HTTPException(status_code=404,
                            detail="unknown candidate")
    return {"ok": True, **result}


@router.post("/telemetry/evolution/candidates/{candidate_id}/reject")
def evolution_reject(candidate_id: str,
                     request: Request) -> dict[str, Any]:
    _require_admin(request)
    result = _evolution.decide_candidate(candidate_id, approve=False)
    if result is None:
        raise HTTPException(status_code=404,
                            detail="unknown candidate")
    return {"ok": True, **result}


@router.post("/telemetry/evolution/overlay/{family}/revert")
def evolution_revert(family: str, request: Request) -> dict[str, Any]:
    _require_admin(request)
    if family not in FAMILIES:
        raise HTTPException(status_code=422, detail="unknown family")
    return {"ok": True, **_evolution.revert_overlay(family)}


# --- RSI Lane 4: orchestrator proposals (read-only skeleton) --------
# Triage over Lane 1/2/3 candidate registries into ranked, bounded
# proposals awaiting Stephen's one-line decision. This endpoint only
# reads; there is no apply/deploy/push path here or in the module.

@router.get("/telemetry/rsi/proposals")
def rsi_proposals() -> dict[str, Any]:
    import os
    visual_qa = load_visual_qa_candidates(
        os.environ.get("POKEBIO_VISUAL_QA_CANDIDATES"))
    return build_proposals(
        telemetry_summary=_store.summary(),
        evolution_status=_evolution.status(),
        visual_qa_candidates=visual_qa)


# --- Validated auto-apply (Stephen 2026-12-20) -----------------------
# Bounded corrections meeting ALL rigorous gates auto-apply as a
# reversible overlay; everything else stays Stephen-approval.

@router.get("/telemetry/rsi/corrections")
def rsi_corrections() -> dict[str, Any]:
    """Auto-applied correction overlay the frontend reads + audit."""
    return _corrections.status()


@router.post("/telemetry/rsi/auto-apply")
async def rsi_auto_apply(request: Request) -> dict[str, Any]:
    """Evaluate gates for one candidate; apply iff all pass.

    Body: {candidate: {...}, validation: {selftests_pass,
    visual_qa_pass, metric_before, metric_after,
    screenshot_corroborated}}. Validation evidence comes from the
    validating run (weekly RSI harness); missing evidence refuses.
    """
    client = request.client.host if request.client else "unknown"
    if _rate_limited(client):
        raise HTTPException(status_code=429,
                            detail="telemetry rate limit (6/min)")
    body = await request.body()
    if len(body) > MAX_PAYLOAD_BYTES:
        raise HTTPException(status_code=413, detail="payload too large")
    try:
        import json
        payload = json.loads(body or b"{}")
    except Exception:
        raise HTTPException(status_code=400, detail="invalid JSON")
    cand = payload.get("candidate") if isinstance(payload, dict) else None
    if not isinstance(cand, dict) or not cand.get("species") \
            or not cand.get("kind"):
        raise HTTPException(status_code=422,
                            detail="candidate species/kind required")
    validation = payload.get("validation")
    if validation is not None and not isinstance(validation, dict):
        raise HTTPException(status_code=422,
                            detail="validation must be object")
    return {"ok": True, **_corrections.auto_apply(cand, validation)}


@router.post("/telemetry/rsi/corrections/{species}/revert")
def rsi_corrections_revert(species: str, request: Request,
                           kind: str | None = None) -> dict[str, Any]:
    _require_admin(request)
    return {"ok": True, **_corrections.revert(species, kind)}
