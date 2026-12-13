"""Virtual-environment demo: mixed species roaming to their niches.

Places warm/dry, aquatic, shade/humid, forest and cold species in a
shared compartment world (environments + day/night on) and reports
comfort improvement, migrations, final occupancy by biome, and
population stability. Deterministic (seed 42).

Run: cd backend && python scripts/environment_demo.py
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.routers.habitats import _HABITATS
from app.services.organism_store import STORE
from app.simulation.ecosystem import EcosystemModel

POPULATION = {"charmander": 4, "squirtle": 4, "oddish": 4, "pikachu": 4,
              "magikarp": 4, "articuno": 2, "sandshrew": 3, "zubat": 3}


def main() -> None:
    profiles = {s: STORE.get(s) for s in POPULATION}
    missing = [s for s, p in profiles.items() if p is None]
    assert not missing, f"no profiles for {missing}"
    model = EcosystemModel(
        profiles, _HABITATS["temperate_forest"], POPULATION, seed=42,
        personalities=True, day_night=True, cycle_ticks=96,
        start_hour=8.0, environments=True)
    initial = model.env_system.summary(model.agents)
    result = model.run(480)  # 5 sim-days at 96 ticks/day
    final = result["environment"]
    alive = [a for a in model.agents if a.alive]
    by_biome = Counter(
        model.env_system.compartment_at(a.x, a.y).biome_id for a in alive)
    print(f"population: {sum(POPULATION.values())} -> {len(alive)} alive")
    print(f"mean comfort: {initial['mean_comfort']} -> "
          f"{final['mean_comfort']}")
    print(f"migrations: {final['stats']['migrations']} "
          f"(roam decisions {final['stats']['roam_decisions']})")
    print(f"occupied compartments: {len(final['occupancy'])}/20")
    for species in POPULATION:
        members = [a for a in alive if a.species == species]
        if not members:
            print(f"  {species}: none alive")
            continue
        biomes = Counter(model.env_system.compartment_at(a.x, a.y).biome_id
                         for a in members)
        comfort = sum(a.env_comfort or 0 for a in members) / len(members)
        print(f"  {species}: {dict(biomes)} mean comfort {comfort:.2f}")
    print(f"occupancy by biome: {dict(by_biome)}")
    assert len(alive) >= sum(POPULATION.values()) - 2, "population unstable"
    assert final["mean_comfort"] >= initial["mean_comfort"], \
        "comfort did not improve"
    print("demo OK: stable population, comfort improved, roaming active")


if __name__ == "__main__":
    main()
