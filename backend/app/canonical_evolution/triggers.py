"""Evolution triggers as DATA (M3 Part B, triggers.py).

Every trigger kind is a data record: its canonical name, the
game generation that introduced it, the fields a PokéAPI
evolution_details entry may carry for it, and how those fields
are checked against a trigger context. No trigger logic lives in
code paths that could be mistaken for biology: a trigger is a
canonical (fictional) game rule, classified canonical_fictional_
data, and is evaluated only as a gate on an individual evolution
event.

Context fields (supplied by the caller — a run config, the API,
or the Studio): level, happiness, affection, item, held_item,
known_move, known_move_type, time_of_day, location, gender,
traded, trade_species, needs_overworld_rain, relative_physical_
stats, party_species, party_type, turn_upside_down,
near_special_rock, region.
"""
from __future__ import annotations

from typing import Any

# Trigger kind -> {introduced_generation, fields checked}.
# "introduced_generation" is the game generation (I-IX) that first
# used the trigger — a versioning fact from the canonical data,
# used to label which games a trigger belongs to.
TRIGGER_CATALOG: dict[str, dict[str, Any]] = {
    "level-up": {
        "introduced_generation": 1,
        "description": "Level up while all listed conditions hold.",
        "fields": ["min_level", "min_happiness", "min_affection",
                   "time_of_day", "location", "known_move",
                   "known_move_type", "gender", "held_item",
                   "min_beauty", "needs_overworld_rain",
                   "relative_physical_stats", "party_species",
                   "party_type", "turn_upside_down",
                   "near_special_rock"],
        "classification": "canonical_fictional_data"},
    "use-item": {
        "introduced_generation": 1,
        "description": "Use an evolution stone / item on the organism.",
        "fields": ["item"],
        "classification": "canonical_fictional_data"},
    "trade": {
        "introduced_generation": 1,
        "description": "Traded to another trainer (optionally holding an item).",
        "fields": ["held_item", "trade_species"],
        "classification": "canonical_fictional_data"},
    "shed": {
        "introduced_generation": 3,
        "description": "Shedinja: a spare party slot + Poke Ball on evolution.",
        "fields": [],
        "classification": "canonical_fictional_data"},
    "three-critical-hits": {
        "introduced_generation": 8,
        "description": "Land three critical hits in one battle.",
        "fields": [],
        "classification": "canonical_fictional_data"},
    "take-damage": {
        "introduced_generation": 8,
        "description": "Take a threshold of damage in battle.",
        "fields": [],
        "classification": "canonical_fictional_data"},
    "spin": {
        "introduced_generation": 8,
        "description": "Spin the control stick (Galarian Yamask).",
        "fields": [],
        "classification": "canonical_fictional_data"},
    "tower-of-darkness": {
        "introduced_generation": 8,
        "description": "Clear the Tower of Darkness.",
        "fields": [],
        "classification": "canonical_fictional_data"},
    "tower-of-waters": {
        "introduced_generation": 8,
        "description": "Clear the Tower of Waters.",
        "fields": [],
        "classification": "canonical_fictional_data"},
    "agile-style-move": {
        "introduced_generation": 8,
        "description": "Use a move in agile style (Legends: Arceus).",
        "fields": ["known_move"],
        "classification": "canonical_fictional_data"},
    "strong-style-move": {
        "introduced_generation": 8,
        "description": "Use a move in strong style (Legends: Arceus).",
        "fields": ["known_move"],
        "classification": "canonical_fictional_data"},
    "recoil-damage": {
        "introduced_generation": 9,
        "description": "Take recoil damage (Paldea).",
        "fields": [],
        "classification": "canonical_fictional_data"},
}


def _name(value: Any) -> str | None:
    if isinstance(value, dict):
        return value.get("name")
    return value if isinstance(value, str) else None


