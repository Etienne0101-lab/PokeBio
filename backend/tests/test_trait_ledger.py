"""PPIL 1.4 governed trait-ledger merge tests.

Ledger replay determinism, merge commutativity/idempotence/
monotonicity, conflict detection + resolution, snapshot pinning,
inference event recording, automation boundary merge (unit-level),
and Living Forest parity OFF.
"""
from __future__ import annotations

import copy

from app.personality.models.trait_ledger import (
    TraitLedger, diff_registry_events, merge_registries,
    registry_content_hash)
from app.personality.models.trait_registry import TraitRegistry


def _registry_with(*registrations) -> TraitRegistry:
    registry = TraitRegistry()
    for name, source, species in registrations:
        registry.register_candidate(name, source=source, species=species)
    return registry


def _emergent(registry: TraitRegistry) -> dict:
    return {d.name: d for d in registry.all_traits()
            if d.kind == "emergent"}


# -- ledger replay -------------------------------------------------------

def test_ledger_replay_determinism_and_version():
    ledger = TraitLedger()
    ledger.append({"type": "candidate_registered",
                   "source": "api_inference", "trait": "defensively_reactive",
                   "payload": {"species": "pikachu",
                               "context": "interpretation rationale"},
                   "provenance": {"source": "inference"}})
    ledger.append({"type": "evidence_added", "source": "world_experience",
                   "trait": "defensively_reactive",
                   "payload": {"delta": 1}})
    ledger.append({"type": "evidence_added", "source": "world_social",
                   "trait": "defensively_reactive",
                   "payload": {"delta": 1}})
    first = ledger.replay()
    second = TraitLedger(events=ledger.events).replay()
    assert registry_content_hash(first) == registry_content_hash(second)
    definition = _emergent(first)["defensively_reactive"]
    assert definition.evidence_count == 3
    assert definition.status == "accepted"  # threshold promotion
    assert definition.locus_link == "BOLD"
    version = ledger.version()
    assert version["seq"] == 3
    assert version["content_hash"] == registry_content_hash(first)
    # Replay at an earlier version pins that snapshot.
    pinned = ledger.replay(upto_seq=1)
    assert _emergent(pinned)["defensively_reactive"].evidence_count == 1
    assert _emergent(pinned)["defensively_reactive"].status == "candidate"


def test_ledger_jsonl_round_trip_corrupt_tolerant(tmp_path):
    path = tmp_path / "trait_ledger.jsonl"
    ledger = TraitLedger(path=path)
    ledger.append({"type": "candidate_registered",
                   "source": "api_manual", "trait": "vigilant_guardian",
                   "payload": {"species": "growlithe"}})
    with open(path, "a", encoding="utf-8") as fh:
        fh.write("{corrupt line\n")
        fh.write('{"type": "not_an_event"}\n')
    ledger.append({"type": "trait_accepted", "source": "api_manual",
                   "trait": "vigilant_guardian",
                   "payload": {"reason": "explicit acceptance"}})
    loaded = TraitLedger.load(path)
    assert loaded.seq == 2  # corrupt lines skipped
    assert registry_content_hash(loaded.replay()) == \
        registry_content_hash(ledger.replay())
    assert _emergent(loaded.replay())["vigilant_guardian"].status \
        == "accepted"


def test_diff_events_replay_reproduces_after():
    before = _registry_with(("defensively_reactive", "inference",
                             "pikachu"))
    after = TraitRegistry.from_dict(before.to_dict())
    after.register_candidate("defensively_reactive", source="experience",
                             species="pikachu")
    after.register_candidate("affiliative_openness", source="social",
                             species="eevee")
    after.accept_trait("affiliative_openness", reason="explicit")
    ledger = TraitLedger()
    ledger.seed_from_registry(before)
    ledger.extend(diff_registry_events(before, after,
                                       source="world_experience"))
    replayed = ledger.replay()
    assert _emergent(replayed)["defensively_reactive"].evidence_count == 2
    assert _emergent(replayed)["affiliative_openness"].status == "accepted"
    assert registry_content_hash(replayed) == \
        registry_content_hash(after)


# -- governed merge properties --------------------------------------------

def _diverged():
    base = _registry_with(("defensively_reactive", "inference", "pikachu"))
    a = TraitRegistry.from_dict(base.to_dict())
    a.register_candidate("defensively_reactive", source="inference",
                         species="pikachu")          # evidence 2
    a.register_candidate("affiliative_openness", source="inference",
                         species="eevee")             # new on API side
    b = TraitRegistry.from_dict(base.to_dict())
    b.register_candidate("defensively_reactive", source="experience",
                         species="pikachu")          # evidence 2
    b.register_candidate("defensively_reactive", source="experience",
                         species="pikachu")          # evidence 3 -> accepted
    b.register_candidate("novelty_seeking", source="experience",
                         species="abra")              # new on world side
    return base, a, b


