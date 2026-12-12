"""Individual canonical evolution (M3 Part B, evolution.py).

An individual evolution is a LIFECYCLE event: eligibility is
evaluated from maturity + physiology thresholds + trigger
conditions, and the transformation preserves organism identity
and lineage — the same organism, new species stage. The
canonical record, physiology baseline, and behavior tree are
re-derived for the new stage (via STORE.generate, the v1.0
generation path). The event is recorded with provenance.

Rules enforced here, never bypassed by the API:
- eligibility guards (adult stage, energy >= 0.5, injury <=
  0.5, a trigger detail that actually matches the context)
  cannot be bypassed — POST /evolve returns 422 on ineligible.
- a canonical evolution never creates a Darwinian species and
  never touches the pedigree (population frequencies are
  unchanged by an evolution event — tested).
- evolution is triggered through the lifecycle (mature stage +
  trigger), never by a scheduler.
"""
from __future__ import annotations

from typing import Any

from ..evolution.reproduction import MAX_INJURY_TO_BREED, MIN_ENERGY_TO_BREED
from .chains import get_chain
from .stages import stage_for
from .triggers import trigger_satisfied

# In-memory registry of canonical-evolution events and of
# API-evolved organism records (reset on restart, like the
# autopoiesis registries).
_EVOLUTION_EVENTS: list[dict[str, Any]] = []
_ORGANISMS: dict[str, dict[str, Any]] = {}


def organism_facts_from_agent(agent: Any) -> dict[str, Any]:
    """Facts the eligibility evaluator needs, from a live
    EcosystemModel Agent."""
    return {
        "id": agent.id,
        "species": agent.species,
        "dev_stage": getattr(agent, "dev_stage", "adult"),
        "mature": getattr(agent, "age_ticks", 0) >= 0 and getattr(agent, "dev_stage", "adult") == "adult",
        "energy": agent.state.energy,
        "injury": agent.state.injury,
        "lineage_id": getattr(agent, "lineage_id", ""),
    }


def evaluate_eligibility(facts: dict[str, Any],
                         context: dict[str, Any]) -> dict[str, Any]:
    """Evaluate whether an organism may canonically evolve under
    the supplied trigger context. Returns {eligible, reasons,
    target_species, trigger, chain_id}. Never raises on an
    unknown chain — unknown is ineligible, not an error."""
    species = str(facts.get("species", "")).lower()
    reasons: list[str] = []
    if facts.get("dev_stage", "adult") != "adult" or not facts.get("mature", True):
        reasons.append("organism is not a mature adult stage")
    # Age-based maturity when the caller supplies age_ticks (the
    # sim hook already gates on the lifecycle MATURE phase, so
    # this only binds API-level callers).
    if facts.get("age_ticks") is not None:
        from ..evolution.seed_data import get_species_row
        row = get_species_row(species)
        if row is not None and int(facts["age_ticks"]) < row.maturation_ticks:
            reasons.append(
                f"age {facts['age_ticks']} < maturation {row.maturation_ticks} ticks")
    energy = float(facts.get("energy", 0.8))
    if energy < MIN_ENERGY_TO_BREED:
        reasons.append(f"energy {energy:.2f} below {MIN_ENERGY_TO_BREED} — "
                       "evolution needs physiological surplus")
    injury = float(facts.get("injury", 0.0))
    if injury > MAX_INJURY_TO_BREED:
        reasons.append(f"injury {injury:.2f} above {MAX_INJURY_TO_BREED}")
    chain = get_chain(species)
    if chain is None:
        reasons.append(f"evolution chain unknown for {species}")
        return {"eligible": False, "reasons": reasons,
                "target_species": None, "trigger": None, "chain_id": None}
    meta = stage_for(species)
    if meta is not None and meta["is_final"]:
        reasons.append(f"{species} is a final stage — no canonical evolution")
    target_wanted = str(context.get("target_species", "")).lower() or None
    if not reasons:
        # Find an outgoing edge whose trigger detail the context
        # satisfies (optionally filtered to the wanted target).
        node = None
        def _find(n: dict[str, Any]) -> dict[str, Any] | None:
            if n["species"] == species:
                return n
            for e in n["evolves_to"]:
                found = _find(e["node"])
                if found is not None:
                    return found
            return None
        node = _find(chain["root"])
        if node is None:
            reasons.append(f"{species} not found in its chain")
        else:
            matched: dict[str, Any] | None = None
            trigger_reasons: list[str] = []
            for edge in node["evolves_to"]:
                if target_wanted and edge["to_species"] != target_wanted:
                    continue
                for detail in edge["details"]:
                    ok, why = trigger_satisfied(detail, context)
                    if ok:
                        matched = {"to_species": edge["to_species"],
                                   "detail": detail}
                        break
                    trigger_reasons.extend(why)
                if matched:
                    break
            if matched is None:
                if not context:
                    reasons.append("no trigger context supplied")
                elif target_wanted:
                    reasons.append(
                        f"no trigger to {target_wanted} is satisfied by "
                        "the supplied context")
                else:
                    reasons.append(
                        "no outgoing trigger is satisfied by the "
                        f"supplied context ({'; '.join(trigger_reasons[:3])})")
            else:
                return {"eligible": True, "reasons": [],
                        "target_species": matched["to_species"],
                        "trigger": matched["detail"],
                        "chain_id": chain["chain_id"]}
    return {"eligible": False, "reasons": reasons,
            "target_species": None, "trigger": None,
            "chain_id": chain["chain_id"] if chain else None}


