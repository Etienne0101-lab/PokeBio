"""HLEE weather-affinity engine: species types + abilities vs conditions.

Types/abilities come from existing repo data (seed_benchmarks.json,
151 species). Affinity rules are modelled simulation parameters grounded
in canonical type/ability weather mechanics (Rain Dish, Swift Swim,
Chlorophyll, Ice Body, Sand Veil, Forecast, ...), labelled as such.
Score -1 (strongly averse) .. +1 (strongly favoured).
"""
from __future__ import annotations
import json
from pathlib import Path

_SEED = Path(__file__).resolve().parent.parent.parent / "data" / "seed_benchmarks.json"
_species = None

def species_data():
    global _species
    if _species is None:
        data = json.loads(_SEED.read_text())["benchmarks"]
        _species = {b["pokemon"]: {
            "species": b["pokemon"], "dex": b["national_dex_number"],
            "types": b["canonical_data"].get("types") or [],
            "abilities": b["canonical_data"].get("abilities") or [],
            "hidden_abilities": b["canonical_data"].get("hidden_abilities") or []}
            for b in data}
    return _species

# type -> condition -> score delta
TYPE_RULES = {
    "water":    {"rain": .45, "heavy_rain": .2, "sunny": -.1, "heat": -.25, "sandstorm": -.3, "snow": -.15},
    "fire":     {"rain": -.55, "heavy_rain": -.3, "sunny": .45, "heat": .3, "snow": -.4, "cold": -.3, "fog": -.15},
    "grass":    {"sunny": .4, "rain": .3, "heat": -.15, "snow": -.4, "cold": -.3, "sandstorm": -.25, "fog": .05},
    "electric": {"thunderstorm": .5, "rain": .25, "sandstorm": -.2, "snow": -.1},
    "ice":      {"snow": .55, "cold": .4, "heat": -.55, "sunny": -.3, "rain": -.1},
    "flying":   {"wind": .35, "clear": .2, "thunderstorm": -.45, "heavy_rain": -.3, "fog": -.3, "sandstorm": -.35},
    "rock":     {"sandstorm": .45, "sunny": .15, "rain": -.3, "snow": -.1},
    "ground":   {"sandstorm": .45, "sunny": .2, "rain": -.35, "heavy_rain": -.25, "snow": -.15},
    "steel":    {"sandstorm": .4, "rain": -.15, "heat": -.15, "cold": .1},
    "bug":      {"sunny": .25, "rain": -.3, "cold": -.35, "wind": -.2, "fog": .1},
    "poison":   {"fog": .2, "rain": .1, "sunny": -.1},
    "ghost":    {"fog": .35, "night": .3, "sunny": -.25},
    "dark":     {"night": .35, "fog": .15, "sunny": -.2},
    "psychic":  {"clear": .15, "fog": -.1, "thunderstorm": -.15},
    "fighting": {"clear": .1, "cold": -.15, "heavy_rain": -.15},
    "normal":   {"clear": .1, "heavy_rain": -.1, "snow": -.1, "sandstorm": -.2},
    "dragon":   {"thunderstorm": .2, "wind": .15, "cold": -.3, "snow": -.25},
    "fairy":    {"clear": .2, "fog": .1, "sandstorm": -.2},
}
# ability -> condition -> (score delta, effect note)
ABILITY_RULES = {
    "rain-dish":     {"rain": (.45, "Rain Dish restores energy in rain")},
    "swift-swim":    {"rain": (.4, "Swift Swim: much faster in rain")},
    "hydration":     {"rain": (.4, "Hydration clears status in rain")},
    "dry-skin":      {"rain": (.4, "Dry Skin heals in rain"), "sunny": (-.45, "Dry Skin suffers in sun"), "heat": (-.3, "Dry Skin suffers in heat")},
    "chlorophyll":   {"sunny": (.45, "Chlorophyll: much faster in sun")},
    "flower-gift":   {"sunny": (.4, "Flower Gift boosts in sun")},
    "solar-power":   {"sunny": (.25, "Solar Power boosts output in sun at an energy cost")},
    "leaf-guard":    {"sunny": (.3, "Leaf Guard protects in sun")},
    "harvest":       {"sunny": (.3, "Harvest regrows berries in sun")},
    "ice-body":      {"snow": (.45, "Ice Body restores energy in snow")},
    "snow-cloak":    {"snow": (.4, "Snow Cloak evasion in snow")},
    "slush-rush":    {"snow": (.4, "Slush Rush: much faster in snow")},
    "sand-veil":     {"sandstorm": (.45, "Sand Veil evasion in sandstorm")},
    "sand-rush":     {"sandstorm": (.4, "Sand Rush: much faster in sandstorm")},
    "sand-force":    {"sandstorm": (.4, "Sand Force boosts in sandstorm")},
    "overcoat":      {"sandstorm": (.3, "Overcoat shields from sandstorm"), "snow": (.2, "Overcoat shields from hail/snow")},
    "magic-guard":   {"sandstorm": (.25, "Magic Guard ignores weather damage"), "snow": (.15, "Magic Guard ignores weather damage")},
    "forecast":     {"sunny": (.4, "Forecast: Sunny Form"), "rain": (.4, "Forecast: Rainy Form"), "snow": (.4, "Forecast: Snowy Form")},
    "cloud-nine":    {"rain": (.15, "Cloud Nine negates weather effects"), "sunny": (.15, "Cloud Nine negates weather effects"), "snow": (.15, "Cloud Nine negates weather effects"), "sandstorm": (.15, "Cloud Nine negates weather effects")},
    "air-lock":      {"rain": (.15, "Air Lock negates weather effects"), "sunny": (.15, "Air Lock negates weather effects"), "snow": (.15, "Air Lock negates weather effects"), "sandstorm": (.15, "Air Lock negates weather effects")},
    "drought":       {"sunny": (.35, "Drought summons sun")},
    "drizzle":       {"rain": (.35, "Drizzle summons rain")},
    "snow-warning":  {"snow": (.35, "Snow Warning summons snow")},
    "sand-stream":   {"sandstorm": (.35, "Sand Stream summons sandstorm")},
    "thick-fat":     {"cold": (.25, "Thick Fat insulates against cold"), "snow": (.2, "Thick Fat insulates")},
    "flame-body":    {"cold": (.2, "Flame Body resists cold"), "rain": (-.2, "Flame Body dampened by rain")},
    "lightning-rod": {"thunderstorm": (.35, "Lightning Rod draws in lightning")},
    "motor-drive":   {"thunderstorm": (.3, "Motor Drive absorbs electricity")},
    "volt-absorb":   {"thunderstorm": (.3, "Volt Absorb heals from lightning")},
    "water-absorb":  {"rain": (.35, "Water Absorb heals in rain")},
    "storm-drain":   {"rain": (.3, "Storm Drain draws in water")},
    "keen-eye":      {"fog": (.2, "Keen Eye sees through fog"), "sandstorm": (.15, "Keen Eye in sandstorm")},
    "big-pecks":     {"wind": (.2, "Big Pecks holds against wind")},
    "gale-wings":    {"wind": (.25, "Gale Wings rides the wind")},
    "early-bird":    {"night": (-.1, "Early Bird rests early")},
    "insomnia":      {"night": (.15, "Insomnia stays active at night")},
    "illuminate":    {"night": (.15, "Illuminate glows at night"), "fog": (.15, "Illuminate cuts fog")},
}
SPEED_ABILITIES = {"swift-swim": "rain", "chlorophyll": "sunny",
                   "slush-rush": "snow", "sand-rush": "sandstorm"}

