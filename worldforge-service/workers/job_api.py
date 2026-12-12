"""Shared job protocol for WorldForge GPU workers (Modal + HF Space).

Every worker speaks the same HTTP contract, which is what the POKÉBIO
backend's remote providers call (see backend/app/worldforge/generator.py):

    POST /generate  {"prompt", "image_url"?, "settings"?, "stage"?,
                      "world_id"?}
                    -> 200 {"job_id", "status": "queued", "world_id": ...}
    GET  /jobs/{job_id}
                    -> {"job_id", "stage", "status", "progress",
                        "world_id"?, "error"?, "result"?}
    GET  /worlds/{world_id}
                    -> {"world_id", "provider", "prompt",
                        "panorama": {"panorama_id", "image_url"},
                        "scene": {"mesh_url", "texture_urls",
                                  "semantic_objects", "metadata"},
                        "assets": {"panorama": ..., "mesh": ...}}
    GET  /worlds/{world_id}/assets/{filename}   (panorama.png / scene.glb)
    GET  /health    -> {"ok": true, "provider": "hunyuanworld", ...}

Generation is asynchronous by design: a full world takes minutes, so
POST /generate only enqueues and returns immediately; the caller polls
GET /jobs/{id}. ``stage`` is "panorama", "scene" or "full" (default):
the backend runs the two stages as two jobs so the panorama can be
inspected/reused between them. Both stages share one ``world_id``
(the backend passes the panorama job's world_id into the scene job),
so GET /worlds/{id} merges both stages' results.

Job state lives in JSON files under ``jobs_dir`` (a Modal Volume or the
Space's disk on the worker side), so a status poll can be served by any
container, not just the one running the job. Asset URLs are
``{base_url}/worlds/{world_id}/assets/{filename}`` — ``base_url`` is the
worker's public URL, set at deploy time (Modal web URL / Space URL).
Progress is coarse (stage boundaries only): the upstream subprocesses
do not report per-step progress.
"""
from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse

STATUSES = ("queued", "running_panorama", "running_scene", "converting",
            "ready", "failed")


def new_job_id() -> str:
    return f"wfjob-{uuid.uuid4().hex[:12]}"


class JobStore:
    """Filesystem-backed job store (JSON files, one per job)."""

    def __init__(self, jobs_dir: str | Path):
        self.dir = Path(jobs_dir)
        self.dir.mkdir(parents=True, exist_ok=True)

    def _path(self, job_id: str) -> Path:
        if "/" in job_id or "\\" in job_id or job_id.startswith("."):
            raise ValueError(f"bad job id: {job_id!r}")
        return self.dir / f"{job_id}.json"

    def create(self, stage: str, prompt: str, image_url: Optional[str],
               settings: dict, world_id: Optional[str] = None) -> dict:
        job = {"job_id": new_job_id(), "stage": stage, "status": "queued",
               "progress": 0.0, "prompt": prompt, "image_url": image_url,
               "settings": settings, "world_id": world_id, "error": None,
               "result": None, "created_at": time.time(),
               "updated_at": time.time()}
        self.save(job)
        return job

    def save(self, job: dict) -> None:
        job["updated_at"] = time.time()
        tmp = self._path(job["job_id"]).with_suffix(".json.tmp")
        tmp.write_text(json.dumps(job, indent=2))
        tmp.replace(self._path(job["job_id"]))

    def get(self, job_id: str) -> Optional[dict]:
        path = self._path(job_id)
        if not path.exists():
            return None
        return json.loads(path.read_text())

    def update(self, job_id: str, **fields) -> Optional[dict]:
        job = self.get(job_id)
        if job is None:
            return None
        job.update(fields)
        self.save(job)
        return job

    def jobs_for_world(self, world_id: str) -> list[dict]:
        out = []
        for path in sorted(self.dir.glob("wfjob-*.json")):
            try:
                job = json.loads(path.read_text())
            except Exception:
                continue
            if job.get("world_id") == world_id and job.get("result"):
                out.append(job)
        return out


def asset_url(base_url: str, world_id: str, filename: str) -> str:
    rel = f"/worlds/{world_id}/assets/{filename}"
    return (base_url.rstrip("/") + rel) if base_url else rel


