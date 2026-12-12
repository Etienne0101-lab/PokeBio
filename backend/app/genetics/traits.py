"""Genotype -> phenotype map (Milestone 2, Engine B's expression step).

The 8-locus table from docs/EVOLUTION_M2_DESIGN.md. Every locus maps
to exactly one existing PhysiologyParams / Personality field — M2
invents no new physiological variable, so every genetic effect is
already load-bearing in the simulation.

Two entry points, one inheritance path:
- founder_params(genome, base): founder realized params = species
  baseline + genotype effect. The species baseline IS the reference
  (all-recessive) genotype's phenotype.
- inherit_from_genomes(child, parent_a, parent_b, params_a, params_b,
  personality_a, personality_b): offspring = mid-parent realized
  values + segregation deviation (child effect - mid-parent effect).
  With same-species parents this reduces exactly to
  founder_params(child, species baseline) — one path, not two.

Genotype affects physiology ONLY. It never writes a behavior rule, a
utility weight, or a behavior-tree node. BOLD/SOC write Personality
fields (boldness/sociability), which the existing behavior engine
reads — behavior emerges from what the organism can do and needs,
never from a scripted action.

SIZE: size multiplier -> speed trade-off. A larger organism is slower:
speed factor = 2 - size_mult (SS 0.84x, Ss 1.0x, ss 1.16x). The size
multiplier itself is the heritable trait value for SIZE.
"""
from __future__ import annotations

import math
from typing import Any

from ..models import Personality, PhysiologyParams
from .models import FIELD_BOUNDS, LOCI, LOCUS_EFFECTS, LOCUS_REGISTRY, SyntheticGenome

# Loci whose effect is a factor on the base value (multiplicative).
FACTOR_LOCI = {"METAB", "HYDRO", "RECOV"}
# Loci whose effect adds to the base value (additive).
ADDITIVE_LOCI = {"THERM", "SPEED", "BOLD", "SOC"}


def _clamp(field: str, value: float) -> float:
    lo, hi = FIELD_BOUNDS.get(field, (float("-inf"), float("inf")))
    return max(lo, min(hi, value))


def _allele_effect(locus: str, allele, partner_symbol: str) -> float:
    """One allele copy's effect contribution.

    A variant allele (M3 variants.py) carries effect_override — the
    seeded, bounded perturbation of this copy's contribution, used
    in place of the table value. Otherwise the standard table value:
    for THERM the T contribution is 2.5 when paired with T, 1.75
    when paired with t (partial dominance, so TT = 5.0, Tt = 1.75).
    """
    if allele.effect_override is not None:
        return allele.effect_override
    if locus == "THERM":
        if allele.symbol == "T":
            return 2.5 if partner_symbol == "T" else 1.75
        return 0.0
    return LOCUS_EFFECTS[locus][allele.symbol]


def locus_effect(locus: str, genotype: SyntheticGenome) -> float:
    """Raw genotype effect for one locus.

    THERM: TT +5.0, Tt +1.75 (partial dominance), tt +0.
    Others: sum of the two allele effects (additive) — for factor
    loci this is the deviation from 1.0, so factor = 1 + effect.
    A variant allele's effect_override replaces its table
    contribution for that copy only.
    """
    lg = genotype.loci[locus]
    a, b = lg.alleles
    return round(_allele_effect(locus, a, b.symbol)
                 + _allele_effect(locus, b, a.symbol), 6)


def locus_factor(locus: str, genotype: SyntheticGenome) -> float:
    """Multiplicative factor for a factor locus (1 + effect)."""
    return 1.0 + locus_effect(locus, genotype)


def size_multiplier(genotype: SyntheticGenome) -> float:
    """SIZE genotype -> body-size multiplier (SS 1.16, Ss 1.00, ss 0.84)."""
    return round(1.0 + locus_effect("SIZE", genotype), 4)


def size_speed_factor(genotype: SyntheticGenome) -> float:
    """Speed factor from body size: larger = slower (SS 0.84, Ss 1.0, ss 1.16)."""
    return round(2.0 - size_multiplier(genotype), 4)


