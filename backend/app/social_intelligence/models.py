"""OSIA data models (OSIA-0 foundation).

Organic Social Intelligence Architecture: emotions, relationships and
social learning emerge from simulated experience. Deterministic local
core — no LLM in the loop. Cultural inheritance (skills/traditions
acquired socially) is stored separately from genetic inheritance and
from individual experience; learned weights never write the genome.

All values are model parameters, not canon.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# Discrete emotional dimensions (blueprint §4.1, initial set).
EMOTION_DIMENSIONS = (
    "happiness", "contentment", "excitement", "affection",
    "fear", "sadness", "anger", "anxiety", "frustration",
    "trust", "loneliness", "curiosity", "anticipation", "surprise",
    "suspicion", "defensiveness", "confidence",
)

RELATIONSHIP_FIELDS = (
    "familiarity", "trust", "affection", "respect", "fear",
    "hostility", "dependency", "cooperation", "competition",
)

# Behaviours that can be socially learned (observed / imitated / taught).
LEARNABLE_BEHAVIORS = (
    "seek_food", "seek_water", "seek_shelter", "seek_light", "forage",
    "explore_territory", "investigate_environment", "play", "social",
    "groom", "communicate",
)


def clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, float(v)))


@dataclass
class SocialEvent:
    """Unified social event (OSIA-0): every interaction carries id,
    participants, tick, environmental context, type, result,
    provenance and the run seed — the common foundation emotional
    learning, relationships and (later) communication build on."""
    id: str
    type: str
    participants: list[str]
    tick: int
    result: str = ""
    context: dict[str, Any] = field(default_factory=dict)
    provenance: str = "simulation"
    seed: int = 0
    valence: float = 0.0          # -1..1 experienced outcome
    intensity: float = 0.0        # 0..1 emotional significance

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "type": self.type,
            "participants": list(self.participants), "tick": self.tick,
            "result": self.result, "context": dict(self.context),
            "provenance": self.provenance, "seed": self.seed,
            "valence": round(self.valence, 4),
            "intensity": round(self.intensity, 4),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "SocialEvent":
        return cls(
            id=str(d.get("id", "")), type=str(d.get("type", "")),
            participants=[str(p) for p in d.get("participants", [])],
            tick=int(d.get("tick", 0) or 0),
            result=str(d.get("result", "")),
            context=dict(d.get("context") or {}),
            provenance=str(d.get("provenance", "simulation")),
            seed=int(d.get("seed", 0) or 0),
            valence=float(d.get("valence", 0.0) or 0.0),
            intensity=float(d.get("intensity", 0.0) or 0.0))


@dataclass
class EmotionalMemory:
    """One emotionally-tagged remembered event. Significant memories
    decay far slower than ordinary ones — an organism does not forget
    a formative experience just because ticks elapsed."""
    event_id: str
    type: str
    participants: list[str]
    tick: int
    valence: float
    intensity: float
    importance: float
    strength: float = 1.0
    repetitions: int = 1
    confidence: float = 0.9
    context: dict[str, Any] = field(default_factory=dict)

    def decay(self, dt: float = 1.0) -> None:
        # Half-life ~700 ticks for significant, ~70 for ordinary.
        rate = 0.001 if self.importance >= 0.6 else 0.01
        self.strength = max(0.0, self.strength * (1.0 - rate) ** dt)

    @property
    def recall_weight(self) -> float:
        return self.strength * self.importance * self.confidence

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id, "type": self.type,
            "participants": list(self.participants), "tick": self.tick,
            "valence": round(self.valence, 4),
            "intensity": round(self.intensity, 4),
            "importance": round(self.importance, 4),
            "strength": round(self.strength, 4),
            "repetitions": self.repetitions,
            "confidence": self.confidence, "context": dict(self.context),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "EmotionalMemory":
        return cls(
            event_id=str(d.get("event_id", "")),
            type=str(d.get("type", "")),
            participants=[str(p) for p in d.get("participants", [])],
            tick=int(d.get("tick", 0) or 0),
            valence=float(d.get("valence", 0.0) or 0.0),
            intensity=float(d.get("intensity", 0.0) or 0.0),
            importance=float(d.get("importance", 0.0) or 0.0),
            strength=float(d.get("strength", 1.0) or 0.0),
            repetitions=int(d.get("repetitions", 1) or 1),
            confidence=float(d.get("confidence", 0.9) or 0.9),
            context=dict(d.get("context") or {}))


@dataclass
class EmotionalProfile:
    """Dimensional affect (valence/arousal/dominance) + interpretable
    discrete dimensions + stability/recovery/reactivity (OSIA-1).

    This is MOOD in the temperament/disposition/mood distinction: it
    changes rapidly and decays toward a personality-shaped baseline.
    It never rewrites temperament or core PPIL traits."""
    valence: float = 0.0        # -1..1
    arousal: float = 0.3        # 0..1
    dominance: float = 0.5      # 0..1 (felt control)
    dimensions: dict[str, float] = field(default_factory=lambda: {
        e: (0.3 if e == "contentment" else 0.0)
        for e in EMOTION_DIMENSIONS})
    baseline: dict[str, float] = field(default_factory=dict)
    stability: float = 0.5
    recovery_rate: float = 0.5
    reactivity: float = 0.5

    def get(self, name: str) -> float:
        return self.dimensions.get(name, 0.0)

    def shift(self, name: str, delta: float) -> None:
        if name in self.dimensions:
            self.dimensions[name] = clamp(
                self.dimensions[name] + delta * (0.4 + 0.6 * self.reactivity))

    def decay(self, dt: float = 1.0) -> None:
        """Relax toward baseline; rate from recovery + stability."""
        rate = (0.01 + 0.09 * self.recovery_rate) * (1.2 - 0.6 * self.stability)
        keep = max(0.0, 1.0 - rate) ** dt
        for name in self.dimensions:
            base = self.baseline.get(name, 0.3 if name == "contentment" else 0.0)
            self.dimensions[name] = clamp(
                base + (self.dimensions[name] - base) * keep)
        self.valence = clamp(self.valence * keep, -1.0, 1.0)
        self.arousal = clamp(0.3 + (self.arousal - 0.3) * keep)
        self.dominance = clamp(0.5 + (self.dominance - 0.5) * keep)

    def recompute_vad(self) -> None:
        d = self.dimensions
        pos = (d["happiness"] + d["contentment"] + d["affection"]
               + d["trust"] + d["confidence"]) / 5.0
        neg = (d["fear"] + d["sadness"] + d["anger"] + d["anxiety"]
               + d["frustration"] + d["loneliness"]) / 6.0
        self.valence = clamp(pos - neg, -1.0, 1.0)
        self.arousal = clamp(
            0.15 + 0.5 * max(d["excitement"], d["fear"], d["anger"],
                             d["surprise"], d["anticipation"])
            + 0.35 * d["curiosity"])
        self.dominance = clamp(
            0.5 + 0.4 * d["confidence"] - 0.4 * d["fear"]
            - 0.2 * d["anxiety"] + 0.2 * d["defensiveness"])

    def dominant(self) -> str:
        return max(self.dimensions, key=lambda k: self.dimensions[k])

    def to_dict(self) -> dict[str, Any]:
        return {
            "valence": round(self.valence, 4),
            "arousal": round(self.arousal, 4),
            "dominance": round(self.dominance, 4),
            "dimensions": {k: round(v, 4)
                           for k, v in self.dimensions.items()},
            "baseline": {k: round(v, 4) for k, v in self.baseline.items()},
            "stability": self.stability,
            "recovery_rate": self.recovery_rate,
            "reactivity": self.reactivity,
            "dominant": self.dominant(),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "EmotionalProfile":
        p = cls(
            valence=float(d.get("valence", 0.0) or 0.0),
            arousal=float(d.get("arousal", 0.3) or 0.3),
            dominance=float(d.get("dominance", 0.5) or 0.5),
            stability=float(d.get("stability", 0.5) or 0.5),
            recovery_rate=float(d.get("recovery_rate", 0.5) or 0.5),
            reactivity=float(d.get("reactivity", 0.5) or 0.5))
        for name, value in (d.get("dimensions") or {}).items():
            if name in p.dimensions:
                p.dimensions[name] = clamp(float(value))
        p.baseline = {str(k): clamp(float(v))
                      for k, v in (d.get("baseline") or {}).items()
                      if k in EMOTION_DIMENSIONS}
        return p


@dataclass
class RelationshipVector:
    """Directional relationship a -> b (OSIA-3). Reciprocity is never
    assumed: Pikachu may trust Bulbasaur more than the reverse."""
    source_id: str
    target_id: str
    familiarity: float = 0.0
    trust: float = 0.5
    affection: float = 0.0
    respect: float = 0.3
    fear: float = 0.0
    hostility: float = 0.0
    dependency: float = 0.0
    cooperation: float = 0.0
    competition: float = 0.0
    interaction_count: int = 0
    positive_interactions: int = 0
    negative_interactions: int = 0
    shared_memory_ids: list[str] = field(default_factory=list)
    history: list[dict[str, Any]] = field(default_factory=list)
    last_interaction_tick: int = -1
    kinship: str = ""           # parent|offspring|sibling|mate|""
    taught_count: int = 0
    learned_from_count: int = 0

    def affinity(self) -> float:
        return clamp(0.35 * self.trust + 0.3 * self.affection
                     + 0.2 * self.cooperation + 0.15 * self.familiarity
                     - 0.35 * self.hostility - 0.25 * self.fear)

    def types(self) -> list[str]:
        """Non-exclusive derived relationship types."""
        out: list[str] = []
        if self.kinship:
            out.append({"parent": "parent_offspring",
                        "offspring": "parent_offspring",
                        "sibling": "sibling", "mate": "mate_bond"}.get(
                            self.kinship, self.kinship))
        if self.familiarity >= 0.15:
            out.append("acquaintance")
        if self.trust >= 0.65 and self.affection >= 0.45:
            out.append("best_friendship" if self.affection >= 0.7
                       and self.interaction_count >= 20 else "friendship")
        if self.competition >= 0.4 and self.familiarity >= 0.3:
            out.append("rivalry")
        if self.hostility >= 0.45:
            out.append("hostility")
        if self.fear >= 0.45:
            out.append("fear_based")
        if self.taught_count >= 2:
            out.append("mentor_student")
        if self.dependency >= 0.5:
            out.append("dependent")
        if self.cooperation >= 0.5 and self.affection >= 0.3:
            out.append("symbiotic")
        return out

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"source_id": self.source_id,
                             "target_id": self.target_id}
        for f in RELATIONSHIP_FIELDS:
            d[f] = round(getattr(self, f), 4)
        d.update({
            "affinity": round(self.affinity(), 4),
            "types": self.types(),
            "interaction_count": self.interaction_count,
            "positive_interactions": self.positive_interactions,
            "negative_interactions": self.negative_interactions,
            "shared_memory_ids": list(self.shared_memory_ids[-20:]),
            "history": list(self.history[-20:]),
            "last_interaction_tick": self.last_interaction_tick,
            "kinship": self.kinship,
            "taught_count": self.taught_count,
            "learned_from_count": self.learned_from_count,
        })
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "RelationshipVector":
        r = cls(source_id=str(d.get("source_id", "")),
                target_id=str(d.get("target_id", "")))
        for f in RELATIONSHIP_FIELDS:
            if d.get(f) is not None:
                setattr(r, f, clamp(float(d[f])))
        r.interaction_count = int(d.get("interaction_count", 0) or 0)
        r.positive_interactions = int(d.get("positive_interactions", 0) or 0)
        r.negative_interactions = int(d.get("negative_interactions", 0) or 0)
        r.shared_memory_ids = [str(x) for x in d.get("shared_memory_ids", [])]
        r.history = [dict(h) for h in d.get("history", [])
                     if isinstance(h, dict)]
        r.last_interaction_tick = int(d.get("last_interaction_tick", -1) or -1)
        r.kinship = str(d.get("kinship", "") or "")
        r.taught_count = int(d.get("taught_count", 0) or 0)
        r.learned_from_count = int(d.get("learned_from_count", 0) or 0)
        return r


@dataclass
class SkillRecord:
    """A learned behaviour with acquisition provenance. Storage class
    keeps genetic / experiential / social knowledge distinct."""
    behavior: str
    proficiency: float = 0.0
    storage: str = "social"     # experience | social | tradition
    mechanism: str = ""         # observation|imitation|teaching|practice
    demonstrator_id: str = ""
    acquired_tick: int = -1
    reinforcements: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {"behavior": self.behavior,
                "proficiency": round(self.proficiency, 4),
                "storage": self.storage, "mechanism": self.mechanism,
                "demonstrator_id": self.demonstrator_id,
                "acquired_tick": self.acquired_tick,
                "reinforcements": self.reinforcements}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "SkillRecord":
        return cls(behavior=str(d.get("behavior", "")),
                   proficiency=clamp(float(d.get("proficiency", 0.0) or 0.0)),
                   storage=str(d.get("storage", "social")),
                   mechanism=str(d.get("mechanism", "")),
                   demonstrator_id=str(d.get("demonstrator_id", "")),
                   acquired_tick=int(d.get("acquired_tick", -1) or -1),
                   reinforcements=int(d.get("reinforcements", 0) or 0))


@dataclass
class SocialState:
    """Per-organism OSIA state (attached as agent.social when on)."""
    organism_id: str
    species: str
    emotion: EmotionalProfile = field(default_factory=EmotionalProfile)
    memories: list[EmotionalMemory] = field(default_factory=list)
    # Separate knowledge stores (blueprint §7.5): never merged into
    # the genome; provenance recorded per skill.
    experience_skills: dict[str, SkillRecord] = field(default_factory=dict)
    social_skills: dict[str, SkillRecord] = field(default_factory=dict)
    facilitation: dict[str, float] = field(default_factory=dict)
    development_history: list[dict[str, Any]] = field(default_factory=list)
    group_id: str = ""
    last_social_tick: int = -1
    isolation_ticks: int = 0

    def skill(self, behavior: str) -> SkillRecord | None:
        return (self.social_skills.get(behavior)
                or self.experience_skills.get(behavior))

    def remember(self, memory: EmotionalMemory, cap: int = 64) -> None:
        for existing in self.memories:
            if (existing.type == memory.type
                    and existing.participants == memory.participants):
                existing.repetitions += 1
                existing.strength = clamp(existing.strength + 0.2)
                existing.tick = memory.tick
                existing.valence = clamp(
                    0.7 * existing.valence + 0.3 * memory.valence, -1.0, 1.0)
                return
        self.memories.append(memory)
        if len(self.memories) > cap:
            # Drop weakest ordinary memories first; significant persist.
            self.memories.sort(key=lambda m: m.recall_weight)
            self.memories = self.memories[-cap:]

    def recall_about(self, other_id: str) -> float:
        """Net remembered valence toward an individual, weighted by
        importance/recency/confidence. 0 when unrecognized."""
        total = 0.0
        weight = 0.0
        for m in self.memories:
            if other_id in m.participants:
                w = m.recall_weight
                total += m.valence * w
                weight += w
        return clamp(total / weight, -1.0, 1.0) if weight > 0 else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "organism_id": self.organism_id, "species": self.species,
            "emotion": self.emotion.to_dict(),
            "memories": [m.to_dict() for m in self.memories],
            "experience_skills": {k: v.to_dict() for k, v in
                                  self.experience_skills.items()},
            "social_skills": {k: v.to_dict() for k, v in
                              self.social_skills.items()},
            "facilitation": dict(self.facilitation),
            "development_history": list(self.development_history[-50:]),
            "group_id": self.group_id,
            "last_social_tick": self.last_social_tick,
            "isolation_ticks": self.isolation_ticks,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "SocialState":
        s = cls(organism_id=str(d.get("organism_id", "")),
                species=str(d.get("species", "")))
        if isinstance(d.get("emotion"), dict):
            s.emotion = EmotionalProfile.from_dict(d["emotion"])
        s.memories = [EmotionalMemory.from_dict(m)
                      for m in d.get("memories", []) if isinstance(m, dict)]
        s.experience_skills = {
            str(k): SkillRecord.from_dict(v)
            for k, v in (d.get("experience_skills") or {}).items()
            if isinstance(v, dict)}
        s.social_skills = {
            str(k): SkillRecord.from_dict(v)
            for k, v in (d.get("social_skills") or {}).items()
            if isinstance(v, dict)}
        s.facilitation = {str(k): float(v) for k, v in
                          (d.get("facilitation") or {}).items()}
        s.development_history = [dict(h) for h in
                                 d.get("development_history", [])
                                 if isinstance(h, dict)]
        s.group_id = str(d.get("group_id", "") or "")
        s.last_social_tick = int(d.get("last_social_tick", -1) or -1)
        s.isolation_ticks = int(d.get("isolation_ticks", 0) or 0)
        return s
