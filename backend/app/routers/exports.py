"""Export APIs — spec §19.9."""
import uuid
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from ..services.export_service import build_organism_package, package_file_list
from ..services.organism_store import STORE

router = APIRouter(prefix="/exports", tags=["exports"])
_JOBS: dict[str, dict] = {}

@router.post("/organism")
def export_organism(payload: dict):
    profile = STORE.get(payload.get("pokemon", ""))
    if profile is None:
        raise HTTPException(status_code=404, detail="organism not found")
    data = build_organism_package(profile)
    job_id = str(uuid.uuid4())
    _JOBS[job_id] = {"id": job_id, "type": "organism", "organism": profile.pokemon,
                     "status": "ready", "files": package_file_list(),
                     "size_bytes": len(data)}
    _JOBS[job_id]["_bytes"] = data
    return {"job_id": job_id, "status": "ready", "files": package_file_list(),
            "download_url": f"/api/v1/exports/{job_id}"}

@router.post("/behavior")
def export_behavior(payload: dict):
    profile = STORE.get(payload.get("pokemon", ""))
    if profile is None:
        raise HTTPException(status_code=404, detail="organism not found")
    return {"job_id": str(uuid.uuid4()), "status": "ready",
            "behavior_tree": profile.behavior_tree.model_dump(mode="json")}

@router.post("/physiology")
def export_physiology(payload: dict):
    profile = STORE.get(payload.get("pokemon", ""))
    if profile is None:
        raise HTTPException(status_code=404, detail="organism not found")
    return {"job_id": str(uuid.uuid4()), "status": "ready",
            "physiology": profile.physiology.model_dump(mode="json"),
            "params": profile.physiology_params.model_dump(mode="json")}

@router.post("/simulation")
def export_simulation(payload: dict):
    return {"job_id": str(uuid.uuid4()), "status": "ready",
            "simulation_id": payload.get("simulation_id"),
            "note": "Simulation config + metrics export."}

@router.get("/{job_id}")
def get_export(job_id: str):
    job = _JOBS.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="export job not found")
    if "_bytes" in job:
        return Response(content=job["_bytes"],
                        media_type="application/zip",
                        headers={"Content-Disposition":
                                 f"attachment; filename={job['organism']}-pokebio-v1.zip"})
    return {k: v for k, v in job.items() if not k.startswith("_")}
