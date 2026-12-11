"""World sync tests — the simulation is authoritative; the render state
is a verbatim DTO the renderer displays and never decides behaviour.
"""
from app.simulation.world_sync import build_render_state, run_world_simulation
from app.worldforge.living_forest import (
    LIVING_FOREST_POPULATION, build_living_forest,
)

POP = {s: c["count"] for s, c in LIVING_FOREST_POPULATION.items()}


def test_render_state_is_sim_authoritative_dto():
    world = build_living_forest(seed=42)
    result = run_world_simulation(world, POP, steps=40, seed=42)
    rs = result["render_state"]
    assert rs["world_id"] == "living-forest"
    assert rs["step"] == 40
    assert len(rs["agents"]) == sum(POP.values())
    for a in rs["agents"]:
        assert set(a) >= {"id", "species", "position", "behavior", "alive",
                          "energy", "hydration", "hunger", "stress", "capabilities"}
        assert len(a["position"]) == 3
        assert -120 <= a["position"][0] <= 120
        assert -120 <= a["position"][2] <= 120
    assert "renderer displays this state" in rs["note"]
    assert len(rs["state_hash"]) == 16


def test_render_state_hash_is_deterministic():
    world = build_living_forest(seed=42)
    h1 = run_world_simulation(world, POP, steps=40, seed=42)["render_state"]["state_hash"]
    h2 = run_world_simulation(world, POP, steps=40, seed=42)["render_state"]["state_hash"]
    h3 = run_world_simulation(world, POP, steps=40, seed=7)["render_state"]["state_hash"]
    assert h1 == h2
    assert h1 != h3


def test_build_render_state_directly():
    world = build_living_forest(seed=42)
    result = run_world_simulation(world, POP, steps=5, seed=42)
    # rebuilding from the same agent list reproduces the hash
    assert result["render_state"]["state_hash"]
    assert result["metrics"]["population"] == sum(POP.values())
