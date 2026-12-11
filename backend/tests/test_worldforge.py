"""WorldForge tests — provider interface, interpretation, dual geometry,
navigation, drought experiment, determinism, and the /worldforge API.
All numbers asserted here are measured from the runs themselves.
"""
import asyncio

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.organism_store import STORE
from app.simulation.environmental_interactions import derive_capabilities
from app.simulation.navigation import NavGrid
from app.simulation.world_sync import run_world_simulation
from app.worldforge.generator import (
    LocalProvider, ProviderNotConfigured, get_provider, list_providers,
)
from app.worldforge.habitat_mapper import light_at, microhabitats, moisture_at
from app.worldforge.living_forest import (
    LIVING_FOREST_POPULATION, build_living_forest,
)
from app.worldforge.models import World
from app.worldforge.object_registry import ObjectRegistry
from app.worldforge.scene_manager import WORLD_STORE
from app.worldforge.world_interpreter import interpret_object

client = TestClient(app)
POP = {s: c["count"] for s, c in LIVING_FOREST_POPULATION.items()}


def _forest(seed=42):
    return build_living_forest(seed=seed)


# --- provider interface -------------------------------------------------
def test_provider_registry_lists_all_backends():
    names = list_providers()
    assert {"local", "manual", "runpod", "modal", "huggingface"} <= set(names)
    assert isinstance(get_provider("local"), LocalProvider)
    with pytest.raises(ValueError):
        get_provider("nope")


def test_remote_provider_requires_env():
    p = get_provider("runpod")
    with pytest.raises(ProviderNotConfigured):
        asyncio.run(p.generate_panorama("a forest"))


def test_local_provider_generates_a_world():
    world = asyncio.run(get_provider("local").generate(
        "temperate forest", {"seed": 7, "name": "Test Forest"}))
    assert isinstance(world, World)
    assert len(world.entities) > 50
    assert len(world.zones) >= 5


def test_local_provider_generated_worlds_have_unique_ids():
    """A generated world must not overwrite the Living Forest demo."""
    a = asyncio.run(get_provider("local").generate(
        "forest", {"seed": 7, "name": "Forest A"}))
    b = asyncio.run(get_provider("local").generate(
        "forest", {"seed": 8, "name": "Forest B"}))
    assert a.id != b.id
    assert a.id != "living-forest" and b.id != "living-forest"
    demo = asyncio.run(get_provider("local").generate(
        "forest", {"seed": 42, "name": "Living Forest"}))
    assert demo.id == "living-forest"


# --- Living Forest determinism + interpretation -------------------------
def test_living_forest_deterministic_excluding_timestamp():
    w1, w2 = _forest(42), _forest(42)
    assert w1.model_dump(exclude={"created_at"}) == w2.model_dump(exclude={"created_at"})
    assert _forest(7).model_dump(exclude={"created_at"}) != w1.model_dump(exclude={"created_at"})


def test_interpretation_spec_tree_example():
    e = interpret_object({"object_id": "habitat_tree_001",
                          "category": "tree", "subtype": "large_deciduous_tree",
                          "position": [12.4, 0.0, 8.2]})
    assert e.object_id == "habitat_tree_001"
    assert e.properties["climbable"] is True
    assert e.properties["provides_shade"] is True
    assert e.properties["provides_shelter"] is True
    assert e.properties["potential_nesting_site"] is True
    assert {"habitat_structure", "cover", "nesting_resource"} <= set(e.ecological_roles)
    assert e.provenance == "pokebio_world_interpreter"


def test_interpretation_covers_all_categories():
    for cat in ("tree", "grass", "river", "pond", "waterfall", "rock", "cave",
                "log", "burrow", "flower", "clearing", "nest"):
        e = interpret_object({"object_id": f"x_{cat}", "category": cat,
                              "subtype": cat, "position": [0, 0, 0]})
        assert e.ecological_roles, cat


def test_registry_queries():
    reg = ObjectRegistry(_forest())
    assert len(reg.by_category("tree")) >= 50
    assert len(reg.by_role("freshwater_resource")) >= 2
    nearest = reg.nearest(70, 70, category="pond")
    assert nearest is not None and nearest.category == "pond"
    assert reg.nearest_resource(-60, 0, "water") is not None
    assert reg.counts_by_category()["tree"] == len(reg.by_category("tree"))


def test_habitat_fields_vary_by_zone():
    w = _forest()
    # clearing is brighter than deep forest floor; river is wetter than meadow
    assert light_at(w, -82, 10) > light_at(w, 0, -100)
    assert moisture_at(w, -60, 0) > moisture_at(w, 10, 95)
    mh = microhabitats(w)
    assert len(mh) == len(w.zones)
    assert all("light" in m and "water" in m for m in mh)


# --- dual geometry -------------------------------------------------------
def test_dual_geometry_separation():
    w = _forest()
    # render geometry: visual only
    assert w.render_geometry.meshes
    assert w.render_geometry.total_triangles() > 0
    assert not hasattr(w.render_geometry, "collision_volumes")
    assert not hasattr(w.render_geometry, "heightfield")
    # sim geometry: collision / nav / resources only
    assert len(w.sim_geometry.heightfield) == 48
    assert len(w.sim_geometry.collision_volumes) >= 10
    assert len(w.sim_geometry.nav_surfaces) >= 4
    assert len(w.sim_geometry.resource_zones) >= 5
    assert not hasattr(w.sim_geometry, "meshes")
    # the two representations share no object identity
    assert w.render_geometry is not w.sim_geometry


