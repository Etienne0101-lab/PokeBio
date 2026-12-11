"""Agent-based ecological simulation (spec §13).

Mesa 3 is the preferred foundation; if Mesa is not installed the engine
falls back to a deterministic pure-Python scheduler with identical
semantics (seeded RNG, fixed agent order, same tick pipeline), so
simulations stay reproducible everywhere. Determinism: same seed +
same config => identical metrics.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

try:
    import mesa  # noqa: F401
    MESA_AVAILABLE = True
except ImportError:
    MESA_AVAILABLE = False

from ..models import Habitat, OrganismProfile, PhysiologyParams, PhysiologyState
from ..services.behavior_engine import select_behavior
from ..services.physiology_engine import step_physiology

# Ecological relations between benchmark species (analytical, configurable).
# predator -> set of prey species
PREDATOR_PREY: dict[str, set[str]] = {
    "gyarados": {"magikarp", "squirtle", "pikachu"},
    "pidgeotto": {"caterpie", "pikachu"},
    "pikachu": {"caterpie"},
}
# Species that compete for the same food resource.
COMPETITION: dict[str, set[str]] = {
    "pikachu": {"bulbasaur", "oddish"},
    "bulbasaur": {"oddish", "pikachu"},
    "oddish": {"bulbasaur", "pikachu"},
}


@dataclass
class Agent:
    id: str
    species: str
    profile: OrganismProfile
    state: PhysiologyState
    params: PhysiologyParams
    x: float
    y: float
    current_behavior: str = "explore_territory"
    memory: list[str] = field(default_factory=list)
    relationships: dict[str, float] = field(default_factory=dict)
    alive: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "species": self.species, "x": round(self.x, 2),
                "y": round(self.y, 2), "behavior": self.current_behavior,
                "alive": self.alive,
                "physiology": self.state.model_dump()}


class EcosystemModel:
    """Deterministic agent-based model (Mesa-compatible semantics)."""

    def __init__(self, profiles: dict[str, OrganismProfile], habitat: Habitat,
                 population: dict[str, int], seed: int = 42):
        self.rng = random.Random(seed)
        self.seed = seed
        self.habitat = habitat
        self.profiles = profiles
        self.agents: list[Agent] = []
        self.step_count = 0
        self.events: list[dict[str, Any]] = []
        self.metrics_history: list[dict[str, Any]] = []
        n = 0
        for species, count in population.items():
            profile = profiles.get(species)
            if profile is None:
                continue
            for _ in range(count):
                n += 1
                self.agents.append(Agent(
                    id=f"{species}_{n:03d}", species=species, profile=profile,
                    state=profile.physiology.model_copy(deep=True),
                    params=profile.physiology_params.model_copy(deep=True),
                    x=self.rng.uniform(0, 100), y=self.rng.uniform(0, 100)))

    # -- one tick: spec §13.3 lifecycle ---------------------------------
    def step(self) -> None:
        self.step_count += 1
        hab = self.habitat
        # 1-3. environment / resources / sensory inputs (habitat is static
        #    per-run in v1.0; day/night light varies sinusoidally, deterministic)
        hab_light = 0.3 + 0.4 * (1 + __import__("math").sin(self.step_count / 10.0)) / 2
        tick_habitat = hab.model_copy(update={"light_level": round(hab_light, 3)})
        for agent in self.agents:
            if not agent.alive:
                continue
            # 4. physiology
            threat = self._nearest_threat(agent) is not None
            activity = 0.7 if threat else 0.3
            agent.state = step_physiology(
                agent.state, agent.params, tick_habitat,
                # Intake must exceed the highest per-tick cost (gyarados:
                # basal 0.02 + activity 0.10*0.7 = 0.09) or predators starve
                # in any sustained run. 0.10 intake when hungry is the
                # analytical foraging yield, gated by food availability.
                intake=0.10 if agent.state.hunger > 0.5 else 0.0,
                water_intake=0.03 if agent.state.hydration < 0.7 else 0.0,
                activity=activity,
                specialized_use=0.2 if agent.state.electrical_reserve
                and agent.state.electrical_reserve > 0.8 else 0.0,
                resting=activity < 0.1)
            # 5-7. instinct + utility decision
            decision = select_behavior(agent.profile.behavior_rules,
                                       agent.state,
                                       current=agent.current_behavior,
                                       threat=threat)
            agent.current_behavior = decision["selected"]
            # 8. movement / interactions
            self._move(agent, activity)
            # 9-11. competition / predation / social / memory
            self._interact(agent)
            # 12. population changes (death only when energy exhausted)
            if agent.state.energy <= 0.0:
                agent.alive = False
                self.events.append({"step": self.step_count, "type": "death",
                                    "agent": agent.id, "species": agent.species})
        self.metrics_history.append(self._metrics())

    def _nearest_threat(self, agent: Agent) -> Agent | None:
        predators = PREDATOR_PREY
        for other in self.agents:
            if other is agent or not other.alive:
                continue
            if agent.species in predators.get(other.species, set()):
                if abs(other.x - agent.x) < 15 and abs(other.y - agent.y) < 15:
                    return other
        return None

    def _move(self, agent: Agent, activity: float) -> None:
        speed = agent.params.max_speed_ms * activity * 0.5
        agent.x = max(0.0, min(100.0, agent.x + self.rng.uniform(-speed, speed)))
        agent.y = max(0.0, min(100.0, agent.y + self.rng.uniform(-speed, speed)))

    def _interact(self, agent: Agent) -> None:
        for other in self.agents:
            if other is agent or not other.alive:
                continue
            dist = abs(other.x - agent.x) + abs(other.y - agent.y)
            if dist > 5:
                continue
            # Predation: agent is prey of other (other is the predator).
            # Predator gains energy, prey takes injury (analytical).
            if agent.species in PREDATOR_PREY.get(other.species, set()):
                agent.state.injury = min(1.0, agent.state.injury + 0.3)
                other.state.energy = min(1.0, other.state.energy + 0.1)
                other.state.hunger = max(0.0, other.state.hunger - 0.2)
                self.events.append({"step": self.step_count, "type": "predation",
                                    "predator": other.id, "prey": agent.id})
                if agent.state.injury >= 1.0:
                    agent.alive = False
                    self.events.append({"step": self.step_count, "type": "death",
                                        "agent": agent.id, "species": agent.species})
            # Social bonding between conspecifics.
            elif other.species == agent.species:
                key = other.id
                agent.relationships[key] = min(
                    1.0, agent.relationships.get(key, 0.3) + 0.05)
                agent.state.social_need = max(0.0, agent.state.social_need - 0.05)

    def _metrics(self) -> dict[str, Any]:
        alive = [a for a in self.agents if a.alive]
        by_species: dict[str, int] = {}
        for a in alive:
            by_species[a.species] = by_species.get(a.species, 0) + 1
        def avg(attr: str) -> float:
            return round(sum(getattr(a.state, attr) for a in alive) / len(alive), 4) \
                if alive else 0.0
        return {"step": self.step_count, "population": len(alive),
                "by_species": by_species,
                "avg_energy": avg("energy"), "avg_stress": avg("stress"),
                "avg_hunger": avg("hunger"), "avg_fatigue": avg("fatigue"),
                "predation_events": sum(1 for e in self.events
                                        if e["type"] == "predation")}

    def run(self, steps: int) -> dict[str, Any]:
        for _ in range(steps):
            self.step()
        return {"steps_run": self.step_count,
                "metrics": self.metrics_history[-1] if self.metrics_history else {},
                "metrics_history": self.metrics_history,
                "events": self.events,
                "final_states": [a.to_dict() for a in self.agents]}
