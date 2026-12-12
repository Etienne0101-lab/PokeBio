"""Day/night cycle engine: fluid circadian phase, chronotypes, sleep.

Stephen's directive (2026-12-12): "automated waking routines based on
day/night schedules and the related calculated respective physiology
and behavior patterns" + "ultra-efficient method of developing and
integrating day and night cycles with fluid time-based transitions".

Design:
- Continuous phase, never step changes. Solar elevation is a smooth
  sine over the cycle; light level is a smoothstep of elevation;
  named phases (dawn/day/dusk/night) carry smooth membership weights
  that sum to 1, so every transition is fluid.
- Ultra-efficient hot loop: all curves are precomputed once into
  1440-entry lookup tables (one per minute of a 24 h cycle) and
  linearly interpolated. Per tick per agent the cost is a table
  lookup — no trig, no allocation-heavy work.
- Chronotype per species (diurnal / nocturnal / crepuscular /
  cathemeral) derived deterministically from repo data already on
  disk (seed_benchmarks.json flavor/habitat/types + PPIL evidence
  observations) via a keyword lexicon, with curated overrides for
  clear Gen 1 cases. Every assignment carries provenance
  (curated | lexicon | default) and confidence — model parameters,
  not canon.
- Sleep/waking is a fluid state machine over a continuous
  wakefulness variable: asleep -> waking -> active -> drowsy ->
  asleep, driven by chronotype activity drive, accumulated sleep
  pressure, energy, and personality (persistence resists sleep,
  curiosity hastens waking). No hard flips: wakefulness moves
  toward its target at a bounded rate.
- Opt-in: EcosystemModel(day_night=False) — the default — never
  imports or consults this module, so existing runs (Living Forest
  parity 11/8/106) are bit-identical.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

CHRONOTYPES = ("diurnal", "nocturnal", "crepuscular", "cathemeral")
PHASES = ("dawn", "day", "dusk", "night")
SLEEP_STATES = ("asleep", "waking", "active", "drowsy")

_TABLE_SIZE = 1440  # one entry per minute of a 24 h cycle
_DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


def _smoothstep(x: float) -> float:
    x = _clamp(x)
    return x * x * (3.0 - 2.0 * x)


# ---------------------------------------------------------------------------
# Chronotypes
# ---------------------------------------------------------------------------
# Curated overrides: clear Gen 1 portrayals (Pokédex / canonical
# behaviour). species -> (chronotype, rationale)
_CURATED: dict[str, tuple[str, str]] = {
    "zubat": ("nocturnal", "colonies in perpetually dark places; ultrasonic night hunter"),
    "golbat": ("nocturnal", "nocturnal blood-drinking bat portrayal"),
    "gastly": ("nocturnal", "ghost that cloaks targets in darkness"),
    "haunter": ("nocturnal", "haunts in darkness; fears light portrayal"),
    "gengar": ("nocturnal", "shadow-dwelling night stalker portrayal"),
    "clefairy": ("nocturnal", "moon-associated; dances under moonlight portrayal"),
    "clefable": ("nocturnal", "moon-associated; quiet moonlit nights portrayal"),
    "oddish": ("nocturnal", "wanders at night scattering seeds; still by day"),
    "gloom": ("nocturnal", "moonlight-triggered evolution line; night wanderer"),
    "vileplume": ("nocturnal", "moonlight evolution line"),
    "meowth": ("nocturnal", "wanders streets on a nightly basis"),
    "persian": ("nocturnal", "nocturnal hunter portrayal"),
    "venonat": ("nocturnal", "attracted by light at night; shadow dweller"),
    "venomoth": ("nocturnal", "nocturnal moth portrayal"),
    "paras": ("crepuscular", "forest-floor burrower active in dim light"),
    "parasect": ("crepuscular", "dim forest-floor dweller"),
    "jigglypuff": ("crepuscular", "sings at dusk/nightfall portrayal"),
    "wigglytuff": ("crepuscular", "dusk-singing line"),
    "abra": ("cathemeral", "sleeps ~18h, teleports in sleep; polyphasic"),
    "kadabra": ("cathemeral", "polyphasic sleeper line"),
    "alakazam": ("cathemeral", "polyphasic sleeper line"),
    "snorlax": ("cathemeral", "sleeps most of the day; polyphasic eater/sleeper"),
    "drowzee": ("nocturnal", "eats dreams of sleepers at night"),
    "hypno": ("nocturnal", "hypnotises and leads away at dusk/night portrayal"),
    "pikachu": ("diurnal", "day-active forest forager portrayal"),
    "bulbasaur": ("diurnal", "photosynthetic seed; day-active"),
    "ivysaur": ("diurnal", "photosynthetic; day-active"),
    "venusaur": ("diurnal", "photosynthetic; day-active"),
    "charmander": ("diurnal", "day-active; tail flame kept lit"),
    "pidgey": ("diurnal", "day-active bird"),
    "pidgeotto": ("diurnal", "day-active raptor"),
    "pidgeot": ("diurnal", "day-active raptor"),
    "butterfree": ("diurnal", "day-active butterfly"),
    "beedrill": ("diurnal", "day-active bee/wasp"),
    "spearow": ("diurnal", "day-active bird"),
    "fearow": ("diurnal", "day-active bird"),
    "diglett": ("cathemeral", "subterranean; surface time not light-bound"),
    "dugtrio": ("cathemeral", "subterranean; not light-bound"),
    "onix": ("cathemeral", "subterranean burrower; not light-bound"),
    "geodude": ("cathemeral", "mineral organism; weak light coupling"),
    "graveler": ("cathemeral", "mineral organism; weak light coupling"),
    "golem": ("cathemeral", "mineral organism; weak light coupling"),
    "magnemite": ("cathemeral", "electromagnetic organism; not light-bound"),
    "magneton": ("cathemeral", "electromagnetic organism; not light-bound"),
    "porygon": ("cathemeral", "artificial digital organism; no circadian biology"),
    "ditto": ("cathemeral", "amorphous; polyphasic portrayal"),
    "eevee": ("crepuscular", "adaptable; dawn/dusk-active portrayal"),
    "kabuto": ("nocturnal", "ancient nocturnal hunter portrayal"),
    "kabutops": ("nocturnal", "ancient nocturnal hunter line"),
    "omanyte": ("cathemeral", "deep-water cephalopod analogue; dim habitat"),
    "omastar": ("cathemeral", "deep-water analogue; dim habitat"),
    "tentacool": ("crepuscular", "jellyfish analogue; dim-water active"),
    "tentacruel": ("crepuscular", "jellyfish analogue; dim-water active"),
    "staryu": ("nocturnal", "star/core glows at night portrayal"),
    "starmie": ("nocturnal", "core flashes signals at night portrayal"),
    "krabby": ("crepuscular", "shore crab; dawn/dusk foraging"),
    "kingler": ("crepuscular", "shore crab; dawn/dusk foraging"),
    "psyduck": ("diurnal", "day-active duck analogue"),
    "golduck": ("crepuscular", "dusk-swimming portrayal"),
    "slowpoke": ("cathemeral", "famously inactive; polyphasic dozer"),
    "slowbro": ("cathemeral", "polyphasic dozer line"),
    "shellder": ("cathemeral", "bivalve analogue; tide-bound, not light-bound"),
    "cloyster": ("cathemeral", "bivalve analogue; not light-bound"),
    "grimer": ("nocturnal", "sewer/sludge dweller; avoids daylight portrayal"),
    "muk": ("nocturnal", "sludge dweller line"),
    "koffing": ("cathemeral", "gas organism; weak light coupling"),
    "weezing": ("cathemeral", "gas organism; weak light coupling"),
    "voltorb": ("cathemeral", "electromagnetic organism; not light-bound"),
    "electrode": ("cathemeral", "electromagnetic organism; not light-bound"),
    "exeggcute": ("diurnal", "plant/seed; day-active"),
    "exeggutor": ("diurnal", "photosynthetic palm; day-active"),
    "tangela": ("diurnal", "photosynthetic vine; day-active"),
    "bellsprout": ("diurnal", "photosynthetic plant; day-active"),
    "weepinbell": ("diurnal", "photosynthetic plant; day-active"),
    "victreebel": ("crepuscular", "pitcher plant; dusk luring portrayal"),
}

# Lexicon: keyword -> (chronotype, weight). Applied to flavor text,
# archetype, habitat, types and PPIL evidence observations.
_LEXICON: tuple[tuple[str, str, float], ...] = (
    ("nocturnal", "nocturnal", 3.0), ("at night", "nocturnal", 2.5),
    ("nightly", "nocturnal", 2.5), ("moonlight", "nocturnal", 2.0),
    ("moon", "nocturnal", 1.2), ("darkness", "nocturnal", 1.8),
    ("dark places", "nocturnal", 2.0), ("shadow", "nocturnal", 0.8),
    ("dreams", "nocturnal", 1.5), ("sleep", "cathemeral", 0.6),
    ("dusk", "crepuscular", 2.5), ("dawn", "crepuscular", 2.5),
    ("twilight", "crepuscular", 2.5), ("sunset", "crepuscular", 2.0),
    ("sunrise", "crepuscular", 2.0), ("evening", "crepuscular", 1.2),
    ("sunlight", "diurnal", 1.8), ("sunshine", "diurnal", 1.8),
    ("photosynthes", "diurnal", 2.5), ("daytime", "diurnal", 2.0),
    ("during the day", "diurnal", 2.0), ("morning", "diurnal", 1.0),
    ("underground", "cathemeral", 1.2), ("burrow", "cathemeral", 0.8),
    ("deep sea", "cathemeral", 1.5), ("deep-sea", "cathemeral", 1.5),
    ("ocean floor", "cathemeral", 1.5),
)
_TYPE_HINTS: dict[str, tuple[str, float]] = {
    "ghost": ("nocturnal", 2.0), "dark": ("nocturnal", 2.0),
    "grass": ("diurnal", 0.8),
}
_HABITAT_HINTS: dict[str, tuple[str, float]] = {
    "cave": ("nocturnal", 1.2), "sea": ("cathemeral", 0.5),
}


@dataclass(frozen=True)
class ChronotypeInfo:
    species: str
    chronotype: str
    provenance: str            # curated | lexicon | default
    confidence: float          # 0..1
    rationale: str
    classification: str = "evidence_derived_model_parameters_not_canon"

    def to_dict(self) -> dict[str, Any]:
        return {"species": self.species, "chronotype": self.chronotype,
                "provenance": self.provenance,
                "confidence": round(self.confidence, 3),
                "rationale": self.rationale,
                "classification": self.classification}


def _load_species_text() -> dict[str, str]:
    """species -> searchable text from repo data (benchmarks + PPIL
    evidence observations). Missing files degrade to empty text."""
    texts: dict[str, list[str]] = {}
    try:
        data = json.loads(
            (_DATA_DIR / "seed_benchmarks.json").read_text(encoding="utf-8"))
        for entry in data.get("benchmarks", []):
            name = entry.get("pokemon", "").lower()
            canon = entry.get("canonical_data", {})
            parts = [entry.get("archetype", ""), canon.get("flavor_text", ""),
                     canon.get("habitat", ""),
                     " ".join(canon.get("types", []))]
            texts.setdefault(name, []).extend(p for p in parts if p)
            # habitat/type hints handled structurally below via markers
            texts[name].append(f"__habitat__{canon.get('habitat', '')}")
            texts[name].extend(f"__type__{t}" for t in canon.get("types", []))
    except Exception:  # noqa: BLE001 - data file optional at runtime
        pass
    try:
        data = json.loads(
            (_DATA_DIR / "ppil_species_profiles.json").read_text(
                encoding="utf-8"))
        for name, profile in data.get("profiles", {}).items():
            for record in profile.get("evidence", []):
                texts.setdefault(name.lower(), []).append(
                    record.get("observation", ""))
    except Exception:  # noqa: BLE001
        pass
    return {k: " \n ".join(v).lower() for k, v in texts.items()}


@lru_cache(maxsize=1)
def _chronotype_table() -> dict[str, ChronotypeInfo]:
    texts = _load_species_text()
    species = sorted(set(texts) | set(_CURATED))
    table: dict[str, ChronotypeInfo] = {}
    for name in species:
        if name in _CURATED:
            chronotype, rationale = _CURATED[name]
            table[name] = ChronotypeInfo(
                name, chronotype, "curated", 0.8, rationale.strip())
            continue
        text = texts.get(name, "")
        scores = {c: 0.0 for c in CHRONOTYPES}
        hits: list[str] = []
        for keyword, chronotype, weight in _LEXICON:
            if keyword in text:
                scores[chronotype] += weight
                hits.append(keyword)
        for type_name, (chronotype, weight) in _TYPE_HINTS.items():
            if f"__type__{type_name}" in text:
                scores[chronotype] += weight
                hits.append(f"type:{type_name}")
        for habitat, (chronotype, weight) in _HABITAT_HINTS.items():
            if f"__habitat__{habitat}" in text:
                scores[chronotype] += weight
                hits.append(f"habitat:{habitat}")
        best = max(scores, key=lambda c: scores[c])
        if scores[best] <= 0:
            table[name] = ChronotypeInfo(
                name, "diurnal", "default", 0.3,
                "no circadian signal in repo data; diurnal default")
        else:
            total = sum(scores.values())
            confidence = _clamp(0.35 + 0.45 * scores[best] / max(total, 1e-9)
                                + 0.03 * min(len(hits), 5), 0.35, 0.75)
            table[name] = ChronotypeInfo(
                name, best, "lexicon", confidence,
                f"lexicon hits {sorted(set(hits))} -> scores "
                f"{ {c: round(s, 2) for c, s in scores.items() if s} }")
    return table


def chronotype_for(species: str) -> ChronotypeInfo:
    """Chronotype for a species; unknown species get the diurnal
    default at low confidence (never raises)."""
    table = _chronotype_table()
    info = table.get(species.lower())
    if info is not None:
        return info
    return ChronotypeInfo(species.lower(), "diurnal", "default", 0.2,
                          "species not in Gen 1 repo data; diurnal default")


def all_chronotypes() -> dict[str, ChronotypeInfo]:
    return dict(_chronotype_table())


def chronotype_distribution() -> dict[str, int]:
    dist = {c: 0 for c in CHRONOTYPES}
    for info in _chronotype_table().values():
        dist[info.chronotype] += 1
    return dist


# ---------------------------------------------------------------------------
# Fluid cycle curves (precomputed tables + interpolation)
# ---------------------------------------------------------------------------
def _elevation_at(fraction: float) -> float:
    """Solar elevation -1..1; fraction 0 = midnight, 0.5 = noon."""
    return math.sin((fraction - 0.25) * 2.0 * math.pi)


def _light_at(fraction: float) -> float:
    # Smoothstep between elevation -0.25 (dark) and +0.65 (full light):
    # twilight is a fluid ramp, never a step.
    return _smoothstep((_elevation_at(fraction) + 0.25) / 0.90)


def _phase_weights_at(fraction: float) -> dict[str, float]:
    """Smooth membership weights for dawn/day/dusk/night (sum to 1).

    Raised-cosine bumps centred on 06:00 / 12:00 / 18:00 / 00:00."""
    centres = {"dawn": 0.25, "day": 0.5, "dusk": 0.75, "night": 0.0}
    raw = {}
    for phase, centre in centres.items():
        d = abs(fraction - centre)
        d = min(d, 1.0 - d)
        raw[phase] = max(0.0, math.cos(d * 2.0 * math.pi)) ** 2
    total = sum(raw.values()) or 1.0
    return {p: raw[p] / total for p in PHASES}


def _activity_curve(chronotype: str, fraction: float) -> float:
    """Activity drive 0.05..1.0 by chronotype at a cycle fraction."""
    elev = _elevation_at(fraction)
    if chronotype == "diurnal":
        return 0.08 + 0.92 * _smoothstep((elev + 0.05) / 0.55)
    if chronotype == "nocturnal":
        return 0.08 + 0.92 * _smoothstep((-elev + 0.05) / 0.55)
    if chronotype == "crepuscular":
        # Twin peaks at dawn/dusk (elevation near 0), troughs at
        # noon and midnight.
        return 0.15 + 0.85 * math.exp(-(elev / 0.42) ** 2)
    # cathemeral: active in bouts around the clock, mild day tilt.
    return 0.55 + 0.20 * elev


class _Table:
    """Precomputed curve sampled _TABLE_SIZE times per cycle, linearly
    interpolated. O(1) lookup, no trig in the hot loop."""

    __slots__ = ("values",)

    def __init__(self, fn):
        self.values = [fn(i / _TABLE_SIZE) for i in range(_TABLE_SIZE)]

    def at(self, fraction: float) -> float:
        pos = (fraction % 1.0) * _TABLE_SIZE
        i = int(pos) % _TABLE_SIZE
        j = (i + 1) % _TABLE_SIZE
        frac = pos - int(pos)
        return self.values[i] * (1.0 - frac) + self.values[j] * frac


_ELEVATION = _Table(_elevation_at)
_LIGHT = _Table(_light_at)
_ACTIVITY = {c: _Table(lambda f, c=c: _activity_curve(c, f))
             for c in CHRONOTYPES}
_WEIGHTS = {p: _Table(lambda f, p=p: _phase_weights_at(f)[p])
            for p in PHASES}


@dataclass
class DayNightCycle:
    """A fluid day/night cycle mapped onto simulation ticks.

    cycle_ticks: ticks per full 24 h cycle (default 240 = 10/hour;
    smaller = accelerated). start_hour: local hour at tick 0.
    """
    cycle_ticks: int = 240
    start_hour: float = 8.0

    def fraction_at(self, tick: int) -> float:
        return (self.start_hour / 24.0 + tick / max(1, self.cycle_ticks)) % 1.0

    def phase_at(self, tick: int) -> dict[str, Any]:
        fraction = self.fraction_at(tick)
        weights = {p: round(_WEIGHTS[p].at(fraction), 4) for p in PHASES}
        phase = max(weights, key=weights.get)
        return {
            "tick": tick,
            "hour": round(fraction * 24.0, 3),
            "fraction": round(fraction, 6),
            "solar_elevation": round(_ELEVATION.at(fraction), 4),
            "light_level": round(_LIGHT.at(fraction), 4),
            "phase": phase,
            "phase_weights": weights,
        }

    def light_level(self, tick: int) -> float:
        return _LIGHT.at(self.fraction_at(tick))

    def activity_multiplier(self, chronotype: str, tick: int) -> float:
        table = _ACTIVITY.get(chronotype, _ACTIVITY["diurnal"])
        return table.at(self.fraction_at(tick))

    def metabolic_modifier(self, chronotype: str, tick: int) -> float:
        """Energy-cost multiplier: resting-phase organisms burn less."""
        return 0.55 + 0.45 * self.activity_multiplier(chronotype, tick)


# ---------------------------------------------------------------------------
# Sleep / waking routine state machine (fluid)
# ---------------------------------------------------------------------------
@dataclass
class SleepState:
    """Continuous wakefulness + sleep pressure per agent.

    wakefulness 0 (deep asleep) .. 1 (fully active) moves toward a
    target set by chronotype drive, sleep pressure, energy and
    personality at a bounded rate — transitions are fluid, and the
    named state is derived with direction (waking vs drowsy).
    """
    wakefulness: float = 0.85
    sleep_pressure: float = 0.2
    state: str = "active"
    state_ticks: int = 0
    total_sleep_ticks: int = 0
    _prev_wakefulness: float = field(default=0.85, repr=False)

    # Rates are per sim tick at the default 240-tick cycle; callers
    # with accelerated cycles pass dt = 240/cycle_ticks so physiology
    # stays comparable across cycle lengths.
    PRESSURE_RISE = 0.009    # per awake tick (scaled by wakefulness)
    PRESSURE_FALL = 0.014    # per asleep tick (scaled by 1-wakefulness)
    WAKE_RATE = 0.06         # max wakefulness change per tick (fluid)

    def update(self, activity_drive: float, energy: float = 0.8,
               fatigue: float = 0.1, persistence: float = 0.5,
               curiosity: float = 0.5, threat: bool = False,
               dt: float = 1.0) -> str:
        """Advance one tick. Returns the derived sleep state."""
        # Sleep pressure: builds while awake, discharges while asleep.
        self.sleep_pressure = _clamp(
            self.sleep_pressure
            + dt * (self.PRESSURE_RISE * self.wakefulness
                    - self.PRESSURE_FALL * (1.0 - self.wakefulness)))
        # Target wakefulness: circadian drive vs pressure/fatigue.
        # Persistence resists sleep onset; curiosity hastens waking
        # when drive returns; threat forces arousal (instinct wins).
        arousal = (2.6 * activity_drive
                   - 1.4 * self.sleep_pressure
                   - 0.5 * fatigue
                   + 0.25 * (energy - 0.5)
                   + 0.15 * (persistence - 0.5)
                   + 0.10 * (curiosity - 0.5) * activity_drive)
        if threat:
            arousal = max(arousal, 1.6)
        target = 1.0 / (1.0 + math.exp(-7.0 * (arousal - 0.65)))
        rate = self.WAKE_RATE * dt * (1.6 if threat else 1.0)
        delta = _clamp(target - self.wakefulness, -rate, rate)
        self._prev_wakefulness = self.wakefulness
        self.wakefulness = _clamp(self.wakefulness + delta)
        rising = self.wakefulness >= self._prev_wakefulness
        if self.wakefulness < 0.15:
            new_state = "asleep"
        elif self.wakefulness >= 0.65:
            new_state = "active"
        elif rising:
            new_state = "waking"
        else:
            new_state = "drowsy"
        if new_state == self.state:
            self.state_ticks += 1
        else:
            self.state = new_state
            self.state_ticks = 0
        if self.state == "asleep":
            self.total_sleep_ticks += 1
        return self.state

    @property
    def is_asleep(self) -> bool:
        return self.state == "asleep"

    def waking_routine(self, traits: dict[str, float] | None = None
                       ) -> dict[str, float]:
        """Automated waking-routine tendencies, strongest mid-waking:
        stretch (persistence), forage (curiosity/persistence),
        socialize (sociability/empathy). Weights 0..1, fluid in
        wakefulness — zero when fully asleep or fully active."""
        traits = traits or {}
        # Bell around wakefulness 0.4: the waking window.
        window = math.exp(-((self.wakefulness - 0.4) / 0.25) ** 2)
        if self.state not in ("waking", "drowsy"):
            window *= 0.25
        return {
            "stretch": round(window * (0.4 + 0.6 * traits.get(
                "persistence", 0.5)), 4),
            "forage": round(window * (0.3 + 0.7 * traits.get(
                "curiosity", 0.5)), 4),
            "socialize": round(window * (0.3 + 0.7 * (
                traits.get("sociability", 0.5)
                + traits.get("empathy", 0.5)) / 2), 4),
        }

    def to_dict(self, traits: dict[str, float] | None = None
                ) -> dict[str, Any]:
        return {"state": self.state,
                "wakefulness": round(self.wakefulness, 4),
                "sleep_pressure": round(self.sleep_pressure, 4),
                "state_ticks": self.state_ticks,
                "total_sleep_ticks": self.total_sleep_ticks,
                "waking_routine": self.waking_routine(traits)}


_REST_BEHAVIORS = {"recover_energy", "seek_shelter"}
_EXERTION_BEHAVIORS = {"play", "explore_territory",
                       "investigate_environment", "seek_food",
                       "defend_territory", "communicate", "approach",
                       "cooperate", "seek_water"}
_ROUTINE_BEHAVIORS = {
    "stretch": {"recover_energy", "explore_territory"},
    "forage": {"seek_food", "investigate_environment"},
    "socialize": {"communicate", "approach", "cooperate", "play"},
}


def sleep_utility_factor(behavior: str, sleep: SleepState,
                         activity_drive: float,
                         traits: dict[str, float] | None = None,
                         hunger: float = 0.0,
                         hydration: float = 1.0) -> float:
    """Bounded preference multiplier from sleep state + circadian
    drive. Instincts are the caller's responsibility (never scaled).
    Fully active at peak drive -> ~1.0 (parity-friendly).
    Physiology hard-overrides: acute hunger/thirst restore foraging
    behaviours toward 1.0 — a drowsy organism still eats."""
    if behavior in _REST_BEHAVIORS:
        # Rest grows attractive as wakefulness falls / pressure rises,
        # but not when starving (need beats sleepiness).
        factor = _clamp(1.0 + 0.7 * (1.0 - sleep.wakefulness)
                        + 0.3 * sleep.sleep_pressure, 1.0, 1.6)
        if hunger > 0.7:
            factor = min(factor, 1.1)
        return factor
    if behavior in _EXERTION_BEHAVIORS:
        factor = _clamp(0.35 + 0.65 * sleep.wakefulness, 0.35, 1.0)
        factor *= _clamp(0.65 + 0.35 * activity_drive, 0.65, 1.0)
        # Waking routine tilts the first choices of the day.
        routine = sleep.waking_routine(traits)
        for name, behaviors in _ROUTINE_BEHAVIORS.items():
            if behavior in behaviors:
                factor *= 1.0 + 0.35 * routine[name]
        factor = _clamp(factor, 0.2, 1.4)
        if behavior == "seek_food":
            factor = max(factor, _clamp(hunger, 0.0, 1.0))
        if behavior == "seek_water":
            factor = max(factor, _clamp(1.0 - hydration, 0.0, 1.0))
        return factor
    return 1.0
