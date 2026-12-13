"""Virtual-environment infrastructure (2026-12-12).

Species-tailored ecosystem compartments: niche profiles for all 151
Gen 1 species, a biome catalogue with microclimate/resource regimes,
compartment graph with preference-driven roaming, bounded physiology
coupling, persistence, and a rendering scene-spec contract for the
per-Pokémon environment phase. Opt-in in the ecosystem sim
(EcosystemModel(environments=True)); default off = bit-identical.
"""
from .biomes import BIOMES, Biome, biome_catalogue, get_biome
from .compartments import Compartment, EnvironmentSystem, default_environment
from .niches import all_niches, comfort_score, niche_for, physiology_factors

__all__ = [
    "BIOMES", "Biome", "biome_catalogue", "get_biome",
    "Compartment", "EnvironmentSystem", "default_environment",
    "all_niches", "comfort_score", "niche_for", "physiology_factors",
]
