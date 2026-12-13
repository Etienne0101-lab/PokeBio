"""Environment asset registry — compartmentalized, miniaturized biome scenes.

Each biome compartment gets one generative-environment asset entry: a
deterministic generation prompt spec derived from biome conditions, the
source WorldForge world (once generated), proxy asset URLs, the
decimation (miniaturization) profile, and measured size/triangle stats.

Lifecycle status: spec_only -> queued -> generated -> decimated -> live.
Generation itself is Stephen-approved per job and never triggered here;
this module is registry + spec derivation only. See
docs/ENVIRONMENT_ASSETS.md and services/environment_generation.py.

Asset URLs are same-origin proxy paths
(/api/v1/worldforge/generated/worlds/{id}/assets/{name}); scene binaries
are never bundled in the repo.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

REGISTRY_PATH = Path(__file__).resolve().parents[2] / "data" / "environment_assets.json"
PROXY_BASE = "/api/v1/worldforge/generated/worlds"

STATUSES = ("spec_only", "queued", "generating", "decimating",
            "live", "failed",
            # Legacy aliases from the first registry pass.
            "generated", "decimated")

# Biome catalogue. Conditions align with routers/habitats.py presets where
# they exist (temperature_c, humidity, precipitation, light_level,
# water_available, vegetation_density in 0..1); terrain/vegetation/water/
# palette descriptors drive the deterministic prompt spec. The concurrent
# compartments/niche agent may extend this catalogue — entries are keyed
# by biome id and unknown fields are preserved on load.
BIOME_SPECS: dict[str, dict[str, Any]] = {
    "temperate_forest": dict(
        name="Temperate Forest", temperature_c=18.0, humidity=0.6,
        precipitation=0.5, light_level=0.7, water_available=0.7,
        vegetation_density=0.8,
        terrain="gently rolling forest floor with mossy rocks and a winding dirt path",
        vegetation="tall oak and pine trees, ferns and underbrush",
        water="a narrow clear stream between the trees",
        palette=["deep green", "moss", "warm brown", "soft gold"]),
    "tropical_rainforest": dict(
        name="Tropical Rainforest", temperature_c=27.0, humidity=0.9,
        precipitation=0.9, light_level=0.8, water_available=0.9,
        vegetation_density=0.9,
        terrain="dense jungle floor with buttress roots and fallen logs",
        vegetation="towering kapok trees, broad-leaf plants and hanging vines",
        water="a slow muddy river with lily pads",
        palette=["emerald", "lime", "teal shadow", "orchid pink"]),
    "canopy": dict(
        name="Forest Canopy", temperature_c=25.0, humidity=0.85,
        precipitation=0.8, light_level=1.0, water_available=0.5,
        vegetation_density=0.9,
        terrain="interlocking branches and leaf platforms high above the ground",
        vegetation="dense sunlit treetops, epiphytes and hanging moss",
        water="small rain pools cupped in giant leaves",
        palette=["sunlit green", "sky blue", "warm amber"]),
    "grassland": dict(
        name="Grassland Meadow", temperature_c=22.0, humidity=0.4,
        precipitation=0.4, light_level=0.8, water_available=0.4,
        vegetation_density=0.5,
        terrain="open rolling meadow with gentle hills",
        vegetation="tall grass, wildflowers and scattered pine trees",
        water="a small still pond reflecting the sky",
        palette=["lush green", "sky blue", "wildflower yellow", "white"]),
    "wetland": dict(
        name="Wetland Marsh", temperature_c=20.0, humidity=0.9,
        precipitation=0.8, light_level=0.6, water_available=1.0,
        vegetation_density=0.8,
        terrain="soggy marshland with muddy banks and reed beds",
        vegetation="cattails, reeds, mangrove roots and water lilies",
        water="shallow brackish pools and winding channels",
        palette=["sage green", "mud brown", "mist grey", "pale blue"]),
    "pond": dict(
        name="Freshwater Pond", temperature_c=16.0, humidity=0.8,
        precipitation=0.5, light_level=0.7, water_available=1.0,
        vegetation_density=0.4,
        terrain="soft grassy banks sloping into calm water",
        vegetation="reeds, lily pads and overhanging willow branches",
        water="a calm reflective pond with visible shallow bottom",
        palette=["pond blue", "reed green", "sand", "willow silver"]),
    "river": dict(
        name="Riverbank", temperature_c=15.0, humidity=0.8,
        precipitation=0.6, light_level=0.7, water_available=1.0,
        vegetation_density=0.5,
        terrain="pebbly riverbank with smooth boulders and rapids",
        vegetation="alder trees, grasses and moss-covered stones",
        water="a fast clear river with white-water riffles",
        palette=["river blue", "stone grey", "alder green", "foam white"]),
    "coastal": dict(
        name="Coastal Shore", temperature_c=19.0, humidity=0.7,
        precipitation=0.5, light_level=0.7, water_available=0.9,
        vegetation_density=0.3,
        terrain="sandy beach with tide pools and weathered rocks",
        vegetation="dune grass and low salt-tolerant shrubs",
        water="gentle ocean surf and clear tide pools",
        palette=["sand", "seafoam", "ocean blue", "driftwood grey"]),
    "deep_water": dict(
        name="Deep Water", temperature_c=8.0, humidity=1.0,
        precipitation=0.0, light_level=0.25, water_available=1.0,
        vegetation_density=0.3,
        terrain="underwater rock formations and sandy seabed",
        vegetation="kelp forests, coral clusters and sea fans",
        water="deep blue open water with god rays from the surface",
        palette=["deep blue", "teal", "coral orange", "kelp green"]),
    "rocky_highland": dict(
        name="Rocky Highland", temperature_c=8.0, humidity=0.5,
        precipitation=0.5, light_level=0.6, water_available=0.3,
        vegetation_density=0.3,
        terrain="craggy mountain slopes with scree and cliff faces",
        vegetation="hardy pines, alpine grasses and lichen-covered rock",
        water="a thin mountain waterfall into a rocky pool",
        palette=["slate grey", "pine green", "snow white", "rust"]),
    "cave": dict(
        name="Cavern", temperature_c=12.0, humidity=0.85,
        precipitation=0.0, light_level=0.1, water_available=0.5,
        vegetation_density=0.1,
        terrain="vast underground cavern with stalactites and crystal formations",
        vegetation="glowing fungi and moss patches",
        water="a still underground lake reflecting crystal light",
        palette=["dark stone", "crystal violet", "fungal teal", "amber glow"]),
    "volcanic": dict(
        name="Volcanic Field", temperature_c=38.0, humidity=0.15,
        precipitation=0.05, light_level=0.7, water_available=0.05,
        vegetation_density=0.05,
        terrain="black basalt plains with cracked lava crust",
        vegetation="sparse charred shrubs and ash-dusted rock",
        water="a glowing lava stream between basalt columns",
        palette=["basalt black", "lava orange", "ash grey", "ember red"]),
    "desert": dict(
        name="Desert Dunes", temperature_c=34.0, humidity=0.1,
        precipitation=0.05, light_level=1.0, water_available=0.1,
        vegetation_density=0.1,
        terrain="sweeping sand dunes with rocky outcrops",
        vegetation="saguaro cacti, dry shrubs and a small oasis palm cluster",
        water="a tiny oasis pool ringed by palms",
        palette=["dune gold", "terracotta", "cactus green", "pale sky"]),
    "tundra": dict(
        name="Snow Tundra", temperature_c=-5.0, humidity=0.7,
        precipitation=0.4, light_level=0.5, water_available=0.4,
        vegetation_density=0.2,
        terrain="snow-covered plains with frozen hummocks and ice sheets",
        vegetation="stunted spruce, lichen and frost-covered shrubs",
        water="a partially frozen lake with cracked ice",
        palette=["snow white", "ice blue", "spruce green", "dawn pink"]),
}

# The one generated + decimated + live world (2026-12-12). Prompt was
# "a lush green meadow with a small pond and pine trees, bright daylight"
# -> grassland compartment. Stats measured, not estimated.
LIVE_WORLD = {
    "biome": "grassland",
    "source_world_id": "hw-24dbc464315e",
    "status": "live",
    "decimation": {"profile": "phone", "ratio": 0.12, "error": 0.0015,
                   "tool": "gltf-transform weld/simplify/meshopt"},
    "stats": {
        "source_bytes": 325_588_728, "web_bytes": 7_373_272,
        "panorama_bytes": 2_753_536,
        "source_triangles": 16_365_768, "web_triangles": 1_963_695,
        "source_vertices": 8_074_800, "web_vertices": 873_272,
        "bounds_m": 29.4,
    },
    "provenance": {
        "source": "HunyuanWorld-1.0 via WorldForge worker (Modal A100-40GB)",
        "licence_class": "generated_development",
        "notes": "Job wfjob-b2c1531365f4, 1014s. FLUX.1-dev panorama stage "
                 "is non-commercial-licensed; see docs/ENVIRONMENT_ASSETS.md.",
    },
}


def _light_phrase(light_level: float) -> str:
    if light_level >= 0.9:
        return "bright midday sunlight"
    if light_level >= 0.6:
        return "warm daylight"
    if light_level >= 0.35:
        return "soft diffused light"
    if light_level >= 0.15:
        return "dim ambient glow"
    return "near-darkness lit by bioluminescent accents"


def derive_prompt_spec(biome: str) -> dict[str, Any]:
    """Deterministic generation prompt spec from biome conditions.

    Same biome -> byte-identical spec (no RNG, no clock), so specs are
    reviewable, diffable, and reproducible before any GPU spend.
    """
    spec = BIOME_SPECS[biome]
    prompt = (
        f"{spec['terrain']}, {spec['vegetation']}, {spec['water']}, "
        f"{_light_phrase(spec['light_level'])}, "
        f"palette of {', '.join(spec['palette'])}, "
        f"360 degree equirectangular panorama, seamless horizon, "
        f"no characters, no text, naturalistic stylized 3D environment"
    )
    return {
        "prompt": prompt,
        "style": "naturalistic stylized, vertex-colour friendly, "
                 "readable silhouettes at miniature scale",
        "conditions": {k: spec[k] for k in (
            "temperature_c", "humidity", "precipitation", "light_level",
            "water_available", "vegetation_density")},
        "palette": list(spec["palette"]),
    }


def asset_urls(world_id: Optional[str]) -> dict[str, Optional[str]]:
    if not world_id:
        return {"scene_glb": None, "scene_web_glb": None, "panorama": None}
    base = f"{PROXY_BASE}/{world_id}/assets"
    return {
        "scene_glb": f"{base}/scene.glb",
        "scene_web_glb": f"{base}/scene-web.glb",
        "panorama": f"{base}/panorama.png",
    }


def build_entry(biome: str) -> dict[str, Any]:
    spec = BIOME_SPECS[biome]
    entry: dict[str, Any] = {
        "biome": biome,
        "name": spec["name"],
        "status": "spec_only",
        "prompt_spec": derive_prompt_spec(biome),
        "source_world_id": None,
        "assets": asset_urls(None),
        "decimation": {"profile": "phone", "ratio": 0.12, "error": 0.0015,
                       "tool": "gltf-transform weld/simplify/meshopt"},
        "stats": None,
        "provenance": {
            "source": "spec derived from biome conditions; not yet generated",
            "licence_class": "generated_development",
            "notes": "Generation requires Stephen's per-job approval.",
        },
    }
    if biome == LIVE_WORLD["biome"]:
        entry.update({
            "status": LIVE_WORLD["status"],
            "source_world_id": LIVE_WORLD["source_world_id"],
            "assets": asset_urls(LIVE_WORLD["source_world_id"]),
            "decimation": LIVE_WORLD["decimation"],
            "stats": LIVE_WORLD["stats"],
            "provenance": LIVE_WORLD["provenance"],
        })
    return entry


def build_registry() -> dict[str, Any]:
    return {
        "schema": "pokebio.environment_assets/1",
        "asset_policy": "generated scenes served via same-origin proxy; "
                        "binaries never bundled in repo; FLUX panorama "
                        "stage non-commercial (see docs)",
        "biomes": [build_entry(b) for b in sorted(BIOME_SPECS)],
    }


def load_registry(path: Path = REGISTRY_PATH) -> dict[str, Any]:
    """Load registry JSON; fall back to freshly built specs if absent.

    Defensive merge: file entries win, but biomes added to BIOME_SPECS
    since the file was written appear as spec_only, and unknown fields
    in file entries are preserved.
    """
    built = {e["biome"]: e for e in build_registry()["biomes"]}
    if path.exists():
        try:
            data = json.loads(path.read_text())
            for entry in data.get("biomes", []):
                if isinstance(entry, dict) and entry.get("biome") in built:
                    merged = {**built[entry["biome"]], **entry}
                    built[entry["biome"]] = merged
        except (json.JSONDecodeError, OSError):
            pass  # corrupt registry must never break the API
    return {
        "schema": "pokebio.environment_assets/1",
        "asset_policy": build_registry()["asset_policy"],
        "biomes": [built[b] for b in sorted(built)],
    }


def get_biome_entry(biome: str) -> Optional[dict[str, Any]]:
    for entry in load_registry()["biomes"]:
        if entry["biome"] == biome:
            return entry
    return None


def registry_summary(registry: dict[str, Any]) -> dict[str, Any]:
    by_status = {s: 0 for s in STATUSES}
    for e in registry.get("biomes", []):
        if e.get("status") in by_status:
            by_status[e["status"]] += 1
    return {
        "total_biomes": len(registry.get("biomes", [])),
        "by_status": by_status,
        "live_biomes": [e["biome"] for e in registry.get("biomes", [])
                        if e.get("status") == "live"],
    }
