"""PUCP: semantic protocol, repertoires, receiver-side interpretation,
emergent convention learning, observer acquisition, API, parity.

Stephen's directive (2026-12-13, OSIA blueprint §8-11): shared
semantic protocol, species-specific signals, misunderstanding
possible, conventions learned through interaction, confidence
exposed, translation = explanatory interpretation. Parity gate:
communication OFF = Living Forest 11/8/106 bit-identical.
"""
from fastapi.testclient import TestClient

from app.communication import (
    CommunicationEngine, SemanticIntent, all_repertoires,
    repertoire_for, vocabulary,
)
from app.communication.engine import event_to_json, render_event
from app.main import app

client = TestClient(app)
FOOD = SemanticIntent("resource_discovery", "share", "food", 0.35)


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


def test_vocabulary_categories_and_validation():
    vocab = vocabulary()
    assert set(vocab["categories"]) == {
        "identity", "social", "emotion", "intention", "environmental",
        "spatial", "temporal", "coordination", "reproductive",
        "conflict"}
    assert vocab["concept_count"] >= 40
    assert FOOD.meaning == "resource_discovery:food"
    try:
        SemanticIntent("not_a_concept")
        raise AssertionError("should reject unknown concept")
    except ValueError:
        pass


def test_repertoire_coverage_151_and_curated():
    repertoires = all_repertoires()
    assert len(repertoires) == 151
    for rep in repertoires:
        assert rep["modalities"]
        assert rep["label"] == "simulation_mechanism_not_canon"
        assert 0.0 < rep["confidence"] <= 1.0
    assert "electrical" in repertoire_for("pikachu")["modalities"]
    assert "wing_display" in repertoire_for("pidgeotto")["modalities"]
    assert "aquatic_movement" in repertoire_for("squirtle")["modalities"]
    assert "acoustic" in repertoire_for("gyarados")["modalities"]
    assert repertoire_for("missingno")["species_id"] is None


def test_production_is_species_specific():
    engine = CommunicationEngine()
    pika = engine.produce("p1", "pikachu", FOOD, tick=1)
    gyar = engine.produce("g1", "gyarados", FOOD, tick=1)
    assert pika["signal_id"] != gyar["signal_id"]
    assert pika["modalities"] != gyar["modalities"]


def test_convention_learning_acceptance_pikachu_bulbasaur():
    """Acceptance: shared food-signal convention learned through
    repeated interaction — not pre-programmed understanding."""
    engine = CommunicationEngine()
    events = [engine.communicate(
        "pikachu_001", "pikachu", "bulbasaur_004", "bulbasaur", FOOD,
        tick=t, context={"visible_target": "food",
                         "familiarity": 0.2 + 0.1 * t},
        population="living_forest") for t in range(6)]
    assert events[0]["understood"] is False  # unfamiliar at first
    assert events[-1]["understood"] is True
    assert events[-1]["confidence"] > events[0]["confidence"]
    conventions = engine.convention_list("living_forest")
    assert conventions and conventions[0]["established"] is True
    assert conventions[0]["meaning"] == "resource_discovery:food"
    assert set(conventions[0]["participants"]) == {
        "pikachu_001", "bulbasaur_004"}


def test_observer_acquires_interpretation():
    engine = CommunicationEngine()
    for t in range(5):
        engine.communicate(
            "pikachu_001", "pikachu", "bulbasaur_004", "bulbasaur",
            FOOD, tick=t, context={"visible_target": "food"},
            observers=[("pidgeotto_002", "pidgeotto")],
            population="living_forest")
    signal = engine.produce("pikachu_001", "pikachu", FOOD, tick=9)
    interpretation = engine.interpret(signal, "pidgeotto_002",
                                      "pidgeotto", {})
    assert interpretation["recognized"] is True
    assert interpretation["meaning"] == "resource_discovery:food"
    # A naive third party still does not understand.
    naive = engine.interpret(signal, "squirtle_999", "squirtle", {})
    assert naive["recognized"] is False


