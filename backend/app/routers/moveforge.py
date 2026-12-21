"""MoveForge API — /api/v1/moveforge/*"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from ..moveforge import planner, registry, validation
from ..moveforge.effects import apply_cost, cost_model
from ..moveforge.interpreter import interpret

router = APIRouter(prefix="/moveforge", tags=["moveforge"])


@router.get("/status")
def status():
    v = validation.validate()
    return {"system": "MoveForge", "ok": v["ok"], "coverage": v["coverage"],
            "evidence_classes": v["evidence_classes"],
            "ip_note": "Move data: PokéAPI factual reference data. 3D models "
                       "remain URL-only runtime loads, never bundled."}


@router.get("/species")
def species():
    return {"species": [registry.species_info(s)
                        for s in registry.species_names()],
            "count": len(registry.species_names())}


@router.get("/species/{species}/moves")
def species_moves(species: str, generation: int | None = None,
                  scope: str = Query("all", pattern="^(all|gen1|gen1-moves|later)$"),
                  method: str | None = None, type: str | None = None,
                  category: str | None = None,
                  max_level: int | None = None,
                  interpreted: bool = False):
    pool = registry.learnset(species, generation=generation, scope=scope,
                             method=method, move_type=type,
                             category=category, max_level=max_level)
    if pool is None:
        raise HTTPException(404, f"unknown species {species}")
    if interpreted:
        for mv in pool["moves"]:
            mv["interpretation"] = interpret(mv)
            mv["cost"] = cost_model(mv, stab=mv["stab"])
    return pool


@router.get("/moves")
def moves(type: str | None = None, category: str | None = None,
          generation: int | None = None, q: str | None = None):
    out = registry.all_moves()
    if type:
        out = [m for m in out if m["type"] == type]
    if category:
        out = [m for m in out if m["category"] == category]
    if generation:
        out = [m for m in out if m["generation"] == generation]
    if q:
        out = [m for m in out if q.lower() in m["name"]]
    return {"count": len(out), "moves": out}


@router.get("/moves/{name}")
def move_detail(name: str):
    mv = registry.move_by_name(name)
    if not mv:
        raise HTTPException(404, f"unknown move {name}")
    learners = [s for s in registry.species_names()
                if registry.can_learn(s, name)]
    return {**mv, "interpretation": interpret(mv),
            "cost": cost_model(mv), "learned_by_gen1": learners,
            "learned_by_count": len(learners)}


class PlanRequest(BaseModel):
    species: str
    generation: int | None = None
    top_n: int = Field(8, ge=1, le=30)
    context: dict = {}


@router.post("/plan")
def plan(req: PlanRequest):
    result = planner.plan(req.species, req.context,
                          generation=req.generation, top_n=req.top_n)
    if result is None:
        raise HTTPException(404, f"unknown species {req.species}")
    return result


class ExecuteRequest(BaseModel):
    species: str
    move: str
    generation: int | None = None
    state: dict = {}
    weather: str | None = None
    terrain: str | None = None
    force: bool = False


@router.post("/execute")
def execute(req: ExecuteRequest):
    info = registry.species_info(req.species)
    mv = registry.move_by_name(req.move)
    if not info:
        raise HTTPException(404, f"unknown species {req.species}")
    if not mv:
        raise HTTPException(404, f"unknown move {req.move}")
    if not registry.can_learn(req.species, req.move,
                              generation=req.generation):
        raise HTTPException(
            422, f"{req.species} cannot learn {req.move}"
                 + (f" in generation {req.generation}"
                    if req.generation else ""))
    stab = mv["type"] in info["types"]
    cost = cost_model(mv, stab=stab, weather=req.weather,
                      terrain=req.terrain)
    energy = float(req.state.get("energy", 0.85))
    if cost["energy"] > max(0.0, energy - 0.02) and not req.force:
        raise HTTPException(
            409, f"insufficient energy ({energy:.2f}) for {req.move} "
                 f"(cost {cost['energy']:.3f}); rest or force")
    interp = interpret(mv)
    return {
        "species": req.species.lower(), "move": mv, "stab": stab,
        "interpretation": interp, "cost": cost,
        "physiology": apply_cost(req.state, cost),
        "environment": {"weather": req.weather, "terrain": req.terrain,
                        "notes": cost["environment_notes"]},
        "execution_plan": interp["animation"]["phases"],
        "effect": interp["effect"],
        "label": "simulated execution against supplied physiology state; "
                 "persistent world untouched",
    }


@router.get("/validate")
def validate():
    return validation.validate()
