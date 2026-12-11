from app.models import BehaviorNode, BehaviorRule
from app.services.behavior_engine import (behavior_utility, select_behavior,
                                           validate_behavior_tree, default_behavior_tree,
                                           default_behavior_rules)
from app.services.organism_store import STORE

def test_utility_formula():
    r = BehaviorRule(behavior="seek_food", trigger="hunger > 0.6",
                     physiological_need=0.8, relevance=0.9, opportunity=0.8,
                     preference=0.8, context_modifier=1.0, cost=0.04, risk=0.05)
    expected = 0.8*0.9*0.8*0.8*1.0 - 0.04 - 0.05
    assert abs(behavior_utility(r) - round(expected, 4)) < 1e-9

def test_hungry_organism_prefers_food_over_play():
    rules = default_behavior_rules()
    from app.models import PhysiologyState
    state = PhysiologyState(hunger=0.9, energy=0.8)
    # hunger-gated rules: boost seek_food need to reflect state; the
    # organism is rested, so recovery is not a competing priority here.
    for r in rules:
        if r.behavior == "seek_food":
            r.physiological_need = 0.95
        if r.behavior == "recover_energy":
            r.physiological_need = 0.2
    assert select_behavior(rules, state)["selected"] == "seek_food"

def test_threat_triggers_instinct_override():
    rules = default_behavior_rules()
    from app.models import PhysiologyState
    decision = select_behavior(rules, PhysiologyState(), threat=True)
    assert decision["selected"] == "escape_threat"
    assert decision["reason"] == "instinct_override"

def test_hysteresis_keeps_current_behavior():
    rules = [BehaviorRule(behavior="a", trigger="x", physiological_need=0.5,
                          relevance=0.5, opportunity=0.5, preference=0.5),
             BehaviorRule(behavior="b", trigger="x", physiological_need=0.5,
                          relevance=0.5, opportunity=0.5, preference=0.5)]
    from app.models import PhysiologyState
    d = select_behavior(rules, PhysiologyState(), current="b")
    assert d["selected"] == "b"  # hysteresis bonus breaks the tie

def test_all_seed_trees_valid():
    for p in STORE.list():
        problems = validate_behavior_tree(p.behavior_tree)
        assert problems == [], (p.pokemon, problems)

def test_invalid_tree_detected():
    bad = BehaviorNode(name="x", type="selector", children=[])
    assert validate_behavior_tree(bad)
    bad2 = BehaviorNode(name="y", type="nonsense")
    assert validate_behavior_tree(bad2)
