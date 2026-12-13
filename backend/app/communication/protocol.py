"""PUCP semantic protocol (OSIA blueprint §8).

Layer 1 of the three-layer architecture: a shared *meaning* vocabulary.
Species never share identical physical signals; they share overlapping
semantic concepts expressed through species-specific modalities and
interpreted receiver-side. Concepts are simulation constructs, not
claims about established Pokémon biology.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

CONCEPTS: dict[str, list[str]] = {
    "identity": ["self", "you", "individual", "group", "stranger_identity"],
    "social": ["friend", "parent", "offspring", "stranger", "greeting",
               "affiliation", "play_invitation"],
    "emotion": ["fear", "happiness", "anger", "affection", "distress",
                "excitement", "contentment"],
    "intention": ["approach", "leave", "follow_me", "wait", "investigate",
                  "rest", "resource_discovery"],
    "environmental": ["food", "water", "shelter", "danger", "resource",
                      "safe_place"],
    "spatial": ["here", "there", "near", "far", "above", "below"],
    "temporal": ["now", "later", "before", "after"],
    "coordination": ["help", "share", "defend", "cooperate", "gather",
                     "disperse"],
    "reproductive": ["courtship", "mate_interest", "parental_care",
                     "offspring_call"],
    "conflict": ["threat", "warning", "surrender", "territory",
                 "submission", "challenge"],
}

ALL_CONCEPTS: set[str] = {c for values in CONCEPTS.values() for c in values}

# Plausible confusions: what a receiver may mistakenly infer when a
# signal is unfamiliar or context is misleading. Misunderstanding is a
# first-class outcome, not an error path.
CONFUSABLE: dict[str, str] = {
    "resource_discovery": "investigate",
    "warning": "threat",
    "greeting": "challenge",
    "play_invitation": "challenge",
    "follow_me": "approach",
    "help": "distress",
    "courtship": "affiliation",
    "territory": "warning",
    "share": "resource_discovery",
    "gather": "approach",
}

# Simulation behaviour -> communicative intent. Only behaviours with a
# plausible social signal are mapped; instincts still execute regardless
# of whether any receiver understands.
BEHAVIOR_INTENTS: dict[str, tuple[str, str | None, str | None]] = {
    "forage": ("resource_discovery", "share", "food"),
    "seek_food": ("resource_discovery", "share", "food"),
    "seek_water": ("resource_discovery", None, "water"),
    "seek_shelter": ("resource_discovery", None, "shelter"),
    "social": ("greeting", "affiliation", None),
    "play": ("play_invitation", "happiness", None),
    "communicate": ("greeting", None, None),
    "escape_threat": ("warning", "fear", "danger"),
    "escape": ("warning", "fear", "danger"),
    "flee": ("warning", "fear", "danger"),
    "investigate_environment": ("investigate", None, "here"),
    "explore_territory": ("territory", None, "here"),
    "recover_energy": ("rest", None, "safe_place"),
    "seek_light": ("resource_discovery", None, "safe_place"),
    "groom": ("affiliation", "contentment", None),
}


@dataclass
class SemanticIntent:
    primary: str
    secondary: str | None = None
    target: str | None = None
    urgency: float = 0.35

    def __post_init__(self) -> None:
        if self.primary not in ALL_CONCEPTS:
            raise ValueError(f"unknown semantic concept: {self.primary}")
        for value in (self.secondary, self.target):
            if value is not None and value not in ALL_CONCEPTS:
                raise ValueError(f"unknown semantic concept: {value}")
        self.urgency = max(0.0, min(1.0, float(self.urgency)))

    @property
    def meaning(self) -> str:
        """The learnable convention key: primary (+target when present)."""
        return f"{self.primary}:{self.target}" if self.target else self.primary

    def to_dict(self) -> dict[str, Any]:
        return {"primary": self.primary, "secondary": self.secondary,
                "target": self.target, "urgency": round(self.urgency, 3)}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SemanticIntent":
        return cls(primary=str(data.get("primary", "greeting")),
                   secondary=data.get("secondary"),
                   target=data.get("target"),
                   urgency=float(data.get("urgency", 0.35)))


def intent_for_behavior(behavior: str) -> SemanticIntent | None:
    mapped = BEHAVIOR_INTENTS.get(behavior)
    if mapped is None:
        return None
    primary, secondary, target = mapped
    urgency = 0.9 if primary == "warning" else 0.35
    return SemanticIntent(primary, secondary, target, urgency)


def vocabulary() -> dict[str, Any]:
    return {"categories": CONCEPTS, "concept_count": len(ALL_CONCEPTS),
            "note": "Shared semantic layer; physical signals are "
                    "species-specific and meaning is receiver-side."}
