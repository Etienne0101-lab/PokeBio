"""OSIA demo: Pikachu / Bulbasaur / Pidgeotto social experiment.

Deterministic, two phases:
1. Autonomous sim (60 ticks, OSIA + environments + day/night):
   emotions, proximity affiliation and relationships emerge.
2. Controlled observation phase: an experienced Pikachu forager
   demonstrates seek_food; clustered observers acquire it through
   observation/imitation — proficiency is earned, never copied.

Run: python scripts/osia_demo.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.routers.habitats import _HABITATS
from app.services.organism_store import STORE
from app.simulation.ecosystem import EcosystemModel
from app.social_intelligence.models import SkillRecord


def main() -> int:
    population = {"pikachu": 3, "bulbasaur": 3, "pidgeotto": 2}
    profiles = {s: STORE.get(s) for s in population}
    model = EcosystemModel(profiles, _HABITATS["temperate_forest"],
                           population, seed=11, osia=True,
                           environments=True, day_night=True)
    # Pikachu/Bulbasaur clustered; Pidgeotto (predator) apart so the
    # social experiment is not a predation event.
    for i, agent in enumerate(model.agents):
        if agent.species == "pidgeotto":
            agent.x, agent.y = 85.0 + i * 3.0, 85.0
        else:
            agent.x = 48.0 + (i % 3) * 2.0
            agent.y = 48.0 + (i // 3) * 2.0
    demonstrator = model.agents[0]
    demonstrator.social.experience_skills["seek_food"] = SkillRecord(
        behavior="seek_food", proficiency=0.9, storage="experience",
        mechanism="practice", demonstrator_id=demonstrator.id)

    out = model.run(60)
    engine = model.social_engine
    print(f"Phase 1 autonomous sim: tick {model.step_count}, "
          f"population {out['metrics']['population']}, "
          f"stats {engine.stats}")

    print("Phase 2 controlled observation: demonstrator forages, "
          "observers watch")
    demonstrator.current_behavior = "seek_food"
    observers = [a for a in model.agents
                 if a is not demonstrator and a.alive
                 and a.species != "pidgeotto"]
    for tick in range(61, 181):
        for observer in observers:
            engine.post_interaction(observer, model.agents, tick)
    engine.consolidate(model.agents, 200)

    for agent in model.agents:
        if not agent.alive:
            continue
        emo = agent.social.emotion
        skills = {k: round(v.proficiency, 2)
                  for k, v in agent.social.social_skills.items()}
        print(f"  {agent.id:16s} {agent.current_behavior:24s} "
              f"dominant={emo.dominant():14s} valence={emo.valence:+.2f} "
              f"group={agent.social.group_id or '-':22s} skills={skills}")
    print("relationships (directional, top affinity):")
    rels = sorted(engine.relationships.values(),
                  key=lambda r: -r.affinity())[:6]
    for rel in rels:
        print(f"  {rel.source_id} -> {rel.target_id}: "
              f"affinity={rel.affinity():.2f} trust={rel.trust:.2f} "
              f"affection={rel.affection:.2f} types={rel.types()}")
    print(f"groups: {list(engine.groups.values())}")
    print(f"traditions: {list(engine.traditions.values())}")
    print(f"stats: {engine.stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