def test_misunderstanding_and_unperceived():
    engine = CommunicationEngine()
    greeting = SemanticIntent("greeting", "affiliation")
    event = engine.communicate(
        "pikachu_001", "pikachu", "bulbasaur_004", "bulbasaur",
        greeting, tick=1, context={"fear": 0.9})
    assert event["misunderstood"] is True
    assert event["receiver_interpretation"]["meaning"] == "warning:danger"
    # Electrical-only signal to a receiver without electroreception.
    signal = {"signal_id": "x", "modalities": ["electrical"],
              "variant": 0, "parameters": {}}
    blind = engine.interpret(signal, "bulbasaur_004", "bulbasaur", {})
    assert blind["basis"] == "not_perceived"
    assert blind["confidence"] == 0.0


def test_reproducibility_and_persistence_roundtrip():
    def run():
        engine = CommunicationEngine()
        return [event_to_json(engine.communicate(
            "pikachu_001", "pikachu", "bulbasaur_004", "bulbasaur",
            FOOD, tick=t, context={"visible_target": "food"}))
            for t in range(4)]
    assert run() == run()
    engine = CommunicationEngine()
    for t in range(4):
        engine.communicate("pikachu_001", "pikachu", "bulbasaur_004",
                           "bulbasaur", FOOD, tick=t,
                           context={"visible_target": "food"})
    restored = CommunicationEngine()
    assert restored.restore(engine.serialize())["restored"] is True
    assert restored.convention_list() == engine.convention_list()
    assert restored.restore({"bogus": True})["restored"] in (True, False)
    assert CommunicationEngine().restore(None)["restored"] is False


def test_rendering_modes_and_disclaimer():
    engine = CommunicationEngine()
    event = engine.communicate(
        "pikachu_001", "pikachu", "bulbasaur_004", "bulbasaur", FOOD,
        tick=1, context={"visible_target": "food"})
    for mode in ("observer", "semantic", "natural"):
        rendering = render_event(event, mode)
        assert rendering["mode"] == mode
        assert "not a claim" in rendering["disclaimer"]
    assert "food" in render_event(event, "natural")["translation"]


def test_api_endpoints():
    rep = client.get("/api/v1/communication/repertoire/pikachu")
    assert rep.status_code == 200
    assert "electrical" in rep.json()["modalities"]
    assert client.get(
        "/api/v1/communication/repertoire/missingno").status_code == 404
    posted = client.post("/api/v1/communication/interpret", json={
        "mode": "natural", "record": True, "tick": 7,
        "sender_id": "pikachu_001", "receiver_id": "bulbasaur_004",
        "context": {"visible_target": "food"}})
    assert posted.status_code == 200
    body = posted.json()
    assert body["event"]["semantic_intent"]["primary"] == \
        "resource_discovery"
    assert "disclaimer" in body["rendering"]
    events = client.get("/api/v1/communication/events",
                        params={"organism": "pikachu_001"})
    assert events.status_code == 200 and events.json()["events"]
    conventions = client.get("/api/v1/communication/conventions")
    assert conventions.status_code == 200
    assert conventions.json()["count"] >= 1
    assert client.post("/api/v1/communication/interpret",
                       json={"mode": "bogus"}).status_code == 422


def test_parity_off_and_communication_on_bounded():
    model = _living_forest()
    stats = model.run(200)["evolution"]["stats"]
    assert (stats["pairings"], stats["hatchings"],
            stats["care_feedings"]) == (11, 8, 106)
    assert model.communication_engine is None

    on = _living_forest(communication=True)
    on.run(100)
    engine = on.communication_engine
    assert engine is not None
    # Bounded: at most 5 events per 10 ticks over 100 ticks.
    assert 0 < engine.stats["events"] <= 50
    assert engine.recent_events(limit=5)
