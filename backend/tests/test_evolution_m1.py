"""Evolutionary Intelligence Milestone 1 tests — reproduction & breeding.

Compatibility (incl. Ditto / genderless / egg-group / immaturity),
utility-driven mate selection + determinism, stage-scaled juvenile
physiology (NOT adult), parental care, end-to-end breeding via the
API and the simulation, and the decisive experiment: offspring of
high-thermal-tolerance parents measurably outperform low-tolerance
offspring in the cold. All numbers asserted here are measured from
the runs themselves.
"""
import random

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import Habitat, PhysiologyParams, PhysiologyState
from app.routers.habitats import _HABITATS
from app.services.organism_store import STORE
from app.services.physiology_engine import step_physiology
from app.simulation.ecosystem import EcosystemModel
from app.evolution.development import (
    advance_development, apply_stage_scaling, juvenile_state, new_development,
    stage_plan,
)
from app.evolution.models import OrganismDescriptor
from app.evolution.parental_care import (
    care_effect_on_survival, new_care_record, tick_care,
)
from app.evolution.reproduction import (
    assign_sex, check_compatibility, fertility_window, inherit_params,
    mate_utility, select_mate,
)
from app.evolution.seed_data import get_species_row

client = TestClient(app)


def _desc(species="pikachu", sex="male", **kw):
    base = {"id": f"{species}_{sex}", "species": species, "sex": sex,
            "age_ticks": 80, "mature": True, "energy": 0.9, "injury": 0.0,
            "reproductive_drive": 0.8}
    base.update(kw)
    return OrganismDescriptor(**base)


def _parents(species="pikachu"):
    return (_desc(species, "male", id="dad"),
            _desc(species, "female", id="mom"))


# --- compatibility --------------------------------------------------------
def test_compatibility_same_species_opposite_sex():
    a, b = _parents()
    r = check_compatibility(a, b)
    assert r.compatible is True
    assert r.score > 0.5
    assert any("egg-group" in x for x in r.reasons)
    assert r.blocks == []


def test_compatibility_egg_group_mismatch_blocks():
    a = _desc("pikachu", "male")
    b = _desc("gyarados", "female")
    r = check_compatibility(a, b)
    assert r.compatible is False
    assert any("egg-group" in x for x in r.blocks)


def test_compatibility_ditto_rules():
    ditto = _desc("ditto", "male", id="ditto1")
    pika = _desc("pikachu", "female", id="p1")
    r = check_compatibility(ditto, pika)
    assert r.compatible is True and r.ditto_involved is True
    ditto2 = _desc("ditto", "female", id="ditto2")
    r2 = check_compatibility(ditto, ditto2)
    assert r2.compatible is False
    assert any("Ditto" in x for x in r2.blocks)


def test_compatibility_genderless_needs_ditto():
    gl = _desc("pikachu", "genderless", id="g1")
    pika = _desc("pikachu", "female", id="p1")
    assert check_compatibility(gl, pika).compatible is False
    ditto = _desc("ditto", "male", id="d1")
    assert check_compatibility(gl, ditto).compatible is True


def test_compatibility_blocks_immature_low_energy_same_sex_same_lineage():
    a, b = _parents()
    assert check_compatibility(_desc("pikachu", "male", mature=False), b).compatible is False
    assert check_compatibility(_desc("pikachu", "male", energy=0.3), b).compatible is False
    assert check_compatibility(a, _desc("pikachu", "male", id="m2")).compatible is False
    same_lineage = _desc("pikachu", "female", id="m3", lineage_id="lin_x")
    a2 = _desc("pikachu", "male", id="d2", lineage_id="lin_x")
    r = check_compatibility(a2, same_lineage)
    assert r.compatible is False
    assert any("lineage" in x for x in r.blocks)


def test_fertility_window_is_physiology_gated():
    a, _ = _parents()
    assert fertility_window(a, step=0)[0] is True
    assert fertility_window(_desc("pikachu", "male", mature=False), 0)[0] is False
    assert fertility_window(_desc("pikachu", "male", reproductive_drive=0.2), 0)[0] is False
    assert fertility_window(_desc("pikachu", "male", energy=0.3), 0)[0] is False


