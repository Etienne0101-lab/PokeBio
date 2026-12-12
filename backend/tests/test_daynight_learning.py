"""PPIL 1.3: day/night cycle, tick-by-tick learning, sim inheritance.

Stephen's directive (2026-12-12): personalities learn tick by tick and
inherit from sim parents; automated waking routines from day/night
schedules; fluid time-based transitions, ultra-efficient.
Parity gate: everything OFF = Living Forest 11/8/106 bit-identical.
"""
from collections import Counter

from app.personality.engines.generator import generate_individual
from app.personality.engines.tick_learning import (
    TickSignals, apply_tick_learning, learns_this_run)
from app.personality.memory.store import PersonalityMemory
from app.simulation.daynight import (
    CHRONOTYPES, DayNightCycle, SleepState, all_chronotypes,
    chronotype_distribution, chronotype_for, sleep_utility_factor)


# --- day/night engine -------------------------------------------------------
def test_phase_curve_fluid_and_continuous():
    cycle = DayNightCycle(cycle_ticks=240, start_hour=0)
    prev = cycle.phase_at(0)
    for tick in range(1, 481):
        cur = cycle.phase_at(tick)
        # No step changes: light/elevation move smoothly tick to tick.
        assert abs(cur["light_level"] - prev["light_level"]) < 0.05
        assert abs(cur["solar_elevation"]
                   - prev["solar_elevation"]) < 0.05
        weights = cur["phase_weights"]
        assert abs(sum(weights.values()) - 1.0) < 0.01
        assert cur["phase"] in ("dawn", "day", "dusk", "night")
        prev = cur
    # Noon is bright/day, midnight dark/night.
    noon = DayNightCycle(start_hour=12).phase_at(0)
    midnight = DayNightCycle(start_hour=0).phase_at(0)
    assert noon["phase"] == "day" and noon["light_level"] > 0.95
    assert midnight["phase"] == "night" and midnight["light_level"] < 0.05


def test_activity_curves_by_chronotype():
    cycle = DayNightCycle(cycle_ticks=240, start_hour=0)
    noon, midnight = 120, 0
    dawn, dusk = 60, 180
    assert cycle.activity_multiplier("diurnal", noon) > 0.9
    assert cycle.activity_multiplier("diurnal", midnight) < 0.2
    assert cycle.activity_multiplier("nocturnal", midnight) > 0.9
    assert cycle.activity_multiplier("nocturnal", noon) < 0.2
    assert cycle.activity_multiplier("crepuscular", dawn) > 0.9
    assert cycle.activity_multiplier("crepuscular", dusk) > 0.9
    assert cycle.activity_multiplier("crepuscular", noon) < 0.3
    for tick in (0, 60, 120, 180):
        assert 0.3 < cycle.activity_multiplier("cathemeral", tick) < 0.85
    # Accelerated cycles map onto the same fluid curve.
    fast = DayNightCycle(cycle_ticks=24, start_hour=0)
    assert abs(fast.light_level(12) - cycle.light_level(120)) < 0.02


def test_chronotype_coverage_151_and_spot_checks():
    table = all_chronotypes()
    assert len(table) == 151
    assert set(chronotype_distribution()) == set(CHRONOTYPES)
    assert sum(chronotype_distribution().values()) == 151
    expected = {"pikachu": "diurnal", "zubat": "nocturnal",
                "golbat": "nocturnal", "gastly": "nocturnal",
                "gengar": "nocturnal", "clefairy": "nocturnal",
                "oddish": "nocturnal", "meowth": "nocturnal",
                "venonat": "nocturnal", "paras": "crepuscular",
                "jigglypuff": "crepuscular", "abra": "cathemeral",
                "snorlax": "cathemeral", "eevee": "crepuscular"}
    for species, chronotype in expected.items():
        info = chronotype_for(species)
        assert info.chronotype == chronotype, (species, info)
        assert info.provenance in ("curated", "lexicon", "default")
        assert 0.0 < info.confidence <= 1.0
    assert chronotype_for("missingno").provenance == "default"


