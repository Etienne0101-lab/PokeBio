"""Synthetic genome construction, segregation, and locus mutation.

Mendelian segregation, seeded: each parent contributes one allele
per locus, chosen 50/50, independently per locus — no linkage in M2
(independent assortment only; linkage is a named M3 extension).
Mutation at a locus flips one allele symbol at 1e-3 per allele per
birth, recorded as an event with before/after alleles. No new allele
symbols are created in M2.

Determinism: every draw comes from the caller's seeded RNG, so the
same seed + config gives identical genotypes.
"""
from __future__ import annotations

import random
import uuid
from typing import Any

from .models import (
    LOCI, LOCUS_ALLELES, LOCUS_MUTATION_RATE, Allele, LocusGenotype,
    SyntheticGenome,
)
from .seed_data import allele_frequency


def _draw_allele(locus: str, rng: random.Random, p_upper: float,
                 origin: str, haplotype: int) -> Allele:
    upper, lower = LOCUS_ALLELES[locus]
    symbol = upper if rng.random() < p_upper else lower
    return Allele(symbol=symbol, origin=origin, haplotype=haplotype)


def founder_genotype(species: str, rng: random.Random,
                     organism_id: str = "", seed: int = 42) -> SyntheticGenome:
    """Draw a founder genome from the per-species allele-frequency
    table (seed_data). Each locus draws two independent alleles;
    origin is 'founder' — founders have no parents to trace to."""
    loci: dict[str, LocusGenotype] = {}
    for locus in LOCI:
        p = allele_frequency(species, locus)
        loci[locus] = LocusGenotype(
            locus=locus,
            alleles=(_draw_allele(locus, rng, p, "founder", 0),
                     _draw_allele(locus, rng, p, "founder", 1)))
    return SyntheticGenome(species=species.lower(), organism_id=organism_id,
                           loci=loci, seed=seed, founder=True, generation=0)


def homozygous_genotype(species: str, genotype_map: dict[str, str],
                        organism_id: str = "", seed: int = 42) -> SyntheticGenome:
    """Build a genome with fixed genotypes (e.g. TT at THERM) — used
    by controlled crosses and the decisive experiments. genotype_map
    gives the two-letter genotype per locus; loci not listed default
    to the heterozygous (e.g. 'Tt') genotype."""
    loci: dict[str, LocusGenotype] = {}
    for locus in LOCI:
        upper, lower = LOCUS_ALLELES[locus]
        gt = genotype_map.get(locus, upper + lower)
        symbols = (gt[0], gt[1]) if len(gt) == 2 else (upper, lower)
        loci[locus] = LocusGenotype(
            locus=locus,
            alleles=(Allele(symbol=symbols[0], origin="controlled", haplotype=0),
                     Allele(symbol=symbols[1], origin="controlled", haplotype=1)))
    return SyntheticGenome(species=species.lower(), organism_id=organism_id,
                           loci=loci, seed=seed, founder=False, generation=0)


def _maybe_mutate(allele: Allele, locus: str, rng: random.Random,
                  events: list[dict[str, Any]], child_id: str) -> Allele:
    """Per-allele locus mutation: flip the symbol at 1e-3 per birth.
    Returns the (possibly flipped) allele and records the event."""
    if rng.random() >= LOCUS_MUTATION_RATE:
        return allele
    upper, lower = LOCUS_ALLELES[locus]
    flipped = lower if allele.symbol == upper else upper
    event_id = f"lmut_{uuid.uuid4().hex[:8]}"
    events.append({"event_id": event_id, "locus": locus,
                   "from": allele.symbol, "to": flipped,
                   "organism_id": child_id})
    return Allele(symbol=flipped, origin=allele.origin,
                  haplotype=allele.haplotype, mutation=True,
                  mutation_event=event_id)


