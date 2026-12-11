"""POKÉBIO Evolutionary Intelligence — Milestone 1 data models.

Reproduction and Breeding only. Milestone 2 (synthetic genomes,
allele tracking) and Milestone 3 (population genetics, speciation)
are explicitly NOT in this module: there is no allele-frequency
state, no FST/divergence metric, and no emergent-variant generation
here. Inheritance in M1 is the v1.1 policy-genome recombination
(autopoiesis/lineage.py) plus recombined *physiology parameters*
(reproduction.inherit_params) — enough for an offspring's inherited
traits to measurably change how it functions.

Provenance discipline (spec §5): every datum carries a
classification — "canonical_fictional_data" for PokéAPI facts,
"direct" / "functional" / "speculative" for biological
interpretation. Nothing here is a claim about real Pokémon biology.

Milestone 2 note: inheritance is now the synthetic genotype
(reproduction.inherit_params, genotype path). The M1 average-±5%
physiology step was deleted in M2; OrganismDescriptor gained an
optional `ibd` field (pedigree IBD, coancestry = 2x kinship, on the
candidate descriptor) used by the compatibility engine alongside
the M1 policy-genome distance fallback.
"""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class OrganismDescriptor(BaseModel):
    """Minimal description of an organism for compatibility checks.

    Deliberately small: the compatibility engine must not need a live
    simulation agent — the same check runs in the sim, in the API,
    and in the Studio.
    """
    id: str = ""
    species: str
    sex: str = "unknown"  # male | female | genderless | unknown
    age_ticks: int = 0
    mature: bool = False
    energy: float = 0.8
    injury: float = 0.0
    reproductive_drive: float = 0.1
    genome_distance: Optional[float] = None  # policy-genome distance to the other parent
    ibd: Optional[float] = None  # pedigree IBD (coancestry, 2x kinship) to the other parent (M2)
    lineage_id: Optional[str] = None
    parent_lineage_ids: list[str] = Field(default_factory=list)
    temperature_c: float = 20.0
    temp_tolerance_c: float = 10.0
    shelter_available: float = 0.5


class CompatibilityResult(BaseModel):
    compatible: bool
    score: float = Field(default=0.0, ge=0.0, le=1.0)
    reasons: list[str] = Field(default_factory=list)
    blocks: list[str] = Field(default_factory=list)  # hard reasons for incompatibility
    classification: str = "functional"  # biological interpretation, not canonical fact
    ditto_involved: bool = False


class MateScore(BaseModel):
    candidate_id: str
    species: str
    utility: float
    components: dict[str, float] = Field(default_factory=dict)
    compatible: bool = True
    reasons: list[str] = Field(default_factory=list)


class DevelopmentRecord(BaseModel):
    """One offspring's developmental trajectory.

    Stages are driven by age and by physiology, never by a wall-clock
    timer: the record only advances when the simulation ticks it.
    """
    offspring_id: str
    species: str
    stage: str = "fertilization"  # fertilization|embryonic|incubation|hatching|juvenile|subadult|adult|senescent
    stage_age_ticks: int = 0
    total_age_ticks: int = 0
    parents: list[str] = Field(default_factory=list)
    lineage_id: str = ""
    seed: int = 42
    sex: str = "unknown"
    nest_site: Optional[dict[str, Any]] = None
    care: Optional[dict[str, Any]] = None
    events: list[dict[str, Any]] = Field(default_factory=list)
    classification: str = "speculative"


class ParentalCareRecord(BaseModel):
    """Care given by parent(s) to one offspring.

    Feeding / protection are physiological transfers; social learning
    is a *learned* weight table, stored separately from the inherited
    genome and never conflated with genetics.
    """
    offspring_id: str
    parent_ids: list[str] = Field(default_factory=list)
    care_level: float = Field(default=0.5, ge=0.0, le=1.0)
    feedings: int = 0
    energy_transferred: float = 0.0
    protections: int = 0
    learned_weights: dict[str, float] = Field(default_factory=dict)
    active: bool = True


class BreedingEvent(BaseModel):
    event_id: str
    type: str  # pairing|fertilization|hatching|maturation|birth
    step: int
    seed: int
    parent_ids: list[str] = Field(default_factory=list)
    offspring_id: Optional[str] = None
    species: str = ""
    details: dict[str, Any] = Field(default_factory=dict)
    classification: str = "speculative"


class SpeciesReproductionRow(BaseModel):
    """Curated reference row for one benchmark species (seed_data.py).

    These are reference values for the analytical model, assembled
    from the cited sources — NOT measured Pokémon biology.
    """
    species: str
    reproductive_strategy: str  # sexual | asexual | hermaphroditic
    mating_system: str  # monogamy | polygyny | polyandry | promiscuity
    maturation_ticks: int
    lifespan_ticks: int
    offspring_per_breeding: int
    incubation_ticks: int
    parental_care: str  # none | low | moderate | high
    nest_type: Optional[str] = None
    egg_group: list[str] = Field(default_factory=list)
    sex_ratio_male: Optional[float] = None  # None = unknown / canonical gender_rate absent
    sources: list[str] = Field(default_factory=list)
    classification: str = "speculative"
