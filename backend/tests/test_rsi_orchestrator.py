"""RSI Lane 4: triage scoring, proposal generation from lane
registries, corroboration, determinism, never-auto-apply governance."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.telemetry.rsi_orchestrator import (  # noqa: E402
    build_proposals, evidence_factor, proposals_from_evolution,
    proposals_from_screenshots, proposals_from_telemetry,
    proposals_from_visual_qa, triage_score)

TELEMETRY = {"candidates": [
    {"species": "pidgeotto", "state": "idle", "kind": "wing_fold_gain",
     "metric": "wing_error", "threshold": 0.20, "rolling_mean": 0.60,
     "breach_batches": 4, "breach_samples": 500,
     "suggested_delta": 0.82, "status": "ready_for_approval",
     "approved": False, "applied": False},
    {"species": "oddish", "state": "idle", "kind": "eye_line_shift",
     "metric": "overlay_error", "threshold": 0.15,
     "rolling_mean": 0.16, "breach_batches": 1, "breach_samples": 10,
     "suggested_delta": -0.04, "status": "collecting_evidence",
     "approved": False, "applied": False},
    {"species": "pikachu", "state": "walk", "kind": "gait_amplitude",
     "metric": "foot_slide", "threshold": 0.25, "rolling_mean": 0.9,
     "breach_batches": 9, "breach_samples": 900,
     "suggested_delta": 0.73, "status": "ready_for_approval",
     "approved": True, "applied": True},
]}
EVOLUTION = {"candidates": [
    {"id": "avian:parameter_set:00000001", "family": "avian",
     "species": "avian", "state": "all", "kind": "parameter_set",
     "fitness": 91.2, "fitness_gain": 1.5,
     "baseline_source": "telemetry", "telemetry_samples": 800,
     "evidence_runs": 2, "status": "ready_for_approval",
     "genome": {"gait_amplitude_scale": 1.2, "spring_zeta": 0.35,
                "wing_fold_gain": 1.06},
     "approved": False, "applied": False},
    {"id": "aquatic:parameter_set:00000002", "family": "aquatic",
     "species": "aquatic", "state": "all", "kind": "parameter_set",
     "fitness": 90.0, "fitness_gain": 2.0,
     "baseline_source": "prior", "telemetry_samples": 0,
     "evidence_runs": 1, "status": "rejected",
     "genome": {}, "approved": False, "applied": False},
]}
VISUAL_QA = {
    "pidgeotto:idle:visual_qa_wing_fold_gain": {
        "species": "pidgeotto", "state": "idle",
        "kind": "wing_fold_gain", "metric": "silhouette_bounds",
        "breach_batches": 2, "breach_samples": 2,
        "evidence": "wings spread at idle", "screenshot": "x.png",
        "status": "collecting_evidence",
        "approved": False, "applied": False},
}


def test_triage_formula_and_evidence_scaling():
    assert evidence_factor(0, 0) == 0.25
    assert evidence_factor(3, 200) == 1.0
    assert evidence_factor(1, 10) < evidence_factor(3, 200)
    t = triage_score(1.0, 3, 200, "screenshot")
    assert t["score"] == 100.0 and t["confidence"] == 1.0
    t2 = triage_score(1.0, 3, 200, "evolution")
    assert t2["score"] == 50.0  # proxy fitness confidence 0.5
    # severity saturates, never exceeds bounds
    assert triage_score(99, 99, 99_999, "telemetry")["score"] <= 100


def test_telemetry_proposals_skip_approved_and_rank():
    props = proposals_from_telemetry(TELEMETRY)
    assert len(props) == 2  # approved pikachu excluded
    by_species = {p["species"]: p for p in props}
    assert by_species["pidgeotto"]["status"] == "awaiting_stephen"
    assert by_species["oddish"]["status"] == "collecting_evidence"
    assert by_species["pidgeotto"]["triage"]["score"] > \
        by_species["oddish"]["triage"]["score"]
    assert by_species["pidgeotto"]["bounded_change"][
        "suggested_delta"] == 0.82
    assert by_species["pidgeotto"]["likely_files"]


def test_evolution_proposals_skip_decided():
    props = proposals_from_evolution(EVOLUTION)
    assert len(props) == 1
    p = props[0]
    assert p["status"] == "awaiting_stephen"
    assert p["bounded_change"]["genes_changed"] == {
        "gait_amplitude_scale": 1.2, "wing_fold_gain": 1.06}
    assert "revert" in p["rollback"]


def test_visual_qa_and_screenshot_proposals():
    qa = proposals_from_visual_qa(VISUAL_QA)
    assert len(qa) == 1 and qa[0]["source"] == "visual_qa"
    shots = proposals_from_screenshots(
        [{"species": "gyarados", "note": "clipped out of frame"},
         {"note": "no species"}, "junk"])
    assert len(shots) == 1
    assert shots[0]["triage"]["confidence"] == 1.0
    assert shots[0]["status"] == "awaiting_stephen"


def test_build_proposals_corroboration_determinism_governance():
    a = build_proposals(TELEMETRY, EVOLUTION, VISUAL_QA,
                        [{"species": "gyarados",
                          "note": "clipped out of frame"}])
    b = build_proposals(TELEMETRY, EVOLUTION, VISUAL_QA,
                        [{"species": "gyarados",
                          "note": "clipped out of frame"}])
    assert a == b  # deterministic
    scores = [p["triage"]["score"] for p in a["proposals"]]
    assert scores == sorted(scores, reverse=True)
    # pidgeotto wing_fold_gain seen by telemetry + visual QA
    pid = [p for p in a["proposals"] if p["species"] == "pidgeotto"]
    assert len(pid) == 2
    assert all(p["triage"]["corroborated"] for p in pid)
    assert all(p["corroborated_by"] for p in pid)
    # governance on every proposal + envelope
    for p in a["proposals"]:
        assert p["governance"]["auto_apply"] is False
        assert p["governance"]["auto_deploy"] is False
        assert p["governance"]["auto_push"] is False
        assert p["decision_options"] == ["approve", "reject", "defer"]
        assert p["validation_gates"] and p["rollback"]
    assert a["governance"]["auto_push"] is False
    assert a["counts"]["awaiting_stephen"] >= 3
    assert a["inputs"]["telemetry_candidates"] == 3


def test_empty_inputs_honest_empty():
    out = build_proposals()
    assert out["proposals"] == []
    assert out["counts"]["total"] == 0
    assert build_proposals({"candidates": "junk"},
                           {"candidates": [42, None]},
                           "junk", [None])["proposals"] == []
