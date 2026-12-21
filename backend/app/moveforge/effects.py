"""Physiological cost model — integrated with the existing physiology
state variables (energy / hydration / fatigue, each 0..1 in
app.simulation.ecosystem), not a competing energy system.

Costs are modelled parameters (labelled as such): scaled by canonical
power/PP/category, discounted for STAB (specialized anatomy), and
modulated by environment (rain eases water/electric organ load, sun
eases fire/grass, heat raises thermal cost...). Executing a move the
organism cannot afford is refused by the planner/executor unless
explicitly forced, mirroring exhaustion behaviour.
"""
from __future__ import annotations

_ORGAN_TYPES = {"electric": "electric_organ", "fire": "fuel_gland",
                "water": "fluid_reservoir", "poison": "venom_gland",
                "grass": "photosynthetic_tissue", "ice": "cryo_gland",
                "psychic": "neural", "dragon": "draconic_organ"}


def cost_model(move: dict, stab: bool = False,
               weather: str | None = None,
               terrain: str | None = None) -> dict:
    power = move["power"] or 0
    pp = move["pp"] or 10
    cat = move["category"]
    base = 0.012 + power / 1400 + (0.02 if cat == "special" else 0.0)
    if cat == "status":
        base = 0.008 + (0.01 if move["target"] in
                        ("entire-field", "all-pokemon") else 0.0)
    if pp <= 5:
        base *= 1.7          # scarce, maximal-effort techniques
    elif pp <= 10:
        base *= 1.3
    if stab:
        base *= 0.82         # specialized anatomy is cheaper to run
    w = (weather or "").lower()
    env_mod, env_notes = 1.0, []
    if w in ("rain", "heavy_rain", "thunderstorm") and \
            move["type"] in ("water", "electric"):
        env_mod *= 0.85; env_notes.append("rain eases organ load")
    if w in ("rain", "heavy_rain") and move["type"] == "fire":
        env_mod *= 1.35; env_notes.append("rain fights fire production")
    if w in ("sunny", "clear", "heat") and move["type"] in ("fire", "grass"):
        env_mod *= 0.85; env_notes.append("sun subsidizes production")
    if w in ("sunny", "heat") and move["type"] in ("water", "ice"):
        env_mod *= 1.25; env_notes.append("heat raises fluid/cooling cost")
    if w in ("snow", "hail") and move["type"] == "ice":
        env_mod *= 0.85; env_notes.append("cold subsidizes cryo output")
    if (terrain or "").lower() == "water" and move["type"] == "water":
        env_mod *= 0.8; env_notes.append("ambient water available")
    energy = min(0.45, base * env_mod)
    hydration = 0.0
    if move["type"] == "water":
        hydration = energy * 0.55
    elif move["type"] == "fire":
        hydration = energy * 0.3      # evaporative cooling
    thermal = 0.0
    if move["type"] == "fire":
        thermal = energy * 0.8
    elif move["type"] == "ice":
        thermal = -energy * 0.6
    elif cat == "physical":
        thermal = energy * 0.35
    return {
        "energy": round(energy, 4),
        "fatigue": round(min(0.4, energy * (1.25 if cat == "physical"
                                            else 0.8)), 4),
        "hydration": round(hydration, 4),
        "thermal_load": round(thermal, 4),
        "oxygen_demand": round(energy * (1.1 if cat == "physical"
                                         else 0.6), 4),
        "muscular_strain": round(energy * 1.2 if cat == "physical"
                                 else energy * 0.3, 4),
        "organ": _ORGAN_TYPES.get(move["type"], "musculoskeletal"),
        "organ_expenditure": round(energy * 1.4 if cat == "special"
                                   else energy * 0.4, 4),
        "recovery_s": round(2 + energy * 90, 1),
        "stab_discount": stab,
        "environment_modifier": round(env_mod, 3),
        "environment_notes": env_notes,
        "label": "modelled physiological cost (0..1 state units), not canon",
    }


def apply_cost(state: dict, cost: dict) -> dict:
    """Apply to an organism physiology state dict (energy/hydration/
    fatigue 0..1, thermal_stress optional). Returns new state + deltas."""
    out = dict(state)
    before = {k: out.get(k, d) for k, d in
              (("energy", 0.85), ("hydration", 0.85), ("fatigue", 0.1))}
    out["energy"] = max(0.0, before["energy"] - cost["energy"])
    out["hydration"] = max(0.0, before["hydration"] - cost["hydration"])
    out["fatigue"] = min(1.0, before["fatigue"] + cost["fatigue"])
    out["thermal_stress"] = round(
        min(1.0, max(0.0, out.get("thermal_stress", 0.0)
                     + cost["thermal_load"] * 0.4)), 4)
    return {"state_before": before,
            "state_after": {k: round(out[k], 4) for k in
                            ("energy", "hydration", "fatigue",
                             "thermal_stress")},
            "exhausted": out["energy"] <= 0.05 or out["fatigue"] >= 0.95}
