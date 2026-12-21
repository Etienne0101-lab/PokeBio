"""Move Intelligence — semantic + biological interpretation, animation
mapping and visual-effect specification for every move.

Three evidence classes are kept distinct and labelled:
- canonical_fictional: the move as game mechanics describe it.
- evidence_supported_analogy: a real biological mechanism with the same
  functional shape (electrocytes, fluid jets, bioluminescence...).
- speculative: plausible-in-fiction physiology with no established
  real-world counterpart at that scale. Never presented as fact.
"""
from __future__ import annotations

TYPE_COLORS = {
    "normal": "#c8c8a8", "fire": "#f08030", "water": "#6890f0",
    "electric": "#f8d030", "grass": "#78c850", "ice": "#98d8d8",
    "fighting": "#c03028", "poison": "#a040a0", "ground": "#e0c068",
    "flying": "#a890f0", "psychic": "#f85888", "bug": "#a8b820",
    "rock": "#b8a038", "ghost": "#705898", "dragon": "#7038f8",
    "dark": "#705848", "steel": "#b8b8d0", "fairy": "#ee99ac",
}

# name-keyword -> mechanics (checked in order, first match wins for primary)
_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("healing", ("recover", "rest", "soft-boiled", "milk-drink", "heal",
                 "synthesis", "moonlight", "morning-sun", "wish", "roost",
                 "aqua-ring", "ingrain", "leech-seed", "absorb", "drain",
                 "mega-drain", "giga-drain", "dream-eater")),
    ("transformation", ("transform", "conversion", "mimic", "sketch",
                        "mirror-move", "camouflage", "reflect-type")),
    ("locomotion", ("dig", "fly", "surf", "dive", "waterfall", "teleport",
                    "agility", "quick-attack", "extreme-speed", "aqua-jet",
                    "mach-punch", "bullet-punch", "shadow-sneak", "sucker",
                    "flame-charge", "rollout", "rapid-spin")),
    ("defensive", ("protect", "detect", "barrier", "reflect", "light-screen",
                   "safeguard", "mist", "harden", "withdraw", "defense-curl",
                   "acid-armor", "iron-defense", "amnesia", "cosmic-power",
                   "stockpile", "endure", "substitute", "wide-guard",
                   "quick-guard", "king's-shield", "spiky-shield")),
    ("evasive", ("double-team", "minimize", "smokescreen", "sand-attack",
                 "flash", "kinesis", "telekinesis", "magic-coat",
                 "mirror-coat", "counter", "bide")),
    ("grappling", ("bind", "wrap", "constrict", "clamp", "whirlpool",
                   "fire-spin", "sand-tomb", "infestation", "seismic-toss",
                   "submission", "vital-throw", "circle-throw", "storm-throw")),
    ("restraining", ("mean-look", "block", "spider-web", "glare", "stun-spore",
                     "thunder-wave", "sleep-powder", "spore", "hypnosis",
                     "sing", "lovely-kiss", "yawn", "grass-whistle",
                     "dark-void", "disable", "encore", "taunt", "torment",
                     "attract", "captivate", "charm", "sweet-kiss")),
    ("sensory_interference", ("supersonic", "screech", "growl", "roar",
                              "leer", "tail-whip", "sweet-scent", "odor",
                              "perish-song", "metal-sound", "bug-buzz",
                              "hyper-voice", "uproar", "echoed-voice",
                              "disarming-voice", "snarl", "confide")),
    ("biological_signaling", ("growl", "sing", "charm", "attract", "swagger",
                              "flatter", "sweet-scent", "aromatherapy",
                              "heal-bell", "lucky-chant", "follow-me",
                              "rage-powder", "quiver-dance", "dragon-dance",
                              "swords-dance", "teeter-dance", "petal-dance")),
    ("environmental_manipulation", ("sunny-day", "rain-dance", "sandstorm",
                                    "hail", "snowscape", "electric-terrain",
                                    "grassy-terrain", "misty-terrain",
                                    "psychic-terrain", "trick-room", "gravity",
                                    "magic-room", "wonder-room", "stealth-rock",
                                    "spikes", "toxic-spikes", "sticky-web",
                                    "haze", "clear-smog", "defog", "tailwind",
                                    "aurora-veil", "weather-ball")),
    ("environmental_interaction", ("earthquake", "magnitude", "fissure",
                                   "rock-slide", "rock-throw", "stone-edge",
                                   "ancient-power", "power-gem", "mud-slap",
                                   "mud-shot", "mud-bomb", "sand-tomb",
                                   "bulldoze", "earth-power", "land's-wrath",
                                   "precipice-blades", "thousand-arrows")),
]

