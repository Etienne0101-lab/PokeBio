#!/usr/bin/env python3
"""Generate PPIL species profiles (kernels + evidence) for Gen 1.

Scales PPIL from the 10 hand-curated benchmark species to all 151
original species, using the SAME method as PPIL 1.0:

- Live PokéAPI `pokemon-species/{species}`: English Pokédex flavor-text
  entries across versions, genus, habitat, capture_rate,
  base_happiness, egg groups.
- Repo `backend/data/seed_benchmarks.json`: types, base stats,
  habitat, archetype. (Its social_model grouping and personality
  fields are engine placeholders for the 141 non-benchmark species —
  all-0.5 / solitary_or_pairs defaults — so they are recorded as
  placeholders, never used as evidence.)

The 10 original species are EXCLUDED from the output: their
hand-written kernels/evidence in research/evidence.py and
synthesis/kernels.py remain authoritative and unchanged. This script
generates the other 141 into backend/data/ppil_species_profiles.json,
which the synthesis/research layers merge in at load.

Integrity rules (same as 1.0):
- Observations are independently written factual paraphrases of
  detected portrayal themes, with version references and provenance
  URLs. Verbatim flavor text is NEVER stored in the output.
- Conflicting portrayals (e.g. social gathering AND aggression) are
  preserved as separate records, never averaged away.
- Model inferences are flagged `inference`, low confidence, capped.
- Kernel values are evidence-derived model parameters, not canon;
  confidence/coverage are stated per kernel and deliberately lower
  than the hand-curated 10 (machine-synthesised from thinner reading).

Deterministic: same PokéAPI responses + same benchmarks => identical
output file (sorted keys, fixed rounding). Raw API responses are
cached under --cache-dir (default /tmp/ppil_pokeapi_cache) so re-runs
are fast and offline-reproducible.

Usage: python3 backend/scripts/generate_ppil_profiles.py [--refresh]
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import math
import re
import sys
import urllib.request
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
BENCHMARKS = BACKEND / "data" / "seed_benchmarks.json"
OUTPUT = BACKEND / "data" / "ppil_species_profiles.json"
API = "https://pokeapi.co/api/v2/pokemon-species/"

# Hand-curated in PPIL 1.0; never regenerated here.
ORIGINAL_10 = ("pikachu", "bulbasaur", "charmander", "squirtle",
               "pidgeotto", "caterpie", "gyarados", "machop", "oddish",
               "abra")

TRAITS = ("sociability", "curiosity", "courage", "aggression",
          "playfulness", "independence", "empathy", "adaptability",
          "persistence")

# Portrayal-theme lexicon: trait -> (positive stems, negative stems,
# paraphrase theme phrase). Stems are matched against deduped English
# flavor texts; only theme counts + version names are stored, never
# the text itself.
LEXICON: dict[str, dict] = {
    "sociability": {
        "pos": ("group", "gather", "together", "herd", "pack", "flock",
                "colony", "swarm", "school of", "companions", "social",
                "lives in groups", "travels in", "friendly"),
        "neg": ("solitary", "alone", "lone", "by itself", "rarely seen",
                "elusive", "lives alone"),
        "theme": "social grouping or gathering with others of its kind",
        "neg_theme": "a solitary or elusive way of life",
    },
    "curiosity": {
        "pos": ("curious", "investigat", "explor", "examin", "collects",
                "hoard", "watches", "observ", "interested in",
                "searches for", "wanders"),
        "neg": ("uninterested", "indifferent"),
        "theme": "investigative, exploratory or collecting behaviour",
        "neg_theme": "indifference to its surroundings",
    },
    "courage": {
        "pos": ("brave", "fearless", "bold", "confront", "stands up",
                "protects", "defends", "charges at", "never backs down",
                "valiant", "gallant"),
        "neg": ("flee", "flees", "escape", "hides", "timid", "coward",
                "runs away", "burrows to hide", "shy", "startled"),
        "theme": "bold or confrontational responses to threats",
        "neg_theme": "escape, hiding or timidity when threatened",
    },
    "aggression": {
        "pos": ("vicious", "fierce", "attack", "rampage", "violent",
                "ferocious", "enraged", "anger", "angry", "territorial",
                "merciless", "savage", "brutal", "cruel", "dangerous",
                "prey", "hunts", "bites", "wrath", "furious"),
        "neg": ("gentle", "peaceful", "docile", "harmless", "placid",
                "calm"),
        "theme": "aggressive, territorial or predatory behaviour",
        "neg_theme": "a gentle or docile temperament",
    },
    "playfulness": {
        "pos": ("playful", "plays", "prank", "mischiev", "joke",
                "laugh", "dances", "dancing", "sings", "singing",
                "cheerful", "joyful", "frolic", "teases", "tricks"),
        "neg": ("solemn", "grim", "gloomy", "sorrowful"),
        "theme": "playful, mischievous or cheerful behaviour",
        "neg_theme": "a solemn or gloomy portrayal",
    },
    "independence": {
        "pos": ("solitary", "alone", "lone", "by itself", "rarely seen",
                "elusive", "lives alone", "wanders alone", "nocturnal"),
        "neg": ("group", "gather", "together", "herd", "pack", "flock",
                "colony", "swarm"),
        "theme": "a solitary, self-reliant way of life",
        "neg_theme": "life in groups rather than alone",
    },
    "empathy": {
        "pos": ("gentle", "kind", "caring", "heals", "healing", "helps",
                "nurtur", "affectionate", "loyal", "devoted", "soothes",
                "comforts", "protects its young", "motherly", "tender"),
        "neg": ("cruel", "merciless", "heartless", "cold-hearted"),
        "theme": "gentle, caring or loyal behaviour toward others",
        "neg_theme": "cruelty or indifference toward others",
    },
    "adaptability": {
        "pos": ("adapt", "camouflage", "transform", "mimic", "disguis",
                "hardy", "resilient", "survives", "any environment",
                "various environments", "changes its", "evolves to suit"),
        "neg": ("fragile", "delicate", "cannot survive"),
        "theme": "adaptability, camouflage or resilience across conditions",
        "neg_theme": "fragility or narrow environmental tolerance",
    },
    "persistence": {
        "pos": ("tireless", "never gives up", "relentless", "endur",
                "patient", "determined", "stubborn", "trains",
                "training", "tenacious", "persever", "waits for",
                "long-lived", "does not give up"),
        "neg": ("lazy", "sluggish", "gives up", "lethargic"),
        "theme": "endurance, patience or relentless persistence",
        "neg_theme": "lethargy or giving up easily",
    },
}

# Type-based weak priors: flagged inference only, small magnitude.
TYPE_PRIORS: dict[str, dict[str, float]] = {
    "psychic": {"empathy": 0.05, "curiosity": 0.05, "independence": 0.04},
    "ghost": {"independence": 0.07, "playfulness": 0.04,
              "sociability": -0.05},
    "dragon": {"courage": 0.07, "aggression": 0.05, "independence": 0.05},
    "fairy": {"empathy": 0.07, "playfulness": 0.06, "aggression": -0.06},
    "fighting": {"persistence": 0.07, "courage": 0.05},
    "poison": {"aggression": 0.04, "adaptability": 0.03},
    "dark": {"independence": 0.05, "aggression": 0.04, "empathy": -0.04},
    "electric": {"curiosity": 0.03, "playfulness": 0.03},
    "grass": {"adaptability": 0.04, "aggression": -0.03,
              "persistence": 0.03},
    "water": {"adaptability": 0.04},
    "fire": {"aggression": 0.03, "courage": 0.03},
    "ice": {"independence": 0.04, "empathy": -0.02},
    "rock": {"persistence": 0.05, "adaptability": -0.02},
    "ground": {"persistence": 0.03, "independence": 0.03},
    "bug": {"sociability": 0.03, "persistence": 0.03, "courage": -0.04},
    "flying": {"independence": 0.04, "curiosity": 0.03},
    "normal": {"adaptability": 0.04, "sociability": 0.02},
    "steel": {"persistence": 0.05, "empathy": -0.02},
}

TENDENCY_BY_TRAIT = {
    "sociability": "socially_responsive",
    "curiosity": "investigative",
    "courage": "bold",
    "aggression": "territorial",
    "playfulness": "playful",
    "independence": "solitary",
    "empathy": "gentle",
    "adaptability": "adaptable",
    "persistence": "enduring",
}


def _clamp(v: float, lo: float = 0.08, hi: float = 0.92) -> float:
    return round(max(lo, min(hi, v)), 2)


def fetch_species(species: str, cache_dir: Path, refresh: bool) -> dict:
    cache = cache_dir / f"{species}.json"
    if cache.exists() and not refresh:
        return json.loads(cache.read_text())
    req = urllib.request.Request(
        API + species, headers={"User-Agent": "PokeBio-PPIL/1.2"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(data))
    return data


def english_entries(data: dict) -> list[tuple[str, str]]:
    """Deduped (version, normalized text) English flavor entries."""
    seen: dict[str, str] = {}
    for entry in data.get("flavor_text_entries", []):
        if entry.get("language", {}).get("name") != "en":
            continue
        text = re.sub(r"\s+", " ",
                      entry.get("flavor_text", "")).strip().lower()
        version = entry.get("version", {}).get("name", "?")
        if text and text not in seen:
            seen[text] = version
    return [(version, text) for text, version in seen.items()]


def theme_hits(entries: list[tuple[str, str]]) -> dict[str, dict]:
    """Per trait: positive/negative entry-hit counts + version lists."""
    out: dict[str, dict] = {}
    for trait, lex in LEXICON.items():
        pos_versions, neg_versions = [], []
        for version, text in entries:
            if any(stem in text for stem in lex["pos"]):
                pos_versions.append(version)
            if any(stem in text for stem in lex["neg"]):
                neg_versions.append(version)
        out[trait] = {"pos": len(pos_versions), "neg": len(neg_versions),
                      "pos_versions": sorted(set(pos_versions)),
                      "neg_versions": sorted(set(neg_versions))}
    return out


def _record_id(species: str, trait: str, observation: str) -> str:
    digest = hashlib.md5(
        f"{species}|{trait}|{observation}".encode()).hexdigest()
    return f"{species}-{trait}-{int(digest[:6], 16) % 10**6:06d}"


def _evidence(species, trait, observation, source, confidence,
              source_type="pokedex", evidence_type="described_behavior",
              generalization=True):
    return {
        "id": _record_id(species, trait, observation),
        "species": species, "trait": trait, "observation": observation,
        "source_type": source_type, "source": source,
        "evidence_type": evidence_type,
        "confidence": round(confidence, 2), "scope": "species",
        "species_generalization": generalization,
        "provenance": API + species,
        "license_status": "reference_only_paraphrased; Pokemon IP separate",
    }


def synthesize(species: str, api: dict, bench: dict) -> dict:
    entries = english_entries(api)
    hits = theme_hits(entries)
    n = max(1, len(entries))
    canonical = bench.get("canonical_data", {})
    stats = canonical.get("base_stats", {})
    types = canonical.get("types", [])
    capture = api.get("capture_rate")
    happiness = api.get("base_happiness")
    habitat_live = (api.get("habitat") or {}).get("name")
    habitat_repo = canonical.get("habitat")
    genus = next((g["genus"] for g in api.get("genera", [])
                  if g.get("language", {}).get("name") == "en"), None)
    egg_groups = [g["name"] for g in api.get("egg_groups", [])]
    is_legendary = bool(api.get("is_legendary") or api.get("is_mythical"))

    # --- trait synthesis ---------------------------------------------
    traits: dict[str, float] = {}
    trait_evidence: dict[str, float] = {}   # strength of direct evidence
    for trait in TRAITS:
        h = hits[trait]
        # Theme strength saturates: repeated portrayal across versions
        # counts, with diminishing returns.
        pos = 1.0 - math.exp(-h["pos"] / 2.0)
        neg = 1.0 - math.exp(-h["neg"] / 2.0)
        value = 0.5 + 0.34 * pos - 0.34 * neg
        trait_evidence[trait] = max(pos, neg)
        traits[trait] = value
    # Game-mechanic weak signals (flagged in evidence as game_data).
    if capture is not None:
        resistance = 1.0 - min(capture, 255) / 255.0   # low capture = resistant
        traits["courage"] += 0.10 * (resistance - 0.5)
        traits["aggression"] += 0.06 * (resistance - 0.5)
        traits["sociability"] += 0.05 * (0.5 - resistance)
    if happiness is not None:
        warmth = min(happiness, 140) / 140.0
        traits["playfulness"] += 0.06 * (warmth - 0.5)
        traits["empathy"] += 0.05 * (warmth - 0.5)
        traits["sociability"] += 0.04 * (warmth - 0.5)
    # Base-stat weak signals (repo benchmark, engine-derived).
    def stat(name: str) -> float:
        return min(float(stats.get(name, 60)), 160.0) / 160.0
    traits["aggression"] += 0.08 * (stat("attack") - 0.4)
    traits["persistence"] += 0.06 * (stat("hp") - 0.4) \
        + 0.04 * (stat("defense") - 0.4)
    traits["curiosity"] += 0.05 * (stat("speed") - 0.4)
    traits["courage"] += 0.04 * (stat("attack") - 0.4)
    # Type priors (flagged inference).
    for t in types:
        for trait, delta in TYPE_PRIORS.get(t, {}).items():
            traits[trait] += delta
    if is_legendary:
        traits["independence"] += 0.08
        traits["sociability"] -= 0.05
    traits = {t: _clamp(v) for t, v in traits.items()}

    # --- evidence records ---------------------------------------------
    records: list[dict] = []
    # Strongest portrayal themes first; conflicting directions both kept.
    themed = sorted(
        ((max(h["pos"], h["neg"]), trait) for trait, h in hits.items()),
        reverse=True)
    recorded_traits: set[str] = set()
    for count, trait in themed:
        if count == 0 or len(records) >= 3:
            break
        h = hits[trait]
        lex = LEXICON[trait]
        if h["pos"] >= h["neg"] and h["pos"] > 0:
            versions = ", ".join(h["pos_versions"][:4])
            obs = (f"Pokédex entries across versions ({versions}) "
                   f"repeatedly portray this species with "
                   f"{lex['theme']} (paraphrased theme summary; "
                   f"{h['pos']} of {n} distinct English entries).")
            conf = min(0.45 + 0.08 * h["pos"], 0.8)
            records.append(_evidence(
                species, trait, obs,
                f"PokéAPI pokemon-species/{species} flavor_text_entries "
                f"({versions}), paraphrased", conf))
            recorded_traits.add(trait)
            # Preserve a conflicting opposite portrayal if present.
            if h["neg"] >= 2 and len(records) < 3:
                versions = ", ".join(h["neg_versions"][:4])
                obs = (f"Other Pokédex entries ({versions}) portray "
                       f"{lex['neg_theme']} — a conflicting portrayal "
                       f"kept alongside the one above, not averaged "
                       f"(paraphrased; {h['neg']} of {n} entries).")
                records.append(_evidence(
                    species, trait, obs,
                    f"PokéAPI pokemon-species/{species} "
                    f"flavor_text_entries ({versions}), paraphrased",
                    min(0.4 + 0.08 * h["neg"], 0.7)))
        elif h["neg"] > 0:
            versions = ", ".join(h["neg_versions"][:4])
            obs = (f"Pokédex entries across versions ({versions}) "
                   f"repeatedly portray {lex['neg_theme']} "
                   f"(paraphrased theme summary; {h['neg']} of {n} "
                   f"distinct English entries).")
            conf = min(0.45 + 0.08 * h["neg"], 0.8)
            records.append(_evidence(
                species, trait, obs,
                f"PokéAPI pokemon-species/{species} flavor_text_entries "
                f"({versions}), paraphrased", conf))
            recorded_traits.add(trait)
    if not records:
        records.append(_evidence(
            species, "curiosity",
            "Sampled Pokédex entries focus on morphology, abilities or "
            "habitat rather than behaviour; personality portrayal is "
            "thin and kernel values rest mainly on flagged inference "
            "from game data and types.",
            f"PokéAPI pokemon-species/{species} flavor_text_entries "
            f"sample ({n} distinct English entries), paraphrased",
            0.35, source_type="inference", evidence_type="inference",
            generalization=False))
    # Game-data record.
    records.append(_evidence(
        species, "sociability",
        f"Game data: capture_rate {capture}, base_happiness "
        f"{happiness}, habitat {habitat_live}, egg groups "
        f"{', '.join(egg_groups) or 'none'}, genus {genus}. "
        f"Capture/happiness are used only as weak approachability "
        f"signals, flagged as game mechanics.",
        "PokéAPI game_data", 0.45, source_type="game_data",
        evidence_type="game_mechanic"))
    # Repo-benchmark record (honest about placeholders + conflicts).
    habitat_note = ""
    if habitat_repo and habitat_live and habitat_repo != habitat_live:
        habitat_note = (f" Habitat differs between sources (repo: "
                        f"{habitat_repo}; live PokéAPI: {habitat_live}) "
                        f"— preserved, not resolved.")
    records.append(_evidence(
        species, "adaptability",
        f"Repo benchmark: types {', '.join(types)}, archetype "
        f"'{bench.get('archetype')}', base stats {stats}. The "
        f"benchmark social_model/personality fields are engine "
        f"placeholders for this species and are not used as "
        f"evidence.{habitat_note}",
        "seed_benchmarks.json", 0.4, source_type="repo_benchmark",
        evidence_type="inference", generalization=False))
    # Flagged inference for the least-evidenced trait.
    weakest = min(TRAITS, key=lambda t: trait_evidence[t])
    if weakest not in recorded_traits:
        records.append(_evidence(
            species, weakest,
            f"No direct {weakest} portrayal was found in the sampled "
            f"Pokédex entries; the kernel value near neutral is a "
            f"low-confidence inference from absence plus weak game/"
            f"type signals, not a stated fact.",
            f"PokéAPI pokemon-species/{species} sample; inference",
            0.3, source_type="inference", evidence_type="inference",
            generalization=False))

    # --- kernel ---------------------------------------------------------
    evidenced = sum(1 for t in TRAITS if trait_evidence[t] > 0.25)
    coverage = round(min(0.15 + 0.05 * evidenced + 0.1 * min(n, 20) / 20,
                         0.5), 2)
    confidence = round(min(0.32 + 0.03 * evidenced
                           + 0.08 * min(n, 20) / 20, 0.58), 2)
    top = sorted(TRAITS, key=lambda t: traits[t], reverse=True)
    tendencies = [TENDENCY_BY_TRAIT[t] for t in top[:3] if traits[t] >= 0.58]
    if traits["aggression"] >= 0.7:
        tendencies.append("defensively_reactive")
    if is_legendary:
        tendencies.append("rarely_encountered")
    tendencies = sorted(set(tendencies)) or ["unremarkable_portrayal"]
    soc = traits["sociability"]
    social = {
        "familiar_companions": ("high" if soc >= 0.65 else
                                "moderate" if soc >= 0.45 else "low"),
        "unfamiliar_organisms": (
            "hostile" if traits["aggression"] >= 0.75 else
            "cautious" if traits["courage"] < 0.45 else "variable"),
        "group_interaction": ("moderate_to_high" if soc >= 0.65 else
                              "moderate" if soc >= 0.45 else "low"),
    }
    reactivity = _clamp(0.35 + 0.4 * traits["aggression"]
                        + 0.2 * trait_evidence["aggression"])
    recovery = _clamp(0.75 - 0.45 * traits["aggression"]
                      + 0.15 * traits["adaptability"])
    attachment = _clamp(0.25 + 0.5 * soc + 0.2 * traits["empathy"])
    kernel = {
        "species": species,
        "baseline_traits": traits,
        "trait_sd": 0.15,
        "behavioral_tendencies": tendencies,
        "social_preferences": social,
        "emotional_characteristics": {
            "reactivity": reactivity, "recovery": recovery,
            "attachment": attachment},
        "confidence": confidence,
        "evidence_coverage": coverage,
        "evidence_ids": [r["id"] for r in records],
        "classification": "evidence_derived_model_parameters_not_canon",
    }
    return {"kernel": kernel, "evidence": records,
            "dex": bench.get("national_dex_number"),
            "flavor_entries_sampled": n}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache-dir", default="/tmp/ppil_pokeapi_cache")
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    cache_dir = Path(args.cache_dir)

    benchmarks = {b["pokemon"]: b for b in
                  json.loads(BENCHMARKS.read_text())["benchmarks"]}
    targets = sorted((s for s in benchmarks if s not in ORIGINAL_10),
                     key=lambda s: benchmarks[s]["national_dex_number"])
    print(f"generating profiles for {len(targets)} species "
          f"(original 10 excluded, hand-curated)")

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        fetched = dict(zip(targets, pool.map(
            lambda s: fetch_species(s, cache_dir, args.refresh), targets)))

    profiles = {s: synthesize(s, fetched[s], benchmarks[s])
                for s in targets}
    payload = {
        "classification": "evidence_derived_model_parameters_not_canon",
        "method": ("PokéAPI pokemon-species English flavor-text theme "
                   "lexicon (paraphrase-only) + game data + repo "
                   "benchmarks; see scripts/generate_ppil_profiles.py. "
                   "Original 10 species are hand-curated in code and "
                   "excluded here."),
        "species_count": len(profiles),
        "profiles": profiles,
    }
    OUTPUT.write_text(json.dumps(payload, indent=1, sort_keys=True) + "\n")
    confs = [p["kernel"]["confidence"] for p in profiles.values()]
    covs = [p["kernel"]["evidence_coverage"] for p in profiles.values()]
    total_evidence = sum(len(p["evidence"]) for p in profiles.values())
    print(f"wrote {OUTPUT}: {len(profiles)} kernels, "
          f"{total_evidence} evidence records, "
          f"confidence {min(confs)}-{max(confs)}, "
          f"coverage {min(covs)}-{max(covs)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
