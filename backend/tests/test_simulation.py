from app.models import SimulationConfig
from app.services.organism_store import STORE
from app.simulation.ecosystem import EcosystemModel
from app.routers.habitats import _HABITATS

def _model(seed=42):
    profiles = {n: STORE.get(n) for n in ("pikachu", "bulbasaur", "pidgeotto", "magikarp")}
    profiles = {k: v for k, v in profiles.items() if v is not None}
    return EcosystemModel(profiles, _HABITATS["temperate_forest"],
                          {"pikachu": 5, "bulbasaur": 5, "pidgeotto": 2}, seed=seed)

def test_determinism_same_seed_same_result():
    r1 = _model(7).run(50)
    r2 = _model(7).run(50)
    assert r1["metrics"] == r2["metrics"]
    assert r1["final_states"] == r2["final_states"]
    assert r1["events"] == r2["events"]

def test_different_seed_can_differ():
    r1 = _model(1).run(50)
    r2 = _model(2).run(50)
    # positions are seeded; at least the final states should differ
    assert r1["final_states"] != r2["final_states"]

def test_population_metrics_tracked():
    result = _model().run(20)
    m = result["metrics"]
    assert m["population"] <= 12
    assert set(m["by_species"]) <= {"pikachu", "bulbasaur", "pidgeotto"}
    assert 0.0 <= m["avg_energy"] <= 1.0

def test_spec_example_population_runs():
    profiles = {n: STORE.get(n) for n in ("pikachu", "bulbasaur", "pidgeotto", "gyarados")}
    profiles = {k: v for k, v in profiles.items() if v is not None}
    model = EcosystemModel(profiles, _HABITATS["temperate_forest"],
                           {"pikachu": 10, "bulbasaur": 10, "pidgeotto": 5, "gyarados": 3},
                           seed=42)
    result = model.run(30)
    assert result["steps_run"] == 30
    assert result["metrics"]["population"] > 0
