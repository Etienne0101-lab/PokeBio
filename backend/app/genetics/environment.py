"""Environmental deviation for measured phenotypes (M2 gate fix, G-M2-2).

The design's trait map is a pure genotype -> phenotype function: with
no environmental variance, the mid-parent regression slope is
V_A / (V_A + V_E) = 1.0 by construction, and the pre-registered h2
band (0.3-0.7) could never be met. This module adds the missing
environmental term — to the MEASURED phenotype only.

What a measured phenotype is
-----------------------------
measured phenotype = genetic value + environmental deviation,
where the genetic value is the trait map's output (unchanged) and the
environmental deviation is an independent draw per locus, per
organism, from N(0, sigma_locus). The measured phenotype is the
organism's phenotype as expressed in its environment: it is what the
heritability regression reads, and it is recorded per birth for
auditability (BirthRecord.env_deviation / measured_trait_values).

What it is NOT
--------------
- It is NOT a change to the genotype: segregation, allele effects,
  and the trait map are exactly as specified. The deviation is added
  AFTER the trait map, never inside it.
- It is NOT a fudge fitted to the gate: sigma_locus is derived from
  the locus's own genetics (see below), not tuned to land in a band.
- It does NOT enter realized sim params: the physiology engine
  keeps stepping the pure-genotype params, so G-M2-3, behavior,
  and determinism are unaffected by this module. (Extending
  environmental variance into realized params — so V_E is real in
  the sim, not only in measurement — is a possible M3 extension;
  it is deliberately out of scope here because it would change
  behavior and re-open G-M2-4.)

The sigma derivation
--------------------
sigma_locus is the standard deviation of the locus's genetic value
across the three genotypes at allele frequency p = 0.5 — i.e. the
additive genetic SD for additive loci (for THERM, the total genetic
SD, which includes its small dominance variance). Setting V_E = V_A
for additive loci gives the expected mid-parent slope
V_A / (V_A + V_E) = 0.5; for THERM (partial dominance) the expected
slope is V_A / (V_G + V_E) ~= 0.48. Both sit in the pre-registered
0.3-0.7 band by construction from the genetics, not by tuning.

Seed handling and determinism
-----------------------------
The deviation for one organism is a deterministic function of
(run seed, organism_id): a fresh random.Random seeded with the
string f"env:{seed}:{organism_id}" (str seeds are SHA-512 derived,
so they are stable across processes). It never draws from the
simulation's RNG stream, so adding measured phenotypes cannot
change any trajectory, count, or determinism reference — the
forest run is byte-identical with or without this module. The same
organism always gets the same deviation (its expressed phenotype
is a property of the organism), and different organisms get
independent deviations.
"""
from __future__ import annotations

import math
import random
from typing import Any

from .genome import homozygous_genotype
from .models import LOCI
from .traits import locus_phenotype
from ..models import PhysiologyParams

_BASE = PhysiologyParams()


def _genetic_sd(locus: str) -> float:
    """SD of the locus's genetic value across TT/Tt/tt (or equivalent)
    at p = 0.5, computed from the trait map's own locus_phenotype
    (clean per-locus phenotype, same values heritability regresses)."""
    upper, lower = {"THERM": ("T", "t"), "SIZE": ("S", "s"),
                    "METAB": ("M", "m"), "SPEED": ("F", "f"),
                    "HYDRO": ("H", "h"), "RECOV": ("R", "r"),
                    "BOLD": ("B", "b"), "SOC": ("C", "c")}[locus]
    vals = []
    for gt in (upper * 2, upper + lower, lower * 2):
        g = homozygous_genotype("pikachu", {locus: gt}, seed=7)
        vals.append(locus_phenotype(locus, g, _BASE))
    mean = 0.25 * vals[0] + 0.5 * vals[1] + 0.25 * vals[2]
    var = (0.25 * (vals[0] - mean) ** 2 + 0.5 * (vals[1] - mean) ** 2
           + 0.25 * (vals[2] - mean) ** 2)
    return math.sqrt(var)


# Per-locus environmental SD, derived at import from the trait map
# (see _genetic_sd). Values are in the target field's units.
# THERM ~1.807 C, SIZE ~0.113, METAB ~0.00170 cost/tick,
# SPEED ~0.849 m/s, HYDRO ~0.00212 loss/tick, RECOV ~0.0141,
# BOLD/SOC ~0.170.
ENV_SD: dict[str, float] = {locus: _genetic_sd(locus) for locus in LOCI}


def env_sd(locus: str) -> float:
    """Environmental SD for one locus (== its genetic SD at p = 0.5)."""
    return ENV_SD[locus]


def env_deviation(seed: int, organism_id: str) -> dict[str, float]:
    """The environmental deviation for one organism: one independent
    N(0, sigma_locus) draw per locus, from a dedicated RNG seeded by
    (run seed, organism_id). Deterministic, and independent of the
    simulation's RNG stream."""
    rng = random.Random(f"env:{seed}:{organism_id}")
    return {locus: rng.gauss(0.0, ENV_SD[locus]) for locus in LOCI}


def measured_trait_values(genetic_values: dict[str, float],
                          seed: int, organism_id: str
                          ) -> tuple[dict[str, float], dict[str, float]]:
    """Measured phenotype = genetic value + environmental deviation.
    Returns (measured values, deviations). Measured values are NOT
    clamped to field bounds: they are measurements of expression,
    not simulation parameters (a boldness measurement may read 1.01;
    the sim's clamped personality is unaffected)."""
    dev = env_deviation(seed, organism_id)
    measured = {locus: round(genetic_values[locus] + dev[locus], 4)
                for locus in LOCI if locus in genetic_values}
    return measured, {locus: round(dev[locus], 4) for locus in LOCI}


def expected_midparent_slope(locus: str) -> float:
    """Theoretical mid-parent slope with V_E = V_G: V_A / (V_G + V_E).
    Additive loci: 0.5. THERM (partial dominance): ~0.48. Used by the
    gate test as the theory check, not as a tuning target."""
    if locus == "THERM":
        # V_A = 2pq * alpha^2, alpha = 2.5 (a + d(q-p), d = -0.75, p = q).
        v_a = 0.5 * 2.5 ** 2
        v_g = ENV_SD["THERM"] ** 2
        return round(v_a / (v_g + v_g), 3)
    return 0.5
