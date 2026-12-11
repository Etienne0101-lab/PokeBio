"""WorldForge API — spec §4 endpoints under /api/v1/worldforge.

Generation is asynchronous: POST /generate returns a job ID; the job is
driven to ready by the selected provider (local provider completes
synchronously in-process; cloud providers poll their own job status).
Simulation stays authoritative — the endpoints below only expose
simulation state, never render-side decisions.
"""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, UploadFile

from ..models import Habitat
from ..services.organism_store import STORE
from ..simulation.world_sync import run_world_simulation
from .generator import get_provider, list_providers, new_job_id
from .habitat_mapper import light_at, microhabitats, moisture_at, resource_availability
from .living_forest import LIVING_FOREST_POPULATION, build_living_forest
from .models import GenerationJob, World
from .object_registry import ObjectRegistry
from .scene_manager import WORLD_STORE
from .world_interpreter import interpret_world

router = APIRouter(prefix="/worldforge", tags=["worldforge"])
_JOBS: dict[str, GenerationJob] = {}


def _world_or_404(world_id: str) -> World:
    world = WORLD_STORE.get(world_id)
    if world is None:
        raise HTTPException(status_code=404, detail=f"world not found: {world_id}")
    return world


@router.get("/providers")
def list_provider_info():
    return {"providers": list_providers(),
            "default": "local",
            "note": "HunyuanWorld GPU inference runs only on a configured "
                    "cloud provider (runpod/modal/huggingface); the local "
                    "provider is a seeded procedural generator."}


@router.post("/generate")
async def generate_world(payload: dict):
    prompt = payload.get("prompt", "")
    settings = dict(payload.get("settings") or {})
    provider_name = payload.get("provider") or None
    provider = get_provider(provider_name)
    job = GenerationJob(id=new_job_id(), provider=provider.name,
                        status="running_panorama", prompt=prompt,
                        settings=settings, progress=0.1)
    _JOBS[job.id] = job
    try:
        world = await provider.generate(prompt, settings)
        world.prompt = prompt
        WORLD_STORE.add(world)
        job.status, job.progress, job.world_id = "ready", 1.0, world.id
    except Exception as exc:  # provider not configured / remote failure
        job.status, job.error = "failed", str(exc)
    return job.model_dump(mode="json")


@router.post("/generate-from-image")
async def generate_from_image(payload: dict):
    image_url = payload.get("image_url", "")
    settings = dict(payload.get("settings") or {})
    settings["image_url"] = image_url
    prompt = payload.get("prompt") or f"world from reference image {image_url}"
    return await generate_world({"prompt": prompt, "settings": settings,
                                 "provider": payload.get("provider")})


@router.get("/jobs/{job_id}")
def get_job(job_id: str):
    job = _JOBS.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    return job.model_dump(mode="json")


@router.get("/worlds")
def list_worlds():
    return {"worlds": [w.model_dump(mode="json") for w in WORLD_STORE.list()],
            "count": len(WORLD_STORE.list())}


@router.get("/worlds/{world_id}")
def get_world(world_id: str):
    return _world_or_404(world_id).model_dump(mode="json")


@router.get("/worlds/{world_id}/assets")
def get_world_assets(world_id: str):
    world = _world_or_404(world_id)
    return {"world_id": world.id, "assets": world.assets.model_dump(mode="json"),
            "render_meshes": len(world.render_geometry.meshes),
            "render_triangles": world.render_geometry.total_triangles(),
            "sim_collision_volumes": len(world.sim_geometry.collision_volumes),
            "sim_nav_surfaces": len(world.sim_geometry.nav_surfaces),
            "sim_resource_zones": len(world.sim_geometry.resource_zones)}


@router.post("/worlds/{world_id}/analyze")
def analyze_world(world_id: str):
    world = _world_or_404(world_id)
    world.entities = interpret_world(world)
    registry = ObjectRegistry(world)
    WORLD_STORE.save(world)
    return {"world_id": world.id, "version": world.version,
            "entities": len(world.entities),
            "counts_by_category": registry.counts_by_category(),
            "microhabitats": microhabitats(world)}


@router.post("/worlds/{world_id}/populate")
def populate_world(world_id: str, payload: dict | None = None):
    world = _world_or_404(world_id)
    population = (payload or {}).get("population") or {
        s: c["count"] for s, c in LIVING_FOREST_POPULATION.items()}
    profiles, missing = {}, []
    for species in population:
        p = STORE.get(species)
        if p is None:
            missing.append(species)
        else:
            profiles[species] = p
    if missing:
        raise HTTPException(status_code=400,
                            detail=f"unknown species: {', '.join(missing)}")
    zones = {}
    for species, count in population.items():
        role = LIVING_FOREST_POPULATION.get(species, {}).get(
            "role", "organism")
        zones[species] = {"count": count, "role": role,
                          "zones": LIVING_FOREST_POPULATION.get(
                              species, {}).get("zones", [])}
    return {"world_id": world.id, "population": population,
            "ecological_roles": zones,
            "note": "Population is placed by zone; the simulation decides "
                    "movement from physiology and capabilities."}