def segregate(genome_a: SyntheticGenome, genome_b: SyntheticGenome,
              rng: random.Random, child_id: str = "",
              species: str = "") -> tuple[SyntheticGenome, list[dict[str, Any]]]:
    """Mendelian segregation: one allele per locus from each parent,
    chosen 50/50 by seeded RNG, independently per locus (no linkage).
    The child's haplotype 0 comes from parent A, haplotype 1 from
    parent B, so the tskit edges can trace each transmitted allele
    to its parental haplotype."""
    events: list[dict[str, Any]] = []
    loci: dict[str, LocusGenotype] = {}
    for locus in LOCI:
        la, lb = genome_a.loci[locus], genome_b.loci[locus]
        ia = rng.randrange(2)
        ib = rng.randrange(2)
        a = Allele(symbol=la.alleles[ia].symbol,
                   origin=genome_a.organism_id or "founder", haplotype=ia,
                   effect_override=la.alleles[ia].effect_override)
        b = Allele(symbol=lb.alleles[ib].symbol,
                   origin=genome_b.organism_id or "founder", haplotype=ib,
                   effect_override=lb.alleles[ib].effect_override)
        a = _maybe_mutate(a, locus, rng, events, child_id)
        b = _maybe_mutate(b, locus, rng, events, child_id)
        loci[locus] = LocusGenotype(locus=locus, alleles=(a, b))
    child = SyntheticGenome(
        species=(species or genome_a.species or genome_b.species),
        organism_id=child_id, loci=loci,
        seed=genome_a.seed, founder=False,
        generation=max(genome_a.generation, genome_b.generation) + 1)
    return child, events


def clone_genotype(parent: SyntheticGenome, rng: random.Random,
                   child_id: str = "") -> tuple[SyntheticGenome, list[dict[str, Any]]]:
    """Asexual / parthenogenesis: offspring genotype = parent genotype
    + mutation draws only. No segregation, no recombination — clonal
    inheritance, recorded as such. Haplotypes are copied in order."""
    events: list[dict[str, Any]] = []
    loci: dict[str, LocusGenotype] = {}
    for locus in LOCI:
        lg = parent.loci[locus]
        a = Allele(symbol=lg.alleles[0].symbol,
                   origin=parent.organism_id or "founder", haplotype=0,
                   effect_override=lg.alleles[0].effect_override)
        b = Allele(symbol=lg.alleles[1].symbol,
                   origin=parent.organism_id or "founder", haplotype=1,
                   effect_override=lg.alleles[1].effect_override)
        a = _maybe_mutate(a, locus, rng, events, child_id)
        b = _maybe_mutate(b, locus, rng, events, child_id)
        loci[locus] = LocusGenotype(locus=locus, alleles=(a, b))
    child = SyntheticGenome(
        species=parent.species, organism_id=child_id, loci=loci,
        seed=parent.seed, founder=False, generation=parent.generation + 1)
    return child, events


def universal_breeder_genotype(
        partner: SyntheticGenome, rng: random.Random,
        child_id: str = "") -> tuple[SyntheticGenome, list[dict[str, Any]]]:
    """Universal-breeder pairings: the non-universal parent supplies
    both allele sets — the universal breeder is a *carrier*, never a
    source of novel alleles. Universal x universal stays blocked."""
    return clone_genotype(partner, rng, child_id=child_id)


# Legacy alias (canonical-layer name); base logic uses the generic name.
ditto_genotype = universal_breeder_genotype


def cross_probabilities(genome_a: SyntheticGenome,
                        genome_b: SyntheticGenome) -> dict[str, dict[str, float]]:
    """Mendelian offspring genotype probabilities per locus, with no
    birth — the prediction the Genetic Lab shows beside observed
    counts. E.g. Tt x Tt -> TT 0.25, Tt 0.5, tt 0.25."""
    out: dict[str, dict[str, float]] = {}
    for locus in LOCI:
        counts: dict[str, float] = {}
        for a in genome_a.loci[locus].alleles:
            for b in genome_b.loci[locus].alleles:
                gt = "".join(sorted((a.symbol, b.symbol),
                                    key=lambda s: (s.islower(), s)))
                counts[gt] = counts.get(gt, 0.0) + 0.25
        out[locus] = {k: round(v, 3) for k, v in sorted(counts.items())}
    return out
