"""On-demand compartment generation orchestration tests.

Mocked worker (httpx MockTransport), tmp state file, dry-run flag.
No real GPU job is ever submitted here.
"""
import json
import os
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import app
from app.services import environment_orchestration as orch

client = TestClient(app)


@pytest.fixture(autouse=True)
def isolated_state(tmp_path, monkeypatch):
    monkeypatch.setenv("POKEBIO_ENV_ASSETS_STATE",
                       str(tmp_path / "state.json"))
    monkeypatch.delenv("POKEBIO_ENV_GENERATION_DRY_RUN", raising=False)
    monkeypatch.delenv("POKEBIO_ENV_MAX_WORLDS_PER_MONTH", raising=False)
    orch._transport = None
    orch.set_decimation_trigger(None)
    yield
    orch._transport = None
    orch.set_decimation_trigger(None)


def mock_worker(handler):
    orch._transport = httpx.MockTransport(handler)


def read_state(tmp_path):
    path = tmp_path / "state.json"
    return json.loads(path.read_text()) if path.exists() else {}


def test_request_live_grassland_no_job(tmp_path):
    def handler(request):  # worker must never be called
        raise AssertionError("worker called for live compartment")
    mock_worker(handler)
    r = client.post("/api/v1/environment-assets/grassland/request")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "live"
    assert body["job_id"] is None
    assert body["assets"]["scene_web_glb"].endswith(
        "/worlds/hw-24dbc464315e/assets/scene-web.glb")
    assert body["estimated_cost_usd"] == pytest.approx(0.59, abs=0.01)
    assert read_state(tmp_path) == {}  # nothing persisted, no audit spam


def test_request_unknown_biome_404():
    assert client.post(
        "/api/v1/environment-assets/nope/request").status_code == 404


def test_request_submits_async_and_is_idempotent(tmp_path):
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path))
        assert request.url.path == "/generate"
        payload = json.loads(request.content)
        assert payload["stage"] == "full" and payload["prompt"]
        return httpx.Response(
            200, json={"job_id": "wfjob-test123", "status": "queued",
                       "world_id": None})
    mock_worker(handler)
    r = client.post("/api/v1/environment-assets/wetland/request")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "queued"
    assert body["job_id"] == "wfjob-test123"
    # Second tap: idempotent, no duplicate job.
    r2 = client.post("/api/v1/environment-assets/wetland/request")
    assert r2.json()["status"] == "queued"
    assert r2.json()["job_id"] == "wfjob-test123"
    assert calls == [("POST", "/generate")]
    state = read_state(tmp_path)
    actions = [a["action"] for a in state["audit"]]
    assert actions == ["requested", "submitted"]
    assert state["entries"]["wetland"]["status"] == "queued"


def test_request_budget_blocked(tmp_path, monkeypatch):
    monkeypatch.setenv("POKEBIO_ENV_MAX_WORLDS_PER_MONTH", "0")

    def handler(request):
        raise AssertionError("worker called despite budget block")
    mock_worker(handler)
    r = client.post("/api/v1/environment-assets/desert/request")
    assert r.status_code == 200
    assert r.json()["status"] == "budget_blocked"
    assert r.json()["job_id"] is None
    actions = [a["action"] for a in read_state(tmp_path)["audit"]]
    assert actions == ["budget_blocked"]


def test_dry_run_never_touches_worker_or_budget(tmp_path, monkeypatch):
    monkeypatch.setenv("POKEBIO_ENV_GENERATION_DRY_RUN", "1")

    def handler(request):
        raise AssertionError("worker called in dry-run")
    mock_worker(handler)
    r = client.post("/api/v1/environment-assets/cave/request")
    body = r.json()
    assert body["status"] == "queued"
    assert body["job_id"].startswith("dry-run-cave-")
    assert "dry-run" in body["message"]
    actions = [a["action"] for a in read_state(tmp_path)["audit"]]
    assert actions == ["requested", "submitted_dry_run"]
    # Refresh keeps dry-run queued without polling the worker.
    entry = client.get("/api/v1/environment-assets/cave").json()
    assert entry["status"] == "queued"


