"""MoveForge validation — coverage and interpretation completeness."""
from __future__ import annotations

from . import registry
from .effects import cost_model
from .interpreter import interpret


def validate() -> dict:
    cov = registry.coverage()
    moves = registry.all_moves()
    uninterpreted, uncosted, no_anim, evidence = [], [], [], {}
    for mv in moves:
        i = interpret(mv)
        evidence[i["evidence_class"]] = evidence.get(i["evidence_class"], 0) + 1
        if not i["mechanics"] or not i["biological_interpretation"]:
            uninterpreted.append(mv["name"])
        if not i["animation"]["semantic_state"] or not i["effect"]["kind"]:
            no_anim.append(mv["name"])
        if cost_model(mv)["energy"] <= 0:
            uncosted.append(mv["name"])
    checks = {
        "all_151_have_pools": cov["species_with_pools"] == 151,
        "every_move_interpreted": not uninterpreted,
        "every_move_has_animation_and_effect": not no_anim,
        "every_move_has_cost": not uncosted,
    }
    return {"ok": all(checks.values()), "checks": checks, "coverage": cov,
            "evidence_classes": evidence,
            "uninterpreted": uninterpreted, "no_animation": no_anim,
            "uncosted": uncosted}