def _record_event(event: dict[str, Any]) -> dict[str, Any]:
    _EVOLUTION_EVENTS.append(event)
    return event


def _carry_personality(personality: Any, target_species: str):
    """PPIL 1.2 hook (additive): carry an attached IndividualPersonality
    (model or dict) across canonical evolution. Returns (carried_model,
    summary) or (None, None) when no personality is attached — in
    which case evolution behaviour is byte-identical to before."""
    if personality is None:
        return None, None
    from ..personality.engines.evolution_carry import (
        carry_personality_through_evolution)
    from ..personality.models.traits import IndividualPersonality
    individual = (personality if isinstance(personality,
                                           IndividualPersonality)
                  else IndividualPersonality(**personality))
    result = carry_personality_through_evolution(individual,
                                                 target_species)
    return result["individual"], result["summary"]


def apply_to_agent(agent: Any, target_species: str,
                   context: dict[str, Any], step: int = 0) -> dict[str, Any]:
    """Transform a live EcosystemModel Agent to a new species
    stage. Preserves organism identity (id), lineage
    (lineage_id), genome, and physiological state; re-derives
    the canonical record, physiology baseline, and behavior tree
    for the new stage. Raises RuntimeError when the canonical
    record for the target cannot be fetched (the caller records
    a blocked event instead of a half-applied evolution)."""
    from ..services.organism_store import STORE
    from ..services.pokeapi_client import PokeApiClient
    from ..genetics import traits as _traits

    from_species = agent.species
    # PPIL 1.2: personality identity carries across evolution when an
    # individual personality is attached (no-op otherwise).
    carried_personality, personality_summary = _carry_personality(
        getattr(agent, "personality", None), target_species)
    canonical = PokeApiClient().get_species(target_species)
    profile = STORE.generate(target_species, canonical)
    if agent.synth_genome is not None:
        base_pers = (profile.personality.boldness
                     if profile.personality is not None else 0.5)
        mapped, personality, _trace = _traits.map_genome_to_params(
            agent.synth_genome, profile.physiology_params, base_pers)
        agent.base_params = mapped
        agent.params = mapped.model_copy(deep=True)
        if agent.genome is not None:
            agent.genome.personality.update(personality)
        agent.synth_genome.species = target_species
    else:
        agent.base_params = profile.physiology_params.model_copy(deep=True)
        agent.params = profile.physiology_params.model_copy(deep=True)
    agent.species = target_species
    agent.profile = profile
    if carried_personality is not None:
        agent.personality = carried_personality
    event = {
        "step": step, "type": "canonical_evolution",
        "organism_id": agent.id,
        "lineage_id": getattr(agent, "lineage_id", ""),
        "from_species": from_species, "to_species": target_species,
        "trigger": context.get("trigger"),
        "chain_id": (get_chain(from_species) or {}).get("chain_id"),
        "classification": "canonical_fictional_data",
        "identity_preserved": True}
    if personality_summary is not None:
        event["personality_carry"] = personality_summary
    return _record_event(event)


