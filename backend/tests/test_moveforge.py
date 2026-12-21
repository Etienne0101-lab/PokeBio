"""MoveForge: coverage, generation filters, interpretation, cost,
planner autonomy, execution validation."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from app.main import app
from app.moveforge import planner, registry, validation
from app.moveforge.effects import apply_cost, cost_model
from app.moveforge.interpreter import interpret

client = TestClient(app)


def test_all_151_have_queryable_pools():
    cov = registry.coverage()
    assert cov["species_with_pools"] == 151
    assert cov["species_total"] == 151
    assert cov["distinct_moves"] >= 500
    assert cov["species_without_gen1_pool"] == []
    for name in registry.species_names():
        assert registry.learnset(name)["count"] > 0


def test_generation_filters_do_not_collapse():
    gen1 = registry.learnset("pikachu", scope="gen1")
    allm = registry.learnset("pikachu")
    assert 0 < gen1["count"] < allm["count"]
    assert all(1 in m["generations_learnable"] for m in gen1["moves"])
    g9 = registry.learnset("pikachu", generation=9)
    assert all(9 in m["generations_learnable"] for m in g9["moves"])
    tb = next(m for m in allm["moves"] if m["name"] == "thunderbolt")
    assert tb["type"] == "electric" and tb["power"] == 90 and tb["stab"]
    assert tb["learn_details"]  # version-group provenance preserved


def test_interpretation_evidence_classes():
    v = validation.validate()
    assert v["ok"], v["checks"]
    assert set(v["evidence_classes"]) <= {
        "evidence_supported_analogy", "speculative"}
    hb = interpret(registry.move_by_name("hyper-beam"))
    assert hb["evidence_class"] == "speculative"
    assert hb["effect"]["kind"] == "beam"
    tb = interpret(registry.move_by_name("thunderbolt"))
    assert "electrocyte" in tb["biological_interpretation"]
    dig = interpret(registry.move_by_name("dig"))
    assert "locomotion" in dig["mechanics"]
    for mv in registry.all_moves():
        i = interpret(mv)
        assert i["mechanics"] and i["animation"]["phases"]
        assert i["effect"]["kind"] and i["effect"]["color"].startswith("#")


def test_physiological_cost_integrated_state():
    mv = registry.move_by_name("hydro-pump")
    dry = cost_model(mv, stab=True, weather="sunny")
    wet = cost_model(mv, stab=True, weather="rain")
    assert wet["energy"] < dry["energy"]  # environment modulates cost
    assert cost_model(mv, stab=True)["energy"] < \
        cost_model(mv, stab=False)["energy"]
    out = apply_cost({"energy": 0.85, "hydration": 0.85, "fatigue": 0.1},
                     cost_model(mv, stab=True))
    assert out["state_after"]["energy"] < 0.85
    assert out["state_after"]["hydration"] < 0.85
    assert out["state_after"]["fatigue"] > 0.1


def test_planner_physiology_gated_and_deterministic():
    ctx = {"intent": "defend", "weather": "thunderstorm", "energy": 0.8,
           "seed": 7}
    a = planner.plan("pikachu", ctx)
    b = planner.plan("pikachu", ctx)
    assert a["chosen"]["move"] == b["chosen"]["move"]
    assert a["chosen"]["affordable"] and a["chosen"]["reasons"]
    tired = planner.plan("pikachu", {"intent": "rest", "energy": 0.15,
                                     "fatigue": 0.9, "seed": 7})
    assert tired["chosen"] is None or tired["chosen"]["cost"]["energy"] \
        <= 0.15
    assert planner.plan("missingno") is None


def test_api_execute_and_validation():
    r = client.get("/api/v1/moveforge/status")
    assert r.status_code == 200 and r.json()["ok"]
    r = client.post("/api/v1/moveforge/execute", json={
        "species": "pikachu", "move": "thunderbolt",
        "state": {"energy": 0.85, "hydration": 0.85, "fatigue": 0.1},
        "weather": "rain"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["effect"]["kind"] in ("stream", "beam")
    assert body["physiology"]["state_after"]["energy"] < 0.85
    # cannot learn
    r = client.post("/api/v1/moveforge/execute", json={
        "species": "pikachu", "move": "hydro-pump"})
    assert r.status_code == 422
    # exhausted
    r = client.post("/api/v1/moveforge/execute", json={
        "species": "pikachu", "move": "thunderbolt",
        "state": {"energy": 0.03}})
    assert r.status_code == 409
    r = client.post("/api/v1/moveforge/plan", json={
        "species": "bulbasaur",
        "context": {"intent": "forage", "weather": "sunny"}})
    assert r.status_code == 200 and r.json()["chosen"]
    r = client.get("/api/v1/moveforge/species/charizard/moves",
                   params={"scope": "gen1"})
    assert r.status_code == 200 and r.json()["count"] > 0
    assert client.get("/api/v1/moveforge/moves/thunderbolt").json()[
        "learned_by_count"] > 10
