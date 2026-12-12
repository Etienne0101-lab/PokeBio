"""POKÉBIO Evolutionary Intelligence — Milestone 2 data models.

Synthetic diploid genome: 8 loci, 2 alleles each, with provenance per
allele. This is a *synthetic* genotype-to-phenotype system: it models
inheritance without claiming real Pokémon genomics (there is none —
Pokémon are fictional; the canonical layer keeps game facts separate).
Every value is labelled speculative; founder allele frequencies are
seed values with provenance, not measured genetics.

Design (docs/EVOLUTION_M2_DESIGN.md): eight loci, each mapping to
exactly one existing PhysiologyParams / Personality field. No ninth
locus for electrical output or specialized organs — those stay
speculative single-organ traits. No linkage in M2 (independent
assortment only).
"""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

# Locus order is the canonical order used everywhere (trait map,
# pedigree edges, Studio tables). The tskit tree sequence uses one
# unit of sequence per locus, in this order.
LOCI: list[str] = ["THERM", "SIZE", "METAB", "SPEED",
                   "HYDRO", "RECOV", "BOLD", "SOC"]

# Uppercase allele symbol, lowercase allele symbol per locus.
LOCUS_ALLELES: dict[str, tuple[str, str]] = {
    "THERM": ("T", "t"), "SIZE": ("S", "s"), "METAB": ("M", "m"),
    "SPEED": ("F", "f"), "HYDRO": ("H", "h"), "RECOV": ("R", "r"),
    "BOLD": ("B", "b"), "SOC": ("C", "c"),
}

# Per-allele effect, in the units of the target field. Additive loci
# sum the two allele effects; THERM is additive + partial dominance
# (Tt = +1.75, not +2.5). Multiplicative loci give factors: the
# genotype factor is 1 + sum of allele effects.
#   THERM  temp_tolerance_c, base 10.0 C: T +2.5 C, t +0
#   SIZE   size multiplier: S +8%, s -8% (speed trade-off via traits.py)
#   METAB  basal_metabolic_cost, base 0.01: M -12% cost, m +12%
#   SPEED  max_speed_ms, base 5.0: F +0.6 m/s, f -0.6 m/s
#   HYDRO  water_loss_rate, base 0.01: H -15% loss, h +15%
#   RECOV  recovery_rate, base 0.05: R +20%, r -20%
#   BOLD   personality.boldness, base 0.5: B +0.12, b -0.12
#   SOC    personality.sociability, base 0.5: C +0.12, c -0.12
LOCUS_EFFECTS: dict[str, dict[str, float]] = {
    "THERM": {"T": 2.5, "t": 0.0}, "SIZE": {"S": 0.08, "s": -0.08},
    "METAB": {"M": -0.12, "m": 0.12}, "SPEED": {"F": 0.6, "f": -0.6},
    "HYDRO": {"H": -0.15, "h": 0.15}, "RECOV": {"R": 0.20, "r": -0.20},
    "BOLD": {"B": 0.12, "b": -0.12}, "SOC": {"C": 0.12, "c": -0.12},
}

# Locus -> (target field, model, reference base, source, classification)
LOCUS_REGISTRY: dict[str, dict[str, Any]] = {
    "THERM": {"trait": "Thermal tolerance", "field": "temp_tolerance_c",
              "model": "additive + partial dominance (Tt = +1.75)",
              "base": 10.0, "unit": "°C",
              "source": "M1 decisive experiment (thermal tolerance is load-bearing)",
              "classification": "speculative"},
    "SIZE": {"trait": "Body size", "field": "size_multiplier",
             "model": "additive; speed trade-off (larger = slower)",
             "base": 1.0, "unit": "multiplier",
             "source": "M1 stage scaling (size/speed trade-off)",
             "classification": "speculative"},
    "METAB": {"trait": "Basal metabolic rate", "field": "basal_metabolic_cost",
              "model": "additive, sign-inverted (efficient allele lowers cost)",
              "base": 0.01, "unit": "cost/tick",
              "source": "Physiology engine basal cost",
              "classification": "speculative"},
    "SPEED": {"trait": "Max speed", "field": "max_speed_ms",
              "model": "additive", "base": 5.0, "unit": "m/s",
              "source": "Physiology engine max speed",
              "classification": "speculative"},
    "HYDRO": {"trait": "Water retention", "field": "water_loss_rate",
              "model": "additive (factor on base rate)",
              "base": 0.01, "unit": "loss/tick",
              "source": "Physiology engine water loss",
              "classification": "speculative"},
    "RECOV": {"trait": "Recovery rate", "field": "recovery_rate",
              "model": "additive (factor on base rate)",
              "base": 0.05, "unit": "recovery/tick",
              "source": "Physiology engine recovery",
              "classification": "speculative"},
    "BOLD": {"trait": "Boldness", "field": "personality.boldness",
             "model": "additive on 0.5 baseline", "base": 0.5, "unit": "0..1",
             "source": "Policy-genome personality channel (v1.1)",
             "classification": "speculative"},
    "SOC": {"trait": "Sociability", "field": "personality.sociability",
            "model": "additive on 0.5 baseline", "base": 0.5, "unit": "0..1",
            "source": "Policy-genome personality channel (v1.1)",
            "classification": "speculative"},
}