# type -> (mechanism, evidence class) for emission/discharge interpretation
_TYPE_MECHANISM = {
    "electric": ("specialized electrocytes / electric organ discharging "
                 "stored electrochemical potential",
                 "evidence_supported_analogy"),
    "water": ("directed fluid propulsion from a muscular reservoir through "
              "a constricted opening (jetting, cf. archerfish, cephalopods)",
              "evidence_supported_analogy"),
    "fire": ("exothermic chemical reaction of stored fuel + oxidizer, "
             "expelled under pressure (cf. bombardier beetle chemistry, "
             "scaled up speculatively)", "speculative"),
    "grass": ("controlled growth/extension of plant-derived appendages and "
              "release of biologically active compounds",
              "evidence_supported_analogy"),
    "poison": ("venom/toxin synthesis and delivery via glands, spines or "
               "aerosolized secretions", "evidence_supported_analogy"),
    "ice": ("rapid endothermic phase change / expulsion of supercooled "
            "fluid (no known animal freezes targets at range)",
            "speculative"),
    "psychic": ("fictional telekinetic/telepathic effect; no established "
                "biological mechanism", "speculative"),
    "ghost": ("fictional spectral phenomenon; no established biological "
              "mechanism", "speculative"),
    "dragon": ("fictional high-energy draconic discharge; speculative "
               "physiology only", "speculative"),
    "fairy": ("fictional luminous/pheromonal effect; bioluminescence and "
              "chemical signaling are partial analogies", "speculative"),
    "dark": ("behavioral deception, intimidation signaling and opportunistic "
             "striking", "evidence_supported_analogy"),
    "steel": ("mineralized/hardened body structures used as weapons or armor",
              "evidence_supported_analogy"),
    "rock": ("use of mineral material — thrown, launched or grown body "
             "structures", "evidence_supported_analogy"),
    "ground": ("mechanical interaction with substrate: excavation, seismic "
               "vibration, thrown soil/rock", "evidence_supported_analogy"),
    "flying": ("aerodynamic lift and wing-driven air displacement",
               "evidence_supported_analogy"),
    "bug": ("arthropod structures: silk, stingers, compound-eye targeting, "
            "vibration signaling", "evidence_supported_analogy"),
    "fighting": ("trained muscular striking/grappling biomechanics",
                 "evidence_supported_analogy"),
    "normal": ("ordinary musculoskeletal action: strikes, vocalization, "
               "posture and locomotion", "evidence_supported_analogy"),
}

_CURATED = {
    "thunderbolt": ("Electrical discharge from specialized electrocytes, "
                    "analogous to electric fish organs, directed at a target.",
                    "evidence_supported_analogy"),
    "vine-whip": ("Controlled extension and whip-like movement of "
                  "specialized plant-derived appendages.",
                  "evidence_supported_analogy"),
    "water-gun": ("Directed fluid propulsion through a specialized "
                  "anatomical opening from a pressurized reservoir.",
                  "evidence_supported_analogy"),
    "hyper-beam": ("Fictional high-energy discharge requiring explicitly "
                   "speculative physiological modeling; the recharge turn "
                   "maps to a real recovery requirement after maximal "
                   "expenditure.", "speculative"),
    "dig": ("Substrate excavation and locomotion through soil, with "
            "mechanical interaction on emergence.",
            "evidence_supported_analogy"),
    "sleep-powder": ("Release of biologically active airborne particles; "
                     "sedative biochemistry is speculative at this potency.",
                     "speculative"),
    "solar-beam": ("Photosynthetic energy accumulation then release; "
                   "charge turn maps to light-dependent charging.",
                   "speculative"),
    "recover": ("Accelerated tissue repair / metabolic restoration; real "
                "regeneration exists (axolotl) but not at this speed.",
                "speculative"),
    "transform": ("Fictional whole-body morphological reconfiguration; no "
                  "established biological mechanism.", "speculative"),
    "teleport": ("Fictional instantaneous relocation; no established "
                 "biological mechanism.", "speculative"),
    "explosion": ("Terminal release of stored chemical energy destroying "
                  "the organism's functional integrity (cf. autothysis in "
                  "ants, scaled speculatively).", "speculative"),
    "self-destruct": ("Terminal release of stored chemical energy (cf. "
                      "autothysis, scaled speculatively).", "speculative"),
}

_BEAM = {"hyper-beam", "solar-beam", "ice-beam", "bubble-beam", "psybeam",
         "signal-beam", "charge-beam", "flash-cannon", "dragon-pulse",
         "aura-sphere", "focus-blast", "shadow-ball", "energy-ball",
         "electro-ball", "gyro-ball", "weather-ball", "mud-bomb",
         "seed-bomb", "egg-bomb", "sludge-bomb", "magnet-bomb"}
_BREATH = {"flamethrower", "fire-blast", "hydro-pump", "blizzard",
           "dragon-breath", "frost-breath", "acid", "smog", "poison-gas",
           "ember", "bubble", "water-gun", "ice-shard", "powder-snow",
           "icy-wind", "gust", "twister", "hurricane", "leaf-storm",
           "petal-blizzard", "discharge", "thunderbolt", "thunder",
           "thunder-shock", "spark", "zap-cannon", "shock-wave"}


