"""OSIA benchmarks: emotions, personality development, relationships,
social learning / cultural transmission, reproducibility, parity.

Acceptance tests from the OSIA blueprint (§14/§15). Parity gate:
OSIA OFF = Living Forest 11/8/106 bit-identical.
"""
import copy

from fastapi.testclient import TestClient

from app.main import app
from app.social_intelligence import SocialIntelligenceEngine

client = TestClient(app)


def _model(population, seed=7, **kwargs):
    from app.routers.habitats import _HABITATS
    from app.services.organism_store import STORE
    from app.simulation.ecosystem import EcosystemModel
    profiles = {s: STORE.get(s) for s in population}
    return EcosystemModel(profiles, _HABITATS["temperate_forest"],
                          population, seed=seed, **kwargs)


def _cluster(model, x=50.0, y=50.0, spread=2.0):
    for i, agent in enumerate(model.agents):
        agent.x = x + (i % 4) * spread
        agent.y = y + (i // 4) * spread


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


# --- parity -----------------------------------------------------------------
def test_parity_off_bit_identical():
    model = _living_forest()
    model.run(200)
    stats = model.evolution_stats
    assert (stats["pairings"], stats["hatchings"],
            stats["care_feedings"]) == (11, 8, 106)
    assert all(a.social is None for a in model.agents)
    assert "social" not in model.metrics_history[-1]


# --- OSIA-1 emotions ---------------------------------------------------------
def test_emotional_differentiation_same_species():
    """Two identical Pikachu, different experiences -> measurably
    different emotional states."""
    model = _model({"pikachu": 2}, osia=True)
    a, b = model.agents
    # Identical starting personality/emotion.
    b.personality = copy.deepcopy(a.personality)
    model.social_engine.states.pop(b.id)
    model.social_engine.attach(b)
    assert a.social.emotion.dimensions == b.social.emotion.dimensions
    # A: fed, comfortable, social. B: hungry, injured, threatened.
    a.state.hunger = 0.1
    a.current_behavior = "social"
    b.state.hunger = 0.95
    b.state.injury = 0.6
    b.state.stress = 0.9
    for tick in range(1, 31):
        model.social_engine.pre_decision(
            a, model.agents, tick, env_comfort=0.9)
        model.social_engine.pre_decision(
            b, model.agents, tick, threat=True, env_comfort=0.1)
    assert a.social.emotion.valence > b.social.emotion.valence + 0.1
    assert b.social.emotion.get("fear") > a.social.emotion.get("fear")
    assert a.social.emotion.get("contentment") > \
        b.social.emotion.get("contentment")


def test_emotional_persistence_significant_memory():
    model = _model({"pikachu": 1, "bulbasaur": 1}, osia=True)
    _cluster(model)
    pika, bulb = model.agents
    pika.current_behavior = "social"
    for tick in range(1, 16):
        model.social_engine.post_interaction(pika, model.agents, tick)
    assert pika.social.memories
    memory = pika.social.memories[0]
    assert memory.importance >= 0.5
    strength_before = memory.strength
    for _ in range(100):
        memory.decay()
    # Significant memories persist: still recallable after 100 ticks.
    assert memory.strength > 0.5 * strength_before
    assert pika.social.recall_about(bulb.id) > 0


# --- OSIA-2 personality development ------------------------------------------
def test_personality_consistency_and_development():
    """Different profiles -> different tendencies, same environment;
    disposition develops explainably, temperament never rewrites."""
    model = _model({"pikachu": 2, "bulbasaur": 1}, osia=True)
    _cluster(model)
    social_pika, shy_pika, bulb = model.agents
    social_pika.personality.traits["sociability"] = 0.95
    social_pika.personality.traits["empathy"] = 0.95
    shy_pika.personality.traits["sociability"] = 0.05
    shy_pika.personality.traits["independence"] = 0.95
    temperament_before = copy.deepcopy(social_pika.personality.temperament)
    traits_before = dict(social_pika.personality.traits)
    disposition_before = social_pika.personality.disposition[
        "social_openness"]
    for tick in range(1, 41):
        social_pika.current_behavior = "social"
        model.social_engine.post_interaction(
            social_pika, model.agents, tick)
    assert social_pika.personality.disposition["social_openness"] > \
        disposition_before
    assert social_pika.social.development_history
    assert social_pika.personality.temperament == temperament_before
    assert social_pika.personality.traits == traits_before
    # Utility tendency differs under identical conditions.
    f_social = model.social_engine.utility_factor(
        social_pika, "social", model.agents)
    f_shy = model.social_engine.utility_factor(
        shy_pika, "social", model.agents)
    assert f_social > f_shy


# --- OSIA-3 relationships ------------------------------------------------------
def test_relationship_formation_asymmetry_recognition():
    """10 organisms develop distinguishable, directional relationships
    from actual interaction histories."""
    model = _model({"pikachu": 5, "bulbasaur": 5}, osia=True)
    _cluster(model)
    engine = model.social_engine
    # Pikachu_001 befriends bulbasaur; bulbasaur mostly forages
    # (competition back) — asymmetric by construction of experience.
    pika = model.agents[0]
    bulb = next(a for a in model.agents if a.species == "bulbasaur")
    for tick in range(1, 61):
        pika.current_behavior = "social"
        bulb.current_behavior = "seek_food"
        engine.post_interaction(pika, model.agents, tick)
        engine.post_interaction(bulb, model.agents, tick, fed=False)
    forward = engine.peek_relationship(pika.id, bulb.id)
    backward = engine.peek_relationship(bulb.id, pika.id)
    assert forward is not None and backward is not None
    assert forward.interaction_count > 0
    assert forward.affection > backward.affection
    assert forward.affinity() != backward.affinity()
    assert "acquaintance" in forward.types()
    # Recognition: remembered valence is individual-specific.
    assert pika.social.recall_about(bulb.id) != 0
    assert pika.social.recall_about("pikachu_999") == 0
    network = engine.network_view()
    assert len(network["nodes"]) == 10
    assert network["edges"]


def test_groups_form_from_affinity():
    model = _model({"pikachu": 4, "bulbasaur": 2}, osia=True)
    _cluster(model)
    engine = model.social_engine
    for tick in range(1, 81):
        for agent in model.agents:
            agent.current_behavior = "social"
            engine.post_interaction(agent, model.agents, tick)
    engine.consolidate(model.agents, 100)
    assert engine.groups
    members = next(iter(engine.groups.values()))["members"]
    assert len(members) >= 3


# --- OSIA-4 social learning ----------------------------------------------------
def _demonstrator_setup():
    model = _model({"pikachu": 4, "bulbasaur": 2}, osia=True)
    _cluster(model)
    engine = model.social_engine
    demonstrator = model.agents[0]
    # Demonstrator knows seek_food from own experience.
    from app.social_intelligence.models import SkillRecord
    demonstrator.social.experience_skills["seek_food"] = SkillRecord(
        behavior="seek_food", proficiency=0.9, storage="experience",
        mechanism="practice", demonstrator_id=demonstrator.id)
    demonstrator.current_behavior = "seek_food"
    return model, engine, demonstrator


def test_observational_learning_without_knowledge_copying():
    model, engine, demonstrator = _demonstrator_setup()
    observers = [a for a in model.agents[1:] if a.species == "bulbasaur"]
    for tick in range(1, 121):
        for observer in observers:
            engine.post_interaction(observer, model.agents, tick)
    learned = [o for o in observers if "seek_food" in o.social.social_skills]
    assert learned, "behaviour should spread through observation"
    for observer in learned:
        record = observer.social.social_skills["seek_food"]
        # Acquired, not copied: below demonstrator proficiency,
        # provenance recorded, separate social storage.
        assert 0 < record.proficiency < 0.9
        assert record.storage == "social"
        assert record.mechanism in ("observation", "imitation", "teaching")
        assert record.demonstrator_id == demonstrator.id
        # Genome untouched by cultural acquisition.
        assert observer.synth_genome is None


def test_teaching_costs_teacher_and_helps_learner():
    model = _model({"pikachu": 2}, osia=True)
    _cluster(model)
    engine = model.social_engine
    parent, child = model.agents
    child.care_from = (parent.id,)
    child.parents = (parent.id,)
    engine.attach_all(model.agents)
    from app.social_intelligence.models import SkillRecord
    parent.social.experience_skills["seek_food"] = SkillRecord(
        behavior="seek_food", proficiency=0.9, storage="experience",
        mechanism="practice", demonstrator_id=parent.id)
    parent.current_behavior = "seek_food"
    energy_before = parent.state.energy
    for tick in range(1, 81):
        engine.post_interaction(child, model.agents, tick)
    assert engine.stats["teachings"] > 0
    assert parent.state.energy < energy_before
    assert "seek_food" in child.social.social_skills
    rel = engine.peek_relationship(parent.id, child.id)
    assert rel is not None and "parent_offspring" in rel.types()


def test_cultural_transmission_tradition():
    model, engine, demonstrator = _demonstrator_setup()
    for tick in range(1, 201):
        for observer in model.agents[1:]:
            engine.post_interaction(observer, model.agents, tick)
    adopters = [a for a in model.agents[1:]
                if "seek_food" in a.social.social_skills]
    assert len(adopters) >= 3
    assert "seek_food" in engine.traditions
    tradition = engine.traditions["seek_food"]
    assert tradition["storage"] == "tradition"
    assert tradition["prevalence"] > 0


def test_facilitation_separate_from_learning():
    model, engine, demonstrator = _demonstrator_setup()
    observer = model.agents[1]
    engine.post_interaction(observer, model.agents, 1)
    assert observer.social.facilitation.get("seek_food", 0) > 0
    factor = engine.utility_factor(observer, "seek_food", model.agents)
    assert factor > 1.0


# --- persistence + reproducibility ---------------------------------------------
def test_persistence_round_trip_and_legacy():
    from app.simulation.world_persistence import (
        restore_model_dynamics, serialize_model_dynamics)
    model = _model({"pikachu": 3, "bulbasaur": 3}, osia=True)
    _cluster(model)
    for tick in range(1, 31):
        for agent in model.agents:
            agent.current_behavior = "social"
            model.social_engine.post_interaction(agent, model.agents, tick)
    dynamics = serialize_model_dynamics(model, None, world_tick=30)
    assert dynamics["social"] is not None
    restored = _model({"pikachu": 3, "bulbasaur": 3}, osia=True)
    info = restore_model_dynamics(restored, dynamics)
    assert info["social"]["restored"] is True
    assert restored.social_engine.stats["social_events"] == \
        model.social_engine.stats["social_events"]
    assert all(a.social is not None for a in restored.agents)
    # Legacy dynamics (no social key) loads fine; OSIA-off is no-op.
    legacy = _model({"pikachu": 2}, osia=True)
    info = restore_model_dynamics(legacy, {"step_count": 5})
    assert info["social"]["restored"] is False
    off = _model({"pikachu": 2})
    dynamics_off = serialize_model_dynamics(off, None, world_tick=0)
    assert dynamics_off["social"] is None


def test_reproducibility_seeded():
    def run_once():
        model = _model({"pikachu": 3, "bulbasaur": 3, "pidgeotto": 2},
                       seed=11, osia=True)
        _cluster(model)
        model.run(80)
        return (model.social_engine.stats,
                {a.id: round(a.social.emotion.valence, 6)
                 for a in model.agents},
                len(model.social_engine.events))
    assert run_once() == run_once()


def test_sim_integration_osia_run():
    model = _model({"pikachu": 3, "bulbasaur": 3, "pidgeotto": 2},
                   seed=3, osia=True, environments=True, day_night=True)
    out = model.run(60)
    assert "social" in out
    assert out["metrics"]["social"]["stats"]["social_events"] >= 0
    assert all(a.social is not None for a in model.agents if a.alive)
    dto = model.agents[0].to_dict()
    assert "social" in dto and "emotion" in dto["social"]


# --- API -----------------------------------------------------------------------
def test_social_api_honest_when_absent(monkeypatch, tmp_path):
    monkeypatch.setenv("POKEBIO_STATE_DIR", str(tmp_path))
    for path in ("/api/v1/social/network", "/api/v1/social/groups",
                 "/api/v1/social/events",
                 "/api/v1/social/organisms/pikachu_001"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.json()["enabled"] is False


def test_social_api_serves_persisted_state(monkeypatch, tmp_path):
    import json
    model = _model({"pikachu": 2, "bulbasaur": 1}, osia=True)
    _cluster(model)
    for tick in range(1, 21):
        for agent in model.agents:
            agent.current_behavior = "social"
            model.social_engine.post_interaction(agent, model.agents, tick)
    state_dir = tmp_path / "automation"
    state_dir.mkdir(parents=True)
    (state_dir / "world_state.json").write_text(json.dumps(
        {"dynamics": {"social": model.social_engine.serialize()}}))
    monkeypatch.setenv("POKEBIO_STATE_DIR", str(tmp_path))
    network = client.get("/api/v1/social/network").json()
    assert network["enabled"] is True
    assert len(network["nodes"]) == 3
    organism = client.get(
        f"/api/v1/social/organisms/{model.agents[0].id}").json()
    assert organism["enabled"] is True
    assert "emotion" in organism and "relationships" in organism
    assert client.get("/api/v1/social/groups").json()["enabled"] is True
    events = client.get("/api/v1/social/events").json()
    assert events["enabled"] is True and events["events"]
    assert client.get(
        "/api/v1/social/organisms/nope_999").status_code == 404
