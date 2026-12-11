from app.models import Habitat, PhysiologyParams, PhysiologyState
from app.services.physiology_engine import (clamp01, energy_balance_check,
                                             simulate_physiology, step_physiology)

def test_bounds_clamped_after_many_steps():
    state = PhysiologyState(energy=0.9)
    params = PhysiologyParams(basal_metabolic_cost=0.05, activity_cost=0.2)
    hab = Habitat(name="Desert", biome="desert", temperature_c=45.0)
    traj = simulate_physiology(state, params, hab, 200, [1.0]*200)
    for s in traj:
        for f in ("energy", "hunger", "hydration", "fatigue", "stress", "injury"):
            assert 0.0 <= getattr(s, f) <= 1.0, (f, getattr(s, f))

def test_energy_conservation_unclamped():
    state = PhysiologyState(energy=0.8, hunger=0.2)
    params = PhysiologyParams(basal_metabolic_cost=0.01, activity_cost=0.05)
    hab = Habitat(name="Lab", biome="temperate_forest", food_available=1.0,
                  water_available=1.0)
    after = step_physiology(state, params, hab, intake=0.1, activity=0.5)
    check = energy_balance_check(state, after, 0.1, params, activity=0.5)
    assert check["residual"] < 1e-6
    assert not check["clamped_at_bound"]

def test_rest_recovers_fatigue():
    state = PhysiologyState(fatigue=0.8, energy=0.8)
    params = PhysiologyParams()
    after = step_physiology(state, params, None, activity=0.0, resting=True)
    assert after.fatigue < state.fatigue

def test_hot_environment_raises_thermal_stress():
    state = PhysiologyState(temperature_c=37.0)
    params = PhysiologyParams(preferred_temp_c=37.0, temp_tolerance_c=5.0)
    hab = Habitat(name="Desert", biome="desert", temperature_c=45.0)
    after = step_physiology(state, params, hab)
    assert after.thermal_stress > 0.0