def make_runner(jobs_dir: str | Path, base_url: str = ""):
    """Build the stage runner shared by the Modal and HF workers.

    Runs the real pipeline (upstream_adapter via pipeline.py) in a
    thread. ``settings`` may carry: seed, quantize, enable_cache,
    labels_fg1, labels_fg2, classes, timeout_s, panorama (for stage 2:
    {"panorama_id", "image_url"}).
    """
    from hunyuanworld.pipeline import (
        PipelineConfig, generate_panorama, generate_scene,
    )
    from hunyuanworld.upstream_adapter import (
        DEFAULT_LABELS_FG1, DEFAULT_LABELS_FG2, new_world_id,
    )

    jobs = Path(jobs_dir)

    def _effective_quantize(settings: dict) -> bool:
        """FP8 "lite" path. Forced on when the attached GPU has < 32 GB
        VRAM (A10G/L4/RTX 4090 class): the full bf16 pipeline needs ~32 GB
        and would OOM there. Full-size GPUs (A100-40/80, L40S) run bf16
        unless the caller asked for FP8."""
        if settings.get("quantize"):
            return True
        try:
            import torch
            if torch.cuda.is_available():
                total = torch.cuda.get_device_properties(0).total_memory
                return total < 32 * 1024 ** 3
        except Exception:
            pass
        return False

    def _config(settings: dict) -> PipelineConfig:
        return PipelineConfig(
            quantize=_effective_quantize(settings),
            enable_cache=bool(settings.get("enable_cache", True)),
            seed=int(settings.get("seed", 42)),
            labels_fg1=tuple(settings.get("labels_fg1") or DEFAULT_LABELS_FG1),
            labels_fg2=tuple(settings.get("labels_fg2") or DEFAULT_LABELS_FG2),
            classes=str(settings.get("classes", "outdoor")),
            timeout_s=int(settings.get("timeout_s", 1800)),
            jobs_dir=str(jobs),
        )

    def _panorama_payload(pano, world_id: str) -> dict:
        return {"panorama_id": pano.panorama_id,
                "image_url": asset_url(base_url, world_id, "panorama.png")}

    def _download(url: str, dest: Path) -> None:
        import httpx
        with httpx.Client(timeout=300.0, follow_redirects=True) as client:
            r = client.get(url)
            r.raise_for_status()
            dest.write_bytes(r.content)

    def run_stage(stage: str, job: dict,
                  progress: Callable[[float, str], None]) -> dict:
        settings = dict(job.get("settings") or {})
        cfg = _config(settings)
        world_id = job.get("world_id") or new_world_id()
        prompt = job.get("prompt", "")
        result: dict[str, Any] = {"world_id": world_id,
                                  "provider": "hunyuanworld",
                                  "prompt": prompt}
        pano = None
        if stage in ("panorama", "full"):
            progress(0.05, "running_panorama")
            image_path = job.get("image_url")
            local_image = None
            if image_path and image_path.startswith(("http://", "https://")):
                local_image = jobs / world_id / "reference.png"
                local_image.parent.mkdir(parents=True, exist_ok=True)
                _download(image_path, local_image)
                image_path = str(local_image)
            pano = generate_panorama(prompt, image_path=image_path, config=cfg)
            world_id = str(pano.metadata.get("world_id") or world_id)
            result["world_id"] = world_id
            result["panorama"] = _panorama_payload(pano, world_id)
            result["assets"] = {"panorama": result["panorama"]["image_url"]}
            progress(0.45, "running_panorama")
        if stage in ("scene", "full"):
            progress(0.5, "running_scene")
            if pano is None:
                pano_ref = settings.get("panorama") or {}
                pano_url = pano_ref.get("image_url") or job.get("image_url") or ""
                pano_id = pano_ref.get("panorama_id") or f"pano-{world_id[3:]}"
                local_pano = jobs / world_id / "panorama.png"
                local_pano.parent.mkdir(parents=True, exist_ok=True)
                if pano_url.startswith(("http://", "https://")):
                    _download(pano_url, local_pano)
                elif pano_url:
                    local_pano = Path(pano_url)
                from hunyuanworld.pipeline import PanoramaResult
                pano = PanoramaResult(panorama_id=pano_id, prompt=prompt,
                                      image_path=str(local_pano),
                                      metadata={"world_id": world_id})
                result["panorama"] = _panorama_payload(pano, world_id)
            progress(0.55, "running_scene")
            scene = generate_scene(pano, config=cfg)
            progress(0.9, "converting")
            mesh_name = Path(scene.mesh_path).name
            result["scene"] = {
                "mesh_url": asset_url(base_url, world_id, mesh_name),
                "texture_urls": [asset_url(base_url, world_id, Path(p).name)
                                 for p in scene.texture_paths],
                "semantic_objects": scene.semantic_objects,
                "metadata": scene.metadata}
            result["assets"] = {**result.get("assets", {}),
                                "mesh": result["scene"]["mesh_url"]}
        return result

    return run_stage


