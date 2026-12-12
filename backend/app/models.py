"""POKÉBIO v1.0 — Pydantic models.

Canonical Pokémon data is kept strictly separate from biological
interpretation. Every interpreted field carries provenance and a
confidence classification: "direct" | "functional" | "speculative".
All physiology / behavior figures are analytical models, not measured
performance claims.
"""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Confidence(str, Enum):
    DIRECT = "direct"
    FUNCTIONAL = "functional"
    SPECULATIVE = "speculative"


class Provenance(BaseModel):
    source: str
    retrieved_at: str = Field(default_factory=utcnow_iso)
    classification: str = "canonical_fictional_data"
    license: Optional[str] = None
    url: Optional[str] = None


class CanonicalData(BaseModel):
    types: list[str] = Field(default_factory=list)
    height_m: Optional[float] = None
    weight_kg: Optional[float] = None
    abilities: list[str] = Field(default_factory=list)
    hidden_abilities: list[str] = Field(default_factory=list)
    base_stats: dict[str, int] = Field(default_factory=dict)
    moves: list[str] = Field(default_factory=list)
    habitat: Optional[str] = None
    growth_rate: Optional[str] = None
    gender_rate: Optional[int] = None
    flavor_text: Optional[str] = None
    sprite_url: Optional[str] = None  # PokéAPI URL only; artwork is NOT redistributed
    official_artwork_url: Optional[str] = None  # PokéAPI URL only; artwork is NOT redistributed
    artwork_urls: list[str] = Field(default_factory=list)  # official-artwork -> home -> front_default


class PokemonSpecies(BaseModel):
    name: str
    national_dex_number: int
    canonical_data: CanonicalData
    data_provenance: Provenance
    forms: list[str] = Field(default_factory=list)
    evolution_chain: list[str] = Field(default_factory=list)


class BiologicalOrganism(BaseModel):
    scientific_name: str
    common_name: Optional[str] = None
    taxonomic_group: Optional[str] = None
    trait_category: str = "physiology"
    trait_name: str
    description: str
    biological_functions: list[str] = Field(default_factory=list)
    source: str
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    license: Optional[str] = None


class AnalogueMapping(BaseModel):
    pokemon: str
    pokemon_characteristic: str
    analogue_organism: str
    analogue_trait: str
    classification: Confidence
    functional_similarity: float = Field(ge=0.0, le=1.0)
    physiological_similarity: float = Field(ge=0.0, le=1.0)
    morphological_similarity: float = Field(ge=0.0, le=1.0)
    behavioral_similarity: float = Field(ge=0.0, le=1.0)
    ecological_similarity: float = Field(ge=0.0, le=1.0)
    evidence_quality: float = Field(ge=0.0, le=1.0)
    score: Optional[float] = None
    evidence: str = ""
    source: str = ""
    # Honest-labelling fields for generated analogues (Gen 1 scale-up).
    # None on the original hand-seeded rows. provenance is "curated" or
    # "rule_based_inference"; confidence is "low" or "moderate".
    provenance: Optional[str] = None
    confidence: Optional[str] = None
    rationale: Optional[str] = None


class PhysiologyState(BaseModel):
    """All state variables are normalised to 0..1 unless noted."""
    energy: float = Field(default=0.8, ge=0.0, le=1.0)
    hunger: float = Field(default=0.3, ge=0.0, le=1.0)
    hydration: float = Field(default=0.8, ge=0.0, le=1.0)
    fatigue: float = Field(default=0.1, ge=0.0, le=1.0)
    stress: float = Field(default=0.1, ge=0.0, le=1.0)
    injury: float = Field(default=0.0, ge=0.0, le=1.0)
    temperature_c: float = 37.0
    thermal_stress: float = Field(default=0.0, ge=0.0, le=1.0)
    social_need: float = Field(default=0.3, ge=0.0, le=1.0)
    reproductive_drive: float = Field(default=0.1, ge=0.0, le=1.0)
    electrical_reserve: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    specialized_reserve: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    specialized_reserve_name: Optional[str] = None


class PhysiologyParams(BaseModel):
    basal_metabolic_cost: float = 0.01
    activity_cost: float = 0.05
    specialized_organ_cost: float = 0.0
    preferred_temp_c: float = 37.0
    temp_tolerance_c: float = 10.0
    water_loss_rate: float = 0.01
    recovery_rate: float = 0.05
    max_speed_ms: float = 5.0


