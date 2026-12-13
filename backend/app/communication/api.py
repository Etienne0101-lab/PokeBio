"""PUCP API — Communication Observatory contract (additive).

Simulation models own isolated engines (like the trait registry) and
persist through world dynamics; when persisted communication state
exists (automation flag on), events/conventions serve from it so the
Observatory sees the living world. The process-global engine serves
API-driven exchanges otherwise. Nothing here mutates automation state.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .engine import CommunicationEngine, render_event
from .protocol import SemanticIntent, vocabulary
from .repertoire import repertoire_for

router = APIRouter(prefix="/communication", tags=["communication"])

ENGINE = CommunicationEngine()


def _persisted_engine() -> CommunicationEngine | None:
    """Restore the persistent world's communication engine, if any."""
    base = os.environ.get("POKEBIO_STATE_DIR", "/state")
    path = Path(base) / "automation" / "world_state.json"
    try:
        state = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    dynamics = state.get("dynamics") if isinstance(state, dict) else None
    payload = (dynamics.get("communication")
               if isinstance(dynamics, dict) else None)
    if not isinstance(payload, dict) or not payload:
        return None
    engine = CommunicationEngine()
    try:
        result = engine.restore(payload)
    except Exception:
        return None
    return engine if result.get("restored") else None


def _serving_engine() -> tuple[CommunicationEngine, str]:
    persisted = _persisted_engine()
    if persisted is not None:
        return persisted, "persistent_automation"
    return ENGINE, "api_communication_engine"


class InterpretRequest(BaseModel):
    mode: str = "observer"
    event: dict[str, Any] | None = None
    sender_id: str = "sender_001"
    sender_species: str = "pikachu"
    receiver_id: str = "receiver_001"
    receiver_species: str = "bulbasaur"
    intent: dict[str, Any] = Field(
        default_factory=lambda: {"primary": "resource_discovery",
                                 "target": "food", "urgency": 0.35})
    tick: int = 0
    context: dict[str, Any] = Field(default_factory=dict)
    observers: list[dict[str, str]] = Field(default_factory=list)
    population: str = "default"
    record: bool = True


@router.get("/vocabulary")
def get_vocabulary() -> dict[str, Any]:
    return vocabulary()


@router.get("/events")
def get_events(organism: str | None = None,
               limit: int = 50) -> dict[str, Any]:
    engine, source = _serving_engine()
    return {"events": engine.recent_events(organism, limit),
            "stats": engine.stats,
            "source": source}


@router.get("/conventions")
def get_conventions(population: str | None = None) -> dict[str, Any]:
    engine, source = _serving_engine()
    conventions = engine.convention_list(population)
    return {"conventions": conventions, "count": len(conventions),
            "source": source,
            "established": sum(1 for c in conventions if c["established"])}


@router.get("/repertoire/{species}")
def get_repertoire(species: str) -> dict[str, Any]:
    repertoire = repertoire_for(species)
    if repertoire["species_id"] is None:
        raise HTTPException(404, f"unknown Gen-1 species: {species}")
    return repertoire


@router.post("/interpret")
def post_interpret(req: InterpretRequest) -> dict[str, Any]:
    if req.mode not in ("observer", "semantic", "natural"):
        raise HTTPException(422, "mode must be observer|semantic|natural")
    if req.event is not None:
        return {"rendering": render_event(req.event, req.mode),
                "event": req.event}
    try:
        intent = SemanticIntent.from_dict(req.intent)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    engine = ENGINE if req.record else CommunicationEngine()
    event = engine.communicate(
        req.sender_id, req.sender_species, req.receiver_id,
        req.receiver_species, intent, tick=req.tick, context=req.context,
        observers=[(o.get("id", ""), o.get("species", ""))
                   for o in req.observers if o.get("id")],
        population=req.population)
    return {"rendering": render_event(event, req.mode), "event": event}
