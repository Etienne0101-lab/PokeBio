"""Heritability measurement (Milestone 2).

Runs on RECORDED pedigrees, never on assumed parameters:
- Parent-offspring regression: for each locus trait, regress
  offspring phenotype on mid-parent phenotype across all recorded
  births; the slope is the narrow-sense heritability h2 estimate,
  reported with n, standard error, and the seed.
- Pre-registered expectations (design): additive loci should show
  h2 ~= 0.5 under random mating with no selection; THERM with
  partial dominance ~= 0.4-0.5. A measured h2 outside 0.3-0.7 for
  an additive locus is a FAILURE of the inheritance math, not a
  parameter to tune away.
- Segregation chi-squared: observed genotype counts vs a Mendelian
  expectation (e.g. 1:2:1 for Tt x Tt), p > 0.05 to pass.

No selection happens here: this module records and measures only.
"""
from __future__ import annotations

import math
from typing import Any

from .models import LOCI, BirthRecord
from .traits import locus_phenotype


def _gamma_p(a: float, x: float) -> float:
    """Regularised lower incomplete gamma P(a, x) (Numerical Recipes
    series / continued fraction). Used for chi-squared p-values."""
    if x <= 0:
        return 0.0
    if x < a + 1.0:
        # series
        term = 1.0 / a
        total = term
        n = 1
        while n < 1000:
            term *= x / (a + n)
            total += term
            if abs(term) < abs(total) * 1e-12:
                break
            n += 1
        return total * math.exp(-x + a * math.log(x) - math.lgamma(a))
    # continued fraction for Q, then P = 1 - Q
    tiny = 1e-300
    b = x + 1.0 - a
    c = 1.0 / tiny
    d = 1.0 / b
    h = d
    for i in range(1, 1000):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < tiny:
            d = tiny
        c = b + an / c
        if abs(c) < tiny:
            c = tiny
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-12:
            break
    q = math.exp(-x + a * math.log(x) - math.lgamma(a)) * h
    return 1.0 - q


def chi_squared(observed: dict[str, int],
                expected_ratio: dict[str, float]) -> dict[str, Any]:
    """Chi-squared test of observed genotype counts against a
    Mendelian expectation. Returns chi2, df, p, and the tables."""
    total = sum(observed.values())
    keys = sorted(set(observed) | set(expected_ratio))
    ratio_total = sum(expected_ratio.values())
    chi2 = 0.0
    expected: dict[str, float] = {}
    for k in keys:
        exp = total * expected_ratio.get(k, 0.0) / ratio_total
        expected[k] = round(exp, 2)
        if exp > 0:
            chi2 += (observed.get(k, 0) - exp) ** 2 / exp
    df = max(1, len([k for k in keys if expected_ratio.get(k, 0) > 0]) - 1)
    p = 1.0 - _gamma_p(df / 2.0, chi2 / 2.0)
    return {"chi2": round(chi2, 3), "df": df, "p": round(p, 4),
            "observed": dict(observed), "expected": expected,
            "n": total, "passes": bool(p > 0.05)}


def parent_offspring_regression(
        pairs: list[tuple[dict[str, float], dict[str, float]]],
        traits: list[str] | None = None) -> dict[str, dict[str, Any]]:
    """OLS regression of offspring trait on mid-parent trait.

    pairs: (midparent trait values, offspring trait values).
    Returns per trait: slope (h2), intercept, n, standard error,
    and r. Slope ~= 0.5 is expected for additive loci under random
    mating with no selection.
    """
    traits = traits or list(LOCI)
    out: dict[str, dict[str, Any]] = {}
    for trait in traits:
        xs = [m[trait] for m, _ in pairs if trait in m]
        ys = [o[trait] for _, o in pairs if trait in o]
        n = min(len(xs), len(ys))
        if n < 3:
            out[trait] = {"h2": None, "n": n, "se": None,
                          "note": "insufficient births for regression"}
            continue
        xs, ys = xs[:n], ys[:n]
        mx = sum(xs) / n
        my = sum(ys) / n
        sxx = sum((x - mx) ** 2 for x in xs)
        if sxx == 0:
            out[trait] = {"h2": None, "n": n, "se": None,
                          "note": "no mid-parent variance"}
            continue
        sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
        slope = sxy / sxx
        intercept = my - slope * mx
        resid = sum((y - (intercept + slope * x)) ** 2 for x, y in zip(xs, ys))
        s2 = resid / max(1, n - 2)
        se = math.sqrt(s2 / sxx) if sxx > 0 else None
        syy = sum((y - my) ** 2 for y in ys)
        r = sxy / math.sqrt(sxx * syy) if sxx > 0 and syy > 0 else 0.0
        out[trait] = {"h2": round(slope, 3), "intercept": round(intercept, 3),
                      "n": n, "se": round(se, 3) if se is not None else None,
                      "r": round(r, 3)}
    return out


def regression_from_records(records: list[BirthRecord],
                            demean_by: tuple[str, ...] | None = None
                            ) -> dict[str, dict[str, Any]]:
    """Build (mid-parent, offspring) pairs from pedigree birth
    records and regress. Only SEXUAL births with both parents'
    trait values recorded are used: Ditto births have no Mendelian
    mid-parent (the Ditto contributes a copy of the partner, so the
    "mid-parent" would just be the partner) and clonal births have
    one parent — including either would bias h2 toward 1.0.
    The regression reads MEASURED phenotypes (genetic value +
    seeded environmental deviation, see genetics/environment.py)
    when the record carries them, falling back to the pure genetic
    values for legacy / imported records that predate measurement.

    demean_by: None (default, pooled) or a tuple of BirthRecord
    fields such as ("species",) or ("species", "seed"). When set,
    mid-parent and offspring traits are centred within each group
    before pooling and regressing. This is REQUIRED for a
    multi-species sample: pooling species confounds the slope with
    between-species variance — offspring are always the parents'
    species, so the pooled slope measures species identity (~1.0
    for traits with large species baselines like SPEED), not
    within-species heritability. Demeaning isolates the
    within-species additive signal the gate pre-registered.
    Groups with a single birth carry no within-group information
    and are excluded from the regression (the per-locus "n" in the
    result counts only the included pairs)."""
    pairs: list[tuple[dict[str, float], dict[str, float]]] = []
    groups: dict[tuple, list[tuple[dict[str, float], dict[str, float]]]] = {}
    for rec in records:
        if rec.mode != "sexual":
            continue
        if len(rec.parent_traits) < 2:
            continue
        off = rec.measured_trait_values or rec.trait_values
        ptraits = rec.measured_parent_traits or rec.parent_traits
        mids: dict[str, float] = {}
        for locus in LOCI:
            vals = [t[locus] for t in ptraits.values() if locus in t]
            if len(vals) == 2:
                mids[locus] = sum(vals) / 2.0
        if len(mids) == len(LOCI) and len(off) == len(LOCI):
            pair = (mids, dict(off))
            if demean_by is None:
                pairs.append(pair)
            else:
                key = tuple(getattr(rec, field) for field in demean_by)
                groups.setdefault(key, []).append(pair)
    if demean_by is not None:
        for key, cell in groups.items():
            if len(cell) < 2:
                continue
            mp_mean = {l: sum(m[l] for m, _ in cell) / len(cell)
                       for l in LOCI}
            off_mean = {l: sum(o[l] for _, o in cell) / len(cell)
                        for l in LOCI}
            for mids, off in cell:
                pairs.append((
                    {l: mids[l] - mp_mean[l] for l in LOCI},
                    {l: off[l] - off_mean[l] for l in LOCI}))
    return parent_offspring_regression(pairs)
