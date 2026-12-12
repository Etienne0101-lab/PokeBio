"""Divergence and speciation candidates (M3, divergence.py).

A deme pair is DIVERGING when FST > 0.15 at >= 4/8 loci for 3
consecutive generations; REPRODUCTIVELY ISOLATED when the M1
compatibility engine blocks >= 50% of sampled cross-deme pairs;
a SPECIATION CANDIDATE when both hold. Crossing a threshold
raises a candidate report ONLY — it never auto-applies a new
species, never changes any organism's species, and never enters
a canonical chain.

Hybrid compatibility is a CONTROLLED measurement: descriptors
are evaluated with physiology held at breeding-ready values
(energy 0.8, drive 0.8, mature, injury 0), so the score isolates
the deme-driven barriers (thermal mismatch, pedigree IBD) from
momentary energy/drive. The mechanism is named in the report, so
a thermally driven result cannot be mistaken for genomic
incompatibility.
"""
from __future__ import annotations

import random
from collections import Counter

from ..evolution.models import OrganismDescriptor
from ..evolution.reproduction import check_compatibility
from ..genetics.models import LOCI, BirthRecord
from .geneflow import fst_report
from .models import DivergenceReport

DIVERGENCE_FST_THRESHOLD = 0.15
DIVERGENCE_LOCI_REQUIRED = 4
DIVERGENCE_GENERATIONS_REQUIRED = 3
ISOLATION_FRACTION_REQUIRED = 0.5


def hybrid_compatibility(descriptors_a: list[OrganismDescriptor],
                         descriptors_b: list[OrganismDescriptor],
                         n_samples: int = 40, seed: int = 42,
                         breeding_ready: bool = True
                         ) -> dict[str, object]:
    """Sample cross-deme pairs and run the M1 compatibility
    engine on each. Returns mean score, fraction incompatible,
    and the block mechanism counts.

    breeding_ready=True holds physiology at breeding-ready values
    (see module docstring) so the score measures the deme-driven
    barrier, not the tick's energy/drive.
    """
    rng = random.Random(seed)
    if not descriptors_a or not descriptors_b:
        return {"mean_score": 0.0, "n_sampled": 0,
                "fraction_incompatible": 0.0, "mechanism": "no_pairs",
                "block_counts": {}}
    scores: list[float] = []
    incompatible = 0
    block_counts: Counter[str] = Counter()
    for _ in range(n_samples):
        a = rng.choice(descriptors_a).model_copy(deep=True)
        b = rng.choice(descriptors_b).model_copy(deep=True)
        if breeding_ready:
            for d in (a, b):
                d.mature = True
                d.energy = 0.8
                d.injury = 0.0
                d.reproductive_drive = 0.8
        res = check_compatibility(a, b)
        scores.append(res.score)
        if not res.compatible:
            incompatible += 1
            for blk in res.blocks:
                if "thermal" in blk:
                    block_counts["thermal_mismatch"] += 1
                elif "inbreeding" in blk or "lineage" in blk:
                    block_counts["genomic"] += 1
                else:
                    block_counts["other"] += 1
    mean_score = sum(scores) / len(scores) if scores else 0.0
    mechanism = "none"
    if block_counts:
        mechanism = block_counts.most_common(1)[0][0]
        if mechanism == "thermal_mismatch":
            mechanism = "thermal_mismatch (climatic)"
    return {"mean_score": round(mean_score, 4),
            "n_sampled": len(scores),
            "fraction_incompatible": round(incompatible / len(scores), 4)
            if scores else 0.0,
            "mechanism": mechanism,
            "block_counts": dict(block_counts)}


