"""PPIL 1.2 tests: 151-species scale-up, persistence, emergent-trait
behaviour modulation, canonical-evolution carry, ecosystem wiring.

Stephen's directive (2026-12-11): address all PPIL honest limits and
scale PPIL to the original 151 Gen 1 species.
"""
import json
from collections import Counter

from fastapi.testclient import TestClient

from app.main import app
from app.personality import (BENCHMARK_SPECIES, KERNELS, SPECIES,
                             carry_personality_through_evolution,
                             emergent_response_shifts,
                             emergent_utility_factor, generate_individual,
                             personality_utility_modifier,
                             respond_to_encounter)
from app.personality.engines.dynamics import encounter_scores
from app.personality.memory.store import PersonalityMemory
from app.personality.models.trait_registry import TraitRegistry
from app.personality.models.traits import Encounter
from app.personality.persistence import (attach_persistence,
                                         flush_pending_saves, load_memory,
                                         load_registry, save_memory,
                                         save_registry)
from app.personality.research.evidence import EVIDENCE, evidence_for
from app.personality.research.source_registry import SOURCE_CATEGORIES

client = TestClient(app)
ENCOUNTER = Encounter(kind="unfamiliar_organism", target_id="stranger-1",
                      threat_level=0.2, novelty=0.8)


# --- 1. scale to 151 -----------------------------------------------------
def test_151_species_with_original_10_unchanged():
    assert len(SPECIES) == 151 and len(KERNELS) == 151
    assert SPECIES[0] == "bulbasaur" and SPECIES[-1] == "mew"
    # Hand-curated originals keep their exact 1.0 values.
    assert KERNELS["pikachu"].baseline_traits["sociability"] == 0.62
    assert KERNELS["gyarados"].baseline_traits["aggression"] == 0.95
    assert KERNELS["abra"].confidence == 0.58
    for species in BENCHMARK_SPECIES:
        assert species in KERNELS
    # Generated kernels: honest, lower confidence than hand-curated.
    generated = [k for s, k in KERNELS.items()
                 if s not in BENCHMARK_SPECIES]
    assert len(generated) == 141
    assert all(0.3 <= k.confidence <= 0.6 for k in generated)
    assert all(0.15 <= k.evidence_coverage <= 0.5 for k in generated)
    assert all(k.classification.endswith("not_canon") for k in generated)


def test_evidence_covers_151_with_integrity():
    assert len(EVIDENCE) >= 700
    ids = {r.id for r in EVIDENCE}
    assert len(ids) == len(EVIDENCE)
    for species in SPECIES:
        records = evidence_for(species)
        assert len(records) >= 4, species
        assert set(KERNELS[species].evidence_ids) == {r.id for r in records}
    for record in EVIDENCE:
        assert record.provenance.startswith("https://pokeapi.co/")
        if record.source_type == "inference":
            assert record.confidence <= 0.65


def test_api_species_list_151_and_unknown_404():
    info = client.get("/api/v1/personality").json()
    assert len(info["species"]) == 151
    assert client.get("/api/v1/personality/mewtwo/kernel").status_code == 200
    profile = client.get("/api/v1/personality/charizard").json()
    assert profile["kernel"]["species"] == "charizard"
    assert profile["evidence"]
    gen = client.post("/api/v1/personality/generate",
                      json={"species": "eevee", "seed": 7, "count": 3})
    assert gen.status_code == 200 and len(gen.json()["individuals"]) == 3
    assert client.get("/api/v1/personality/missingno").status_code == 404
    assert client.post("/api/v1/personality/generate",
                       json={"species": "missingno"}).status_code == 404


def test_source_categories_licence_gated_not_ingested():
    for name in ("anime", "manga", "movies_specials", "spinoff_games",
                 "mainline_games", "community_reference"):
        assert SOURCE_CATEGORIES[name]["status"] == \
            "registered_not_ingested"
        assert SOURCE_CATEGORIES[name]["licence_gate"]
    assert SOURCE_CATEGORIES["pokedex"]["status"] == "ingested"
    ingested_types = {r.source_type for r in EVIDENCE}
    assert ingested_types <= {"pokedex", "game_data", "repo_benchmark",
                              "inference"}