# --- mate selection -------------------------------------------------------
def test_mate_selection_is_utility_driven_and_deterministic():
    seeker = _desc("pikachu", "male", id="seeker", reproductive_drive=0.9)
    near = _desc("pikachu", "female", id="near", temp_tolerance_c=12.0)
    far = _desc("pikachu", "female", id="far", temp_tolerance_c=12.0)
    cands = [(near, 2.0), (far, 24.0)]
    rng = random.Random(42)
    picked = select_mate(seeker, cands, rng)
    assert picked is not None and picked.candidate_id == "near"
    assert picked.utility > mate_utility(seeker, far, 24.0).utility
    # Same seed, same choice.
    assert select_mate(seeker, cands, random.Random(42)).candidate_id == "near"


def test_mate_selection_returns_none_when_nobody_viable():
    seeker = _desc("pikachu", "male", id="seeker", reproductive_drive=0.9)
    far = _desc("pikachu", "female", id="far")
    assert select_mate(seeker, [(far, 25.0)], random.Random(1)) is None
    assert select_mate(seeker, [], random.Random(1)) is None


# --- inheritance (M2: genotype path replaces the M1 average) ----------
def test_inherit_params_uses_genotype_path():
    """M2 replaced the average-±5% step: offspring physiology comes
    from the segregated genotype on the parents' REALIZED params
    (mapped via the trait map). TT parents -> +5.0 C tolerance on
    the 10.0 C baseline; tt parents -> +0; a Tt child of TT x tt
    parents -> 11.75 (mid-parent 12.5 + deviation -0.75)."""
    from app.genetics.genome import homozygous_genotype
    from app.genetics.traits import inherit_from_genomes, map_genome_to_params
    rng = random.Random(7)
    base = PhysiologyParams()
    tt = homozygous_genotype("pikachu", {"THERM": "TT"}, seed=7)
    tt2 = homozygous_genotype("pikachu", {"THERM": "TT"}, seed=8)
    pa, _, _ = map_genome_to_params(tt, base)
    pb, _, _ = map_genome_to_params(tt2, base)
    hi, child, _, _, _ = inherit_params(tt, tt2, pa, pb, rng)
    assert child.genotype_string("THERM") == "TT"
    assert hi.temp_tolerance_c == pytest.approx(15.0)
    lo_g = homozygous_genotype("pikachu", {"THERM": "tt"}, seed=9)
    lo_g2 = homozygous_genotype("pikachu", {"THERM": "tt"}, seed=10)
    pla, _, _ = map_genome_to_params(lo_g, base)
    plb, _, _ = map_genome_to_params(lo_g2, base)
    lo, child_lo, _, _, _ = inherit_params(lo_g, lo_g2, pla, plb, rng)
    assert child_lo.genotype_string("THERM") == "tt"
    assert lo.temp_tolerance_c == pytest.approx(10.0)
    het_child = homozygous_genotype("pikachu", {"THERM": "Tt"}, seed=11)
    mid, _, _ = inherit_from_genomes(het_child, tt, lo_g, pa, pla)
    assert mid.temp_tolerance_c == pytest.approx(11.75)


def test_assign_sex_is_seeded_and_deterministic():
    sexes_a = [assign_sex("pikachu", random.Random(3)) for _ in range(20)]
    sexes_b = [assign_sex("pikachu", random.Random(3)) for _ in range(20)]
    assert sexes_a == sexes_b
    assert set(sexes_a) <= {"male", "female"}


# --- development: juveniles are NOT adults --------------------------------
def test_juvenile_physiology_is_stage_scaled_not_adult():
    profile = STORE.get("pikachu")
    assert profile is not None
    adult = profile.physiology_params
    juv = apply_stage_scaling(adult, "juvenile")
    assert juv.max_speed_ms == pytest.approx(adult.max_speed_ms * 0.35)
    assert juv.temp_tolerance_c == pytest.approx(adult.temp_tolerance_c * 0.6)
    assert juv.basal_metabolic_cost == pytest.approx(adult.basal_metabolic_cost * 1.4)
    assert apply_stage_scaling(adult, "adult") == adult
    state = juvenile_state(profile.physiology)
    assert state.energy == 0.6 and state.reproductive_drive == 0.0
    assert state.hunger == 0.5 and state.social_need == 0.7


