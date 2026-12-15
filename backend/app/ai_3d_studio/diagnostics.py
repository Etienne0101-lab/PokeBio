"""Deterministic diagnostics + PQI scoring from audit evidence.

Evidence sources: 151-model audit registry (geometry/skeleton/face/
movement), motion telemetry scores when present. Scores are
evidence-based proxies, labelled as such — a PQI of 95 means the
measured evidence is strong, not that an LLM liked the model.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .schemas import defect

PQI_WEIGHTS = {
    "geometry_topology": 0.15, "anatomical_fidelity": 0.15,
    "skeleton_architecture": 0.15, "skinning_deformation": 0.15,
    "animation_quality": 0.15, "facial_articulation": 0.10,
    "materials_textures": 0.05, "runtime_performance": 0.05,
    "upaas_compatibility": 0.05,
}
assert abs(sum(PQI_WEIGHTS.values()) - 1.0) < 1e-9


def _audit_paths() -> list[Path]:
    here = Path(__file__).resolve()
    paths = []
    if os.environ.get("POKEBIO_MODEL_AUDIT"):
        paths.append(Path(os.environ["POKEBIO_MODEL_AUDIT"]))
    paths += [here.parents[2] / "data" / "model-audit.json",
              here.parents[3] / "frontend" / "src" / "organism3d"
              / "assets" / "model-audit.json"]
    return paths


def load_audit() -> dict[str, Any]:
    for p in _audit_paths():
        try:
            if p.is_file():
                return json.loads(p.read_text())
        except (OSError, ValueError):
            continue
    return {"species": {}, "note": "audit registry not found"}


def _clamp(v: float) -> float:
    return max(0.0, min(100.0, v))


def pqi(species: str, a: dict[str, Any],
        telemetry_score: float | None = None) -> dict[str, Any]:
    joints = a.get("joints") or 0
    mapped = a.get("mappedBones") or 0
    mapped_ratio = (mapped / joints) if joints else 0.0
    coverage = (a.get("movement") or {}).get("coverage", 0.0)
    uncertain = len(a.get("uncertain") or [])
    status = a.get("animationStatus")
    dims: dict[str, float] = {}
    dims["geometry_topology"] = _clamp(
        85 - 12 * uncertain - (25 if status == "static" else 0))
    dims["anatomical_fidelity"] = _clamp(
        45 + 55 * coverage - 8 * uncertain)
    dims["skeleton_architecture"] = _clamp(
        (20 if joints == 0 else 40 + 60 * mapped_ratio)
        - (15 if a.get("multiHead") else 0))
    # Proxy: mapped-bone ratio stands in for skinning quality; no
    # per-vertex weight data in the audit. Labelled in the report.
    dims["skinning_deformation"] = _clamp(
        30 + 65 * mapped_ratio if joints else 25)
    anim = {"clips": 82, "rigged_no_clips": 62, "static": 38}.get(
        status, 50)
    if telemetry_score is not None:
        anim = 0.5 * anim + 0.5 * telemetry_score
    dims["animation_quality"] = _clamp(anim)
    face = {"overlay": 72, "lid": 64, "suppress": 35}.get(
        a.get("faceMode"), 55)
    if a.get("blendshapes"):
        face += 20
    if a.get("faceCorrection"):
        face -= 6
    dims["facial_articulation"] = _clamp(face)
    # Runtime HD enhancement of low-res sources; per-species texture
    # sizes are not in the audit, so this is a labelled baseline.
    dims["materials_textures"] = 55.0
    dims["runtime_performance"] = _clamp(
        95 - max(0, joints - 40) * 0.5 - (a.get("clips") or 0))
    dims["upaas_compatibility"] = _clamp(
        35 + 45 * coverage + 20 * mapped_ratio)
    total = sum(dims[k] * w for k, w in PQI_WEIGHTS.items())
    return {"species": species, "pqi": round(total, 1),
            "dimensions": {k: round(v, 1) for k, v in dims.items()},
            "weights": PQI_WEIGHTS,
            "telemetry_score_used": telemetry_score,
            "label": "evidence-based proxy from model audit"
                     + (" + motion telemetry" if telemetry_score
                        is not None else "")
                     + "; skinning/materials dimensions are labelled "
                       "proxies, not per-vertex/texture measurement"}


def defects_for(species: str, a: dict[str, Any],
                telemetry_score: float | None = None
                ) -> list[dict[str, Any]]:
    out = []
    status = a.get("animationStatus")
    if status == "static":
        out.append(defect(species, "static_model", "high",
                          "32/151 static class: no skeleton; whole-body "
                          "procedural articulation only",
                          "skeleton_architecture"))
    elif status == "rigged_no_clips":
        out.append(defect(species, "no_animation_clips", "medium",
                          "rigged, 0 shipped clips; procedural layer "
                          "carries animation", "animation_quality"))
    for u in (a.get("uncertain") or [])[:3]:
        out.append(defect(species, "uncertain_audit", "medium",
                          str(u)[:200], "geometry_topology"))
    if a.get("multiHead"):
        out.append(defect(species, "multi_head_facial", "medium",
                          "multi-head species; facial overlay suppressed, "
                          "bone/posture expression only",
                          "facial_articulation"))
    if a.get("faceCorrection"):
        out.append(defect(species, "face_registration", "low",
                          f"generated face correction "
                          f"{a['faceCorrection']}; painted-eye alignment "
                          f"not texture-detected", "facial_articulation"))
    if (a.get("orientation") or {}).get("source") not in (None,
                                                          "identity"):
        out.append(defect(species, "orientation_correction", "medium",
                          str((a.get("orientation") or {}).get(
                              "reason", ""))[:200], "geometry_topology"))
    if (a.get("appendageExcess") or 0) > 0.35:
        out.append(defect(species, "appendage_excess", "low",
                          f"appendages rise {a['appendageExcess']} "
                          f"body-heights above head bone",
                          "anatomical_fidelity"))
    cov = (a.get("movement") or {}).get("coverage", 1.0)
    if cov < 1.0:
        out.append(defect(species, "movement_coverage_gap",
                          "high" if cov < 0.6 else "medium",
                          f"movement component coverage {cov}",
                          "anatomical_fidelity"))
    feet = (a.get("grounding") or {}).get("feetAboveFloor")
    if feet is not None and abs(feet) > 0.05:
        out.append(defect(species, "grounding_offset", "low",
                          f"feetAboveFloor={feet} in bind pose",
                          "animation_quality"))
    joints, mapped = a.get("joints") or 0, a.get("mappedBones") or 0
    if joints and mapped < joints:
        out.append(defect(species, "unmapped_bones", "low",
                          f"{joints - mapped}/{joints} bones unmapped to "
                          f"anatomical components",
                          "skeleton_architecture"))
    if not a.get("blendshapes"):
        out.append(defect(species, "no_blendshapes", "low",
                          "0 blendshapes; eyes texture-painted, facial "
                          "articulation via hybrid overlay + jaw/ears",
                          "facial_articulation"))
    if telemetry_score is not None and telemetry_score < 88:
        out.append(defect(species, "motion_quality_low", "medium",
                          f"motion telemetry score {telemetry_score} "
                          f"(proxy)", "animation_quality"))
    return out
