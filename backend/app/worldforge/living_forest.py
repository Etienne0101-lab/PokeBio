"""Living Forest — first WorldForge demonstration environment.

A complete, working procedural world built by the LOCAL provider: seeded
and deterministic (same seed => identical heightfield, entities, zones).
Dense deciduous forest, grassland clearings, a freshwater river with a
waterfall and pond, underground burrows, rock formations, fallen logs,
dense understory, elevated nesting sites, multiple microhabitats.

Render geometry and simulation geometry are built separately: the render
side holds instanced visual meshes with LOD; the sim side holds the
heightfield, collision volumes, nav surfaces and resource zones.
"""
from __future__ import annotations

import math
import random
from typing import Any

from .models import (
    CollisionVolume, EnvironmentalEntity, EnvironmentalZone, NavSurface,
    RenderGeometry, RenderMesh, ResourceZone, SimGeometry, World,
)

SIZE_M = 240.0
RES = 48  # heightfield resolution (48x48 cells)
WATER_LEVEL = 1.2

# Living Forest population (spec §6): species -> ecological role + count.
LIVING_FOREST_POPULATION: dict[str, dict[str, Any]] = {
    "pikachu": {"count": 8, "role": "small terrestrial omnivore-like organism",
                "zones": ["clearing", "forest"]},
    "bulbasaur": {"count": 8, "role": "herbivorous / photosynthetic hypothetical organism",
                  "zones": ["clearing", "meadow"]},
    "caterpie": {"count": 12, "role": "small herbivorous insect analogue",
                 "zones": ["forest", "meadow"]},
    "pidgeotto": {"count": 4, "role": "flying predator",
                  "zones": ["canopy", "clearing"]},
    "squirtle": {"count": 6, "role": "semi-aquatic organism",
                 "zones": ["riverine", "pond"]},
    "oddish": {"count": 10, "role": "photosynthetic organism",
               "zones": ["meadow", "clearing"]},
}

# Capability overrides for the demo population. These live in the DEMO
# config, not in the simulation core: the core derives capabilities from
# morphology / organs / types (see environmental_interactions.py) and the
# demo only supplies what the seed profiles do not yet declare.
LIVING_FOREST_CAPABILITIES: dict[str, list[str]] = {
    "pikachu": ["terrestrial", "shelter_seeking", "climbing", "social"],
    "bulbasaur": ["terrestrial", "light_seeking", "moisture_seeking",
                  "photosynthesis", "forage_vegetation", "shelter_seeking"],
    "caterpie": ["terrestrial", "forage_vegetation", "climbing", "shelter_seeking"],
    "pidgeotto": ["flight", "terrestrial", "nesting", "hunting"],
    "squirtle": ["terrestrial", "aquatic", "shelter_seeking", "moisture_seeking"],
    "oddish": ["terrestrial", "light_seeking", "moisture_seeking",
               "photosynthesis", "forage_vegetation"],
}


def _noise(rng: random.Random, n: int) -> list[list[float]]:
    """Seeded value noise, smoothed — deterministic terrain base."""
    raw = [[rng.random() for _ in range(n + 2)] for _ in range(n + 2)]
    out = []
    for iz in range(n):
        row = []
        for ix in range(n):
            s = 0.0
            for dz in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    s += raw[iz + 1 + dz][ix + 1 + dx]
            row.append(s / 9.0)
        out.append(row)
    return out


def _river_x(z: float) -> float:
    """Meandering river centreline (x as a function of z, metres)."""
    return -60.0 + 28.0 * math.sin(z / 55.0) + 10.0 * math.sin(z / 23.0)


