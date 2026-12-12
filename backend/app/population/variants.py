"""Emergent variants (M3, variants.py): the bounded variant path.

A variant is a named, seeded perturbation of ONE existing locus
effect for ONE allele copy, drawn from a fixed documented range
(+-20% of that allele copy's standard contribution). It is
adopted ONLY through the normal birth pipeline: the population
run harness applies it to a newborn's genotype (and re-derives
that newborn's physiology from the variant genome) before the
newborn's first tick, so the organism lives its whole life with
the variant genome, and the variant is then inherited by ordinary
Mendelian segregation like any other allele copy.

Budget: VARIANT_BUDGET_PER_RUN introductions per run, counted
separately from the v1.1 mutation budget and the M2 locus
mutation rate. A variant never enters a canonical chain; a
canonical evolution never creates a variant. A variant allele
whose symbol is later flipped by a locus mutation loses its
override (the variant was tied to that symbol — see
genetics/genome.py _maybe_mutate).
"""
from __future__ import annotations

import random
import uuid

from ..genetics.models import LOCI, BirthRecord
from ..genetics.traits import _allele_effect
from .models import VariantRecord

# Fixed documented range: a variant perturbs an allele copy's
# standard contribution by at most +-20%. The range is a design
# constant, not a tunable per run.
VARIANT_EFFECT_RANGE = 0.20
# Separately counted budget: at most this many variant
# introductions per run.
VARIANT_BUDGET_PER_RUN = 5


def propose_variant(genome, locus: str, rng: random.Random,
                    organism_id: str, generation: int) -> VariantRecord | None:
    """Propose one bounded variant for one allele copy of `locus`
    in `genome`. Picks uniformly among the allele copies with a
    nonzero standard contribution (a zero-effect copy cannot be
    perturbed multiplicatively); returns None when neither copy
    carries a nonzero effect. Does NOT apply it — apply_variant()
    does that, so a proposal can be inspected before adoption.
    """
    if locus not in LOCI:
        return None
    lg = genome.loci[locus]
    candidates = []
    for idx, allele in enumerate(lg.alleles):
        partner = lg.alleles[1 - idx].symbol
        standard = _allele_effect(locus, allele, partner)
        if allele.effect_override is None and standard != 0.0:
            candidates.append((idx, allele, standard))
    if not candidates:
        return None
    idx, allele, standard = candidates[rng.randrange(len(candidates))]
    factor = 1.0 + rng.uniform(-VARIANT_EFFECT_RANGE, VARIANT_EFFECT_RANGE)
    # Keep the perturbation meaningful: never land within 1% of 1.0.
    if abs(factor - 1.0) < 0.01:
        factor = 1.0 + (0.05 if factor >= 1.0 else -0.05)
    variant_effect = round(standard * factor, 4)
    return VariantRecord(
        variant_id=f"var_{uuid.uuid4().hex[:8]}",
        locus=locus, organism_id=organism_id, generation=generation,
        standard_effect=round(standard, 4),
        variant_effect=variant_effect, allele_symbol=allele.symbol)


def apply_variant(genome, record: VariantRecord) -> bool:
    """Apply a proposed variant to `genome` in place: set the
    effect_override on one matching allele copy. Returns True
    when applied."""
    lg = genome.loci[record.locus]
    for allele in lg.alleles:
        if (allele.symbol == record.allele_symbol
                and allele.effect_override is None):
            allele.effect_override = record.variant_effect
            return True
    return False


def apply_variant_to_birth(agent, record: BirthRecord,
                           rng: random.Random,
                           budget_remaining: int) -> VariantRecord | None:
    """Introduce one variant into a newborn (population harness
    entry point). The newborn's genotype is the one the sim just
    recorded; the variant is applied to that genome and the
    newborn's physiology + pedigree trait values are re-derived
    from the variant genome before its first tick.

    `agent` is the live EcosystemModel Agent; `record` is its
    BirthRecord (its genotype object is the same object as the
    agent's synth_genome). Returns the VariantRecord, or None
    when the budget is exhausted or no copy can carry a variant.
    """
    if budget_remaining <= 0 or agent.synth_genome is None:
        return None
    locus = LOCI[rng.randrange(len(LOCI))]
    variant = propose_variant(agent.synth_genome, locus, rng,
                              agent.id, record.generation)
    if variant is None:
        return None
    if not apply_variant(agent.synth_genome, variant):
        return None
    # Re-derive the newborn's physiology from the variant genome.
    from ..genetics import traits as _traits
    from ..evolution import development as _dev
    base_pers = (agent.profile.personality.boldness
                 if agent.profile.personality is not None else 0.5)
    mapped, personality, _trace = _traits.map_genome_to_params(
        agent.synth_genome, agent.profile.physiology_params, base_pers)
    agent.base_params = mapped
    agent.params = _dev.apply_stage_scaling(mapped, agent.dev_stage)
    if agent.genome is not None:
        agent.genome.personality.update(personality)
    # Re-derive the pedigree trait values (genetic + measured) from
    # the variant genome, so every downstream measurement sees the
    # variant genome, not the pre-variant one.
    record.trait_values = _traits.trait_values(
        agent.synth_genome, agent.profile.physiology_params, base_pers)
    from ..genetics.environment import measured_trait_values as _measured
    measured, dev = _measured(record.trait_values, record.seed,
                              record.organism_id)
    record.env_deviation = dev
    record.measured_trait_values = measured
    record.mutation_events.append(
        {"event_id": variant.variant_id, "locus": variant.locus,
         "kind": "emergent_variant",
         "from": variant.standard_effect, "to": variant.variant_effect,
         "organism_id": agent.id})
    return variant
