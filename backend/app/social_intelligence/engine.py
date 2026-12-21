"""OSIA orchestration engine (OSIA-0..4).

One deterministic engine extending the existing simulation tick —
never a second loop. Pipeline per tick (blueprint §13):

  environment -> physiology -> EMOTION -> MEMORY RECALL ->
  SOCIAL CONTEXT -> RELATIONSHIPS -> communication (placeholder,
  OSIA-5) -> behaviour selection -> interaction -> SOCIAL LEARNING
  -> consolidation (groups / traditions / development)

Integration contract:
- Opt-in only (EcosystemModel(osia=True)); when off, nothing here
  runs and runs are bit-identical.
- PPIL personality is the temperament/disposition substrate; OSIA
  emotion is mood. Temperament and core traits are never rewritten;
  disposition drifts slowly and explainably; learned/social skills
  are stored separately from the genome (cultural != genetic).
- Own seeded RNG: enabling OSIA never perturbs the sim's draws.
- Bounded utility modulation only; instincts are never scaled.
"""
from __future__ import annotations

import random
from typing import Any

from .models import (
    LEARNABLE_BEHAVIORS, EmotionalMemory, EmotionalProfile,
    RelationshipVector, SkillRecord, SocialEvent, SocialState, clamp,
)

_MAX_EVENTS = 500
# Compute/state bounds (2026-12-13 budget audit): persisted social
# state and network export stay bounded as population grows.
_MAX_PERSISTED_RELATIONSHIPS = 6000
_MAX_NETWORK_EDGES = 1000
_PERSISTED_REL_HISTORY = 5
_SOCIAL_RADIUS = 12.0
_OBSERVE_RADIUS = 15.0
_TEACH_COST = 0.005          # energy cost to the teacher per lesson
_TRADITION_MIN_ADOPTERS = 3
_TRADITION_MIN_FRACTION = 0.25

_POSITIVE_BEHAVIORS = {"social", "play", "groom", "communicate"}
_COMPETITIVE_BEHAVIORS = {"seek_food", "forage"}


def _traits(agent: Any) -> dict[str, float]:
    p = getattr(agent, "personality", None)
    return dict(p.traits) if p is not None else {}