def _clamp(v, lo=-1.0, hi=1.0): return max(lo, min(hi, v))

def affinity(species, conditions, types=None, abilities=None):
    """Weather affinity + modifiers. Species-independent: a novel
    species supplies types/abilities from its profile; known species
    resolve them from canonical data."""
    info = species_data().get((species or "").lower())
    if not info:
        if types is None and abilities is None:
            return {"species": species, "error": "unknown species",
                    "label": "modelled weather affinity"}
        info = {"species": (species or "").lower(),
                "types": [str(t).lower() for t in types or []],
                "abilities": [str(a).lower() for a in abilities or []],
                "hidden_abilities": []}
    conds = set(conditions or [])
    score, reasons = 0.0, []
    for t in info["types"]:
        for c, d in TYPE_RULES.get(t, {}).items():
            if c in conds:
                score += d
                reasons.append(f"{t} type {'favours' if d > 0 else 'disfavours'} {c} ({d:+.2f})")
    abilities = info["abilities"] + info["hidden_abilities"]
    speed_boost = False
    for a in abilities:
        for c, (d, note) in ABILITY_RULES.get(a, {}).items():
            if c in conds:
                score += d; reasons.append(f"{note} ({d:+.2f})")
        if SPEED_ABILITIES.get(a) in conds: speed_boost = True
    score = _clamp(score)
    # Solar Power tradeoff: output up, energy/thermal cost in sun.
    solar_cost = "solar-power" in abilities and "sunny" in conds
    modifiers = {
        "comfort": round(score, 3),
        "activity": round(_clamp(1 + score * .6 + (.5 if speed_boost else 0), .3, 2.0), 3),
        "hydration_rate": round(_clamp(1 - (.35 if "rain" in conds and score > 0 else 0)
                                       + (.3 if "heat" in conds else 0), .4, 1.8), 3),
        "thermal_stress": round(_clamp(-score * .5 + (.35 if solar_cost else 0)
                                       + (.3 if "heat" in conds and "ice" in info["types"] else 0)), 3),
        "foraging": round(_clamp(1 + score * .5, .3, 1.8), 3),
        "shelter_seeking": round(_clamp(-score, 0, 1), 3),
        "speed_boost": speed_boost,
    }
    band = ("thriving" if score >= .4 else "favoured" if score >= .15 else
            "neutral" if score > -.15 else "stressed" if score > -.4 else "sheltering")
    return {**info, "conditions": sorted(conds), "affinity_score": round(score, 3),
            "band": band, "modifiers": modifiers, "reasons": reasons,
            "label": "modelled weather affinity from canonical types/abilities "
                     "(simulation parameters, not canon)"}