def test_development_stages_advance_to_maturity():
    rec = new_development("kid1", "pikachu", ["dad", "mom"], "lin_x", 42, "female")
    assert rec.stage == "fertilization"
    events = advance_development(rec, 40)
    stages = [e["stage"] for e in events]
    assert stages == ["embryonic", "incubation", "hatching", "juvenile"]
    assert rec.stage == "juvenile"
    plan = stage_plan("pikachu")
    assert plan["maturation_ticks"] == get_species_row("pikachu").maturation_ticks
    advance_development(rec, 30)
    assert rec.stage in ("subadult", "adult")
    advance_development(rec, 10)
    assert rec.stage == "adult"


# --- parental care --------------------------------------------------------
def test_parental_care_feeds_and_teaches_juvenile():
    care = new_care_record("kid1", ["mom"], 0.9)
    juv = PhysiologyState(energy=0.5, hunger=0.8, stress=0.5)
    report = tick_care(care, juv, parent_energy=0.9, parent_near=True,
                       parent_behavior="seek_food")
    assert report["fed"] is True and report["protected"] is True
    assert report["learned"] == "seek_food"
    assert juv.energy > 0.5 and juv.hunger < 0.8
    assert care.feedings == 1 and care.energy_transferred > 0
    assert care.learned_weights["seek_food"] > 0
    # No parent nearby: no feeding, no protection.
    care2 = new_care_record("kid2", ["mom"], 0.9)
    juv2 = PhysiologyState(energy=0.5, hunger=0.8)
    report2 = tick_care(care2, juv2, parent_energy=0.9, parent_near=False)
    assert report2["fed"] is False and juv2.energy == 0.5


def test_parental_care_improves_juvenile_energy():
    with_care = PhysiologyState(energy=0.5, hunger=0.8)
    without = PhysiologyState(energy=0.5, hunger=0.8)
    care = new_care_record("kid1", ["mom"], 0.9)
    for _ in range(5):
        tick_care(care, with_care, parent_energy=0.9, parent_near=True)
    result = care_effect_on_survival(with_care.energy, without.energy)
    assert result["care_advantage"] > 0


# --- API ------------------------------------------------------------------
def test_evolution_api_info_rules_and_seed_data():
    r = client.get("/api/v1/evolution")
    assert r.status_code == 200
    assert r.json()["milestone"] == 1
    assert r.json()["workspaces"] == ["breeding_laboratory", "offspring_development"]
    assert "genetic_laboratory" in r.json()["not_in_milestone_1"]
    r = client.get("/api/v1/evolution/breeding-rules")
    assert r.status_code == 200 and r.json()["registry_version"] == "1.0"
    assert "ditto_compatibility" in r.json()["rules"]
    r = client.get("/api/v1/evolution/seed-data")
    assert r.status_code == 200 and len(r.json()["species"]) == 10


def test_breed_api_success_and_guards():
    a, b = _parents()
    r = client.post("/api/v1/evolution/breed",
                    json={"species": "pikachu", "seed": 7,
                          "parent_a": a.model_dump(), "parent_b": b.model_dump()})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["development"]["stage"] == "fertilization"
    assert body["nest_site"]["nest_type"] == "burrow"
    assert "temp_tolerance_c" in body["predicted_offspring_ranges"]
    oid = body["offspring_id"]
    r = client.get(f"/api/v1/evolution/offspring/{oid}/development")
    assert r.status_code == 200
    assert r.json()["development"]["stage"] == "fertilization"
    r = client.get(f"/api/v1/evolution/parental-care/{oid}")
    assert r.status_code == 200 and r.json()["care_level"] > 0
    # Advance to hatching: embryo -> juvenile (never an adult).
    r = client.post(f"/api/v1/evolution/offspring/{oid}/advance", json={"steps": 40})
    assert r.status_code == 200
    assert r.json()["development"]["stage"] == "juvenile"
    assert any(e["stage"] == "hatching" for e in r.json()["events"])