class SocialIntelligenceEngine:
    """Emotions + relationships + social learning for one model."""

    def __init__(self, seed: int = 42) -> None:
        self.seed = seed
        self.rng = random.Random((seed ^ 0x051A) & 0xFFFFFFFF)
        self.states: dict[str, SocialState] = {}
        # Directional relationships keyed (source, target).
        self.relationships: dict[tuple[str, str], RelationshipVector] = {}
        self.groups: dict[str, dict[str, Any]] = {}
        # Cultural traditions: behavior -> record (separate storage
        # from genetics/experience; provenance of origin + adopters).
        self.traditions: dict[str, dict[str, Any]] = {}
        self.events: list[SocialEvent] = []
        self._event_counter = 0
        # Spatial index (budget audit): rebuilt once per tick by
        # begin_tick; neighbour queries scan 3x3 cells instead of
        # the whole population (O(n^2) -> ~O(n) at fixed density).
        self._grid: dict[tuple[int, int], list[tuple[int, Any]]] | None = None
        self._grid_tick: int | None = None
        # Exact per-tick nearby cache (step-cost pass): pre_decision
        # and utility_factor query the same radius for the same
        # agent before it moves; utility_factor runs per rule.
        self._nearby_cache: dict[tuple[str, float], list[Any]] = {}
        self.stats = {
            "social_events": 0, "positive_interactions": 0,
            "negative_interactions": 0, "observations": 0,
            "imitations": 0, "facilitations": 0, "teachings": 0,
            "skills_acquired_socially": 0, "traditions_formed": 0,
            "groups_formed": 0, "recognitions": 0,
        }

    # -- attachment ----------------------------------------------------
    def attach(self, agent: Any) -> SocialState:
        """Create (or return) the organism's social state, shaped by
        its PPIL personality: temperament -> emotional baseline,
        reactivity/recovery carried over, never rewritten."""
        existing = self.states.get(agent.id)
        if existing is not None:
            agent.social = existing
            # Kinship may be assigned after first attach (hatching).
            for parent_id in getattr(agent, "parents", ()) or ():
                self._kinship(agent.id, str(parent_id), "offspring")
                self._kinship(str(parent_id), agent.id, "parent")
            return existing
        traits = _traits(agent)
        p = getattr(agent, "personality", None)
        emotion = EmotionalProfile(
            reactivity=float(getattr(p, "reactivity", 0.5) or 0.5),
            recovery_rate=float(getattr(p, "recovery", 0.5) or 0.5),
            stability=clamp(0.3 + 0.4 * traits.get("persistence", 0.5)
                            + 0.3 * traits.get("adaptability", 0.5)))
        emotion.baseline = {
            "contentment": clamp(0.2 + 0.3 * traits.get("persistence", 0.5)),
            "curiosity": clamp(0.15 + 0.45 * traits.get("curiosity", 0.5)),
            "confidence": clamp(0.15 + 0.5 * traits.get("courage", 0.5)),
            "affection": clamp(0.1 + 0.3 * traits.get("empathy", 0.5)),
            "defensiveness": clamp(0.1 + 0.4 * traits.get("aggression", 0.5)),
            "anxiety": clamp(0.25 - 0.2 * traits.get("courage", 0.5)),
        }
        for name, base in emotion.baseline.items():
            emotion.dimensions[name] = base
        emotion.recompute_vad()
        state = SocialState(organism_id=agent.id, species=agent.species,
                            emotion=emotion)
        self.states[agent.id] = state
        agent.social = state
        # Kinship seeds: parent/offspring + sibling recognition.
        for parent_id in getattr(agent, "parents", ()) or ():
            self._kinship(agent.id, str(parent_id), "offspring")
            self._kinship(str(parent_id), agent.id, "parent")
        return state

    def attach_all(self, agents: list[Any]) -> None:
        for agent in agents:
            if agent.alive:
                self.attach(agent)
        # Siblings share a parent.
        by_parent: dict[str, list[str]] = {}
        for agent in agents:
            for parent_id in getattr(agent, "parents", ()) or ():
                by_parent.setdefault(str(parent_id), []).append(agent.id)
        for siblings in by_parent.values():
            for a in siblings:
                for b in siblings:
                    if a != b:
                        self._kinship(a, b, "sibling")

    def _kinship(self, source: str, target: str, kind: str) -> None:
        rel = self.relationship(source, target)
        if not rel.kinship:
            rel.kinship = kind
        rel.familiarity = max(rel.familiarity, 0.4)
        rel.affection = max(rel.affection, 0.3)
        rel.trust = max(rel.trust, 0.6)

    def relationship(self, source: str, target: str) -> RelationshipVector:
        key = (source, target)
        rel = self.relationships.get(key)
        if rel is None:
            rel = RelationshipVector(source_id=source, target_id=target)
            self.relationships[key] = rel
        return rel

    def peek_relationship(self, source: str,
                          target: str) -> RelationshipVector | None:
        return self.relationships.get((source, target))

    # -- events ---------------------------------------------------------
    def record_event(self, type_: str, participants: list[str], tick: int,
                     result: str = "", valence: float = 0.0,
                     intensity: float = 0.0,
                     context: dict[str, Any] | None = None) -> SocialEvent:
        self._event_counter += 1
        event = SocialEvent(
            id=f"soc_{tick}_{self._event_counter}", type=type_,
            participants=list(participants), tick=tick, result=result,
            context=dict(context or {}), seed=self.seed,
            valence=clamp(valence, -1.0, 1.0), intensity=clamp(intensity))
        self.events.append(event)
        if len(self.events) > _MAX_EVENTS:
            self.events = self.events[-_MAX_EVENTS:]
        self.stats["social_events"] += 1
        return event

    # -- OSIA-1/2: emotion + development, pre-decision ------------------
    def pre_decision(self, agent: Any, agents: list[Any], tick: int,
                     *, threat: bool = False,
                     env_comfort: float | None = None,
                     asleep: bool = False) -> None:
        """Emotional update from causes: physiology, environment,
        memory recall and social context. Then mood syncs back to
        the PPIL personality (mood only — temperament untouched)."""
        state = self.attach(agent)
        emo = state.emotion
        traits = _traits(agent)
        phys = agent.state
        emo.decay()
        for memory in state.memories:
            memory.decay()
        state.memories = [m for m in state.memories if m.strength > 0.02]

        # Physiology causes.
        if phys.hunger > 0.7:
            emo.shift("frustration", 0.05)
            emo.shift("contentment", -0.04)
        if phys.hydration < 0.35:
            emo.shift("anxiety", 0.04)
        if phys.injury > 0.3:
            emo.shift("fear", 0.06)
            emo.shift("defensiveness", 0.05)
        if phys.energy > 0.75 and phys.stress < 0.3:
            emo.shift("excitement", 0.02 * traits.get("playfulness", 0.5))
            emo.shift("contentment", 0.03)
        if phys.stress > 0.65:
            emo.shift("anxiety", 0.05)
            emo.shift("happiness", -0.04)
        if phys.social_need > 0.65:
            emo.shift("loneliness",
                      0.05 * (0.4 + traits.get("sociability", 0.5)))
        # Environment cause.
        if env_comfort is not None:
            if env_comfort >= 0.7:
                emo.shift("contentment", 0.03)
                emo.shift("anxiety", -0.02)
            elif env_comfort < 0.35:
                emo.shift("anxiety", 0.04)
                emo.shift("frustration", 0.03)
        # Threat cause.
        if threat:
            emo.shift("fear", 0.12 * (1.2 - traits.get("courage", 0.5)))
            emo.shift("defensiveness", 0.08)
            emo.shift("confidence", -0.04)
        # Social context + memory recall: who is near, and what do I
        # remember about them? Recognition is individual, not species.
        nearby = self._nearby(agent, agents, _SOCIAL_RADIUS, limit=16)
        if nearby and not asleep:
            state.isolation_ticks = 0
            state.last_social_tick = tick
            best_remembered = 0.0
            worst_remembered = 0.0
            hostile_near = False
            feared_near = False
            for other in nearby:
                rel = self.peek_relationship(agent.id, other.id)
                if rel is not None and rel.familiarity >= 0.15:
                    remembered = state.recall_about(other.id)
                    best_remembered = max(best_remembered, remembered)
                    worst_remembered = min(worst_remembered, remembered)
                if rel is not None and rel.hostility >= 0.45:
                    hostile_near = True
                if rel is not None and rel.fear >= 0.45:
                    feared_near = True
            if best_remembered > 0.15:
                emo.shift("affection", 0.012)
                emo.shift("trust", 0.008)
                emo.shift("happiness", 0.01)
            if worst_remembered < -0.15:
                emo.shift("suspicion", 0.015)
                emo.shift("anxiety", 0.012)
                emo.shift("defensiveness", 0.012)
            if hostile_near:
                emo.shift("anger", 0.012)
                emo.shift("defensiveness", 0.015)
            if feared_near:
                emo.shift("fear", 0.02)
        elif not asleep:
            state.isolation_ticks += 1
            if state.isolation_ticks > 30:
                emo.shift("loneliness",
                          0.02 * (0.3 + traits.get("sociability", 0.5)))
        emo.recompute_vad()
        self._sync_mood(agent, state)

    def _sync_mood(self, agent: Any, state: SocialState) -> None:
        p = getattr(agent, "personality", None)
        if p is None:
            return
        for name in ("happiness", "fear", "excitement", "frustration",
                     "curiosity", "trust", "affection", "anxiety",
                     "anger", "sadness", "contentment", "surprise"):
            if name in p.mood.intensities:
                p.mood.intensities[name] = clamp(
                    state.emotion.dimensions.get(name, 0.0))

    def utility_factor(self, agent: Any, behavior: str,
                       agents: list[Any]) -> float:
        """Bounded emotion/relationship/facilitation tilt (0.8..1.25).
        Caller must never apply this to instinct behaviours."""
        state = self.states.get(agent.id)
        if state is None:
            return 1.0
        emo = state.emotion
        factor = 1.0
        if behavior in ("social", "communicate", "groom"):
            factor *= 0.9 + 0.25 * emo.get("affection") \
                + 0.2 * emo.get("loneliness") - 0.2 * emo.get("suspicion")
            nearby = self._nearby(agent, agents, _SOCIAL_RADIUS, limit=16)
            best = 0.0
            worst = 0.0
            for other in nearby:
                rel = self.peek_relationship(agent.id, other.id)
                if rel is not None:
                    best = max(best, rel.affinity())
                    worst = max(worst, rel.hostility, rel.fear)
            factor *= 0.9 + 0.3 * best - 0.25 * worst
        elif behavior == "play":
            factor *= 0.85 + 0.35 * emo.get("happiness") \
                + 0.2 * emo.get("excitement") - 0.25 * emo.get("fear")
        elif behavior in ("explore_territory", "investigate_environment"):
            factor *= 0.9 + 0.3 * emo.get("curiosity") \
                + 0.15 * emo.get("confidence") - 0.2 * emo.get("anxiety")
        elif behavior == "recover_energy":
            factor *= 0.95 + 0.2 * emo.get("sadness") \
                + 0.1 * (1.0 - emo.get("excitement"))
        # Social facilitation: doing what nearby others are doing.
        factor *= 1.0 + 0.15 * state.facilitation.get(behavior, 0.0)
        # Socially/experientially learned skill makes the behaviour
        # more likely to be chosen (competence, not compulsion).
        skill = state.skill(behavior)
        if skill is not None:
            factor *= 1.0 + 0.2 * skill.proficiency
        return clamp(factor, 0.8, 1.25)

    # -- OSIA-3/4: interactions + social learning, post-decision --------
    _CELL = 15.0  # >= max query radius (_OBSERVE_RADIUS)

    def begin_tick(self, tick: int, agents: list[Any]) -> None:
        """Snapshot a spatial grid for this tick's neighbour queries.
        Positions move during the tick; queries use tick-start
        positions (deterministic; social radius is approximate by
        design). Without begin_tick, _nearby falls back to the exact
        scan (unit tests / direct engine use)."""
        grid: dict[tuple[int, int], list[tuple[int, Any]]] = {}
        for idx, o in enumerate(agents):
            if o.alive:
                key = (int(o.x // 5.0), int(o.y // 5.0))
                grid.setdefault(key, []).append((idx, o))
        self._grid = grid
        self._grid_tick = tick
        self._nearby_cache = {}

    def _nearby(self, agent: Any, agents: list[Any],
                radius: float, limit: int | None = None) -> list[Any]:
        """Neighbours within radius, optionally bounded to the
        nearest ``limit`` (bounded social attention, 2026-12-21:
        at 7,031 organisms in a 100x100 world an unbounded radius
        query returned ~286 partners/agent/tick and one step took
        222s locally, timing out automation at 900s and freezing
        the world. Organisms attend to their nearest neighbours;
        that is both the biological and the computational bound).
        Deterministic: sorted by (distance, agent order)."""
        if len(agents) <= 300:
            limit = None  # legacy exact semantics at small scale
        cache_key = (agent.id, radius, limit)
        if self._grid is not None:
            cached = self._nearby_cache.get(cache_key)
            if cached is not None:
                return cached
        result = self._nearby_uncached(agent, agents, radius, limit)
        if self._grid is not None:
            self._nearby_cache[cache_key] = result
        return result

    def _nearby_uncached(self, agent: Any, agents: list[Any],
                         radius: float,
                         limit: int | None = None) -> list[Any]:
        if self._grid is None:
            found = [(abs(o.x - agent.x) + abs(o.y - agent.y), idx, o)
                     for idx, o in enumerate(agents)
                     if o is not agent and o.alive
                     and abs(o.x - agent.x) + abs(o.y - agent.y) <= radius]
            found.sort(key=lambda t: (t[0], t[1]))
            if limit is not None:
                found = found[:limit]
            return [o for _d, _i, o in found]
        # Fine grid (cell 5) with expanding ring search: stop once
        # the ring's minimum possible distance exceeds the current
        # limit-th nearest distance (or the radius).
        cell = 5.0
        cx, cy = int(agent.x // cell), int(agent.y // cell)
        found: list[tuple[float, int, Any]] = []
        max_ring = int(radius // cell) + 1
        for ring in range(max_ring + 1):
            for dx in range(-ring, ring + 1):
                for dy in range(-ring, ring + 1):
                    if max(abs(dx), abs(dy)) != ring:
                        continue
                    for idx, o in self._grid.get((cx + dx, cy + dy), ()):
                        if o is agent or not o.alive:
                            continue
                        dist = abs(o.x - agent.x) + abs(o.y - agent.y)
                        if dist <= radius:
                            found.append((dist, idx, o))
            if limit is not None and len(found) >= limit:
                kth = sorted(t[0] for t in found)[limit - 1]
                # Next ring cells are at least ring*cell away in
                # Manhattan terms from the agent's cell interior;
                # conservative bound: (ring)*cell - cell.
                if kth <= max(0.0, ring * cell - cell):
                    break
        if limit is not None and len(found) > limit:
            import heapq
            found = heapq.nsmallest(limit, found,
                                    key=lambda t: (t[0], t[1]))
        elif limit is None:
            found.sort(key=lambda t: t[1])  # legacy agent order
        else:
            found.sort(key=lambda t: (t[0], t[1]))
        return [o for _d, _i, o in found]

    def post_interaction(self, agent: Any, agents: list[Any], tick: int,
                         *, fed: bool = False, drank: bool = False,
                         threat: bool = False) -> None:
        """Relationship formation + social learning from this tick's
        actual proximity and behaviour. Knowledge is never copied:
        observers acquire proficiency through observation/imitation/
        teaching, scaled by attention, relationship and capability."""
        if not agent.alive:
            return
        state = self.attach(agent)
        behavior = agent.current_behavior
        # Experiential learning (own practice) — separate store.
        if behavior in LEARNABLE_BEHAVIORS and (
                fed or drank or behavior in (
                    "play", "explore_territory",
                    "investigate_environment")):
            rec = state.experience_skills.get(behavior)
            if rec is None:
                rec = SkillRecord(behavior=behavior, storage="experience",
                                  mechanism="practice",
                                  demonstrator_id=agent.id,
                                  acquired_tick=tick)
                state.experience_skills[behavior] = rec
            rec.proficiency = clamp(rec.proficiency + 0.03)
            rec.reinforcements += 1
            if fed:
                state.emotion.shift("happiness", 0.06)
                state.emotion.shift("contentment", 0.05)
                state.emotion.shift("frustration", -0.06)

        nearby = self._nearby(agent, agents, _OBSERVE_RADIUS, limit=12)
        # Facilitation decays; refreshed by nearby demonstrators.
        for key in list(state.facilitation):
            state.facilitation[key] *= 0.8
            if state.facilitation[key] < 0.02:
                del state.facilitation[key]

        for other in nearby:
            dist = abs(other.x - agent.x) + abs(other.y - agent.y)
            self._interact_pair(agent, other, tick, dist=dist,
                                fed=fed, threat=threat)
            self._observe(agent, other, tick, dist=dist)
        state.emotion.recompute_vad()
        self._sync_mood(agent, state)

    def _interact_pair(self, agent: Any, other: Any, tick: int,
                       *, dist: float, fed: bool, threat: bool) -> None:
        if dist > _SOCIAL_RADIUS:
            return
        state = self.states[agent.id]
        rel = self.relationship(agent.id, other.id)
        traits = _traits(agent)
        behavior = agent.current_behavior
        other_behavior = other.current_behavior
        kind = ""
        valence = 0.0
        intensity = 0.2
        if other.id in (getattr(agent, "care_from", ()) or ()):
            kind, valence, intensity = "parental_care", 0.8, 0.7
            rel.dependency = clamp(rel.dependency + 0.02)
        elif _is_predator(agent, other):
            kind, valence, intensity = "threat_encounter", -0.8, 0.9
            rel.fear = clamp(rel.fear + 0.08)
            rel.trust = clamp(rel.trust - 0.05)
            state.emotion.shift("fear", 0.08)
        elif behavior in _POSITIVE_BEHAVIORS:
            kind, valence, intensity = "social_interaction", 0.6, 0.45
            rel.affection = clamp(rel.affection
                                  + 0.03 * (0.5 + traits.get("empathy", 0.5)))
            rel.trust = clamp(rel.trust + 0.02)
            rel.cooperation = clamp(rel.cooperation + 0.02)
            state.emotion.shift("affection", 0.03)
            state.emotion.shift("happiness", 0.03)
            state.emotion.shift("loneliness", -0.05)
        elif (behavior in _COMPETITIVE_BEHAVIORS
              and other_behavior in _COMPETITIVE_BEHAVIORS
              and agent.state.hunger > 0.5
              and other.state.hunger > 0.5):
            kind, valence, intensity = "resource_competition", -0.35, 0.4
            rel.competition = clamp(rel.competition + 0.04)
            if fed:
                rel.respect = clamp(rel.respect + 0.01)
            else:
                rel.hostility = clamp(
                    rel.hostility + 0.02 * traits.get("aggression", 0.5))
                state.emotion.shift("frustration", 0.03)
        elif dist <= 6.0:
            # Peaceful co-presence is itself a mild positive social
            # experience (affiliation by proximity); familiarity and
            # trust grow slowly even without explicit social acts.
            kind, valence, intensity = "proximity", 0.2, 0.25
            rel.affection = clamp(rel.affection + 0.0015)
            rel.trust = clamp(rel.trust + 0.0008)
        if not kind:
            return
        if rel.familiarity < 0.15 <= rel.familiarity + 0.04:
            self.stats["recognitions"] += 1
        rel.familiarity = clamp(rel.familiarity + 0.04)
        rel.interaction_count += 1
        if valence > 0.15:
            rel.positive_interactions += 1
            self.stats["positive_interactions"] += 1
        elif valence < -0.15:
            rel.negative_interactions += 1
            self.stats["negative_interactions"] += 1
        record = kind in ("social_interaction", "parental_care",
                          "threat_encounter", "resource_competition") or (
            kind == "proximity"
            and (not rel.history
                 or tick - int(rel.history[-1].get("tick", -99)) >= 20))
        if record:
            event = self.record_event(
                kind, [agent.id, other.id], tick,
                result=behavior, valence=valence, intensity=intensity,
                context={"compartment_id": getattr(agent, "compartment_id", ""),
                         "distance": round(dist, 2),
                         "other_behavior": other_behavior})
            rel.shared_memory_ids.append(event.id)
            rel.history.append({"tick": tick, "type": kind,
                                "valence": valence, "event_id": event.id})
            if len(rel.history) > 50:
                rel.history = rel.history[-50:]
            importance = clamp(0.3 + 0.7 * intensity)
            state.remember(EmotionalMemory(
                event_id=event.id, type=kind,
                participants=[agent.id, other.id], tick=tick,
                valence=valence, intensity=intensity,
                importance=importance,
                context={"compartment_id": getattr(agent, "compartment_id", "")}))
            self._develop(agent, valence, kind, tick)
        rel.last_interaction_tick = tick

    def _develop(self, agent: Any, valence: float, kind: str,
                 tick: int) -> None:
        """OSIA-2: disposition drifts slowly with experience;
        temperament/core traits never move. Explainable history."""
        p = getattr(agent, "personality", None)
        state = self.states.get(agent.id)
        if p is None or state is None:
            return
        delta = 0.004 * valence
        if abs(delta) < 1e-6:
            return
        for key in ("social_openness", "approach_tendency"):
            if key in p.disposition:
                before = p.disposition[key]
                p.disposition[key] = clamp(before + delta)
                if abs(p.disposition[key] - before) > 1e-9:
                    state.development_history.append({
                        "tick": tick, "cause": kind, "field": key,
                        "before": round(before, 4),
                        "after": round(p.disposition[key], 4)})
        if len(state.development_history) > 100:
            state.development_history = state.development_history[-100:]

    def _observe(self, agent: Any, demonstrator: Any, tick: int,
                 *, dist: float) -> None:
        """OSIA-4: facilitation, observation, imitation, teaching."""
        behavior = demonstrator.current_behavior
        if behavior not in LEARNABLE_BEHAVIORS:
            return
        state = self.states[agent.id]
        demo_state = self.attach(demonstrator)
        traits = _traits(agent)
        rel = self.peek_relationship(agent.id, demonstrator.id)
        trust = rel.trust if rel is not None else 0.5
        familiarity = rel.familiarity if rel is not None else 0.0

        # Social facilitation: presence of the behaviour raises its
        # likelihood, without new knowledge.
        if state.facilitation.get(behavior, 0.0) < 0.5:
            self.stats["facilitations"] += 1
        state.facilitation[behavior] = clamp(
            state.facilitation.get(behavior, 0.0) + 0.4)

        demo_skill = demo_state.skill(behavior)
        demo_prof = demo_skill.proficiency if demo_skill else 0.0
        current = state.skill(behavior)
        current_prof = current.proficiency if current else 0.0
        if demo_prof <= current_prof + 0.05:
            return  # nothing to learn from this demonstrator

        # Teaching: parent/mentor/adult deliberately instructing a
        # juvenile or naive learner — stronger, costs the teacher.
        is_parent = demonstrator.id in (getattr(agent, "care_from", ()) or ())
        is_mentor = rel is not None and rel.taught_count >= 2
        teaching = (is_parent or is_mentor) and dist <= 8.0
        same_species = demonstrator.species == agent.species
        mechanism = ("teaching" if teaching
                     else "imitation" if same_species else "observation")
        attention = clamp(0.25 + 0.45 * traits.get("curiosity", 0.5)
                          + 0.3 * familiarity)
        receptivity = clamp(0.3 + 0.4 * traits.get("sociability", 0.5)
                            + 0.3 * traits.get("empathy", 0.5))
        capability = 1.0 if same_species else 0.55
        chance = attention * receptivity * capability \
            * (0.5 + 0.5 * trust) * (1.6 if teaching else 1.0)
        if self.rng.random() > clamp(chance):
            return
        # Acquire through own attempt: bounded gain, never a copy of
        # the demonstrator's proficiency.
        gain = 0.06 * (2.0 if teaching else 1.0) * capability
        new_prof = clamp(min(current_prof + gain, demo_prof * 0.85))
        if new_prof <= current_prof:
            return
        record = state.social_skills.get(behavior)
        first = record is None
        if record is None:
            record = SkillRecord(
                behavior=behavior, storage="social", mechanism=mechanism,
                demonstrator_id=demonstrator.id, acquired_tick=tick)
            state.social_skills[behavior] = record
        record.proficiency = new_prof
        record.reinforcements += 1
        # Learned tendency nudges future preference (sim-level table,
        # kept separate from genome — M1 contract preserved).
        agent.learned_weights[behavior] = clamp(
            agent.learned_weights.get(behavior, 0.0) + 0.05)
        rel_fwd = self.relationship(agent.id, demonstrator.id)
        rel_fwd.learned_from_count += 1
        rel_fwd.respect = clamp(rel_fwd.respect + 0.02)
        rel_back = self.relationship(demonstrator.id, agent.id)
        if teaching:
            demonstrator.state.energy = max(
                0.0, demonstrator.state.energy - _TEACH_COST)
            rel_back.taught_count += 1
            self.stats["teachings"] += 1
        elif mechanism == "imitation":
            self.stats["imitations"] += 1
        else:
            self.stats["observations"] += 1
        if first:
            self.stats["skills_acquired_socially"] += 1
        self.record_event(
            f"social_learning_{mechanism}", [agent.id, demonstrator.id],
            tick, result=behavior, valence=0.4, intensity=0.4,
            context={"behavior": behavior,
                     "proficiency_before": round(current_prof, 4),
                     "proficiency_after": round(new_prof, 4),
                     "demonstrator_proficiency": round(demo_prof, 4)})
        self._check_tradition(behavior, demonstrator.id, tick)

    def _check_tradition(self, behavior: str, originator: str,
                         tick: int) -> None:
        adopters = sorted(
            oid for oid, s in self.states.items()
            if behavior in s.social_skills)
        population = max(1, len(self.states))
        if (len(adopters) >= _TRADITION_MIN_ADOPTERS
                and len(adopters) / population >= _TRADITION_MIN_FRACTION):
            existing = self.traditions.get(behavior)
            if existing is None:
                self.traditions[behavior] = {
                    "behavior": behavior, "originator_id": originator,
                    "formed_tick": tick, "adopters": adopters,
                    "prevalence": round(len(adopters) / population, 4),
                    "storage": "tradition",
                    "note": "culturally transmitted; not genetically inherited",
                }
                self.stats["traditions_formed"] += 1
                self.record_event("tradition_formed", adopters, tick,
                                  result=behavior, valence=0.3,
                                  intensity=0.5)
            else:
                existing["adopters"] = adopters
                existing["prevalence"] = round(len(adopters) / population, 4)

    # -- consolidation: groups ------------------------------------------
    def consolidate(self, agents: list[Any], tick: int) -> None:
        """Periodic group formation from relationship affinity.
        Dynamic membership; species social predisposition gates
        joining (very independent individuals stay solitary)."""
        if tick % 10 != 0:
            return
        alive = [a for a in agents if a.alive]
        parent = {a.id: a.id for a in alive}

        def find(x: str) -> str:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(x: str, y: str) -> None:
            rx, ry = find(x), find(y)
            if rx != ry:
                parent[max(rx, ry)] = min(rx, ry)

        for (src, dst), rel in self.relationships.items():
            if src not in parent or dst not in parent:
                continue
            back = self.peek_relationship(dst, src)
            mutual = back.affinity() if back is not None else 0.0
            if (rel.affinity() >= 0.45 and mutual >= 0.35
                    and rel.familiarity >= 0.3):
                union(src, dst)
        members: dict[str, list[str]] = {}
        for agent in alive:
            members.setdefault(find(agent.id), []).append(agent.id)
        new_groups: dict[str, dict[str, Any]] = {}
        by_id = {a.id: a for a in alive}
        for root, ids in sorted(members.items()):
            ids = sorted(ids)
            # Species-constrained: highly independent individuals do
            # not join groups even when affinity exists.
            ids = [i for i in ids
                   if _traits(by_id[i]).get("independence", 0.5) < 0.9]
            if len(ids) < 3:
                for i in ids:
                    if i in self.states:
                        self.states[i].group_id = ""
                continue
            group_id = f"group_{ids[0]}"
            species = sorted({by_id[i].species for i in ids})
            new_groups[group_id] = {
                "id": group_id, "members": ids, "species": species,
                "kind": ("mixed_species_community" if len(species) > 1
                         else "conspecific_group"),
                "formed_or_seen_tick": tick,
            }
            for i in ids:
                if i in self.states:
                    self.states[i].group_id = group_id
        for group_id in new_groups:
            if group_id not in self.groups:
                self.stats["groups_formed"] += 1
        self.groups = new_groups

    # -- views / persistence ---------------------------------------------
    def organism_view(self, organism_id: str) -> dict[str, Any] | None:
        state = self.states.get(organism_id)
        if state is None:
            return None
        rels = [r.to_dict() for (src, _), r in sorted(
            self.relationships.items()) if src == organism_id]
        return {
            "organism_id": organism_id, "species": state.species,
            "emotion": state.emotion.to_dict(),
            "group_id": state.group_id,
            "relationships": rels,
            "experience_skills": {k: v.to_dict() for k, v in
                                  state.experience_skills.items()},
            "social_skills": {k: v.to_dict() for k, v in
                              state.social_skills.items()},
            "memories": [m.to_dict() for m in state.memories[-20:]],
            "development_history": list(state.development_history[-20:]),
            "isolation_ticks": state.isolation_ticks,
        }

    def network_view(self, living_ids: set[str] | None = None,
                     max_edges: int = _MAX_NETWORK_EDGES) -> dict[str, Any]:
        """Network export, pruned to living organisms when the caller
        supplies them (historical/dead nodes are not exported) and
        capped to the strongest edges — the Observatory payload must
        stay bounded however large the relationship graph grows."""
        states = {oid: s for oid, s in self.states.items()
                  if living_ids is None or oid in living_ids}
        nodes = [{"id": oid, "species": s.species,
                  "group_id": s.group_id,
                  "dominant_emotion": s.emotion.dominant(),
                  "valence": round(s.emotion.valence, 4)}
                 for oid, s in sorted(states.items())]
        rels = [r for r in self.relationships.values()
                if (r.interaction_count > 0 or r.kinship)
                and (living_ids is None
                     or (r.source_id in living_ids
                         and r.target_id in living_ids))]
        rels.sort(key=lambda r: (-r.interaction_count, r.source_id,
                                 r.target_id))
        total_edges = len(rels)
        edges = []
        for r in rels[:max_edges]:
            d = r.to_dict()
            # Export slimming: history/memory ids are inspector
            # detail, not network payload (was ~1 KB/edge).
            d.pop("history", None)
            d.pop("shared_memory_ids", None)
            edges.append(d)
        return {"nodes": nodes, "edges": edges,
                "edges_total": total_edges,
                "edges_truncated": total_edges > len(edges),
                "groups": list(self.groups.values()),
                "traditions": list(self.traditions.values()),
                "stats": dict(self.stats)}

    def summary(self) -> dict[str, Any]:
        return {
            "enabled": True,
            "organisms": len(self.states),
            "relationships": sum(
                1 for r in self.relationships.values()
                if r.interaction_count > 0),
            "groups": list(self.groups.values()),
            "traditions": list(self.traditions.values()),
            "stats": dict(self.stats),
            "recent_events": [e.to_dict() for e in self.events[-20:]],
        }

    def serialize(self, living_ids: set[str] | None = None) -> dict[str, Any]:
        """Persisted social state, bounded: when living_ids is given,
        states/relationships of dead organisms are compacted away
        (their genetics/pedigree persist elsewhere; living
        relationships are preserved in full). Relationship count is
        hard-capped to the strongest ties and per-relationship
        history is trimmed, so state size cannot grow without bound
        as generations accumulate."""
        states = {oid: s for oid, s in self.states.items()
                  if living_ids is None or oid in living_ids}
        rels = [r for r in self.relationships.values()
                if living_ids is None
                or (r.source_id in living_ids
                    and r.target_id in living_ids)]
        if len(rels) > _MAX_PERSISTED_RELATIONSHIPS:
            rels.sort(key=lambda r: (-r.interaction_count, r.source_id,
                                     r.target_id))
            rels = rels[:_MAX_PERSISTED_RELATIONSHIPS]
        rel_dicts = []
        for r in sorted(rels, key=lambda r: (r.source_id, r.target_id)):
            d = r.to_dict()
            d["history"] = d.get("history", [])[-_PERSISTED_REL_HISTORY:]
            rel_dicts.append(d)
        state_dicts = {}
        for oid, state in sorted(states.items()):
            d = state.to_dict()
            # Persisted-history compaction: full history lives in the
            # run; the durable record keeps the recent development
            # trail and the strongest memories (significant persist).
            d["development_history"] = d.get(
                "development_history", [])[-5:]
            memories = d.get("memories", [])
            if len(memories) > 8:
                memories = sorted(
                    memories,
                    key=lambda m: m.get("importance", 0)
                    * m.get("strength", 0))[-8:]
            d["memories"] = memories
            state_dicts[oid] = d
        return {
            "schema": 1, "seed": self.seed,
            "event_counter": self._event_counter,
            "states": state_dicts,
            "relationships": rel_dicts,
            "groups": self.groups,
            "traditions": self.traditions,
            "events": [e.to_dict() for e in self.events[-200:]],
            "stats": dict(self.stats),
        }

    def restore(self, payload: Any) -> dict[str, Any]:
        if not isinstance(payload, dict):
            return {"restored": False, "reason": "no social payload"}
        try:
            self._event_counter = int(payload.get("event_counter", 0) or 0)
            self.states = {
                str(oid): SocialState.from_dict(raw)
                for oid, raw in (payload.get("states") or {}).items()
                if isinstance(raw, dict)}
            self.relationships = {}
            for raw in payload.get("relationships") or []:
                if isinstance(raw, dict):
                    rel = RelationshipVector.from_dict(raw)
                    self.relationships[(rel.source_id, rel.target_id)] = rel
            self.groups = dict(payload.get("groups") or {})
            self.traditions = dict(payload.get("traditions") or {})
            self.events = [SocialEvent.from_dict(e)
                           for e in payload.get("events") or []
                           if isinstance(e, dict)]
            if isinstance(payload.get("stats"), dict):
                for k, v in payload["stats"].items():
                    if k in self.stats and isinstance(v, (int, float)):
                        self.stats[k] = int(v)
            return {"restored": True, "organisms": len(self.states),
                    "relationships": len(self.relationships)}
        except Exception as exc:  # noqa: BLE001 - never break automation
            return {"restored": False, "error": str(exc)}


def _is_predator(predator: Any, prey: Any) -> bool:
    """Profile-derived predation (species-independent core)."""
    from ..simulation.ecology_relations import is_predator_of
    return is_predator_of(getattr(predator, "profile", None),
                          getattr(prey, "profile", None),
                          predator.species, prey.species)
