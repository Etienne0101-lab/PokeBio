"""PPIL 1.0 — POKÉBIO Personality Intelligence Layer (local core).

Two intelligence layers, kept distinct:
- Biological Intelligence (existing physiology/behavior engines): what an
  organism physically *can* do. Hard constraints live there.
- Personality Intelligence (this package): how an individual *tends* to
  choose. It only ever modulates utility; it never overrides physiology
  or instinct.

AI inference, when configured, is an occasional interpreter/consultant —
never a per-tick decision-maker and never a chatbot persona. With no
provider keys configured, interpretation falls back to a clearly labelled
local rule-based path.
"""
from .synthesis.kernels import KERNELS, SPECIES, get_kernel, species_profile
from .engines.generator import generate_individual, generate_individuals
from .engines.dynamics import (adjusted_utility, decay_mood,
                               personality_utility_modifier, respond_to_encounter)
from .engines.experience_learning import record_experience

__all__ = ["KERNELS", "SPECIES", "get_kernel", "species_profile",
           "generate_individual", "generate_individuals", "adjusted_utility",
           "decay_mood", "personality_utility_modifier",
           "respond_to_encounter", "record_experience"]
