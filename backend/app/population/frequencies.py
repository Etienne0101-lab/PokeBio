"""Allele frequencies from the tskit pedigree (M3, frequencies.py).

No second pedigree table: every count here is derived from the
records already in genetics/pedigree.py (PEDIGREE), grouped by the
record's deme field ("" = the single-deme run) and generation.
Canonical evolution cannot change a frequency: it changes an
organism's species label, never its genotype, and frequencies are
computed from genotypes only.
"""
from __future__ import annotations

from collections import defaultdict

from ..genetics.models import LOCI, BirthRecord
from .models import AlleleFrequencySeries


def _upper_allele(locus: str) -> str:
    from ..genetics.models import LOCUS_ALLELES
    return LOCUS_ALLELES[locus][0]


def allele_counts(records: list[BirthRecord], locus: str, deme: str = "",
                  generation: int | None = None) -> tuple[int, int]:
    """(upper-allele copies, total allele copies) for one locus in
    one deme (and, optionally, one generation)."""
    upper = _upper_allele(locus)
    up = total = 0
    for rec in records:
        if rec.deme != deme:
            continue
        if generation is not None and rec.generation != generation:
            continue
        lg = rec.genotype.loci.get(locus)
        if lg is None:
            continue
        for allele in lg.alleles:
            total += 1
            if allele.symbol == upper:
                up += 1
    return up, total


def allele_frequency(records: list[BirthRecord], locus: str, deme: str = "",
                     generation: int | None = None) -> float | None:
    """Frequency of the upper allele; None when no copies counted."""
    up, total = allele_counts(records, locus, deme, generation)
    if total == 0:
        return None
    return round(up / total, 6)


def heterozygosity(records: list[BirthRecord], locus: str, deme: str = "",
                   generation: int | None = None) -> float | None:
    """Observed heterozygosity (fraction of heterozygous genotypes)
    for one locus in one deme/generation."""
    het = total = 0
    for rec in records:
        if rec.deme != deme:
            continue
        if generation is not None and rec.generation != generation:
            continue
        lg = rec.genotype.loci.get(locus)
        if lg is None:
            continue
        total += 1
        if lg.alleles[0].symbol != lg.alleles[1].symbol:
            het += 1
    if total == 0:
        return None
    return round(het / total, 6)


def frequency_series(records: list[BirthRecord], locus: str,
                     deme: str = "") -> AlleleFrequencySeries:
    """Allele-frequency trajectory of one locus in one deme, one
    point per pedigree generation present in the records."""
    generations = sorted({r.generation for r in records if r.deme == deme})
    freqs: list[float] = []
    ns: list[int] = []
    hets: list[float] = []
    for gen in generations:
        f = allele_frequency(records, locus, deme, gen)
        h = heterozygosity(records, locus, deme, gen)
        up, total = allele_counts(records, locus, deme, gen)
        freqs.append(f if f is not None else 0.0)
        ns.append(total)
        hets.append(h if h is not None else 0.0)
    return AlleleFrequencySeries(locus=locus, deme=deme,
                                 generations=generations, frequencies=freqs,
                                 n=ns, heterozygosity=hets)


def all_frequency_series(records: list[BirthRecord],
                         demes: list[str] | None = None
                         ) -> dict[str, dict[str, AlleleFrequencySeries]]:
    """{deme: {locus: series}} for every deme present in the
    records (or the supplied deme list)."""
    if demes is None:
        demes = sorted({r.deme for r in records})
    out: dict[str, dict[str, AlleleFrequencySeries]] = {}
    for deme in demes:
        out[deme] = {locus: frequency_series(records, locus, deme)
                     for locus in LOCI}
    return out


def demes_in_records(records: list[BirthRecord]) -> list[str]:
    return sorted({r.deme for r in records})


def generations_in_records(records: list[BirthRecord], deme: str = ""
                           ) -> list[int]:
    return sorted({r.generation for r in records if r.deme == deme})
