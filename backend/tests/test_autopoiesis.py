"""Autopoiesis v1.1 tests — lifecycle guards, mutation validation,
shadow-sim selection, dormancy conservation, recycle biomass, lineage
inheritance + rollback, and the /autopoiesis API. All numbers asserted
here are measured from the runs themselves; nothing is faked.
"""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import PhysiologyState
from app.routers.habitats import _HABITATS
from app.services.organism_store import STORE
from app.simulation.ecosystem import EcosystemModel
from app.autopoiesis import lifecycle as lc_mod
from app.autopoiesis.lineage import create_lineage, graph as lineage_graph, rollback
from app.autopoiesis.models import LifecycleState, MutationPatch, PolicyGenome
from app.autopoiesis.mutation_engine import (
    build_proposal, check_physiological_consistency, validate_patch,
)
from app.autopoiesis.selection import clear_cache, evaluate_mutation

client = TestClient(app)


def _lc(age=0, phase="initialize"):
    lc = LifecycleState(organism_id="test_001", species="pikachu")
    lc.age_ticks = age
    lc.phase = phase
    return lc


def _state(**kw):
    base = {"energy": 0.8, "hunger": 0.3, "hydration": 0.8, "fatigue": 0.1,
            "stress": 0.1, "injury": 0.0, "reproductive_drive": 0.1}
    base.update(kw)
    return PhysiologyState(**base)


# --- lifecycle guards (physiology, not timers) ---------------------------
def test_initialize_to_grow_after_first_tick():
    assert lc_mod.evaluate_transition(_lc(0), _state(), 0, 5) is None
    assert lc_mod.evaluate_transition(_lc(1), _state(), 1, 5)[0] == "grow"


def test_grow_to_mature_at_maturity_threshold():
    assert lc_mod.evaluate_transition(_lc(39, "grow"), _state(), 39, 5) is None
    assert lc_mod.evaluate_transition(_lc(40, "grow"), _state(), 40, 5)[0] == "mature"


def test_dormancy_enter_and_exit_are_physiology_guards():
    exhausted = _state(energy=0.2, fatigue=0.7)
    assert lc_mod.evaluate_transition(_lc(50, "mature"), exhausted, 50, 5)[0] == "dormancy"
    # Still exhausted: stays dormant (no transition).
    assert lc_mod.evaluate_transition(_lc(51, "dormancy"), exhausted, 51, 5) is None
    # Recovered: exits to mature.
    recovered = _state(energy=0.6, fatigue=0.3)
    assert lc_mod.evaluate_transition(_lc(60, "dormancy"), recovered, 60, 5)[0] == "mature"


def test_recycle_on_energy_exhaustion():
    dead = _state(energy=0.0)
    assert lc_mod.evaluate_transition(_lc(10, "mature"), dead, 10, 5)[0] == "recycle"


def test_mutate_boundary_at_lifecycle_boundary_not_timer():
    # Age 49: no boundary. Age 50: boundary (maturity 40 + interval 25).
    assert lc_mod.evaluate_transition(_lc(49, "mature"), _state(), 49, 5) is None
    phase, _ = lc_mod.evaluate_transition(_lc(50, "mature"), _state(), 50, 5)
    assert phase == "mutate"
    # No budget left: no boundary even at the right age.
    assert lc_mod.evaluate_transition(_lc(50, "mature"), _state(), 50, 0) is None


def test_reproduce_requires_maturity_surplus_and_drive():
    ready = _state(energy=0.8, reproductive_drive=0.6)
    assert lc_mod.evaluate_transition(_lc(50, "mature"), ready, 50, 5)[0] == "reproduce"
    low_drive = _state(energy=0.8, reproductive_drive=0.2)
    # Age 51 (not a mutate boundary at 50) with low drive: no transition —
    # an already-mature organism simply stays mature.
    assert lc_mod.evaluate_transition(_lc(51, "mature"), low_drive, 51, 5) is None


def test_recycled_biomass_scales_with_mass_and_energy():
    heavy = lc_mod.recycled_biomass_kg(6.0, 0.8)
    light = lc_mod.recycled_biomass_kg(6.0, 0.0)
    assert heavy > light > 0
    assert lc_mod.recycled_biomass_kg(None, 0.5) == 0.39  # 1.0 * 0.6 * (0.3 + 0.7*0.5)


# --- mutation validation ---------------------------------------------------
def test_validate_patch_rejects_unknown_behavior_and_out_of_range():
    bad_behavior = MutationPatch(target="utility_weights", key="teleport", delta=0.1)
    assert validate_patch(bad_behavior)
    bad_delta = MutationPatch(target="utility_weights", key="seek_food", delta=0.9)
    assert validate_patch(bad_delta)
    bad_trait = MutationPatch(target="personality", key="luck", delta=0.1)
    assert validate_patch(bad_trait)
    good = MutationPatch(target="utility_weights", key="seek_food", delta=0.25)
    assert validate_patch(good) == []


