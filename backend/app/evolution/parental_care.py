"""Parental Care Engine (Milestone 1).

Nesting, incubation, feeding, protection, and social learning.
Care is physiological and behavioral — it is NOT inheritance:

- Feeding transfers energy from parent to juvenile (the parent
  pays; energy is conserved, never created).
- Protection lowers the juvenile's stress / injury exposure while
  a parent is near.
- Social learning writes into `learned_weights`, a table kept
  strictly separate from the inherited policy genome: a juvenile
  learns a *tendency* (e.g. prefer seeking food near the nest)
  from watching a parent. Learned weights decay and never enter
  lineage recombination — learned behavior is not inherited
  (that distinction is Milestone 2's problem, and it is kept clean
  here on purpose).
"""
from __future__ import annotations

import random
from typing import Any, Optional

from ..models import PhysiologyState
from .models import ParentalCareRecord

FEED_ENERGY = 0.08       # energy transferred per feeding (parent pays it)
FEED_PARENT_COST = 0.08
PROTECTION_RADIUS = 15.0
LEARN_RATE = 0.05        # learned-weight gain per observed behavior
LEARN_DECAY = 0.99       # per-tick decay of learned weights


def select_nest_site(parent_species: str, nest_type: Optional[str],
                     shelter_zones: Optional[list[dict[str, Any]]] = None,
                     rng: Optional[random.Random] = None) -> dict[str, Any]:
    """Pick a nest site. Prefers a matching WorldForge shelter zone;
    falls back to the habitat's shelter level (deterministic)."""
    if shelter_zones:
        matches = [z for z in shelter_zones
                   if nest_type and nest_type.replace("_", " ") in str(z.get("kind", "")).replace("_", " ")]
        zone = (rng.choice(matches) if matches and rng else
                (matches[0] if matches else shelter_zones[0]))
        return {"kind": "world_zone", "zone": zone.get("kind", "shelter"),
                "nest_type": nest_type, "x": zone.get("x"), "z": zone.get("z"),
                "classification": "functional"}
    return {"kind": "habitat_shelter", "nest_type": nest_type,
            "x": 0.0, "z": 0.0, "classification": "functional"}


def new_care_record(offspring_id: str, parent_ids: list[str],
                    care_level: float) -> ParentalCareRecord:
    return ParentalCareRecord(offspring_id=offspring_id, parent_ids=list(parent_ids),
                              care_level=max(0.0, min(1.0, care_level)))


def tick_care(care: ParentalCareRecord, juvenile: PhysiologyState,
              parent_energy: float, parent_near: bool,
              parent_behavior: Optional[str] = None,
              rng: Optional[random.Random] = None) -> dict[str, Any]:
    """One tick of parental care. Returns what happened + the
    (mutated-in-place) juvenile state effects as a report dict.

    Feeding happens only when the parent is near, has energy to
    spare, and the juvenile is hungry — care is conditional, not
    automatic. Social learning happens when the juvenile observes
    the parent's behavior.
    """
    report: dict[str, Any] = {"fed": False, "protected": False,
                              "learned": None, "energy_transferred": 0.0}
    if not care.active:
        return report
    if parent_near and parent_energy > 0.4 and juvenile.hunger > 0.4:
        amount = FEED_ENERGY * care.care_level
        juvenile.energy = min(1.0, juvenile.energy + amount)
        juvenile.hunger = max(0.0, juvenile.hunger - amount)
        care.feedings += 1
        care.energy_transferred = round(care.energy_transferred + amount, 3)
        report["fed"] = True
        report["energy_transferred"] = round(amount, 3)
    if parent_near:
        juvenile.stress = max(0.0, juvenile.stress - 0.02 * care.care_level)
        care.protections += 1
        report["protected"] = True
    if parent_behavior:
        w = care.learned_weights.get(parent_behavior, 0.0)
        care.learned_weights[parent_behavior] = round(
            min(1.0, w + LEARN_RATE * care.care_level), 3)
        report["learned"] = parent_behavior
    # Learned weights decay — learning is maintained by observation,
    # not permanently stamped in.
    for key in list(care.learned_weights):
        care.learned_weights[key] = round(care.learned_weights[key] * LEARN_DECAY, 3)
    return report


def care_effect_on_survival(with_care_energy: float, without_care_energy: float) -> dict[str, Any]:
    """Measured comparison helper (used by tests and the Studio):
    the same juvenile, same ticks, with vs without care."""
    return {"with_care_energy": round(with_care_energy, 3),
            "without_care_energy": round(without_care_energy, 3),
            "care_advantage": round(with_care_energy - without_care_energy, 3),
            "classification": "speculative"}
