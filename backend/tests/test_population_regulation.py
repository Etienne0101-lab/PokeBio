"""Compute budget + environmental resource dynamics (2026-12-13).

Stephen's directives: moderate backend compute so usage stays well
inside the monthly credit, WITHOUT inhibiting organism growth,
dynamic change or communication. So: carrying capacity is a generous
environmental resource reference (competition eases in, floors
apply), reproduction is never gated/paused/culled, and efficiency
optimizations keep cost per organism falling. OFF = parity identical.
"""
import pytest

from app.routers.habitats import _HABITATS
from app.services.organism_store import STORE
from app.simulation.ecosystem import EcosystemModel
from app.worldforge.living_forest import LIVING_FOREST_POPULATION


@pytest.fixture(autouse=True)
def _fresh_pedigree():
    """The pedigree store is a process global; evolution models in
    earlier tests record births at high steps, which breaks tskit
    node-time ordering for later fresh models. Reset per test."""
    from app.genetics import pedigree as _ped
    _ped.PEDIGREE.__dict__.clear()
    _ped.PEDIGREE.__dict__.update(_ped.PedigreeStore().__dict__)
    yield


def _model(population, seed=7, **kwargs):
    profiles = {s: STORE.get(s) for s in population}
    return EcosystemModel(profiles, _HABITATS["temperate_forest"],
                          population, seed=seed, **kwargs)


def _living_forest(**kwargs):
    population = {s: c["count"] for s, c in LIVING_FOREST_POPULATION.items()}
    return _model(population, seed=42, autopoiesis=True, evolution=True,
                  **kwargs)


def test_parity_off_bit_identical():
    model = _living_forest()
    model.run(200)
    stats = model.evolution_stats
    assert (stats["pairings"], stats["hatchings"],
            stats["care_feedings"]) == (11, 8, 106)
    assert "regulation" not in model.metrics_history[-1]


def test_resource_factor_generous_with_floor():
    model = _model({"pikachu": 10}, carrying_capacity=300)
    assert model.regulation_factor(158) == 1.0   # current live pop: no effect
    assert model.regulation_factor(240) == 1.0   # 80% of reference
    assert 0.35 < model.regulation_factor(300) < 1.0
    assert model.regulation_factor(390) == 0.35  # floor, never zero
    assert model.regulation_factor(5000) == 0.35
    off = _model({"pikachu": 10})
    assert off.regulation_factor(10_000) == 1.0


def test_reproduction_never_gated_above_reference():
    """Above the environmental reference, organisms still reproduce —
    resource competition pressures condition/drive rate only."""
    model = _model({"bulbasaur": 30}, seed=3, autopoiesis=True,
                   evolution=True, carrying_capacity=20)
    for agent in model.agents:
        agent.state.energy = 0.95
        agent.state.reproductive_drive = 0.95
    model.run(200)
    assert model.regulation_stats["births"] > 0
    metrics = model.metrics_history[-1]["regulation"]
    assert metrics["carrying_capacity"] == 20
    assert metrics["factor"] >= 0.35


def test_growth_continues_with_reference_set():
    pop = {"bulbasaur": 12, "pikachu": 8}
    model = _model(pop, seed=11, autopoiesis=True, evolution=True,
                   carrying_capacity=300)
    model.run(300)
    assert model.living_population() > sum(pop.values())


def test_social_serialize_prunes_dead_and_network_caps():
    model = _model({"pikachu": 6, "bulbasaur": 6}, osia=True)
    for i, agent in enumerate(model.agents):
        agent.x, agent.y = 50.0 + i, 50.0
    model.run(30)
    living = {a.id for a in model.agents if a.alive}
    dead_id = model.agents[0].id
    model.agents[0].alive = False
    living.discard(dead_id)
    payload = model.social_engine.serialize(living_ids=living)
    assert dead_id not in payload["states"]
    assert all(r["source_id"] in living and r["target_id"] in living
               for r in payload["relationships"])
    assert all(len(r["history"]) <= 5 for r in payload["relationships"])
    view = model.social_engine.network_view(living_ids=living, max_edges=3)
    assert all(n["id"] in living for n in view["nodes"])
    assert len(view["edges"]) <= 3
    assert view["edges_total"] >= len(view["edges"])


def test_persistence_round_trip_with_reference():
    from app.simulation.world_persistence import (
        restore_model_dynamics, serialize_model_dynamics)
    model = _model({"pikachu": 6, "bulbasaur": 6}, seed=5,
                   autopoiesis=True, evolution=True, osia=True,
                   carrying_capacity=300)
    model.run(40)
    dynamics = serialize_model_dynamics(model, None, model.step_count)
    assert dynamics["social"] is not None
    fresh = _model({"pikachu": 6, "bulbasaur": 6}, seed=5,
                   autopoiesis=True, evolution=True, osia=True,
                   carrying_capacity=300)
    info = restore_model_dynamics(fresh, dynamics)
    assert info["social"]["restored"]
    fresh.run(10)
    assert fresh.metrics_history[-1]["regulation"]["carrying_capacity"] == 300
