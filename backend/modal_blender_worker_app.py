"""P3DES Blender worker — separate CPU-only Modal app.

Blender headless executes candidate operations (inspect, topology,
normals, LOD, deformation, turntable render, candidate GLB export)
in an isolated worker so the backend image stays lean and a Blender
failure cannot crash the API or the live simulation.

Governance / licence: candidate working copies only. Input is a
procedural proxy generated in Blender or a transient URL fetch from
the model CDN allowlist (source deleted after the job, never stored,
bundled or redistributed). Outputs are candidate artefacts on the
shared state Volume requiring Stephen's approval for production use.

Cost bounds: CPU only (no GPU), job function 2 CPU / 4 GiB /
600s timeout / scaledown 60s / max 1 container; API function
0.5 CPU / 1 GiB / scaledown 60s. Idle cost is zero.

Deploy:
    PATH="$HOME/workspace/tools/modal-venv/bin:$PATH" \
      modal deploy backend/modal_blender_worker_app.py
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import modal

APP_NAME = "pokebio-blender-worker"
VOLUME_NAME = "pokebio-state"
STATE_MOUNT = "/state"
CANDIDATE_ROOT = f"{STATE_MOUNT}/ai_3d_studio/candidates"
WORKER_DIR = "/app/blender_worker"
BLENDER_BIN = "/usr/bin/blender"
EXECUTABLE_OPS = {
    "inspect_mesh", "analyze_topology", "analyze_normals",
    "generate_lod", "validate_deformation",
    "render_model_turntable", "validate_gltf_export",
}
# URL-fetch allowlist: the model registry CDN only (SSRF bound).
ALLOWED_INPUT_HOSTS = {"cdn.jsdelivr.net"}
MAX_INPUT_BYTES = 25 * 1024 * 1024
_SPECIES_RE = re.compile(r"^[a-z0-9-]{1,40}$")
_JOB_RE = re.compile(r"^cand-[0-9]{14}-[0-9a-f]{8}$")

_LOCAL_DIR = Path(__file__).resolve().parent / "blender_worker"

IMAGE = (
    modal.Image.debian_slim(python_version="3.11")
    # python3-numpy: Blender's glTF exporter imports numpy; without
    # it export_scene.gltf fails at addon import time.
    .apt_install("blender", "python3-numpy")
    .pip_install("fastapi>=0.110", "uvicorn[standard]>=0.29")
    .env({"BLENDER_BIN": BLENDER_BIN,
          "P3DES_CANDIDATE_ROOT": CANDIDATE_ROOT,
          "PYTHONUNBUFFERED": "1"})
    .add_local_dir(str(_LOCAL_DIR), remote_path=WORKER_DIR,
                   ignore=["**/__pycache__/**", "*.pyc"])
)

app = modal.App(APP_NAME)
STATE_VOLUME = modal.Volume.from_name(VOLUME_NAME,
                                      create_if_missing=True)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def validate_job(job: dict[str, Any]) -> dict[str, Any]:
    species = str(job.get("species", "")).lower()
    if not _SPECIES_RE.match(species):
        raise ValueError("invalid species")
    operations = job.get("operations") or ["inspect_mesh"]
    if (not isinstance(operations, list)
            or not 1 <= len(operations) <= len(EXECUTABLE_OPS)
            or any(o not in EXECUTABLE_OPS for o in operations)):
        raise ValueError(
            f"operations must be 1..{len(EXECUTABLE_OPS)} of "
            f"{sorted(EXECUTABLE_OPS)}")
    source = job.get("input") or {"kind": "procedural"}
    kind = source.get("kind", "procedural")
    if kind not in ("procedural", "url"):
        raise ValueError("input.kind must be procedural|url")
    clean_input: dict[str, Any] = {"kind": kind}
    if kind == "url":
        url = str(source.get("url", ""))
        parsed = urlparse(url)
        if (parsed.scheme != "https"
                or parsed.hostname not in ALLOWED_INPUT_HOSTS
                or not parsed.path.lower().endswith((".glb", ".gltf"))):
            raise ValueError(
                "input.url must be https GLB/GLTF on the model CDN "
                f"allowlist {sorted(ALLOWED_INPUT_HOSTS)}")
        clean_input["url"] = url
    job_id = str(job.get("job_id") or "")
    if not _JOB_RE.match(job_id):
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        job_id = f"cand-{stamp}-{secrets.token_hex(4)}"
    return {"job_id": job_id, "species": species,
            "operations": list(dict.fromkeys(operations)),
            "input": clean_input}


def _candidate_dir(job_id: str) -> Path:
    return Path(CANDIDATE_ROOT) / job_id


def _write_metadata(job_id: str, metadata: dict[str, Any]) -> None:
    directory = _candidate_dir(job_id)
    directory.mkdir(parents=True, exist_ok=True)
    tmp = directory / "metadata.json.tmp"
    tmp.write_text(json.dumps(metadata, indent=1), encoding="utf-8")
    tmp.replace(directory / "metadata.json")


def _read_metadata(job_id: str) -> dict[str, Any] | None:
    path = _candidate_dir(job_id) / "metadata.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _list_candidates(limit: int = 50) -> list[dict[str, Any]]:
    root = Path(CANDIDATE_ROOT)
    if not root.is_dir():
        return []
    rows = []
    for directory in sorted(root.iterdir(), reverse=True):
        if not directory.is_dir() or not _JOB_RE.match(directory.name):
            continue
        meta = _read_metadata(directory.name)
        if meta:
            rows.append(meta)
        if len(rows) >= max(1, min(limit, 100)):
            break
    return rows


def _fetch_input(url: str, dest: Path) -> int:
    request = urllib.request.Request(
        url, headers={"User-Agent": "pokebio-p3des-worker/1.0"})
    total = 0
    with urllib.request.urlopen(request, timeout=30) as response, \
            open(dest, "wb") as fh:
        while True:
            chunk = response.read(1024 * 256)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_INPUT_BYTES:
                raise ValueError(
                    f"input exceeds {MAX_INPUT_BYTES} byte cap")
            fh.write(chunk)
    return total


@app.function(
    image=IMAGE,
    volumes={STATE_MOUNT: STATE_VOLUME},
    cpu=2.0,
    memory=4096,
    timeout=600,
    scaledown_window=60,
    max_containers=1,
)
def run_candidate_job(job: dict[str, Any]) -> dict[str, Any]:
    """Execute one bounded candidate job in headless Blender."""
    clean = validate_job(job)
    job_id = clean["job_id"]
    STATE_VOLUME.reload()
    metadata: dict[str, Any] = {
        **clean, "status": "running", "created_at": _now(),
        "candidate_only": True,
        "approval_required_for_production": True,
        "governance": "candidate artefact only; Stephen approval "
                      "required for any production use"}
    # Preserve original creation time from the queued record.
    queued = _read_metadata(job_id)
    if queued and queued.get("created_at"):
        metadata["created_at"] = queued["created_at"]
    _write_metadata(job_id, metadata)
    STATE_VOLUME.commit()
    output_dir = _candidate_dir(job_id)
    tmp_dir = Path("/tmp") / job_id
    tmp_dir.mkdir(parents=True, exist_ok=True)
    started = time.time()
    try:
        blender_job = {**clean, "output_dir": str(output_dir)}
        if clean["input"]["kind"] == "url":
            source_path = tmp_dir / "source.glb"
            fetched = _fetch_input(clean["input"]["url"], source_path)
            metadata["input_fetched_bytes"] = fetched
            metadata["input_source_stored"] = False
            blender_job["input"] = {"kind": "url",
                                    "path": str(source_path)}
        job_path = tmp_dir / "job.json"
        job_path.write_text(json.dumps(blender_job), encoding="utf-8")
        proc = subprocess.run(
            [BLENDER_BIN, "--background", "--factory-startup",
             "--python", f"{WORKER_DIR}/blender_ops.py",
             "--", str(job_path)],
            capture_output=True, text=True, timeout=480)
        result_path = output_dir / "result.json"
        if proc.returncode != 0 or not result_path.is_file():
            raise RuntimeError(
                f"blender exit {proc.returncode}: "
                f"{(proc.stderr or proc.stdout)[-800:]}")
        result = json.loads(result_path.read_text(encoding="utf-8"))
        metadata.update({
            "status": "completed", "completed_at": _now(),
            "duration_s": round(time.time() - started, 2),
            "blender_version": result.get("blender_version"),
            "result": result,
            "files": [{"name": p.name, "bytes": p.stat().st_size}
                      for p in sorted(output_dir.iterdir())
                      if p.is_file() and p.name != "metadata.json"],
        })
    except Exception as exc:  # honest failure record, never silent
        metadata.update({
            "status": "failed", "completed_at": _now(),
            "duration_s": round(time.time() - started, 2),
            "error": f"{type(exc).__name__}: {exc}"[:1000]})
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    _write_metadata(job_id, metadata)
    STATE_VOLUME.commit()
    return metadata


@app.function(
    image=IMAGE,
    volumes={STATE_MOUNT: STATE_VOLUME},
    cpu=0.5,
    memory=1024,
    timeout=300,
    scaledown_window=60,
    max_containers=2,
)
@modal.asgi_app()
def api():
    """Bounded HTTP dispatch/status surface for the backend."""
    from fastapi import FastAPI, HTTPException

    web = FastAPI(title="P3DES Blender Worker")
    version_cache: dict[str, Any] = {}

    def blender_version() -> str | None:
        if "version" not in version_cache:
            try:
                proc = subprocess.run(
                    [BLENDER_BIN, "--version"], capture_output=True,
                    text=True, timeout=30)
                version_cache["version"] = (
                    proc.stdout.strip().splitlines()[0]
                    if proc.returncode == 0 and proc.stdout.strip()
                    else None)
            except Exception:
                version_cache["version"] = None
        return version_cache["version"]

    @web.get("/health")
    def health() -> dict[str, Any]:
        version = blender_version()
        return {"status": "ok", "service": APP_NAME,
                "worker_revision": 2,
                "blender_available": bool(version),
                "blender_version": version,
                "executable_operations": sorted(EXECUTABLE_OPS),
                "candidate_only": True, "cpu_only": True}

    @web.post("/jobs")
    def dispatch(payload: dict) -> dict[str, Any]:
        try:
            clean = validate_job(payload)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        STATE_VOLUME.reload()
        _write_metadata(clean["job_id"], {
            **clean, "status": "queued", "created_at": _now(),
            "candidate_only": True,
            "approval_required_for_production": True})
        STATE_VOLUME.commit()
        run_candidate_job.spawn(clean)
        return {"job_id": clean["job_id"], "status": "queued",
                "species": clean["species"],
                "operations": clean["operations"],
                "candidate_only": True}

    @web.get("/jobs/{job_id}")
    def job_status(job_id: str) -> dict[str, Any]:
        if not _JOB_RE.match(job_id):
            raise HTTPException(status_code=404,
                                detail="unknown job")
        STATE_VOLUME.reload()
        meta = _read_metadata(job_id)
        if meta is None:
            raise HTTPException(status_code=404,
                                detail="unknown job")
        return meta

    @web.get("/candidates")
    def candidates(limit: int = 50) -> dict[str, Any]:
        STATE_VOLUME.reload()
        return {"candidates": _list_candidates(limit),
                "candidate_only": True,
                "approval_required_for_production": True}

    return web
