"""PAI experiment manager — bounded, deterministic, reproducible.

First test organism per the proposal: Pikachu bioelectric energy.
The model under test is an explicit, labelled analytic model (not
canon, not the live simulation): daily energy balance as a function
of temperature, food, activity, discharge frequency, hydration and
rest, with a discharge-cost coefficient as the candidate parameter.
Experiments run a bounded factorial grid with a fixed seed; QA
validation is a separate function/agent from the proposer and checks
the immutable EVAL_CRITERIA (improvement + zero regression on
plausibility metrics). Nothing here touches the live world.
"""
from __future__ import annotations

import hashlib
import itertools
import json
import math
from typing import Any

from .core import EVAL_CRITERIA

MAX_COMBOS = 243          # 3^5 factorial cap
MAX_REPLICATIONS = 20
VARIABLES = {
    "temperature_c": [5.0, 20.0, 35.0],
    "food_availability": [0.2, 0.5, 0.8],
    "activity": [0.2, 0.5, 0.8],
    "discharge_per_day": [0.0, 4.0, 12.0],
    "hydration": [0.3, 0.6, 0.9],
}
BASELINE = {"discharge_cost": 0.045, "basal_rate": 0.32,
            "thermoregulation": 0.006}


def energy_balance(v: dict[str, float], params: dict[str, float]) -> float:
    """Modelled daily energy balance in [-1, 1]-ish units. Labelled
    analytic model: intake from food/hydration, costs basal +
    activity + thermoregulation away from 20C + discharge."""
    intake = 1.25 * v["food_availability"] * (0.55 + 0.45 * v["hydration"])
    cost = (params["basal_rate"] + 0.38 * v["activity"]
            + params["thermoregulation"] * abs(v["temperature_c"] - 20.0)
            + params["discharge_cost"] * v["discharge_per_day"]
            * (1.15 - 0.3 * v["hydration"]))
    return round(intake - cost, 6)


def _metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    balances = [r["energy_balance"] for r in rows]
    implausible = sum(1 for b in balances if b < -0.55 or b > 0.75)
    # Plausibility: discharge must cost energy (monotonicity spot-check
    # is in qa_validate); here: fraction of survivable-but-not-trivial
    # outcomes and mean balance stability.
    survivable = sum(1 for b in balances if b >= -0.35)
    return {
        "n": len(rows),
        "mean_balance": round(sum(balances) / len(balances), 6),
        "min_balance": min(balances), "max_balance": max(balances),
        "implausible_fraction": round(implausible / len(rows), 6),
        "survivable_fraction": round(survivable / len(rows), 6),
    }


def run_experiment(*, organism: str = "pikachu",
                   candidate: dict[str, float] | None = None,
                   seed: int = 42, replications: int = 1,
                   variables: dict[str, list[float]] | None = None,
                   proposer: str = "modelling") -> dict[str, Any]:
    if organism != "pikachu":
        raise ValueError("PAI 1.0 test organism is pikachu "
                         "(bioelectric energy); others are roadmap")
    if not 1 <= replications <= MAX_REPLICATIONS:
        raise ValueError(f"replications 1..{MAX_REPLICATIONS}")
    grid_vars = variables or VARIABLES
    unknown = set(grid_vars) - set(VARIABLES)
    if unknown:
        raise ValueError(f"unknown variables {sorted(unknown)}")
    keys = sorted(grid_vars)
    combos = list(itertools.product(*(grid_vars[k] for k in keys)))
    if len(combos) > MAX_COMBOS:
        raise ValueError(f"grid {len(combos)} exceeds cap {MAX_COMBOS}")
    cand_params = {**BASELINE, **(candidate or {})}
    for k, val in cand_params.items():
        if k not in BASELINE or not (0 < float(val) < 1):
            raise ValueError(f"candidate param {k} out of bounds")

    def rows_for(params: dict[str, float]) -> list[dict[str, Any]]:
        rows = []
        for combo in combos:
            v = dict(zip(keys, combo))
            for rep in range(replications):
                # Deterministic seeded jitter on food only, ±2%.
                h = hashlib.sha256(
                    f"{seed}:{combo}:{rep}".encode()).digest()
                jitter = 1 + ((h[0] / 255.0) - 0.5) * 0.04
                vv = {**{k: VARIABLES[k][1] for k in VARIABLES}, **v}
                vv["food_availability"] = min(
                    1.0, vv["food_availability"] * jitter)
                rows.append({**v, "rep": rep,
                             "energy_balance": energy_balance(vv, params)})
        return rows

    base_rows, cand_rows = rows_for(BASELINE), rows_for(cand_params)
    base_m, cand_m = _metrics(base_rows), _metrics(cand_rows)
    exp_id = "BIOEXP-" + hashlib.sha256(json.dumps(
        [organism, cand_params, seed, keys], sort_keys=True
    ).encode()).hexdigest()[:10]
    return {
        "experiment_id": exp_id, "organism": organism,
        "objective": "Evaluate environmental effects on modelled "
                     "bioelectric energy balance (Pikachu)",
        "proposer": proposer, "seed": seed,
        "variables": {k: grid_vars[k] for k in keys},
        "replications": replications, "combos": len(combos),
        "baseline_params": BASELINE, "candidate_params": cand_params,
        "baseline_metrics": base_m, "candidate_metrics": cand_m,
        "model_label": "analytic labelled model — not canon, not the "
                       "live simulation; hypothesis test only",
        "status": "completed",
    }


def qa_validate_experiment(exp: dict[str, Any],
                           validator: str = "qa") -> dict[str, Any]:
    """Independent QA: separate agent, immutable criteria."""
    if validator == exp.get("proposer"):
        raise ValueError("proposer cannot validate its own experiment")
    if validator != "qa":
        raise ValueError("only the QA agent validates")
    base, cand = exp["baseline_metrics"], exp["candidate_metrics"]
    improvement = round(base["implausible_fraction"]
                        - cand["implausible_fraction"], 6)
    regression = round(max(0.0, base["survivable_fraction"]
                           - cand["survivable_fraction"]), 6)
    # Monotonicity: more discharge must never raise balance.
    v = {k: vals[1] for k, vals in VARIABLES.items()}
    mono = all(
        energy_balance({**v, "discharge_per_day": d}, exp["candidate_params"])
        >= energy_balance({**v, "discharge_per_day": d + 4},
                          exp["candidate_params"])
        for d in (0.0, 4.0, 8.0))
    checks = {
        "improvement_meets_criteria":
            improvement >= EVAL_CRITERIA["min_metric_improvement"],
        "no_regression": regression <= EVAL_CRITERIA["max_regression"],
        "discharge_monotonicity": mono,
        "reproducible_seed": isinstance(exp.get("seed"), int),
        "bounded_grid": exp["combos"] <= MAX_COMBOS,
    }
    return {"validator": validator, "passed": all(checks.values()),
            "checks": checks, "improvement": improvement,
            "regression": regression,
            "criteria": EVAL_CRITERIA,
            "note": "QA pass makes a proposal eligible for Stephen's "
                    "decision; it adopts nothing"}
