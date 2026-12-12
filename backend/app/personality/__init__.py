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
# PPIL 1.1 — adaptive & hereditary behaviour (additive).
from .models.trait_registry import REGISTRY, TraitDefinition, TraitRegistry
from .engines.heredity import inherit_personality
from .engines.population_traits import (emergent_trait_report,
                                        selection_differential)
from .engines.social_learning import learn_from_companion

__all__ = ["KERNELS", "SPECIES", "get_kernel", "species_profile",
           "generate_individual", "generate_individuals", "adjusted_utility",
           "decay_mood", "personality_utility_modifier",
           "respond_to_encounter", "record_experience",
           "REGISTRY", "TraitDefinition", "TraitRegistry",
           "inherit_personality", "emergent_trait_report",
           "selection_differential", "learn_from_companion"]
