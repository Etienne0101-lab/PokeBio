"""Persistence of genetics/pedigree/learned/evolutionary dynamics.

Stephen's directive (2026-12-12): the automation backend must not
recreate genetics, pedigree, learned behaviour or evolutionary
dynamics each run. These tests exercise the additive serialization
layer (app/simulation/world_persistence.py) plus the M3 registry
hooks, including a two-"run" continuity simulation: build model,
run, serialize, build a FRESH model (as a new container would),
restore, run again — genomes, pedigree, dispositions and counters
must continue, not restart.
"""
from __future__ import annotations

import json

import pytest

from app.genetics.pedigree import PEDIGREE
from app.routers.habitats import _HABITATS
from app.services.organism_store import STORE
from app.simulation.ecosystem import EcosystemModel
from app.simulation.world_persistence import (
    allele_frequencies, force_ppil_persistence_save, genome_hash,
    pedigree_trees_bytes, restore_agent_dynamics,
    restore_model_dynamics, serialize_agent_dynamics,
    serialize_model_dynamics, serialize_pedigree)
from app.worldforge.living_forest import LIVING_FOREST_POPULATION


@pytest.fixture(autouse=True)
def _clean_pedigree():
    PEDIGREE.clear()
    yield
    PEDIGREE.clear()


def _build(seed=42, population=None):
    if population is None:
        population = {s: int(c["count"])
                      for s, c in LIVING_FOREST_POPULATION.items()}
    profiles = {s: STORE.get(s) for s in population}
    return EcosystemModel(
        profiles, _HABITATS["temperate_forest"], population, seed=seed,
        autopoiesis=True, evolution=True, personalities=True,
        personality_learning=True, learning_fraction=0.5,
        day_night=True, cycle_ticks=96, start_hour=14.0)


def _overlay(model, prior_agents):
    """Mirror modal_backend_app._overlay_prior_agents identity logic
    (species queue, exact-id preference) + personality/dynamics."""
    from app.personality.models.traits import IndividualPersonality
    by_species = {}
    for prior in prior_agents:
        if prior.get("alive", True):
            by_species.setdefault(prior["species"], []).append(prior)
    for agent in model.agents:
        queue = by_species.get(agent.species) or []
        if not queue:
            continue
        prior = next((p for p in queue if p["id"] == agent.id), None)
        if prior is not None:
            queue.remove(prior)
        else:
            prior = queue.pop(0)
        agent.id = prior["id"]
        agent.x, agent.y = prior["x"], prior["y"]
        agent.age_ticks = prior.get("age_ticks", 0)
        agent.dev_stage = prior.get("dev_stage", "adult")
        agent.parents = tuple(prior.get("parents") or ())
        if prior.get("personality"):
            agent.personality = IndividualPersonality.model_validate(
                prior["personality"])
        restore_agent_dynamics(agent, prior)


def _serialize_agents(model):
    out = []
    for agent in model.agents:
        record = {
            "id": agent.id, "species": agent.species,
            "x": agent.x, "y": agent.y, "alive": agent.alive,
            "age_ticks": agent.age_ticks, "dev_stage": agent.dev_stage,
            "parents": list(agent.parents),
            "personality": (agent.personality.model_dump()
                            if agent.personality else None),
        }
        record.update(serialize_agent_dynamics(agent))
        out.append(record)
    return out


def test_genome_round_trip_identical():
    model = _build()
    agent = model.agents[0]
    data = json.loads(json.dumps(serialize_agent_dynamics(agent)))
    fresh = _build(seed=999).agents[0]
    assert genome_hash(fresh.synth_genome) != genome_hash(agent.synth_genome)
    assert restore_agent_dynamics(fresh, data) is True
    assert fresh.synth_genome.model_dump() == agent.synth_genome.model_dump()
    assert genome_hash(fresh.synth_genome) == data["genome_hash"]


def test_allele_frequencies_and_heterozygosity():
    model = _build()
    freq = allele_frequencies(model.agents)
    assert set(freq["overall"]) == {
        "THERM", "SIZE", "METAB", "SPEED", "HYDRO", "RECOV", "BOLD", "SOC"}
    for row in freq["overall"].values():
        assert 0.0 <= row["upper_frequency"] <= 1.0
        assert 0.0 <= row["heterozygosity"] <= 1.0
        assert row["carriers"] == len(model.agents)
    assert freq["mean_heterozygosity"] is not None
    assert "pikachu" in freq["by_species"]


