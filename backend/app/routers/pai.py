"""PAI API: /api/v1/pai/* — governed, bounded, no adoption path.

Decisions require X-Admin-Token when POKEBIO_ADMIN_TOKEN is set
(same pattern as telemetry); otherwise the known unauthenticated-API
limitation applies and is labelled. RSI proposals are surfaced
read-only from the existing Lane 4 orchestrator.
"""
from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..pai import experiments, research
from ..pai.core import PaiStore

router = APIRouter(tags=["pai"])
_store = PaiStore()


def _require_admin(request: Request) -> None:
    token = os.environ.get("POKEBIO_ADMIN_TOKEN", "")
    if token and request.headers.get("x-admin-token") != token:
        raise HTTPException(status_code=403, detail="admin token required")


@router.get("/pai/status")
def status() -> dict[str, Any]:
    return _store.status()


@router.get("/pai/agents")
def agents() -> dict[str, Any]:
    return {"agents": _store.status()["agents"]}


@router.get("/pai/memory")
def memory(kind: str | None = None, limit: int = 50) -> dict[str, Any]:
    return {"memory": _store.memory(kind, max(1, min(limit, 200)))}


@router.get("/pai/proposals")
def proposals(status_filter: str | None = None) -> dict[str, Any]:
    return {"proposals": _store.proposals(status_filter)}


class ProposalIn(BaseModel):
    agent: str = "modelling"
    kind: str = "model_parameters"
    title: str = Field(..., min_length=1, max_length=200)
    summary: str = Field("", max_length=2000)
    payload: dict[str, Any] = {}
    cycle_id: str | None = None


@router.post("/pai/proposals")
def create_proposal(body: ProposalIn) -> dict[str, Any]:
    try:
        return {"proposal": _store.propose(
            agent=body.agent, kind=body.kind, title=body.title,
            summary=body.summary, payload=body.payload,
            cycle_id=body.cycle_id)}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


class DecideIn(BaseModel):
    decision: str
    note: str = Field("", max_length=500)


@router.post("/pai/proposals/{proposal_id}/decide")
def decide(proposal_id: str, body: DecideIn,
           request: Request) -> dict[str, Any]:
    _require_admin(request)
    try:
        return {"proposal": _store.decide(proposal_id, body.decision,
                                           body.note),
                "label": "decision recorded; application remains the "
                         "existing governed mechanisms"}
    except KeyError:
        raise HTTPException(status_code=404, detail="proposal not found")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


class ResearchIn(BaseModel):
    query: str = Field(..., min_length=1, max_length=200)
    sources: list[str] | None = None


@router.post("/pai/research/ingest")
def research_ingest(body: ResearchIn) -> dict[str, Any]:
    try:
        result = research.ingest(body.query, body.sources)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    queued = _store.queue_evidence(result["items"])
    _store.remember("scientific", {
        "query": result["query"], "sources": result["sources"],
        "queued": queued["added"]})
    _store.remember("agent", {"agent": "research", "action": "ingest",
                              "query": result["query"],
                              "added": queued["added"]})
    return {**result, "queued": queued}


@router.get("/pai/evidence-queue")
def evidence_queue(limit: int = 50) -> dict[str, Any]:
    return {"evidence_queue": _store.evidence_queue(
        max(1, min(limit, 200))),
        "label": "proposed evidence only — not authoritative"}


class ExperimentIn(BaseModel):
    organism: str = "pikachu"
    candidate: dict[str, float] | None = None
    seed: int = 42
    replications: int = Field(1, ge=1, le=20)
    propose: bool = False


@router.post("/pai/experiments/run")
def experiment_run(body: ExperimentIn) -> dict[str, Any]:
    """Run bounded experiment + independent QA; optionally queue a
    proposal for Stephen. Adopts nothing."""
    try:
        exp = experiments.run_experiment(
            organism=body.organism, candidate=body.candidate,
            seed=body.seed, replications=body.replications)
        qa = experiments.qa_validate_experiment(exp)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    _store.remember("simulation", {
        "experiment_id": exp["experiment_id"], "organism": exp["organism"],
        "candidate_params": exp["candidate_params"],
        "baseline_metrics": exp["baseline_metrics"],
        "candidate_metrics": exp["candidate_metrics"],
        "qa_passed": qa["passed"]})
    out: dict[str, Any] = {"experiment": exp, "qa": qa}
    if body.propose:
        prop = _store.propose(
            agent="modelling", kind="model_parameters",
            title=f"Pikachu bioelectric parameters {exp['experiment_id']}",
            summary="Candidate discharge/basal parameters from bounded "
                    "deterministic experiment; QA verdict attached.",
            payload={"experiment_id": exp["experiment_id"],
                     "candidate_params": exp["candidate_params"]})
        prop = _store.qa_validate(prop["id"], qa)
        out["proposal"] = prop
    return out


class CycleIn(BaseModel):
    cycle_id: str | None = None
    stage: str
    note: str = Field("", max_length=1000)
    agent: str = "orchestration"


@router.post("/pai/cycle/advance")
def cycle_advance(body: CycleIn) -> dict[str, Any]:
    try:
        return {"cycle": _store.cycle_advance(
            body.cycle_id, body.stage, body.note, body.agent)}
    except KeyError:
        raise HTTPException(status_code=404, detail="cycle not found")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.get("/pai/cycles")
def cycles() -> dict[str, Any]:
    return {"cycles": _store.cycles()}


@router.get("/pai/rsi-proposals")
def rsi_proposals() -> dict[str, Any]:
    """Existing RSI Lane 4 proposals, read-only (no apply path here)."""
    from .telemetry import _evolution, _store as _motion_store
    from ..telemetry.rsi_orchestrator import (
        build_proposals, load_visual_qa_candidates)
    visual_qa = load_visual_qa_candidates(
        os.environ.get("POKEBIO_VISUAL_QA_CANDIDATES"))
    result = build_proposals(
        telemetry_summary=_motion_store.summary(),
        evolution_status=_evolution.status(),
        visual_qa_candidates=visual_qa)
    return {**result, "label": "RSI Lane 4 proposals surfaced read-only; "
                               "bounded auto-apply remains its own gate"}
