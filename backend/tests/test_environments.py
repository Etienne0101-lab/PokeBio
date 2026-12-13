"""Virtual-environment compartments: niches, comfort, roaming,
resources, persistence, parity.

Stephen's directive (2026-12-12): virtual environments tailored to
each creature's environmental conditions; backend infrastructure
first, per-Pokémon rendering next; never compromise current
operational capacity. Parity gate: environments OFF = Living Forest
11/8/106 bit-identical.
"""
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.environment import (
    BIOMES, all_niches, comfort_score, default_environment, niche_for,
    physiology_factors,
)
from app.main import app

client = TestClient(app)


def _living_forest(**kwargs):
    from app.routers.habitats import _HABITATS
    from app.services.organism_store import STORE
    from app.simulation.ecosystem import EcosystemModel
    from app.worldforge.living_forest import LIVING_FOREST_POPULATION
    population = {s: c["count"]
                  for s, c in LIVING_FOREST_POPULATION.items()}
    profiles = {s: STORE.get(s) for s in population}
    return EcosystemModel(profiles, _HABITATS["temperate_forest"],
                          population, seed=42, autopoiesis=True,
                          evolution=True, **kwargs)


# --- niche profiles -------------------------------------------------------
def test_niche_coverage_151_and_spot_checks():
    niches = all_niches()
    assert len(niches) == 151
    for profile in niches.values():
        assert profile["preferred_biomes"]
        assert all(b in BIOMES for b in profile["preferred_biomes"])
        assert 0.0 < profile["confidence"] <= 1.0
        assert profile["provenance"]["classification"] == \
            "evidence_derived_model_parameters_not_canon"
    gyarados = niche_for("gyarados")
    assert gyarados["preferred_biomes"][0] == "deep_water"
    assert gyarados["water"]["depth_m_preferred"] >= 15
    charmander = niche_for("charmander")
    assert charmander["temperature_c"]["preferred"] >= 28
    assert charmander["humidity"]["preferred"] <= 0.35
    assert charmander["water"]["proximity_preferred"] <= 0.15
    articuno = niche_for(144)  # dex lookup
    assert articuno["species"] == "articuno"
    assert articuno["temperature_c"]["preferred"] <= 0
    assert articuno["preferred_biomes"][0] == "tundra"
    oddish = niche_for("oddish")
    assert oddish["humidity"]["preferred"] >= 0.7
    assert oddish["light_level_preferred"] <= 0.4
    assert niche_for("missingno") is None


def test_biome_catalogue_complete():
    assert len(BIOMES) >= 14
    for biome in BIOMES.values():
        assert biome.scene["palette"] and biome.scene["props"]
        assert biome.capacity > 0
    # Every niche's preferred biomes exist in the default layout.
    system = default_environment()
    present = {c.biome_id for c in system.compartments.values()}
    assert present == set(BIOMES)


# --- comfort ---------------------------------------------------------------
def test_comfort_monotonic_in_temperature_distance():
    niche = niche_for("charmander")
    system = default_environment()
    base = system.compartments["comp_1_3"].conditions()  # grassland
    scores = []
    for temp in (32.0, 26.0, 20.0, 10.0, 0.0):
        conditions = dict(base, temperature_c=temp)
        scores.append(comfort_score(niche, conditions)["comfort"])
    assert scores == sorted(scores, reverse=True)
    assert scores[0] > scores[-1] + 0.15


def test_comfort_prefers_home_biome():
    system = default_environment()
    by_biome = {}
    for comp in system.compartments.values():
        by_biome.setdefault(comp.biome_id, comp)
    assert system.comfort_for("gyarados", by_biome["deep_water"]) > \
        system.comfort_for("gyarados", by_biome["desert"])
    assert system.comfort_for("articuno", by_biome["tundra"]) > \
        system.comfort_for("articuno", by_biome["volcanic"])
    assert system.comfort_for("charmander", by_biome["volcanic"]) > \
        system.comfort_for("charmander", by_biome["tundra"])