def test_merge_three_way_evidence_no_double_count():
    base, a, b = _diverged()
    merged, conflicts = merge_registries(base, a, b)
    emergent = _emergent(merged)
    # base 1 + API delta 1 + world delta 2 = 4 (shared base counted once)
    assert emergent["defensively_reactive"].evidence_count == 4
    assert emergent["defensively_reactive"].status == "accepted"
    assert "affiliative_openness" in emergent
    assert "novelty_seeking" in emergent
    assert conflicts == []


def test_merge_commutativity_and_idempotence():
    base, a, b = _diverged()
    merged_ab, _ = merge_registries(base, a, b)
    merged_ba, _ = merge_registries(base, b, a)
    assert registry_content_hash(merged_ab) == \
        registry_content_hash(merged_ba)
    same, conflicts = merge_registries(a, a, a)
    assert registry_content_hash(same) == registry_content_hash(a)
    assert conflicts == []
    unchanged_side, _ = merge_registries(base, a, base)
    assert registry_content_hash(unchanged_side) == \
        registry_content_hash(a)


def test_merge_monotonicity_accepted_never_demotes():
    base, a, b = _diverged()
    b.accept_trait("novelty_seeking", reason="world explicit")
    merged, _ = merge_registries(base, a, b)
    assert _emergent(merged)["novelty_seeking"].status == "accepted"
    # Merging the accepted result back against a stale candidate side
    # still cannot demote it.
    stale = TraitRegistry.from_dict(base.to_dict())
    stale.register_candidate("novelty_seeking", source="inference",
                             species="abra")
    remerged, _ = merge_registries(base, merged, stale)
    assert _emergent(remerged)["novelty_seeking"].status == "accepted"
    assert _emergent(remerged)["novelty_seeking"].evidence_count >= 2


def test_merge_conflict_recorded_not_auto_resolved():
    base = _registry_with(("guardian_bond", "inference", "growlithe"))
    # guardian_bond infers BOLD (guard) at registration; diverge sides.
    a = TraitRegistry.from_dict(base.to_dict())
    b = TraitRegistry.from_dict(base.to_dict())
    _emergent(a)["guardian_bond"].locus_link = "SOC"
    _emergent(b)["guardian_bond"].locus_link = None
    ledger = TraitLedger()
    ledger.seed_from_registry(base)
    merged, conflicts = ledger.apply_governed_merge(base, a, b)
    assert len(conflicts) == 1
    assert conflicts[0]["field"] == "locus_link"
    # Base wins pending explicit resolution; conflict is pending.
    assert _emergent(merged)["guardian_bond"].locus_link == "BOLD"
    assert len(ledger.pending_conflicts()) == 1
    assert registry_content_hash(ledger.replay()) == \
        registry_content_hash(merged)
    ledger.resolve_conflict("guardian_bond", "locus_link", "SOC",
                            reason="governance review")
    assert ledger.pending_conflicts() == []
    assert _emergent(ledger.replay())["guardian_bond"].locus_link == "SOC"


# -- snapshot pinning -------------------------------------------------------

def test_snapshot_pinning_mid_run_merge_does_not_affect_model():
    from app.routers.habitats import _HABITATS
    from app.services.organism_store import STORE
    from app.simulation.ecosystem import EcosystemModel
    from app.worldforge.living_forest import LIVING_FOREST_POPULATION

    ledger = TraitLedger()
    ledger.append({"type": "candidate_registered",
                   "source": "api_inference", "trait": "vigilant_guardian",
                   "payload": {"species": "pikachu"}})
    pinned = ledger.replay()
    pinned_hash = registry_content_hash(pinned)
    population = {s: int(c["count"])
                  for s, c in LIVING_FOREST_POPULATION.items()}
    profiles = {s: STORE.get(s) for s in population}
    model = EcosystemModel(profiles, _HABITATS["temperate_forest"],
                           population, seed=42, personalities=True,
                           trait_registry=pinned)
    # Mid-run: API side proposes + accepts a trait and merges.
    api_side = ledger.replay()
    api_side.register_candidate("affiliative_openness",
                                source="inference", species="eevee")
    api_side.accept_trait("affiliative_openness", reason="explicit")
    ledger.apply_governed_merge(pinned, api_side, ledger.replay(),
                                context="mid-run merge attempt")
    # The running model's pinned snapshot is untouched.
    assert registry_content_hash(model.trait_registry) == pinned_hash
    assert "affiliative_openness" not in _emergent(model.trait_registry)
    # The canonical ledger, meanwhile, has advanced.
    assert "affiliative_openness" in _emergent(ledger.replay())


