"""PPIL 1.0 acceptance demo (Stephen's demonstration).

1. Generate five distinct Pikachu from a seed.
2. Present the identical unfamiliar-organism encounter to all five.
3. Show different behavioral responses driven by personality.
4. Record experiences; dispositions update, traits do not.
5. Re-generate with the same seed; initial personalities reproduce exactly.

Run:  cd backend && python scripts/ppil_demo.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.personality import generate_individuals, respond_to_encounter  # noqa: E402
from app.personality.engines.experience_learning import record_experience  # noqa: E402
from app.personality.models.traits import Encounter  # noqa: E402

SEED = 11


def main() -> int:
    encounter = Encounter(kind="unfamiliar_organism", target_id="stranger-1",
                          target_species="unknown", threat_level=0.2,
                          novelty=0.8,
                          description="An unfamiliar organism appears nearby.")
    individuals = generate_individuals("pikachu", seed=SEED, count=5)
    print(f"PPIL 1.0 demo — five Pikachu, seed {SEED}, identical encounter\n")
    responses = []
    for ind in individuals:
        result = respond_to_encounter(ind, encounter)
        responses.append(result["response"])
        t = ind.traits
        print(f"  Pikachu {ind.index}: soc {t['sociability']:.2f} "
              f"cur {t['curiosity']:.2f} cour {t['courage']:.2f} "
              f"agg {t['aggression']:.2f} play {t['playfulness']:.2f} "
              f"indep {t['independence']:.2f} -> {result['response']}")
        learned = record_experience(result["individual"], encounter,
                                    result["response"], outcome_valence=0.8)
        before = learned["disposition_before"]["approach_tendency"]
        after = learned["disposition_after"]["approach_tendency"]
        print(f"      after a positive experience: approach_tendency "
              f"{before:.3f} -> {after:.3f}; traits unchanged: "
              f"{learned['traits_unchanged']}")
    print(f"\nDistinct responses: {len(set(responses))} of 5 — {responses}")

    regenerated = generate_individuals("pikachu", seed=SEED, count=5)
    reproduced = all(a.traits == b.traits and a.disposition == b.disposition
                     for a, b in zip(individuals, regenerated))
    print(f"Same-seed regeneration reproduces initial personalities: {reproduced}")
    return 0 if reproduced and len(set(responses)) >= 4 else 1


if __name__ == "__main__":
    raise SystemExit(main())
