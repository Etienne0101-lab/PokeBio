"""Read-only view of the persistent automation world (2026-12-12).

The Modal cron advances the Living Forest every 15 minutes and
persists ``automation/world_state.json`` on the state Volume (see
backend/modal_backend_app.py). Until now nothing could *see* that
world over HTTP: the frontend tandem viewer could only inhabit the
generated GLB with organisms from a fresh Live Simulation run.

``GET /api/v1/persistent-world`` closes that gap. It is strictly
read-only — it never advances, mutates, or writes state — and maps
the persisted agents into the same render DTO the Live Simulation
returns (``WorldAgentState`` in the frontend), so the habitat and
the generated-world tandem viewer can display the actual persistent
population: same individuals, sleep states, chronotypes, and
physiology the automation last persisted.

Coordinates: the ecosystem model lives on a 0..100 x/y grid; the
render contract is metres centred on the origin. ``terrain_size_m``
(default 240, the Living Forest terrain) scales grid -> metres:
``(grid / 100 - 0.5) * terrain_size_m``. Ground height is the
renderer's job (heightfield sampling), so y is 0 here.

State location: ``$POKEBIO_STATE_DIR/automation/world_state.json``
(Modal sets POKEBIO_STATE_DIR=/state). When no state file exists
(local dev without the Volume) the endpoint 404s honestly instead
of inventing a world; the frontend falls back to Live Simulation.

Freshness: the API container reloads the Volume at start and scales
to zero after 60 idle seconds, so a warm container can serve state
at most one container-lifetime old. ``last_tick_at`` in the payload
is the authoritative timestamp — display it, don't assume "now".
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse

router = APIRouter(tags=["persistent-world"])

_GRID_SIZE = 100.0
_SLEEP_STATES = {"asleep", "waking", "active", "drowsy"}
_CHRONOTYPES = {"diurnal", "nocturnal", "crepuscular", "cathemeral"}


def _state_path() -> Path:
    base = os.environ.get("POKEBIO_STATE_DIR", "/state")
    return Path(base) / "automation" / "world_state.json"


def _num(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _compartment_biomes(state: dict[str, Any]) -> dict[str, str]:
    """compartment_id -> biome, from persisted environment dynamics
    when present, else the default compartment layout."""
    dynamics = state.get("dynamics") or {}
    env = dynamics.get("environment") if isinstance(dynamics, dict) else None
    mapping: dict[str, str] = {}
    if isinstance(env, dict):
        for row in env.get("compartments") or []:
            if isinstance(row, dict) and row.get("id") and row.get("biome"):
                mapping[str(row["id"])] = str(row["biome"])
    if not mapping:
        try:
            from ..environment import default_environment
            mapping = {cid: c.biome_id for cid, c in
                       default_environment().compartments.items()}
        except Exception:
            mapping = {}
    return mapping


def _render_agent(agent: dict[str, Any], terrain_size_m: float,
                  compartment_biomes: dict[str, str] | None = None,
                  ) -> dict[str, Any]:
    phys = agent.get("physiology") or {}
    sleep = agent.get("sleep_state") or {}
    sleep_state = sleep.get("state") if isinstance(sleep, dict) else None
    chronotype = agent.get("chronotype")
    compartment_id = agent.get("compartment_id") or None
    env_comfort_raw = agent.get("env_comfort")
    try:
        env_comfort = (round(float(env_comfort_raw), 4)
                       if env_comfort_raw is not None else None)
    except (TypeError, ValueError):
        env_comfort = None
    x = (_num(agent.get("x"), _GRID_SIZE / 2) / _GRID_SIZE - 0.5) * terrain_size_m
    z = (_num(agent.get("y"), _GRID_SIZE / 2) / _GRID_SIZE - 0.5) * terrain_size_m
    return {
        "id": str(agent.get("id", "")),
        "species": str(agent.get("species", "")),
        "position": [round(x, 2), 0.0, round(z, 2)],
        "behavior": agent.get("behavior") or agent.get("routine") or "idle",
        "alive": bool(agent.get("alive", True)),
        "energy": round(_num(phys.get("energy"), 0.8), 3),
        "hydration": round(_num(phys.get("hydration"), 0.8), 3),
        "hunger": round(_num(phys.get("hunger"), 0.3), 3),
        "stress": round(_num(phys.get("stress"), 0.1), 3),
        "capabilities": [],
        "sleep_state": sleep_state if sleep_state in _SLEEP_STATES else None,
        "chronotype": chronotype if chronotype in _CHRONOTYPES else None,
        "age_ticks": agent.get("age_ticks"),
        "dev_stage": agent.get("dev_stage"),
        "parents": agent.get("parents") or [],
        "routine_state": agent.get("routine_state"),
        # Virtual-environment placement (additive; null when the
        # persisted state predates environments or feature was off).
        "compartment_id": compartment_id,
        "env_comfort": env_comfort,
        "biome": ((compartment_biomes or {}).get(compartment_id)
                  if compartment_id else None),
    }


@router.get("/persistent-world")
def persistent_world(
    terrain_size_m: float = Query(default=240.0, gt=0, le=10000),
) -> JSONResponse:
    path = _state_path()
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise HTTPException(
            status_code=404,
            detail="No persistent world state yet — the automation "
                   "has not persisted a run on this deployment.")
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Persistent world state unreadable: {exc}")
    if not isinstance(state, dict):
        raise HTTPException(status_code=503,
                            detail="Persistent world state malformed.")
    compartment_biomes = _compartment_biomes(state)
    agents = [
        _render_agent(a, terrain_size_m, compartment_biomes)
        for a in (state.get("agents") or []) if isinstance(a, dict)
    ]
    # Environment summary block (additive; nulls when no environment
    # dynamics persisted yet).
    dynamics = state.get("dynamics") or {}
    env = dynamics.get("environment") if isinstance(dynamics, dict) else None
    env_stats = env.get("stats") if isinstance(env, dict) else None
    alive_agents = [a for a in agents if a["alive"]]
    comforts = [a["env_comfort"] for a in alive_agents
                if a["env_comfort"] is not None]
    occupied = {a["compartment_id"] for a in alive_agents
                if a["compartment_id"]}
    samples = int((env_stats or {}).get("comfort_samples") or 0)
    if comforts:
        mean_comfort = round(sum(comforts) / len(comforts), 4)
    elif samples > 0:
        mean_comfort = round(
            float((env_stats or {}).get("comfort_sum") or 0.0) / samples, 4)
    else:
        mean_comfort = None
    environment = {
        "enabled": isinstance(env, dict) and bool(env.get("compartments")),
        "tick": env.get("tick") if isinstance(env, dict) else None,
        "occupied_compartments": len(occupied),
        "mean_comfort": mean_comfort,
        "comfort_samples": samples,
        "migrations_total": (env_stats or {}).get("migrations"),
        "roam_decisions": (env_stats or {}).get("roam_decisions"),
    }
    recent = state.get("recent_events") or []
    payload = {
        "source": "persistent_automation",
        "read_only": True,
        "world_tick": state.get("world_tick"),
        "run_count": state.get("run_count"),
        "last_tick_at": state.get("last_tick_at"),
        "last_phase": state.get("last_phase"),
        "solar": state.get("solar"),
        "population": sum(1 for a in agents if a["alive"]),
        "agents": agents,
        "environment": environment,
        "metrics": state.get("metrics") or {},
        # Trimmed: the full events carry continuity hashes the
        # frontend does not need.
        "recent_events": [
            {k: e.get(k) for k in (
                "type", "at", "world_tick", "phase", "light_level",
                "population", "steps")}
            for e in recent[-20:] if isinstance(e, dict)
        ],
        "note": "Read-only snapshot of the persistent automation "
                "world; the 15-minute cron remains authoritative. "
                "last_tick_at is when this state was persisted.",
    }
    return JSONResponse(payload, headers={"Cache-Control": "no-store"})
