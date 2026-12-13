"""Generate species niche profiles for Gen 1 (151).

Deterministic derivation from data already in the repo:
seed_benchmarks.json (types / habitat / archetype / analogues) +
model_registry.json (locomotion family). Habitat gives the base
microclimate, types shift it, locomotion sets water/altitude needs,
and curated overrides cover clear portrayals. Every profile carries
provenance + confidence: these are evidence-derived MODEL
PARAMETERS, not canon.

Merge-only by default: existing entries in niche_profiles.json win
(hand edits / curated refinements are never clobbered); missing
species are added. `--refresh` regenerates from scratch.

Usage: python scripts/generate_niche_profiles.py [--refresh]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
DATA = BACKEND / "data"
OUT = DATA / "niche_profiles.json"

# habitat -> base microclimate + candidate biomes
HABITAT_BASE = {
    "forest": dict(temp=21.0, humidity=0.65, vegetation=0.8, light=0.55,
                   water_proximity=0.4, water_depth_m=0.0, altitude_m=200.0,
                   salinity_ppt=None, terrain="forest_floor",
                   biomes=["temperate_forest", "canopy", "grassland"]),
    "grassland": dict(temp=23.0, humidity=0.5, vegetation=0.55, light=0.85,
                      water_proximity=0.3, water_depth_m=0.0, altitude_m=150.0,
                      salinity_ppt=None, terrain="grassland",
                      biomes=["grassland", "temperate_forest", "wetland"]),
    "mountain": dict(temp=14.0, humidity=0.4, vegetation=0.25, light=0.8,
                     water_proximity=0.15, water_depth_m=0.0,
                     altitude_m=1200.0, salinity_ppt=None, terrain="rocky",
                     biomes=["rocky_highland", "cave", "grassland"]),
    "waters-edge": dict(temp=20.0, humidity=0.75, vegetation=0.5,
                        light=0.75, water_proximity=0.9, water_depth_m=1.5,
                        altitude_m=20.0, salinity_ppt=2.0,
                        terrain="shore",
                        biomes=["wetland", "pond_lake", "river", "coastal"]),
    "sea": dict(temp=18.0, humidity=0.9, vegetation=0.1, light=0.6,
                water_proximity=1.0, water_depth_m=20.0, altitude_m=0.0,
                salinity_ppt=35.0, terrain="open_water",
                biomes=["deep_water", "coastal", "pond_lake"]),
    "cave": dict(temp=12.0, humidity=0.7, vegetation=0.05, light=0.05,
                 water_proximity=0.3, water_depth_m=0.0, altitude_m=300.0,
                 salinity_ppt=None, terrain="cave_floor",
                 biomes=["cave", "rocky_highland"]),
    "rough-terrain": dict(temp=19.0, humidity=0.35, vegetation=0.2,
                          light=0.85, water_proximity=0.1,
                          water_depth_m=0.0, altitude_m=600.0,
                          salinity_ppt=None, terrain="rocky",
                          biomes=["rocky_highland", "desert", "grassland"]),
    "urban": dict(temp=22.0, humidity=0.45, vegetation=0.2, light=0.7,
                  water_proximity=0.2, water_depth_m=0.0, altitude_m=50.0,
                  salinity_ppt=None, terrain="urban_edge",
                  biomes=["urban_edge", "grassland", "temperate_forest"]),
    "rare": dict(temp=20.0, humidity=0.6, vegetation=0.5, light=0.6,
                 water_proximity=0.4, water_depth_m=0.0, altitude_m=400.0,
                 salinity_ppt=None, terrain="mixed",
                 biomes=["temperate_forest", "grassland", "rocky_highland"]),
}

# type -> microclimate shifts + biome affinities
TYPE_SHIFT = {
    "fire": dict(temp=11.0, humidity=-0.28, water_proximity=-0.35,
                 biomes=["volcanic", "grassland", "desert"]),
    "ice": dict(temp=-19.0, humidity=0.05, biomes=["tundra", "cave"]),
    "water": dict(humidity=0.25, water_proximity=0.55, water_depth_m=3.0,
                  biomes=["pond_lake", "river", "coastal", "wetland"]),
    "grass": dict(humidity=0.15, vegetation=0.3, light=0.1,
                  biomes=["grassland", "temperate_forest", "wetland"]),
    "electric": dict(biomes=["grassland", "temperate_forest", "urban_edge"]),
    "rock": dict(humidity=-0.15, vegetation=-0.2, altitude_m=400.0,
                 biomes=["rocky_highland", "cave", "desert"]),
    "ground": dict(humidity=-0.2, vegetation=-0.15, temp=3.0,
                   biomes=["desert", "grassland", "cave"]),
    "ghost": dict(light=-0.45, temp=-3.0, biomes=["cave", "urban_edge"]),
    "dragon": dict(altitude_m=500.0, biomes=["rocky_highland", "coastal"]),
    "flying": dict(altitude_m=600.0, light=0.15,
                   biomes=["canopy", "grassland", "rocky_highland"]),
    "poison": dict(humidity=0.15, biomes=["wetland", "temperate_forest"]),
    "psychic": dict(light=-0.2, biomes=["temperate_forest", "cave"]),
    "fighting": dict(biomes=["rocky_highland", "grassland"]),
    "fairy": dict(vegetation=0.15, biomes=["temperate_forest", "grassland"]),
    "steel": dict(humidity=-0.1, biomes=["rocky_highland", "urban_edge"]),
    "bug": dict(vegetation=0.25, humidity=0.1,
                biomes=["temperate_forest", "grassland", "canopy"]),
    "normal": dict(biomes=["grassland", "temperate_forest"]),
}

# Curated overrides: clear portrayals. Partial field dicts merged last.
CURATED: dict[str, dict] = {
    "charmander": dict(temp=32.0, humidity=0.25, water_proximity=0.05,
                       biomes=["volcanic", "grassland", "rocky_highland"],
                       why="tail-flame fire lizard; warm and dry, water-averse"),
    "charmeleon": dict(temp=33.0, humidity=0.25, water_proximity=0.05,
                       biomes=["volcanic", "rocky_highland", "grassland"],
                       why="fire line; warm dry rocky habitat"),
    "charizard": dict(temp=30.0, humidity=0.3, water_proximity=0.1,
                      altitude_m=1200.0,
                      biomes=["volcanic", "rocky_highland", "grassland"],
                      why="fire/flying; warm highland thermals"),
    "articuno": dict(temp=-8.0, humidity=0.55, altitude_m=2200.0,
                     biomes=["tundra", "rocky_highland"],
                     why="ice bird of snowy peaks; cold high altitude"),
    "zapdos": dict(temp=18.0, humidity=0.6, altitude_m=1800.0,
                   biomes=["rocky_highland", "grassland"],
                   why="storm bird; high exposed perches"),
    "moltres": dict(temp=38.0, humidity=0.2, water_proximity=0.0,
                    biomes=["volcanic", "rocky_highland"],
                    why="fire bird of volcanic vents"),
    "gyarados": dict(temp=17.0, humidity=0.95, water_proximity=1.0,
                     water_depth_m=25.0, salinity_ppt=20.0, light=0.45,
                     biomes=["deep_water", "river", "pond_lake"],
                     why="large aquatic predator; deep water"),
    "magikarp": dict(water_proximity=1.0, water_depth_m=3.0,
                     salinity_ppt=5.0, biomes=["pond_lake", "river"],
                     why="weak swimmer of ponds and rivers"),
    "oddish": dict(temp=19.0, humidity=0.8, light=0.3, vegetation=0.75,
                   biomes=["temperate_forest", "grassland", "wetland"],
                   why="nocturnal plant; humid shade, buries by day"),
    "gloom": dict(temp=19.0, humidity=0.82, light=0.3, vegetation=0.8,
                  biomes=["temperate_forest", "wetland", "grassland"],
                  why="oddish line; humid shade"),
    "vileplume": dict(temp=21.0, humidity=0.85, light=0.4, vegetation=0.85,
                      biomes=["wetland", "temperate_forest", "grassland"],
                      why="rainforest flower; warm humid"),
    "bulbasaur": dict(temp=24.0, humidity=0.7, light=0.8, vegetation=0.8,
                      biomes=["grassland", "temperate_forest"],
                      why="photosynthetic seed; sun + moisture"),
    "ivysaur": dict(temp=24.0, humidity=0.7, light=0.85, vegetation=0.85,
                    biomes=["grassland", "temperate_forest"],
                    why="photosynthetic line"),
    "venusaur": dict(temp=25.0, humidity=0.75, light=0.85, vegetation=0.9,
                     biomes=["grassland", "temperate_forest", "wetland"],
                     why="photosynthetic line; flower tracks sun"),
    "squirtle": dict(water_proximity=0.95, water_depth_m=2.0,
                     salinity_ppt=3.0, biomes=["pond_lake", "coastal", "river"],
                     why="pond turtle; shallow fresh water"),
    "wartortle": dict(water_proximity=0.95, water_depth_m=4.0,
                      salinity_ppt=8.0, biomes=["pond_lake", "coastal", "river"],
                      why="squirtle line"),
    "blastoise": dict(water_proximity=1.0, water_depth_m=8.0,
                      salinity_ppt=15.0, biomes=["coastal", "pond_lake", "deep_water"],
                      why="squirtle line; larger water bodies"),
    "pikachu": dict(temp=21.0, humidity=0.6, vegetation=0.75, light=0.6,
                    biomes=["temperate_forest", "grassland"],
                    why="forest forager"),
    "onix": dict(temp=16.0, humidity=0.3, light=0.05, vegetation=0.05,
                 biomes=["cave", "rocky_highland", "desert"],
                 why="subterranean rock serpent; dry dark tunnels"),
    "zubat": dict(light=0.02, humidity=0.75, biomes=["cave"],
                  why="cave colony bat; darkness"),
    "golbat": dict(light=0.02, humidity=0.75, biomes=["cave", "temperate_forest"],
                   why="cave bat line"),
    "gastly": dict(light=0.1, humidity=0.65, biomes=["cave", "urban_edge"],
                   why="gas ghost; dark places"),
    "haunter": dict(light=0.1, biomes=["cave", "urban_edge"],
                    why="ghost line; fears light portrayal"),
    "gengar": dict(light=0.1, biomes=["cave", "urban_edge", "temperate_forest"],
                   why="shadow dweller"),
    "lapras": dict(temp=10.0, water_proximity=1.0, water_depth_m=15.0,
                   salinity_ppt=35.0, biomes=["coastal", "deep_water"],
                   why="cold-sea transport Pokémon; open salt water"),
    "seel": dict(temp=2.0, water_proximity=0.9, water_depth_m=5.0,
                 salinity_ppt=30.0, biomes=["coastal", "tundra"],
                 why="ice seal; cold shore"),
    "dewgong": dict(temp=0.0, water_proximity=1.0, water_depth_m=10.0,
                    salinity_ppt=33.0, biomes=["coastal", "deep_water", "tundra"],
                    why="ice seal line; cold sea"),
    "ponyta": dict(temp=28.0, humidity=0.3, water_proximity=0.1,
                   biomes=["grassland", "volcanic"],
                   why="fire horse of warm plains"),
    "rapidash": dict(temp=29.0, humidity=0.3, water_proximity=0.1,
                     biomes=["grassland", "volcanic"],
                     why="fire horse line"),
    "sandshrew": dict(temp=30.0, humidity=0.15, water_proximity=0.05,
                      biomes=["desert", "grassland"],
                      why="desert armadillo analogue; arid"),
    "sandslash": dict(temp=30.0, humidity=0.15, water_proximity=0.05,
                      biomes=["desert", "rocky_highland"],
                      why="desert line"),
    "diglett": dict(light=0.05, humidity=0.5, biomes=["grassland", "cave"],
                    why="subterranean; soil-dwelling"),
    "dugtrio": dict(light=0.05, humidity=0.5, biomes=["grassland", "cave"],
                    why="subterranean line"),
    "tentacool": dict(water_proximity=1.0, water_depth_m=12.0,
                      salinity_ppt=35.0, light=0.4,
                      biomes=["deep_water", "coastal"],
                      why="jellyfish analogue; open sea"),
    "tentacruel": dict(water_proximity=1.0, water_depth_m=20.0,
                       salinity_ppt=35.0, light=0.35,
                       biomes=["deep_water", "coastal"],
                       why="jellyfish line; deep sea"),
    "dratini": dict(water_proximity=0.95, water_depth_m=6.0,
                    salinity_ppt=2.0, biomes=["pond_lake", "river"],
                    why="lake-dwelling dragon juvenile"),
    "dragonair": dict(water_proximity=0.9, water_depth_m=8.0,
                      salinity_ppt=5.0, biomes=["pond_lake", "river", "coastal"],
                      why="dratini line"),
    "dragonite": dict(water_proximity=0.7, altitude_m=1000.0,
                      biomes=["coastal", "rocky_highland", "grassland"],
                      why="sea-crossing dragon; coast + highland"),
    "snorlax": dict(temp=20.0, vegetation=0.7, light=0.55,
                    biomes=["temperate_forest", "grassland"],
                    why="forest sleeper/eater"),
    "eevee": dict(biomes=["grassland", "temperate_forest"],
                  why="adaptable generalist"),
    "vaporeon": dict(water_proximity=1.0, water_depth_m=4.0,
                     salinity_ppt=5.0, biomes=["pond_lake", "river", "coastal"],
                     why="water eeveelution"),
    "jolteon": dict(biomes=["grassland", "temperate_forest"],
                    why="electric eeveelution; open ground"),
    "flareon": dict(temp=30.0, humidity=0.3, water_proximity=0.1,
                    biomes=["grassland", "volcanic"],
                    why="fire eeveelution"),
    "mewtwo": dict(light=0.2, biomes=["cave", "rocky_highland"],
                   why="solitary cave dweller portrayal"),
    "mew": dict(temp=25.0, humidity=0.8, vegetation=0.9, light=0.6,
                biomes=["canopy", "temperate_forest"],
                why="jungle canopy portrayal"),
    "magmar": dict(temp=40.0, humidity=0.15, water_proximity=0.0,
                   biomes=["volcanic"], why="volcano dweller"),
    "jynx": dict(temp=-2.0, humidity=0.6, biomes=["tundra", "cave"],
                 why="ice type; cold habitat"),
    "omanyte": dict(water_proximity=1.0, water_depth_m=30.0,
                    salinity_ppt=35.0, light=0.25,
                    biomes=["deep_water", "coastal"],
                    why="ancient deep-sea cephalopod analogue"),
    "omastar": dict(water_proximity=1.0, water_depth_m=35.0,
                    salinity_ppt=35.0, light=0.2,
                    biomes=["deep_water", "coastal"],
                    why="omanyte line; deep sea"),
    "kabuto": dict(water_proximity=0.95, water_depth_m=8.0,
                   salinity_ppt=32.0, biomes=["coastal", "deep_water"],
                   why="ancient shore arthropod analogue"),
    "kabutops": dict(water_proximity=0.85, water_depth_m=5.0,
                     salinity_ppt=30.0, biomes=["coastal", "wetland"],
                     why="kabuto line; shore hunter"),
    "aerodactyl": dict(altitude_m=1500.0, temp=20.0,
                       biomes=["rocky_highland", "coastal"],
                       why="ancient soaring predator; cliffs"),
    "tangela": dict(humidity=0.85, vegetation=0.95, light=0.5,
                    biomes=["temperate_forest", "wetland"],
                    why="vine mass; humid forest"),
    "grimer": dict(humidity=0.85, light=0.3, water_proximity=0.6,
                   biomes=["wetland", "urban_edge"],
                   why="sludge dweller; wet polluted places"),
    "muk": dict(humidity=0.85, light=0.3, water_proximity=0.6,
                biomes=["wetland", "urban_edge"], why="sludge line"),
    "koffing": dict(light=0.4, biomes=["urban_edge", "volcanic"],
                    why="gas organism; industrial air"),
    "weezing": dict(light=0.4, biomes=["urban_edge", "volcanic"],
                    why="gas line"),
    "porygon": dict(biomes=["urban_edge"], light=0.6,
                    why="artificial digital organism; built environment"),
    "ditto": dict(biomes=["cave", "grassland", "urban_edge"],
                  why="amorphous generalist"),
}


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def derive(bench: dict, locomotion: str | None) -> dict:
    cd = bench["canonical_data"]
    species = bench["pokemon"]
    types = list(cd.get("types") or [])
    habitat = cd.get("habitat") or "rare"
    base = dict(HABITAT_BASE.get(habitat, HABITAT_BASE["rare"]))
    biomes = list(base.pop("biomes"))
    terrain = base.pop("terrain")
    vals = {k: (float(v) if v is not None else None)
            for k, v in base.items()}
    # Primary type shifts fully, secondary at half strength.
    for i, t in enumerate(types):
        shift = TYPE_SHIFT.get(t, {})
        scale = 1.0 if i == 0 else 0.5
        for key, delta in shift.items():
            if key == "biomes":
                for b in delta:
                    if b not in biomes:
                        biomes.append(b)
            elif vals.get(key) is not None:
                vals[key] += delta * scale
            elif key == "water_depth_m":
                vals[key] = max(0.0, delta * scale)
    # Locomotion needs (model registry body plan).
    if locomotion == "aquatic":
        vals["water_proximity"] = max(vals["water_proximity"] or 0, 0.95)
        vals["water_depth_m"] = max(vals["water_depth_m"] or 0, 4.0)
        vals["humidity"] = max(vals["humidity"] or 0, 0.85)
    elif locomotion == "avian":
        vals["altitude_m"] = max(vals["altitude_m"] or 0, 500.0)
    elif locomotion == "plant":
        vals["vegetation"] = max(vals["vegetation"] or 0, 0.75)
        vals["humidity"] = max(vals["humidity"] or 0, 0.65)
    elif locomotion == "floating":
        vals["light"] = min(vals["light"] if vals["light"] is not None else 0.6,
                            0.55)
    curated = CURATED.get(species)
    why = None
    if curated:
        curated = dict(curated)
        why = curated.pop("why", None)
        if "biomes" in curated:
            biomes = list(curated.pop("biomes"))
        for key, value in curated.items():
            vals[key] = float(value)
    # Clamp to physical ranges.
    vals["temp"] = _clamp(vals["temp"], -15.0, 45.0)
    for key in ("humidity", "vegetation", "light", "water_proximity"):
        vals[key] = _clamp(vals[key] if vals[key] is not None else 0.5,
                           0.0, 1.0)
    vals["water_depth_m"] = _clamp(vals["water_depth_m"] or 0.0, 0.0, 60.0)
    vals["altitude_m"] = _clamp(vals["altitude_m"] or 0.0, 0.0, 3000.0)
    if vals.get("salinity_ppt") is not None:
        vals["salinity_ppt"] = _clamp(vals["salinity_ppt"], 0.0, 40.0)
    # Tolerance half-widths: broad for generalists, narrow for
    # specialists (aquatic depth, cave light, ice/fire temperature).
    temp_tol = 9.0
    if "ice" in types or "fire" in types:
        temp_tol = 11.0
    confidence = 0.55
    method = "habitat_type_locomotion_derivation"
    if habitat == "rare":
        confidence = 0.4
    if curated is not None:
        confidence = 0.8
        method = "curated_override+derivation"
    analogues = [a.get("analogue_organism")
                 for a in bench.get("analogues", [])][:3]
    return {
        "species": species,
        "dex": bench.get("national_dex_number"),
        "types": types,
        "habitat": habitat,
        "locomotion_family": locomotion,
        "preferred_biomes": biomes[:4],
        "terrain": terrain,
        "temperature_c": {
            "preferred": round(vals["temp"], 1),
            "min": round(vals["temp"] - temp_tol, 1),
            "max": round(vals["temp"] + temp_tol, 1)},
        "humidity": {
            "preferred": round(vals["humidity"], 2),
            "min": round(_clamp(vals["humidity"] - 0.35, 0, 1), 2),
            "max": round(_clamp(vals["humidity"] + 0.35, 0, 1), 2)},
        "water": {
            "proximity_preferred": round(vals["water_proximity"], 2),
            "depth_m_preferred": round(vals["water_depth_m"], 1),
            "depth_m_max": round(max(vals["water_depth_m"] * 2.5,
                                     vals["water_depth_m"] + 5.0), 1)},
        "vegetation_density_preferred": round(vals["vegetation"], 2),
        "light_level_preferred": round(vals["light"], 2),
        "altitude_m": {
            "preferred": round(vals["altitude_m"], 0),
            "min": round(max(0.0, vals["altitude_m"] - 700.0), 0),
            "max": round(vals["altitude_m"] + 900.0, 0)},
        "salinity_ppt": (
            {"preferred": round(vals["salinity_ppt"], 1),
             "min": round(max(0.0, vals["salinity_ppt"] - 12.0), 1),
             "max": round(min(40.0, vals["salinity_ppt"] + 10.0), 1)}
            if vals.get("salinity_ppt") is not None else None),
        "shelter_preferred": round(_clamp(
            0.3 + 0.4 * vals["vegetation"]
            + (0.25 if habitat == "cave" else 0.0), 0, 1), 2),
        "confidence": confidence,
        "provenance": {
            "method": method,
            "classification": "evidence_derived_model_parameters_not_canon",
            "sources": ["seed_benchmarks.json types/habitat/analogues",
                        "model_registry.json locomotion"]
                       + (["curated portrayal override"] if why else []),
            "rationale": why,
            "analogue_organisms": analogues,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--refresh", action="store_true",
                        help="regenerate all entries (default merge-only)")
    args = parser.parse_args()
    benchmarks = json.loads(
        (DATA / "seed_benchmarks.json").read_text())["benchmarks"]
    registry = json.loads((DATA / "model_registry.json").read_text())
    locomotion = {e["name"]: e["locomotion"]["family"]
                  for e in registry.get("species", [])}
    existing: dict[str, dict] = {}
    if OUT.exists() and not args.refresh:
        prior = json.loads(OUT.read_text())
        existing = {p["species"]: p for p in prior.get("profiles", [])}
    profiles, kept, added = [], 0, 0
    for bench in sorted(benchmarks,
                        key=lambda b: b.get("national_dex_number") or 999):
        species = bench["pokemon"]
        if species in existing:
            profiles.append(existing[species])
            kept += 1
        else:
            profiles.append(derive(bench, locomotion.get(species)))
            added += 1
    payload = {
        "schema": "pokebio.niche_profiles/1",
        "generation": 1,
        "count": len(profiles),
        "classification": "evidence_derived_model_parameters_not_canon",
        "profiles": profiles,
    }
    OUT.write_text(json.dumps(payload, indent=1, sort_keys=True) + "\n")
    print(f"niche profiles: {len(profiles)} "
          f"({kept} kept merge-only, {added} generated) -> {OUT}")


if __name__ == "__main__":
    main()