# Per-allele, per-birth locus mutation rate (seeded). An order of
# magnitude below the policy-genome mutation budget, separately
# counted. A modelling choice, not a biological claim.
LOCUS_MUTATION_RATE = 1e-3

# Legal bounds for mapped fields (same clamps as M1 inherit_params).
FIELD_BOUNDS: dict[str, tuple[float, float]] = {
    "temp_tolerance_c": (4.0, 25.0), "max_speed_ms": (0.5, 30.0),
    "basal_metabolic_cost": (0.005, 0.03), "water_loss_rate": (0.002, 0.03),
    "recovery_rate": (0.02, 0.10), "personality": (0.0, 1.0),
}


class Allele(BaseModel):
    """One allele copy with provenance.

    origin: organism id of the parent it was inherited from, or
    "founder" for a founder draw. haplotype: which of the origin
    organism's two allele copies (0/1) — this is what lets the tskit
    tree sequence record exactly which parental haplotype was
    transmitted. mutation: True when this copy was flipped by a
    locus mutation during transmission.
    """
    symbol: str
    origin: str = "founder"
    haplotype: int = 0
    mutation: bool = False
    mutation_event: Optional[str] = None
    effect_override: Optional[float] = None
    # M3 emergent-variant path (variants.py): a bounded, seeded
    # perturbation of this allele copy's locus effect, recorded at
    # birth and inherited like any allele copy. None = the locus's
    # standard effect. Never set by the genome itself — only by the
    # variant path, and dropped if the symbol is flipped by a
    # locus mutation (the variant was tied to that symbol).


class LocusGenotype(BaseModel):
    locus: str
    alleles: tuple[Allele, Allele]

    def symbols(self) -> str:
        """Display genotype, uppercase allele first (e.g. 'Tt')."""
        a, b = self.alleles
        ordered = sorted((a.symbol, b.symbol), key=lambda s: (s.islower(), s))
        return "".join(ordered)

    def count_upper(self) -> int:
        return sum(1 for a in self.alleles if a.symbol.isupper())


class SyntheticGenome(BaseModel):
    """Diploid synthetic genome: one LocusGenotype per locus.

    organism_id: the organism this genome belongs to ("" for an
    unassigned / template genome). founder: True when drawn from the
    seed allele-frequency table rather than inherited. generation:
    0 for founders. classification is always "speculative" — this
    models inheritance; it is not real Pokémon genetics.
    """
    species: str = ""
    organism_id: str = ""
    loci: dict[str, LocusGenotype] = Field(default_factory=dict)
    seed: int = 42
    founder: bool = False
    generation: int = 0
    classification: str = "speculative"

    def genotype_string(self, locus: str) -> str:
        lg = self.loci.get(locus)
        return lg.symbols() if lg else "--"

    def summary(self) -> dict[str, str]:
        return {locus: self.genotype_string(locus) for locus in LOCI}


class BirthRecord(BaseModel):
    """One recorded birth for the pedigree store.

    trait_values: single-locus phenotype values (one per locus,
    from traits.locus_phenotype) for the offspring; parent_traits:
    {parent_organism_id: {locus: value}}. Heritability regresses
    offspring trait values on mid-parent trait values across these
    records — measured, never assumed.
    """
    organism_id: str
    species: str
    parents: list[str] = Field(default_factory=list)
    lineage_id: str = ""
    generation: int = 0
    birth_step: int = 0
    seed: int = 42
    genotype: SyntheticGenome
    trait_values: dict[str, float] = Field(default_factory=dict)
    parent_traits: dict[str, dict[str, float]] = Field(default_factory=dict)
    mutation_events: list[dict[str, Any]] = Field(default_factory=list)
    mode: str = "sexual"  # sexual | ditto | clonal
    classification: str = "speculative"
    # Measured phenotype (M2 gate fix, G-M2-2): the organism's
    # phenotype as expressed in its environment = genetic value +
    # seeded environmental deviation (see genetics/environment.py).
    # trait_values stays the pure genetic value (the allele trace);
    # measured_trait_values is what heritability regresses on.
    # Filled in by PedigreeStore.record_birth when absent, derived
    # deterministically from (seed, organism_id) — never drawn from
    # the simulation's RNG stream, so recording cannot change any
    # trajectory. measured_parent_traits is the parents' measured
    # phenotypes, derived the same way from (seed, parent_id).
    env_deviation: dict[str, float] = Field(default_factory=dict)
    measured_trait_values: dict[str, float] = Field(default_factory=dict)
    measured_parent_traits: dict[str, dict[str, float]] = Field(
        default_factory=dict)
    deme: str = ""
    # M3 population layer: the deme (habitat zone) the organism was
    # born in. "" when the run has no demes. Frequencies, drift,
    # FST and divergence are computed from this field — never from
    # position, so a canonical evolution (species change) cannot
    # move an organism between demes or change any frequency.