def locus_phenotype(locus: str, genotype: SyntheticGenome,
                    base_params: PhysiologyParams,
                    base_personality: float = 0.5) -> float:
    """Single-locus phenotype value — the heritable trait value for
    one locus, used by heritability regression. Each locus has its
    own clean phenotype (SPEED is the speed component before the SIZE
    factor; SIZE is the size multiplier itself)."""
    if locus == "THERM":
        return _clamp("temp_tolerance_c",
                      base_params.temp_tolerance_c + locus_effect(locus, genotype))
    if locus == "SIZE":
        return size_multiplier(genotype)
    if locus == "METAB":
        return _clamp("basal_metabolic_cost",
                      base_params.basal_metabolic_cost * locus_factor(locus, genotype))
    if locus == "SPEED":
        return _clamp("max_speed_ms",
                      base_params.max_speed_ms + locus_effect(locus, genotype))
    if locus == "HYDRO":
        return _clamp("water_loss_rate",
                      base_params.water_loss_rate * locus_factor(locus, genotype))
    if locus == "RECOV":
        return _clamp("recovery_rate",
                      base_params.recovery_rate * locus_factor(locus, genotype))
    if locus == "BOLD":
        return _clamp("personality", base_personality + locus_effect(locus, genotype))
    if locus == "SOC":
        return _clamp("personality", base_personality + locus_effect(locus, genotype))
    raise ValueError(f"unknown locus {locus}")


def trait_values(genotype: SyntheticGenome, base_params: PhysiologyParams,
                 base_personality: float = 0.5) -> dict[str, float]:
    """All eight single-locus phenotype values for one genome."""
    return {locus: round(locus_phenotype(locus, genotype, base_params,
                                         base_personality), 4)
            for locus in LOCI}


def map_genome_to_params(genome: SyntheticGenome,
                         base_params: PhysiologyParams,
                         base_personality: float = 0.5
                         ) -> tuple[PhysiologyParams, dict[str, float], dict[str, Any]]:
    """Founder path: realized adult params = species baseline with
    the genotype's effects applied. Returns (params,
    personality_overrides, trace). The trace records every locus's
    genotype, effect, and resulting field value, so any offspring
    trait can be explained allele by allele."""
    tv = trait_values(genome, base_params, base_personality)
    # SPEED component first, then the SIZE trade-off on max speed.
    speed = _clamp("max_speed_ms",
                   tv["SPEED"] * size_speed_factor(genome))
    params = PhysiologyParams(
        basal_metabolic_cost=tv["METAB"],
        activity_cost=base_params.activity_cost,
        specialized_organ_cost=base_params.specialized_organ_cost,
        preferred_temp_c=base_params.preferred_temp_c,
        temp_tolerance_c=tv["THERM"],
        water_loss_rate=tv["HYDRO"],
        recovery_rate=tv["RECOV"],
        max_speed_ms=speed)
    personality = {"boldness": tv["BOLD"], "sociability": tv["SOC"]}
    trace = {"loci": {
        locus: {"genotype": genome.genotype_string(locus),
                "field": LOCUS_REGISTRY[locus]["field"],
                "effect": locus_effect(locus, genome),
                "value": tv[locus]} for locus in LOCI},
        "size_multiplier": tv["SIZE"],
        "size_speed_factor": size_speed_factor(genome),
        "max_speed_ms": speed}
    return params, personality, trace


