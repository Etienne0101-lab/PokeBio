"""PPIL — POKÉBIO Personality Intelligence Layer (1.2: 151 species).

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
from .synthesis.kernels import (BENCHMARK_SPECIES, KERNELS, SPECIES,
                                get_kernel, species_profile)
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
# PPIL 1.2 — scale-up, persistence, behaviour modulation, evolution
# carry, ecosystem wiring (additive).
from .engines.dynamics import (emergent_response_shifts,
                               emergent_utility_factor)
from .engines.ecosystem_wiring import (attach_personalities,
                                       ensure_personality,
                                       personality_adjusted_rules)
from .engines.evolution_carry import (
    carry_personality_through_evolution)
from .persistence import init_from_env as _init_persistence
# PPIL 1.4 — canonical trait ledger + governed merge (additive).
from .models.trait_ledger import (TraitLedger, diff_registry_events,
                                  merge_registries,
                                  registry_content_hash)

# Persist registry/memory when PPIL_DATA_DIR is set; no-op otherwise.
PERSISTENCE_STATUS = _init_persistence()

__all__ = ["KERNELS", "SPECIES", "BENCHMARK_SPECIES", "get_kernel",
           "species_profile", "PERSISTENCE_STATUS",
           "generate_individual", "generate_individuals", "adjusted_utility",
           "decay_mood", "personality_utility_modifier",
           "respond_to_encounter", "record_experience",
           "REGISTRY", "TraitDefinition", "TraitRegistry",
           "inherit_personality", "emergent_trait_report",
           "selection_differential", "learn_from_companion",
           "emergent_response_shifts", "emergent_utility_factor",
           "attach_personalities", "ensure_personality",
           "personality_adjusted_rules",
           "carry_personality_through_evolution",
           "TraitLedger", "merge_registries", "diff_registry_events",
           "registry_content_hash"]