def evolve_organism_record(facts: dict[str, Any],
                           context: dict[str, Any]) -> dict[str, Any]:
    """API-level evolution: evaluate eligibility for the described
    organism and, when eligible, record the transformation in the
    in-memory registry (same organism id, new species stage).
    Returns the event record. Raises ValueError with the reasons
    when ineligible (the API maps this to 422)."""
    result = evaluate_eligibility(facts, context)
    if not result["eligible"]:
        raise ValueError("; ".join(result["reasons"]))
    organism_id = str(facts.get("id", facts.get("species", "")))
    from_species = str(facts.get("species", "")).lower()
    target = result["target_species"]
    # PPIL 1.2: personality identity carries across evolution when the
    # caller supplies facts["personality"] (no-op otherwise). Computed
    # before any registry mutation so a malformed personality payload
    # cannot half-apply an evolution.
    try:
        carried_personality, personality_summary = _carry_personality(
            facts.get("personality"), target)
    except Exception as exc:  # noqa: BLE001 - surfaced as 422 by the API
        raise ValueError(f"invalid personality payload: {exc}") from exc
    record = _ORGANISMS.get(organism_id, {
        "organism_id": organism_id,
        "lineage_id": facts.get("lineage_id", ""),
        "species": from_species})
    record["species"] = target
    record["previous_species"] = from_species
    if carried_personality is not None:
        record["personality"] = carried_personality.model_dump()
    _ORGANISMS[organism_id] = record
    event = {
        "step": int(context.get("step", 0)), "type": "canonical_evolution",
        "organism_id": organism_id,
        "lineage_id": record["lineage_id"],
        "from_species": from_species, "to_species": target,
        "trigger": result["trigger"],
        "chain_id": result["chain_id"],
        "classification": "canonical_fictional_data",
        "identity_preserved": True}
    if personality_summary is not None:
        event["personality_carry"] = personality_summary
    return _record_event(event)


def evolution_events(organism_id: str | None = None) -> list[dict[str, Any]]:
    if organism_id is None:
        return list(_EVOLUTION_EVENTS)
    return [e for e in _EVOLUTION_EVENTS if e["organism_id"] == organism_id]


def clear_events() -> None:
    _EVOLUTION_EVENTS.clear()
    _ORGANISMS.clear()


# -- persistence hooks (automation layer, additive) --------------------
def export_registry() -> dict[str, Any]:
    """Serialize canonical-evolution organisms + events for storage."""
    return {
        "organisms": {oid: dict(record)
                      for oid, record in _ORGANISMS.items()},
        "events": [dict(e) for e in _EVOLUTION_EVENTS],
    }


def import_registry(data: dict[str, Any]) -> int:
    """Restore exported registry state. Returns organisms restored.

    Existing in-process records win on id collision; events are
    merged without duplicates."""
    if not isinstance(data, dict):
        return 0
    restored = 0
    for oid, record in (data.get("organisms") or {}).items():
        if oid not in _ORGANISMS and isinstance(record, dict):
            _ORGANISMS[str(oid)] = dict(record)
            restored += 1
    for event in data.get("events") or []:
        if isinstance(event, dict) and event not in _EVOLUTION_EVENTS:
            _EVOLUTION_EVENTS.append(dict(event))
    return restored
