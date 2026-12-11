"""POKÉBIO v1.1 Autopoiesis — data models.

Autopoiesis is the self-maintaining, self-modifying layer on top of the
v1.0 physiology/behavior core: an organism's *policy genome* (utility
weights, behavior costs, personality) can mutate, be selected for in a
shadow simulation, and be inherited by offspring — all as validated
DATA. Nothing here executes code, generates code, or runs code.
Mutations are JSON patches; selection is a measured fitness comparison;
lineage is versioned provenance.
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class Phase(str, Enum):
    INITIALIZE = "initialize"
    GROW = "grow"
    MATURE = "mature"
    MUTATE = "mutate"
    REPRODUCE = "reproduce"
    DORMANCY = "dormancy"
    RECYCLE = "recycle"


PHASES: list[str] = [p.value for p in Phase]

# Hard caps (v1.1 safety rules — see docs/AUTOPOIESIS.md).
MAX_MUTATIONS_PER_ORGANISM = 5
REPRO_COOLDOWN_TICKS = 50
MATURITY_TICKS = 40
MUTATION_INTERVAL_TICKS = 25
MAX_POPULATION_MULTIPLIER = 2.0
FITNESS_ADOPTION_MARGIN = 0.01


class PolicyGenome(BaseModel):
    """The mutable behavioral policy of one organism.

    utility_weights: per-behavior multiplier on the behavior rule's
    preference (0.5..2.0; 1.0 = species baseline).
    behavior_costs: per-behavior additive cost delta (-0.05..+0.05).
    personality: overrides for Personality fields (0..1).
    All values are bounded; a genome is data, never code.
    """
    utility_weights: dict[str, float] = Field(default_factory=dict)
    behavior_costs: dict[str, float] = Field(default_factory=dict)
    personality: dict[str, float] = Field(default_factory=dict)

    def weight(self, behavior: str) -> float:
        return self.utility_weights.get(behavior, 1.0)

    def cost_delta(self, behavior: str) -> float:
        return self.behavior_costs.get(behavior, 0.0)

    def model_copy_with(self, **kw: Any) -> "PolicyGenome":
        data = self.model_dump()
        data.update(kw)
        return PolicyGenome(**data)


class MutationPatch(BaseModel):
    """One atomic change to a policy genome. Validated before use."""
    target: str  # "utility_weights" | "behavior_costs" | "personality"
    key: str     # behavior name or personality trait
    delta: float
    reason: str = ""

    def apply_to(self, genome: PolicyGenome) -> PolicyGenome:
        g = genome.model_copy(deep=True)
        table = {"utility_weights": g.utility_weights,
                 "behavior_costs": g.behavior_costs,
                 "personality": g.personality}[self.target]
        table[self.key] = table.get(self.key, _default_for(self.target, self.key)) + self.delta
        # Clamp to the legal bounds for the target.
        if self.target == "utility_weights":
            table[self.key] = max(0.5, min(2.0, table[self.key]))
        elif self.target == "behavior_costs":
            table[self.key] = max(-0.05, min(0.05, table[self.key]))
        else:
            table[self.key] = max(0.0, min(1.0, table[self.key]))
        return g


def _default_for(target: str, key: str) -> float:
    if target == "utility_weights":
        return 1.0
    return 0.0


class MutationProposal(BaseModel):
    id: str
    organism_id: str
    lineage_id: str
    patch: MutationPatch
    source: str = "rule_based"  # "rule_based" | "ai"
    status: str = "proposed"    # proposed | adopted | rejected | rolled_back
    classification: str = "speculative"
    created_step: int = 0
    fitness: Optional[dict[str, Any]] = None
    fitness_delta: Optional[float] = None
    reason: str = ""
    plausibility_after: Optional[float] = None


class PhaseTransition(BaseModel):
    phase: str
    step: int
    reason: str


class LifecycleState(BaseModel):
    organism_id: str
    species: str
    phase: str = Phase.INITIALIZE.value
    age_ticks: int = 0
    entered_step: int = 0
    history: list[PhaseTransition] = Field(default_factory=list)
    dormancy_ticks: int = 0
    mutations_proposed: int = 0
    mutations_adopted: int = 0
    mutations_rejected: int = 0
    offspring: int = 0
    recycled_biomass_kg: float = 0.0
    last_repro_step: int = -10**9

    def record(self, phase: str, step: int, reason: str) -> None:
        self.phase = phase
        self.entered_step = step
        self.history.append(PhaseTransition(phase=phase, step=step, reason=reason))


class LineageRecord(BaseModel):
    lineage_id: str
    organism_id: str
    species: str
    parent_lineage_id: Optional[str] = None
    generation: int = 0
    genome: PolicyGenome = Field(default_factory=PolicyGenome)
    genome_snapshots: list[dict[str, Any]] = Field(default_factory=list)
    mutation_ids: list[str] = Field(default_factory=list)
    children: list[str] = Field(default_factory=list)
    created_step: int = 0


class AutopoiesisStats(BaseModel):
    organisms_tracked: int = 0
    mutations_proposed: int = 0
    mutations_adopted: int = 0
    mutations_rejected: int = 0
    mutations_rolled_back: int = 0
    offspring_produced: int = 0
    dormancy_ticks: int = 0
    recycled_biomass_kg: float = 0.0
    lineages: int = 0
