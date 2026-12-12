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
from ..synthesis.kernels import SPECIES, get_kernel, species_profile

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


def _kernel_or_404(species: str):
    kernel = get_kernel(species)
    if kernel is None:
        raise HTTPException(
            404, f"no personality kernel for {species!r}; "
                 f"PPIL covers the {len(SPECIES)} Gen 1 species")
    return kernel


@router.get("")
def personality_info() -> dict[str, Any]:
    return {
        "module": "personality",
        "milestone": "PPIL 1.2 — Personality Intelligence Layer "
                     "(151 species, adaptive & hereditary behaviour, "
                     "persistence)",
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
    Defined before /{species} so "traits" is not read as a species."""
    return REGISTRY.to_dict()


@router.post("/traits/accept")
def accept_trait(req: AcceptTraitRequest) -> dict[str, Any]:
    """Explicitly promote an emergent candidate to accepted."""
    definition = REGISTRY.accept_trait(req.name, reason=req.reason)
    if definition is None:
        raise HTTPException(
            404, f"no trait candidate named {req.name!r} in the registry")
    return definition.to_dict()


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
        learned = record_experience(updated, req.encounter,
                                    result["response"], req.outcome_valence)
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
