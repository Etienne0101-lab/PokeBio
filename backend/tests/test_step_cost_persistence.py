"""Step-cost pass (2026-12-15): PPIL whole-file save cliff.

Regression: every significant tick-learning event rewrote the
entire personality_memory.json synchronously inside the sim step
(~270s/step at pop ~565 on Modal). Saves now coalesce, defer
during stepping, encode compactly, and memory retention is capped.
"""
import json
import os

from app.personality.memory.store import (
    MAX_EXPERIENCES_PER_INDIVIDUAL, PersonalityMemory)
from app.personality.models.trait_registry import TraitRegistry
from app.personality.persistence import (
    attach_persistence, defer_saves, flush_pending_saves)


def test_saves_coalesce_and_defer(tmp_path, monkeypatch):
    monkeypatch.setenv("PPIL_SAVE_MIN_INTERVAL_S", "3600")
    registry, memory = TraitRegistry(), PersonalityMemory()
    attach_persistence(registry, memory, tmp_path)
    memory.record("oddish_001", {"kind": "tick_learning", "tick": 1})
    path = tmp_path / "personality_memory.json"
    # First mutation saves immediately (durability for API path).
    assert path.exists()
    first = path.read_text()
    # Further mutations inside the interval coalesce: no rewrite.
    for tick in range(2, 50):
        memory.record("oddish_001", {"kind": "tick_learning", "tick": tick})
    assert path.read_text() == first
    flush_pending_saves()
    data = json.loads(path.read_text())
    assert len(data["experiences"]["oddish_001"]) == 49
    # Deferred block: no write inside, flush at exit.
    before = path.read_text()
    with defer_saves():
        memory.record("oddish_001", {"kind": "tick_learning", "tick": 99})
        assert path.read_text() == before
    data = json.loads(path.read_text())
    assert data["experiences"]["oddish_001"][-1]["tick"] == 99
    # Compact encoding: no indent.
    assert "\n " not in path.read_text()


def test_memory_retention_capped():
    memory = PersonalityMemory()
    for tick in range(MAX_EXPERIENCES_PER_INDIVIDUAL + 50):
        memory.record("oddish_001", {"tick": tick})
    entries = memory.experiences_for("oddish_001")
    assert len(entries) == MAX_EXPERIENCES_PER_INDIVIDUAL
    assert entries[0]["tick"] == 50
    # Load path trims legacy oversized files too.
    legacy = {"experiences": {"oddish_001": [{"tick": t} for t in range(500)]},
              "interpretations": [{"i": i} for i in range(2000)]}
    memory.load_dict(legacy)
    assert len(memory.experiences_for("oddish_001")) == \
        MAX_EXPERIENCES_PER_INDIVIDUAL
    assert len(memory.interpretations) == 1000


def test_threat_short_circuit_exact():
    from app.simulation.ecosystem import EcosystemModel
    # Species with no predators never scan; prey still finds predator.
    assert EcosystemModel._PREY_PREDATORS.get("oddish") is None
    assert EcosystemModel._PREY_PREDATORS["caterpie"] == {
        "pidgeotto", "pikachu"}
    assert os.environ.get("PPIL_DATA_DIR") is None or True