class SpecializedOrgan(BaseModel):
    name: str
    description: str
    classification: Confidence
    energy_cost_per_use: float = 0.0
    recharge_rate: float = 0.0
    capacity: float = 1.0


class BehaviorNode(BaseModel):
    name: str
    type: str  # selector | priority_selector | utility_selector | action | condition
    children: list["BehaviorNode"] = Field(default_factory=list)
    description: Optional[str] = None
    energy_cost: float = 0.0
    duration_s: float = 0.0


BehaviorNode.model_rebuild()


class BehaviorRule(BaseModel):
    behavior: str
    trigger: str
    physiological_need: float = Field(ge=0.0, le=1.0)
    relevance: float = Field(ge=0.0, le=1.0)
    opportunity: float = Field(ge=0.0, le=1.0)
    preference: float = Field(ge=0.0, le=1.0)
    context_modifier: float = 1.0
    cost: float = 0.0
    risk: float = 0.0
    utility: Optional[float] = None


class Personality(BaseModel):
    boldness: float = Field(default=0.5, ge=0.0, le=1.0)
    curiosity: float = Field(default=0.5, ge=0.0, le=1.0)
    aggression: float = Field(default=0.5, ge=0.0, le=1.0)
    sociability: float = Field(default=0.5, ge=0.0, le=1.0)
    exploration: float = Field(default=0.5, ge=0.0, le=1.0)
    risk_tolerance: float = Field(default=0.5, ge=0.0, le=1.0)
    persistence: float = Field(default=0.5, ge=0.0, le=1.0)
    playfulness: float = Field(default=0.5, ge=0.0, le=1.0)
    stress_sensitivity: float = Field(default=0.5, ge=0.0, le=1.0)


class Habitat(BaseModel):
    id: Optional[str] = None
    name: str
    biome: str
    temperature_c: float = 20.0
    humidity: float = Field(default=0.5, ge=0.0, le=1.0)
    precipitation: float = Field(default=0.3, ge=0.0, le=1.0)
    wind_ms: float = 2.0
    light_level: float = Field(default=0.7, ge=0.0, le=1.0)
    water_available: float = Field(default=0.5, ge=0.0, le=1.0)
    food_available: float = Field(default=0.5, ge=0.0, le=1.0)
    shelter_available: float = Field(default=0.5, ge=0.0, le=1.0)
    vegetation_density: float = Field(default=0.5, ge=0.0, le=1.0)
    threats: list[str] = Field(default_factory=list)
    description: Optional[str] = None


class OrganismProfile(BaseModel):
    id: str
    pokemon: str
    version: int = 1
    canonical_data: CanonicalData
    data_provenance: Provenance
    analogues: list[AnalogueMapping] = Field(default_factory=list)
    physiology: PhysiologyState = Field(default_factory=PhysiologyState)
    physiology_params: PhysiologyParams = Field(default_factory=PhysiologyParams)
    specialized_organs: list[SpecializedOrgan] = Field(default_factory=list)
    behavior_tree: BehaviorNode
    behavior_rules: list[BehaviorRule] = Field(default_factory=list)
    personality: Personality = Field(default_factory=Personality)
    habitat: Habitat
    ecology: dict[str, Any] = Field(default_factory=dict)
    social_model: dict[str, Any] = Field(default_factory=dict)
    morphology: dict[str, Any] = Field(default_factory=dict)
    validation: Optional[dict[str, Any]] = None
    created_at: str = Field(default_factory=utcnow_iso)
    updated_at: str = Field(default_factory=utcnow_iso)


class SimulationConfig(BaseModel):
    habitat_id: Optional[str] = None
    habitat: Optional[Habitat] = None
    population: dict[str, int] = Field(default_factory=dict)  # species -> count
    steps: int = Field(default=100, ge=1, le=10000)
    seed: int = 42
    tick_rate: float = 1.0


class SimulationResult(BaseModel):
    id: str
    config: SimulationConfig
    steps_run: int
    metrics: dict[str, Any]
    events: list[dict[str, Any]] = Field(default_factory=list)
    final_states: list[dict[str, Any]] = Field(default_factory=list)
    deterministic: bool = True


class ValidationReport(BaseModel):
    organism: str
    scores: dict[str, float]
    overall: float
    warnings: list[str] = Field(default_factory=list)
    passed: bool = False
