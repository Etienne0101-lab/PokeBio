"""P3DES schemas: defects, tasks, plans, quality reports (plain dicts
with constructors, matching telemetry module conventions)."""
from __future__ import annotations

import hashlib
from typing import Any

SEVERITIES = ("low", "medium", "high", "critical")
DEFECT_KINDS = (
    "static_model", "no_animation_clips", "uncertain_audit",
    "multi_head_facial", "face_registration", "orientation_correction",
    "appendage_excess", "movement_coverage_gap", "grounding_offset",
    "motion_quality_low", "no_blendshapes", "unmapped_bones",
)


def defect(species: str, kind: str, severity: str, evidence: str,
           dimension: str) -> dict[str, Any]:
    assert kind in DEFECT_KINDS and severity in SEVERITIES
    did = hashlib.sha256(f"{species}:{kind}".encode()).hexdigest()[:12]
    return {"id": f"defect-{did}", "species": species, "kind": kind,
            "severity": severity, "evidence": evidence,
            "pqi_dimension": dimension, "status": "open"}


def task(species: str, defect_id: str, agent: str, operation: str,
         description: str, priority: float) -> dict[str, Any]:
    tid = hashlib.sha256(
        f"{species}:{defect_id}:{operation}".encode()).hexdigest()[:12]
    return {"id": f"task-{tid}", "species": species,
            "defect_id": defect_id, "agent": agent,
            "operation": operation, "description": description,
            "priority": round(priority, 3), "status": "proposed",
            "candidate_only": True,
            "validation_gates": [
                "automated validation suite (20 checks/species)",
                "visual QA rerun: benchmark five + affected species",
                "telemetry before/after or revert",
                "Stephen screenshot confirmation for visual changes",
                "Stephen approval before any production change"],
            "governance": {"auto_apply": False, "auto_deploy": False,
                           "auto_push": False,
                           "production_direct": False}}


def plan(species: str, tasks: list[dict[str, Any]],
         source: str) -> dict[str, Any]:
    pid = hashlib.sha256(
        f"{species}:{'|'.join(t['id'] for t in tasks)}".encode()
    ).hexdigest()[:12]
    return {"id": f"plan-{pid}", "species": species, "source": source,
            "tasks": tasks, "status": "awaiting_stephen_decision",
            "decision_options": ["approve", "reject", "defer"],
            "candidate_asset_only": True,
            "governance": {"auto_apply": False, "auto_deploy": False,
                           "auto_push": False}}
