"""Biodiversity/resource rebalance (Stephen directive 2026-12-15).

Live world at tick 2111: pop 563, Oddish 473 (84%), hydration 0.18.
Mechanisms: demand-scaled resource regeneration, niche
differentiation + conspecific crowding, frequency-dependent
resource access / reproductive-drive build-up (never a gate),
labelled seed-bank rescue. OFF = parity identical.
"""
import pytest

from app.environment import default_environment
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


BIO = {"founder_species": list(LIVING_FOREST_POPULATION),
       "rescue_interval": 48, "rescue_threshold": 4, "rescue_count": 2}


def test_parity_off_unchanged():
    pop = {s: c["count"] for s, c in LIVING_FOREST_POPULATION.items()}
    model = _model(pop, seed=42, autopoiesis=True, evolution=True)
    model.run(200)
    stats = model.evolution_stats
    assert (stats["pairings"], stats["hatchings"],
            stats["care_feedings"]) == (11, 8, 106)
    assert "biodiversity" not in model.metrics_history[-1]
    assert model.bio_access_factor("oddish") == 1.0
    assert model.bio_drive_factor("oddish") == 1.0


def test_frequency_dependent_factors():
    model = _model({"oddish": 84, "squirtle": 6, "bulbasaur": 10},
                   biodiversity=BIO)
    model._refresh_species_share()
    assert model.bio_access_factor("oddish") < 0.6
    assert model.bio_access_factor("squirtle") > 1.1
    assert model.bio_drive_factor("oddish") == 0.35  # floor, never 0
    assert model.bio_drive_factor("squirtle") > 1.2


def test_resource_abundance_regen_scales_with_demand():
    env = default_environment()
    env.biodiversity = True
    comp = env.compartments["comp_2_2"]
    comp.food = comp.water = 0.35
    agents = [type("A", (), {"alive": True, "species": "oddish",
                             "x": 50.0, "y": 37.0})() for _ in range(50)]
    for _ in range(30):
        env.tick(agents, 0.8)
    # Demand-scaled regen lifts stock well off the old floor.
    assert comp.food > 0.7
    assert comp.water > 0.7


def test_seed_bank_rescue_reintroduces_extinct_founders():
    model = _model({"oddish": 40, "bulbasaur": 10}, seed=3,
                   autopoiesis=True, evolution=True,
                   environments=True, biodiversity=BIO)
    model.run(50)  # rescue fires step 1 and again ~step 49
    # Rescue proof is the reintroduction events: rescued prey may
    # legitimately be predated afterwards (ecosystem dynamism).
    rescued = {e["species"] for e in model.events
               if e["type"] == "reintroduction"}
    assert "pikachu" in rescued and "pidgeotto" in rescued
    assert model.biodiversity_stats["reintroductions"] >= 4
    assert any(e["type"] == "reintroduction" for e in model.events)


def test_diversity_and_resources_improve_vs_baseline():
    pop = {"oddish": 84, "bulbasaur": 10, "caterpie": 3, "squirtle": 3}
    base = _model(pop, seed=11, autopoiesis=True, evolution=True,
                  environments=True, day_night=True, cycle_ticks=96,
                  carrying_capacity=300)
    base.run(288)
    bio = _model(pop, seed=11, autopoiesis=True, evolution=True,
                 environments=True, day_night=True, cycle_ticks=96,
                 carrying_capacity=300, biodiversity=BIO)
    bio.run(288)
    bio._refresh_species_share()
    base._refresh_species_share()
    assert bio.diversity_index() > base.diversity_index()
    assert max(bio._species_share.values()) < \
        max(base._species_share.values())
    def mean_hydration(m):
        alive = [a for a in m.agents if a.alive]
        return sum(a.state.hydration for a in alive) / len(alive)
    assert mean_hydration(bio) > mean_hydration(base)
    metrics = bio.metrics_history[-1]["biodiversity"]
    assert metrics["species_present"] >= 5