# --- 2. persistence -------------------------------------------------------
def test_persistence_round_trip(tmp_path):
    registry = TraitRegistry()
    memory = PersonalityMemory()
    status = attach_persistence(registry, memory, tmp_path)
    assert status["registry_loaded"] is False  # nothing there yet
    registry.register_candidate("defensively_reactive",
                                source="inference", context="pikachu",
                                species="pikachu")
    registry.register_candidate("defensively_reactive",
                                source="experience", species="pikachu")
    memory.record("pikachu-11-0", {"response": "cautious_assess"})
    memory.record_interpretation({"species": "pikachu",
                                  "source": "local_fallback"})
    # Auto-saved on mutation (coalesced since 2026-12-15 step-cost
    # pass: first mutation writes, later ones flush at boundary).
    assert (tmp_path / "trait_registry.json").exists()
    assert (tmp_path / "personality_memory.json").exists()
    flush_pending_saves()
    # Fresh instances restore exactly.
    registry2, memory2 = TraitRegistry(), PersonalityMemory()
    status2 = attach_persistence(registry2, memory2, tmp_path)
    assert status2["registry_loaded"] and status2["memory_loaded"]
    definition = registry2.get("defensively_reactive")
    assert definition.evidence_count == 2
    assert definition.status == "candidate"
    assert definition.locus_link == "BOLD"
    assert memory2.experiences_for("pikachu-11-0") == [
        {"response": "cautious_assess"}]
    assert memory2.interpretations[0]["source"] == "local_fallback"
    # Core traits intact after restore.
    assert registry2.is_accepted("sociability")


def test_persistence_corrupt_file_starts_fresh(tmp_path):
    (tmp_path / "trait_registry.json").write_text("{not json")
    (tmp_path / "personality_memory.json").write_text('["a", "list"]')
    registry, memory = TraitRegistry(), PersonalityMemory()
    status = attach_persistence(registry, memory, tmp_path)  # no crash
    assert status["registry_loaded"] is False
    assert status["memory_loaded"] is False
    assert registry.is_accepted("courage")  # core reseeded
    # Explicit save/load helpers round-trip too.
    registry.register_candidate("novelty_seeking", source="experience")
    save_registry(registry, tmp_path / "r.json")
    save_memory(memory, tmp_path / "m.json")
    assert load_registry(TraitRegistry(), tmp_path / "r.json")
    assert load_memory(PersonalityMemory(), tmp_path / "m.json")
    assert load_registry(TraitRegistry(), tmp_path / "absent.json") is False


# --- 3. emergent traits modulate behaviour --------------------------------
def test_emergent_traits_tilt_encounter_scores_bounded():
    base = generate_individual("pikachu", seed=11, index=0,
                               registry=TraitRegistry())
    assert emergent_response_shifts(base) == {}
    base_scores = encounter_scores(base, ENCOUNTER)
    reactive = base.model_copy(deep=True)
    reactive.emergent_traits = {"defensively_reactive": 0.9}
    scores = encounter_scores(reactive, ENCOUNTER)
    assert scores["defensive_display"] > base_scores["defensive_display"]
    assert scores["cautious_assess"] > base_scores["cautious_assess"]
    assert scores["approach"] < base_scores["approach"]
    # Bounded even with many strong emergent traits.
    loaded = base.model_copy(deep=True)
    loaded.emergent_traits = {"defensively_reactive": 1.0,
                              "territorial": 1.0, "vigilant": 1.0,
                              "guardian_stance": 1.0}
    shifts = emergent_response_shifts(loaded)
    assert all(-0.15 <= v <= 0.15 for v in shifts.values())
    # Unknown SOC-linked label falls back generically.
    social = base.model_copy(deep=True)
    social.emergent_traits = {"affiliative_grooming": 1.0}
    social_scores = encounter_scores(social, ENCOUNTER)
    assert social_scores["approach"] > base_scores["approach"]


def test_emergent_utility_factor_and_physiology_override():
    base = generate_individual("pikachu", seed=11, index=1,
                               registry=TraitRegistry())
    assert emergent_utility_factor(base, "play") == 1.0
    affiliative = base.model_copy(deep=True)
    affiliative.emergent_traits = {"affiliative_openness": 1.0}
    assert emergent_utility_factor(affiliative, "communicate") > 1.0
    breakdown = personality_utility_modifier(affiliative, "communicate")
    assert breakdown["emergent_modifier"] > 1.0
    # Instinct still neutral; physiology cap still hard-overrides.
    assert personality_utility_modifier(
        affiliative, "escape_threat")["modifier"] == 1.0
    capped = personality_utility_modifier(
        affiliative, "play",
        physiology={"energy": 0.05, "injury": 0.0})
    assert capped["modifier"] <= 1.0
    # No emergent traits: modifier identical to core-only computation.
    plain = personality_utility_modifier(base, "communicate")
    assert plain["emergent_modifier"] == 1.0


def test_encounter_response_can_flip_with_emergent_trait():
    # A strongly affiliative individual approaches more readily than
    # its identical core-trait twin without the emergent trait.
    base = generate_individual("eevee", seed=3, index=0,
                               registry=TraitRegistry())
    twin = base.model_copy(deep=True)
    twin.emergent_traits = {"affiliative_openness": 1.0,
                            "novelty_seeking": 1.0}
    base_scores = encounter_scores(base, ENCOUNTER)
    twin_scores = encounter_scores(twin, ENCOUNTER)
    assert twin_scores["enthusiastic_investigate"] > \
        base_scores["enthusiastic_investigate"]
    assert respond_to_encounter(twin, ENCOUNTER)["response"] in (
        "approach", "playful_approach", "enthusiastic_investigate",
        "cautious_assess")


