"""On-demand compartment generation orchestration.

Stephen's directive (2026-12-12): biome compartments are generated
"upon a request from the front end" — not all 13 at once. The
frontend tap is the per-job approval; this module is the executor
behind it:

    POST /api/v1/environment-assets/{biome}/request
      live       -> return live entry immediately (no job)
      in flight  -> return current status + job_id (idempotent)
      spec_only / failed
                 -> budget-guard check -> submit WorldForge job
                    async (single POST, job id back in seconds,
                    never blocks on generation) -> queued
      budget     -> budget_blocked, nothing submitted

    GET /api/v1/environment-assets/{biome}
      refreshes in-flight entries from the worker job state
      (request-driven; the 15-minute automation cron is never
      burdened with generation bookkeeping). On generation success
      the entry moves to decimating and triggers miniaturization
      exactly once; scene-web.glb existence is also probed so a
      manually decimated upload transitions to live.

State: the shipped registry JSON is the spec catalogue; runtime
generation state (status, job, audit) overlays it from a state file
on the persistent Volume (POKEBIO_STATE_DIR) so it survives
container replacement. Locally it falls back to
backend/data/environment_assets_state.json. Writes are atomic;
a lockfile + in-process lock close the duplicate-submit window.

Decimation site (decided 2026-12-12): a dedicated Modal CPU
function (modal_backend_app.decimate_compartment) with node +
gltf-transform, mounting the worker Volume directly — the API
container (0.5 CPU / 1 GiB) must never decimate a 310 MB scene,
and the GPU worker app stays untouched. The API registers a spawn
trigger at startup; without one (local dev) entries wait in
decimating and the existence probe still promotes them.

Dry-run: POKEBIO_ENV_GENERATION_DRY_RUN=1 makes submission return a
synthetic job id without touching the worker (tests/dev). Dry-run
submissions never consume budget.
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

import httpx

from .environment_assets import (
    BIOME_SPECS, asset_urls, derive_prompt_spec, load_registry,
)
from .environment_generation import budget_guard, estimate_cost

IN_FLIGHT = ("queued", "generating", "decimating", "generated", "decimated")
# Contract vocabulary for API responses.
CONTRACT_STATUS = {
    "spec_only": "spec_only", "queued": "queued",
    "generating": "generating", "generated": "decimating",
    "decimating": "decimating", "decimated": "decimating",
    "live": "live", "failed": "failed",
}
_WORKER_STATUS = {
    "queued": "queued",
    "running_panorama": "generating",
    "running_scene": "generating",
    "converting": "generating",
}
_AUDIT_CAP = 500
_STUCK_SUBMIT_SECONDS = 600

_lock = threading.Lock()
# Test seams / runtime registration (modal_backend_app.api()).
_transport: Optional[httpx.AsyncBaseTransport] = None
_decimation_trigger: Optional[Callable[[str, str], Any]] = None
_volume_commit: Optional[Callable[[], None]] = None
_volume_reload: Optional[Callable[[], None]] = None


def set_decimation_trigger(fn: Optional[Callable[[str, str], Any]]) -> None:
    global _decimation_trigger
    _decimation_trigger = fn


def set_volume_sync(commit: Optional[Callable[[], None]],
                    reload: Optional[Callable[[], None]]) -> None:
    global _volume_commit, _volume_reload
    _volume_commit, _volume_reload = commit, reload


def dry_run() -> bool:
    return os.environ.get(
        "POKEBIO_ENV_GENERATION_DRY_RUN", "").strip().lower() in {
            "1", "true", "yes", "on"}


def upstream_base() -> str:
    # Mirrors routers/worldforge_proxy.upstream_base (kept local to
    # avoid a service -> router import).
    return (
        os.environ.get("WORLDFORGE_ENDPOINT_URL")
        or os.environ.get("MODAL_ENDPOINT_URL")
        or "https://ecosparkinnovationsllc--pokebio-worldforge-api"
           ".us-east.modal.run"
    ).rstrip("/")


def state_path() -> Path:
    override = os.environ.get("POKEBIO_ENV_ASSETS_STATE")
    if override:
        return Path(override)
    state_dir = os.environ.get("POKEBIO_STATE_DIR")
    if state_dir:
        return Path(state_dir) / "environment_assets_state.json"
    return (Path(__file__).resolve().parents[2] / "data"
            / "environment_assets_state.json")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: Optional[datetime] = None) -> str:
    return (dt or _now()).isoformat()


def _load_state() -> dict[str, Any]:
    if _volume_reload is not None:
        try:
            _volume_reload()
        except Exception:
            pass
    path = state_path()
    try:
        data = json.loads(path.read_text())
        if isinstance(data, dict):
            data.setdefault("entries", {})
            data.setdefault("audit", [])
            return data
    except Exception:
        pass
    return {"schema": "pokebio.environment_assets_state/1",
            "entries": {}, "audit": []}


def _save_state(state: dict[str, Any]) -> None:
    state["audit"] = state.get("audit", [])[-_AUDIT_CAP:]
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}-{uuid.uuid4().hex[:6]}")
    tmp.write_text(json.dumps(state, indent=1, sort_keys=True) + "\n")
    os.replace(tmp, path)
    if _volume_commit is not None:
        try:
            _volume_commit()
        except Exception:
            pass


def _audit(state: dict[str, Any], biome: str, action: str,
           job_id: Optional[str] = None, source: str = "frontend_request",
           detail: Optional[str] = None) -> None:
    state.setdefault("audit", []).append({
        "at": _iso(), "biome": biome, "action": action,
        "job_id": job_id, "source": source,
        "estimated_cost_usd": estimate_cost()["measured_anchor_usd"],
        "detail": detail,
    })


def merged_entry(biome: str,
                 state: Optional[dict[str, Any]] = None) -> Optional[dict]:
    """Registry spec entry overlaid with runtime generation state."""
    if biome not in BIOME_SPECS:
        return None
    base = next(e for e in load_registry()["biomes"]
                if e["biome"] == biome)
    overlay = (state or _load_state()).get("entries", {}).get(biome)
    if overlay:
        base = {**base, **{k: v for k, v in overlay.items()
                           if k not in ("biome",)}}
        if base.get("source_world_id") and not overlay.get("assets"):
            base["assets"] = asset_urls(base["source_world_id"])
    return base


def merged_registry() -> dict[str, Any]:
    state = _load_state()
    registry = load_registry()
    registry["biomes"] = [merged_entry(e["biome"], state)
                          for e in registry["biomes"]]
    return registry


def _month_submitted(state: dict[str, Any]) -> int:
    prefix = _now().strftime("%Y-%m")
    return sum(1 for a in state.get("audit", [])
               if a.get("action") == "submitted"
               and str(a.get("at", "")).startswith(prefix))


def _budget(state: dict[str, Any]) -> dict[str, Any]:
    kwargs: dict[str, Any] = {}
    if os.environ.get("POKEBIO_ENV_MAX_WORLDS_PER_MONTH"):
        kwargs["max_worlds_per_month"] = int(
            os.environ["POKEBIO_ENV_MAX_WORLDS_PER_MONTH"])
    if os.environ.get("POKEBIO_ENV_CREDIT_RESERVE_FRACTION"):
        kwargs["reserve_fraction"] = float(
            os.environ["POKEBIO_ENV_CREDIT_RESERVE_FRACTION"])
    return budget_guard(_month_submitted(state), **kwargs)


def _response(entry: dict[str, Any], status: Optional[str] = None,
              message: str = "") -> dict[str, Any]:
    return {
        "biome": entry["biome"],
        "status": status or CONTRACT_STATUS.get(
            entry.get("status", "spec_only"), entry.get("status")),
        "job_id": entry.get("job_id"),
        "source_world_id": entry.get("source_world_id"),
        "assets": entry.get("assets") if entry.get("status") == "live"
                  else None,
        "estimated_cost_usd": estimate_cost()["measured_anchor_usd"],
        "message": message,
        "entry": entry,
    }


class _FileLock:
    """Best-effort cross-container lock next to the state file."""

    def __init__(self, path: Path, stale_seconds: float = 120.0):
        self.path = path.with_name(path.name + ".lock")
        self.stale = stale_seconds
        self.acquired = False

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(50):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(time.time()).encode())
                os.close(fd)
                self.acquired = True
                return self
            except FileExistsError:
                try:
                    if time.time() - self.path.stat().st_mtime > self.stale:
                        self.path.unlink(missing_ok=True)
                        continue
                except Exception:
                    pass
                time.sleep(0.1)
        return self  # proceed unlocked rather than fail the request

    def __exit__(self, *exc):
        if self.acquired:
            self.path.unlink(missing_ok=True)


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=upstream_base(), transport=_transport,
        timeout=httpx.Timeout(connect=10.0, read=60.0, write=10.0,
                              pool=10.0),
        follow_redirects=True)


async def _submit_job(biome: str) -> str:
    """Single async POST to the worker; returns job id in seconds.

    This is the async-generate fix: submission never polls or blocks
    on generation — the frontend polls the entry endpoint instead.
    """
    if dry_run():
        return f"dry-run-{biome}-{uuid.uuid4().hex[:8]}"
    payload = {
        "prompt": derive_prompt_spec(biome)["prompt"],
        "stage": "full",
        "settings": {"seed": 42},
    }
    async with _client() as client:
        resp = await client.post("/generate", json=payload)
        resp.raise_for_status()
        job_id = resp.json().get("job_id")
    if not job_id:
        raise RuntimeError("worker accepted request but returned no job_id")
    return job_id


async def request_compartment(
        biome: str, source: str = "frontend_request") -> Optional[dict]:
    """Frontend-tap entry point. None => unknown biome (404)."""
    if biome not in BIOME_SPECS:
        return None
    with _lock, _FileLock(state_path()):
        state = _load_state()
        entry = merged_entry(biome, state)
        status = entry.get("status", "spec_only")
        if status == "live":
            return _response(entry, message="compartment already live")
        if status in IN_FLIGHT:
            return _response(
                entry, message="generation already in flight; "
                               "poll this entry for completion")
        guard = _budget(state)
        if not guard["allowed"]:
            _audit(state, biome, "budget_blocked", source=source,
                   detail="; ".join(guard["reasons"]))
            _save_state(state)
            return _response(
                entry, status="budget_blocked",
                message="budget guard blocked generation: "
                        + "; ".join(guard["reasons"]))
        # Persist the queued placeholder BEFORE submitting so a
        # concurrent tap sees in-flight and never double-submits.
        overlay = {
            "status": "queued", "job_id": None,
            "source_world_id": None, "assets": asset_urls(None),
            "stats": None, "failure_reason": None,
            "decimation_triggered_at": None,
            "requested_at": _iso(), "updated_at": _iso(),
            "generation": {"dry_run": dry_run(),
                           "estimated_cost_usd":
                               estimate_cost()["measured_anchor_usd"]},
        }
        state["entries"][biome] = overlay
        _audit(state, biome, "requested", source=source)
        _save_state(state)
    try:
        job_id = await _submit_job(biome)
    except Exception as exc:  # noqa: BLE001 - surfaced in entry
        with _lock, _FileLock(state_path()):
            state = _load_state()
            overlay = state["entries"].get(biome, {})
            overlay.update(status="failed", failure_reason=str(exc),
                           updated_at=_iso())
            state["entries"][biome] = overlay
            _audit(state, biome, "failed", source=source, detail=str(exc))
            _save_state(state)
            entry = merged_entry(biome, state)
        return _response(entry, message=f"submission failed: {exc}")
    with _lock, _FileLock(state_path()):
        state = _load_state()
        overlay = state["entries"].get(biome, {})
        overlay.update(job_id=job_id, updated_at=_iso())
        state["entries"][biome] = overlay
        _audit(state, biome,
               "submitted_dry_run" if dry_run() else "submitted",
               job_id=job_id, source=source)
        _save_state(state)
        entry = merged_entry(biome, state)
    return _response(
        entry, message="generation queued on WorldForge worker; "
                       "poll this entry for completion"
                       + (" (dry-run: no GPU job submitted)"
                          if dry_run() else ""))


async def _probe_scene_web(world_id: str) -> Optional[int]:
    """scene-web.glb size if it exists on the worker, else None."""
    try:
        async with _client() as client:
            resp = await client.get(
                f"/worlds/{world_id}/assets/scene-web.glb",
                headers={"Range": "bytes=0-0"})
    except httpx.HTTPError:
        return None
    if resp.status_code not in (200, 206):
        return None
    content_range = resp.headers.get("content-range", "")
    if "/" in content_range:
        try:
            return int(content_range.rsplit("/", 1)[1])
        except ValueError:
            pass
    length = resp.headers.get("content-length")
    return int(length) if length and resp.status_code == 200 else 0


def _trigger_decimation(state: dict[str, Any], biome: str,
                        overlay: dict[str, Any]) -> None:
    world_id = overlay.get("source_world_id")
    if not world_id or overlay.get("decimation_triggered_at"):
        return
    if _decimation_trigger is None:
        overlay["decimation_note"] = (
            "no decimation trigger registered in this process; "
            "scene-web.glb existence probe will promote when present")
        return
    try:
        _decimation_trigger(biome, world_id)
        overlay["decimation_triggered_at"] = _iso()
        overlay.pop("decimation_error", None)
        _audit(state, biome, "decimation_triggered",
               job_id=overlay.get("job_id"))
    except Exception as exc:  # noqa: BLE001 - retry on next poll
        overlay["decimation_error"] = str(exc)


async def refresh_entry(biome: str) -> Optional[dict]:
    """Request-driven status refresh; never raises on worker errors."""
    if biome not in BIOME_SPECS:
        return None
    state = _load_state()
    entry = merged_entry(biome, state)
    status = entry.get("status", "spec_only")
    if status not in IN_FLIGHT:
        return entry
    overlay = dict(state["entries"].get(biome, {}))
    job_id = overlay.get("job_id") or entry.get("job_id")
    changed = False
    try:
        if status in ("queued", "generating"):
            if not job_id:
                requested = overlay.get("requested_at")
                age = None
                if requested:
                    age = (_now() - datetime.fromisoformat(
                        requested)).total_seconds()
                if age is not None and age > _STUCK_SUBMIT_SECONDS:
                    overlay.update(
                        status="failed",
                        failure_reason="submission never completed "
                                       "(no job id); retry allowed")
                    _audit(state, biome, "failed",
                           detail=overlay["failure_reason"])
                    changed = True
            elif str(job_id).startswith("dry-run-"):
                overlay["generation"] = {
                    **overlay.get("generation", {}), "dry_run": True}
            else:
                async with _client() as client:
                    resp = await client.get(f"/jobs/{job_id}")
                if resp.status_code == 404:
                    overlay.update(status="failed",
                                   failure_reason="worker job not found")
                    _audit(state, biome, "failed", job_id=job_id,
                           detail=overlay["failure_reason"])
                    changed = True
                elif resp.status_code == 200:
                    job = resp.json()
                    worker_status = job.get("status")
                    if worker_status in _WORKER_STATUS:
                        new = _WORKER_STATUS[worker_status]
                        if new != status:
                            overlay["status"] = new
                            changed = True
                    elif worker_status == "ready":
                        result = job.get("result") or {}
                        world_id = (job.get("world_id")
                                    or result.get("world_id"))
                        overlay.update(
                            status="decimating",
                            source_world_id=world_id,
                            assets=asset_urls(world_id))
                        _audit(state, biome, "generated", job_id=job_id,
                               detail=f"world {world_id}")
                        _trigger_decimation(state, biome, overlay)
                        changed = True
                    elif worker_status == "failed":
                        overlay.update(
                            status="failed",
                            failure_reason=job.get("error")
                            or "worker job failed")
                        _audit(state, biome, "failed", job_id=job_id,
                               detail=overlay["failure_reason"])
                        changed = True
        if overlay.get("status") in ("decimating", "generated",
                                     "decimated"):
            world_id = overlay.get("source_world_id")
            if world_id:
                if not overlay.get("decimation_triggered_at"):
                    _trigger_decimation(state, biome, overlay)
                    changed = True
                web_bytes = await _probe_scene_web(world_id)
                if web_bytes is not None:
                    stats = dict(overlay.get("stats") or {})
                    if web_bytes:
                        stats["web_bytes"] = web_bytes
                    overlay.update(status="live", stats=stats or None,
                                   assets=asset_urls(world_id))
                    _audit(state, biome, "live",
                           job_id=overlay.get("job_id"),
                           detail=f"scene-web.glb present ({web_bytes} B)")
                    changed = True
    except Exception as exc:  # noqa: BLE001 - serve last known state
        overlay["refresh_error"] = str(exc)
        changed = True
    if changed:
        with _lock, _FileLock(state_path()):
            fresh = _load_state()
            current = fresh["entries"].get(biome, {})
            # A decimation function may have promoted to live while
            # we polled; never regress a live entry.
            if current.get("status") != "live" or \
                    overlay.get("status") == "live":
                overlay["updated_at"] = _iso()
                fresh["entries"][biome] = {**current, **overlay}
                fresh["audit"] = state.get("audit", fresh["audit"])
                _save_state(fresh)
            state = fresh
    return merged_entry(biome, state)


def budget_posture() -> dict[str, Any]:
    state = _load_state()
    guard = _budget(state)
    guard["dry_run"] = dry_run()
    guard["note"] = ("frontend tap is the per-job approval; budget "
                     "guard caps protect the free credit")
    return guard