def test_physiology_factors_bounded():
    for comfort in (0.0, 0.25, 0.5, 0.75, 1.0):
        factors = physiology_factors(comfort)
        assert 0.90 <= factors["basal_cost_factor"] <= 1.15
        assert 0.85 <= factors["recovery_factor"] <= 1.20
        assert 0.85 <= factors["water_loss_factor"] <= 1.20
    assert physiology_factors(1.0)["basal_cost_factor"] < \
        physiology_factors(0.0)["basal_cost_factor"]


# --- compartments / resources ----------------------------------------------
def test_microclimate_day_night_and_season():
    system = default_environment()
    grass = next(c for c in system.compartments.values()
                 if c.biome_id == "grassland")
    cave = next(c for c in system.compartments.values()
                if c.biome_id == "cave")
    system.tick([], ambient_light=1.0, season_phase=0.25)   # summer noon
    summer_noon = grass.temperature_c
    assert cave.light_level < 0.1  # cave stays dark at noon
    system.tick([], ambient_light=0.0, season_phase=0.75)   # winter night
    assert grass.temperature_c < summer_noon - 8
    assert grass.light_level == 0.0


def test_resource_depletion_and_regeneration():
    system = default_environment()
    comp = system.compartments["comp_2_1"]
    start_food = comp.food
    for _ in range(50):
        system.consume(comp, food=1.0, water=1.0)
    assert comp.food < start_food
    assert comp.food >= 0.12  # floor: never a death trap
    depleted = comp.food
    for _ in range(300):
        system.tick([], ambient_light=0.8, season_phase=0.25)
    assert comp.food > depleted  # regenerates toward equilibrium


def test_roaming_preference_toward_niche():
    system = default_environment()
    system.tick([], ambient_light=0.8)
    # Charmander stranded in tundra (comp_0_0): target must head
    # toward warmer compartments, not stay.
    tundra = system.compartments["comp_0_0"]
    agent = SimpleNamespace(
        species="charmander", x=tundra.center[0], y=tundra.center[1],
        state=SimpleNamespace(hunger=0.3, hydration=0.8, fatigue=0.1),
        personality=None)
    target = system.choose_roam_target(agent)
    assert target is not None
    assert target.id in tundra.adjacent
    assert system.comfort_for("charmander", target) >= \
        system.comfort_for("charmander", tundra)
    # Settled in its best biome with needs met: stays (hysteresis).
    volcanic = next(c for c in system.compartments.values()
                    if c.biome_id == "volcanic")
    agent.x, agent.y = volcanic.center
    assert system.choose_roam_target(agent) is None


# --- ecosystem integration ---------------------------------------------------
def test_parity_off_bit_identical():
    model = _living_forest()
    result = model.run(200)
    stats = result["evolution"]["stats"]
    assert (stats["pairings"], stats["hatchings"],
            stats["care_feedings"]) == (11, 8, 106)
    assert "environment" not in result
    assert all(a.compartment_id == "" and a.env_comfort is None
               for a in model.agents)


def test_environments_on_stable_and_roaming():
    from app.routers.habitats import _HABITATS
    from app.services.organism_store import STORE
    from app.simulation.ecosystem import EcosystemModel
    population = {"charmander": 4, "squirtle": 4, "oddish": 4,
                  "pikachu": 4, "magikarp": 4, "articuno": 2,
                  "sandshrew": 3, "zubat": 3}
    profiles = {s: STORE.get(s) for s in population}
    model = EcosystemModel(
        profiles, _HABITATS["temperate_forest"], population, seed=42,
        personalities=True, day_night=True, cycle_ticks=96,
        start_hour=8.0, environments=True)
    initial = model.env_system.summary(model.agents)["mean_comfort"]
    result = model.run(480)
    alive = [a for a in model.agents if a.alive]
    assert len(alive) >= sum(population.values()) - 2
    assert result["environment"]["mean_comfort"] >= initial
    assert result["environment"]["stats"]["migrations"] > 0
    assert all(a.compartment_id for a in alive)
    dto = alive[0].to_dict()
    assert dto["compartment_id"] and dto["env_comfort"] is not None


