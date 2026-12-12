"""Selection response (M3, selection.py): the breeder's equation,
measured.

S = mean mid-parent trait of the births in generation g+1 minus
mean trait of the population they were drawn from (generation g).
Predicted R = h2 * S with the MEASURED heritability (the M2
controlled-cross values, n=200, documented below — a forest
h2 can be supplied instead and is then named in h2_source).
Realised R = mean offspring trait (g+1) minus mean population
trait (g). All trait values are the MEASURED phenotypes (genetic
value + seeded environmental deviation), exactly as heritability
regresses on them. This module records selection; it never applies
it — there is no selection inside M3 code.

G-M3-0 (energy_trait_selection_report) is the dedicated
measurement resolving the M2 METAB/RECOV deviation: forest
slopes 0.167 / 0.231 vs controlled 0.457 / 0.608, with parents'
mean basal cost shifted -0.38 SD toward efficiency. The gate is
the measurement, not a preferred answer.
"""
from __future__ import annotations

import math
import statistics

from ..genetics.models import LOCI, BirthRecord
from .models import EnergyTraitSelectionReport, SelectionResponse

# Measured heritability from the M2 controlled-cross gate run
# (docs/EVOLUTION_M2.md, G-M2-2: n=200 crosses per locus,
# SEs 0.087-0.109). These are measurements, not assumptions; a
# forest h2 may be supplied to selection_response() instead and is
# then named in h2_source.
CONTROLLED_H2: dict[str, float] = {
    "THERM": 0.503, "SIZE": 0.478, "METAB": 0.457, "SPEED": 0.502,
    "HYDRO": 0.487, "RECOV": 0.608, "BOLD": 0.546, "SOC": 0.506,
}

# Loci whose trait is an energy-economics trait (the G-M3-0 set):
# METAB (basal cost) and RECOV (recovery rate) gate reproductive
# drive, because drive builds only under energy surplus.
ENERGY_LOCI = ("METAB", "RECOV")


def _measured(rec: BirthRecord, locus: str) -> float | None:
    vals = rec.measured_trait_values or rec.trait_values
    if locus in vals:
        return vals[locus]
    return None


def _demeaned(values: dict[str, float], rec: BirthRecord) -> float:
    """No-op helper kept for symmetry with heritability: demeaning
    is done by the caller when groups are supplied."""
    return values


def _group_key(rec: BirthRecord) -> tuple[str, int]:
    return (rec.species, rec.seed)


def _demean(records: list[BirthRecord], locus: str,
            field: str = "measured") -> dict[tuple[str, int], float]:
    """Trait values centred within (species, seed) groups — the
    same demeaning the M2 forest heritability used, so a
    multi-species sample cannot confound the shift with
    between-species variance. Returns {(organism_id, seed): value}.

    The key MUST include the seed: the same organism_id recurs in
    every seed's run (pikachu_1 exists in seed 42 and in seed 7),
    and keying by id alone silently keeps only one run's value —
    cross-seed contamination that the G-M3-0 gate test exposed."""
    groups: dict[tuple[str, int], list[float]] = {}
    raw: dict[tuple[str, int], float] = {}
    for rec in records:
        if field == "measured":
            v = _measured(rec, locus)
        elif field == "genetic":
            v = rec.trait_values.get(locus)
        else:
            v = rec.env_deviation.get(locus)
        if v is None:
            continue
        raw[(rec.organism_id, rec.seed)] = v
        groups.setdefault(_group_key(rec), []).append(v)
    means = {k: statistics.fmean(v) for k, v in groups.items()}
    out: dict[tuple[str, int], float] = {}
    for rec in records:
        key = (rec.organism_id, rec.seed)
        if key in raw:
            out[key] = raw[key] - means[_group_key(rec)]
    return out


