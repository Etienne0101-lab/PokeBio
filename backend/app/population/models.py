"""POKÉBIO Evolutionary Intelligence — Milestone 3: Evolution and
Speciation. Population statistics (Part A).

This module DEPENDS on genetics / evolution / autopoiesis and never
the reverse. Everything here is a MEASUREMENT on records the
simulation already produced (pedigree, migration events, run
snapshots). Population statistics never feed back into a run: the
only causal chain is genotype -> physiology -> survival /
reproduction -> next generation. There is no selection inside this
package, no artificial culling, no breeder pick list, and no
linkage (independent assortment stays; linkage is deferred to
M3.x, documented in docs/EVOLUTION_M3.md).

Classification: every derived datum is biological interpretation
(measured), never canonical data. Canonical evolution lives in
backend/app/canonical_evolution/ and interacts with this package
only through shared organism identity.
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from ..genetics.models import LOCI


class Deme(BaseModel):
    """One habitat zone in a population run.

    temperature_c / food_available are the zone's climate as passed
    to EcosystemModel's climate_zones — the same values the agents
    in that deme actually experienced, never a second copy.
    """
    id: str
    x_min: float = 0.0
    x_max: float = 100.0
    temperature_c: float = 18.0
    food_available: float = 1.0
    founder_count: int = 0


class MigrationMatrix(BaseModel):
    """Measured migration between demes.

    counts[from][to] = recorded migration events (an organism
    crossing a zone boundary) in the run; rates are counts divided
    by (source deme census * steps), so they are measured, never
    assumed. A blocked split has an all-zero matrix.
    """
    demes: list[str] = Field(default_factory=list)
    counts: dict[str, dict[str, int]] = Field(default_factory=dict)
    rates: dict[str, dict[str, float]] = Field(default_factory=dict)
    total_events: int = 0


class AlleleFrequencySeries(BaseModel):
    """Allele-frequency trajectory of one locus in one deme.

    generations: pedigree generations observed; frequencies: the
    frequency of the UPPER allele (the M2 symbol convention) among
    all recorded organisms of that deme and generation; n: the
    number of allele copies counted at each generation; mean
    heterozygosity per generation.
    """
    locus: str
    deme: str
    generations: list[int] = Field(default_factory=list)
    frequencies: list[float] = Field(default_factory=list)
    n: list[int] = Field(default_factory=list)
    heterozygosity: list[float] = Field(default_factory=list)


class SelectionResponse(BaseModel):
    """Breeder's-equation report for one locus in one generation.

    S (selection differential) = mean mid-parent trait of the
    births in generation g+1 minus mean trait of the population
    they were drawn from (generation g). predicted R = h2 * S with
    the MEASURED heritability (controlled-cross value from
    genetics/heritability.py unless a forest value is supplied).
    realised R = mean offspring trait (g+1) minus mean population
    trait (g). se: standard error of the realised response from
    the offspring trait variance / sqrt(n). All trait values are
    the measured phenotypes (genetic + seeded environmental
    deviation), exactly as heritability regresses on them.
    """
    locus: str
    deme: str = ""
    generation: int = 0
    selection_differential: float = 0.0
    h2_used: float = 0.0
    h2_source: str = "controlled_cross"
    predicted_response: float = 0.0
    realised_response: float = 0.0
    se: float = 0.0
    n_offspring: int = 0
    n_parents: int = 0
    within_one_se: bool = False
    classification: str = "speculative"


class DriftReport(BaseModel):
    """Wright-Fisher drift report for one locus in one deme.

    ne: effective size measured from the pedigree variance in
    reproductive success (not assumed from census). expected_var:
    p(1-p)/2Ne per generation. observed_var: variance of the allele
    frequency across replicate demes (or across generations after
    detrending) — the measurement the gate compares to the
    expectation. heterozygosity_before / after: bottleneck loss.
    """
    locus: str
    deme: str = ""
    generations: int = 0
    ne_measured: float = 0.0
    census_n: int = 0
    expected_variance_per_generation: float = 0.0
    observed_variance: float = 0.0
    ratio_observed_expected: float = 0.0
    within_band: bool = False
    heterozygosity_before: float | None = None
    heterozygosity_after: float | None = None
    bottleneck: bool = False
    classification: str = "speculative"


class FSTReport(BaseModel):
    """Pairwise FST between two demes, per locus.

    Weir-Cockerham (1984) estimator from recorded genotypes
    (a / (a+b+c) variance components), clamped to [0, 1]. A
    negative raw estimate (sampling noise around zero) is reported
    as 0.0 with the raw value kept in fst_raw.
    """
    deme_a: str
    deme_b: str
    fst_per_locus: dict[str, float] = Field(default_factory=dict)
    fst_raw_per_locus: dict[str, float] = Field(default_factory=dict)
    fst_mean: float = 0.0
    loci_above_threshold: list[str] = Field(default_factory=list)
    threshold: float = 0.15
    classification: str = "speculative"


class DivergenceReport(BaseModel):
    """Deme-pair divergence / speciation-candidate report.

    A pair is DIVERGING when FST > 0.15 at >= 4/8 loci for 3
    consecutive generations; REPRODUCTIVELY ISOLATED when the M1
    compatibility engine blocks >= 50% of sampled cross-deme
    pairs (score below the compatibility floor); a SPECIATION
    CANDIDATE when both hold. Crossing a threshold raises a
    candidate report ONLY — it never auto-applies a new species,
    never changes any organism's species, and never enters a
    canonical chain. The hybrid-compatibility mechanism is named
    (thermal mismatch vs genome distance) so a trivially driven
    result cannot be mistaken for genomic incompatibility.
    """
    deme_a: str
    deme_b: str
    generations_since_split: int = 0
    fst_per_locus: dict[str, float] = Field(default_factory=dict)
    loci_above_threshold: list[str] = Field(default_factory=list)
    # Longest run of consecutive generations with >= 4/8 loci above
    # the FST threshold anywhere in the history (the pre-registered
    # "3 consecutive generations" — not necessarily the last 3: a
    # mid-run crossing that later collapses because a deme went
    # extinct still crossed). The trailing run is reported
    # separately so a late collapse is visible, not hidden.
    generations_above_threshold: int = 0
    trailing_generations_above_threshold: int = 0
    diverging: bool = False
    hybrid_compatibility_mean: float = 0.0
    hybrid_pairs_sampled: int = 0
    hybrid_fraction_incompatible: float = 0.0
    hybrid_mechanism: str = ""
    reproductively_isolated: bool = False
    status: str = "undiverged"
    migration_rate: float = 0.0
    classification: str = "speculative"


class VariantRecord(BaseModel):
    """One bounded emergent variant (variants.py).

    A variant is a named, seeded perturbation of ONE existing
    locus effect for ONE allele copy, drawn from the documented
    range (VARIANT_EFFECT_RANGE, +-20% of the allele's standard
    contribution). It is adopted only through the normal birth
    pipeline (the allele copy is carried by segregation like any
    other), and variants have a separately counted budget
    (VARIANT_BUDGET_PER_RUN). A variant never enters a canonical
    chain; a canonical evolution never creates a variant.
    """
    variant_id: str
    locus: str
    organism_id: str
    generation: int
    standard_effect: float
    variant_effect: float
    allele_symbol: str
    status: str = "introduced"  # introduced | reproduced | dead_end
    classification: str = "speculative"


class EnergyTraitSelectionReport(BaseModel):
    """G-M3-0: the dedicated measurement resolving the M2
    METAB/RECOV heritability deviation (forest slopes 0.167 /
    0.231 vs controlled 0.457 / 0.608; parents' mean basal cost
    shifted -0.38 SD toward efficiency).

    The gate is the measurement, not a preferred answer: it names
    the variance pathway (drive-gated parent sampling + Bulmer
    variance reduction, vs correlated-trait selection) from
    measured quantities — parent mean shift in SD, parent genetic
    SD ratio, parent environmental SD ratio, and the
    variance-component prediction of the attenuated slope beside
    the measured slope. pathway is one of
    "drive_gated_parent_sampling", "correlated_trait_selection",
    "truncation", or "unresolved" with the supporting numbers.
    A fifth pathway, "variance_calibration", is named when the
    measured slope sits inside a permutation null (env deviations
    shuffled across organisms, breaking any real genotype-
    environment correlation) while the parent shift is ~0 and
    there is no truncation: the attenuation is then a property
    of the demeaned regression in small, family-structured cells
    — the realized within-cell genetic variance for the locus is
    small relative to the env scale (calibrated at p = 0.5) — not
    a selection effect. pathway_evidence carries the
    permutation result when one was supplied.
    """
    locus: str
    parent_mean_shift_sd: float = 0.0
    parent_genetic_sd_ratio: float = 0.0
    parent_env_sd_ratio: float = 0.0
    predicted_slope: float = 0.0
    measured_slope: float = 0.0
    slope_prediction_error: float = 0.0
    parent_rate_lowest_cost_quartile: float = 0.0
    parent_rate_highest_cost_quartile: float = 0.0
    n_parents: int = 0
    n_population: int = 0
    pathway: str = "unresolved"
    pathway_evidence: dict[str, Any] = Field(default_factory=dict)
    classification: str = "speculative"


__all__ = [
    "Deme", "MigrationMatrix", "AlleleFrequencySeries",
    "SelectionResponse", "DriftReport", "FSTReport",
    "DivergenceReport", "VariantRecord",
    "EnergyTraitSelectionReport", "LOCI",
]
