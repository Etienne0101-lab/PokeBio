"""Persistent world dynamics for the automation backend (2026-12-12).

Stephen's directive: genetics, pedigree, learned/evolutionary
behaviour and related dynamics must persist across automation runs,
not be recreated each container.

This module is the additive serialization layer the Modal automation
(backend/modal_backend_app.py) uses. It deliberately does NOT change
simulation defaults: a model built without restore behaves exactly as
before (Living Forest parity untouched). Persistence is opt-in at the
automation layer only.

What persists
-------------
- Genetics: every agent's synthetic diploid genome (8 loci, allele
  provenance/mutation flags), policy genome, and population allele
  frequencies + heterozygosity.
- Pedigree: full BirthRecords (parents, generation, birth step,
  genotype, trait values, mutation events, deme) restored into the
  global tskit-backed PedigreeStore, so kinship/IBD queries work
  after restore and new births extend the same tree sequence. The
  automation also writes the .trees dump beside the state file.
  Records are pruned to living agents + their ancestors (that is
  exactly what IBD among the living reads), with a hard cap.
- Learned behaviour: PPIL personality (disposition, emergent
  traits, adaptation pressure, attachments, preferences) is already
  serialized per agent by the automation; this layer adds sim-level
  learned state — learned_weights, relationships (social bonds),
  memory, parental-care records — plus forcing PPIL registry/memory
  files to disk so they exist after the first run, not only after
  the first mutation.
- Evolutionary dynamics: deme membership, migration/population
  events, bottleneck records, emergent-trait frequencies, selection
  history snapshots, cumulative evolution/genetics/personality/
  autopoiesis counters, nutrient pool, canonical-evolution pending
  contexts + per-agent evolution history, RNG state and step count
  (so birth steps and trajectories continue instead of restarting).
- M3 registries: population run results and canonical-evolution
  organism/event registries via their export/import hooks.

Backward compatibility: every restore path tolerates missing fields
(old schema-1 state files load; missing dynamics simply start fresh
for that subsystem and are then persisted from that run on).
"""

from __future__ import annotations

import hashlib
import json
import random
from typing import Any, Iterable

DYNAMICS_SCHEMA = 1
_MAX_PEDIGREE_RECORDS = 2500
_MAX_POPULATION_EVENTS = 500
_MAX_HISTORY_SNAPSHOTS = 120
_MAX_BOTTLENECKS = 100
_MAX_AGENT_MEMORY = 20
_MAX_RELATIONSHIPS = 32
_MAX_LIFECYCLE_HISTORY = 12
_MAX_EVOLUTION_HISTORY = 50


# ---------------------------------------------------------------------------
# Genetics
# ---------------------------------------------------------------------------

def genome_hash(genome: Any) -> str | None:
    """Stable short hash of a synthetic genome (continuity evidence)."""
    if genome is None:
        return None
    try:
        payload = json.dumps(genome.model_dump(mode="json"),
                             sort_keys=True)
    except Exception:
        return None
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