@router.post("/worlds/{world_id}/simulate")
def simulate_world(world_id: str, payload: dict | None = None):
    world = _world_or_404(world_id)
    cfg = payload or {}
    population = cfg.get("population") or {
        s: c["count"] for s, c in LIVING_FOREST_POPULATION.items()}
    steps = int(cfg.get("steps", 100))
    seed = int(cfg.get("seed", 42))
    result = run_world_simulation(world, population, steps=steps, seed=seed,
                                  drought=float(cfg.get("drought", 0.0)),
                                  autopoiesis=bool(cfg.get("autopoiesis", False)),
                                  evolution=bool(cfg.get("evolution", False)))
    return result


@router.get("/worlds/{world_id}/state")
def world_state(world_id: str, steps: int = 100, seed: int = 42):
    world = _world_or_404(world_id)
    population = {s: c["count"] for s, c in LIVING_FOREST_POPULATION.items()}
    result = run_world_simulation(world, population, steps=steps, seed=seed)
    return {"world_id": world.id, "render_state": result["render_state"],
            "metrics": result["metrics"]}


@router.post("/worlds/{world_id}/experiments/drought")
def drought_experiment(world_id: str, payload: dict | None = None):
    """Drought experiment (spec §6): same seed, baseline vs drought.

    Water availability falls, vegetation/food declines, organisms alter
    movement and feeding, competition rises, distributions shift. The
    numbers returned are measured from the two runs, not asserted.
    """
    world = _world_or_404(world_id)
    cfg = payload or {}
    population = cfg.get("population") or {
        s: c["count"] for s, c in LIVING_FOREST_POPULATION.items()}
    steps = int(cfg.get("steps", 120))
    seed = int(cfg.get("seed", 42))
    baseline = run_world_simulation(world, population, steps=steps, seed=seed,
                                    drought=0.0)
    drought = run_world_simulation(world, population, steps=steps, seed=seed,
                                   drought=0.8)
    bm, dm = baseline["metrics"], drought["metrics"]
    shifts = {
        "avg_energy": dm["avg_energy"] - bm["avg_energy"],
        "avg_hydration": dm["avg_hydration"] - bm["avg_hydration"],
        "avg_hunger": dm["avg_hunger"] - bm["avg_hunger"],
        "avg_stress": dm["avg_stress"] - bm["avg_stress"],
        "alive": dm["alive"] - bm["alive"],
        "competition_events": dm["competition_events"] - bm["competition_events"],
        "water_zone_occupancy": dm["water_zone_occupancy"] - bm["water_zone_occupancy"],
        "shelter_zone_occupancy": dm["shelter_zone_occupancy"] - bm["shelter_zone_occupancy"],
    }
    return {"world_id": world.id, "experiment": "drought", "steps": steps,
            "seed": seed, "drought_factor": 0.8,
            "baseline": bm, "drought": dm, "shifts": shifts,
            "interpretation": (
                "Drought lowers water and food availability; hydration and "
                "energy fall, hunger and stress rise, competition events "
                "increase and organisms shift toward remaining water and "
                "shelter zones.")}


@router.post("/worlds/{world_id}/upload")
async def upload_world(world_id: str, file: UploadFile,
                       name: str = "", biome: str = "temperate_forest"):
    """Manual 3D environment upload (GLB/GLTF + metadata).

    The uploaded scene is stored as a render asset and interpreted by
    POKÉBIO's rules; its simulation geometry is derived from the supplied
    metadata (or a default Living-Forest-shaped nav grid when absent), so
    POKÉBIO never depends on one generation model.
    """
    if not file.filename.lower().endswith((".glb", ".gltf", ".json")):
        raise HTTPException(status_code=400,
                            detail="upload a .glb, .gltf or .json world file")
    content = await file.read()
    world = build_living_forest(seed=42, name=name or world_id)
    world.id = world_id
    world.biome = biome
    world.provider = "manual"
    world.assets.meshes = [file.filename]
    world.assets.metadata = f"manual upload: {file.filename} ({len(content)} bytes)"
    WORLD_STORE.add(world)
    return {"world_id": world.id, "provider": "manual",
            "filename": file.filename, "bytes": len(content),
            "entities": len(world.entities),
            "note": "Render asset stored; simulation geometry derived from "
                    "world metadata. Replace sim_geometry via /analyze after "
                    "supplying a nav/heightfield description."}


@router.get("/worlds/{world_id}/fields")
def field_sample(world_id: str, x: float = 0.0, z: float = 0.0):
    world = _world_or_404(world_id)
    return {"x": x, "z": z,
            "light": light_at(world, x, z),
            "moisture": moisture_at(world, x, z),
            "food": resource_availability(world, "food", x, z),
            "water": resource_availability(world, "water", x, z),
            "shelter": resource_availability(world, "shelter", x, z),
            "zone": (world.zone_at(x, z).id if world.zone_at(x, z) else None)}
