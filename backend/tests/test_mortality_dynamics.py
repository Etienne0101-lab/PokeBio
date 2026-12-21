"""Native mortality/disease + per-species soft cap (2026-12-21).

Stall context: tick 3544, pop 7,031 (Oddish 6,496), last persist
2026-12-18; automation timed out at 900s every run. Fixes: bounded
social attention, state compaction, aging/natural death/disease,
500-per-species emergent cap. OFF = parity identical.
"""
import pytest

from app.routers.habitats import _HABITATS
from app.services.organism_store import STORE
from app.simulation.ecosystem import EcosystemModel
from app.worldforge.living_forest import LIVING_FOREST_POPULATION


@pytest.fixture(autouse=True)
def _fresh_pedigree():
    from app.genetics import pedigree as _ped
    _ped.PEDIGREE.__dict__.clear()
    _ped.PEDIGREE.__dict__.update(_ped.PedigreeStore().__dict__)
    yield


def _model(population, seed=7, **kwargs):
    profiles = {s: STORE.get(s) for s in
                set(population) | set(LIVING_FOREST_POPULATION)}
    return EcosystemModel(profiles, _HABITATS["temperate_forest"],
                          population, seed=seed, **kwargs)


def test_parity_off_unchanged():
    pop = {s: c["count"] for s, c in LIVING_FOREST_POPULATION.items()}
    model = _model(pop, seed=42, autopoiesis=True, evolution=True)
    model.run(200)
    stats = model.evolution_stats
    assert (stats["pairings"], stats["hatchings"],
            stats["care_feedings"]) == (11, 8, 106)
    assert "mortality" not in model.metrics_history[-1]
    assert model.cap_drive_factor("oddish") == 1.0


def test_over_cap_population_converges_down_not_cliff():
    model = _model({"oddish": 900, "squirtle": 10}, seed=3,
                   mortality={"species_cap": 500, "phase_in_ticks": 48})
    model.run(24)
    mid = model.metrics_history[-1]["by_species"]["oddish"]
    assert 500 < mid < 900  # managed decline, no instant cull to cap
    model.run(240)
    end = model.metrics_history[-1]["by_species"]["oddish"]
    assert end < mid  # converging toward cap
    assert model.mortality_stats["deaths_density"] > 0


def test_cap_drive_pressure_never_zero():
    model = _model({"oddish": 2000}, mortality={"species_cap": 500})
    model._species_counts = {"oddish": 2000}
    assert model.cap_drive_factor("oddish") == pytest.approx(0.5)
    model._species_counts = {"oddish": 400}
    assert model.cap_drive_factor("oddish") == 1.0


def test_disease_spreads_recovers_and_kills_at_density():
    model = _model({"oddish": 800}, seed=5,
                   mortality={"species_cap": 500, "phase_in_ticks": 1,
                              "disease_reservoir": 0.01})
    model.run(120)
    assert model.mortality_stats["infections"] > 0
    assert model.mortality_stats["recoveries"] > 0
    metrics = model.metrics_history[-1]["mortality"]
    assert metrics["species_cap"] == 500
    assert "oddish" in metrics["over_cap"] or \
        model.metrics_history[-1]["by_species"]["oddish"] <= 500


def test_senescence_hazard_kills_old_cohort_gradually():
    model = _model({"caterpie": 200}, seed=9,
                   mortality={"species_cap": 500, "phase_in_ticks": 1})
    for agent in model.agents:  # caterpie lifespan 600 ticks
        agent.age_ticks = 900
    model.run(48)
    alive = model.living_population()
    assert 0 < alive < 200  # gradual, not instant mass die-off
    assert model.mortality_stats["deaths_senescence"] > 0


def test_health_and_mortality_elapsed_persist_roundtrip():
    from app.simulation.world_persistence import (
        restore_agent_dynamics, serialize_agent_dynamics,
        serialize_model_dynamics)
    model = _model({"oddish": 20}, mortality={"species_cap": 500})
    model.run(5)
    agent = model.agents[0]
    agent.health_status = "infected"
    agent.infection_ticks = 7
    record = serialize_agent_dynamics(agent)
    assert record["health_status"] == "infected"
    assert len(record["relationships"]) <= 32
    agent.health_status = "susceptible"
    restore_agent_dynamics(agent, record)
    assert agent.health_status == "infected"
    assert agent.infection_ticks == 7
    dynamics = serialize_model_dynamics(model, {}, model.step_count)
    assert dynamics["mortality"]["elapsed_ticks"] == 5
    assert dynamics["mortality"]["species_cap"] == 500


def test_all_151_coverage_complete():
    from app.simulation.coverage import species_coverage
    cov = species_coverage()
    assert cov["species_total"] == 151
    assert all(v == 151 for v in cov["coverage_counts"].values()), cov
    assert cov["gaps"] == {}


def test_kinship_tabular_matches_wright_values():
    from app.genetics import pedigree as ped
    store = ped.PedigreeStore()
    from app.genetics.models import BirthRecord
    from app.genetics.genome import founder_genotype
    import random
    rng = random.Random(1)
    def rec(oid, parents, gen):
        g = founder_genotype("oddish", rng, organism_id=oid, seed=1)
        store.records[oid] = BirthRecord(
            organism_id=oid, species="oddish", parents=parents,
            generation=gen, birth_step=gen * 10, seed=1, genotype=g,
            trait_values={}, mode="sexual" if parents else "founder")
        store.order.append(oid)
    rec("a", [], 0); rec("b", [], 0)
    rec("c", ["a", "b"], 1); rec("d", ["a", "b"], 1)
    rec("e", ["a"], 1)
    assert store.ibd("c", "d") == pytest.approx(0.5)   # full sibs
    assert store.ibd("a", "c") == pytest.approx(0.5)   # parent-offspring
    assert store.ibd("c", "e") == pytest.approx(0.25)  # half sibs
    assert store.ibd("a", "b") == 0.0
