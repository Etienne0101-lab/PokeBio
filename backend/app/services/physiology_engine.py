"""Physiological simulation engine (spec §8).

State variables are normalised 0..1 (temperature in °C). Update rules:
  Energy(t+1)     = Energy + Intake - Basal - Activity - Specialized
  Hydration(t+1)  = Hydration + WaterIntake - RespiratoryLoss
                    - ExcretoryLoss - EnvironmentalWaterLoss
  Fatigue(t+1)    = Fatigue + Exertion - Recovery
All values are clamped to physiological bounds; energy is conserved
within the modelled system (no creation from nothing).
"""
from __future__ import annotations

import math

from ..models import Habitat, PhysiologyParams, PhysiologyState


def clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))


def step_physiology(state: PhysiologyState, params: PhysiologyParams,
                    habitat: Habitat | None = None,
                    intake: float = 0.0, water_intake: float = 0.0,
                    activity: float = 0.0, specialized_use: float = 0.0,
                    resting: bool = False) -> PhysiologyState:
    """Advance one simulation tick. All inputs are 0..1-scale rates."""
    s = state.model_copy(deep=True)
    env_temp = habitat.temperature_c if habitat else params.preferred_temp_c
    light = habitat.light_level if habitat else 0.7
    water_avail = habitat.water_available if habitat else 0.5
    food_avail = habitat.food_available if habitat else 0.5

    # --- temperature / thermal stress ----------------------------------
    # Internal temperature drifts toward ambient, but the organism spends
    # energy on thermoregulation to pull back toward its preferred
    # temperature (behavioural/physiological thermoregulation, spec §8.4).
    drift = (env_temp - s.temperature_c) * 0.02
    new_temp = s.temperature_c + drift
    deviation_before = abs(new_temp - params.preferred_temp_c)
    thermo_cost = 0.0
    if deviation_before > 1.0 and s.energy > 0.2:
        pull = (params.preferred_temp_c - new_temp) * 0.10
        new_temp += pull
        thermo_cost = 0.005 * deviation_before / max(params.temp_tolerance_c, 1.0)
    s.temperature_c = new_temp
    deviation = abs(s.temperature_c - params.preferred_temp_c)
    s.thermal_stress = clamp01(deviation / max(params.temp_tolerance_c, 1e-6))

    # --- energy ------------------------------------------------------
    basal = params.basal_metabolic_cost
    activity_cost = params.activity_cost * activity
    specialized_cost = params.specialized_organ_cost * specialized_use
    # Photosynthetic gain is an analytical model, capped and light-gated.
    photo_gain = 0.0
    if s.specialized_reserve_name == "photosynthetic_reserve" and light > 0:
        photo_gain = 0.02 * light * (1.0 - s.energy)  # saturating, never > input
    energy = s.energy + intake * food_avail + photo_gain \
        - basal - activity_cost - specialized_cost - thermo_cost
    s.energy = clamp01(energy)

    # --- hydration ----------------------------------------------------
    env_loss = params.water_loss_rate * (1.0 + max(0.0, env_temp - 25) / 25.0)
    s.hydration = clamp01(s.hydration + water_intake * water_avail
                          - env_loss - 0.005 * activity)

    # --- hunger / fatigue ---------------------------------------------
    # Hunger must track energy expenditure: if it rises slower than energy
    # falls, organisms starve before hunger triggers foraging. The satiation
    # factor (0.5) is tuned so a foraging bout lasts several ticks: with
    # intake 0.10, hunger falls ~0.018/tick while eating vs rising ~0.032/tick
    # while fasting, giving a duty cycle that sustains energy.
    total_cost = basal + activity_cost + specialized_cost + thermo_cost
    s.hunger = clamp01(s.hunger + total_cost - intake * 0.5)
    exertion = 0.05 * activity
    recovery = params.recovery_rate * (1.5 if resting else 0.5)
    s.fatigue = clamp01(s.fatigue + exertion - recovery)

    # --- stress / injury / social / reproductive -----------------------
    stress_delta = 0.02 * s.thermal_stress + 0.01 * (1.0 - s.energy) \
        - 0.02 - (0.03 if resting else 0.0)  # baseline recovery; without it
    # stress saturates monotonically over any long run.
    s.stress = clamp01(s.stress + stress_delta)
    if s.injury > 0:
        s.injury = clamp01(s.injury - 0.005)  # slow healing, analytical
    s.social_need = clamp01(s.social_need + 0.01 - (0.05 if activity > 0.7 else 0.0))
    s.reproductive_drive = clamp01(s.reproductive_drive + 0.001)

    # --- specialised reserves ------------------------------------------
    if s.electrical_reserve is not None:
        # Discharge costs energy; recharge is slow and capped.
        s.electrical_reserve = clamp01(
            s.electrical_reserve - 0.15 * specialized_use + 0.02)
    if s.specialized_reserve is not None:
        s.specialized_reserve = clamp01(
            s.specialized_reserve - 0.10 * specialized_use + 0.02 + photo_gain)
    return s


def energy_balance_check(before: PhysiologyState, after: PhysiologyState,
                         intake: float, params: PhysiologyParams,
                         activity: float = 0.0,
                         specialized_use: float = 0.0) -> dict[str, float]:
    """Audit: energy change must equal intake - costs (within float error),
    unless clamped at 0/1 bounds (reported, not hidden)."""
    expected = (before.energy + intake
                - params.basal_metabolic_cost
                - params.activity_cost * activity
                - params.specialized_organ_cost * specialized_use)
    clamped = expected < 0.0 or expected > 1.0
    return {
        "expected_energy": round(max(0.0, min(1.0, expected)), 6),
        "actual_energy": round(after.energy, 6),
        "residual": round(abs(max(0.0, min(1.0, expected)) - after.energy), 9),
        "clamped_at_bound": clamped,
    }


def simulate_physiology(state: PhysiologyState, params: PhysiologyParams,
                        habitat: Habitat | None, steps: int,
                        activity_profile: list[float] | None = None
                        ) -> list[PhysiologyState]:
    """Run N deterministic ticks; returns the state trajectory."""
    traj = [state.model_copy(deep=True)]
    cur = state
    for i in range(steps):
        act = (activity_profile[i] if activity_profile and i < len(activity_profile)
               else 0.3)
        cur = step_physiology(cur, params, habitat,
                              intake=0.02 if cur.hunger > 0.5 else 0.0,
                              water_intake=0.02 if cur.hydration < 0.7 else 0.0,
                              activity=act, resting=act < 0.1)
        traj.append(cur)
    return traj


def thermal_risk(state: PhysiologyState, params: PhysiologyParams) -> str:
    if state.thermal_stress > 0.8:
        return "critical"
    if state.thermal_stress > 0.5:
        return "high"
    if state.thermal_stress > 0.2:
        return "moderate"
    return "low"
