"""Core PPIL data models.

Traits are continuous 0..1 model parameters with provenance and
confidence — never established canon. Temperament (persistent),
disposition (current tendency), mood (temporary, decaying), learned
preferences, attachment, behavioral inhibition, and emotional
reactivity/recovery are modelled separately on purpose: a courageous
individual can be temporarily fearful without its courage changing.
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator

TRAITS = ("sociability", "curiosity", "courage", "aggression", "playfulness",
          "independence", "empathy", "adaptability", "persistence")
EMOTIONS = ("happiness", "fear", "excitement", "frustration", "curiosity",
            "trust", "affection", "anxiety", "anger", "sadness",
            "contentment", "surprise")
RESPONSES = ("retreat", "observe_from_distance", "cautious_assess",
             "playful_approach", "approach", "enthusiastic_investigate",
             "defensive_display")


def _unit(v: float) -> float:
    return max(0.0, min(1.0, float(v)))


class EvidenceRecord(BaseModel):
    """One structured personality observation. Conflicting portrayals are
    preserved as separate records; they are never averaged into fake canon.
    Observations are factual paraphrases + source references only — no
    copied dialogue, scripts, or manga text."""
    id: str
    species: str
    trait: str
    observation: str
    source_type: str            # pokedex | game_data | repo_benchmark | inference
    source: str
    evidence_type: str          # described_behavior | game_mechanic | inference
    confidence: float = Field(ge=0.0, le=1.0)
    scope: str = "species"      # species | individual_character
    species_generalization: bool = True
    provenance: str = ""
    license_status: str = "reference_only_paraphrased"

    @field_validator("trait")
    @classmethod
    def _trait_known(cls, v: str) -> str:
        if v not in TRAITS and v not in ("reactivity", "recovery", "attachment"):
            raise ValueError(f"unknown trait {v!r}")
        return v


class EmotionalCharacteristics(BaseModel):
    reactivity: float = Field(ge=0.0, le=1.0)
    recovery: float = Field(ge=0.0, le=1.0)
    attachment: float = Field(ge=0.0, le=1.0)


class PersonalityKernel(BaseModel):
    """Compact precomputed species personality package. Values are
    evidence-derived model parameters (see evidence_ids), not canon."""
    species: str
    baseline_traits: dict[str, float]
    trait_sd: float = Field(default=0.14, ge=0.01, le=0.4)
    behavioral_tendencies: list[str] = []
    social_preferences: dict[str, str] = {}
    emotional_characteristics: EmotionalCharacteristics
    confidence: float = Field(ge=0.0, le=1.0)
    evidence_coverage: float = Field(ge=0.0, le=1.0)
    evidence_ids: list[str] = []
    classification: str = "evidence_derived_model_parameters_not_canon"

    @field_validator("baseline_traits")
    @classmethod
    def _all_traits(cls, v: dict[str, float]) -> dict[str, float]:
        missing = [t for t in TRAITS if t not in v]
        if missing:
            raise ValueError(f"kernel missing traits {missing}")
        return {t: _unit(v[t]) for t in TRAITS}


class EmotionalState(BaseModel):
    """Temporary mood: intensities 0..1, decaying toward baseline."""
    intensities: dict[str, float] = Field(
        default_factory=lambda: {e: (0.3 if e == "contentment" else 0.0)
                                 for e in EMOTIONS})

    @field_validator("intensities")
    @classmethod
    def _fill(cls, v: dict[str, float]) -> dict[str, float]:
        return {e: _unit(v.get(e, 0.3 if e == "contentment" else 0.0))
                for e in EMOTIONS}

    def get(self, emotion: str) -> float:
        return self.intensities.get(emotion, 0.0)


class Relationship(BaseModel):
    target_id: str
    familiarity: float = Field(default=0.0, ge=0.0, le=1.0)
    attachment: float = Field(default=0.0, ge=0.0, le=1.0)
    trust: float = Field(default=0.5, ge=0.0, le=1.0)
    valence: float = Field(default=0.0, ge=-1.0, le=1.0)
    encounters: int = 0


class IndividualPersonality(BaseModel):
    individual_id: str
    species: str
    seed: int
    index: int = 0
    traits: dict[str, float]
    # Persistent temperament: derived at generation, does not drift with mood.
    temperament: dict[str, Any] = {}
    # Current tendency: drifts slowly with experience.
    disposition: dict[str, float] = Field(default_factory=lambda: {
        "approach_tendency": 0.5, "social_openness": 0.5,
        "exploration_tendency": 0.5, "defensiveness": 0.5})
    mood: EmotionalState = Field(default_factory=EmotionalState)
    preferences: dict[str, float] = {}        # learned, -1..1 per category
    attachments: dict[str, Relationship] = {}
    inhibition: dict[str, float] = Field(default_factory=lambda: {
        "unfamiliar_organisms": 0.5, "novel_environments": 0.5,
        "confrontation": 0.5})
    reactivity: float = Field(default=0.5, ge=0.0, le=1.0)
    recovery: float = Field(default=0.5, ge=0.0, le=1.0)
    experience_count: int = 0
    # PPIL 1.1 — adaptive & hereditary behaviour. Emergent traits are
    # governed-vocabulary labels (see models/trait_registry.py) this
    # individual expresses, 0..1. Acquired via experience crystallization
    # or social learning, inherited from parents, or expressed at
    # generation when accepted for the species. Core `traits` above are
    # never rewritten by any of those paths.
    emergent_traits: dict[str, float] = {}
    # Accumulated adaptation pressure per emergent-trait label; crossing
    # the crystallization threshold converts pressure into expression.
    adaptation_pressure: dict[str, float] = {}
    # Lineage: parent individual_ids when produced by heredity.
    parent_ids: list[str] = []

    @field_validator("emergent_traits", "adaptation_pressure")
    @classmethod
    def _unit_values(cls, v: dict[str, float]) -> dict[str, float]:
        return {k: _unit(val) for k, val in v.items()}

    @field_validator("traits")
    @classmethod
    def _all_traits(cls, v: dict[str, float]) -> dict[str, float]:
        missing = [t for t in TRAITS if t not in v]
        if missing:
            raise ValueError(f"individual missing traits {missing}")
        return {t: _unit(v[t]) for t in TRAITS}


class Encounter(BaseModel):
    kind: str = "unfamiliar_organism"
    target_id: str | None = None
    target_species: str | None = None
    familiarity: float = Field(default=0.0, ge=0.0, le=1.0)
    threat_level: float = Field(default=0.2, ge=0.0, le=1.0)
    novelty: float = Field(default=0.8, ge=0.0, le=1.0)
    social: bool = True
    description: str = ""
