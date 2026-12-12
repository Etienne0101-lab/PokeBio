#!/usr/bin/env python3
"""PPIL 1.2 ecosystem demo: Living Forest with personalities OFF vs ON.

OFF must reproduce the parity gate exactly (11 pairings / 8 hatchings
/ 106 care feedings, 200 steps seed 42). ON attaches seeded
personalities to every agent and routes behaviour choice through the
PPIL utility modifier; the behaviour distribution and evolution stats
diverge honestly — personalities tilt choices, physiology/instinct
still constrain.

Run: cd backend && python scripts/ppil_ecosystem_demo.py
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.routers.habitats import _HABITATS
from app.services.organism_store import STORE
from app.simulation.ecosystem import EcosystemModel
from app.worldforge.living_forest import LIVING_FOREST_POPULATION


def run(personalities: bool, steps: int = 200) -> dict:
    population = {s: c["count"]
                  for s, c in LIVING_FOREST_POPULATION.items()}
    profiles = {s: STORE.get(s) for s in population}
    model = EcosystemModel(
        profiles, _HABITATS["temperate_forest"], population, seed=42,
        autopoiesis=True, evolution=True, personalities=personalities)
    result = model.run(steps)
    return {
        "stats": result["evolution"]["stats"],
        "behaviors": Counter(a.current_behavior for a in model.agents),
        "agents": len(model.agents),
        "with_personality": sum(
            1 for a in model.agents if a.personality is not None),
    }


def main() -> int:
    off = run(personalities=False)
    print("personalities OFF (parity gate):", off["stats"])
    assert (off["stats"]["pairings"], off["stats"]["hatchings"],
            off["stats"]["care_feedings"]) == (11, 8, 106), off["stats"]
    print("  parity bit-identical: 11 / 8 / 106 ✓")
    print("  final behaviours:", dict(off["behaviors"]))

    on = run(personalities=True)
    print("\npersonalities ON:", on["stats"])
    print(f"  agents carrying personalities: "
          f"{on['with_personality']}/{on['agents']}")
    print("  final behaviours:", dict(on["behaviors"]))
    diverged = (on["behaviors"] != off["behaviors"]
                or on["stats"] != off["stats"])
    print(f"  behaviour diverged vs OFF: {diverged}")
    assert diverged
    print("\nPPIL ecosystem wiring demo OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
