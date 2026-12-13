"""Environment generation orchestration — payloads, lifecycle, budget.

Builds WorldForge job payloads from biome prompt specs, models the asset
lifecycle state machine, estimates cost, and guards the free-credit
budget. This module stays pure and testable; the executor is
services/environment_orchestration.py (on-demand frontend request,
2026-12-12: the tap is the per-job approval, budget guard caps spend).

Async generate: the compartment path submits one worker job and
returns queued + job id immediately; status converges via frontend
polling. See docs/ENVIRONMENT_ASSETS.md.
"""
from __future__ import annotations

from typing import Any

from .environment_assets import BIOME_SPECS, derive_prompt_spec

# Measured anchor: hw-24dbc464315e took 1014s end-to-end on A100-40GB.
# Modal A100-40GB ~$2.10/hr (docs/WORLDFORGE_HOSTING.md). Estimates are
# labelled estimates, never billing claims.
GPU_RATES_USD_PER_HOUR = {"A100-40GB": 2.10, "A10G": 1.10}
MEASURED_JOB_SECONDS = 1014
EST_JOB_MINUTES = (12.0, 20.0)  # bracket around measured 16.9 min
MODAL_FREE_CREDIT_USD_PER_MONTH = 30.0

# Credit-budget guard defaults (Stephen's free-credit minimization):
# cap compartment generations per month well inside the $30 credit so
# WorldForge experiments + backend automation keep headroom.
DEFAULT_MAX_WORLDS_PER_MONTH = 12
DEFAULT_CREDIT_RESERVE_FRACTION = 0.5  # keep >=50% of credit unspent

LIFECYCLE = ("spec_only", "queued", "generating", "decimating", "live",
             "failed")
# Registry status vocabulary is the contract vocabulary (on-demand
# orchestration, 2026-12-12). Transitions are forward-only; failure
# lands in failed with a recorded reason and retry re-queues.
REGISTRY_STATUS = {
    "spec_only": "spec_only", "queued": "queued",
    "generating": "generating", "decimating": "decimating",
    "live": "live", "failed": "failed",
}
_ALLOWED = {
    "spec_only": {"queued"},
    "queued": {"generating", "spec_only", "failed"},
    "generating": {"decimating", "spec_only", "failed"},
    "decimating": {"live", "spec_only", "failed"},
    "live": set(),
    "failed": {"queued"},
}


def can_transition(current: str, nxt: str) -> bool:
    return nxt in _ALLOWED.get(current, set())


def transition(current: str, nxt: str) -> str:
    if current not in _ALLOWED:
        raise ValueError(f"unknown lifecycle state {current!r}")
    if not can_transition(current, nxt):
        raise ValueError(f"illegal lifecycle transition {current} -> {nxt}")
    return nxt


def estimate_cost(gpu: str = "A100-40GB") -> dict[str, Any]:
    """Per-compartment generation cost estimate (labelled, bracketed)."""
    rate = GPU_RATES_USD_PER_HOUR[gpu]
    lo = EST_JOB_MINUTES[0] / 60.0 * rate
    hi = EST_JOB_MINUTES[1] / 60.0 * rate
    measured = MEASURED_JOB_SECONDS / 3600.0 * rate
    return {
        "gpu": gpu,
        "rate_usd_per_hour": rate,
        "est_minutes": list(EST_JOB_MINUTES),
        "est_cost_usd": [round(lo, 2), round(hi, 2)],
        "measured_anchor_usd": round(measured, 2),
        "basis": "estimate: 1014s measured job on A100-40GB; "
                 "Modal per-second billing inside $30/mo free credit",
    }


def budget_guard(worlds_generated_this_month: int,
                 gpu: str = "A100-40GB",
                 max_worlds_per_month: int = DEFAULT_MAX_WORLDS_PER_MONTH,
                 reserve_fraction: float = DEFAULT_CREDIT_RESERVE_FRACTION,
                 ) -> dict[str, Any]:
    """Decide whether another compartment generation fits the budget.

    Pure function — the executor supplies the month's count. Blocks when
    the count cap is hit or projected spend would breach the reserve.
    """
    est = estimate_cost(gpu)
    worst_case = est["est_cost_usd"][1]
    projected = (worlds_generated_this_month + 1) * worst_case
    spendable = MODAL_FREE_CREDIT_USD_PER_MONTH * (1.0 - reserve_fraction)
    reasons = []
    if worlds_generated_this_month >= max_worlds_per_month:
        reasons.append(
            f"monthly cap {max_worlds_per_month} worlds reached")
    if projected > spendable:
        reasons.append(
            f"projected ${projected:.2f} exceeds spendable credit "
            f"${spendable:.2f} (reserve {reserve_fraction:.0%} of "
            f"${MODAL_FREE_CREDIT_USD_PER_MONTH:.0f})")
    return {
        "allowed": not reasons,
        "reasons": reasons,
        "worlds_generated_this_month": worlds_generated_this_month,
        "max_worlds_per_month": max_worlds_per_month,
        "projected_spend_usd": round(projected, 2),
        "spendable_credit_usd": round(spendable, 2),
        "requires_stephen_approval": True,
    }


def build_job_payload(biome: str, gpu: str = "A100-40GB") -> dict[str, Any]:
    """WorldForge job payload for one biome compartment. Not submitted."""
    if biome not in BIOME_SPECS:
        raise ValueError(f"unknown biome {biome!r}")
    spec = derive_prompt_spec(biome)
    return {
        "prompt": spec["prompt"],
        "stage": "full",
        "async": True,
        "callback": "poll",
        "metadata": {
            "biome": biome,
            "purpose": "environment_compartment",
            "prompt_spec": spec,
            "decimation_profile": "phone",
            "cost_estimate": estimate_cost(gpu),
            "requires_stephen_approval": True,
        },
    }
