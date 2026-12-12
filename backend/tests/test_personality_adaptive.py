"""PPIL 1.1 tests: open-but-governed trait vocabulary, candidate
capture from inference, emergent expression, adaptation
crystallization, social learning, heredity (incl. M2 BOLD/SOC
modulation), population/selection visibility, API.

Stephen's directive (2026-12-11): adaptive modification and
evolutionary adaptation over time and through lineage, fully
integrated and hereditary — leverage to add to the accepted traits
in certain cases, governed rather than silent.
"""
import json

from fastapi.testclient import TestClient

from app.main import app
from app.personality.engines.experience_learning import record_experience
from app.personality.engines.generator import (generate_individual,
                                               generate_individuals)
from app.personality.engines.heredity import inherit_personality
from app.personality.engines.population_traits import (
    emergent_trait_report, selection_differential)
from app.personality.engines.social_learning import learn_from_companion
from app.personality.inference.router import validate_interpretation
from app.personality.models.trait_registry import (
    TraitRegistry, normalize_trait_name)
from app.personality.models.traits import TRAITS, Encounter

client = TestClient(app)
THREAT = Encounter(kind="unfamiliar_organism", target_id="stranger-1",
                   threat_level=0.8, novelty=0.6)


# --- trait registry ------------------------------------------------------
def test_registry_seeded_with_core_traits_accepted():
    registry = TraitRegistry()
    traits = registry.all_traits()
    assert [t.name for t in traits] == list(TRAITS)
    assert all(t.kind == "core" and t.status == "accepted"
               and t.heritable for t in traits)


def test_candidate_registration_promotion_and_core_protection():
    registry = TraitRegistry()
    d = registry.register_candidate("defensively_reactive",
                                    source="inference", species="pikachu")
    assert d.status == "candidate" and d.evidence_count == 1
    assert d.locus_link == "BOLD"  # keyword heuristic at registration
    assert d.species_scope == ["pikachu"]
    registry.register_candidate("Defensively Reactive", source="experience")
    assert d.evidence_count == 2 and d.status == "candidate"
    registry.register_candidate("defensively-reactive",
                                source="social_learning")
    assert d.evidence_count == 3 and d.status == "accepted"
    assert "threshold" in d.promotion_reason
    # Core traits: evidence counts, never demoted/removed.
    core = registry.register_candidate("courage", source="inference")
    assert core.kind == "core" and core.status == "accepted"
    assert registry.accept_trait("courage").status == "accepted"
    assert registry.accept_trait("nonexistent_trait") is None


def test_garbage_labels_rejected_without_crashing():
    registry = TraitRegistry()
    for garbage in ("", "  ", "x", "a" * 60, "123abc", "has space!!",
                    None, 42, ["curiosity"]):
        assert normalize_trait_name(garbage) is None
        assert registry.register_candidate(garbage, source="inference") \
            is None
    assert normalize_trait_name(" Vigilant Scanning ") == "vigilant_scanning"


def test_registry_serialization_round_trip():
    registry = TraitRegistry()
    registry.register_candidate("vigilant_scanning", source="mutation",
                                species="pidgeotto")
    registry.accept_trait("vigilant_scanning")
    restored = TraitRegistry.from_dict(
        json.loads(json.dumps(registry.to_dict())))
    d = restored.get("vigilant_scanning")
    assert d.status == "accepted" and d.species_scope == ["pidgeotto"]
    assert [t.name for t in restored.all_traits()
            if t.kind == "core"] == list(TRAITS)


# --- validator candidate capture (the real captured case) ----------------
def test_validator_captures_unknown_label_as_candidate():
    registry = TraitRegistry()
    raw = json.dumps({
        "interpretation": "Alert and cautious, but curious.",
        "suggested_response": "cautious_assess", "confidence": 0.75,
        "rationale_traits": ["sociability", "curiosity", "courage",
                             "defensively_reactive"]})
    result = validate_interpretation(raw, registry=registry,
                                     species="pikachu")
    assert result["rationale_traits"] == ["sociability", "curiosity",
                                          "courage"]
    assert len(result["emergent_candidates"]) == 1
    cand = result["emergent_candidates"][0]
    assert cand["name"] == "defensively_reactive"
    assert cand["status"] == "candidate" and cand["evidence_count"] == 1
    # Repeated evidence promotes; then it is a known rationale trait.
    validate_interpretation(raw, registry=registry, species="pikachu")
    third = validate_interpretation(raw, registry=registry,
                                    species="pikachu")
    assert "defensively_reactive" in third["rationale_traits"]
    assert registry.get("defensively_reactive").status == "accepted"