def allele_frequencies(agents: Iterable[Any]) -> dict[str, Any]:
    """Upper-allele frequency + heterozygosity, overall and per species."""
    from ..genetics.models import LOCI

    def _summarize(group: list[Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for locus in LOCI:
            upper = total = het = carriers = 0
            for agent in group:
                genome = getattr(agent, "synth_genome", None)
                if genome is None or locus not in genome.loci:
                    continue
                carriers += 1
                count = genome.loci[locus].count_upper()
                upper += count
                total += 2
                het += 1 if count == 1 else 0
            out[locus] = {
                "upper_frequency": round(upper / total, 4) if total else None,
                "heterozygosity": round(het / carriers, 4) if carriers else None,
                "carriers": carriers,
            }
        return out

    alive = [a for a in agents if getattr(a, "alive", True)]
    by_species: dict[str, list[Any]] = {}
    for agent in alive:
        by_species.setdefault(agent.species, []).append(agent)
    overall = _summarize(alive)
    het_values = [v["heterozygosity"] for v in overall.values()
                  if v["heterozygosity"] is not None]
    return {
        "overall": overall,
        "by_species": {s: _summarize(g) for s, g in sorted(by_species.items())},
        "mean_heterozygosity": (
            round(sum(het_values) / len(het_values), 4) if het_values else None),
    }


# ---------------------------------------------------------------------------
# Per-agent dynamics (genetics + learned + canonical state)
# ---------------------------------------------------------------------------

def _dump(obj: Any) -> Any:
    if obj is None:
        return None
    try:
        return obj.model_dump(mode="json")
    except Exception:
        return None


def serialize_agent_dynamics(agent: Any) -> dict[str, Any]:
    """Extra per-agent fields merged into the automation agent record.

    Compaction (2026-12-21 stall): unbounded per-agent collections
    (relationships, lifecycle history, attachments) grew the state
    file to 280MB at 7,031 agents; every collection persisted here
    is now bounded to its strongest/most-recent entries."""
    lifecycle = _dump(getattr(agent, "lc", None))
    if isinstance(lifecycle, dict) and isinstance(
            lifecycle.get("history"), list):
        lifecycle["history"] = lifecycle["history"][
            -_MAX_LIFECYCLE_HISTORY:]
    relationships = {
        str(k): float(v)
        for k, v in (getattr(agent, "relationships", {}) or {}).items()}
    if len(relationships) > _MAX_RELATIONSHIPS:
        relationships = dict(sorted(
            relationships.items(), key=lambda kv: -kv[1]
        )[:_MAX_RELATIONSHIPS])
    return {
        "health_status": getattr(agent, "health_status", "susceptible"),
        "infection_ticks": int(getattr(agent, "infection_ticks", 0) or 0),
        "immunity_ticks": int(getattr(agent, "immunity_ticks", 0) or 0),
        "synth_genome": _dump(getattr(agent, "synth_genome", None)),
        "genome_hash": genome_hash(getattr(agent, "synth_genome", None)),
        "policy_genome": _dump(getattr(agent, "genome", None)),
        "lifecycle": lifecycle,
        "lineage_id": getattr(agent, "lineage_id", None),
        "sex": getattr(agent, "sex", "unknown"),
        "dev_age": int(getattr(agent, "dev_age", 0) or 0),
        "incubation_left": int(getattr(agent, "incubation_left", 0) or 0),
        "base_params": _dump(getattr(agent, "base_params", None)),
        "params": _dump(getattr(agent, "params", None)),
        "care_from": list(getattr(agent, "care_from", ()) or ()),
        # Learned behaviour (sim-level): weights, social bonds, memory.
        "learned_weights": dict(getattr(agent, "learned_weights", {}) or {}),
        "relationships": relationships,
        "memory": list(getattr(agent, "memory", []) or [])[-_MAX_AGENT_MEMORY:],
        "deme": getattr(agent, "deme", "") or "",
        "mutation_budget": int(getattr(agent, "mutation_budget", 0) or 0),
        "recycled": bool(getattr(agent, "recycled", False)),
        # Canonical evolution state/history for this individual.
        "evolution_history": list(
            getattr(agent, "evolution_history", []) or []
        )[-_MAX_EVOLUTION_HISTORY:],
        # Virtual environments (additive; ""/None when feature off).
        "compartment_id": getattr(agent, "compartment_id", "") or "",
        "env_comfort": getattr(agent, "env_comfort", None),
    }


def restore_agent_dynamics(agent: Any, data: dict[str, Any]) -> bool:
    """Restore serialize_agent_dynamics fields onto a fresh agent.

    Returns True when a genome was restored (continuity evidence).
    Missing fields (old state files) are skipped, never fatal.
    """
    if not isinstance(data, dict):
        return False
    restored_genome = False
    genome_data = data.get("synth_genome")
    if isinstance(genome_data, dict):
        try:
            from ..genetics.models import SyntheticGenome
            agent.synth_genome = SyntheticGenome.model_validate(genome_data)
            restored_genome = True
        except Exception:
            pass
    policy_data = data.get("policy_genome")
    if isinstance(policy_data, dict):
        try:
            from ..autopoiesis.models import PolicyGenome
            agent.genome = PolicyGenome.model_validate(policy_data)
        except Exception:
            pass
    lifecycle_data = data.get("lifecycle")
    if isinstance(lifecycle_data, dict):
        try:
            from ..autopoiesis.models import LifecycleState
            agent.lc = LifecycleState.model_validate(lifecycle_data)
        except Exception:
            pass
    if data.get("lineage_id"):
        agent.lineage_id = str(data["lineage_id"])
    if data.get("sex"):
        agent.sex = str(data["sex"])
    if data.get("dev_age") is not None:
        agent.dev_age = int(data["dev_age"] or 0)
    if data.get("incubation_left") is not None:
        agent.incubation_left = int(data["incubation_left"] or 0)
    for field in ("base_params", "params"):
        params_data = data.get(field)
        if isinstance(params_data, dict):
            try:
                from ..models import PhysiologyParams
                setattr(agent, field,
                        PhysiologyParams.model_validate(params_data))
            except Exception:
                pass
    if data.get("care_from"):
        agent.care_from = tuple(str(c) for c in data["care_from"])
    if isinstance(data.get("learned_weights"), dict):
        agent.learned_weights = {
            str(k): float(v) for k, v in data["learned_weights"].items()}
    if data.get("health_status") in (
            "susceptible", "infected", "recovered"):
        agent.health_status = str(data["health_status"])
        agent.infection_ticks = int(data.get("infection_ticks") or 0)
        agent.immunity_ticks = int(data.get("immunity_ticks") or 0)
    if isinstance(data.get("relationships"), dict):
        agent.relationships = {
            str(k): float(v) for k, v in data["relationships"].items()}
    if isinstance(data.get("memory"), list):
        agent.memory = [str(m) for m in data["memory"]][-_MAX_AGENT_MEMORY:]
    if data.get("deme"):
        agent.deme = str(data["deme"])
    if data.get("mutation_budget") is not None:
        agent.mutation_budget = int(data["mutation_budget"] or 0)
    agent.recycled = bool(data.get("recycled", False))
    if isinstance(data.get("evolution_history"), list):
        agent.evolution_history = list(data["evolution_history"])
    # Virtual environments (missing in pre-environment states).
    if data.get("compartment_id"):
        agent.compartment_id = str(data["compartment_id"])
    if data.get("env_comfort") is not None:
        try:
            agent.env_comfort = float(data["env_comfort"])
        except (TypeError, ValueError):
            pass
    return restored_genome


# ---------------------------------------------------------------------------
# Pedigree (tskit-backed BirthRecords)
# ---------------------------------------------------------------------------

def _ancestor_closure(records: dict[str, Any],
                      roots: Iterable[str]) -> set[str]:
    keep: set[str] = set()
    stack = [str(r) for r in roots]
    while stack:
        oid = stack.pop()
        if oid in keep or oid not in records:
            continue
        keep.add(oid)
        stack.extend(str(p) for p in records[oid].parents)
    return keep


def serialize_pedigree(alive_ids: Iterable[str]) -> dict[str, Any]:
    """Full BirthRecords for living agents + ancestors (IBD-complete)."""
    from ..genetics.pedigree import PEDIGREE

    keep = _ancestor_closure(PEDIGREE.records, alive_ids)
    # Also keep the most recent records overall so very recent dead
    # parents of not-yet-recorded offspring are not lost at the cap.
    ordered = [oid for oid in PEDIGREE.order if oid in keep]
    truncated = False
    if len(ordered) > _MAX_PEDIGREE_RECORDS:
        ordered = ordered[-_MAX_PEDIGREE_RECORDS:]
        truncated = True
    return {
        "records": [PEDIGREE.records[oid].model_dump(mode="json")
                    for oid in ordered],
        "total_records": len(PEDIGREE.records),
        "kept_records": len(ordered),
        "pruned_to_alive_ancestors": True,
        "truncated_at_cap": truncated,
        "stats": PEDIGREE.stats(),
    }


def restore_pedigree(data: dict[str, Any] | None, model: Any) -> dict[str, Any]:
    """Restore persisted BirthRecords into the global PEDIGREE store.

    Model construction records fresh founders into the same global
    store; persisted history must win, so the store is cleared and
    rebuilt from persisted records, then any living agent without a
    record (first run / old state file) is recorded from its actual
    (possibly just-restored) genome. New births during the run then
    extend this same pedigree.
    """
    from ..genetics.models import BirthRecord
    from ..genetics.pedigree import PEDIGREE

    restored = 0
    records_data = (data or {}).get("records") if isinstance(data, dict) else None
    # Always clear first: model construction records fresh founders
    # under constructed ids into the same global store. Without this,
    # migration runs keep phantom founder records for identities that
    # the overlay then reassigns. Persisted history (when present)
    # replaces them; otherwise agents are ensured below from their
    # actual genomes.
    PEDIGREE.clear()
    if isinstance(records_data, list) and records_data:
        for raw in records_data:
            try:
                record = BirthRecord.model_validate(raw)
            except Exception:
                continue
            PEDIGREE.records[record.organism_id] = record
            if record.organism_id not in PEDIGREE.order:
                PEDIGREE.order.append(record.organism_id)
            restored += 1
        PEDIGREE._ts = None
        PEDIGREE._ts_dirty = True

    # Ensure every living agent is in the pedigree with ITS genome.
    ensured = 0
    for agent in getattr(model, "agents", []):
        if not getattr(agent, "alive", True):
            continue
        genome = getattr(agent, "synth_genome", None)
        if genome is None:
            continue
        existing = PEDIGREE.get(agent.id)
        if existing is not None and (
                genome_hash(existing.genotype) == genome_hash(genome)):
            continue
        try:
            from ..genetics import traits as _traits
            base_pers = (agent.profile.personality.boldness
                         if getattr(agent.profile, "personality", None)
                         else 0.5)
            parents = [str(p) for p in (getattr(agent, "parents", ()) or ())]
            record = BirthRecord(
                organism_id=agent.id, species=agent.species,
                parents=parents,
                lineage_id=getattr(agent, "lineage_id", "") or "",
                generation=int(getattr(genome, "generation", 0) or 0),
                birth_step=int(getattr(model, "step_count", 0) or 0),
                seed=int(getattr(model, "seed", 42) or 42),
                genotype=genome,
                trait_values=_traits.trait_values(
                    genome, agent.profile.physiology_params, base_pers),
                mode="founder" if not parents else "sexual",
                deme=getattr(agent, "deme", "") or "")
            # Direct insert: record_birth would re-derive measured
            # values; a restored record must stay byte-stable.
            PEDIGREE.records[agent.id] = record
            if agent.id not in PEDIGREE.order:
                PEDIGREE.order.append(agent.id)
            PEDIGREE._ts_dirty = True
            ensured += 1
        except Exception:
            continue
    return {
        "restored_records": restored,
        "ensured_agent_records": ensured,
        "stats": PEDIGREE.stats(),
    }


def pedigree_trees_bytes() -> bytes | None:
    """tskit .trees dump of the current pedigree (None on failure)."""
    try:
        from ..genetics.pedigree import PEDIGREE
        return PEDIGREE.dump_bytes()
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Model-level dynamics (evolutionary + learned + counters)
# ---------------------------------------------------------------------------

def _rng_state_to_json(rng: random.Random) -> dict[str, Any]:
    version, internal, gauss = rng.getstate()
    return {"version": version, "internal": list(internal),
            "gauss": gauss}


def _rng_state_from_json(rng: random.Random, data: Any) -> bool:
    if not isinstance(data, dict):
        return False
    try:
        rng.setstate((int(data["version"]),
                      tuple(int(x) for x in data["internal"]),
                      data.get("gauss")))
        return True
    except Exception:
        return False


def _emergent_report(model: Any) -> dict[str, Any]:
    try:
        from ..personality.engines.population_traits import (
            emergent_trait_report)
        individuals = [
            a.personality for a in getattr(model, "agents", [])
            if getattr(a, "alive", True)
            and getattr(a, "personality", None) is not None]
        return emergent_trait_report(individuals) if individuals else {}
    except Exception:
        return {}


def serialize_model_dynamics(model: Any, prior: dict[str, Any] | None,
                             world_tick: int) -> dict[str, Any]:
    """Snapshot evolutionary/learned dynamics for the state file."""
    prior = prior if isinstance(prior, dict) else {}
    agents = list(getattr(model, "agents", []))
    alive = [a for a in agents if getattr(a, "alive", True)]
    frequencies = allele_frequencies(agents)

    # Per-agent canonical evolution history: prior history (restored
    # onto agents) + this run's canonical events.
    for event in getattr(model, "canonical_evolution_events", []) or []:
        if not isinstance(event, dict):
            continue
        oid = str(event.get("agent") or event.get("organism_id") or "")
        for agent in agents:
            if agent.id == oid:
                history = list(getattr(agent, "evolution_history", []) or [])
                if event not in history:
                    history.append(event)
                agent.evolution_history = history[-_MAX_EVOLUTION_HISTORY:]
                break

    # Bottleneck detection: sharp census drop vs the prior snapshot.
    bottlenecks = list(prior.get("bottlenecks") or [])
    prior_population = prior.get("last_population")
    if isinstance(prior_population, int) and prior_population >= 10:
        if len(alive) <= 0.7 * prior_population:
            bottlenecks.append({
                "world_tick": world_tick,
                "from_population": prior_population,
                "to_population": len(alive),
                "mean_heterozygosity": frequencies["mean_heterozygosity"],
            })

    migration_events = [
        e for e in (getattr(model, "population_events", []) or [])
        if isinstance(e, dict)]
    migration_counters: dict[str, int] = dict(
        prior.get("migration_counters") or {})
    # population_events is restored cumulatively (see restore), so
    # counters are derived from the full retained history.
    migration_counters = {}
    for event in migration_events:
        if event.get("type") == "migration":
            key = f"{event.get('from', '')}->{event.get('to', '')}"
            migration_counters[key] = migration_counters.get(key, 0) + 1

    selection_history = list(prior.get("selection_history") or [])
    selection_history.append({
        "world_tick": world_tick,
        "population": len(alive),
        "mean_heterozygosity": frequencies["mean_heterozygosity"],
        "allele_frequencies": {
            locus: values["upper_frequency"]
            for locus, values in frequencies["overall"].items()},
        "emergent_traits": {
            name: {"frequency": row.get("frequency"),
                   "population_mean": row.get("population_mean")}
            for name, row in _emergent_report(model).items()
            if isinstance(row, dict)},
        "evolution_stats": dict(getattr(model, "evolution_stats", {}) or {}),
    })

    alive_ids = {a.id for a in alive}
    care_records = {}
    for oid, record in (getattr(model, "_care", {}) or {}).items():
        if str(oid) not in alive_ids:
            continue
        dumped = _dump(record)
        if dumped is not None:
            care_records[str(oid)] = dumped

    dynamics: dict[str, Any] = {
        "schema": DYNAMICS_SCHEMA,
        "step_count": int(getattr(model, "step_count", 0) or 0),
        "agent_counter": int(getattr(model, "_agent_counter", 0) or 0),
        "rng_state": _rng_state_to_json(model.rng)
        if hasattr(model, "rng") else None,
        "nutrient_pool": float(getattr(model, "nutrient_pool", 0.0) or 0.0),
        "cumulative_stats": {
            "evolution": dict(getattr(model, "evolution_stats", {}) or {}),
            "genetics": dict(getattr(model, "genetics_stats", {}) or {}),
            "personality": dict(
                getattr(model, "personality_stats", {}) or {}),
            "autopoiesis": dict(
                getattr(model, "autopoiesis_stats", {}) or {}),
        },
        "allele_frequencies": frequencies,
        "deme_membership": {
            a.id: (getattr(a, "deme", "") or "") for a in alive},
        "population_events": migration_events[-_MAX_POPULATION_EVENTS:],
        "migration_counters": migration_counters,
        "bottlenecks": bottlenecks[-_MAX_BOTTLENECKS:],
        "selection_history": selection_history[-_MAX_HISTORY_SNAPSHOTS:],
        "last_population": len(alive),
        "mortality": {
            "elapsed_ticks": int(
                getattr(model, "_mortality_ticks", 0) or 0),
            "stats": dict(getattr(model, "mortality_stats", {}) or {}),
            "species_cap": int(getattr(model, "species_cap", 500) or 500),
        } if getattr(model, "mortality", False) else None,
        "canonical_evolution_pending": dict(
            getattr(model, "canonical_evolution", None) or {}),
        "canonical_evolution_events": list(
            getattr(model, "canonical_evolution_events", []) or []
        )[-_MAX_POPULATION_EVENTS:],
        "care_records": care_records,
        "pedigree": serialize_pedigree([a.id for a in alive]),
        # The persistent world's OWN trait registry (isolation fix
        # 2026-12-12): the model-owned registry, never the
        # process-global REGISTRY. Additive field; old states load.
        "trait_registry": (
            model.trait_registry.to_dict()
            if getattr(model, "trait_registry", None) is not None
            else None),
        # Virtual-environment compartments (additive; None when the
        # feature is off, so pre-environment states are unchanged in
        # meaning and old readers ignore the field).
        "environment": (
            model.env_system.serialize()
            if getattr(model, "environments", False)
            and getattr(model, "env_system", None) is not None
            else None),
        # PUCP communication (additive; None when off).
        "communication": (
            model.communication_engine.serialize()
            if getattr(model, "communication", False)
            and getattr(model, "communication_engine", None) is not None
            else None),
        # OSIA social intelligence (additive; None when off).
        # Emotions/relationships/groups/traditions; cultural
        # knowledge stays separate from the genome.
        "social": (
            model.social_engine.serialize(living_ids={
                a.id for a in model.agents if a.alive})
            if getattr(model, "osia", False)
            and getattr(model, "social_engine", None) is not None
            else None),
    }
    # M3 registries (additive hooks; empty in the cron container
    # unless a population run / API evolution happened there).
    try:
        from ..population.runs import export_runs
        dynamics["population_runs"] = export_runs()
    except Exception:
        dynamics["population_runs"] = {}
    try:
        from ..canonical_evolution.evolution import export_registry
        dynamics["canonical_registry"] = export_registry()
    except Exception:
        dynamics["canonical_registry"] = {}
    return dynamics


def restore_model_dynamics(model: Any,
                           dynamics: dict[str, Any] | None) -> dict[str, Any]:
    """Restore dynamics onto a freshly built model (pre-run)."""
    info: dict[str, Any] = {"restored": False}
    if not isinstance(dynamics, dict) or not dynamics:
        # Still ensure pedigree covers current agents (migration),
        # and adopt any pre-isolation registry file.
        info["trait_registry"] = _restore_trait_registry(model, None)
        info["pedigree"] = restore_pedigree(None, model)
        info["environment"] = _restore_environment(model, None)
        info["communication"] = _restore_communication(model, None)
        info["social"] = _restore_social(model, None)
        return info
    info["restored"] = True
    if dynamics.get("step_count") is not None:
        model.step_count = int(dynamics["step_count"] or 0)
    if dynamics.get("agent_counter") is not None and hasattr(
            model, "_agent_counter"):
        model._agent_counter = max(
            int(model._agent_counter or 0),
            int(dynamics["agent_counter"] or 0))
    if hasattr(model, "rng"):
        info["rng_restored"] = _rng_state_from_json(
            model.rng, dynamics.get("rng_state"))
    if dynamics.get("nutrient_pool") is not None:
        model.nutrient_pool = float(dynamics["nutrient_pool"] or 0.0)
    cumulative = dynamics.get("cumulative_stats") or {}
    for attr, key in (("evolution_stats", "evolution"),
                      ("genetics_stats", "genetics"),
                      ("personality_stats", "personality"),
                      ("autopoiesis_stats", "autopoiesis")):
        saved = cumulative.get(key)
        if isinstance(saved, dict) and hasattr(model, attr):
            current = dict(getattr(model, attr) or {})
            for name, value in saved.items():
                if isinstance(value, (int, float)):
                    current[name] = value
            setattr(model, attr, current)
    if isinstance(dynamics.get("population_events"), list):
        model.population_events = list(dynamics["population_events"])
    pending = dynamics.get("canonical_evolution_pending")
    if isinstance(pending, dict) and pending:
        model.canonical_evolution = dict(pending)
    care = dynamics.get("care_records")
    if isinstance(care, dict) and care:
        try:
            from ..evolution.models import ParentalCareRecord
            model._care = {
                str(oid): ParentalCareRecord.model_validate(raw)
                for oid, raw in care.items() if isinstance(raw, dict)}
        except Exception:
            pass
    # M3 registries.
    try:
        from ..population.runs import import_runs
        info["population_runs_restored"] = import_runs(
            dynamics.get("population_runs") or {})
    except Exception:
        info["population_runs_restored"] = 0
    try:
        from ..canonical_evolution.evolution import import_registry
        info["canonical_registry_restored"] = import_registry(
            dynamics.get("canonical_registry") or {})
    except Exception:
        info["canonical_registry_restored"] = 0
    mort = dynamics.get("mortality")
    if isinstance(mort, dict) and getattr(model, "mortality", False):
        model._mortality_ticks = int(mort.get("elapsed_ticks") or 0)
        saved_stats = mort.get("stats")
        if isinstance(saved_stats, dict):
            for k, v in saved_stats.items():
                if k in model.mortality_stats and isinstance(v, (int, float)):
                    model.mortality_stats[k] = int(v)
        info["mortality_elapsed_ticks"] = model._mortality_ticks
    info["trait_registry"] = _restore_trait_registry(model, dynamics)
    info["pedigree"] = restore_pedigree(dynamics.get("pedigree"), model)
    info["environment"] = _restore_environment(model, dynamics)
    info["communication"] = _restore_communication(model, dynamics)
    info["social"] = _restore_social(model, dynamics)
    return info


def _restore_social(model: Any,
                    dynamics: dict[str, Any] | None) -> dict[str, Any]:
    """Restore OSIA emotions/relationships/groups/traditions onto
    the model's SocialIntelligenceEngine and re-attach states to
    agents. No-op when OSIA is off or state predates the feature."""
    engine = getattr(model, "social_engine", None)
    if not getattr(model, "osia", False) or engine is None:
        return {"restored": False, "reason": "osia off"}
    payload = (dynamics or {}).get("social")
    if not isinstance(payload, dict):
        return {"restored": False, "reason": "no social payload"}
    try:
        result = engine.restore(payload)
        for agent in getattr(model, "agents", []):
            state = engine.states.get(agent.id)
            if state is not None:
                agent.social = state
            elif agent.alive:
                engine.attach(agent)
        return result
    except Exception as exc:  # noqa: BLE001 - never break automation
        return {"restored": False, "error": str(exc)}


def _restore_communication(model: Any,
                           dynamics: dict[str, Any] | None
                           ) -> dict[str, Any]:
    engine = getattr(model, "communication_engine", None)
    if not getattr(model, "communication", False) or engine is None:
        return {"restored": False, "reason": "communication off"}
    try:
        return engine.restore((dynamics or {}).get("communication"))
    except Exception as exc:  # noqa: BLE001
        return {"restored": False, "error": str(exc)}


def _restore_environment(model: Any,
                         dynamics: dict[str, Any] | None) -> dict[str, Any]:
    """Restore compartment microclimate/resource state onto the
    model's EnvironmentSystem. No-op when environments are off or
    the state predates the feature (fresh biome-base state)."""
    system = getattr(model, "env_system", None)
    if not getattr(model, "environments", False) or system is None:
        return {"restored": False, "reason": "environments off"}
    payload = (dynamics or {}).get("environment")
    try:
        return system.restore(payload)
    except Exception as exc:  # noqa: BLE001 - never break automation
        return {"restored": False, "error": str(exc)}


def _restore_trait_registry(model: Any,
                            dynamics: dict[str, Any] | None) -> dict[str, Any]:
    """Restore the world-owned trait registry onto the model.

    Source order: dynamics["trait_registry"] (current schema), else
    migration from $PPIL_DATA_DIR/trait_registry.json (pre-isolation
    states accumulated emergent traits in the process-global
    registry file; adopting it keeps continuity instead of the
    force-save overwriting it with a fresh core-only registry).
    No-op when the model carries no registry (personalities off).
    """
    registry = getattr(model, "trait_registry", None)
    if registry is None:
        return {"restored": False, "reason": "model has no registry"}
    payload = (dynamics or {}).get("trait_registry")
    if isinstance(payload, dict) and payload.get("traits"):
        try:
            registry.load_dict(payload)
            return {"restored": True, "source": "world_state",
                    "traits": len(registry.all_traits())}
        except Exception as exc:  # noqa: BLE001 - never break automation
            return {"restored": False, "error": str(exc)}
    try:
        from ..personality import persistence as _persistence
        directory = _persistence.data_dir()
        if directory is not None:
            path = directory / _persistence.REGISTRY_FILENAME
            if _persistence.load_registry(registry, path):
                return {"restored": True, "source": "ppil_file_migration",
                        "traits": len(registry.all_traits())}
    except Exception:  # noqa: BLE001
        pass
    return {"restored": False, "source": "fresh",
            "traits": len(registry.all_traits())}


def force_ppil_persistence_save(registry: Any = None) -> dict[str, Any]:
    """Write PPIL registry/memory files now (not only on mutation).

    Verifies the automation path actually triggers PPIL writes: after
    this call, $PPIL_DATA_DIR/trait_registry.json and
    personality_memory.json exist whenever PPIL_DATA_DIR is set.
    When `registry` is given (automation passes the persistent
    world's model-owned registry), trait_registry.json reflects
    THAT registry, not the process-global REGISTRY — the API
    container's global behaviour is unchanged when omitted.
    """
    try:
        from ..personality import persistence as _persistence
        from ..personality.memory.store import MEMORY
        from ..personality.models.trait_registry import REGISTRY
        if registry is None:
            registry = REGISTRY
        directory = _persistence.data_dir()
        if directory is None:
            return {"enabled": False}
        _persistence.save_registry(
            registry, directory / _persistence.REGISTRY_FILENAME)
        _persistence.save_memory(
            MEMORY, directory / _persistence.MEMORY_FILENAME)
        return {
            "enabled": True,
            "data_dir": str(directory),
            "registry_traits": len(registry.to_dict().get("traits", {}))
            if hasattr(registry, "to_dict") else None,
            "registry_source": (
                "world_model" if registry is not REGISTRY else "global"),
            "files": [_persistence.REGISTRY_FILENAME,
                      _persistence.MEMORY_FILENAME],
        }
    except Exception as exc:  # noqa: BLE001 - never break automation
        return {"enabled": False, "error": str(exc)}