def inherit_from_genomes(child: SyntheticGenome,
                         genome_a: SyntheticGenome, genome_b: SyntheticGenome,
                         params_a: PhysiologyParams, params_b: PhysiologyParams,
                         personality_a: dict[str, float] | None = None,
                         personality_b: dict[str, float] | None = None
                         ) -> tuple[PhysiologyParams, dict[str, float], dict[str, Any]]:
    """Offspring path: mid-parent realized values + segregation
    deviation (child effect - mid-parent effect). Additive loci add
    the deviation; factor loci scale by the factor ratio (geometric
    mid-parent); personality clamps to [0, 1].

    With same-species parents (realized = baseline + effect) this
    reduces exactly to map_genome_to_params(child, baseline): one
    inheritance path, not two competing ones.
    """
    pa = personality_a or {}
    pb = personality_b or {}
    base_a = params_a
    base_b = params_b

    def mid_additive(field: str) -> float:
        return (getattr(base_a, field) + getattr(base_b, field)) / 2.0

    def mid_factor(locus: str) -> float:
        return math.sqrt(max(1e-9, locus_factor(locus, genome_a))
                         * max(1e-9, locus_factor(locus, genome_b)))

    def dev_additive(locus: str) -> float:
        return locus_effect(locus, child) - (
            locus_effect(locus, genome_a) + locus_effect(locus, genome_b)) / 2.0

    def dev_factor(locus: str) -> float:
        return locus_factor(locus, child) / mid_factor(locus)

    # THERM / SPEED are additive; SIZE acts on max speed afterwards.
    temp = _clamp("temp_tolerance_c", mid_additive("temp_tolerance_c") + dev_additive("THERM"))
    speed_component = _clamp(
        "max_speed_ms", mid_additive("max_speed_ms") + dev_additive("SPEED"))
    speed = _clamp("max_speed_ms",
                   speed_component * (size_speed_factor(child)
                                      / math.sqrt(size_speed_factor(genome_a)
                                                  * size_speed_factor(genome_b))))
    basal = _clamp("basal_metabolic_cost",
                   math.sqrt(max(1e-9, base_a.basal_metabolic_cost)
                             * max(1e-9, base_b.basal_metabolic_cost)) * dev_factor("METAB"))
    water = _clamp("water_loss_rate",
                   math.sqrt(max(1e-9, base_a.water_loss_rate)
                             * max(1e-9, base_b.water_loss_rate)) * dev_factor("HYDRO"))
    recov = _clamp("recovery_rate",
                   math.sqrt(max(1e-9, base_a.recovery_rate)
                             * max(1e-9, base_b.recovery_rate)) * dev_factor("RECOV"))
    # Personality: mid-parent + deviation, clamped. Defaults 0.5 when
    # a parent has no recorded value for the trait.
    bold_mid = (pa.get("boldness", 0.5) + pb.get("boldness", 0.5)) / 2.0
    soc_mid = (pa.get("sociability", 0.5) + pb.get("sociability", 0.5)) / 2.0
    bold = _clamp("personality", bold_mid + dev_additive("BOLD"))
    soc = _clamp("personality", soc_mid + dev_additive("SOC"))

    params = PhysiologyParams(
        basal_metabolic_cost=basal,
        activity_cost=(base_a.activity_cost + base_b.activity_cost) / 2.0,
        specialized_organ_cost=(base_a.specialized_organ_cost
                                + base_b.specialized_organ_cost) / 2.0,
        preferred_temp_c=(base_a.preferred_temp_c + base_b.preferred_temp_c) / 2.0,
        temp_tolerance_c=temp, water_loss_rate=water,
        recovery_rate=recov, max_speed_ms=speed)
    personality = {"boldness": round(bold, 4), "sociability": round(soc, 4)}
    trace = {"loci": {
        locus: {"genotype": child.genotype_string(locus),
                "field": LOCUS_REGISTRY[locus]["field"],
                "effect": locus_effect(locus, child),
                "mid_parent_effect": round(
                    (locus_effect(locus, genome_a)
                     + locus_effect(locus, genome_b)) / 2.0, 4),
                "deviation": round(dev_additive(locus), 4)
                if locus in ADDITIVE_LOCI else round(dev_factor(locus), 4)}
        for locus in LOCI},
        "size_multiplier": size_multiplier(child),
        "size_speed_factor": size_speed_factor(child),
        "max_speed_ms": speed}
    return params, personality, trace


def registry() -> list[dict[str, Any]]:
    """The 8-locus trait registry with effects and sources."""
    out = []
    for locus in LOCI:
        reg = dict(LOCUS_REGISTRY[locus])
        reg["locus"] = locus
        reg["alleles"] = {s: LOCUS_EFFECTS[locus][s]
                          for s in LOCUS_EFFECTS[locus]}
        out.append(reg)
    return out


def personality_baseline(profile_personality: Personality | None = None) -> dict[str, float]:
    if profile_personality is None:
        return {"boldness": 0.5, "sociability": 0.5}
    return {"boldness": profile_personality.boldness,
            "sociability": profile_personality.sociability}
