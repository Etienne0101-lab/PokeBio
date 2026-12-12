"""Canonical evolution API (M3 Part B, /api/v1/canonical-evolution/).

Chains are canonical fictional data (PokéAPI evolution-chain),
distinct from biological interpretation. Eligibility guards
cannot be bypassed: POST /evolve returns 422 on ineligible.
A canonical evolution never creates a Darwinian species and
never touches the pedigree.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from . import chains as _chains
from . import evolution as _evo
from . import stages as _stages
from .triggers import trigger_catalog

router = APIRouter(prefix="/canonical-evolution", tags=["canonical-evolution"])


@router.get("")
def canonical_evolution_info() -> dict[str, Any]:
    return {
        "module": "canonical_evolution",
        "milestone": "M3 Part B — canonical individual evolution",
        "classification": "canonical_fictional_data",
        "coverage": _chains.coverage(),
        "rules": [
            "Canonical chains are fictional game data, distinct from "
            "biological interpretation (direct / functional / speculative).",
            "A canonical evolution never creates a Darwinian species; "
            "an emergent variant never enters a canonical chain.",
            "Eligibility guards cannot be bypassed (422 on ineligible).",
            "Evolution is triggered through the lifecycle (mature "
            "stage + trigger), never by a scheduler.",
            "Identity and lineage are preserved — same organism, new "
            "species stage.",
        ],
        "endpoints": [
            "GET /canonical-evolution/chains",
            "GET /canonical-evolution/chains/{species}",
            "GET /canonical-evolution/stages/{species}",
            "POST /canonical-evolution/eligibility",
            "POST /canonical-evolution/evolve",
            "GET /canonical-evolution/events",
            "POST /canonical-evolution/chains/sync",
        ],
    }


@router.get("/chains")
def list_chains() -> dict[str, Any]:
    return {"chains": _chains.list_chains(), **_chains.coverage()}


@router.get("/chains/{species}")
def get_chain_endpoint(species: str) -> dict[str, Any]:
    chain = _chains.get_chain(species)
    if chain is None:
        raise HTTPException(status_code=404,
                            detail=f"evolution chain unknown for {species}")
    return chain


@router.get("/stages/{species}")
def get_stages(species: str) -> dict[str, Any]:
    meta = _stages.stage_for(species)
    if meta is None:
        raise HTTPException(status_code=404,
                            detail=f"evolution stages unknown for {species}")
    return {"species": species.lower(), "stage": meta,
            "chain_stages": _stages.chain_stages(species)}


@router.get("/triggers")
def list_triggers() -> dict[str, Any]:
    return {"triggers": trigger_catalog()}


@router.post("/eligibility")
def eligibility(payload: dict[str, Any]) -> dict[str, Any]:
    facts = payload.get("organism", payload)
    context = payload.get("context", {})
    return _evo.evaluate_eligibility(facts, context)


@router.post("/evolve")
def evolve(payload: dict[str, Any]) -> dict[str, Any]:
    facts = payload.get("organism", payload)
    context = payload.get("context", {})
    try:
        event = _evo.evolve_organism_record(facts, context)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return {"evolved": True, "event": event}


@router.get("/events")
def list_events(organism_id: str | None = None) -> dict[str, Any]:
    return {"events": _evo.evolution_events(organism_id)}


@router.post("/chains/sync")
def sync_chains(payload: dict[str, Any]) -> dict[str, Any]:
    limit = int(payload.get("limit", 10))
    offset = int(payload.get("offset", 0))
    if limit > 50:
        raise HTTPException(status_code=400,
                            detail="limit > 50: sync incrementally")
    return _chains.sync_chains(limit=limit, offset=offset)