def build_living_forest(seed: int = 42, name: str = "Living Forest",
                        prompt: str = "") -> World:
    rng = random.Random(seed)
    half = SIZE_M / 2.0
    noise = _noise(rng, RES)

    # --- heightfield: rolling terrain, carved river valley, pond basin ---
    heightfield: list[list[float]] = []
    for iz in range(RES):
        z = -half + (iz + 0.5) * SIZE_M / RES
        row = []
        for ix in range(RES):
            x = -half + (ix + 0.5) * SIZE_M / RES
            h = 2.0 + 6.0 * noise[iz][ix]
            h += 3.0 * math.sin(x / 60.0) * math.cos(z / 70.0)
            # river valley: depress terrain near the centreline
            d_river = abs(x - _river_x(z))
            if d_river < 14.0:
                h -= (14.0 - d_river) * 0.35
            # pond basin in the north-east quadrant
            d_pond = math.hypot(x - 70.0, z - 70.0)
            if d_pond < 22.0:
                h -= (22.0 - d_pond) * 0.18
            # waterfall cliff at the north end of the river
            if z < -95.0 and d_river < 16.0:
                h += 4.0
            row.append(round(max(0.0, h), 3))
        heightfield.append(row)

    def h_at(x: float, z: float) -> float:
        ix = max(0, min(RES - 1, int((x + half) / SIZE_M * RES)))
        iz = max(0, min(RES - 1, int((z + half) / SIZE_M * RES)))
        return heightfield[iz][ix]

    # --- zones / microhabitats ---
    zones = [
        EnvironmentalZone(id="zone_forest", name="Deciduous Forest", kind="forest",
                          bounds=[-120, -120, 120, 120], light=0.45, moisture=0.65,
                          vegetation_density=0.9, water_available=0.4,
                          food_available=0.7, shelter_available=0.9,
                          description="Dense deciduous canopy with understory."),
        EnvironmentalZone(id="zone_clearing_w", name="Western Clearing", kind="clearing",
                          bounds=[-110, -20, -55, 40], light=0.9, moisture=0.5,
                          vegetation_density=0.35, water_available=0.3,
                          food_available=0.6, shelter_available=0.3,
                          description="Open grassland clearing; feeding and display."),
        EnvironmentalZone(id="zone_clearing_e", name="Eastern Clearing", kind="clearing",
                          bounds=[30, -60, 100, 0], light=0.85, moisture=0.55,
                          vegetation_density=0.4, water_available=0.35,
                          food_available=0.65, shelter_available=0.35,
                          description="Open grassland clearing near the river."),
        EnvironmentalZone(id="zone_river", name="River Corridor", kind="riverine",
                          bounds=[-110, -120, -20, 120], light=0.7, moisture=0.95,
                          vegetation_density=0.5, water_available=1.0,
                          food_available=0.5, shelter_available=0.4,
                          description="Freshwater river system; aquatic habitat."),
        EnvironmentalZone(id="zone_pond", name="Waterfall Pond", kind="pond",
                          bounds=[45, 45, 95, 95], light=0.75, moisture=1.0,
                          vegetation_density=0.45, water_available=1.0,
                          food_available=0.55, shelter_available=0.5,
                          description="Pond below the waterfall; still freshwater."),
        EnvironmentalZone(id="zone_meadow", name="Southern Meadow", kind="meadow",
                          bounds=[-40, 70, 60, 120], light=0.95, moisture=0.6,
                          vegetation_density=0.55, water_available=0.45,
                          food_available=0.8, shelter_available=0.25,
                          description="Sunlit meadow; photosynthesis and grazing."),
        EnvironmentalZone(id="zone_burrows", name="Burrow Field", kind="burrow_field",
                          bounds=[-100, 60, -40, 115], light=0.5, moisture=0.6,
                          vegetation_density=0.5, water_available=0.35,
                          food_available=0.5, shelter_available=1.0,
                          description="Underground burrows; nesting and resting."),
        EnvironmentalZone(id="zone_canopy", name="Canopy Nesting Belt", kind="canopy",
                          bounds=[-120, -120, 120, 120], light=0.6, moisture=0.6,
                          vegetation_density=0.9, water_available=0.3,
                          food_available=0.5, shelter_available=0.8,
                          description="Elevated nesting locations in the canopy."),
    ]

    # --- entities (semantic objects; interpretation rules live in world_interpreter) ---
    entities: list[EnvironmentalEntity] = []
    raw_objects: list[dict[str, Any]] = []
    eid = 0

    def add(category: str, subtype: str, x: float, z: float, y: float | None = None) -> None:
        nonlocal eid
        eid += 1
        raw_objects.append({"object_id": f"habitat_{category}_{eid:03d}",
                            "category": category, "subtype": subtype,
                            "position": [round(x, 1), round(h_at(x, z) if y is None else y, 1),
                                         round(z, 1)]})

    for _ in range(120):  # deciduous trees
        x, z = rng.uniform(-115, 115), rng.uniform(-115, 115)
        if abs(x - _river_x(z)) < 12 or math.hypot(x - 70, z - 70) < 20:
            continue
        add("tree", rng.choice(["large_deciduous_tree", "oak", "maple"]), x, z)
    for _ in range(40):  # grass / understory patches
        add("grass", "dense_understory", rng.uniform(-115, 115), rng.uniform(-115, 115))
    for _ in range(24):  # moss-covered boulders
        add("rock", "moss_boulder", rng.uniform(-110, 110), rng.uniform(-110, 110))
    for _ in range(14):  # fallen logs
        add("log", "fallen_log", rng.uniform(-100, 100), rng.uniform(-100, 100))
    for _ in range(10):  # burrows
        add("burrow", "underground_burrow", rng.uniform(-100, -40), rng.uniform(60, 115))
    for _ in range(30):  # flowers
        add("flower", "wildflower", rng.uniform(-110, 110), rng.uniform(-110, 110))
    for _ in range(6):  # nesting sites (elevated)
        x, z = rng.uniform(-100, 100), rng.uniform(-100, 100)
        add("nest", "canopy_nest", x, z, y=h_at(x, z) + 9.0)
    add("waterfall", "waterfall", -60.0, -100.0, y=6.0)
    add("pond", "waterfall_pond", 70.0, 70.0, y=WATER_LEVEL)
    add("river", "freshwater_river", -60.0, 0.0, y=WATER_LEVEL)
    add("clearing", "grassland_clearing", -82.0, 10.0)
    add("clearing", "grassland_clearing", 65.0, -30.0)

    from .world_interpreter import interpret_object
    entities = [interpret_object(o) for o in raw_objects]

    # --- render geometry (visual, instanced, LOD) ---
    render = RenderGeometry(
        meshes=[
            RenderMesh(id="terrain", kind="terrain", lod_levels=4, instance_count=1,
                       material="terrain", triangles=RES * RES * 2),
            RenderMesh(id="trees", kind="tree", lod_levels=3, instance_count=120,
                       material="bark_leaf", triangles=2400),
            RenderMesh(id="understory", kind="grass", lod_levels=2, instance_count=400,
                       material="grass", triangles=120),
            RenderMesh(id="rocks", kind="rock", lod_levels=3, instance_count=24,
                       material="moss_rock", triangles=800),
            RenderMesh(id="water", kind="water", lod_levels=2, instance_count=3,
                       material="water", triangles=600),
            RenderMesh(id="logs", kind="log", lod_levels=2, instance_count=14,
                       material="wood", triangles=300),
        ],
        textures=["forest_floor", "bark", "leaf_canopy", "water_surface", "moss_rock"],
        panorama_url=None,
    )

    # --- simulation geometry (collision / nav / resources only) ---
    collision = [
        CollisionVolume(id="col_rock_%02d" % i, kind="cylinder",
                        center=[e.position[0], e.position[1], e.position[2]],
                        size=[2.0, 2.0, 2.0], blocks="terrestrial")
        for i, e in enumerate(entities) if e.category == "rock"
    ]
    collision.append(CollisionVolume(id="col_waterfall", kind="box",
                                     center=[-60.0, 3.0, -100.0], size=[8.0, 6.0, 4.0],
                                     blocks="terrestrial"))
    nav_surfaces = [
        NavSurface(id="nav_ground", kind="walkable", bounds=[-120, -120, 120, 120],
                   max_slope_deg=30.0),
        NavSurface(id="nav_river", kind="water",
                   bounds=[-110, -120, -20, 120], max_slope_deg=10.0),
        NavSurface(id="nav_pond", kind="water", bounds=[45, 45, 95, 95],
                   max_slope_deg=10.0),
        NavSurface(id="nav_canopy", kind="climbable", bounds=[-120, -120, 120, 120],
                   max_slope_deg=60.0),
        NavSurface(id="nav_burrows", kind="shelter", bounds=[-100, 60, -40, 115],
                   max_slope_deg=30.0),
    ]
    resources = [
        ResourceZone(id="res_river_water", resource="water", center=[-60.0, 1.2, 0.0],
                     radius_m=40.0, amount=1.0, species=["squirtle", "pikachu", "bulbasaur"]),
        ResourceZone(id="res_pond_water", resource="water", center=[70.0, 1.2, 70.0],
                     radius_m=18.0, amount=1.0, species=["squirtle", "pikachu"]),
        ResourceZone(id="res_meadow_food", resource="food", center=[10.0, 3.0, 95.0],
                     radius_m=35.0, amount=0.9, species=["bulbasaur", "caterpie", "oddish", "pikachu"]),
        ResourceZone(id="res_clearing_food", resource="food", center=[-82.0, 3.0, 10.0],
                     radius_m=25.0, amount=0.7, species=["pikachu", "bulbasaur", "caterpie"]),
        ResourceZone(id="res_burrow_shelter", resource="shelter", center=[-70.0, 2.0, 88.0],
                     radius_m=22.0, amount=1.0, species=["pikachu", "caterpie", "squirtle"]),
        ResourceZone(id="res_canopy_nest", resource="nesting", center=[0.0, 12.0, 0.0],
                     radius_m=60.0, amount=0.8, species=["pidgeotto"]),
        ResourceZone(id="res_meadow_light", resource="light", center=[10.0, 3.0, 95.0],
                     radius_m=35.0, amount=0.95, species=["bulbasaur", "oddish"]),
    ]
    sim = SimGeometry(terrain_resolution=RES, terrain_size_m=SIZE_M,
                      heightfield=heightfield, water_level_m=WATER_LEVEL,
                      collision_volumes=collision, nav_surfaces=nav_surfaces,
                      resource_zones=resources)

    return World(id="living-forest", name=name, biome="temperate_forest",
                 prompt=prompt or "vast temperate forest ecosystem with river, "
                 "waterfall, clearings, burrows and nesting sites",
                 provider="local", seed=seed, size_m=SIZE_M,
                 weather={"precipitation": 0.2, "temperature_c": 18.0,
                          "wind_ms": 2.0, "light": 0.7},
                 render_geometry=render, sim_geometry=sim,
                 entities=entities, zones=zones)
