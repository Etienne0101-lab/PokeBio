"""Development and Life-Cycle Engine (Milestone 1, Engine C).

Fertilization -> embryonic development -> incubation -> hatching /
birth -> juvenile development -> subadult -> maturation -> adult ->
senescence -> death. Stages are configurable per reproductive
strategy (oviparous eggs incubate; viviparous young gestate;
budding/spore strategies skip the egg).

FIXES the v1.1 honest limit: juveniles spawn at adult physiology.
Stage scaling is a MULTIPLIER on the existing physiology engine's
parameters and state — never a special-case code path in behavior
or simulation. A juvenile is the same organism with scaled
physiology; it grows into adult values as its stage advances.
"""
from __future__ import annotations

import random
from typing import Any

from ..models import PhysiologyParams, PhysiologyState
from .models import DevelopmentRecord
from .seed_data import get_species_row

STAGES = ["fertilization", "embryonic", "incubation", "hatching",
          "juvenile", "subadult", "adult", "senescent"]

# Stage -> multipliers on the adult PhysiologyParams. Analytical,
# documented in docs/EVOLUTION_M1.md. A juvenile is slower, burns
# more basal energy (growth), tolerates less thermal deviation, and
# recovers more slowly; a senescent adult is slower and recovers
# poorly. Embryos/eggs do not move at all.
STAGE_SCALARS: dict[str, dict[str, float]] = {
    "fertilization": {"max_speed_ms": 0.0, "basal_metabolic_cost": 0.5,
                      "temp_tolerance_c": 0.4, "recovery_rate": 0.5,
                      "activity_cost": 0.0},
    "embryonic": {"max_speed_ms": 0.0, "basal_metabolic_cost": 0.5,
                  "temp_tolerance_c": 0.4, "recovery_rate": 0.5,
                  "activity_cost": 0.0},
    "incubation": {"max_speed_ms": 0.0, "basal_metabolic_cost": 0.5,
                   "temp_tolerance_c": 0.4, "recovery_rate": 0.5,
                   "activity_cost": 0.0},
    "hatching": {"max_speed_ms": 0.1, "basal_metabolic_cost": 1.2,
                 "temp_tolerance_c": 0.5, "recovery_rate": 0.6,
                 "activity_cost": 0.5},
    "juvenile": {"max_speed_ms": 0.35, "basal_metabolic_cost": 1.4,
                 "temp_tolerance_c": 0.6, "recovery_rate": 0.7,
                 "activity_cost": 0.8},
    "subadult": {"max_speed_ms": 0.7, "basal_metabolic_cost": 1.15,
                 "temp_tolerance_c": 0.85, "recovery_rate": 0.9,
                 "activity_cost": 0.9},
    "adult": {"max_speed_ms": 1.0, "basal_metabolic_cost": 1.0,
              "temp_tolerance_c": 1.0, "recovery_rate": 1.0,
              "activity_cost": 1.0},
    "senescent": {"max_speed_ms": 0.6, "basal_metabolic_cost": 1.2,
                  "temp_tolerance_c": 0.8, "recovery_rate": 0.5,
                  "activity_cost": 0.9},
}

# Juvenile starting physiology (0..1 state): dependent, hungry,
# socially needy, no reproductive drive. Set at hatching.
JUVENILE_STATE = {"energy": 0.6, "hunger": 0.5, "hydration": 0.7,
                  "fatigue": 0.3, "stress": 0.2, "injury": 0.0,
                  "social_need": 0.7, "reproductive_drive": 0.0}

EMBRYONIC_TICKS = 10
SUBADULT_TICKS = 10


def stage_scalars(stage: str) -> dict[str, float]:
    return dict(STAGE_SCALARS.get(stage, STAGE_SCALARS["adult"]))


def apply_stage_scaling(params: PhysiologyParams, stage: str) -> PhysiologyParams:
    """Adult params x stage multipliers -> stage params.

    Pure function: the same adult profile yields the same juvenile
    profile every time, so stage scaling is deterministic and testable.
    """
    s = stage_scalars(stage)
    return PhysiologyParams(
        basal_metabolic_cost=params.basal_metabolic_cost * s["basal_metabolic_cost"],
        activity_cost=params.activity_cost * s["activity_cost"],
        specialized_organ_cost=params.specialized_organ_cost,
        preferred_temp_c=params.preferred_temp_c,
        temp_tolerance_c=params.temp_tolerance_c * s["temp_tolerance_c"],
        water_loss_rate=params.water_loss_rate,
        recovery_rate=params.recovery_rate * s["recovery_rate"],
        max_speed_ms=params.max_speed_ms * s["max_speed_ms"],
    )