def test_parity_off_bit_identical():
    from app.routers.habitats import _HABITATS
    from app.services.organism_store import STORE
    from app.simulation.ecosystem import EcosystemModel
    from app.worldforge.living_forest import LIVING_FOREST_POPULATION

    population = {s: int(c["count"])
                  for s, c in LIVING_FOREST_POPULATION.items()}
    profiles = {s: STORE.get(s) for s in population}
    model = EcosystemModel(profiles, _HABITATS["temperate_forest"],
                           population, seed=42, autopoiesis=True,
                           evolution=True)
    result = model.run(200)
    stats = result["evolution"]["stats"]
    assert stats["pairings"] == 11
    assert stats["hatchings"] == 8
    assert stats["care_feedings"] == 106
    assert model.trait_registry is None


# -- inference event recording ----------------------------------------------

def test_inference_events_recorded_when_ledger_enabled(tmp_path,
                                                        monkeypatch):
    from app.personality import persistence
    from app.personality.inference import router as inference_router
    from app.personality.models.trait_registry import REGISTRY

    monkeypatch.setenv("PPIL_DATA_DIR", str(tmp_path))
    status = persistence.init_from_env()
    assert status is not None and status["ledger"]["version"]["seq"] >= 0
    try:
        result = inference_router.interpret(
            "pikachu", "An unfamiliar organism approaches the berry patch.")
        # No providers configured in tests: labelled local fallback,
        # still recorded as a generative-input audit event.
        assert result["source"] == "local_fallback"
        ledger = persistence.get_ledger()
        assert ledger is not None
        inference_events = [e for e in ledger.events
                            if e["type"] == "inference_recorded"]
        assert len(inference_events) == 1
        payload = inference_events[0]["payload"]
        assert payload["outcome"] == "local_fallback"
        assert payload["prompt_hash"]
        assert payload["species"] == "pikachu"
        # Ledger file persisted under PPIL_DATA_DIR.
        assert (tmp_path / "trait_ledger.jsonl").exists()
    finally:
        persistence.LEDGER = None
        persistence._LEDGER_FILE_SIZE = None
        REGISTRY.load_dict(TraitRegistry().to_dict())
        REGISTRY.on_change = None


# -- automation boundary merge (unit-level) ---------------------------------

def test_automation_boundary_merge_unit():
    """Simulate the modal boundary protocol without Modal: pin at
    start, world + API diverge during the run, merge at end."""
    ledger = TraitLedger()
    ledger.append({"type": "candidate_registered",
                   "source": "api_inference",
                   "trait": "defensively_reactive",
                   "payload": {"species": "pikachu"}})
    snapshot = ledger.replay()               # pinned at run start
    world = TraitRegistry.from_dict(snapshot.to_dict())
    # During the run: world crystallizes evidence; API proposes a trait.
    world.register_candidate("defensively_reactive",
                             source="experience", species="pikachu")
    world.register_candidate("defensively_reactive",
                             source="experience", species="pikachu")
    ledger.append({"type": "candidate_registered",
                   "source": "api_inference",
                   "trait": "affiliative_openness",
                   "payload": {"species": "eevee"}})
    # End of run: append world diff, merge API side vs world side.
    seq_before_diff = ledger.seq
    ledger.extend(diff_registry_events(snapshot, world,
                                       source="world_experience"))
    api_side = ledger.replay(upto_seq=seq_before_diff)
    merged, conflicts = merge_registries(snapshot, api_side, world)
    assert conflicts == []
    emergent = _emergent(merged)
    assert emergent["defensively_reactive"].evidence_count == 3
    assert emergent["defensively_reactive"].status == "accepted"
    assert "affiliative_openness" in emergent
    # Replay already lands on merged (diff + inference events), so no
    # merge_applied snapshot is required in the no-conflict case.
    assert registry_content_hash(ledger.replay()) == \
        registry_content_hash(merged)
    # Next boundary: base advances to merged; re-merge is idempotent.
    again, conflicts = merge_registries(merged, ledger.replay(), merged)
    assert conflicts == []
    assert registry_content_hash(again) == registry_content_hash(merged)
