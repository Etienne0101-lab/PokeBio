"""PPIL API (/api/v1/personality). Additive: registering this router
changes no existing endpoint or simulation behaviour."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..engines.dynamics import respond_to_encounter
from ..engines.experience_learning import record_experience
from ..engines.generator import generate_individual, generate_individuals
from ..inference.provider_interface import provider_status
from ..inference.router import interpret
from ..memory.store import MEMORY
from ..models.trait_registry import REGISTRY
from ..models.traits import Encounter, IndividualPersonality
from ..research.source_registry import SOURCE_CATEGORIES
from ..synthesis.kernels import SPECIES, get_kernel, species_profile, has_curated_kernel

router = APIRouter(prefix="/personality", tags=["personality"])


class GenerateRequest(BaseModel):
    species: str
    seed: int = 42
    count: int = Field(default=1, ge=1, le=100)


class EncounterRequest(BaseModel):
    species: str | None = None
    seed: int = 42
    index: int = 0
    individual: IndividualPersonality | None = None
    encounter: Encounter = Field(default_factory=Encounter)
    outcome_valence: float | None = Field(default=None, ge=-1.0, le=1.0)


class InterpretRequest(BaseModel):
    species: str
    context: str
    individual: IndividualPersonality | None = None


class AcceptTraitRequest(BaseModel):
    name: str
    reason: str = "explicit acceptance via API"


class MergeTraitsRequest(BaseModel):
    # Optional external registry projection (e.g. a sim world's
    # registry dict) to govern-merge into the canonical ledger.
    registry: dict[str, Any] | None = None
    source: str = "api_manual"
    context: str = "governed merge via API"


class ResolveConflictRequest(BaseModel):
    trait: str
    field: str
    chosen_value: Any = None
    reason: str = "explicit resolution via API"


def _kernel_or_404(species: str):
    kernel = get_kernel(species) if has_curated_kernel(species) else None
    if kernel is None:
        raise HTTPException(
            404, f"no personality kernel for {species!r}; "
                 f"PPIL covers the {len(SPECIES)} Gen 1 species")
    return kernel


@router.get("")
def personality_info() -> dict[str, Any]:
    return {
        "module": "personality",
        "milestone": "PPIL 1.4 — Personality Intelligence Layer "
                     "(151 species, adaptive & hereditary behaviour, "
                     "persistence, governed trait-ledger merge)",
        "classification": "evidence_derived_model_parameters_not_canon",
        "species": list(SPECIES),
        "providers": provider_status(),
        "source_categories": SOURCE_CATEGORIES,
        "principle": ("Personality modulates behaviour; physiology and "
                      "instinct remain hard constraints. Hosted inference, "
                      "when configured, is an occasional interpreter — "
                      "never a per-tick decision-maker."),
        "endpoints": [
            "GET /personality/traits",
            "POST /personality/traits/accept",
            "POST /personality/traits/merge",
            "POST /personality/traits/conflicts/resolve",
            "GET /personality/chronotypes",
            "GET /personality/chronotypes/{species}",
            "GET /personality/{species}",
            "GET /personality/{species}/kernel",
            "POST /personality/generate",
            "POST /personality/encounter",
            "POST /personality/interpret",
        ],
    }


@router.get("/traits")
def get_trait_registry() -> dict[str, Any]:
    """Governed trait vocabulary: 9 core traits plus emergent
    candidates/accepted traits with status and evidence counts.
    Defined before /{species} so "traits" is not read as a species.
    PPIL 1.4: includes canonical ledger version + pending merge
    conflicts when persistence is enabled (additive fields)."""
    payload = REGISTRY.to_dict()
    try:
        from .. import persistence as _persistence
        ledger = _persistence.get_ledger()
        if ledger is not None:
            payload["ledger_version"] = ledger.version()
            payload["pending_conflicts"] = ledger.pending_conflicts()
        else:
            payload["ledger_version"] = None
            payload["pending_conflicts"] = []
    except Exception:  # noqa: BLE001 - additive fields never break reads
        payload["ledger_version"] = None
        payload["pending_conflicts"] = []
    return payload


@router.post("/traits/accept")
def accept_trait(req: AcceptTraitRequest) -> dict[str, Any]:
    """Explicitly promote an emergent candidate to accepted."""
    definition = REGISTRY.accept_trait(req.name, reason=req.reason)
    if definition is None:
        raise HTTPException(
            404, f"no trait candidate named {req.name!r} in the registry")
    try:
        from .. import persistence as _persistence
        _persistence.record_ledger_events([{
            "type": "trait_accepted", "source": "api_manual",
            "trait": definition.name,
            "payload": {"reason": req.reason},
            "provenance": {"governance": "explicit acceptance via API"}}])
    except Exception:  # noqa: BLE001
        pass
    return definition.to_dict()


@router.post("/traits/merge")
def merge_traits(req: MergeTraitsRequest) -> dict[str, Any]:
    """Governed merge trigger (PPIL 1.4).

    Merges an external registry projection (or the current API
    registry when none is supplied) into the canonical trait ledger:
    base = ledger replay at the last merge snapshot, sides = current
    ledger projection vs the submitted registry. Conflicts are
    recorded, never auto-resolved. Requires PPIL_DATA_DIR persistence
    (the ledger); 409 when the ledger is not enabled."""
    from .. import persistence as _persistence
    from ..models.trait_registry import TraitRegistry
    ledger = _persistence.get_ledger()
    if ledger is None:
        raise HTTPException(
            409, "trait ledger not enabled (PPIL_DATA_DIR unset); "
                 "governed merge requires persistence")
    canonical = ledger.replay()
    if req.registry is not None:
        try:
            external = TraitRegistry.from_dict(req.registry)
        except Exception as exc:
            raise HTTPException(422, f"invalid registry payload: {exc}")
    else:
        external = TraitRegistry.from_dict(REGISTRY.to_dict())
    # Base: projection at the last merge_applied snapshot, else the
    # empty-emergent registry (first governed merge).
    base = TraitRegistry()
    for event in reversed(ledger.events):
        if event["type"] == "merge_applied":
            base = ledger.replay(upto_seq=event["seq"])
            break
    merged, conflicts = ledger.apply_governed_merge(
        base, canonical, external, context=req.context)
    REGISTRY.load_dict(merged.to_dict())
    return {
        "merged_traits": len(merged.all_traits()),
        "conflicts": conflicts,
        "pending_conflicts": ledger.pending_conflicts(),
        "ledger_version": ledger.version(),
        "classification": "evidence_derived_model_parameters_not_canon",
    }


@router.post("/traits/conflicts/resolve")
def resolve_trait_conflict(req: ResolveConflictRequest) -> dict[str, Any]:
    """Explicitly resolve a recorded merge conflict (governance)."""
    from .. import persistence as _persistence
    ledger = _persistence.get_ledger()
    if ledger is None:
        raise HTTPException(
            409, "trait ledger not enabled (PPIL_DATA_DIR unset)")
    if req.field not in ("locus_link", "description", "heritable"):
        raise HTTPException(422, f"field {req.field!r} is not resolvable")
    definition = REGISTRY.get(req.trait)
    if definition is None:
        raise HTTPException(
            404, f"no trait named {req.trait!r} in the registry")
    ledger.resolve_conflict(req.trait, req.field, req.chosen_value,
                            reason=req.reason)
    setattr(definition, req.field, req.chosen_value)
    return {"trait": definition.to_dict(),
            "pending_conflicts": ledger.pending_conflicts(),
            "ledger_version": ledger.version()}


@router.get("/chronotypes")
def get_chronotypes() -> dict[str, Any]:
    """Day/night chronotypes for all 151 Gen 1 species (PPIL 1.3),
    with provenance + confidence. Defined before /{species}."""
    from ...simulation.daynight import (
        all_chronotypes, chronotype_distribution)
    table = all_chronotypes()
    return {"count": len(table),
            "distribution": chronotype_distribution(),
            "chronotypes": {name: info.to_dict()
                            for name, info in sorted(table.items())},
            "classification":
                "evidence_derived_model_parameters_not_canon"}


@router.get("/chronotypes/{species}")
def get_species_chronotype(species: str) -> dict[str, Any]:
    from ...simulation.daynight import DayNightCycle, chronotype_for
    info = chronotype_for(species)
    cycle = DayNightCycle()
    # Activity drive sampled every 2 hours for client rendering.
    samples = []
    for hour in range(0, 24, 2):
        tick = int(((hour - cycle.start_hour) % 24) / 24
                   * cycle.cycle_ticks)
        phase = cycle.phase_at(tick)
        samples.append({
            "hour": hour, "phase": phase["phase"],
            "light_level": phase["light_level"],
            "activity_multiplier": round(
                cycle.activity_multiplier(info.chronotype, tick), 4)})
    return {**info.to_dict(), "activity_samples": samples}


@router.get("/{species}")
def get_species_personality(species: str) -> dict[str, Any]:
    _kernel_or_404(species)
    return species_profile(species)


@router.get("/{species}/kernel")
def get_species_kernel(species: str) -> dict[str, Any]:
    return _kernel_or_404(species).model_dump()


@router.post("/generate")
def generate(req: GenerateRequest) -> dict[str, Any]:
    _kernel_or_404(req.species)
    individuals = generate_individuals(req.species, req.seed, req.count)
    return {"species": req.species.lower(), "seed": req.seed,
            "count": len(individuals),
            "individuals": [i.model_dump() for i in individuals],
            "note": "Deterministic: same species+seed+index reproduces "
                    "the same individual."}


@router.post("/encounter")
def encounter(req: EncounterRequest) -> dict[str, Any]:
    if req.individual is not None:
        individual = req.individual
    elif req.species:
        _kernel_or_404(req.species)
        individual = generate_individual(req.species, req.seed, req.index)
    else:
        raise HTTPException(422, "provide either individual or species")
    result = respond_to_encounter(individual, req.encounter)
    updated = result["individual"]
    experience = None
    if req.outcome_valence is not None:
        # Ledger diff hook (PPIL 1.4): adaptation crystallization into
        # the API registry is governed vocabulary change — record it.
        _before = None
        try:
            from .. import persistence as _persistence
            if _persistence.get_ledger() is not None:
                from ..models.trait_registry import TraitRegistry
                _before = TraitRegistry.from_dict(REGISTRY.to_dict())
        except Exception:  # noqa: BLE001
            _before = None
        learned = record_experience(updated, req.encounter,
                                    result["response"], req.outcome_valence)
        if _before is not None:
            try:
                from .. import persistence as _persistence
                from ..models.trait_ledger import diff_registry_events
                _persistence.record_ledger_events(diff_registry_events(
                    _before, REGISTRY, source="world_experience",
                    context="api encounter experience"))
            except Exception:  # noqa: BLE001
                pass
        updated = learned["individual"]
        experience = {k: learned[k] for k in
                      ("response", "outcome_valence", "disposition_before",
                       "disposition_after", "relationship", "adaptation",
                       "traits_unchanged")}
        MEMORY.record(updated.individual_id,
                      {"encounter": req.encounter.model_dump(), **experience})
    return {"response": result["response"], "scores": result["scores"],
            "stimulus": result["stimulus"],
            "individual": updated.model_dump(), "experience": experience}


@router.post("/interpret")
def interpret_context(req: InterpretRequest) -> dict[str, Any]:
    _kernel_or_404(req.species)
    result = interpret(req.species.lower(), req.context, req.individual)
    MEMORY.record_interpretation({"species": req.species.lower(),
                                  "context": req.context, **result})
    return result