def build_app(store: JobStore,
              run_stage: Callable[[str, dict, Callable[[float, str], None]], dict],
              jobs_dir: str | Path, base_url: str = "",
              worker_token: str = "",
              sync_write: Optional[Callable[[], None]] = None,
              sync_read: Optional[Callable[[], None]] = None) -> FastAPI:
    """Build the worker API. ``run_stage`` runs one stage synchronously
    (blocking — it is executed in a thread).

    ``sync_write`` / ``sync_read`` are optional shared-store sync hooks
    for hosts where the job store lives on a snapshot-synced volume
    (Modal): the API container and the GPU worker container each mount
    their own snapshot, so writes must be committed to become visible
    across containers and reads must reload first. Without this the
    worker's terminal-state updates silently no-op (the job file is
    absent from its snapshot, so JobStore.update finds nothing) and
    the API serves stale "queued" forever — diagnosed 2026-12-11
    after the first successful generation. Hosts with a plain shared
    filesystem (RunPod/HF) pass neither hook.
    """
    app = FastAPI(title="POKÉBIO WorldForge worker")

    def _auth(authorization: Optional[str] = Header(default=None)):
        if worker_token and authorization != f"Bearer {worker_token}":
            raise HTTPException(status_code=401, detail="bad worker token")

    @app.get("/health")
    def health():
        return {"ok": True, "provider": "hunyuanworld",
                "model": os.environ.get("HUNYUANWORLD_MODEL_ID",
                                        "tencent/HunyuanWorld-1")}

    @app.post("/generate", dependencies=[Depends(_auth)])
    async def generate(payload: dict):
        prompt = payload.get("prompt", "")
        stage = payload.get("stage", "full")
        if stage not in ("panorama", "scene", "full"):
            raise HTTPException(status_code=400,
                                detail=f"unknown stage: {stage!r}")
        job = store.create(stage, prompt, payload.get("image_url"),
                           dict(payload.get("settings") or {}),
                           world_id=payload.get("world_id"))
        if sync_write is not None:
            sync_write()  # make the job file visible to the worker

        def _progress(frac: float, status: str):
            store.update(job["job_id"], progress=frac, status=status)

        async def _run():
            try:
                result = await asyncio.to_thread(run_stage, stage, job, _progress)
                store.update(job["job_id"], status="ready", progress=1.0,
                             world_id=result.get("world_id"), result=result)
            except Exception as exc:  # noqa: BLE001 - surfaced via job status
                store.update(job["job_id"], status="failed", error=str(exc))
            if sync_write is not None:
                sync_write()

        asyncio.create_task(_run())
        return {"job_id": job["job_id"], "status": "queued",
                "world_id": job.get("world_id")}

    @app.get("/jobs/{job_id}", dependencies=[Depends(_auth)])
    def job_status(job_id: str):
        if sync_read is not None:
            sync_read()
        job = store.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="job not found")
        return job

    @app.get("/worlds/{world_id}", dependencies=[Depends(_auth)])
    def world_payload(world_id: str):
        if sync_read is not None:
            sync_read()
        jobs = store.jobs_for_world(world_id)
        if not jobs:
            raise HTTPException(status_code=404, detail="world not found")
        merged: dict[str, Any] = {"world_id": world_id,
                                  "provider": "hunyuanworld",
                                  "prompt": jobs[0].get("prompt", "")}
        for job in jobs:
            merged.update({k: v for k, v in (job.get("result") or {}).items()
                           if k not in ("world_id", "provider", "prompt")})
            merged.setdefault("assets", {}).update(
                (job.get("result") or {}).get("assets", {}))
        return merged

    @app.get("/worlds/{world_id}/assets/{filename}",
             dependencies=[Depends(_auth)])
    def world_asset(world_id: str, filename: str):
        if "/" in filename or filename.startswith("."):
            raise HTTPException(status_code=400, detail="bad filename")
        if sync_read is not None:
            sync_read()
        path = Path(jobs_dir) / world_id / filename
        if not path.exists():
            raise HTTPException(status_code=404, detail="asset not found")
        return FileResponse(path)

    return app