def mechanics_for(move: dict) -> list[str]:
    name, cat = move["name"], move["category"]
    out: list[str] = []
    for mech, keys in _KEYWORDS:
        if any(k in name for k in keys):
            out.append(mech)
    if cat == "physical" and not out:
        out.append("physical_attack")
    if cat == "special" and not out:
        out.append("energy_discharge" if move["type"] in
                   ("electric", "psychic", "dragon", "ghost", "fairy")
                   else "elemental_emission")
    if cat == "status" and not out:
        out.append("status_alteration")
    if move["target"] in ("all-opponents", "all-other-pokemon",
                          "entire-field", "all-pokemon"):
        out.append("environmental_manipulation")
    if move.get("ailment") and "status_alteration" not in out:
        out.append("status_alteration")
    return list(dict.fromkeys(out))


def effect_for(move: dict, mechanics: list[str]) -> dict:
    """Visual effect specification consumed by the frontend renderer."""
    name, cat, typ = move["name"], move["category"], move["type"]
    color = TYPE_COLORS.get(typ, "#ffffff")
    if "healing" in mechanics:
        kind = "healing_glow"
    elif name in _BEAM or (cat == "special" and (move["power"] or 0) >= 100):
        kind = "beam"
    elif name in _BREATH or (cat == "special" and typ in
                             ("fire", "water", "ice", "electric")):
        kind = "stream"
    elif cat == "special":
        kind = "projectile"
    elif "environmental_manipulation" in mechanics or typ == "ground" \
            and cat != "status":
        kind = "ground_shock"
    elif "defensive" in mechanics or "evasive" in mechanics:
        kind = "aura"
    elif "sensory_interference" in mechanics or \
            "biological_signaling" in mechanics:
        kind = "wave"
    elif cat == "status":
        kind = "status_cloud"
    else:
        kind = "melee_lunge"
    intensity = min(1.0, 0.25 + (move["power"] or 40) / 160)
    return {"kind": kind, "color": color, "type": typ,
            "intensity": round(intensity, 3),
            "duration_s": round(0.7 + intensity * 0.9, 2),
            "particle_count": int(24 + intensity * 90)}


def animation_for(move: dict, mechanics: list[str]) -> dict:
    """Map onto existing UPAAS/procedural SemanticState vocabulary with
    anticipation / execution / follow-through / recovery phases."""
    name, cat = move["name"], move["category"]
    if "healing" in mechanics:
        state = "recover"
    elif "defensive" in mechanics or "evasive" in mechanics:
        state = "defend"
    elif name in ("dig", "fly", "bounce", "sky-drop"):
        state = "jump"
    elif name in ("surf", "dive", "waterfall", "aqua-jet", "aqua-tail"):
        state = "swim"
    elif "locomotion" in mechanics:
        state = "run"
    elif "biological_signaling" in mechanics or \
            "sensory_interference" in mechanics:
        state = "display"
    elif cat == "status":
        state = "display"
    else:
        state = "attack"
    power = move["power"] or 0
    return {
        "semantic_state": state,
        "phases": [
            {"phase": "anticipation", "duration_s": 0.28,
             "note": "crouch/charge, weight shift, gaze lock"},
            {"phase": "execution", "duration_s": round(0.45 + power / 220, 2),
             "note": f"{state} via UPAAS procedural layer + shipped clip if present"},
            {"phase": "follow_through", "duration_s": 0.32,
             "note": "momentum settle, secondary motion (tail/ears/wings)"},
            {"phase": "recovery",
             "duration_s": 0.9 if name in ("hyper-beam", "giga-impact",
                                           "blast-burn", "hydro-cannon",
                                           "frenzy-plant", "rock-wrecker")
             else 0.4,
             "note": "return to idle; recharge moves hold recovering posture"},
        ],
        "expression": ("focused" if cat != "status" else "alert"),
    }


def interpret(move: dict) -> dict:
    mechanics = mechanics_for(move)
    curated = _CURATED.get(move["name"])
    if curated:
        mechanism, evidence = curated
    else:
        mechanism, evidence = _TYPE_MECHANISM.get(
            move["type"], ("musculoskeletal action",
                           "evidence_supported_analogy"))
        mechanism = (f"{move['name'].replace('-', ' ').title()}: "
                     f"{mechanism}.")
    return {
        "move": move["name"], "type": move["type"],
        "category": move["category"], "mechanics": mechanics,
        "biological_interpretation": mechanism,
        "evidence_class": evidence,
        "canonical_note": "Canonical fictional mechanics (PokéAPI data); "
                          "biological reading is a model, not canon.",
        "animation": animation_for(move, mechanics),
        "effect": effect_for(move, mechanics),
    }
