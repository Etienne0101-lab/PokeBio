"""Behavior engine (spec §9).

Utility:  U = Need x Relevance x Opportunity x Preference x Context
              - Cost - Risk
Hysteresis: the current behavior keeps a bonus so the organism does not
flicker between near-equal options. Instincts (startle / escape) bypass
utility evaluation and fire immediately when their trigger holds.
"""
from __future__ import annotations

from typing import Any

from ..models import BehaviorNode, BehaviorRule, PhysiologyState

HYSTERESIS_BONUS = 0.08
INSTINCTS = ("escape_threat", "startle", "seek_water", "seek_shelter")


def behavior_utility(rule: BehaviorRule) -> float:
    """Spec §9.2 utility function."""
    u = (rule.physiological_need * rule.relevance * rule.opportunity
         * rule.preference * rule.context_modifier
         - rule.cost - rule.risk)
    return round(u, 4)


def select_behavior(rules: list[BehaviorRule], state: PhysiologyState,
                    current: str | None = None,
                    threat: bool = False) -> dict[str, Any]:
    """Instinct-first, then utility selection with hysteresis."""
    scored = []
    for rule in rules:
        # Instinct gating: escape_threat is only eligible when a threat is
        # actually present; otherwise it would dominate every decision.
        if rule.behavior == "escape_threat" and not threat:
            continue
        u = behavior_utility(rule)
        if current is not None and rule.behavior == current:
            u += HYSTERESIS_BONUS
        scored.append({"behavior": rule.behavior, "utility": round(u, 4),
                       "trigger": rule.trigger})
    scored.sort(key=lambda d: d["utility"], reverse=True)

    # Instinct override: a present threat forces escape regardless of utility.
    if threat:
        escape = next((s for s in scored if s["behavior"] == "escape_threat"), None)
        if escape is not None:
            return {"selected": "escape_threat", "reason": "instinct_override",
                    "utility": escape["utility"], "ranked": scored}
    top = scored[0] if scored else {"behavior": "rest", "utility": 0.0}
    return {"selected": top["behavior"], "reason": "utility_max",
            "utility": top["utility"], "ranked": scored}


def validate_behavior_tree(node: BehaviorNode, depth: int = 0) -> list[str]:
    """Structural validation; returns a list of problems (empty = valid)."""
    problems: list[str] = []
    if depth > 10:
        return ["behavior tree exceeds maximum depth 10"]
    allowed = {"selector", "priority_selector", "utility_selector",
               "action", "condition", "sequence"}
    if node.type not in allowed:
        problems.append(f"node '{node.name}' has unknown type '{node.type}'")
    if node.type in ("selector", "priority_selector", "utility_selector", "sequence") \
            and not node.children:
        problems.append(f"composite node '{node.name}' has no children")
    if node.type in ("action", "condition") and node.children:
        problems.append(f"leaf node '{node.name}' must not have children")
    if node.energy_cost < -0.1 or node.duration_s < 0:
        # A small negative cost is legitimate: resting recovers energy.
        problems.append(f"node '{node.name}' has negative cost/duration")
    for child in node.children:
        problems += validate_behavior_tree(child, depth + 1)
    return problems


def default_behavior_tree(species: str) -> BehaviorNode:
    """Generic physiology-first tree; species generators specialise it."""
    return BehaviorNode(
        name="root", type="selector", children=[
            BehaviorNode(name="survival", type="priority_selector", children=[
                BehaviorNode(name="escape_threat", type="action",
                             description="Flee a detected threat",
                             energy_cost=0.08, duration_s=5.0),
                BehaviorNode(name="seek_water", type="action",
                             description="Move to water when dehydrated",
                             energy_cost=0.03, duration_s=20.0),
                BehaviorNode(name="seek_food", type="action",
                             description="Forage when hungry",
                             energy_cost=0.04, duration_s=30.0),
                BehaviorNode(name="recover_energy", type="action",
                             description="Rest and recover",
                             energy_cost=-0.02, duration_s=60.0),
            ]),
            BehaviorNode(name="social", type="utility_selector", children=[
                BehaviorNode(name="communicate", type="action",
                             description="Signal to conspecifics",
                             energy_cost=0.01, duration_s=5.0),
                BehaviorNode(name="play", type="action",
                             description="Social play",
                             energy_cost=0.03, duration_s=30.0),
            ]),
            BehaviorNode(name="exploration", type="utility_selector", children=[
                BehaviorNode(name="investigate_environment", type="action",
                             description="Investigate novel stimuli",
                             energy_cost=0.02, duration_s=15.0),
                BehaviorNode(name="explore_territory", type="action",
                             description="Patrol home range",
                             energy_cost=0.05, duration_s=60.0),
            ]),
        ])


def default_behavior_rules() -> list[BehaviorRule]:
    return [
        BehaviorRule(behavior="escape_threat", trigger="threat_detected",
                     physiological_need=1.0, relevance=1.0, opportunity=0.9,
                     preference=0.9, cost=0.08, risk=0.0),
        BehaviorRule(behavior="seek_water", trigger="hydration < 0.4",
                     physiological_need=0.9, relevance=0.9, opportunity=0.7,
                     preference=0.7, cost=0.03, risk=0.05),
        BehaviorRule(behavior="seek_food", trigger="hunger > 0.6",
                     physiological_need=0.85, relevance=0.9, opportunity=0.8,
                     preference=0.8, cost=0.04, risk=0.05),
        BehaviorRule(behavior="recover_energy", trigger="energy < 0.3 or fatigue > 0.7",
                     physiological_need=0.9, relevance=0.85, opportunity=0.9,
                     preference=0.7, cost=-0.02, risk=0.02),
        BehaviorRule(behavior="communicate", trigger="social_need > 0.6",
                     physiological_need=0.5, relevance=0.7, opportunity=0.8,
                     preference=0.6, cost=0.01, risk=0.01),
        BehaviorRule(behavior="play", trigger="energy > 0.7 and stress < 0.3",
                     physiological_need=0.3, relevance=0.5, opportunity=0.7,
                     preference=0.6, cost=0.03, risk=0.02),
        BehaviorRule(behavior="investigate_environment", trigger="novel_stimulus",
                     physiological_need=0.4, relevance=0.6, opportunity=0.7,
                     preference=0.6, cost=0.02, risk=0.05),
        BehaviorRule(behavior="explore_territory", trigger="energy > 0.6",
                     physiological_need=0.4, relevance=0.6, opportunity=0.8,
                     preference=0.6, cost=0.05, risk=0.05),
    ]
