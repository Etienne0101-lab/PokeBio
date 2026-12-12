#!/usr/bin/env python3
"""PPIL 1.3 demo: 48h day/night cycle, tick learning, inheritance.

Mixed chronotypes (pikachu diurnal, zubat nocturnal, clefairy
nocturnal, eevee crepuscular, abra cathemeral) run two accelerated
24 h cycles with personalities + tick learning + day/night on.
Prints the activity/sleep timeline and learning/inheritance events.
Also verifies the OFF parity gate (11/8/106) is untouched.

Run: cd backend && python scripts/ppil_daynight_demo.py
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.routers.habitats import _HABITATS
from app.services.organism_store import STORE
from app.simulation.daynight import chronotype_for
from app.simulation.ecosystem import EcosystemModel
from app.worldforge.living_forest import LIVING_FOREST_POPULATION


def parity_check() -> None:
    population = {s: c["count"]
                  for s, c in LIVING_FOREST_POPULATION.items()}
    profiles = {s: STORE.get(s) for s in population}
    model = EcosystemModel(profiles, _HABITATS["temperate_forest"],
                           population, seed=42, autopoiesis=True,
                           evolution=True)
    stats = model.run(200)["evolution"]["stats"]
    assert (stats["pairings"], stats["hatchings"],
            stats["care_feedings"]) == (11, 8, 106), stats
    print("parity OFF bit-identical: 11 / 8 / 106 ✓")


def main() -> int:
    parity_check()
    population = {"pikachu": 6, "zubat": 6, "clefairy": 4,
                  "eevee": 4, "abra": 4}
    profiles = {s: STORE.get(s) for s in population}
    for species in population:
        info = chronotype_for(species)
        print(f"  {species:10s} {info.chronotype:12s} "
              f"({info.provenance}, conf {info.confidence:.2f})")
    # 48h: cycle 240 ticks (10/hour), start 08:00, run 480 ticks.
    model = EcosystemModel(
        profiles, _HABITATS["temperate_forest"], population, seed=42,
        autopoiesis=True, evolution=True, personalities=True,
        day_night={"cycle_ticks": 240, "start_hour": 8.0})
    print("\nhour  phase  light  asleep  active  behaviours")
    for block in range(16):  # every 3 sim-hours
        model.run(30)
        phase = model.cycle.phase_at(model.step_count)
        states = Counter(a.sleep_state.state for a in model.agents
                         if a.alive and a.sleep_state)
        behaviors = Counter(a.current_behavior for a in model.agents
                            if a.alive)
        print(f"{phase['hour']:5.1f}  {phase['phase']:5s}  "
              f"{phase['light_level']:.2f}   "
              f"{states.get('asleep', 0):6d}  {states.get('active', 0):6d}"
              f"  {dict(behaviors.most_common(3))}")
    stats = model.personality_stats
    print("\npersonality learning stats:", stats)
    offspring = [a for a in model.agents if a.parents]
    inherited = [a for a in offspring if a.personality is not None
                 and a.personality.parent_ids == list(a.parents)]
    print(f"offspring: {len(offspring)}, "
          f"inherited personality from sim parents: {len(inherited)}")
    for child in inherited[:3]:
        print(f"  {child.id} parents={list(child.parents)} "
              f"emergent={child.personality.emergent_traits}")
    learned = [a for a in model.agents if a.personality is not None
               and a.personality.experience_count > 0]
    print(f"agents with significant learned experiences: {len(learned)}")
    assert stats["tick_learning_events"] > 0
    assert stats["social_learning_events"] > 0
    print("\ndemo OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