def test_waking_routine_transitions_fluid():
    cycle = DayNightCycle(cycle_ticks=240, start_hour=8)
    for chronotype, peak_hour in (("diurnal", 12), ("nocturnal", 0)):
        sleep = SleepState()
        states, wake = [], []
        for tick in range(480):  # 48h
            states.append(sleep.update(
                cycle.activity_multiplier(chronotype, tick)))
            wake.append(sleep.wakefulness)
        counts = Counter(states)
        assert counts["asleep"] > 40, (chronotype, counts)
        assert counts["active"] > 80, (chronotype, counts)
        assert counts["waking"] > 0 and counts["drowsy"] > 0
        # Fluid: wakefulness never jumps.
        assert max(abs(b - a) for a, b in zip(wake, wake[1:])) <= 0.061
        # Peak-hour activity: awake at chronotype peak.
        peak_tick = int(((peak_hour - 8) % 24) * 10) + 240
        assert states[peak_tick] in ("active", "waking")
    # Threat arouses a sleeping organism (instinct wins).
    sleep = SleepState(wakefulness=0.05, sleep_pressure=0.9)
    for _ in range(10):
        state = sleep.update(0.05, threat=True)
    assert state in ("waking", "active") and sleep.wakefulness > 0.4
    # Waking routine tendencies respond to personality.
    sleep = SleepState(wakefulness=0.4, state="waking")
    routine = sleep.waking_routine(
        {"curiosity": 0.95, "sociability": 0.1, "empathy": 0.1,
         "persistence": 0.5})
    assert routine["forage"] > routine["socialize"] > 0
    # Sleep utility: rest up / exertion down when drowsy.
    drowsy = SleepState(wakefulness=0.3, sleep_pressure=0.8,
                        state="drowsy")
    assert sleep_utility_factor("recover_energy", drowsy, 0.2) > 1.3
    assert sleep_utility_factor("seek_food", drowsy, 0.2) < 0.7


# --- tick-by-tick learning --------------------------------------------------
def test_tick_learning_bounded_deterministic():
    individual = generate_individual("pikachu", seed=11, index=0)
    traits_before = dict(individual.traits)
    disposition_before = dict(individual.disposition)
    memory = PersonalityMemory()
    for tick in range(120):
        summary = apply_tick_learning(
            individual,
            TickSignals(behavior="seek_food", fed=True, hungry=True,
                        social_ids=["pikachu_002"], explored=True,
                        activity_drive=0.9, phase="day"),
            tick=tick, memory=memory)
    # Disposition learned, core traits untouched, values bounded.
    assert individual.traits == traits_before
    assert individual.disposition["social_openness"] \
        > disposition_before["social_openness"]
    assert all(0.0 <= v <= 1.0 for v in individual.disposition.values())
    assert individual.attachments["pikachu_002"].familiarity > 0.5
    # Deterministic: replay reproduces exactly.
    replay = generate_individual("pikachu", seed=11, index=0)
    for tick in range(120):
        apply_tick_learning(
            replay,
            TickSignals(behavior="seek_food", fed=True, hungry=True,
                        social_ids=["pikachu_002"], explored=True,
                        activity_drive=0.9, phase="day"),
            tick=tick)
    assert replay.disposition == individual.disposition
    assert replay.emergent_traits == individual.emergent_traits


def test_tick_learning_threat_crystallizes_and_records():
    individual = generate_individual("caterpie", seed=3, index=1)
    memory = PersonalityMemory()
    crystallized = []
    for tick in range(200):
        summary = apply_tick_learning(
            individual,
            TickSignals(behavior="escape_threat", threat=True,
                        activity_drive=0.8, phase="day"),
            tick=tick, memory=memory)
        crystallized.extend(summary["crystallized"])
    assert individual.disposition["defensiveness"] > 0.7
    assert "defensively_reactive" in individual.emergent_traits
    assert crystallized
    # Significant events recorded to memory (persistence path).
    assert memory.experiences_for(individual.individual_id)


