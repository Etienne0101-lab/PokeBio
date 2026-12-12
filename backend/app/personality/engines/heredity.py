"""Hereditary personality transmission (PPIL 1.1).

Offspring personality = mid-parent core traits + seeded segregation
noise; emergent traits expressed by either parent are inherited with
expression probability scaled by parental values; a small seeded
mutation chance introduces a new candidate trait at low value. This is
the hereditary half of Stephen's directive: adaptation acquired in a
lifetime (experience crystallization, social learning) becomes
lineage-level adaptation when carriers reproduce and selection favours
them — Baldwin effect / genetic assimilation, modelled explicitly
rather than asserted.

M2 genome integration is read-only and duck-typed: when parental
genomes are supplied (objects with .loci["BOLD"].alleles[].symbol, or
equivalent dicts), expected offspring allele dosage at BOLD modulates
courage and boldness-linked emergent expression, and SOC dosage
modulates sociability and social emergent expression. Effect sizes
mirror M2's per-allele effects (BOLD/SOC +/-0.12 around base).
Genetics code is never imported or modified here.

Canonical evolution note: M3's evolve_organism_record operates on
organism record dicts with no personality hook, and M3 code is out of
scope for PPIL 1.1, so personality identity preservation across
canonical evolution is documented as a follow-up, not wired. The
IndividualPersonality itself (id, traits, emergent traits, parent_ids)
is evolution-agnostic and can be carried across unchanged by a caller.

Deterministic: same parents + seed + genomes reproduce the offspring.
"""
from __future__ import annotations

import random
from typing import Any

from ..models.trait_registry import REGISTRY, TraitRegistry, infer_locus_link
from ..models.traits import TRAITS, IndividualPersonality
from .generator import _clamp

SEGREGATION_SD = 0.05          # core-trait segregation noise
EMERGENT_SEGREGATION_SD = 0.05
ABSENT_PARENT_BASELINE = 0.3   # blended value contribution of a
                               # non-expressing parent
MUTATION_RATE = 0.02           # per offspring
MUTATION_VALUE = 0.3
# Plausible novel labels a mutation can introduce. Model labels, not
# canon; each is registered as a governed candidate when it occurs.
MUTATION_POOL = ("vigilant_scanning", "play_initiating",
                 "resource_guarding", "soothing_presence",
                 "route_remembering", "call_answering")
# M2 per-allele effect magnitude at BOLD/SOC (see genetics/models.py).
LOCUS_ALLELE_EFFECT = 0.12
EMERGENT_LOCUS_EFFECT = 0.08


def _allele_dosage(genome: Any, locus: str) -> float | None:
    """Uppercase-allele dosage (0..2) at a locus, duck-typed.

    Accepts an M2 Genome object, a dict dump of one, or a plain
    {locus: "Bb"} / {locus: ["B", "b"]} mapping. None if unavailable.
    """
    if genome is None:
        return None
    loci = genome.get("loci") if isinstance(genome, dict) \
        else getattr(genome, "loci", None)
    if loci is None:
        return None
    entry = loci.get(locus) if isinstance(loci, dict) else None
    if entry is None:
        return None
    if isinstance(entry, str):
        symbols = list(entry)
    elif isinstance(entry, (list, tuple)):
        symbols = [a.get("symbol") if isinstance(a, dict)
                   else getattr(a, "symbol", a) for a in entry]
    else:
        alleles = entry.get("alleles") if isinstance(entry, dict) \
            else getattr(entry, "alleles", None)
        if not alleles:
            return None
        symbols = [a.get("symbol") if isinstance(a, dict)
                   else getattr(a, "symbol", None) for a in alleles]
    symbols = [s for s in symbols if isinstance(s, str) and s]
    if not symbols:
        return None
    return float(sum(1 for s in symbols if s.isupper()))


def _expected_dosage(genome_a: Any, genome_b: Any,
                     locus: str) -> float | None:
    """Expected offspring dosage = mean parental dosage (each parent
    transmits one allele)."""
    dosages = [d for d in (_allele_dosage(genome_a, locus),
                           _allele_dosage(genome_b, locus))
               if d is not None]
    return sum(dosages) / len(dosages) if dosages else None


