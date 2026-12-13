"""Ecosystem wiring (PPIL 1.2): opt-in personalities for sim agents.

Closes the PPIL 1.0/1.1 limit that personality was opt-in per
individual with no simulation integration point.

Contract:
- OFF by default. EcosystemModel(personalities=False) — the default —
  is bit-identical to before: no agent carries a personality, no
  rule is adjusted, Living Forest parity (11 pairings / 8 hatchings /
  106 care feedings, 200 steps seed 42) is unchanged.
- ON (personalities=True): each agent gets a seeded
  IndividualPersonality for its species (individual_id = agent id, so
  memory/relationships key consistently), and behaviour choice runs
  through the PPIL utility modifier: each rule's preference is scaled
  by personality_utility_modifier (which is exactly 1.0 for instinct
  behaviours and capped at 1.0 under physiological constraint, so
  physiology/instinct remain hard constraints). Threat instinct
  override in select_behavior is untouched.
- Species without a kernel (outside Gen 1) simply carry no
  personality and behave neutrally.
- Offspring born during a run are attached lazily on first decision,
  seeded deterministically from the model seed + agent id.
"""
from __future__ import annotations

import hashlib
from typing import Any

from ..models.trait_registry import TraitRegistry
from ..models.traits import IndividualPersonality
from ..synthesis.kernels import get_kernel
from .dynamics import personality_utility_modifier
from .generator import generate_individual


def _index_for(agent_id: str) -> int:
    return int(hashlib.md5(agent_id.encode()).hexdigest()[:6], 16) % 10000


def attach_personality(agent: Any, seed: int,
                       registry: TraitRegistry | None = None
                       ) -> IndividualPersonality | None:
    """Generate + attach a seeded personality to one ecosystem agent.
    None (no-op) when the species has no kernel."""
    if get_kernel(agent.species) is None:
        return None
    individual = generate_individual(
        agent.species, seed=seed, index=_index_for(agent.id),
        registry=registry)
    individual.individual_id = agent.id
    agent.personality = individual
    return individual


def ensure_personality(agent: Any, seed: int,
                       registry: TraitRegistry | None = None
                       ) -> IndividualPersonality | None:
    """Attach if missing (founders and mid-run offspring alike)."""
    existing = getattr(agent, "personality", None)
    if existing is not None:
        return existing
    return attach_personality(agent, seed, registry=registry)


def attach_personalities(model: Any,
                         registry: TraitRegistry | None = None) -> int:
    """Attach personalities to every current agent of a model.
    Returns how many were attached."""
    attached = 0
    for agent in model.agents:
        if ensure_personality(agent, model.seed, registry=registry):
            attached += 1
    return attached


def personality_adjusted_rules(rules: list, agent: Any,
                               in_place: bool = False) -> list:
    """Scale each rule's preference by the agent's personality utility
    modifier. Returns the original list unchanged when the agent has
    no personality (parity path). Preference is clamped to the
    BehaviorRule 0..1 field bound; instinct behaviours get modifier
    exactly 1.0 from the modifier itself."""
    individual = getattr(agent, "personality", None)
    if individual is None:
        return rules
    state = getattr(agent, "state", None)
    physiology = None
    if state is not None:
        physiology = {"energy": getattr(state, "energy", 1.0),
                      "injury": getattr(state, "injury", 0.0)}
    adjusted = []
    for rule in rules:
        modifier = personality_utility_modifier(
            individual, rule.behavior, physiology=physiology)["modifier"]
        if modifier == 1.0:
            adjusted.append(rule)
        elif in_place:
            # Caller owns fresh per-tick rule copies (genome-effects
            # path): mutate instead of copying (budget audit).
            rule.preference = max(0.0, min(1.0,
                                           rule.preference * modifier))
            adjusted.append(rule)
        else:
            adjusted.append(rule.model_copy(update={
                "preference": max(0.0, min(1.0,
                                           rule.preference * modifier))}))
    return adjusted