def test_build_proposal_rejects_invalid_patch():
    with pytest.raises(ValueError):
        build_proposal("m1", "o1", "l1",
                       MutationPatch(target="utility_weights", key="teleport", delta=0.1),
                       "rule_based", 0, STORE.get("pikachu"), PolicyGenome())


def test_consistency_rejects_genome_that_disables_feeding():
    genome = PolicyGenome(utility_weights={"seek_food": 0.0})
    problems = check_physiological_consistency(STORE.get("pikachu"), genome)
    assert any("seek_food" in p for p in problems)
    assert check_physiological_consistency(STORE.get("pikachu"), PolicyGenome()) == []


# --- selection: only measured improvement adopts ---------------------------
def test_selection_adopts_beneficial_and_rejects_harmful():
    clear_cache()
    profile = STORE.get("pikachu")
    good = MutationPatch(target="utility_weights", key="seek_food", delta=0.25)
    bad = MutationPatch(target="utility_weights", key="seek_food", delta=-0.5)
    v_good = evaluate_mutation(profile, PolicyGenome(), good, steps=60, seed=42)
    v_bad = evaluate_mutation(profile, PolicyGenome(), bad, steps=60, seed=42)
    assert v_good["adopted"] is True and v_good["fitness_delta"] > 0.01
    assert v_bad["adopted"] is False and v_bad["fitness_delta"] <= 0.01
    # Deterministic: same inputs, same verdict.
    assert evaluate_mutation(profile, PolicyGenome(), good, steps=60, seed=42)["fitness_delta"] == v_good["fitness_delta"]


# --- dormancy conserves energy ---------------------------------------------
def test_dormancy_conserves_energy_vs_active_control():
    profile = STORE.get("pikachu")
    habitat = _HABITATS["temperate_forest"]

    def run(autopoiesis: bool) -> float:
        model = EcosystemModel({"pikachu": profile}, habitat, {"pikachu": 1},
                               seed=42, autopoiesis=autopoiesis)
        agent = model.agents[0]
        agent.state.energy = 0.2
        agent.state.fatigue = 0.7
        agent.state.hunger = 0.3
        model.run(10)
        return agent.state.energy

    dormant_energy = run(True)
    active_energy = run(False)
    assert dormant_energy > active_energy
    assert dormant_energy > 0.0  # dormant organism survives the 10 ticks


# --- recycle + full autopoiesis run -----------------------------------------
def test_autopoiesis_run_recycles_biomass_and_shows_phases():
    profiles = {n: STORE.get(n) for n in
                ("pikachu", "bulbasaur", "caterpie", "pidgeotto", "squirtle", "oddish")}
    model = EcosystemModel(profiles, _HABITATS["temperate_forest"],
                           {"pikachu": 8, "bulbasaur": 8, "caterpie": 12,
                            "pidgeotto": 4, "squirtle": 6, "oddish": 10},
                           seed=42, autopoiesis=True)
    result = model.run(120)
    apo = result["autopoiesis"]
    assert apo["stats"]["phase_transitions"] > 100
    assert apo["stats"]["mutations_proposed"] > 0
    assert apo["stats"]["mutations_adopted"] + apo["stats"]["mutations_rejected"] \
        == apo["stats"]["mutations_proposed"]
    assert apo["stats"]["offspring"] > 0
    assert apo["nutrient_pool_kg"] > 0
    assert apo["stats"]["recycled_biomass_kg"] > 0
    phases = set(apo["final_phases"].values())
    assert "mature" in phases and "recycle" in phases
    # Deterministic: same seed, same stats.
    model2 = EcosystemModel(profiles, _HABITATS["temperate_forest"],
                            {"pikachu": 8, "bulbasaur": 8, "caterpie": 12,
                             "pidgeotto": 4, "squirtle": 6, "oddish": 10},
                            seed=42, autopoiesis=True)
    assert model2.run(120)["autopoiesis"]["stats"] == apo["stats"]


def test_v1_run_without_autopoiesis_has_no_autopoiesis_key():
    profiles = {"pikachu": STORE.get("pikachu")}
    model = EcosystemModel(profiles, _HABITATS["temperate_forest"],
                           {"pikachu": 5}, seed=42)
    assert "autopoiesis" not in model.run(20)