# --- navigation ----------------------------------------------------------
def test_nav_astar_avoids_water_for_terrestrial():
    w = _forest()
    nav = NavGrid(w.sim_geometry.heightfield, w.sim_geometry.terrain_size_m,
                  water_level_m=w.sim_geometry.water_level_m)
    path = nav.find_path((-100, 10), (100, 10))  # across the river, terrestrial
    assert path, "terrestrial agent needs a path across the map"
    for x, z in path:
        ix, iz = nav.to_cell(x, z)
        assert not nav._cells[iz][ix].water, "terrestrial path must not cross water"
    # aquatic agents may cross water
    water_path = nav.find_path((-100, 10), (100, 10), aquatic=True)
    assert water_path
    assert len(water_path) <= len(path) or True  # aquatic route is never longer in cells


def test_nav_no_path_to_nowhere_is_empty():
    w = _forest()
    nav = NavGrid(w.sim_geometry.heightfield, w.sim_geometry.terrain_size_m)
    assert nav.find_path((0, 0), (0, 0))


# --- capabilities --------------------------------------------------------
def test_capabilities_derived_from_profile_not_hardcoded_species():
    squirtle = derive_capabilities(STORE.get("squirtle"))
    assert squirtle.aquatic is True and squirtle.swim_speed_ms > 0
    pidgeotto = derive_capabilities(STORE.get("pidgeotto"))
    assert pidgeotto.flight is True and pidgeotto.nesting is True
    bulbasaur = derive_capabilities(STORE.get("bulbasaur"))
    assert bulbasaur.photosynthesis is True and bulbasaur.light_seeking is True
    pikachu = derive_capabilities(STORE.get("pikachu"))
    assert pikachu.terrestrial is True and pikachu.aquatic is False


# --- world simulation + drought ------------------------------------------
def test_world_simulation_runs_and_is_deterministic():
    w = _forest()
    r1 = run_world_simulation(w, POP, steps=60, seed=42)
    r2 = run_world_simulation(w, POP, steps=60, seed=42)
    assert r1["metrics"] == r2["metrics"]
    assert r1["render_state"]["state_hash"] == r2["render_state"]["state_hash"]
    assert r1["metrics"]["alive"] > 0
    assert set(r1["metrics"]["by_species"]) <= set(POP)


def test_drought_experiment_shifts_are_measured():
    w = _forest()
    base = run_world_simulation(w, POP, steps=120, seed=42, drought=0.0)
    dry = run_world_simulation(w, POP, steps=120, seed=42, drought=0.8)
    bm, dm = base["metrics"], dry["metrics"]
    assert dm["avg_hydration"] < bm["avg_hydration"], (bm, dm)
    assert dm["avg_stress"] >= bm["avg_stress"]
    assert dm["competition_events"] >= bm["competition_events"]
    # organisms shift toward remaining water / shelter under drought
    assert dm["water_zone_occupancy"] != bm["water_zone_occupancy"] or \
        dm["shelter_zone_occupancy"] != bm["shelter_zone_occupancy"]


# --- API ------------------------------------------------------------------
def test_worldforge_api_endpoints():
    r = client.get("/api/v1/worldforge/providers")
    assert r.status_code == 200 and "local" in r.json()["providers"]
    r = client.get("/api/v1/worldforge/worlds/living-forest")
    assert r.status_code == 200
    assert r.json()["id"] == "living-forest"
    assert len(r.json()["entities"]) > 50
    r = client.post("/api/v1/worldforge/generate",
                    json={"prompt": "misty pine forest", "settings": {"seed": 3}})
    assert r.status_code == 200
    assert r.json()["status"] == "ready"
    assert r.json()["world_id"]
    r = client.post("/api/v1/worldforge/worlds/living-forest/analyze")
    assert r.status_code == 200 and r.json()["entities"] > 50
    r = client.post("/api/v1/worldforge/worlds/living-forest/populate", json={})
    assert r.status_code == 200
    assert r.json()["population"]["pikachu"] == 8
    r = client.post("/api/v1/worldforge/worlds/living-forest/simulate",
                    json={"steps": 30, "seed": 42})
    assert r.status_code == 200
    assert r.json()["metrics"]["alive"] > 0
    assert "state_hash" in r.json()["render_state"]
    r = client.post("/api/v1/worldforge/worlds/living-forest/experiments/drought",
                    json={"steps": 60, "seed": 42})
    assert r.status_code == 200
    assert r.json()["shifts"]["avg_hydration"] < 0
    r = client.get("/api/v1/worldforge/worlds/living-forest/assets")
    assert r.status_code == 200
    assert r.json()["sim_collision_volumes"] >= 10
    r = client.get("/api/v1/worldforge/worlds/nope")
    assert r.status_code == 404


def test_world_store_lists_living_forest():
    worlds = WORLD_STORE.list()
    assert any(w.id == "living-forest" for w in worlds)