def juvenile_state(base: PhysiologyState) -> PhysiologyState:
    """Stage-scaled starting state for a hatched juvenile."""
    s = base.model_copy(deep=True)
    for key, value in JUVENILE_STATE.items():
        setattr(s, key, value)
    s.temperature_c = base.temperature_c
    return s


def stage_plan(species: str) -> dict[str, Any]:
    """Per-strategy stage durations (ticks) for one species."""
    row = get_species_row(species)
    maturation = row.maturation_ticks if row else 60
    lifespan = row.lifespan_ticks if row else 3000
    incubation = row.incubation_ticks if row else 20
    return {"embryonic_ticks": EMBRYONIC_TICKS, "incubation_ticks": incubation,
            "maturation_ticks": maturation, "subadult_ticks": SUBADULT_TICKS,
            "lifespan_ticks": lifespan,
            "senescence_start": int(lifespan * 0.9)}


def new_development(offspring_id: str, species: str, parents: list[str],
                    lineage_id: str, seed: int, sex: str) -> DevelopmentRecord:
    return DevelopmentRecord(offspring_id=offspring_id, species=species,
                             stage="fertilization", parents=list(parents),
                             lineage_id=lineage_id, seed=seed, sex=sex,
                             events=[{"stage": "fertilization", "step": 0,
                                      "note": "fertilization / reproductive initiation"}])


def advance_development(rec: DevelopmentRecord, steps: int = 1) -> list[dict[str, Any]]:
    """Advance a development record by `steps` ticks.

    Pure stage machine: transitions fire on age thresholds only.
    Returns the events that fired (hatching, maturation, senescence).
    """
    plan = stage_plan(rec.species)
    events: list[dict[str, Any]] = []
    for _ in range(steps):
        rec.total_age_ticks += 1
        rec.stage_age_ticks += 1
        stage, note = None, None
        if rec.stage == "fertilization":
            stage, note = "embryonic", "embryonic development begins"
        elif rec.stage == "embryonic" and rec.stage_age_ticks >= plan["embryonic_ticks"]:
            stage, note = "incubation", "egg / gestation begins"
        elif rec.stage == "incubation" and rec.stage_age_ticks >= plan["incubation_ticks"]:
            stage, note = "hatching", "hatching / birth"
        elif rec.stage == "hatching":
            stage, note = "juvenile", "hatched — juvenile development"
        elif rec.stage == "juvenile" and rec.total_age_ticks >= plan["maturation_ticks"] - plan["subadult_ticks"]:
            stage, note = "subadult", "approaching maturity"
        elif rec.stage == "subadult" and rec.total_age_ticks >= plan["maturation_ticks"]:
            stage, note = "adult", "reproductive maturity reached"
        elif rec.stage == "adult" and rec.total_age_ticks >= plan["senescence_start"]:
            stage, note = "senescent", "senescence begins"
        if stage is not None:
            rec.stage = stage
            rec.stage_age_ticks = 0
            ev = {"stage": stage, "step": rec.total_age_ticks, "note": note}
            rec.events.append(ev)
            events.append(ev)
    return events


def is_active_stage(stage: str) -> bool:
    """Can the organism move / interact / forage in this stage?

    Eggs and embryos cannot. Everything from hatching onward can —
    with stage-scaled capability, not a special case.
    """
    return stage not in ("fertilization", "embryonic", "incubation")


def developmental_summary(rec: DevelopmentRecord) -> dict[str, Any]:
    plan = stage_plan(rec.species)
    return {"offspring_id": rec.offspring_id, "species": rec.species,
            "stage": rec.stage, "stage_age_ticks": rec.stage_age_ticks,
            "total_age_ticks": rec.total_age_ticks,
            "maturation_ticks": plan["maturation_ticks"],
            "lifespan_ticks": plan["lifespan_ticks"],
            "progress_to_maturity": round(
                min(1.0, rec.total_age_ticks / max(1, plan["maturation_ticks"])), 3),
            "stage_scalars": stage_scalars(rec.stage),
            "parents": rec.parents, "lineage_id": rec.lineage_id,
            "sex": rec.sex, "nest_site": rec.nest_site,
            "events": rec.events, "classification": rec.classification}
