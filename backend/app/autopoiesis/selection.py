"""Shadow-simulation fitness evaluation (selection).

A proposed mutation is adopted ONLY if it measurably improves fitness.
The test is a head-to-head shadow run: two identical, seeded, small
ecosystems — one with the control genome, one with the mutated genome —
run faster than real time with the same seed. Fitness is a weighted
combination of four MEASURED quantities (no invented success rates):

  survival            fraction of agents alive at the end
  energy_balance      mean population energy across the run
  foraging_efficiency fraction of ticks where mean energy rose
  reproductive_drive  mean reproductive drive at the end (proxy for
                      reproductive success; shadow sims do not reproduce)

Adoption requires fitness(mutant) > fitness(control) + margin. A tie or
a regression is a rejection, logged with the measured numbers and the
reason. Deterministic: same seed + same inputs => same verdict.
"""
from __future__ import annotations

import random
from typing import Any

from ..models import Habitat, OrganismProfile
from ..simulation.ecosystem import EcosystemModel
from .models import FITNESS_ADOPTION_MARGIN, MutationPatch, PolicyGenome
from .mutation_engine import apply_genome_to_profile

SHADOW_STEPS = 60
SHADOW_POPULATION = 4

FITNESS_WEIGHTS = {"survival": 0.40, "energy_balance": 0.30,
                   "foraging_efficiency": 0.20, "reproductive_drive": 0.10}

# Deterministic cache: same inputs => same measured verdict.
_EVAL_CACHE: dict[str, dict[str, Any]] = {}


def clear_cache() -> None:
    _EVAL_CACHE.clear()


def _shadow_habitat() -> Habitat:
    """Food-scarce temperate forest: foraging behavior must earn its keep,
    so a genome that forages better shows up in the numbers."""
    return Habitat(id="shadow", name="Shadow test habitat", biome="temperate_forest",
                   temperature_c=18.0, humidity=0.6, precipitation=0.3,
                   wind_ms=2.0, light_level=0.7, water_available=0.5,
                   food_available=0.6, shelter_available=0.5,
                   vegetation_density=0.6)


def _fitness(result: dict[str, Any]) -> dict[str, float]:
    history = result["metrics_history"]
    finals = result["final_states"]
    alive = [f for f in finals if f["alive"]]
    survival = len(alive) / max(len(finals), 1)
    energy_balance = (sum(m["avg_energy"] for m in history) / len(history)) if history else 0.0
    gains = 0
    for prev, cur in zip(history, history[1:]):
        if cur["avg_energy"] > prev["avg_energy"]:
            gains += 1
    foraging = gains / max(len(history) - 1, 1)
    repro = (sum(f["physiology"]["reproductive_drive"] for f in alive) / len(alive)) if alive else 0.0
    parts = {"survival": round(survival, 4),
             "energy_balance": round(energy_balance, 4),
             "foraging_efficiency": round(foraging, 4),
             "reproductive_drive": round(repro, 4)}
    total = sum(FITNESS_WEIGHTS[k] * v for k, v in parts.items())
    parts["total"] = round(total, 4)
    return parts


def evaluate_mutation(profile: OrganismProfile, genome: PolicyGenome,
                      patch: MutationPatch, steps: int = SHADOW_STEPS,
                      seed: int = 42) -> dict[str, Any]:
    """Run control vs mutant shadow sims and return the measured verdict.

    Results are cached on (species, genome, patch, steps, seed): the
    verdict is a pure function of those inputs, so identical proposals
    from different agents of one species reuse the same measured result
    instead of re-running the shadow sims.
    """
    import copy
    import json
    key = json.dumps({"species": profile.pokemon, "genome": genome.model_dump(),
                      "patch": patch.model_dump(), "steps": steps, "seed": seed},
                     sort_keys=True)
    if key in _EVAL_CACHE:
        return copy.deepcopy(_EVAL_CACHE[key])
    result = _evaluate_uncached(profile, genome, patch, steps=steps, seed=seed)
    _EVAL_CACHE[key] = copy.deepcopy(result)
    return result


def _evaluate_uncached(profile: OrganismProfile, genome: PolicyGenome,
                       patch: MutationPatch, steps: int = SHADOW_STEPS,
                       seed: int = 42) -> dict[str, Any]:
    species = profile.pokemon
    habitat = _shadow_habitat()
    control_profile = apply_genome_to_profile(profile, genome)
    mutant_profile = apply_genome_to_profile(profile, patch.apply_to(genome))
    control = EcosystemModel(
        {species: control_profile}, habitat, {species: SHADOW_POPULATION},
        seed=seed, genome_effects=True).run(steps)
    mutant = EcosystemModel(
        {species: mutant_profile}, habitat, {species: SHADOW_POPULATION},
        seed=seed, genome_effects=True).run(steps)
    fc, fm = _fitness(control), _fitness(mutant)
    delta = round(fm["total"] - fc["total"], 4)
    adopted = delta > FITNESS_ADOPTION_MARGIN
    return {
        "control": fc, "mutant": fm, "fitness_delta": delta,
        "margin": FITNESS_ADOPTION_MARGIN, "adopted": adopted,
        "steps": steps, "seed": seed, "population": SHADOW_POPULATION,
        "reason": ("measured fitness improvement "
                   f"{fm['total']:.4f} vs {fc['total']:.4f} (delta {delta:+.4f})"
                   if adopted else
                   "no measured fitness improvement "
                   f"(delta {delta:+.4f}, margin {FITNESS_ADOPTION_MARGIN})"),
        "note": "Shadow simulation: seeded, deterministic, genome effects on; "
                "reproductive drive is a proxy — shadow sims do not reproduce.",
    }


def random_mutation(rng: random.Random, reason: str = "") -> MutationPatch:
    """One seeded random genome mutation (used for offspring inheritance)."""
    from .mutation_engine import KNOWN_BEHAVIORS
    behavior = rng.choice(KNOWN_BEHAVIORS)
    delta = rng.choice([-0.25, -0.15, 0.15, 0.25])
    return MutationPatch(target="utility_weights", key=behavior, delta=delta,
                         reason=reason or f"inherited variation on {behavior}")
