"""Individual personality generation.

Hierarchy: species kernel baseline + species-dependent trait
distribution (kernel.trait_sd, Gaussian) + seeded individual variation.
Deterministic: the same (species, seed, index) always reproduces the
same individual, so a restarted simulation keeps its personalities.
Developmental/experience influences layer on afterwards via
experience_learning — they never rewrite the generated traits.
"""
from __future__ import annotations

import random

from ..models.traits import TRAITS, IndividualPersonality
from ..synthesis.kernels import get_kernel


def _clamp(v: float, lo: float = 0.02, hi: float = 0.98) -> float:
    return round(max(lo, min(hi, v)), 4)


def generate_individual(species: str, seed: int = 42,
                        index: int = 0) -> IndividualPersonality:
    kernel = get_kernel(species)
    if kernel is None:
        raise ValueError(f"no personality kernel for species {species!r} "
                         f"(PPIL 1.0 covers the 10 benchmark species)")
    rng = random.Random(f"ppil:{kernel.species}:{seed}:{index}")
    traits = {t: _clamp(rng.gauss(kernel.baseline_traits[t], kernel.trait_sd))
              for t in TRAITS}
    emo = kernel.emotional_characteristics
    reactivity = _clamp(rng.gauss(emo.reactivity, 0.10))
    recovery = _clamp(rng.gauss(emo.recovery, 0.10))
    attachment = _clamp(rng.gauss(emo.attachment, 0.10))
    # Persistent temperament: a stable summary of the generated individual.
    temperament = {
        "reactivity": reactivity, "recovery": recovery,
        "attachment_capacity": attachment,
        "boldness": _clamp((traits["courage"] + traits["curiosity"]) / 2),
        "social_orientation": _clamp(
            (traits["sociability"] + traits["empathy"]
             + (1 - traits["independence"])) / 3),
        "classification": "persistent_generated_temperament",
    }
    disposition = {
        "approach_tendency": _clamp(
            0.35 * traits["sociability"] + 0.35 * traits["curiosity"]
            + 0.30 * traits["courage"]),
        "social_openness": _clamp(
            0.6 * traits["sociability"] + 0.4 * (1 - traits["independence"])),
        "exploration_tendency": _clamp(
            0.6 * traits["curiosity"] + 0.4 * traits["adaptability"]),
        "defensiveness": _clamp(
            0.5 * traits["aggression"] + 0.5 * (1 - traits["courage"])),
    }
    inhibition = {
        "unfamiliar_organisms": _clamp(
            0.5 * (1 - traits["sociability"]) + 0.5 * (1 - traits["courage"])),
        "novel_environments": _clamp(
            0.5 * (1 - traits["curiosity"]) + 0.5 * (1 - traits["adaptability"])),
        "confrontation": _clamp(
            0.5 * (1 - traits["aggression"]) + 0.5 * (1 - traits["courage"])),
    }
    return IndividualPersonality(
        individual_id=f"{kernel.species}-{seed}-{index}",
        species=kernel.species, seed=seed, index=index, traits=traits,
        temperament=temperament, disposition=disposition,
        inhibition=inhibition, reactivity=reactivity, recovery=recovery)


def generate_individuals(species: str, seed: int = 42,
                         count: int = 5) -> list[IndividualPersonality]:
    if not 1 <= count <= 100:
        raise ValueError("count must be 1..100")
    return [generate_individual(species, seed, i) for i in range(count)]
