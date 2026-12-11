"""Curated reproductive seed data for the 10 v1.0 benchmark species.

Reference values for the analytical model, NOT measured Pokémon
biology and NOT claims about real organisms. Every row carries its
sources and a classification; the platform keeps canonical game data
(PokéAPI: growth rate, gender ratio where exposed) distinct from
biological interpretation (maturation, lifespan, clutch, care).

Sources used as *references* for plausible life-history magnitudes:
- PokéAPI growth_rate (canonical_fictional_data): fast growers mature
  earlier in the model.
- AnAge (genomics.senescence.info): lifespan / maturation scaling
  across real analogues — used only to set relative magnitudes.
- BIRDBASE (11,589 bird species, 78 traits): clutch size, nesting
  and parental-care patterns for the flying benchmark (pidgeotto).
- EltonTraits / AVONET: foraging and morphology context for
  reproductive investment.

NestWatch (CC BY-NC) is NOT used anywhere in this module.
"""
from __future__ import annotations

from .models import SpeciesReproductionRow

# Tick scale: 1 tick ~= 1 hour of simulated life in the 2D model.
# Maturation in ticks is therefore a model parameter, not a claim that
# a Pikachu matures in 60 hours.
SPECIES_REPRODUCTION: dict[str, SpeciesReproductionRow] = {
    "pikachu": SpeciesReproductionRow(
        species="pikachu", reproductive_strategy="sexual", mating_system="promiscuity",
        maturation_ticks=60, lifespan_ticks=3000, offspring_per_breeding=2,
        incubation_ticks=20, parental_care="moderate", nest_type="burrow",
        egg_group=["field", "fairy"], sex_ratio_male=0.5,
        sources=["PokéAPI growth_rate medium-fast (canonical_fictional_data)",
                 "AnAge lifespan scaling (reference)",
                 "BIRDBASE clutch-size range for small mammals (reference)"]),
    "bulbasaur": SpeciesReproductionRow(
        species="bulbasaur", reproductive_strategy="sexual", mating_system="monogamy",
        maturation_ticks=80, lifespan_ticks=3600, offspring_per_breeding=3,
        incubation_ticks=25, parental_care="moderate", nest_type="vegetation_nest",
        egg_group=["monster", "grass"], sex_ratio_male=0.875,
        sources=["PokéAPI growth_rate medium-slow (canonical_fictional_data)",
                 "AnAge lifespan scaling (reference)"]),
    "charmander": SpeciesReproductionRow(
        species="charmander", reproductive_strategy="sexual", mating_system="polygyny",
        maturation_ticks=80, lifespan_ticks=3000, offspring_per_breeding=2,
        incubation_ticks=25, parental_care="low", nest_type="rock_crevice",
        egg_group=["monster", "dragon"], sex_ratio_male=0.875,
        sources=["PokéAPI growth_rate medium-slow (canonical_fictional_data)",
                 "AnAge lifespan scaling (reference)"]),
    "squirtle": SpeciesReproductionRow(
        species="squirtle", reproductive_strategy="sexual", mating_system="monogamy",
        maturation_ticks=80, lifespan_ticks=4200, offspring_per_breeding=2,
        incubation_ticks=25, parental_care="moderate", nest_type="pond_bank",
        egg_group=["monster", "water_1"], sex_ratio_male=0.875,
        sources=["PokéAPI growth_rate medium-slow (canonical_fictional_data)",
                 "AnAge lifespan scaling (reference)"]),
    "pidgeotto": SpeciesReproductionRow(
        species="pidgeotto", reproductive_strategy="sexual", mating_system="monogamy",
        maturation_ticks=70, lifespan_ticks=2400, offspring_per_breeding=3,
        incubation_ticks=20, parental_care="high", nest_type="tree_nest",
        egg_group=["flying"], sex_ratio_male=0.5,
        sources=["PokéAPI growth_rate medium-slow (canonical_fictional_data)",
                 "BIRDBASE clutch size / nesting / parental care (reference)",
                 "AVONET morphology (reference)"]),
    "caterpie": SpeciesReproductionRow(
        species="caterpie", reproductive_strategy="sexual", mating_system="promiscuity",
        maturation_ticks=30, lifespan_ticks=600, offspring_per_breeding=6,
        incubation_ticks=10, parental_care="none", nest_type="leaf_cluster",
        egg_group=["bug"], sex_ratio_male=0.5,
        sources=["PokéAPI growth_rate medium-fast (canonical_fictional_data)",
                 "AnAge lifespan scaling (reference)"]),
    "gyarados": SpeciesReproductionRow(
        species="gyarados", reproductive_strategy="sexual", mating_system="polygyny",
        maturation_ticks=150, lifespan_ticks=6000, offspring_per_breeding=4,
        incubation_ticks=30, parental_care="low", nest_type="river_bed",
        egg_group=["water_2", "dragon"], sex_ratio_male=0.5,
        sources=["PokéAPI growth_rate slow (canonical_fictional_data)",
                 "AnAge lifespan scaling (reference)"]),
    "machop": SpeciesReproductionRow(
        species="machop", reproductive_strategy="sexual", mating_system="polygyny",
        maturation_ticks=90, lifespan_ticks=3000, offspring_per_breeding=2,
        incubation_ticks=25, parental_care="low", nest_type="rock_crevice",
        egg_group=["human-like"], sex_ratio_male=0.75,
        sources=["PokéAPI growth_rate medium-slow (canonical_fictional_data)",
                 "AnAge lifespan scaling (reference)"]),
    "oddish": SpeciesReproductionRow(
        species="oddish", reproductive_strategy="sexual", mating_system="promiscuity",
        maturation_ticks=70, lifespan_ticks=3600, offspring_per_breeding=4,
        incubation_ticks=20, parental_care="none", nest_type="soil_bed",
        egg_group=["grass"], sex_ratio_male=0.5,
        sources=["PokéAPI growth_rate medium-slow (canonical_fictional_data)",
                 "EltonTraits foraging / reproductive investment (reference)"]),
    "abra": SpeciesReproductionRow(
        species="abra", reproductive_strategy="sexual", mating_system="monogamy",
        maturation_ticks=90, lifespan_ticks=3000, offspring_per_breeding=1,
        incubation_ticks=25, parental_care="moderate", nest_type="sheltered_den",
        egg_group=["human-like"], sex_ratio_male=0.75,
        sources=["PokéAPI growth_rate medium-slow (canonical_fictional_data)",
                 "AnAge lifespan scaling (reference)"]),
}


def get_species_row(species: str) -> SpeciesReproductionRow | None:
    return SPECIES_REPRODUCTION.get(species.lower())


def all_species_rows() -> list[dict]:
    return [row.model_dump() for row in SPECIES_REPRODUCTION.values()]