# --- 4. canonical-evolution personality carry ------------------------------
def test_evolution_carry_preserves_identity_and_emergent():
    pika = generate_individual("pikachu", seed=11, index=2,
                               registry=TraitRegistry())
    pika.emergent_traits = {"defensively_reactive": 0.65}
    pika.disposition["defensiveness"] = 0.8
    pika.experience_count = 17
    result = carry_personality_through_evolution(pika, "raichu")
    carried, summary = result["individual"], result["summary"]
    assert carried.individual_id == pika.individual_id
    assert carried.species == "raichu"
    assert carried.emergent_traits == {"defensively_reactive": 0.65}
    assert carried.disposition == pika.disposition
    assert carried.experience_count == 17
    assert summary["identity_preserved"] and summary["kernel_found"]
    # Core traits moved toward the raichu kernel, not reset to it.
    raichu = KERNELS["raichu"].baseline_traits
    for trait, value in carried.traits.items():
        lo = min(pika.traits[trait], raichu[trait])
        hi = max(pika.traits[trait], raichu[trait])
        assert lo - 0.001 <= value <= hi + 0.001
    assert carried.temperament["evolution_history"][0][
        "to_species"] == "raichu"
    # Input not mutated.
    assert pika.species == "pikachu"


def test_evolve_record_hook_carries_personality():
    from app.canonical_evolution import evolution as E
    pika = generate_individual("pikachu", seed=11, index=3,
                               registry=TraitRegistry())
    pika.emergent_traits = {"affiliative_openness": 0.7}
    facts = {"id": "pika-carry-1", "species": "pikachu",
             "dev_stage": "adult", "mature": True, "energy": 0.9,
             "injury": 0.0, "lineage_id": "lin-1",
             "personality": pika.model_dump()}
    event = E.evolve_organism_record(
        facts, {"trigger": "use-item", "item": "thunder-stone"})
    assert event["to_species"] == "raichu"
    carry = event["personality_carry"]
    assert carry["identity_preserved"]
    assert carry["emergent_traits_retained"] == {
        "affiliative_openness": 0.7}
    # Without personality: no carry key, behaviour unchanged.
    facts2 = {k: v for k, v in facts.items() if k != "personality"}
    facts2["id"] = "pika-plain-1"
    event2 = E.evolve_organism_record(
        facts2, {"trigger": "use-item", "item": "thunder-stone"})
    assert "personality_carry" not in event2


# --- 5. ecosystem wiring (opt-in, parity) ----------------------------------
def _living_forest_model(personalities: bool):
    from app.services.organism_store import STORE
    from app.simulation.ecosystem import EcosystemModel
    from app.worldforge.living_forest import LIVING_FOREST_POPULATION
    from app.routers.habitats import _HABITATS
    population = {s: c["count"]
                  for s, c in LIVING_FOREST_POPULATION.items()}
    profiles = {s: STORE.get(s) for s in population}
    return EcosystemModel(profiles, _HABITATS["temperate_forest"],
                          population, seed=42, autopoiesis=True,
                          evolution=True, personalities=personalities)


def test_ecosystem_personalities_off_parity():
    # Living Forest parity gate: personalities OFF (default) must be
    # bit-identical — 11 pairings / 8 hatchings / 106 care feedings.
    model = _living_forest_model(personalities=False)
    assert all(a.personality is None for a in model.agents)
    result = model.run(200)
    stats = result["evolution"]["stats"]
    assert stats["pairings"] == 11
    assert stats["hatchings"] == 8
    assert stats["care_feedings"] == 106


def test_ecosystem_personalities_on_diverges():
    off = _living_forest_model(personalities=False)
    off.run(100)
    off_behaviors = Counter(a.current_behavior for a in off.agents)
    on = _living_forest_model(personalities=True)
    assert all(a.personality is not None for a in on.agents)
    assert all(a.personality.individual_id == a.id for a in on.agents)
    on.run(100)
    on_behaviors = Counter(a.current_behavior for a in on.agents)
    # Same seed/config; personalities tilt behaviour choice, so the
    # behaviour distribution (or evolution stats) must diverge.
    assert on_behaviors != off_behaviors or \
        on.evolution_stats != off.evolution_stats
    # Deterministic: same seed + personalities on reproduces.
    on2 = _living_forest_model(personalities=True)
    on2.run(100)
    assert Counter(a.current_behavior for a in on2.agents) == on_behaviors
    assert on2.evolution_stats == on.evolution_stats
