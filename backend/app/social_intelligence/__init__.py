"""POKÉBIO Organic Social Intelligence Architecture (OSIA).

OSIA-0 foundation + OSIA-1 emotions + OSIA-2 personality development
+ OSIA-3 interpersonal relationships + OSIA-4 social learning /
cultural transmission. OSIA-5 communication (PUCP) and OSIA-6
Observatory are later phases; the event model already carries the
context they will need.

Deterministic local core integrated with PPIL and the ecosystem sim;
hosted inference remains an optional interpreter, never the social
cognition itself. See docs/OSIA.md.
"""
from .engine import SocialIntelligenceEngine
from .models import (
    EMOTION_DIMENSIONS, LEARNABLE_BEHAVIORS, EmotionalMemory,
    EmotionalProfile, RelationshipVector, SkillRecord, SocialEvent,
    SocialState,
)

__all__ = [
    "SocialIntelligenceEngine", "SocialEvent", "SocialState",
    "EmotionalProfile", "EmotionalMemory", "RelationshipVector",
    "SkillRecord", "EMOTION_DIMENSIONS", "LEARNABLE_BEHAVIORS",
]
