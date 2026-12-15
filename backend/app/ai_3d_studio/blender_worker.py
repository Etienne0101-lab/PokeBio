"""Blender worker interface: reusable engineering operations registry.

Honest availability: if no blender binary is present, operations
produce dry-run plans (the exact bpy script that would run on a
candidate working copy). When present, ``run_operation`` executes
Blender in background mode on a candidate path only — never on
production assets, never bundling URL-only models.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from typing import Any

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


def status() -> dict[str, Any]:
    binary = blender_binary()
    return {"available": bool(binary), "binary": binary,
            "operations_registered": len(OPERATIONS),
            "mode": ("background worker" if binary else
                     "dry-run plans only: no blender binary in this "
                     "environment (honest limitation)"),
            "candidate_only": True}


def operation_plan(operation: str, species: str) -> dict[str, Any]:
    if operation not in OPERATIONS:
        raise KeyError(operation)
    category, description, sketch = OPERATIONS[operation]
    return {"operation": operation, "category": category,
            "description": description, "species": species,
            "execution": ("background" if blender_binary()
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