def divergence_report(records: list[BirthRecord], deme_a: str, deme_b: str,
                      generations_since_split: int,
                      fst_history: list[dict[str, float]] | None = None,
                      hybrid: dict[str, object] | None = None,
                      migration_rate: float = 0.0) -> DivergenceReport:
    """Assemble a DivergenceReport.

    fst_history: one FST-per-locus dict per generation since the
    split (oldest first); diverging requires >= 4/8 loci above
    0.15 for any 3 consecutive generations (the longest run in
    the history), because the pre-registered threshold says "for
    3 consecutive generations", not "for the last 3" — a mid-run
    crossing that later collapses (e.g. a deme goes extinct) still
    crossed, and the trailing run is reported separately so the
    collapse stays visible. hybrid: the hybrid_compatibility()
    result dict. migration_rate: the measured a->b migration rate
    from the run's matrix.
    """
    if fst_history:
        latest = fst_history[-1]
        above = [l for l, v in latest.items() if v > DIVERGENCE_FST_THRESHOLD]
        # Longest run of consecutive generations above threshold
        # anywhere in the history, plus the trailing run.
        longest = 0
        run = 0
        for hist in fst_history:
            n_above = sum(1 for v in hist.values()
                          if v > DIVERGENCE_FST_THRESHOLD)
            if n_above >= DIVERGENCE_LOCI_REQUIRED:
                run += 1
                longest = max(longest, run)
            else:
                run = 0
        trailing = 0
        for hist in reversed(fst_history):
            n_above = sum(1 for v in hist.values()
                          if v > DIVERGENCE_FST_THRESHOLD)
            if n_above >= DIVERGENCE_LOCI_REQUIRED:
                trailing += 1
            else:
                break
    else:
        latest = {l: 0.0 for l in LOCI}
        above = []
        longest = 0
        trailing = 0
    diverging = longest >= DIVERGENCE_GENERATIONS_REQUIRED
    hyb = hybrid or {}
    frac = float(hyb.get("fraction_incompatible", 0.0))
    isolated = frac >= ISOLATION_FRACTION_REQUIRED
    if diverging and isolated:
        status = "speciation_candidate"
    elif diverging:
        status = "diverging"
    elif isolated:
        status = "reproductively_isolated"
    else:
        status = "undiverged"
    return DivergenceReport(
        deme_a=deme_a, deme_b=deme_b,
        generations_since_split=generations_since_split,
        fst_per_locus=latest, loci_above_threshold=above,
        generations_above_threshold=longest,
        trailing_generations_above_threshold=trailing,
        diverging=diverging,
        hybrid_compatibility_mean=float(hyb.get("mean_score", 0.0)),
        hybrid_pairs_sampled=int(hyb.get("n_sampled", 0)),
        hybrid_fraction_incompatible=frac,
        hybrid_mechanism=str(hyb.get("mechanism", "")),
        reproductively_isolated=isolated, status=status,
        migration_rate=migration_rate)


def divergence_from_records(records: list[BirthRecord], deme_a: str,
                            deme_b: str, generations_since_split: int,
                            hybrid: dict[str, object] | None = None,
                            migration_rate: float = 0.0) -> DivergenceReport:
    """Divergence report computed directly from pedigree records:
    FST per generation from the records, then divergence_report().

    Generations where either deme has NO records are skipped, not
    scored as FST 0: FST is undefined when a deme is extinct (or
    has not yet produced a birth at that generation), and scoring
    it 0 would falsely show convergence and break a run of
    above-threshold generations. The history therefore covers
    only generations with data in both demes; a late extinction
    ends the history at the last valid generation, and the
    trailing run in the report shows the collapse.
    """
    gens = sorted({r.generation for r in records
                   if r.deme in (deme_a, deme_b)})
    history: list[dict[str, float]] = []
    for gen in gens:
        n_a = sum(1 for r in records if r.deme == deme_a and r.generation == gen)
        n_b = sum(1 for r in records if r.deme == deme_b and r.generation == gen)
        if n_a == 0 or n_b == 0:
            continue
        rep = fst_report(records, deme_a, deme_b, generation=gen)
        history.append(rep.fst_per_locus)
    return divergence_report(records, deme_a, deme_b,
                             generations_since_split, fst_history=history,
                             hybrid=hybrid, migration_rate=migration_rate)
