"""Biome catalogue for virtual-environment compartments.

Each biome is a base microclimate + resource regime + a scene spec
the rendering phase will consume (per-compartment miniaturized
environments). Values are analytical model parameters, not canon.
Compartment microclimate state starts at the biome base and is then
modulated by day/night light, season, occupancy and resource use.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Biome:
    id: str
    name: str
    description: str
    temperature_c: float
    humidity: float          # 0..1
    light_factor: float      # multiplier on ambient day/night light
    water_coverage: float    # 0..1 surface water fraction
    water_depth_m: float
    vegetation_density: float
    food_base: float         # 0..1 resource equilibrium
    water_base: float
    shelter_base: float
    altitude_m: float
    salinity_ppt: float | None
    terrain: str
    diurnal_temp_amplitude_c: float = 4.0
    seasonal_temp_amplitude_c: float = 6.0
    food_regen_rate: float = 0.01    # fraction of gap closed / tick
    water_regen_rate: float = 0.02
    vegetation_regen_rate: float = 0.004
    capacity: int = 14               # soft carrying capacity / compartment
    scene: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "name": self.name,
            "description": self.description,
            "base_conditions": {
                "temperature_c": self.temperature_c,
                "humidity": self.humidity,
                "light_factor": self.light_factor,
                "water_coverage": self.water_coverage,
                "water_depth_m": self.water_depth_m,
                "vegetation_density": self.vegetation_density,
                "food": self.food_base, "water": self.water_base,
                "shelter": self.shelter_base,
                "altitude_m": self.altitude_m,
                "salinity_ppt": self.salinity_ppt,
                "terrain": self.terrain},
            "modulation": {
                "diurnal_temp_amplitude_c": self.diurnal_temp_amplitude_c,
                "seasonal_temp_amplitude_c": self.seasonal_temp_amplitude_c},
            "resources": {
                "food_regen_rate": self.food_regen_rate,
                "water_regen_rate": self.water_regen_rate,
                "vegetation_regen_rate": self.vegetation_regen_rate,
                "capacity": self.capacity},
            "scene_spec": dict(self.scene),
        }


def _scene(ground, water, sky, fog, props, canopy=0.0, particles=None):
    return {"palette": {"ground": ground, "water": water, "sky_tint": sky},
            "fog": fog, "props": props, "canopy_density": canopy,
            "particles": particles or []}


BIOMES: dict[str, Biome] = {b.id: b for b in [
    Biome("temperate_forest", "Temperate Forest",
          "Mixed broadleaf forest with undergrowth and clearings.",
          20.0, 0.62, 0.75, 0.12, 0.4, 0.8, 0.72, 0.55, 0.75, 200.0, None,
          "forest_floor", capacity=16,
          scene=_scene("#3d6b35", "#2e5f6e", "#bcd8e8",
                       {"color": "#cfe3d8", "density": 0.012},
                       ["broadleaf_tree", "fern", "fallen_log", "mushroom"],
                       canopy=0.65, particles=["pollen", "fireflies_night"])),
    Biome("canopy", "Rainforest Canopy",
          "Warm humid treetop layer; vertical habitat.",
          26.0, 0.88, 0.95, 0.05, 0.0, 0.95, 0.8, 0.6, 0.7, 350.0, None,
          "canopy", diurnal_temp_amplitude_c=2.5,
          seasonal_temp_amplitude_c=2.0, capacity=12,
          scene=_scene("#2c5f2e", "#2e6e5f", "#cfe8d8",
                       {"color": "#d8ecd9", "density": 0.02},
                       ["emergent_tree", "vine", "orchid", "branch_platform"],
                       canopy=0.95, particles=["mist", "spores"])),
    Biome("grassland", "Grassland",
          "Open meadow with scattered shrubs; sun-exposed.",
          23.0, 0.48, 1.0, 0.06, 0.2, 0.55, 0.68, 0.4, 0.35, 150.0, None,
          "grassland", diurnal_temp_amplitude_c=5.0, capacity=16,
          scene=_scene("#7fae4c", "#3d7ea6", "#bfe0f2",
                       {"color": "#e6f0dc", "density": 0.006},
                       ["grass_tuft", "wildflower", "shrub", "burrow"],
                       particles=["pollen", "seeds"])),
    Biome("wetland", "Wetland / Marsh",
          "Shallow water, reeds and saturated soil.",
          21.0, 0.85, 0.85, 0.55, 0.8, 0.7, 0.75, 0.9, 0.55, 20.0, 2.0,
          "marsh", capacity=14,
          scene=_scene("#4c6b3a", "#3a6e63", "#c8e2dd",
                       {"color": "#dcebe2", "density": 0.018},
                       ["reed", "lily_pad", "mud_bank", "willow"],
                       canopy=0.2, particles=["mist", "midges"])),
    Biome("pond_lake", "Pond / Lake",
          "Still fresh water with vegetated margins.",
          19.0, 0.8, 0.9, 0.85, 4.0, 0.35, 0.65, 1.0, 0.4, 30.0, 0.5,
          "lakebed", diurnal_temp_amplitude_c=2.0, capacity=14,
          scene=_scene("#5b7a4a", "#2f6f8f", "#bcdcf0",
                       {"color": "#d9eaf2", "density": 0.008},
                       ["lily_pad", "reed", "submerged_rock", "dock_log"],
                       particles=["dragonflies", "ripples"])),
    Biome("river", "River",
          "Flowing fresh water channel with banks.",
          17.0, 0.78, 0.9, 0.6, 2.5, 0.45, 0.6, 1.0, 0.45, 80.0, 0.3,
          "riverbank", diurnal_temp_amplitude_c=2.5, capacity=12,
          scene=_scene("#66784a", "#35748f", "#c2e0ee",
                       {"color": "#dfeef2", "density": 0.008},
                       ["boulder", "willow", "gravel_bar", "waterfall_rock"],
                       canopy=0.25, particles=["spray", "leaves"])),
    Biome("deep_water", "Deep Water",
          "Open deep water column; dim, cold, saline.",
          12.0, 0.95, 0.35, 1.0, 30.0, 0.08, 0.55, 1.0, 0.3, 0.0, 35.0,
          "open_water", diurnal_temp_amplitude_c=0.8,
          seasonal_temp_amplitude_c=3.0, capacity=12,
          scene=_scene("#1d3a4a", "#14425e", "#7fa8c0",
                       {"color": "#12384e", "density": 0.03},
                       ["kelp", "coral_head", "rock_spire"],
                       particles=["marine_snow", "bubbles"])),
    Biome("coastal", "Coastal Shore",
          "Tidal shore: sand, rock pools, surf.",
          20.0, 0.78, 1.0, 0.45, 1.5, 0.25, 0.62, 0.95, 0.35, 5.0, 28.0,
          "shore", diurnal_temp_amplitude_c=3.0, capacity=14,
          scene=_scene("#c9b183", "#2e7d9b", "#c4e4f2",
                       {"color": "#e8f0ea", "density": 0.01},
                       ["tide_pool", "dune_grass", "driftwood", "shell_bed"],
                       particles=["sea_spray", "gulls"])),
    Biome("rocky_highland", "Rocky Highland",
          "Exposed slopes, scree and thin soil; thin air.",
          13.0, 0.4, 1.0, 0.04, 0.1, 0.22, 0.42, 0.32, 0.5, 1400.0, None,
          "rocky", diurnal_temp_amplitude_c=6.0,
          seasonal_temp_amplitude_c=8.0, capacity=12,
          scene=_scene("#7a7568", "#3d6e8f", "#c9dff0",
                       {"color": "#e2e8ea", "density": 0.01},
                       ["boulder", "scree", "pine", "cliff_ledge"],
                       particles=["dust", "cloud_wisps"])),
    Biome("cave", "Cave",
          "Dark, thermally stable underground chambers.",
          12.0, 0.72, 0.03, 0.15, 0.5, 0.04, 0.35, 0.5, 0.9, 300.0, None,
          "cave_floor", diurnal_temp_amplitude_c=0.3,
          seasonal_temp_amplitude_c=1.0, capacity=12,
          scene=_scene("#4a4540", "#274b57", "#1a1d24",
                       {"color": "#22252c", "density": 0.025},
                       ["stalactite", "stalagmite", "crystal_cluster",
                        "underground_pool"],
                       particles=["dust_motes", "drips"])),
    Biome("volcanic", "Volcanic",
          "Hot ash fields, vents and lava-warmed rock.",
          38.0, 0.18, 0.9, 0.0, 0.0, 0.05, 0.3, 0.12, 0.4, 700.0, None,
          "ash_field", diurnal_temp_amplitude_c=5.0,
          seasonal_temp_amplitude_c=3.0, capacity=10,
          scene=_scene("#3a3230", "#7a2e1a", "#d8b49a",
                       {"color": "#8a6a58", "density": 0.02},
                       ["obsidian", "vent", "ash_dune", "lava_crack"],
                       particles=["embers", "ash_fall"])),
    Biome("desert", "Desert",
          "Arid dunes and scrub; extreme diurnal swing.",
          33.0, 0.14, 1.0, 0.01, 0.0, 0.12, 0.34, 0.14, 0.3, 250.0, None,
          "sand", diurnal_temp_amplitude_c=9.0,
          seasonal_temp_amplitude_c=7.0, capacity=10,
          scene=_scene("#d3af72", "#3d7ea6", "#f2ddba",
                       {"color": "#f0e2c4", "density": 0.008},
                       ["dune", "cactus", "dry_bush", "oasis_rock"],
                       particles=["sand_drift", "heat_shimmer"])),
    Biome("tundra", "Tundra / Snowfield",
          "Cold open ground, snow cover, low shrubs.",
          -4.0, 0.55, 0.9, 0.1, 0.3, 0.18, 0.36, 0.45, 0.35, 900.0, None,
          "snowfield", diurnal_temp_amplitude_c=3.0,
          seasonal_temp_amplitude_c=10.0, capacity=10,
          scene=_scene("#e8eef2", "#5f8fae", "#d6e6f2",
                       {"color": "#eef4f8", "density": 0.015},
                       ["snow_drift", "low_shrub", "ice_rock", "frozen_pond"],
                       particles=["snowfall", "aurora_night"])),
    Biome("urban_edge", "Urban Edge",
          "Built-environment fringe: structures, gardens, pavement.",
          22.0, 0.45, 0.85, 0.05, 0.1, 0.22, 0.58, 0.5, 0.7, 50.0, None,
          "urban_edge", diurnal_temp_amplitude_c=4.0, capacity=14,
          scene=_scene("#8a8d90", "#3d7ea6", "#cfdde8",
                       {"color": "#dde3e6", "density": 0.01},
                       ["structure", "garden_bed", "lamp_post", "alley"],
                       particles=["dust", "pigeons"])),
]}


def get_biome(biome_id: str) -> Biome:
    return BIOMES[biome_id]


def biome_catalogue() -> list[dict[str, Any]]:
    return [BIOMES[k].to_dict() for k in sorted(BIOMES)]
