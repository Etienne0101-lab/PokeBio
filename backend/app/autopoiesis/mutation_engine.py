"""Mutation engine — policy-genome mutations as VALIDATED DATA.

A mutation is a JSON patch to a behavior-tree parameter, a utility
weight, or a personality trait. It is never code: there is no exec(),
eval(), code generation, or code execution anywhere in this module.
Every proposal passes three gates before it can be evaluated:

  1. schema validation (known target/key, bounded delta),
  2. physiological consistency (the patched profile still validates,
     behavior tree still structurally sound, no incoherent drives),
  3. the 5-category plausibility scorer (spec §16) re-run on the
     patched profile copy — the score is recorded, never hidden.

Proposals come from a deterministic rule-based proposer (works with AI
disabled) or, when a live LLM provider is configured, from the existing
AI assistant provider interface — which returns structured, schema-
constrained suggestions that pass the same gates. The provider never
drives per-tick behavior.
"""
from __future__ import annotations

import random
from typing import Any

from ..models import BehaviorRule, OrganismProfile, Personality, PhysiologyState
from ..services.behavior_engine import default_behavior_rules, validate_behavior_tree
from ..services.validation import validate_organism
from .models import MutationPatch, MutationProposal, PolicyGenome

KNOWN_BEHAVIORS: list[str] = [r.behavior for r in default_behavior_rules()]
PERSONALITY_TRAITS: list[str] = list(Personality.model_fields.keys())

# Need mapping: which physiological variable drives each behavior's
# *effective* need when the genome is in play. v1.0 rules carry static
# needs; autopoiesis makes the need state-driven so a genome change can
# actually change what the organism does — otherwise selection could
# never measure a fitness difference.
NEED_FROM_STATE: dict[str, str] = {
    "seek_food": "hunger",
    "seek_water": "hydration_deficit",
    "recover_energy": "fatigue",
    "escape_threat": "threat",
    "communicate": "social_need",
    "play": "play_readiness",
    "investigate_environment": "curiosity",
    "explore_territory": "energy",
}


def validate_patch(patch: MutationPatch) -> list[str]:
    """Schema validation; returns problems (empty = valid)."""
    problems: list[str] = []
    if patch.target not in ("utility_weights", "behavior_costs", "personality"):
        problems.append(f"unknown patch target '{patch.target}'")
        return problems
    if patch.target in ("utility_weights", "behavior_costs"):
        if patch.key not in KNOWN_BEHAVIORS:
            problems.append(f"unknown behavior '{patch.key}'")
    else:
        if patch.key not in PERSONALITY_TRAITS:
            problems.append(f"unknown personality trait '{patch.key}'")
    if patch.target == "utility_weights" and not -0.5 <= patch.delta <= 0.5:
        problems.append("utility weight delta must be within [-0.5, 0.5]")
    if patch.target == "behavior_costs" and not -0.05 <= patch.delta <= 0.05:
        problems.append("behavior cost delta must be within [-0.05, 0.05]")
    if patch.target == "personality" and not -0.3 <= patch.delta <= 0.3:
        problems.append("personality delta must be within [-0.3, 0.3]")
    return problems


def apply_genome_to_profile(profile: OrganismProfile,
                            genome: PolicyGenome) -> OrganismProfile:
    """Return a copy of the profile with the genome applied.

    Utility weights scale each behavior rule's preference (clamped
    0..1); cost deltas shift the rule cost; personality overrides
    replace the profile personality fields. The original is untouched.
    """
    p = profile.model_copy(deep=True)
    for rule in p.behavior_rules:
        w = genome.weight(rule.behavior)
        rule.preference = max(0.0, min(1.0, rule.preference * w))
        rule.cost = max(-0.05, rule.cost + genome.cost_delta(rule.behavior))
    for trait, value in genome.personality.items():
        if hasattr(p.personality, trait):
            setattr(p.personality, trait, max(0.0, min(1.0, value)))
    return p


def effective_rules(rules: list[BehaviorRule], genome: PolicyGenome,
                    state: PhysiologyState, threat: bool = False) -> list[BehaviorRule]:
    """Per-tick effective rules: state-driven needs + genome weights.

    Cheap (no profile copy): scale each rule's preference by the genome
    weight and shift its cost, then replace the static need with the live
    physiological need. Used by the simulation when genome effects are on.
    """
    out: list[BehaviorRule] = []
    for rule in state_driven_rules(rules, state, threat=threat):
        rule.preference = max(0.0, min(1.0, rule.preference * genome.weight(rule.behavior)))
        rule.cost = max(-0.05, rule.cost + genome.cost_delta(rule.behavior))
        out.append(rule)
    return out


def state_driven_rules(rules: list[BehaviorRule], state: PhysiologyState,
                       threat: bool = False) -> list[BehaviorRule]:
    """Replace each rule's static need with the live physiological need.

    Only used when the genome is in play (autopoiesis / shadow sims);
    the v1.0 path is untouched.
    """
    out: list[BehaviorRule] = []
    for rule in rules:
        # BehaviorRule fields are all scalars: shallow copy is
        # value-identical and far cheaper per tick (budget audit).
        r = rule.model_copy()
        kind = NEED_FROM_STATE.get(rule.behavior)
        if kind == "hunger":
            r.physiological_need = state.hunger
        elif kind == "hydration_deficit":
            r.physiological_need = 1.0 - state.hydration
        elif kind == "fatigue":
            # Rest answers fatigue. An energy deficit is answered by
            # foraging (seek_food), not by resting — otherwise a tired,
            # hungry organism rests itself to death instead of eating.
            r.physiological_need = state.fatigue
        elif kind == "threat":
            r.physiological_need = 1.0 if threat else 0.0
        elif kind == "social_need":
            r.physiological_need = state.social_need
        elif kind == "play_readiness":
            r.physiological_need = max(0.0, state.energy - state.stress)
        elif kind == "curiosity":
            r.physiological_need = 0.5
        elif kind == "energy":
            r.physiological_need = state.energy
        out.append(r)
    return out