def parse_detail(raw: dict[str, Any]) -> dict[str, Any]:
    """Parse one raw PokéAPI evolution_details entry into the
    canonical trigger record this module evaluates."""
    trigger = _name(raw.get("trigger")) or "unknown"
    detail: dict[str, Any] = {
        "trigger": trigger,
        "version_group": _name(raw.get("version_group")),
        "is_default": bool(raw.get("is_default", False)),
        "classification": "canonical_fictional_data"}
    for field in ("min_level", "min_happiness", "min_affection",
                  "min_beauty", "time_of_day", "gender",
                  "needs_overworld_rain", "relative_physical_stats",
                  "turn_upside_down", "near_special_rock"):
        if raw.get(field) not in (None, "", False):
            detail[field] = raw[field]
    for field in ("item", "held_item", "known_move", "known_move_type",
                  "location", "party_species", "party_type",
                  "trade_species", "region", "required_pokemon_form",
                  "evolved_pokemon_form"):
        name = _name(raw.get(field))
        if name:
            detail[field] = name
    return detail


def _check_field(detail: dict[str, Any], context: dict[str, Any],
                 field: str) -> tuple[bool, str]:
    """One field of a trigger detail against the context.
    Returns (satisfied, reason). A field the detail does not
    carry is not checked."""
    if field not in detail:
        return True, ""
    want = detail[field]
    if field == "min_level":
        have = context.get("level")
        if have is None:
            return False, "level not supplied (needs min_level %s)" % want
        return (have >= want,
                "" if have >= want else f"level {have} < min_level {want}")
    if field == "min_happiness":
        have = context.get("happiness")
        if have is None:
            return False, "happiness not supplied (needs >= %s)" % want
        return (have >= want,
                "" if have >= want else f"happiness {have} < {want}")
    if field == "min_affection":
        have = context.get("affection")
        if have is None:
            return False, "affection not supplied (needs >= %s)" % want
        return (have >= want,
                "" if have >= want else f"affection {have} < {want}")
    if field == "min_beauty":
        have = context.get("beauty")
        if have is None:
            return False, "beauty not supplied (needs >= %s)" % want
        return (have >= want,
                "" if have >= want else f"beauty {have} < {want}")
    if field in ("time_of_day", "gender", "location", "region",
                 "known_move", "known_move_type", "party_species",
                 "party_type", "trade_species"):
        have = context.get(field)
        if have is None:
            return False, f"{field} not supplied (needs {want})"
        ok = str(have).lower() == str(want).lower()
        return ok, "" if ok else f"{field} {have} != {want}"
    if field in ("item", "held_item"):
        have = context.get(field)
        if have is None:
            return False, f"{field} not supplied (needs {want})"
        ok = str(have).lower() == str(want).lower()
        return ok, "" if ok else f"{field} {have} != {want}"
    if field in ("needs_overworld_rain", "turn_upside_down",
                 "near_special_rock"):
        have = context.get(field, False)
        ok = bool(have) == bool(want)
        return ok, "" if ok else f"{field} required"
    if field == "relative_physical_stats":
        # -1: Attack < Defense; 0: equal; 1: Attack > Defense.
        have = context.get(field)
        if have is None:
            return False, "relative_physical_stats not supplied"
        ok = int(have) == int(want)
        return ok, "" if ok else f"relative_physical_stats {have} != {want}"
    return True, ""


def trigger_satisfied(detail: dict[str, Any],
                      context: dict[str, Any]) -> tuple[bool, list[str]]:
    """Evaluate one parsed trigger detail against a context.
    Unknown trigger kinds never satisfy (they are reported, not
    silently allowed). Returns (satisfied, reasons)."""
    trigger = detail.get("trigger", "unknown")
    catalog = TRIGGER_CATALOG.get(trigger)
    if catalog is None:
        return False, [f"unsupported trigger kind: {trigger}"]
    # The context must name the trigger it is invoking (or the
    # trigger must be the detail's own kind when the context is
    # trigger-agnostic, e.g. a level number alone).
    ctx_trigger = context.get("trigger")
    if ctx_trigger is not None and str(ctx_trigger).lower() != trigger:
        return False, [f"context trigger {ctx_trigger} != {trigger}"]
    reasons: list[str] = []
    for field in catalog["fields"]:
        ok, reason = _check_field(detail, context, field)
        if not ok:
            reasons.append(reason)
    return (not reasons), reasons


def trigger_catalog() -> dict[str, dict[str, Any]]:
    return TRIGGER_CATALOG