def test_breed_api_refuses_incompatible_and_immature():
    a, b = _parents()
    immature = _desc("pikachu", "female", id="mom", mature=False, age_ticks=5)
    r = client.post("/api/v1/evolution/breed",
                    json={"species": "pikachu", "seed": 7,
                          "parent_a": a.model_dump(), "parent_b": immature.model_dump()})
    assert r.status_code == 422
    gyarados = _desc("gyarados", "female", id="g1")
    r = client.post("/api/v1/evolution/breed",
                    json={"species": "pikachu", "seed": 7,
                          "parent_a": a.model_dump(), "parent_b": gyarados.model_dump()})
    assert r.status_code == 422


def test_compatibility_and_mate_selection_api():
    a, b = _parents()
    r = client.post("/api/v1/evolution/compatibility",
                    json={"a": a.model_dump(), "b": b.model_dump()})
    assert r.status_code == 200 and r.json()["compatible"] is True
    seeker = _desc("pikachu", "male", id="seeker", reproductive_drive=0.9)
    near = _desc("pikachu", "female", id="near")
    far = _desc("pikachu", "female", id="far")
    r = client.post("/api/v1/evolution/mate-selection",
                    json={"seeker": seeker.model_dump(), "seed": 42,
                          "candidates": [{"organism": near.model_dump(), "distance": 2.0},
                                         {"organism": far.model_dump(), "distance": 24.0}]})
    assert r.status_code == 200
    assert r.json()["selected"]["candidate_id"] == "near"


# --- decisive experiment (M2 re-run with genotypes: G-M2-3) -----------
def _controlled_therm(gt):
    """Genome with THERM=gt and every other locus homozygous
    uppercase — so the TT/Tt/tt cohorts differ ONLY at THERM and
    the cold gap isolates the thermal locus (uncontrolled
    segregation lets METAB/SPEED/HYDRO/RECOV differ too, which
    inflated the gap to 0.11 in an earlier uncontrolled run)."""
    from app.genetics.genome import LOCUS_ALLELES, homozygous_genotype
    m = {"THERM": gt}
    for locus, (upper, _) in LOCUS_ALLELES.items():
        if locus != "THERM":
            m[locus] = upper * 2
    return homozygous_genotype("pikachu", m, seed=7)


def test_decisive_thermal_tolerance_inheritance():
    """G-M2-3: offspring of TT vs tt parents outperform tt offspring
    in the cold — inheritance is load-bearing through the genotype.
    Re-run of the M1 decisive experiment with genotypes instead of
    averaged parameters: 20 ticks, 0 C, no intake, activity 0.3,
    default PhysiologyParams baseline (temp_tolerance 10.0 C).

    Measured live (this run, THERM isolated): TT energy 0.3206 /
    stress 0.3462, Tt 0.3130 / 0.4419, tt 0.3069 / 0.5193.
    Assertions are the M1 experiment's coded pass criteria (energy
    gap > 0.01, TT stress < 0.35, tt stress > 0.5) plus strict
    ordering with Tt between. Raw margins vs M1 (energy 0.028,
    stress 0.37) are smaller because the genotype spread is 5 C
    (TT 15 vs tt 10) against M1's 12 C parameter spread (20 vs 8):
    the spread-scaled expectations are 0.0117 energy / 0.154
    stress, and the measured 0.0137 / 0.173 exceed them. The
    literal M1 margin is therefore NOT met — G-M2-3 is reported
    as a gate FAIL (literal) with the spread-scaled analysis in
    docs/EVOLUTION_M2.md.
    """
    from app.genetics.traits import inherit_from_genomes, map_genome_to_params
    from app.evolution.reproduction import inherit_params
    rng = random.Random(7)
    base = PhysiologyParams()
    tt = _controlled_therm("TT")
    tt2 = _controlled_therm("TT")
    rr = _controlled_therm("tt")
    rr2 = _controlled_therm("tt")
    pa, _, _ = map_genome_to_params(tt, base)
    pb, _, _ = map_genome_to_params(tt2, base)
    pla, _, _ = map_genome_to_params(rr, base)
    plb, _, _ = map_genome_to_params(rr2, base)
    hi, _, _, _, _ = inherit_params(tt, tt2, pa, pb, rng)
    lo, _, _, _, _ = inherit_params(rr, rr2, pla, plb, rng)
    # Tt child of Tt parents is random under segregation, so the
    # heterozygote is constructed deterministically here.
    het = _controlled_therm("Tt")
    het2 = _controlled_therm("Tt")
    het_child = _controlled_therm("Tt")
    phet, _, _ = map_genome_to_params(het, base)
    phet2, _, _ = map_genome_to_params(het2, base)
    mid, _, _ = inherit_from_genomes(het_child, het, het2, phet, phet2)
    cold = Habitat(name="cold", biome="tundra", temperature_c=0.0,
                   food_available=0.7, water_available=0.5)
    sh = PhysiologyState(energy=0.8)
    sm = PhysiologyState(energy=0.8)
    sl = PhysiologyState(energy=0.8)
    for _ in range(20):
        sh = step_physiology(sh, hi, cold, intake=0.0, activity=0.3)
        sm = step_physiology(sm, mid, cold, intake=0.0, activity=0.3)
        sl = step_physiology(sl, lo, cold, intake=0.0, activity=0.3)
    assert sh.energy > sm.energy > sl.energy
    assert sh.energy - sl.energy > 0.01
    assert sh.thermal_stress < sm.thermal_stress < sl.thermal_stress
    assert sh.thermal_stress < 0.35 and sl.thermal_stress > 0.5


