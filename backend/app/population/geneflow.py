"""Gene flow and FST (M3, geneflow.py).

Migration is MEASURED: the matrix counts recorded migration events
(an organism crossing a zone boundary in a run), divided by
(source deme census * steps). FST is the Weir-Cockerham (1984)
estimator from recorded genotypes — variance components a
(between demes), b (between individuals within demes), c (within
individuals), FST = a / (a+b+c), clamped to [0, 1]. A negative
raw estimate is sampling noise around zero and is reported as
0.0 with the raw value kept in fst_raw_per_locus.
"""
from __future__ import annotations

from ..genetics.models import LOCI, BirthRecord
from .models import FSTReport, MigrationMatrix


def migration_matrix_from_events(events: list[dict],
                                 demes: list[str],
                                 census: dict[str, int],
                                 steps: int) -> MigrationMatrix:
    """Build the measured migration matrix from recorded migration
    events. events: [{"from": deme, "to": deme, ...}]."""
    counts: dict[str, dict[str, int]] = {
        d: {e: 0 for e in demes} for d in demes}
    total = 0
    for ev in events:
        src, dst = ev.get("from", ""), ev.get("to", "")
        if src in counts and dst in counts[src] and src != dst:
            counts[src][dst] += 1
            total += 1
    rates: dict[str, dict[str, float]] = {}
    for d in demes:
        n = census.get(d, 0)
        denom = n * steps if n > 0 and steps > 0 else 0
        rates[d] = {e: (counts[d][e] / denom if denom else 0.0)
                    for e in demes}
    return MigrationMatrix(demes=demes, counts=counts, rates=rates,
                           total_events=total)


def weir_cockerham_fst(records_a: list[BirthRecord],
                       records_b: list[BirthRecord],
                       locus: str) -> tuple[float, float]:
    """Weir-Cockerham (1984) FST for one biallelic locus between
    two demes, from recorded genotypes. Returns (fst_clamped,
    fst_raw). Anchors: two demes fixed for opposite alleles -> 1;
    identical frequencies -> ~0 (small negative raw, clamped).
    """
    from ..genetics.models import LOCUS_ALLELES
    upper = LOCUS_ALLELES[locus][0]
    pops = []
    for recs in (records_a, records_b):
        n = 0
        up = 0
        het = 0
        for rec in recs:
            lg = rec.genotype.loci.get(locus)
            if lg is None:
                continue
            n += 1
            symbols = [a.symbol for a in lg.alleles]
            up += sum(1 for s in symbols if s == upper)
            if symbols[0] != symbols[1]:
                het += 1
        if n == 0:
            return 0.0, 0.0
        pops.append((n, up / (2 * n), het / n))
    r = len(pops)
    n_total = sum(p[0] for p in pops)
    n_bar = n_total / r
    nc = (r * n_bar - sum(p[0] ** 2 for p in pops) / (r * n_bar)) / (r - 1) if r > 1 else n_bar
    p_bar = sum(p[0] * p[1] for p in pops) / n_total
    s2 = sum(p[0] * (p[1] - p_bar) ** 2 for p in pops) / ((r - 1) * n_bar) if r > 1 else 0.0
    h_bar = sum(p[0] * p[2] for p in pops) / n_total
    # WC84 variance components (biallelic, diploid).
    a = (n_bar / nc) * (s2 - (p_bar * (1 - p_bar) - (r - 1) * s2 / r
                              - h_bar / 4) / (n_bar - 1)) if n_bar > 1 else 0.0
    b = (n_bar / (n_bar - 1)) * (p_bar * (1 - p_bar) - (r - 1) * s2 / r
                                 - (2 * n_bar - 1) * h_bar / (4 * n_bar)) if n_bar > 1 else 0.0
    c = h_bar / 2
    denom = a + b + c
    raw = a / denom if denom > 0 else 0.0
    return round(max(0.0, min(1.0, raw)), 6), round(raw, 6)


