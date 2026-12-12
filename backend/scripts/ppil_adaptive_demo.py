"""PPIL 1.1 adaptive & hereditary behaviour demo.

Lineage story, end to end:
1. A parent acquires an emergent trait through repeated experience
   (adaptation crystallization — core traits never rewritten).
2. Its offspring inherit the trait through heredity.
3. Social learning spreads it to an unrelated companion.
4. Repeated evidence promotes the governed candidate to accepted.
5. Population report + selection differential make it visible.

Run:  cd backend && python scripts/ppil_adaptive_demo.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.personality.engines.experience_learning import record_experience  # noqa: E402
from app.personality.engines.generator import generate_individuals  # noqa: E402
from app.personality.engines.heredity import inherit_personality  # noqa: E402
from app.personality.engines.population_traits import (  # noqa: E402
    emergent_trait_report, selection_differential)
from app.personality.engines.social_learning import learn_from_companion  # noqa: E402
from app.personality.models.trait_registry import TraitRegistry  # noqa: E402
from app.personality.models.traits import Encounter  # noqa: E402


def main() -> int:
    registry = TraitRegistry()
    parent, mate, companion = generate_individuals(
        "pikachu", seed=11, count=3, registry=registry)
    threat = Encounter(kind="unfamiliar_organism", target_id="stranger-1",
                       threat_level=0.8, novelty=0.6,
                       description="A large unfamiliar organism charges "
                                   "the berry patch.")

    print("== 1. Parent adapts through experience ==")
    print(f"parent {parent.individual_id}: emergent={parent.emergent_traits}")
    for i in range(5):
        learned = record_experience(parent, threat, "defensive_display",
                                    -0.9, registry=registry)
        parent = learned["individual"]
        print(f"  bad encounter {i + 1}: pressure="
              f"{parent.adaptation_pressure} emergent="
              f"{parent.emergent_traits} crystallized="
              f"{learned['adaptation']['crystallized']}")
    assert learned["traits_unchanged"], "core traits must never be rewritten"
    assert "defensively_reactive" in parent.emergent_traits
    d = registry.get("defensively_reactive")
    print(f"  registry: {d.name} status={d.status} "
          f"evidence={d.evidence_count} locus_link={d.locus_link}")

    print("\n== 2. Offspring inherit through lineage ==")
    mate.emergent_traits["defensively_reactive"] = 0.85
    children = [inherit_personality(parent, mate, seed=s, index=s,
                                    registry=registry, mutation_rate=0.0)
                for s in range(6)]
    for child in children:
        print(f"  {child.individual_id}: emergent={child.emergent_traits} "
              f"parents={child.parent_ids}")
    carriers = [c for c in children
                if "defensively_reactive" in c.emergent_traits]
    print(f"  {len(carriers)}/6 offspring express the acquired trait")
    assert carriers, "heredity should transmit the emergent trait"

    print("\n== 3. Social learning spreads it to a companion ==")
    print(f"companion before: emergent={companion.emergent_traits}")
    for i in range(3):
        result = learn_from_companion(companion, parent, strength=0.8,
                                      registry=registry)
        companion = result["individual"]
        print(f"  observation {i + 1}: factor={result['factor']} "
              f"emergent={companion.emergent_traits}")
    assert "defensively_reactive" in companion.emergent_traits

    print("\n== 4. Candidate promotion on repeated evidence ==")
    d = registry.get("defensively_reactive")
    print(f"  {d.name}: status={d.status} evidence={d.evidence_count} "
          f"reason={d.promotion_reason}")
    assert d.status == "accepted", "evidence should have promoted it"
    # Newly generated Pikachu now express the accepted trait.
    newborn = generate_individuals("pikachu", seed=99, count=1,
                                   registry=registry)[0]
    print(f"  newborn expresses accepted trait: {newborn.emergent_traits}")

    print("\n== 5. Population / selection visibility (report only) ==")
    group = [parent, mate, companion] + children
    report = emergent_trait_report(group)
    print(f"  report: {report['emergent_traits']}")
    fitness = [1.0 if "defensively_reactive" in ind.emergent_traits
               else 0.4 for ind in group]
    diff = selection_differential(group, fitness)
    print(f"  selection differential (carriers favoured): "
          f"{diff['emergent_traits']['defensively_reactive']}")

    print("\nPPIL 1.1 demo OK: acquired -> inherited -> socially spread "
          "-> promoted -> selection-visible. Core traits unchanged "
          "throughout; labels are model parameters, not canon.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