# --- generator emergent expression ---------------------------------------
def test_generator_expresses_accepted_not_candidates():
    registry = TraitRegistry()
    registry.register_candidate("vigilant_scanning", source="inference",
                                species="pikachu")
    ind = generate_individual("pikachu", seed=11, index=0,
                              registry=registry)
    assert ind.emergent_traits == {}  # candidate: governance first
    registry.accept_trait("vigilant_scanning")
    ind = generate_individual("pikachu", seed=11, index=0,
                              registry=registry)
    assert 0.0 < ind.emergent_traits["vigilant_scanning"] < 1.0
    # Core draws bit-identical to the default-registry individual, and
    # species scope is honoured.
    baseline = generate_individual("pikachu", seed=11, index=0,
                                   registry=TraitRegistry())
    assert ind.traits == baseline.traits
    other = generate_individual("abra", seed=11, index=0, registry=registry)
    assert "vigilant_scanning" not in other.emergent_traits
    # Deterministic given registry state + seed.
    again = generate_individual("pikachu", seed=11, index=0,
                                registry=registry)
    assert again.emergent_traits == ind.emergent_traits


# --- adaptation crystallization ------------------------------------------
def test_repeated_bad_experience_crystallizes_emergent_trait():
    registry = TraitRegistry()
    ind = generate_individual("pikachu", seed=11, index=0,
                              registry=registry)
    core_before = dict(ind.traits)
    crystallized = []
    for _ in range(5):
        learned = record_experience(ind, THREAT, "defensive_display", -0.9,
                                    registry=registry)
        ind = learned["individual"]
        crystallized += learned["adaptation"]["crystallized"]
        assert learned["traits_unchanged"] is True
    assert ind.traits == core_before  # core never rewritten
    assert crystallized, "sustained defensiveness should crystallize"
    assert ind.emergent_traits["defensively_reactive"] >= 0.5
    d = registry.get("defensively_reactive")
    assert d is not None and d.provenance["source"] == "experience"


# --- social learning ------------------------------------------------------
def test_social_learning_spreads_emergent_trait():
    registry = TraitRegistry()
    model, observer = generate_individuals("pikachu", seed=11, count=2,
                                           registry=registry)
    model.emergent_traits["vigilant_scanning"] = 0.9
    result = learn_from_companion(observer, model, strength=0.8,
                                  registry=registry)
    updated = result["individual"]
    assert "vigilant_scanning" in result["acquired_traits"]
    assert 0.0 < updated.emergent_traits["vigilant_scanning"] < 0.9
    assert result["traits_unchanged"] is True
    assert registry.get("vigilant_scanning") is not None
    # Repeated observation converges toward the model.
    for _ in range(10):
        updated = learn_from_companion(updated, model, strength=0.8,
                                       registry=registry)["individual"]
    assert updated.emergent_traits["vigilant_scanning"] > 0.8


def test_social_learning_scaled_by_sociability():
    registry = TraitRegistry()
    model = generate_individual("pikachu", seed=11, index=0,
                                registry=registry)
    model.emergent_traits["vigilant_scanning"] = 0.9
    social = generate_individual("pikachu", seed=11, index=1,
                                 registry=registry)
    shy = social.model_copy(deep=True)
    social.traits.update({"sociability": 0.95, "empathy": 0.95})
    shy.traits.update({"sociability": 0.05, "empathy": 0.05})
    got_social = learn_from_companion(social, model, 0.8, registry)
    got_shy = learn_from_companion(shy, model, 0.8, registry)
    assert got_social["factor"] > got_shy["factor"]
    assert (got_social["individual"].emergent_traits["vigilant_scanning"]
            > got_shy["individual"].emergent_traits["vigilant_scanning"])


# --- heredity -------------------------------------------------------------
def _parents_with_trait(registry, label="defensively_reactive", value=0.9):
    a, b = generate_individuals("pikachu", seed=11, count=2,
                                registry=registry)
    a.emergent_traits[label] = value
    b.emergent_traits[label] = value
    return a, b