def fst_report(records: list[BirthRecord], deme_a: str, deme_b: str,
               generation: int | None = None,
               threshold: float = 0.15) -> FSTReport:
    """Pairwise FST per locus between two demes (optionally at one
    generation)."""
    ra = [r for r in records if r.deme == deme_a
          and (generation is None or r.generation == generation)]
    rb = [r for r in records if r.deme == deme_b
          and (generation is None or r.generation == generation)]
    per: dict[str, float] = {}
    raw_per: dict[str, float] = {}
    for locus in LOCI:
        f, raw = weir_cockerham_fst(ra, rb, locus)
        per[locus] = f
        raw_per[locus] = raw
    mean = round(sum(per.values()) / len(per), 6) if per else 0.0
    above = [l for l, v in per.items() if v > threshold]
    return FSTReport(deme_a=deme_a, deme_b=deme_b, fst_per_locus=per,
                     fst_raw_per_locus=raw_per, fst_mean=mean,
                     loci_above_threshold=above, threshold=threshold)


# ----------------------------------------------------------------------
# Migration replicate harness (G-M3-3 control)
# ----------------------------------------------------------------------

def simulate_migration_pair(species: str, locus: str, n_founders: int,
                            migration_rate: float, n_generations: int,
                            seed: int = 42,
                            founder_p_a: float = 0.8,
                            founder_p_b: float = 0.2) -> tuple[float, float]:
    """One deme pair with a controlled migration rate, using the
    REAL Mendelian segregation (genetics/genome.py) — the same
    control-experiment pattern as the drift replicates.

    Two demes start from different founder allele frequencies
    (p_a vs p_b), then mate at random within each deme, except
    that each generation a fraction `migration_rate` of each
    deme's offspring are drawn from the OTHER deme's parent pool
    (gene flow). Returns (fst, fst_raw) for the locus at the
    final generation, computed by the same Weir-Cockerham code
    the forest runs use — so the gate tests the measurement, not
    a second implementation.
    """
    import random as _random
    from ..genetics import genome as _genome
    from ..genetics.models import BirthRecord
    rng = _random.Random(seed)

    def _founders(p: float, tag: str):
        pop = []
        for i in range(n_founders):
            g = _genome.founder_genotype(
                species, rng, organism_id=f"mig_{tag}_{i}", seed=seed)
            # Skew the founder frequency to p by resampling the
            # locus genotype: draw the two allele copies from a
            # Bernoulli(p) — the other loci keep their drawn values.
            from ..genetics.models import LOCUS_ALLELES
            upper, lower = LOCUS_ALLELES[locus]
            symbols = [upper if rng.random() < p else lower for _ in range(2)]
            from ..genetics.models import Allele, LocusGenotype
            loci = dict(g.loci)
            loci[locus] = LocusGenotype(
                locus=locus,
                alleles=(Allele(symbol=symbols[0], origin="founder", haplotype=0),
                         Allele(symbol=symbols[1], origin="founder", haplotype=1)))
            g = g.model_copy(update={"loci": loci})
            pop.append(g)
        return pop

    pop_a = _founders(founder_p_a, "a")
    pop_b = _founders(founder_p_b, "b")
    for gen in range(n_generations):
        def _next(pop_self, pop_other):
            nxt = []
            for i in range(n_founders):
                if rng.random() < migration_rate:
                    a = pop_other[rng.randrange(len(pop_other))]
                    b = pop_other[rng.randrange(len(pop_other))]
                else:
                    a = pop_self[rng.randrange(len(pop_self))]
                    b = pop_self[rng.randrange(len(pop_self))]
                child, _ = _genome.segregate(
                    a, b, rng, child_id=f"mig_g{gen}_{i}")
                nxt.append(child)
            return nxt
        pop_a, pop_b = _next(pop_a, pop_b), _next(pop_b, pop_a)

    def _records(pop, deme):
        recs = []
        for i, g in enumerate(pop):
            recs.append(BirthRecord(
                organism_id=f"mig_{deme}_{i}", species=species,
                genotype=g, trait_values={}, deme=deme,
                generation=n_generations))
        return recs
    return weir_cockerham_fst(_records(pop_a, "a"), _records(pop_b, "b"), locus)


def spearman(x: list[float], y: list[float]) -> float:
    """Spearman rank correlation (no third-party dependency)."""
    def _ranks(vals: list[float]) -> list[float]:
        order = sorted(range(len(vals)), key=lambda i: vals[i])
        ranks = [0.0] * len(vals)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and vals[order[j + 1]] == vals[order[i]]:
                j += 1
            avg = (i + j) / 2.0 + 1
            for k in range(i, j + 1):
                ranks[order[k]] = avg
            i = j + 1
        return ranks
    rx, ry = _ranks(x), _ranks(y)
    n = len(x)
    mx, my = sum(rx) / n, sum(ry) / n
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = (sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry)) ** 0.5
    return num / den if den else 0.0