def _seed_entry(tmp_path, biome, **fields):
    state = {"schema": "pokebio.environment_assets_state/1",
             "entries": {biome: fields}, "audit": []}
    (tmp_path / "state.json").write_text(json.dumps(state))


def test_refresh_generating_then_decimating_triggers_once(tmp_path):
    _seed_entry(tmp_path, "river", status="queued",
                job_id="wfjob-river1", requested_at=orch._iso())
    triggered = []
    orch.set_decimation_trigger(
        lambda biome, world_id: triggered.append((biome, world_id)))
    job = {"job_id": "wfjob-river1", "status": "running_scene"}

    def handler(request):
        if request.url.path == "/jobs/wfjob-river1":
            return httpx.Response(200, json=job)
        if request.url.path.endswith("/scene-web.glb"):
            return httpx.Response(404, json={"detail": "not found"})
        raise AssertionError(request.url.path)
    mock_worker(handler)
    entry = client.get("/api/v1/environment-assets/river").json()
    assert entry["status"] == "generating"
    job.update(status="ready", world_id="hw-river123",
               result={"world_id": "hw-river123"})
    entry = client.get("/api/v1/environment-assets/river").json()
    assert entry["status"] == "decimating"
    assert entry["source_world_id"] == "hw-river123"
    assert triggered == [("river", "hw-river123")]
    # Poll again: decimation not re-triggered, probe still 404.
    entry = client.get("/api/v1/environment-assets/river").json()
    assert entry["status"] == "decimating"
    assert triggered == [("river", "hw-river123")]


def test_refresh_probe_promotes_to_live(tmp_path):
    _seed_entry(tmp_path, "coastal", status="decimating",
                job_id="wfjob-coast1", source_world_id="hw-coast123",
                decimation_triggered_at=orch._iso())

    def handler(request):
        assert request.url.path.endswith("/scene-web.glb")
        return httpx.Response(
            206, content=b"g",
            headers={"content-range": "bytes 0-0/7373272"})
    mock_worker(handler)
    entry = client.get("/api/v1/environment-assets/coastal").json()
    assert entry["status"] == "live"
    assert entry["stats"]["web_bytes"] == 7_373_272
    assert entry["assets"]["scene_web_glb"].endswith(
        "/worlds/hw-coast123/assets/scene-web.glb")


def test_refresh_failed_job_then_retry(tmp_path):
    _seed_entry(tmp_path, "tundra", status="generating",
                job_id="wfjob-tundra1", requested_at=orch._iso())
    calls = []

    def handler(request):
        calls.append(request.url.path)
        if request.url.path == "/jobs/wfjob-tundra1":
            return httpx.Response(200, json={
                "job_id": "wfjob-tundra1", "status": "failed",
                "error": "CUDA OOM"})
        if request.url.path == "/generate":
            return httpx.Response(200, json={
                "job_id": "wfjob-tundra2", "status": "queued"})
        raise AssertionError(request.url.path)
    mock_worker(handler)
    entry = client.get("/api/v1/environment-assets/tundra").json()
    assert entry["status"] == "failed"
    assert entry["failure_reason"] == "CUDA OOM"
    r = client.post("/api/v1/environment-assets/tundra/request")
    assert r.json()["status"] == "queued"
    assert r.json()["job_id"] == "wfjob-tundra2"


def test_submit_failure_recorded(tmp_path):
    def handler(request):
        return httpx.Response(500, json={"detail": "worker down"})
    mock_worker(handler)
    r = client.post("/api/v1/environment-assets/volcanic/request")
    assert r.json()["status"] == "failed"
    assert "submission failed" in r.json()["message"]
    actions = [a["action"] for a in read_state(tmp_path)["audit"]]
    assert actions == ["requested", "failed"]


def test_existing_endpoints_parity():
    body = client.get("/api/v1/environment-assets").json()
    assert body["summary"]["live_biomes"] == ["grassland"]
    assert body["generation"]["on_demand"] is True
    assert body["generation"]["budget_guard"]["allowed"]
    assert body["generation"]["budget_guard_default"]["allowed"]
    entry = client.get("/api/v1/environment-assets/grassland").json()
    assert entry["status"] == "live"
    assert client.get("/api/v1/environment-assets/nope").status_code == 404
    assert client.get("/health").json()["status"] == "ok"