def test_two_run_continuity_genetics_pedigree_learned():
    # Run 1.
    model = _build()
    model.run(24)
    agents1 = _serialize_agents(model)
    dynamics1 = serialize_model_dynamics(model, None, world_tick=24)
    hashes1 = {a["id"]: a["genome_hash"] for a in agents1 if a["alive"]}
    dispositions1 = {
        a["id"]: a["personality"]["disposition"]
        for a in agents1 if a["alive"] and a["personality"]}
    pedigree1 = dynamics1["pedigree"]
    assert pedigree1["kept_records"] >= len(hashes1)
    assert dynamics1["cumulative_stats"]["personality"][
        "tick_learning_events"] > 0

    # Run 2: fresh model (new container, different seed) + restore.
    # Modal builds the fresh model with the prior ALIVE census, so
    # per-species counts match the overlay queues exactly.
    from collections import Counter
    alive_population = dict(Counter(
        a["species"] for a in agents1 if a["alive"]))
    model2 = _build(seed=12345, population=alive_population)
    _overlay(model2, agents1)
    info = restore_model_dynamics(model2, json.loads(json.dumps(dynamics1)))
    assert info["restored"] is True
    assert info["pedigree"]["restored_records"] == pedigree1["kept_records"]
    assert model2.step_count == 24

    hashes2 = {a.id: genome_hash(a.synth_genome)
               for a in model2.agents if a.alive}
    for oid, h in hashes1.items():
        if oid in hashes2:
            assert hashes2[oid] == h, f"genome recreated for {oid}"
    dispositions2 = {a.id: a.personality.disposition
                     for a in model2.agents
                     if a.alive and a.personality}
    for oid, disp in dispositions1.items():
        if oid in dispositions2:
            assert dispositions2[oid] == disp

    # Pedigree: records + tskit + IBD survive restore.
    assert len(PEDIGREE) >= pedigree1["kept_records"]
    stats = PEDIGREE.stats()
    assert stats["tskit_individuals"] == len(PEDIGREE)
    assert stats["tskit_nodes"] == 2 * len(PEDIGREE)
    trees = pedigree_trees_bytes()
    assert trees and len(trees) > 100
    from app.genetics.pedigree import PedigreeStore
    reloaded = PedigreeStore.load_bytes(trees)
    assert len(reloaded) == len(PEDIGREE)

    # Run 2 continues: counters/step grow, pedigree extends or holds.
    model2.run(12)
    dynamics2 = serialize_model_dynamics(model2, dynamics1, world_tick=36)
    assert dynamics2["step_count"] == 36
    assert dynamics2["cumulative_stats"]["personality"][
        "tick_learning_events"] >= dynamics1["cumulative_stats"][
            "personality"]["tick_learning_events"]
    assert len(dynamics2["selection_history"]) == 2
    assert dynamics2["pedigree"]["kept_records"] >= pedigree1["kept_records"]


def test_pedigree_prune_keeps_ancestors():
    model = _build()
    model.run(200)  # enough for pairings/hatchings in Living Forest
    alive_ids = [a.id for a in model.agents if a.alive]
    data = serialize_pedigree(alive_ids)
    kept = {r["organism_id"] for r in data["records"]}
    assert set(alive_ids) <= kept
    for record in data["records"]:
        for parent in record["parents"]:
            assert parent in kept  # ancestor closure
    # IBD computable from restored records alone.
    PEDIGREE.clear()
    info_model = _build(seed=7)
    _overlay(info_model, _serialize_agents(model))
    restore_model_dynamics(info_model, {"pedigree": data})
    children = [r for r in data["records"] if r["parents"]]
    if children:
        child = children[0]
        assert PEDIGREE.ibd(child["organism_id"],
                            child["parents"][0]) == pytest.approx(0.5)


def test_old_state_without_dynamics_loads():
    model = _build()
    info = restore_model_dynamics(model, None)
    assert info["restored"] is False
    assert info["pedigree"]["stats"]["organisms"] >= len(model.agents)
    # Agent record from schema-1 (no dynamics fields) restores cleanly.
    assert restore_agent_dynamics(model.agents[0], {"id": "x"}) is False


def test_m3_registry_hooks_round_trip():
    from app.canonical_evolution.evolution import (
        clear_events, export_registry, import_registry)
    from app.population.runs import export_runs, import_runs
    clear_events()
    data = {"organisms": {"pikachu_001": {"organism_id": "pikachu_001",
                                          "species": "raichu"}},
            "events": [{"type": "canonical_evolution",
                        "organism_id": "pikachu_001"}]}
    assert import_registry(data) == 1
    exported = export_registry()
    assert exported["organisms"]["pikachu_001"]["species"] == "raichu"
    assert exported["events"] == data["events"]
    clear_events()
    assert export_runs() == {"latest_run_id": None, "runs": {}} or \
        "runs" in export_runs()
    assert import_runs({}) == 0
    assert import_runs({"runs": {"bad": {"nope": 1}}}) == 0


def test_force_ppil_persistence_save(tmp_path, monkeypatch):
    monkeypatch.setenv("PPIL_DATA_DIR", str(tmp_path))
    result = force_ppil_persistence_save()
    assert result["enabled"] is True
    assert (tmp_path / "trait_registry.json").exists()
    assert (tmp_path / "personality_memory.json").exists()
    registry = json.loads((tmp_path / "trait_registry.json").read_text())
    assert len(registry["traits"]) >= 9