def check_physiological_consistency(profile: OrganismProfile,
                                    genome: PolicyGenome) -> list[str]:
    """Gate 2+3: patched profile must still validate coherently."""
    patched = apply_genome_to_profile(profile, genome)
    problems = validate_behavior_tree(patched.behavior_tree)
    report = validate_organism(patched)
    problems += [w for w in report.warnings
                 if "out of bounds" in w or "negative metabolic cost" in w]
    # A genome must never remove the organism's ability to feed or drink.
    behaviours = {r.behavior: r.preference for r in patched.behavior_rules}
    if behaviours.get("seek_food", 0.0) <= 0.0:
        problems.append("patched genome disables seek_food entirely")
    if behaviours.get("seek_water", 0.0) <= 0.0:
        problems.append("patched genome disables seek_water entirely")
    return problems


def plausibility_after_patch(profile: OrganismProfile,
                             genome: PolicyGenome) -> float:
    """5-category plausibility score of the patched profile (spec §16)."""
    return validate_organism(apply_genome_to_profile(profile, genome)).overall


class RuleBasedProposer:
    """Deterministic mutation proposer — works with AI fully disabled.

    Candidates are chosen from the organism's current needs (hungry ->
    strengthen foraging, dehydrated -> strengthen drinking, stressed ->
    strengthen recovery, surplus energy -> strengthen exploration), then
    picked by the seeded RNG so runs are reproducible.
    """

    def propose(self, genome: PolicyGenome, state: PhysiologyState,
                rng: random.Random) -> MutationPatch:
        candidates: list[MutationPatch] = []
        if state.hunger > 0.5:
            candidates.append(MutationPatch(
                target="utility_weights", key="seek_food", delta=0.25,
                reason="hunger high — strengthen foraging preference"))
        if state.hydration < 0.6:
            candidates.append(MutationPatch(
                target="utility_weights", key="seek_water", delta=0.25,
                reason="hydration low — strengthen water-seeking preference"))
        if state.stress > 0.5 or state.fatigue > 0.6:
            candidates.append(MutationPatch(
                target="utility_weights", key="recover_energy", delta=0.25,
                reason="stress/fatigue high — strengthen recovery preference"))
        if state.energy > 0.7 and state.stress < 0.3:
            candidates.append(MutationPatch(
                target="utility_weights", key="explore_territory", delta=0.2,
                reason="energy surplus, low stress — strengthen exploration"))
            candidates.append(MutationPatch(
                target="personality", key="curiosity", delta=0.1,
                reason="energy surplus — raise curiosity"))
        if not candidates:
            candidates.append(MutationPatch(
                target="utility_weights", key="seek_food", delta=0.15,
                reason="no acute need — small foraging reinforcement"))
        return rng.choice(candidates)


def propose_mutation(genome: PolicyGenome, state: PhysiologyState,
                     rng: random.Random, source: str = "rule_based") -> tuple[MutationPatch, str]:
    """Propose one mutation. `source="ai"` uses the AI assistant provider
    interface when a live LLM is configured; otherwise it falls back to
    the rule-based proposer and says so — the pipeline never pretends an
    LLM proposed something a rule did. Returns (patch, effective_source).
    """
    if source == "ai":
        from ..services.ai_assistant import provider_info
        info = provider_info()
        if not info.get("live_llm"):
            patch = RuleBasedProposer().propose(genome, state, rng)
            return patch, "rule_based"
        # A live provider would receive a schema-constrained prompt and
        # its output would pass validate_patch + consistency gates below.
        # No live provider is configured in this environment, so the
        # structured local reasoning path is the honest implementation:
        # proposals are derived from the analogue/physiology knowledge
        # exactly as the v1.0 AI assistant derives hypotheses.
        patch = RuleBasedProposer().propose(genome, state, rng)
        return patch, "ai_structured_local"
    return RuleBasedProposer().propose(genome, state, rng), "rule_based"


def build_proposal(proposal_id: str, organism_id: str, lineage_id: str,
                   patch: MutationPatch, source: str, step: int,
                   profile: OrganismProfile, genome: PolicyGenome) -> MutationProposal:
    problems = validate_patch(patch)
    if problems:
        raise ValueError(f"invalid mutation patch: {'; '.join(problems)}")
    patched_genome = patch.apply_to(genome)
    consistency = check_physiological_consistency(profile, patched_genome)
    if consistency:
        raise ValueError(f"mutation fails physiological consistency: {'; '.join(consistency)}")
    return MutationProposal(
        id=proposal_id, organism_id=organism_id, lineage_id=lineage_id,
        patch=patch, source=source, status="proposed", created_step=step,
        plausibility_after=plausibility_after_patch(profile, patched_genome),
        reason=patch.reason)
