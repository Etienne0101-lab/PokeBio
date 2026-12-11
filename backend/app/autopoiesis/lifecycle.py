"""Autopoietic lifecycle — physiology-driven phase state machine.

The seven phases of the v0 autopoietic-organism concept, re-implemented
as GUARDS on physiology state instead of a timer. A phase is a *reading*
of the organism's condition, so behavior manifests natively:

  recycle   — dead (energy exhausted or injury fatal); biomass returns
  dormancy  — energy low AND fatigue high (enter) / recovered (exit)
  reproduce — mature, energy surplus, reproductive drive high, cooldown done
  mutate    — lifecycle boundary (maturity reached, every N ticks, budget left)
  grow      — age below maturity
  mature    — stable adult operation (default)
  initialize— age zero (birth / instantiation)

Priority order is fixed so a dead organism recycles even if it is also
exhausted, and dormancy always beats reproduction. Nothing here touches
time: the caller supplies the tick and the physiology state.
"""
from __future__ import annotations

from ..models import PhysiologyState
from .models import (
    MATURITY_TICKS, MUTATION_INTERVAL_TICKS, REPRO_COOLDOWN_TICKS,
    LifecycleState, Phase,
)

# Guard thresholds (analytical, documented in docs/AUTOPOIESIS.md).
DORMANCY_ENTER_ENERGY = 0.25
DORMANCY_ENTER_FATIGUE = 0.60
DORMANCY_EXIT_ENERGY = 0.55
DORMANCY_EXIT_FATIGUE = 0.40
REPRO_ENERGY = 0.70
REPRO_DRIVE = 0.50  # reached only after sustained surplus (see ecosystem
# step: drive builds 6x faster while energy > 0.7, so reproduction is
# surplus-gated, not clock-gated)


def evaluate_transition(lc: LifecycleState, state: PhysiologyState,
                        step: int, mutation_budget_left: int) -> tuple[str, str] | None:
    """Return (new_phase, reason) if a transition fires, else None.

    Pure function of (lifecycle, physiology, step, budget) — no RNG, no
    I/O — so phase transitions are unit-testable and reproducible.
    """
    if state.energy <= 0.0 or state.injury >= 1.0:
        if lc.phase != Phase.RECYCLE.value:
            return (Phase.RECYCLE.value,
                    "energy exhausted" if state.energy <= 0.0 else "fatal injury")
        return None

    if lc.phase == Phase.DORMANCY.value:
        if state.energy > DORMANCY_EXIT_ENERGY and state.fatigue < DORMANCY_EXIT_FATIGUE:
            nxt = Phase.GROW.value if lc.age_ticks < MATURITY_TICKS else Phase.MATURE.value
            return (nxt, f"recovered (energy {state.energy:.2f}, fatigue {state.fatigue:.2f})")
        return None

    if state.energy < DORMANCY_ENTER_ENERGY and state.fatigue > DORMANCY_ENTER_FATIGUE:
        return (Phase.DORMANCY.value,
                f"exhausted (energy {state.energy:.2f}, fatigue {state.fatigue:.2f})")

    if (lc.age_ticks >= MATURITY_TICKS and state.energy > REPRO_ENERGY
            and state.reproductive_drive > REPRO_DRIVE
            and step - lc.last_repro_step >= REPRO_COOLDOWN_TICKS):
        return (Phase.REPRODUCE.value,
                f"mature with surplus (energy {state.energy:.2f}, drive {state.reproductive_drive:.2f})")

    if (lc.age_ticks >= MATURITY_TICKS and mutation_budget_left > 0
            and lc.age_ticks % MUTATION_INTERVAL_TICKS == 0
            and lc.phase != Phase.MUTATE.value):
        return (Phase.MUTATE.value,
                f"lifecycle boundary at age {lc.age_ticks} (budget {mutation_budget_left} left)")

    if lc.age_ticks < MATURITY_TICKS:
        if lc.phase not in (Phase.GROW.value, Phase.INITIALIZE.value):
            return (Phase.GROW.value, f"age {lc.age_ticks} below maturity {MATURITY_TICKS}")
        if lc.phase == Phase.INITIALIZE.value and lc.age_ticks > 0:
            return (Phase.GROW.value, "instantiation complete")
        return None

    if lc.phase in (Phase.INITIALIZE.value, Phase.GROW.value, Phase.MUTATE.value,
                    Phase.REPRODUCE.value):
        return (Phase.MATURE.value, "stable adult operation")
    return None


def phase_effects(phase: str) -> dict[str, object]:
    """Per-tick simulation modifiers for a phase.

    Dormancy is the only phase that changes the tick: activity drops to
    zero and the organism rests, so it pays no activity cost and recovers
    fatigue — energy is conserved, not created. Every other phase runs
    the normal tick.
    """
    if phase == Phase.DORMANCY.value:
        return {"activity": 0.0, "resting": True, "can_move": False,
                "can_interact": False, "note": "dormant: no activity cost, resting recovery"}
    return {"activity": None, "resting": False, "can_move": True,
            "can_interact": True, "note": ""}


def recycled_biomass_kg(canonical_weight_kg: float | None,
                        energy_before_death: float) -> float:
    """Biomass returned to the ecosystem on recycle (analytical).

    A dead organism returns a fraction of its body mass as nutrients.
    The fraction scales with how much energy it still held — a starved
    corpse returns less. Default 1.0 kg when no canonical weight exists.
    """
    mass = canonical_weight_kg if canonical_weight_kg else 1.0
    return round(mass * 0.6 * (0.3 + 0.7 * max(0.0, energy_before_death)), 3)
