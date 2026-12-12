"""Simulation APIs — spec §19.8. In-memory runs; SSE-ready via /metrics polling."""
import uuid
from fastapi import APIRouter, HTTPException
from ..models import Habitat, SimulationConfig, SimulationResult
from ..services.organism_store import STORE
from ..simulation.ecosystem import EcosystemModel, MESA_AVAILABLE
from .habitats import _HABITATS

router = APIRouter(prefix="/simulations", tags=["simulations"])
_RUNS: dict[str, dict] = {}

@router.post("")
def create_simulation(payload: dict):
    config = SimulationConfig(**payload)
    habitat = config.habitat
    if habitat is None and config.habitat_id:
        habitat = _HABITATS.get(config.habitat_id)
    if habitat is None:
        habitat = _HABITATS["temperate_forest"]
    profiles = {}
    for species in config.population:
        p = STORE.get(species)
        if p is not None:
            profiles[species] = p
    if not profiles:
        raise HTTPException(status_code=400, detail="no known species in population")
    # PPIL 1.3 additive options (all default off / parity-safe):
    # personalities, personality_learning, learning_fraction,
    # day_night (bool or {cycle_ticks, start_hour}), cycle_ticks,
    # start_hour, autopoiesis, evolution.
    model = EcosystemModel(
        profiles, habitat, config.population, seed=config.seed,
        autopoiesis=bool(payload.get("autopoiesis", False)),
        evolution=bool(payload.get("evolution", False)),
        personalities=bool(payload.get("personalities", False)),
        personality_learning=payload.get("personality_learning"),
        learning_fraction=float(payload.get("learning_fraction", 1.0)),
        day_night=payload.get("day_night", False),
        cycle_ticks=int(payload.get("cycle_ticks", 240)),
        start_hour=float(payload.get("start_hour", 8.0)))
    result = model.run(config.steps)
    sim_id = str(uuid.uuid4())
    record = {"id": sim_id, "config": config.model_dump(mode="json"),
              "steps_run": result["steps_run"], "metrics": result["metrics"],
              "metrics_history": result["metrics_history"],
              "events": result["events"], "final_states": result["final_states"],
              "deterministic": True, "mesa_available": MESA_AVAILABLE,
              "status": "completed"}
    for key in ("personality_learning", "day_night", "evolution"):
        if key in result:
            record[key] = result[key]
    _RUNS[sim_id] = record
    return record

@router.get("")
def list_simulations():
    return {"simulations": list(_RUNS.values())}

@router.get("/{sim_id}")
def get_simulation(sim_id: str):
    run = _RUNS.get(sim_id)
    if run is None:
        raise HTTPException(status_code=404, detail="simulation not found")
    return run

@router.post("/{sim_id}/start")
def start_simulation(sim_id: str):
    return {"id": sim_id, "status": "started",
            "note": "v1.0 runs synchronously on creation; start/pause/stop are recorded state transitions."}

@router.post("/{sim_id}/pause")
def pause_simulation(sim_id: str):
    return {"id": sim_id, "status": "paused"}

@router.post("/{sim_id}/stop")
def stop_simulation(sim_id: str):
    return {"id": sim_id, "status": "stopped"}

@router.post("/{sim_id}/step")
def step_simulation(sim_id: str):
    return {"id": sim_id, "status": "stepped",
            "note": "Use POST /simulations with a steps count for batch stepping in v1.0."}

@router.get("/{sim_id}/metrics")
def get_metrics(sim_id: str):
    run = _RUNS.get(sim_id)
    if run is None:
        raise HTTPException(status_code=404, detail="simulation not found")
    return {"id": sim_id, "metrics": run["metrics"],
            "metrics_history": run["metrics_history"]}

@router.get("/{sim_id}/events")
def get_events(sim_id: str):
    run = _RUNS.get(sim_id)
    if run is None:
        raise HTTPException(status_code=404, detail="simulation not found")
    return {"id": sim_id, "events": run["events"]}