def inherit_personality(parent_a: IndividualPersonality,
                        parent_b: IndividualPersonality,
                        seed: int = 42,
                        genome_a: Any = None, genome_b: Any = None,
                        registry: TraitRegistry | None = None,
                        mutation_rate: float = MUTATION_RATE,
                        index: int = 0) -> IndividualPersonality:
    registry = registry if registry is not None else REGISTRY
    rng = random.Random(
        f"ppil-heredity:{parent_a.individual_id}:{parent_b.individual_id}"
        f":{seed}:{index}")
    species = parent_a.species

    bold_dosage = _expected_dosage(genome_a, genome_b, "BOLD")
    soc_dosage = _expected_dosage(genome_a, genome_b, "SOC")

    traits = {}
    for trait in TRAITS:
        mid = (parent_a.traits[trait] + parent_b.traits[trait]) / 2
        value = mid + rng.gauss(0.0, SEGREGATION_SD)
        if trait == "courage" and bold_dosage is not None:
            value += (bold_dosage - 1.0) * LOCUS_ALLELE_EFFECT
        if trait == "sociability" and soc_dosage is not None:
            value += (soc_dosage - 1.0) * LOCUS_ALLELE_EFFECT
        traits[trait] = _clamp(value)

    emergent: dict[str, float] = {}
    labels = sorted(set(parent_a.emergent_traits)
                    | set(parent_b.emergent_traits))
    for label in labels:
        values = [p.emergent_traits[label] for p in (parent_a, parent_b)
                  if label in p.emergent_traits]
        # Expression probability rises with parental expression:
        # one weakly-expressing parent ~0.55, two strong parents ~1.0.
        mean_value = sum(values) / len(values)
        p_express = 0.35 + 0.65 * mean_value
        if rng.random() >= p_express:
            continue
        blended = (sum(values)
                   + ABSENT_PARENT_BASELINE * (2 - len(values))) / 2
        value = blended + rng.gauss(0.0, EMERGENT_SEGREGATION_SD)
        definition = registry.get(label)
        locus = definition.locus_link if definition \
            else infer_locus_link(label)
        if locus == "BOLD" and bold_dosage is not None:
            value += (bold_dosage - 1.0) * EMERGENT_LOCUS_EFFECT
        if locus == "SOC" and soc_dosage is not None:
            value += (soc_dosage - 1.0) * EMERGENT_LOCUS_EFFECT
        emergent[label] = _clamp(value)

    if rng.random() < mutation_rate:
        pool = [m for m in MUTATION_POOL if m not in emergent]
        if pool:
            label = rng.choice(pool)
            emergent[label] = _clamp(
                MUTATION_VALUE + rng.gauss(0.0, EMERGENT_SEGREGATION_SD))
            registry.register_candidate(
                label, source="mutation",
                context=f"offspring of {parent_a.individual_id} x "
                        f"{parent_b.individual_id}",
                species=species)

    reactivity = _clamp((parent_a.reactivity + parent_b.reactivity) / 2
                        + rng.gauss(0.0, SEGREGATION_SD))
    recovery = _clamp((parent_a.recovery + parent_b.recovery) / 2
                      + rng.gauss(0.0, SEGREGATION_SD))
    temperament = {
        "reactivity": reactivity, "recovery": recovery,
        "attachment_capacity": _clamp(
            (float(parent_a.temperament.get("attachment_capacity", 0.5))
             + float(parent_b.temperament.get("attachment_capacity", 0.5)))
            / 2),
        "boldness": _clamp((traits["courage"] + traits["curiosity"]) / 2),
        "social_orientation": _clamp(
            (traits["sociability"] + traits["empathy"]
             + (1 - traits["independence"])) / 3),
        "classification": "inherited_temperament",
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
            0.5 * (1 - traits["sociability"])
            + 0.5 * (1 - traits["courage"])),
        "novel_environments": _clamp(
            0.5 * (1 - traits["curiosity"])
            + 0.5 * (1 - traits["adaptability"])),
        "confrontation": _clamp(
            0.5 * (1 - traits["aggression"])
            + 0.5 * (1 - traits["courage"])),
    }
    return IndividualPersonality(
        individual_id=f"{species}-offspring-{seed}-{index}-"
                      f"{parent_a.individual_id}x{parent_b.individual_id}",
        species=species, seed=seed, index=index, traits=traits,
        temperament=temperament, disposition=disposition,
        inhibition=inhibition, reactivity=reactivity, recovery=recovery,
        emergent_traits=emergent,
        parent_ids=[parent_a.individual_id, parent_b.individual_id])
