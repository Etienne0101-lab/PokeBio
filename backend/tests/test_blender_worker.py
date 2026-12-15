"""P3DES Blender worker phase: dispatch bounds, registry, honesty."""
import json
import os
from pathlib import Path

os.environ.setdefault("POKEBIO_STATE_DIR", "/tmp/p3des-test-state")

from app.ai_3d_studio import blender_worker


def test_executable_ops_subset_of_registry():
    assert set(blender_worker.EXECUTABLE_OPS) <= set(
        blender_worker.OPERATIONS)
    assert len(blender_worker.EXECUTABLE_OPS) == 7


def test_dispatch_unconfigured_is_honest(monkeypatch):
    monkeypatch.delenv("BLENDER_WORKER_URL", raising=False)
    result = blender_worker.dispatch_candidate_job(
        "pikachu", ["inspect_mesh"])
    assert result["dispatched"] is False
    assert "not configured" in result["error"]


def test_dispatch_rejects_non_executable_ops(monkeypatch):
    monkeypatch.setenv("BLENDER_WORKER_URL", "https://example.invalid")
    result = blender_worker.dispatch_candidate_job(
        "pikachu", ["generate_skeleton"])
    assert result["dispatched"] is False
    assert "no executable" in result["error"]


def test_status_without_worker_is_honest(monkeypatch):
    monkeypatch.delenv("BLENDER_WORKER_URL", raising=False)
    monkeypatch.delenv("BLENDER_BIN", raising=False)
    blender_worker._probe_cache.update({"at": 0.0, "result": None})
    st = blender_worker.status()
    assert st["remote_worker"] is None
    assert st["candidate_only"] is True
    assert st["operations_executable"] == blender_worker.EXECUTABLE_OPS


def test_candidate_registry_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("POKEBIO_STATE_DIR", str(tmp_path))
    job_id = "cand-20261215180000-abcd1234"
    directory = (tmp_path / "ai_3d_studio" / "candidates" / job_id)
    directory.mkdir(parents=True)
    meta = {"job_id": job_id, "species": "pikachu",
            "status": "completed", "candidate_only": True}
    (directory / "metadata.json").write_text(json.dumps(meta))
    assert blender_worker.list_candidates() == [meta]
    assert blender_worker.get_candidate(job_id) == meta
    assert blender_worker.get_candidate("../etc") is None
    assert blender_worker.get_candidate(
        "cand-20261215180000-00000000") is None


def test_blender_ops_script_covers_executable_ops():
    script = (Path(__file__).resolve().parent.parent
              / "blender_worker" / "blender_ops.py").read_text()
    for op in blender_worker.EXECUTABLE_OPS:
        assert op in script
    # Candidate-only governance is baked into the ops script.
    assert "approval_required_for_production" in script
    assert "build_procedural_proxy" in script
