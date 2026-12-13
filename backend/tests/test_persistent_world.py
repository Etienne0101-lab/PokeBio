"""Read-only persistent-world endpoint: mapping, honesty, no writes."""
import json

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
BASE = "/api/v1/persistent-world"


def _write_state(tmp_path, monkeypatch, state):
    automation = tmp_path / "automation"
    automation.mkdir()
    path = automation / "world_state.json"
    path.write_text(json.dumps(state), encoding="utf-8")
    monkeypatch.setenv("POKEBIO_STATE_DIR", str(tmp_path))
    return path


def test_missing_state_404s_honestly(tmp_path, monkeypatch):
    monkeypatch.setenv("POKEBIO_STATE_DIR", str(tmp_path))
    r = client.get(BASE)
    assert r.status_code == 404
    assert "No persistent world state" in r.json()["detail"]


def test_agents_mapped_to_render_contract(tmp_path, monkeypatch):
    _write_state(tmp_path, monkeypatch, {
        "schema": 2, "world_tick": 108, "run_count": 9,
        "last_tick_at": "2026-12-12T21:00:00+00:00",
        "last_phase": "dusk",
        "agents": [
            {"id": "pikachu_001", "species": "pikachu", "x": 50, "y": 100,
             "alive": True, "behavior": "seek_food", "age_ticks": 40,
             "dev_stage": "adult", "parents": [], "routine_state": "active",
             "chronotype": "diurnal",
             "sleep_state": {"state": "active", "wakefulness": 0.9},
             "physiology": {"energy": 0.7, "hydration": 0.6,
                            "hunger": 0.4, "stress": 0.2}},
            {"id": "oddish_002", "species": "oddish", "x": 0, "y": 0,
             "alive": False, "chronotype": "nocturnal",
             "sleep_state": {"state": "asleep"}},
        ],
        "recent_events": [{"type": "automation_run", "world_tick": 108,
                           "continuity": {"genome_hashes": {"a": "x"}}}],
        "metrics": {"births": 3},
    })
    r = client.get(BASE)
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-store"
    body = r.json()
    assert body["source"] == "persistent_automation"
    assert body["read_only"] is True
    assert body["world_tick"] == 108 and body["population"] == 1
    pika, oddish = body["agents"]
    # Grid centre x -> 0 m; grid y=100 -> +120 m on 240 m terrain.
    assert pika["position"] == [0.0, 0.0, 120.0]
    assert pika["sleep_state"] == "active"
    assert pika["chronotype"] == "diurnal"
    assert pika["energy"] == 0.7
    assert oddish["position"] == [-120.0, 0.0, -120.0]
    assert oddish["alive"] is False
    # Continuity hashes are trimmed from the public payload.
    assert "continuity" not in body["recent_events"][0]


def test_terrain_size_scales_positions(tmp_path, monkeypatch):
    _write_state(tmp_path, monkeypatch, {
        "agents": [{"id": "a", "species": "abra", "x": 100, "y": 50,
                    "alive": True}]})
    r = client.get(BASE, params={"terrain_size_m": 100})
    assert r.json()["agents"][0]["position"] == [50.0, 0.0, 0.0]


def test_endpoint_never_writes_state(tmp_path, monkeypatch):
    path = _write_state(tmp_path, monkeypatch, {"agents": []})
    before = path.read_bytes()
    assert client.get(BASE).status_code == 200
    assert path.read_bytes() == before


def test_compartment_comfort_exposed_and_legacy_nulls(tmp_path, monkeypatch):
    _write_state(tmp_path, monkeypatch, {
        "world_tick": 372, "run_count": 31, "last_phase": "night",
        "agents": [
            {"id": "a1", "species": "pikachu", "x": 50, "y": 50,
             "alive": True, "compartment_id": "comp_1_3",
             "env_comfort": 0.81234},
            {"id": "a2", "species": "oddish", "x": 10, "y": 10,
             "alive": True},
        ],
        "dynamics": {"environment": {
            "schema": 1, "tick": 12,
            "stats": {"migrations": 3, "roam_decisions": 87,
                      "comfort_sum": 40.0, "comfort_samples": 50},
            "compartments": [{"id": "comp_1_3", "biome": "grassland"}],
        }},
    })
    body = client.get(BASE).json()
    a1, a2 = body["agents"]
    assert a1["compartment_id"] == "comp_1_3"
    assert a1["env_comfort"] == 0.8123
    assert a1["biome"] == "grassland"
    # Legacy agent without environment fields: nulls, shape intact.
    assert a2["compartment_id"] is None
    assert a2["env_comfort"] is None and a2["biome"] is None
    env = body["environment"]
    assert env["enabled"] is True and env["tick"] == 12
    assert env["occupied_compartments"] == 1
    assert env["mean_comfort"] == 0.8123
    assert env["comfort_samples"] == 50
    assert env["migrations_total"] == 3 and env["roam_decisions"] == 87
