"""PPIL 1.0 tests: kernels/evidence, seeded generation, dynamics,
encounter differentiation (Stephen's demo), experience learning,
utility-modifier neutrality/effect, provider fallback labelling, API.
"""
import os

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.personality import (KERNELS, SPECIES, adjusted_utility, decay_mood,
                             generate_individual, generate_individuals,
                             personality_utility_modifier, respond_to_encounter)
from app.personality.engines.experience_learning import record_experience
from app.personality.inference.provider_interface import PROVIDERS
from app.personality.inference.router import interpret, validate_interpretation
from app.personality.models.traits import (EMOTIONS, TRAITS, Encounter,
                                           EmotionalState)
from app.personality.research.evidence import EVIDENCE, evidence_for

client = TestClient(app)
ENCOUNTER = Encounter(kind="unfamiliar_organism", target_id="stranger-1",
                      threat_level=0.2, novelty=0.8)


# --- kernels + evidence -------------------------------------------------
def test_all_gen1_kernels_complete_and_valid():
    # PPIL 1.2 scale-up: 10 hand-curated + 141 generated = 151.
    assert set(KERNELS) == set(SPECIES) and len(SPECIES) == 151
    for kernel in KERNELS.values():
        assert set(kernel.baseline_traits) == set(TRAITS)
        assert all(0.0 <= v <= 1.0 for v in kernel.baseline_traits.values())
        assert 0.0 < kernel.confidence <= 1.0
        assert kernel.classification.endswith("not_canon")
        assert kernel.evidence_ids  # every kernel traces to evidence


def test_evidence_registry_integrity():
    assert len(EVIDENCE) >= 40
    ids = {r.id for r in EVIDENCE}
    assert len(ids) == len(EVIDENCE)
    for species in SPECIES:
        records = evidence_for(species)
        assert len(records) >= 4
        assert set(KERNELS[species].evidence_ids) == {r.id for r in records}
    for record in EVIDENCE:
        assert record.source and record.provenance
        assert record.license_status.startswith("reference_only")
        if record.source_type == "inference":
            assert record.confidence <= 0.65  # inferences stay flagged/low


def test_conflicting_portrayals_preserved_not_averaged():
    pikachu = evidence_for("pikachu")
    traits = [r.trait for r in pikachu]
    # Social gathering AND defensive discharge both present.
    assert "sociability" in traits and "aggression" in traits
    assert KERNELS["gyarados"].baseline_traits["aggression"] > 0.9
    assert KERNELS["abra"].baseline_traits["courage"] < 0.4


# --- generation -----------------------------------------------------------
def test_seeded_generation_reproducible_and_distinct():
    a = generate_individuals("pikachu", seed=11, count=5)
    b = generate_individuals("pikachu", seed=11, count=5)
    assert [i.traits for i in a] == [i.traits for i in b]
    assert [i.disposition for i in a] == [i.disposition for i in b]
    trait_tuples = {tuple(i.traits[t] for t in TRAITS) for i in a}
    assert len(trait_tuples) == 5  # five distinct individuals
    c = generate_individuals("pikachu", seed=12, count=5)
    assert [i.traits for i in a] != [i.traits for i in c]


def test_generation_species_distributions_differ():
    gyarados = generate_individuals("gyarados", seed=3, count=20)
    caterpie = generate_individuals("caterpie", seed=3, count=20)
    mean = lambda inds, t: sum(i.traits[t] for i in inds) / len(inds)  # noqa: E731
    assert mean(gyarados, "aggression") > mean(caterpie, "aggression") + 0.4
    assert mean(caterpie, "courage") < mean(gyarados, "courage")
    # Species independence: novel species get a derived kernel.
    assert generate_individual("missingno", seed=1).species == "missingno"


# --- dynamics -------------------------------------------------------------
def test_mood_decay_toward_baseline_faster_with_recovery():
    mood = EmotionalState(intensities={"fear": 0.9, "contentment": 0.9})
    slow = decay_mood(mood, recovery=0.1, steps=3)
    fast = decay_mood(mood, recovery=0.95, steps=3)
    assert 0.0 < fast.get("fear") < slow.get("fear") < 0.9
    assert fast.get("contentment") < slow.get("contentment")
    assert set(slow.intensities) == set(EMOTIONS)


def test_demo_five_pikachu_five_responses():
    """Stephen's acceptance demo: identical encounter, personality-driven
    differentiation, experience updates disposition, seed reproduces."""
    individuals = generate_individuals("pikachu", seed=11, count=5)
    responses = []
    for ind in individuals:
        result = respond_to_encounter(ind, ENCOUNTER)
        responses.append(result["response"])
        learned = record_experience(result["individual"], ENCOUNTER,
                                    result["response"], outcome_valence=0.8)
        assert learned["traits_unchanged"] is True
        assert (learned["disposition_after"]["approach_tendency"]
                > learned["disposition_before"]["approach_tendency"])
    assert len(set(responses)) == 5, responses
    regenerated = generate_individuals("pikachu", seed=11, count=5)
    assert [i.traits for i in individuals] == [i.traits for i in regenerated]