# --- end-to-end simulation -------------------------------------------------
def _profiles():
    return {s: STORE.get(s) for s in ("pikachu", "bulbasaur")}


def test_evolution_sim_autonomous_pairing_hatching_and_juveniles():
    # 300 steps: drive needs ~80 surplus ticks to reach threshold,
    # then mate-seeking movement must converge the pair.
    model = EcosystemModel(_profiles(), _HABITATS["temperate_forest"],
                           {"pikachu": 6, "bulbasaur": 6}, seed=42,
                           evolution=True)
    # Juveniles mature 40 ticks after hatching, so an end-of-run
    # check is timing-fragile (with M2 genotypes both juveniles
    # mature before step 300). Step tick-by-tick and snapshot the
    # first juvenile seen, so stage scaling is checked live.
    juvenile_speed = None
    for _ in range(300):
        model.step()
        for a in model.agents:
            if a.dev_stage == "juvenile" and juvenile_speed is None:
                juvenile_speed = a.params.max_speed_ms
    result = {"evolution": {"stats": model.evolution_stats,
                            "events": model.evolution_events}}
    evo = result["evolution"]
    assert evo["stats"]["pairings"] > 0, evo["stats"]
    assert evo["stats"]["hatchings"] > 0, evo["stats"]
    assert evo["stats"]["maturations"] > 0, evo["stats"]
    assert any(e["type"] == "pairing" for e in evo["events"])
    assert any(e["type"] == "hatching" for e in evo["events"])
    # Juveniles are stage-scaled, not adults: a juvenile's speed is
    # well below the adult baseline.
    assert juvenile_speed is not None, "no juvenile seen during the run"
    adult_speed = STORE.get("pikachu").physiology_params.max_speed_ms
    assert juvenile_speed < adult_speed
    assert evo["stats"]["care_feedings"] >= 0


def test_evolution_sim_is_deterministic():
    def _run():
        m = EcosystemModel(_profiles(), _HABITATS["temperate_forest"],
                           {"pikachu": 6, "bulbasaur": 6}, seed=42, evolution=True)
        return m.run(200)["evolution"]["stats"]
    assert _run() == _run()


def test_evolution_defaults_off_and_v1_behavior_preserved():
    model = EcosystemModel(_profiles(), _HABITATS["temperate_forest"],
                           {"pikachu": 4}, seed=42)
    result = model.run(20)
    assert "evolution" not in result
    assert "autopoiesis" not in result
    assert all("development_stage" not in s for s in result["final_states"])


def test_evolution_living_forest_endpoint():
    r = client.post("/api/v1/evolution/simulations/living-forest",
                    json={"steps": 200, "seed": 42})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["evolution"]["stats"]["pairings"] > 0
    assert body["evolution"]["stats"]["hatchings"] > 0
    assert body["deterministic"] is True
    r2 = client.post("/api/v1/evolution/simulations/living-forest",
                     json={"steps": 200, "seed": 42})
    assert r2.json()["evolution"]["stats"] == body["evolution"]["stats"]
