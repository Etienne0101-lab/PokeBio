"""Drift (M3, drift.py): Wright-Fisher expectation vs measurement.

Ne is MEASURED from the pedigree variance in reproductive success
(Crow-Kimura variance effective size), never assumed from census.
The drift control is a random-mating replicate harness that uses
the REAL genome segregation (genetics/genome.py) with parents
chosen uniformly at random by seeded RNG — no selection, no
demes, no physiology. It is a control experiment, not a claim
about the forest.
"""
from __future__ import annotations

import math
import random
import statistics

from ..genetics import genome as _genome
from ..genetics.models import LOCI, BirthRecord
from .models import DriftReport


def effective_size_from_pedigree(records: list[BirthRecord],
                                 generation: int) -> tuple[float, int, float]:
    """(Ne, census N, mean offspring k-bar) for one parental
    generation.

    Crow-Kimura variance effective size with a general mean
    offspring number k-bar:
        Ne = (N*kbar - 1) / (kbar - 1 + Vk/kbar)
    where Vk is the variance in offspring count across every
    organism of generation g (0 for non-parents). kbar=2, Vk=2
    (Poisson) reduces to Ne ~ N, as it must.
    """
    gen = [r for r in records if r.generation == generation]
    births = [r for r in records if r.generation == generation + 1
              and r.mode == "sexual"]
    n = len(gen)
    if n == 0 or not births:
        return 0.0, n, 0.0
    counts: dict[str, int] = {r.organism_id: 0 for r in gen}
    for b in births:
        for p in b.parents:
            if p in counts:
                counts[p] += 1
    ks = list(counts.values())
    kbar = statistics.fmean(ks)
    vk = statistics.pvariance(ks) if len(ks) > 1 else 0.0
    if kbar <= 0:
        return 0.0, n, kbar
    ne = (n * kbar - 1) / (kbar - 1 + vk / kbar) if (kbar - 1 + vk / kbar) > 0 else 0.0
    return round(ne, 3), n, round(kbar, 4)


def wright_fisher_variance(p: float, ne: float) -> float:
    """Expected per-generation variance of the allele frequency
    under Wright-Fisher drift: p(1-p) / 2Ne."""
    if ne <= 0:
        return 0.0
    return p * (1.0 - p) / (2.0 * ne)


def simulate_drift_replicates(species: str, locus: str, n_founders: int,
                              n_replicates: int, n_generations: int,
                              seed: int = 42,
                              founder_p: float = 0.5) -> dict[str, list[float]]:
    """Random-mating drift control.

    Each replicate starts from n_founders founder genotypes drawn
    with upper-allele frequency founder_p (seeded), then mates
    uniformly random parent pairs each generation (no selection,
    no demes) through the real Mendelian segregation. Returns the
    upper-allele frequency per generation per replicate, plus the
    across-replicate variance per generation — the quantity the
    gate compares to p(1-p)/2Ne.
    """
    rng = random.Random(seed)
    freqs: dict[str, list[float]] = {}
    for rep in range(n_replicates):
        pop = [_genome.founder_genotype(
            species, rng, organism_id=f"drift_{rep}_{i}", seed=seed)
            for i in range(n_founders)]
        traj: list[float] = []
        for _gen in range(n_generations + 1):
            up = total = 0
            for g in pop:
                for a in g.loci[locus].alleles:
                    total += 1
                    if a.symbol.isupper():
                        up += 1
            traj.append(up / total if total else 0.0)
            if _gen == n_generations:
                break
            nxt = []
            for i in range(n_founders):
                a = pop[rng.randrange(len(pop))]
                b = pop[rng.randrange(len(pop))]
                child, _ = _genome.segregate(
                    a, b, rng, child_id=f"drift_{rep}_g{_gen}_{i}")
                nxt.append(child)
            pop = nxt
        freqs[f"rep_{rep}"] = traj
    return freqs


def drift_variance_across_replicates(
        freqs: dict[str, list[float]]) -> list[float]:
    """Per-generation variance of the allele frequency across
    replicates (generation 0 variance is ~0 by construction)."""
    trajs = list(freqs.values())
    if not trajs:
        return []
    n_gen = len(trajs[0])
    out: list[float] = []
    for g in range(n_gen):
        vals = [t[g] for t in trajs]
        out.append(statistics.pvariance(vals) if len(vals) > 1 else 0.0)
    return out


def drift_report(records: list[BirthRecord], locus: str, deme: str = "",
                 observed_variance: float | None = None,
                 generations: int = 0,
                 heterozygosity_before: float | None = None,
                 heterozygosity_after: float | None = None,
                 bottleneck: bool = False) -> DriftReport:
    """Assemble a DriftReport from pedigree records and a measured
    observed variance (from the replicate harness or from
    generation-to-generation frequency movement)."""
    ne, census, _kbar = effective_size_from_pedigree(records, 0)
    p = 0.5
    from .frequencies import allele_frequency
    f0 = allele_frequency(records, locus, deme, 0)
    if f0 is not None:
        p = f0
    expected = wright_fisher_variance(p, ne) if ne > 0 else 0.0
    obs = observed_variance if observed_variance is not None else 0.0
    ratio = obs / expected if expected > 0 else 0.0
    return DriftReport(
        locus=locus, deme=deme, generations=generations,
        ne_measured=ne, census_n=census,
        expected_variance_per_generation=round(expected, 6),
        observed_variance=round(obs, 6),
        ratio_observed_expected=round(ratio, 4),
        within_band=0.75 <= ratio <= 1.25 if expected > 0 else False,
        heterozygosity_before=heterozygosity_before,
        heterozygosity_after=heterozygosity_after,
        bottleneck=bottleneck)