def test_offspring_inherit_emergent_trait_and_lineage():
    registry = TraitRegistry()
    a, b = _parents_with_trait(registry)
    inherited = 0
    for seed in range(20):
        child = inherit_personality(a, b, seed=seed, registry=registry,
                                    mutation_rate=0.0)
        assert child.parent_ids == [a.individual_id, b.individual_id]
        assert set(child.traits) == set(TRAITS)
        if "defensively_reactive" in child.emergent_traits:
            inherited += 1
            assert 0.5 < child.emergent_traits["defensively_reactive"] <= 1.0
    assert inherited >= 15  # p_express ~0.94 at parental value 0.9
    # Core traits near mid-parent; seed reproducibility exact.
    child = inherit_personality(a, b, seed=7, registry=registry,
                                mutation_rate=0.0)
    again = inherit_personality(a, b, seed=7, registry=registry,
                                mutation_rate=0.0)
    assert child.model_dump() == again.model_dump()
    for trait in TRAITS:
        mid = (a.traits[trait] + b.traits[trait]) / 2
        assert abs(child.traits[trait] - mid) < 0.25


def test_bold_soc_dosage_modulates_offspring():
    registry = TraitRegistry()
    a, b = _parents_with_trait(registry)
    bold_genome = {"loci": {"BOLD": "BB", "SOC": "CC"}}
    timid_genome = {"loci": {"BOLD": "bb", "SOC": "cc"}}
    bold_courage, timid_courage, bold_soc, timid_soc = [], [], [], []
    for seed in range(30):
        bold = inherit_personality(a, b, seed=seed, genome_a=bold_genome,
                                   genome_b=bold_genome, registry=registry,
                                   mutation_rate=0.0)
        timid = inherit_personality(a, b, seed=seed, genome_a=timid_genome,
                                    genome_b=timid_genome,
                                    registry=registry, mutation_rate=0.0)
        bold_courage.append(bold.traits["courage"])
        timid_courage.append(timid.traits["courage"])
        bold_soc.append(bold.traits["sociability"])
        timid_soc.append(timid.traits["sociability"])
    mean = lambda xs: sum(xs) / len(xs)  # noqa: E731
    assert mean(bold_courage) > mean(timid_courage) + 0.1
    assert mean(bold_soc) > mean(timid_soc) + 0.1


def test_mutation_introduces_governed_candidate():
    registry = TraitRegistry()
    a, b = generate_individuals("pikachu", seed=11, count=2,
                                registry=registry)
    child = inherit_personality(a, b, seed=3, registry=registry,
                                mutation_rate=1.0)
    assert len(child.emergent_traits) == 1
    label = next(iter(child.emergent_traits))
    d = registry.get(label)
    assert d is not None and d.status == "candidate"
    assert d.provenance["source"] == "mutation"


# --- population / selection visibility ------------------------------------
def test_population_report_and_selection_differential():
    registry = TraitRegistry()
    group = generate_individuals("pikachu", seed=11, count=10,
                                 registry=registry)
    for i, ind in enumerate(group):
        if i < 5:
            ind.emergent_traits["vigilant_scanning"] = 0.8
    report = emergent_trait_report(group)
    entry = report["emergent_traits"]["vigilant_scanning"]
    assert entry["frequency"] == 0.5 and entry["mean"] == 0.8
    # Fitness favouring carriers -> positive differential, report only.
    fitness = [1.0 if "vigilant_scanning" in ind.emergent_traits else 0.1
               for ind in group]
    diff = selection_differential(group, fitness)
    assert diff["emergent_traits"]["vigilant_scanning"]["differential"] > 0
    assert set(diff["core_traits"]) == set(TRAITS)


# --- API ------------------------------------------------------------------
def test_traits_api_endpoints():
    resp = client.get("/api/v1/personality/traits")
    assert resp.status_code == 200
    names = [t["name"] for t in resp.json()["traits"]]
    assert set(TRAITS) <= set(names)
    # Accepting an unknown candidate 404s; species route still works.
    assert client.post("/api/v1/personality/traits/accept",
                       json={"name": "no_such_trait_xyz"}).status_code == 404
    assert client.get("/api/v1/personality/pikachu/kernel").status_code == 200
    # Interpret response carries emergent_candidates (empty on fallback).
    resp = client.post("/api/v1/personality/interpret",
                       json={"species": "pikachu",
                             "context": "An unfamiliar organism approaches."})
    assert resp.status_code == 200
    assert "emergent_candidates" in resp.json()