# --- lineage ------------------------------------------------------------------
def test_lineage_inheritance_and_rollback_via_api():
    r = client.post("/api/v1/autopoiesis/organisms", json={"species": "pikachu", "seed": 7})
    assert r.status_code == 200, r.text
    org = r.json()
    # Reproduce: offspring inherits a recombined genome.
    r = client.post(f"/api/v1/autopoiesis/organisms/{org['id']}/reproduce")
    assert r.status_code == 200, r.text
    child = r.json()["offspring"]
    assert child["lineage_id"] != org["lineage_id"]
    assert child["species"] == "pikachu"
    assert child["phase"] == "initialize"
    g = client.get(f"/api/v1/autopoiesis/organisms/{org['id']}/lineage")
    assert g.status_code == 200
    assert g.json()["chain"][0]["generation"] == 0
    # Adopt a beneficial mutation, then roll it back.
    r = client.post(f"/api/v1/autopoiesis/organisms/{org['id']}/mutations/propose",
                    json={"source": "rule_based"})
    assert r.status_code == 200, r.text
    proposal = r.json()
    r = client.post(f"/api/v1/autopoiesis/organisms/{org['id']}/mutations/{proposal['id']}/evaluate",
                    json={"steps": 60, "seed": 42})
    assert r.status_code == 200, r.text
    verdict = r.json()
    assert verdict["proposal"]["status"] in ("adopted", "rejected")
    if verdict["proposal"]["status"] == "adopted":
        before = client.get(f"/api/v1/autopoiesis/organisms/{org['id']}/lifecycle").json()
        assert before["genome"]["utility_weights"].get(proposal["patch"]["key"], 1.0) != 1.0
        r = client.post(f"/api/v1/autopoiesis/organisms/{org['id']}/lineage/rollback",
                        json={"mutation_id": proposal["id"]})
        assert r.status_code == 200, r.text
        after = client.get(f"/api/v1/autopoiesis/organisms/{org['id']}/lifecycle").json()
        assert after["genome"]["utility_weights"].get(proposal["patch"]["key"], 1.0) == 1.0


def test_lineage_graph_and_fork():
    rec = create_lineage("org_a", "bulbasaur", PolicyGenome(), step=0)
    child = create_lineage("org_b", "bulbasaur", PolicyGenome(), step=10,
                           parent_lineage_id=rec.lineage_id, generation=1)
    g = lineage_graph(child.lineage_id)
    assert len(g["chain"]) == 2
    assert g["chain"][0]["lineage_id"] == rec.lineage_id
    assert g["chain"][1]["generation"] == 1
    with pytest.raises(KeyError):
        lineage_graph("lin_missing")


# --- API: lifecycle, tick, dormancy, recycle, stats -------------------------
def test_api_lifecycle_tick_and_dormancy():
    r = client.post("/api/v1/autopoiesis/organisms", json={"species": "squirtle", "seed": 3})
    org_id = r.json()["id"]
    r = client.post(f"/api/v1/autopoiesis/organisms/{org_id}/tick", json={"steps": 1})
    assert r.status_code == 200
    assert r.json()["organism"]["phase"] == "grow"
    # Force exhaustion -> dormancy on the next tick.
    r = client.post(f"/api/v1/autopoiesis/organisms/{org_id}/tick",
                    json={"steps": 1, "physiology": {"energy": 0.2, "fatigue": 0.7}})
    assert r.json()["organism"]["phase"] == "dormancy"
    # Manual wake.
    r = client.post(f"/api/v1/autopoiesis/organisms/{org_id}/dormancy",
                    json={"action": "exit", "reason": "test wake"})
    assert r.status_code == 200
    assert r.json()["phase"] in ("grow", "mature")
    # Recycle returns measured biomass.
    r = client.post(f"/api/v1/autopoiesis/organisms/{org_id}/recycle")
    assert r.status_code == 200
    assert r.json()["biomass_kg"] > 0
    assert r.json()["organism"]["phase"] == "recycle"


def test_api_stats_are_measured_counts():
    r = client.get("/api/v1/autopoiesis/stats")
    assert r.status_code == 200
    stats = r.json()
    assert stats["organisms_tracked"] >= 1
    assert stats["mutations_proposed"] >= stats["mutations_adopted"] + stats["mutations_rejected"]
    assert stats["recycled_biomass_kg"] >= 0


def test_api_living_forest_run_with_autopoiesis():
    r = client.post("/api/v1/autopoiesis/simulations/living-forest",
                    json={"steps": 120, "seed": 42})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["steps_run"] == 120
    assert body["autopoiesis"]["stats"]["phase_transitions"] > 0
    assert body["autopoiesis"]["stats"]["mutations_proposed"] > 0
    assert body["autopoiesis"]["stats"]["offspring"] > 0
    assert body["autopoiesis"]["nutrient_pool_kg"] > 0


def test_worldforge_simulate_with_autopoiesis_surfaces_phases():
    r = client.post("/api/v1/worldforge/worlds/living-forest/simulate",
                    json={"steps": 30, "seed": 42, "autopoiesis": True})
    assert r.status_code == 200, r.text
    body = r.json()
    assert "autopoiesis" in body
    assert body["autopoiesis"]["stats"]["phase_transitions"] > 0
    phases = {a.get("lifecycle_phase") for a in body["final_states"]}
    assert phases - {None}  # at least one agent carries a real phase
    # Default (no flag) keeps the v1.0 shape: no autopoiesis key.
    r = client.post("/api/v1/worldforge/worlds/living-forest/simulate",
                    json={"steps": 5, "seed": 42})
    assert "autopoiesis" not in r.json()