def test_species_level_response_leanings():
    abra = [respond_to_encounter(i, ENCOUNTER)["response"]
            for i in generate_individuals("abra", seed=5, count=20)]
    gyarados = [respond_to_encounter(i, ENCOUNTER)["response"]
                for i in generate_individuals("gyarados", seed=5, count=20)]
    assert abra.count("retreat") + abra.count("observe_from_distance") >= 15
    assert gyarados.count("defensive_display") >= 15


def test_experience_learning_negative_and_attachment():
    ind = generate_individual("pikachu", seed=11, index=1)
    result = respond_to_encounter(ind, ENCOUNTER)
    learned = record_experience(result["individual"], ENCOUNTER,
                                result["response"], outcome_valence=-0.9)
    updated = learned["individual"]
    assert updated.disposition["approach_tendency"] < ind.disposition["approach_tendency"]
    assert updated.inhibition["unfamiliar_organisms"] > ind.inhibition["unfamiliar_organisms"]
    assert updated.traits == ind.traits
    rel = updated.attachments["stranger-1"]
    assert rel.encounters == 1 and rel.familiarity > 0 and rel.trust < 0.5


# --- utility modifier -------------------------------------------------------
def test_utility_modifier_neutral_without_personality():
    breakdown = personality_utility_modifier(None, "play")
    assert breakdown["modifier"] == 1.0
    assert adjusted_utility(0.5, None, "play")["adjusted_utility"] == 0.5


def test_utility_modifier_effect_instinct_and_physiology_cap():
    playful = generate_individuals("pikachu", seed=11, count=5)[4]
    assert playful.traits["playfulness"] > 0.7
    breakdown = personality_utility_modifier(playful, "play")
    assert breakdown["modifier"] > 1.0
    assert breakdown["personality_affinity"] > 1.0
    # Instincts bypass personality entirely.
    assert personality_utility_modifier(playful, "escape_threat")["modifier"] == 1.0
    # Exhaustion caps exertion: personality never overrides physiology.
    capped = personality_utility_modifier(
        playful, "play", physiology={"energy": 0.05, "injury": 0.0})
    assert capped["modifier"] <= 1.0 and "physiological" in capped["note"]


# --- inference --------------------------------------------------------------
def test_no_provider_keys_means_labelled_local_fallback(monkeypatch):
    for var in ("CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN",
                "GROQ_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    assert not any(p.configured() for p in PROVIDERS)
    result = interpret("pikachu", "meets an unfamiliar organism")
    assert result["source"] == "local_fallback"
    assert result["provider"] is None
    assert "LOCAL FALLBACK" in result["label"]
    assert result["suggested_response"] in (
        "retreat", "observe_from_distance", "cautious_assess",
        "playful_approach", "approach", "enthusiastic_investigate",
        "defensive_display")


def test_provider_defaults_and_validator():
    defaults = {p.name: p.default_model for p in PROVIDERS}
    assert defaults["cloudflare"].startswith("@cf/")
    assert defaults["groq"] and defaults["openrouter"].endswith(":free")
    good = validate_interpretation(
        '{"interpretation": "x", "suggested_response": "approach",'
        ' "confidence": 0.7, "rationale_traits": ["curiosity"]}')
    assert good["suggested_response"] == "approach"
    for bad in ("not json", '{"interpretation": "x"}',
                '{"interpretation": "x", "suggested_response": "dance",'
                ' "confidence": 0.5, "rationale_traits": []}',
                '{"interpretation": "x", "suggested_response": "approach",'
                ' "confidence": 2, "rationale_traits": []}'):
        with pytest.raises(ValueError):
            validate_interpretation(bad)


# --- API --------------------------------------------------------------------
def test_api_smoke():
    info = client.get("/api/v1/personality")
    assert info.status_code == 200
    assert set(info.json()["species"]) == set(SPECIES)

    profile = client.get("/api/v1/personality/pikachu")
    assert profile.status_code == 200
    assert profile.json()["evidence"]
    assert profile.json()["kernel"]["species"] == "pikachu"

    kernel = client.get("/api/v1/personality/gyarados/kernel")
    assert kernel.status_code == 200
    assert kernel.json()["baseline_traits"]["aggression"] > 0.9
    assert client.get("/api/v1/personality/mewtwo").status_code == 200  # 1.2 scale-up
    assert client.get("/api/v1/personality/missingno").status_code == 404

    gen = client.post("/api/v1/personality/generate",
                      json={"species": "pikachu", "seed": 11, "count": 5})
    assert gen.status_code == 200 and len(gen.json()["individuals"]) == 5

    enc = client.post("/api/v1/personality/encounter", json={
        "species": "pikachu", "seed": 11, "index": 2,
        "encounter": {"kind": "unfamiliar_organism", "target_id": "s1",
                      "threat_level": 0.2, "novelty": 0.8},
        "outcome_valence": 0.8})
    assert enc.status_code == 200
    assert enc.json()["response"] == "enthusiastic_investigate"
    assert enc.json()["experience"]["traits_unchanged"] is True

    for var in ("CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN",
                "GROQ_API_KEY", "OPENROUTER_API_KEY"):
        os.environ.pop(var, None)
    interp = client.post("/api/v1/personality/interpret", json={
        "species": "abra", "context": "a loud unfamiliar organism approaches"})
    assert interp.status_code == 200
    assert interp.json()["source"] in ("local_fallback", "hosted_inference")
    if interp.json()["source"] == "local_fallback":
        assert "LOCAL FALLBACK" in interp.json()["label"]
