"""Validated auto-apply gates (Stephen 2026-12-20)."""
from app.telemetry.auto_apply import CorrectionOverlayStore, evaluate_gates

CAND = {"species": "pidgeotto", "kind": "grounding_offset",
        "suggested_delta": -0.04, "breach_batches": 3,
        "breach_samples": 240}
VALID = {"selftests_pass": True, "visual_qa_pass": True,
         "metric_before": 0.086, "metric_after": 0.04}


def test_insufficient_evidence_refuses(tmp_path):
    store = CorrectionOverlayStore(tmp_path / "c.json")
    weak = {**CAND, "breach_batches": 2, "breach_samples": 21}
    out = store.auto_apply(weak, VALID)
    assert out["applied"] is False
    assert store.status()["overlay"] == {}


def test_missing_validation_refuses():
    assert evaluate_gates(CAND, None)["eligible"] is False
    assert evaluate_gates(CAND, {**VALID, "visual_qa_pass": False}
                          )["eligible"] is False
    assert evaluate_gates(CAND, {**VALID, "metric_after": 0.09}
                          )["eligible"] is False


def test_out_of_bounds_and_unknown_kind_refuse():
    assert evaluate_gates({**CAND, "suggested_delta": -0.5},
                          VALID)["eligible"] is False
    assert evaluate_gates({**CAND, "kind": "geometry_rebuild"},
                          VALID)["eligible"] is False


def test_validated_applies_and_reverts(tmp_path):
    store = CorrectionOverlayStore(tmp_path / "c.json")
    out = store.auto_apply(CAND, VALID)
    assert out["applied"] is True
    assert store.status()["overlay"]["pidgeotto"][
        "grounding_offset"]["delta"] == -0.04
    assert store.status()["digest"]
    rev = store.revert("pidgeotto", "grounding_offset")
    assert rev["reverted"] and store.status()["overlay"] == {}


def test_screenshot_corroborated_path(tmp_path):
    store = CorrectionOverlayStore(tmp_path / "c.json")
    cand = {**CAND, "breach_batches": 0, "breach_samples": 0}
    out = store.auto_apply(cand, {**VALID,
                                  "screenshot_corroborated": True})
    assert out["applied"] is True
