"""Action planner / context engine — autonomous, context-sensitive move
selection. Physiology drives behavior: affordability and state gate the
pool first, then intent, environment, type affinity and individual
personality rank what remains. Deterministic given a seed (simulation
reproducibility); every choice carries human-readable reasons.
"""
from __future__ import annotations

import hashlib

from . import registry
from .effects import cost_model
from .interpreter import interpret

_INTENT_MECHANICS = {
    "defend": {"defensive", "evasive", "physical_attack", "energy_discharge",
               "elemental_emission", "restraining"},
    "forage": {"environmental_interaction", "physical_attack", "locomotion",
               "elemental_emission"},
    "social": {"biological_signaling", "sensory_interference", "healing"},
    "explore": {"locomotion", "environmental_interaction",
                "sensory_interference"},
    "rest": {"healing", "defensive"},
    "play": {"physical_attack", "locomotion", "biological_signaling",
             "elemental_emission"},
    "hunt": {"physical_attack", "grappling", "restraining",
             "energy_discharge", "elemental_emission", "locomotion"},
}

_WEATHER_AFFINITY = {
    "rain": {"water": 0.25, "electric": 0.2, "fire": -0.3, "grass": 0.1},
    "heavy_rain": {"water": 0.3, "electric": 0.25, "fire": -0.4},
    "thunderstorm": {"electric": 0.35, "water": 0.2, "flying": -0.2},
    "sunny": {"fire": 0.25, "grass": 0.25, "water": -0.15, "ice": -0.2},
    "clear": {"grass": 0.1, "flying": 0.1},
    "snow": {"ice": 0.3, "fire": 0.1, "grass": -0.2, "dragon": -0.2},
    "fog": {"ghost": 0.15, "dark": 0.1, "psychic": 0.05},
    "sandstorm": {"rock": 0.25, "ground": 0.25, "steel": 0.2},
    "wind": {"flying": 0.25, "grass": 0.05},
    "heat": {"fire": 0.2, "water": -0.2, "ice": -0.3},
    "cold": {"ice": 0.2, "dragon": -0.15},
    "night": {"dark": 0.2, "ghost": 0.2, "psychic": 0.05, "grass": -0.1},
}


def _jitter(seed: int, species: str, move: str) -> float:
    h = hashlib.sha256(f"{seed}:{species}:{move}".encode()).hexdigest()
    return (int(h[:6], 16) % 1000) / 1000 * 0.06


def plan(species: str, context: dict | None = None,
         generation: int | None = None, top_n: int = 8) -> dict | None:
    ctx = context or {}
    pool = registry.learnset(species, generation=generation)
    if not pool:
        return None
    energy = float(ctx.get("energy", 0.85))
    hydration = float(ctx.get("hydration", 0.85))
    fatigue = float(ctx.get("fatigue", 0.1))
    intent = ctx.get("intent", "explore")
    weather = (ctx.get("weather") or "").lower() or None
    terrain = ctx.get("terrain")
    personality = ctx.get("personality") or {}
    curiosity = float(personality.get("curiosity", 0.5))
    aggression = float(personality.get("aggression", 0.5))
    caution = float(personality.get("caution", 0.5))
    seed = int(ctx.get("seed", 42))
    level = ctx.get("level")
    wanted = _INTENT_MECHANICS.get(intent, set())
    aff = _WEATHER_AFFINITY.get(weather or "", {})

    ranked = []
    for mv in pool["moves"]:
        if level is not None and not any(
                d["method"] in ("level-up", "egg", "tutor", "machine")
                and (d["method"] != "level-up" or d["level"] <= level)
                for d in mv["learn_details"]):
            continue
        interp = interpret(mv)
        cost = cost_model(mv, stab=mv["stab"], weather=weather,
                          terrain=terrain)
        reasons, score = [], 0.0
        affordable = cost["energy"] <= max(0.0, energy - 0.08) \
            and cost["hydration"] <= hydration
        if not affordable:
            score -= 1.5
            reasons.append("physiologically unaffordable right now")
        else:
            score += 0.3
        overlap = wanted & set(interp["mechanics"])
        if overlap:
            score += 0.45 * len(overlap)
            reasons.append(f"fits intent '{intent}' ({', '.join(sorted(overlap))})")
        if mv["stab"]:
            score += 0.18
            reasons.append("specialized anatomy (STAB, cheaper)")
        wa = aff.get(mv["type"], 0.0)
        if wa:
            score += wa
            reasons.append(f"{weather} affinity {wa:+.2f} for {mv['type']}")
        if fatigue > 0.65 and mv["category"] == "physical":
            score -= 0.35
            reasons.append("fatigued: physical effort penalized")
        if energy < 0.3 and "healing" in interp["mechanics"]:
            score += 0.6
            reasons.append("low energy: recovery prioritized")
        if hydration < 0.35 and mv["type"] == "water":
            score -= 0.4
            reasons.append("dehydrated: water expenditure penalized")
        score += aggression * 0.25 if mv["category"] != "status" else \
            caution * 0.2
        if curiosity > 0.65 and mv["category"] == "status":
            score += 0.12
            reasons.append("curious individual explores non-damaging options")
        score -= cost["energy"] * 1.6
        score += _jitter(seed, species, mv["name"])
        ranked.append({
            "move": mv["name"], "id": mv["id"], "type": mv["type"],
            "category": mv["category"], "power": mv["power"],
            "score": round(score, 4), "affordable": affordable,
            "cost": cost, "mechanics": interp["mechanics"],
            "reasons": reasons,
            "animation": interp["animation"], "effect": interp["effect"],
        })
    ranked.sort(key=lambda r: -r["score"])
    chosen = next((r for r in ranked if r["affordable"]), None)
    return {
        "species": species.lower(), "intent": intent, "weather": weather,
        "state": {"energy": energy, "hydration": hydration,
                  "fatigue": fatigue},
        "pool_size": pool["count"],
        "chosen": chosen,
        "ranked": ranked[:top_n],
        "label": "autonomous selection model: physiology-gated, "
                 "context/personality-ranked, deterministic per seed",
    }