def _sd(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    return statistics.stdev(values)


def selection_differential(records: list[BirthRecord], locus: str,
                           generation: int, deme: str = "") -> float | None:
    """S for generation g -> g+1: mean mid-parent trait of the
    births in g+1 minus mean trait of the g population. None when
    there are no g+1 births with both parents recorded."""
    pop = [r for r in records if r.deme == deme and r.generation == generation]
    births = [r for r in records if r.deme == deme
              and r.generation == generation + 1 and r.mode == "sexual"
              and len(r.parents) == 2]
    if not births or not pop:
        return None
    pop_vals = [v for r in pop if (v := _measured(r, locus)) is not None]
    if not pop_vals:
        return None
    pop_mean = statistics.fmean(pop_vals)
    mid: list[float] = []
    for b in births:
        pts = [p for p in b.parent_traits.values()]
        # measured mid-parent: use the stored measured parent traits
        mpt = b.measured_parent_traits or b.parent_traits
        vals = [mpt[p][locus] for p in b.parents
                if p in mpt and locus in mpt[p]]
        if len(vals) == 2:
            mid.append(statistics.fmean(vals))
    if not mid:
        return None
    return round(statistics.fmean(mid) - pop_mean, 6)


def selection_response(records: list[BirthRecord], locus: str,
                       generation: int, deme: str = "",
                       h2: float | None = None,
                       h2_source: str = "controlled_cross"
                       ) -> SelectionResponse | None:
    """Breeder's-equation report for one locus, one generation
    step. None when the generation step has no sexual births."""
    pop = [r for r in records if r.deme == deme and r.generation == generation]
    births = [r for r in records if r.deme == deme
              and r.generation == generation + 1 and r.mode == "sexual"
              and len(r.parents) == 2]
    if not births or not pop:
        return None
    pop_vals = [v for r in pop if (v := _measured(r, locus)) is not None]
    off_vals = [v for r in births if (v := _measured(r, locus)) is not None]
    if not pop_vals or not off_vals:
        return None
    s = selection_differential(records, locus, generation, deme)
    if s is None:
        return None
    h2_used = h2 if h2 is not None else CONTROLLED_H2[locus]
    pop_mean = statistics.fmean(pop_vals)
    realised = statistics.fmean(off_vals) - pop_mean
    se = _sd(off_vals) / math.sqrt(len(off_vals)) if len(off_vals) > 1 else 0.0
    return SelectionResponse(
        locus=locus, deme=deme, generation=generation,
        selection_differential=round(s, 6), h2_used=h2_used,
        h2_source=h2_source,
        predicted_response=round(h2_used * s, 6),
        realised_response=round(realised, 6), se=round(se, 6),
        n_offspring=len(off_vals), n_parents=len({p for b in births for p in b.parents}),
        within_one_se=abs(realised - h2_used * s) <= se if se > 0 else False)


def selection_responses(records: list[BirthRecord], deme: str = "",
                        h2_map: dict[str, float] | None = None
                        ) -> list[SelectionResponse]:
    """All (locus, generation) breeder's-equation reports present
    in the records."""
    out: list[SelectionResponse] = []
    gens = sorted({r.generation for r in records if r.deme == deme})
    for locus in LOCI:
        for gen in gens:
            h2 = (h2_map or {}).get(locus)
            rep = selection_response(records, locus, gen, deme, h2=h2,
                                     h2_source="forest" if h2 is not None
                                     else "controlled_cross")
            if rep is not None:
                out.append(rep)
    return out


# ----------------------------------------------------------------------
# G-M3-0: the energy-trait selection measurement
# ----------------------------------------------------------------------

def permutation_null_check(records: list[BirthRecord], locus: str,
                           n_trials: int = 5, seed: int = 20261211
                           ) -> dict[str, Any]:
    """Permutation null for a measured slope: shuffle the env
    deviations across organisms (breaking any real correlation
    between an organism's env deviation and its genotype or its
    parents' genotypes), recompute measured trait values, and
    re-run the demeaned parent-offspring regression. Returns the
    observed slope, the null median/range, and whether the
    observed slope sits inside the null range. A slope inside
    the null cannot be attributed to genotype-environment
    cross-covariance or to selection on the measured phenotype
    — it is a property of the genetic component in the finite,
    family-structured sample."""
    import random as _random
    from ..genetics.heritability import regression_from_records
    sexual = [r for r in records if r.mode == "sexual" and len(r.parents) == 2]
    obs = regression_from_records(sexual, demean_by=("species", "seed"))
    observed = float(obs.get(locus, {}).get("h2", 0.0) or 0.0)
    rng = _random.Random(seed)
    nulls: list[float] = []
    # Deviations are keyed by (organism_id, seed): the same id
    # recurs in every seed's run, and keying by id alone resolves
    # a parent to the wrong run's deviation — cross-seed
    # contamination that the G-M3-0 gate test exposed (RECOV's
    # null did not contain the observed slope until this fix).
    for _ in range(n_trials):
        devs = [dict(r.env_deviation) for r in records]
        rng.shuffle(devs)
        dev_by_key = {(r.organism_id, r.seed): d
                      for r, d in zip(records, devs)}
        shuffled: list[BirthRecord] = []
        for rec in records:
            r2 = rec.model_copy(deep=True)
            dev = dev_by_key[(rec.organism_id, rec.seed)]
            r2.env_deviation = dev
            r2.measured_trait_values = {
                l: round(r2.trait_values[l] + dev[l], 4)
                for l in r2.trait_values}
            mpt: dict[str, dict[str, float]] = {}
            for pid, pt in r2.parent_traits.items():
                pdev = dev_by_key.get((pid, r2.seed))
                if pdev is not None:
                    mpt[pid] = {l: round(pt[l] + pdev[l], 4) for l in pt}
            r2.measured_parent_traits = mpt
            shuffled.append(r2)
        sex_shuffled = [r for r in shuffled
                        if r.mode == "sexual" and len(r.parents) == 2]
        res = regression_from_records(sex_shuffled, demean_by=("species", "seed"))
        nulls.append(float(res.get(locus, {}).get("h2", 0.0) or 0.0))
    nulls.sort()
    return {"observed": round(observed, 4),
            "null_median": round(statistics.median(nulls), 4) if nulls else 0.0,
            "null_min": round(nulls[0], 4) if nulls else 0.0,
            "null_max": round(nulls[-1], 4) if nulls else 0.0,
            "n_trials": n_trials,
            "inside_null": bool(nulls and nulls[0] <= observed <= nulls[-1])}


def energy_trait_selection_report(records: list[BirthRecord],
                                  locus: str,
                                  permutation: dict[str, Any] | None = None
                                  ) -> EnergyTraitSelectionReport:
    """Measure the variance pathway behind the M2 METAB/RECOV
    deviation.

    Quantities (all demeaned by species+seed, measured phenotypes):
    - parent mean shift in SD (parents = organisms that parented
      >= 1 sexual birth; population = all recorded organisms).
    - parent genetic SD ratio and parent environmental SD ratio:
      the Bulmer check — directional selection on the genetic
      component shrinks Var(G) among parents while Var(E) is
      untouched, which attenuates the parent-offspring slope
      because the slope's denominator carries V_E.
    - predicted slope from the variance components:
      slope_pred = VGmid_sel / (VGmid_sel + VEmid_sel), where
      VGmid = Var(G_ind)/2 (mid-parent genetic variance) and
      VEmid = Var(E_ind)/2, each scaled by the parents' observed
      variance ratio. Compared against the measured slope from
      regression_from_records (demeaned by species+seed).
    - parent rate by basal-cost quartile (METAB only): the
      drive-gating check — if the lowest-cost quartile becomes
      parents far more often, drive gates on energy economics.
    - correlated-trait check: the METAB shift predicted from the
      most-shifted other locus via their correlation; if it
      accounts for >= 70% of the observed shift, the pathway is
      correlated-trait selection, not direct drive gating.
    """
    # Parents: unique (id, seed) keys that parented a sexual birth.
    # A parent belongs to its birth record's run (same seed), so
    # the key carries the seed — an id alone collides across runs.
    parent_ids: set[tuple[str, int]] = set()
    for r in records:
        if r.mode == "sexual":
            parent_ids.update((pid, r.seed) for pid in r.parents)
    pop_ids = [(r.organism_id, r.seed) for r in records]
    n_parents = len(parent_ids & set(pop_ids))
    n_pop = len(pop_ids)

    meas = _demean(records, locus, "measured")
    gen = _demean(records, locus, "genetic")
    env = _demean(records, locus, "environment")
    pop_meas = [meas[i] for i in pop_ids if i in meas]
    par_meas = [meas[i] for i in parent_ids if i in meas]
    pop_gen = [gen[i] for i in pop_ids if i in gen]
    par_gen = [gen[i] for i in parent_ids if i in gen]
    pop_env = [env[i] for i in pop_ids if i in env]
    par_env = [env[i] for i in parent_ids if i in env]

    pop_sd = _sd(pop_meas) or 1.0
    shift_sd = ((statistics.fmean(par_meas) - statistics.fmean(pop_meas)) / pop_sd
                if par_meas and pop_meas else 0.0)
    gen_ratio = (_sd(par_gen) / _sd(pop_gen)) if par_gen and pop_gen and _sd(pop_gen) else 0.0
    env_ratio = (_sd(par_env) / _sd(pop_env)) if par_env and pop_env and _sd(pop_env) else 0.0

    # Variance-component prediction of the attenuated slope.
    # VGind / VEind from the population (demeaned, genetic vs env);
    # mid-parent variances are half the individual variances.
    vg_ind = statistics.pvariance(pop_gen) if len(pop_gen) > 1 else 0.0
    ve_ind = statistics.pvariance(pop_env) if len(pop_env) > 1 else 0.0
    vg_mid_sel = 0.5 * vg_ind * gen_ratio ** 2
    ve_mid_sel = 0.5 * ve_ind * env_ratio ** 2
    denom = vg_mid_sel + ve_mid_sel
    predicted = vg_mid_sel / denom if denom > 0 else 0.0

    # Measured slope from the M2 regression (demeaned species+seed).
    # The regression returns the slope under the key "h2".
    from ..genetics.heritability import regression_from_records
    reg = regression_from_records(records, demean_by=("species", "seed"))
    measured = float(reg.get(locus, {}).get("h2", 0.0) or 0.0)

    # Drive-gating check (METAB only): parent rate by basal-cost
    # quartile. Genetic METAB value = basal cost; lowest quartile
    # = cheapest (most efficient).
    low_q = high_q = 0.0
    if locus == "METAB" and pop_gen:
        ordered = sorted(pop_ids, key=lambda i: gen.get(i, 0.0))
        q = max(1, len(ordered) // 4)
        low = set(ordered[:q])
        high = set(ordered[-q:])
        low_q = len(low & parent_ids) / len(low) if low else 0.0
        high_q = len(high & parent_ids) / len(high) if high else 0.0

    # Correlated-trait check: for each other locus, the shift in
    # `locus` predicted from that locus's shift via their
    # correlation. Only meaningful when `locus` itself shows a
    # real shift (>= 0.1 SD); otherwise the ratio explodes on a
    # near-zero denominator and is reported as 0.
    evidence: dict[str, Any] = {"locus_shifts_sd": {}}
    best_other: str | None = None
    best_explained = 0.0
    best_explained_raw = 0.0
    for other in LOCI:
        if other == locus:
            continue
        o_meas = _demean(records, other, "measured")
        o_pop = [o_meas[i] for i in pop_ids if i in o_meas]
        o_par = [o_meas[i] for i in parent_ids if i in o_meas]
        if not o_pop or not o_par:
            continue
        o_sd = _sd(o_pop) or 1.0
        o_shift = (statistics.fmean(o_par) - statistics.fmean(o_pop)) / o_sd
        evidence["locus_shifts_sd"][other] = round(o_shift, 4)
        if abs(shift_sd) < 0.1:
            continue
        # Correlation between the two loci across the population.
        common = [i for i in pop_ids if i in meas and i in o_meas]
        if len(common) > 2:
            x = [meas[i] for i in common]
            y = [o_meas[i] for i in common]
            mx, my = statistics.fmean(x), statistics.fmean(y)
            num = sum((a - mx) * (b - my) for a, b in zip(x, y))
            den = math.sqrt(sum((a - mx) ** 2 for a in x)
                            * sum((b - my) ** 2 for b in y))
            r = num / den if den else 0.0
            # Shift in `locus` predicted from `other`'s shift:
            # r * shift_other * (SD_locus / SD_other).
            pred_shift = r * o_shift * (pop_sd / o_sd)
            explained = abs(pred_shift / shift_sd)
            if explained > best_explained:
                best_explained = min(explained, 1.0)
                best_explained_raw = explained
                best_other = other
    evidence["best_correlated_locus"] = best_other
    evidence["best_correlated_explained_fraction"] = round(best_explained, 4)
    evidence["best_correlated_explained_fraction_raw"] = round(best_explained_raw, 4)
    if permutation is not None:
        evidence["permutation_null"] = permutation
    evidence["predicted_slope_components"] = {
        "vg_mid_selected": round(vg_mid_sel, 6),
        "ve_mid_selected": round(ve_mid_sel, 6)}

    # Pathway verdict.
    if best_other is not None and best_explained >= 0.70:
        pathway = "correlated_trait_selection"
    elif (abs(shift_sd) >= 0.2 and gen_ratio < 1.0
          and abs(predicted - measured) <= 0.15):
        pathway = "drive_gated_parent_sampling"
    elif gen_ratio < 0.5:
        pathway = "truncation"
    elif (permutation is not None and permutation.get("inside_null")
          and abs(shift_sd) < 0.1 and gen_ratio >= 0.9):
        # The slope sits inside the permutation null (env
        # deviations shuffled, so no real genotype-environment
        # correlation and no selection on the measured phenotype
        # can explain it), the parent shift is ~0, and there is
        # no truncation: the attenuation is a property of the
        # demeaned regression in small, family-structured cells
        # — the realized within-cell genetic variance for the
        # locus is small relative to the env scale calibrated at
        # p = 0.5 — not a selection effect.
        pathway = "variance_calibration"
    else:
        pathway = "unresolved"

    return EnergyTraitSelectionReport(
        locus=locus,
        parent_mean_shift_sd=round(shift_sd, 4),
        parent_genetic_sd_ratio=round(gen_ratio, 4),
        parent_env_sd_ratio=round(env_ratio, 4),
        predicted_slope=round(predicted, 4),
        measured_slope=round(measured, 4),
        slope_prediction_error=round(abs(predicted - measured), 4),
        parent_rate_lowest_cost_quartile=round(low_q, 4),
        parent_rate_highest_cost_quartile=round(high_q, 4),
        n_parents=n_parents, n_population=n_pop,
        pathway=pathway, pathway_evidence=evidence)