def test_learning_fraction_selection():
    ids = [f"pikachu_{i:03d}" for i in range(200)]
    assert all(learns_this_run(i, 1.0) for i in ids)
    assert not any(learns_this_run(i, 0.0) for i in ids)
    half = [i for i in ids if learns_this_run(i, 0.5)]
    assert 60 < len(half) < 140  # deterministic hash slice ~half
    assert half == [i for i in ids if learns_this_run(i, 0.5)]


# --- ecosystem integration --------------------------------------------------
def _living_forest(**kwargs):
    from app.routers.habitats import _HABITATS
    from app.services.organism_store import STORE
    from app.simulation.ecosystem import EcosystemModel
    from app.worldforge.living_forest import LIVING_FOREST_POPULATION
    population = {s: c["count"]
                  for s, c in LIVING_FOREST_POPULATION.items()}
    profiles = {s: STORE.get(s) for s in population}
    return EcosystemModel(profiles, _HABITATS["temperate_forest"],
                          population, seed=42, autopoiesis=True,
                          evolution=True, **kwargs)


def test_parity_off_bit_identical():
    model = _living_forest()
    result = model.run(200)
    stats = result["evolution"]["stats"]
    assert (stats["pairings"], stats["hatchings"],
            stats["care_feedings"]) == (11, 8, 106)
    assert all(a.personality is None and a.sleep_state is None
               for a in model.agents)
    assert "day_night" not in result
    assert "personality_learning" not in result


def test_sim_learning_and_parent_inheritance():
    model = _living_forest(personalities=True)
    result = model.run(200)
    stats = result["personality_learning"]["stats"]
    assert stats["tick_learning_events"] > 1000
    assert stats["social_learning_events"] > 0
    assert stats["inherited_personalities"] > 0
    offspring = [a for a in model.agents if a.parents]
    assert offspring
    for child in offspring:
        assert child.personality is not None
        assert child.personality.parent_ids == list(child.parents)
        assert child.personality.individual_id == child.id
    # Founders' dispositions moved from generation defaults (learned).
    founders = [a for a in model.agents if not a.parents
                and a.personality is not None]
    assert any(abs(a.personality.disposition["social_openness"] - 0.5)
               > 0.02 for a in founders)


def test_offspring_inherit_emergent_trait_from_sim_parent():
    model = _living_forest(personalities=True)
    # Give every founder a strong emergent trait; offspring born in
    # the sim must inherit it from their actual parents.
    for agent in model.agents:
        if agent.personality is not None:
            agent.personality.emergent_traits["defensively_reactive"] = 0.95
    model.run(200)
    offspring = [a for a in model.agents if a.parents
                 and a.personality is not None]
    assert offspring
    carriers = [a for a in offspring
                if "defensively_reactive"
                in a.personality.emergent_traits]
    # Expression probability ~0.97 at parental value 0.95: nearly all.
    assert len(carriers) >= max(1, len(offspring) - 1)


def test_day_night_sim_sleep_and_api_fields():
    model = _living_forest(personalities=True, day_night=True)
    result = model.run(240)  # one full cycle from 08:00
    assert result["day_night"]["cycle_ticks"] == 240
    assert result["metrics"]["day_night"]["phase"] in (
        "dawn", "day", "dusk", "night")
    states = Counter(a.sleep_state.state for a in model.agents
                     if a.sleep_state is not None)
    assert states  # sleep state exists for agents
    # Over a full cycle some agents slept (total_sleep_ticks > 0).
    assert any(a.sleep_state.total_sleep_ticks > 0
               for a in model.agents if a.sleep_state)
    # Per-agent DTO carries chronotype + sleep.
    dto = next(a.to_dict() for a in model.agents if a.sleep_state)
    assert dto["chronotype"] in CHRONOTYPES
    assert dto["sleep"]["state"] in (
        "asleep", "waking", "active", "drowsy")
    # Deterministic rerun.
    model2 = _living_forest(personalities=True, day_night=True)
    result2 = model2.run(240)
    assert result2["evolution"]["stats"] == result["evolution"]["stats"]
    assert Counter(a.current_behavior for a in model2.agents) \
        == Counter(a.current_behavior for a in model.agents)
