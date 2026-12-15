"""Blender worker interface: reusable engineering operations registry.

Honest availability: if no blender binary is present, operations
produce dry-run plans (the exact bpy script that would run on a
candidate working copy). When present, ``run_operation`` executes
Blender in background mode on a candidate path only — never on
production assets, never bundling URL-only models.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

# Operations the deployed Blender worker executes for real; the rest
# of the registry remains plan-only until implemented there.
EXECUTABLE_OPS = [
    "inspect_mesh", "analyze_topology", "analyze_normals",
    "generate_lod", "validate_deformation",
    "render_model_turntable", "validate_gltf_export",
]
_JOB_RE = re.compile(r"^cand-[0-9]{14}-[0-9a-f]{8}$")
_probe_cache: dict[str, Any] = {"at": 0.0, "result": None}

OPERATIONS = {
    # name: (category, description, bpy sketch)
    "inspect_mesh": ("geometry", "Mesh integrity/topology report",
                     "import bpy; [print(o.name, len(o.data.polygons)) "
                     "for o in bpy.data.objects if o.type=='MESH']"),
    "repair_mesh": ("geometry", "Non-manifold/degenerate repair",
                    "import bpy; bpy.ops.mesh.remove_doubles()"),
    "analyze_topology": ("geometry", "Topology quality analysis",
                         "import bpy; print('topology audit')"),
    "analyze_normals": ("geometry", "Normal consistency check",
                        "import bpy; print('normals audit')"),
    "detect_intersections": ("geometry", "Self-intersection detection",
                             "import bpy; print('intersection audit')"),
    "optimize_geometry": ("optimization", "Polygon budget optimization",
                          "import bpy; print('decimate candidate')"),
    "generate_lod": ("optimization", "LOD tier generation",
                     "import bpy; print('lod candidate')"),
    "rebuild_uv_mapping": ("materials", "UV rebuild",
                           "import bpy; print('uv candidate')"),
    "generate_materials": ("materials", "PBR material generation",
                           "import bpy; print('material candidate')"),
    "analyze_anatomy": ("rigging", "Anatomical structure analysis",
                        "import bpy; print('anatomy audit')"),
    "generate_skeleton": ("rigging", "Anatomical skeleton generation",
                          "import bpy; print('skeleton candidate')"),
    "map_anatomical_joints": ("rigging", "Joint-to-component mapping",
                              "import bpy; print('joint map candidate')"),
    "configure_joint_constraints": ("rigging", "ROM/IK constraints",
                                    "import bpy; print('constraints')"),
    "analyze_skinning_weights": ("rigging", "Weight distribution audit",
                                 "import bpy; print('weights audit')"),
    "repair_skinning_weights": ("rigging", "Weight repair",
                                "import bpy; print('weights candidate')"),
    "generate_ik_chains": ("rigging", "IK chain configuration",
                           "import bpy; print('ik candidate')"),
    "validate_deformation": ("rigging", "Deformation stress test",
                             "import bpy; print('deformation audit')"),
    "generate_idle_animation": ("animation", "Idle animation authoring",
                                "import bpy; print('idle candidate')"),
    "generate_locomotion": ("animation", "Locomotion authoring",
                            "import bpy; print('locomotion candidate')"),
    "generate_turning_animation": ("animation", "Turning authoring",
                                   "import bpy; print('turn candidate')"),
    "generate_jump_animation": ("animation", "Jump/land authoring",
                                "import bpy; print('jump candidate')"),
    "generate_landing_animation": ("animation", "Landing authoring",
                                   "import bpy; print('land candidate')"),
    "generate_facial_expression": ("animation", "Facial control authoring",
                                   "import bpy; print('facial candidate')"),
    "generate_secondary_motion": ("animation", "Secondary motion setup",
                                  "import bpy; print('secondary cand.')"),
    "blend_animation_clips": ("animation", "Clip blending",
                              "import bpy; print('blend candidate')"),
    "validate_animation_transitions": ("animation",
                                       "Transition validation",
                                       "import bpy; print('transitions')"),
    "render_model_turntable": ("qa", "Turntable inspection renders",
                               "import bpy; bpy.ops.render.render()"),
    "render_joint_stress_test": ("qa", "Joint stress renders",
                                 "import bpy; bpy.ops.render.render()"),
    "render_animation_preview": ("qa", "Animation preview renders",
                                 "import bpy; bpy.ops.render.render()"),
    "detect_foot_sliding": ("qa", "Foot-slide measurement",
                            "import bpy; print('foot slide audit')"),
    "detect_mesh_deformation": ("qa", "Deformation defect detection",
                                "import bpy; print('deform audit')"),
    "compare_asset_versions": ("qa", "Candidate vs production diff",
                               "import bpy; print('version diff')"),
    "calculate_quality_score": ("qa", "PQI computation",
                                "print('pqi from audit evidence')"),
    "validate_gltf_export": ("qa", "Candidate GLB export validation",
                             "import bpy; print('gltf validate')"),
}


def blender_binary() -> str | None:
    return os.environ.get("BLENDER_BIN") or shutil.which("blender")


def worker_url() -> str:
    """Deployed worker base URL (env-set in Modal; empty locally)."""
    return os.environ.get("BLENDER_WORKER_URL", "").rstrip("/")


def _probe_remote() -> dict[str, Any] | None:
    """Cached health probe of the separate Blender worker app."""
    url = worker_url()
    if not url:
        return None
    now = time.time()
    if now - _probe_cache["at"] < 120 and _probe_cache["result"]:
        return _probe_cache["result"]
    result: dict[str, Any] = {"configured": True, "url": url,
                              "available": False}
    try:
        import httpx
        # Cold worker containers can take a while to answer health.
        resp = httpx.get(f"{url}/health", timeout=25.0)
        if resp.status_code == 200:
            body = resp.json()
            result["available"] = bool(body.get("blender_available"))
            result["blender_version"] = body.get("blender_version")
    except Exception as exc:  # honest unavailability, never raise
        result["error"] = type(exc).__name__
    _probe_cache.update({"at": now, "result": result})
    return result


def status() -> dict[str, Any]:
    binary = blender_binary()
    remote = _probe_remote()
    remote_available = bool(remote and remote.get("available"))
    return {"available": bool(binary) or remote_available,
            "binary": binary,
            "remote_worker": remote,
            "operations_registered": len(OPERATIONS),
            "operations_executable": EXECUTABLE_OPS,
            "mode": ("separate Blender worker app (candidate jobs)"
                     if remote_available else
                     "background worker" if binary else
                     "dry-run plans only: no blender binary or "
                     "reachable worker (honest limitation)"),
            "candidate_only": True}


def candidate_root() -> Path:
    base = os.environ.get("POKEBIO_STATE_DIR", "/state")
    return Path(base) / "ai_3d_studio" / "candidates"


def list_candidates(limit: int = 50) -> list[dict[str, Any]]:
    """Candidate registry from the shared Volume (worker-written)."""
    root = candidate_root()
    if not root.is_dir():
        return []
    rows = []
    for directory in sorted(root.iterdir(), reverse=True):
        if not directory.is_dir() or not _JOB_RE.match(directory.name):
            continue
        meta_path = directory / "metadata.json"
        if not meta_path.is_file():
            continue
        try:
            rows.append(json.loads(
                meta_path.read_text(encoding="utf-8")))
        except Exception:
            continue
        if len(rows) >= max(1, min(limit, 100)):
            break
    return rows


def get_candidate(job_id: str) -> dict[str, Any] | None:
    if not _JOB_RE.match(job_id):
        return None
    meta_path = candidate_root() / job_id / "metadata.json"
    if not meta_path.is_file():
        return None
    try:
        return json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:
        return None


def dispatch_candidate_job(species: str, operations: list[str],
                           input_kind: str = "procedural",
                           input_url: str = "") -> dict[str, Any]:
    """Dispatch a bounded candidate job to the Blender worker.

    Honest failure when the worker is unconfigured/unreachable;
    never falls back to pretending execution happened.
    """
    ops = [o for o in operations if o in EXECUTABLE_OPS]
    if not ops:
        return {"dispatched": False,
                "error": "no executable operations requested",
                "executable_operations": EXECUTABLE_OPS}
    url = worker_url()
    if not url:
        return {"dispatched": False,
                "error": "blender worker not configured "
                         "(BLENDER_WORKER_URL unset)"}
    payload: dict[str, Any] = {
        "species": species, "operations": ops,
        "input": {"kind": input_kind}}
    if input_kind == "url":
        payload["input"]["url"] = input_url
    try:
        import httpx
        resp = httpx.post(f"{url}/jobs", json=payload, timeout=60.0)
        body = resp.json() if resp.headers.get(
            "content-type", "").startswith("application/json") else {}
        if resp.status_code != 200:
            return {"dispatched": False,
                    "error": f"worker HTTP {resp.status_code}",
                    "detail": str(body.get("detail", ""))[:300]}
        return {"dispatched": True, **body}
    except Exception as exc:
        return {"dispatched": False,
                "error": f"worker unreachable ({type(exc).__name__})"}


def operation_plan(operation: str, species: str) -> dict[str, Any]:
    if operation not in OPERATIONS:
        raise KeyError(operation)
    category, description, sketch = OPERATIONS[operation]
    return {"operation": operation, "category": category,
            "description": description, "species": species,
            "execution": ("remote_worker"
                          if operation in EXECUTABLE_OPS
                          and worker_url() else
                          "background" if blender_binary()
                          else "dry_run"),
            "candidate_working_copy_only": True,
            "bpy_sketch": sketch,
            "steps": [
                "load candidate working copy (URL-only source, "
                "never bundled/redistributed)",
                f"run {operation} ({description})",
                "render inspection views (front/side/rear/3-4)",
                "automated validation + PQI recompute",
                "candidate revision presented for Stephen approval; "
                "production asset untouched"]}


def run_operation(operation: str, candidate_path: str,
                  timeout_s: int = 300) -> dict[str, Any]:
    """Execute on a candidate file when Blender exists; else dry-run."""
    binary = blender_binary()
    if not binary:
        return {"executed": False, "reason": "blender unavailable",
                "plan": operation_plan(operation, "candidate")}
    if operation not in OPERATIONS:
        raise KeyError(operation)
    script = OPERATIONS[operation][2]
    proc = subprocess.run(
        [binary, "--background", candidate_path,
         "--python-expr", script],
        capture_output=True, text=True, timeout=timeout_s)
    return {"executed": True, "returncode": proc.returncode,
            "stdout_tail": proc.stdout[-2000:],
            "stderr_tail": proc.stderr[-500:]}