# --- persistence ---------------------------------------------------------------
def test_persistence_round_trip_and_backward_compat():
    from app.simulation.world_persistence import (
        restore_model_dynamics, serialize_model_dynamics)
    model = _living_forest(environments=True)
    model.run(30)
    dynamics = serialize_model_dynamics(model, None, world_tick=30)
    assert dynamics["environment"]["compartments"]
    saved_food = {c["id"]: c["food"]
                  for c in dynamics["environment"]["compartments"]}

    restored = _living_forest(environments=True)
    info = restore_model_dynamics(restored, dynamics)
    assert info["environment"]["restored"] is True
    for comp in restored.env_system.compartments.values():
        assert abs(comp.food - saved_food[comp.id]) < 1e-3

    # Pre-environment state (no environment field): loads fresh.
    legacy = _living_forest(environments=True)
    info = restore_model_dynamics(legacy, {"schema": 1})
    assert info["environment"]["restored"] is False
    # Environments off: serialize carries None, restore is a no-op.
    off = _living_forest()
    off_dynamics = serialize_model_dynamics(off, None, world_tick=0)
    assert off_dynamics["environment"] is None
    info = restore_model_dynamics(off, dynamics)
    assert info["environment"]["restored"] is False


# --- API -----------------------------------------------------------------------
def test_environments_api():
    body = client.get("/api/v1/environments").json()
    assert len(body["biomes"]) >= 14
    assert len(body["compartments"]) == 20
    comp = body["compartments"][0]
    assert comp["scene_spec"]["palette"]
    assert comp["microclimate"]["temperature_c"] is not None

    detail = client.get(
        f"/api/v1/environments/compartments/{comp['id']}").json()
    assert detail["id"] == comp["id"]
    assert detail["adjacent_compartments"]
    assert client.get(
        "/api/v1/environments/compartments/nope").status_code == 404

    niche = client.get("/api/v1/environments/niche/gyarados").json()
    assert niche["niche"]["preferred_biomes"][0] == "deep_water"
    assert niche["best_compartment"]["biome"] == "deep_water"
    assert client.get(
        "/api/v1/environments/niche/missingno").status_code == 404


def test_comfort_sampler_populates_summary_without_agents():
    from types import SimpleNamespace
    system = default_environment()
    agents = [SimpleNamespace(species="pikachu", x=50.0, y=50.0,
                              alive=True),
              SimpleNamespace(species="gyarados", x=90.0, y=10.0,
                              alive=True),
              SimpleNamespace(species="oddish", x=30.0, y=60.0,
                              alive=False)]
    for _ in range(3):
        system.tick(agents, ambient_light=0.8)
    # 2 alive agents x 3 ticks sampled; dead agent excluded.
    assert system.stats["comfort_samples"] == 6
    summary = system.summary()  # no agents: sampler aggregate
    assert summary["comfort_samples"] == 6
    assert summary["mean_comfort"] is not None
    assert 0.0 <= summary["mean_comfort"] <= 1.0
    # Sampler state persists additively and restores.
    restored = default_environment()
    restored.restore(system.serialize())
    assert restored.summary()["mean_comfort"] == summary["mean_comfort"]
    assert restored.summary()["comfort_samples"] == 6
    # Legacy serialized state without sampler stats loads fine.
    legacy = default_environment()
    legacy.restore({"compartments": [{"id": "comp_0_0"}],
                    "stats": {"migrations": 1}})
    assert legacy.summary()["mean_comfort"] is None
    assert legacy.summary()["comfort_samples"] == 0
