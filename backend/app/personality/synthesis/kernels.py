"""Species Personality Kernels for all 151 Gen 1 species.

The 10 benchmark species below are hand-synthesised from the Evidence
Registry (research/evidence.py). The other 141 are machine-synthesised
by scripts/generate_ppil_profiles.py with the same method and merged
in at load; their confidence/coverage are deliberately lower.

Baseline traits are evidence-derived model parameters. They are NOT
established canon: confidence/coverage say how thin the evidence is,
and every kernel lists the evidence records behind it. Traits with no
direct evidence sit near neutral and are covered by flagged inference
records.
"""
from __future__ import annotations

from ..models.traits import EmotionalCharacteristics, PersonalityKernel
from ..research.evidence import GENERATED_PROFILES, evidence_for

# Hand-curated PPIL 1.0 benchmark species (authoritative, unchanged).
BENCHMARK_SPECIES = ("pikachu", "bulbasaur", "charmander", "squirtle",
                     "pidgeotto", "caterpie", "gyarados", "machop",
                     "oddish", "abra")
_BENCHMARK_DEX = {"bulbasaur": 1, "charmander": 4, "squirtle": 7,
                  "caterpie": 10, "pidgeotto": 17, "pikachu": 25,
                  "oddish": 43, "abra": 63, "machop": 66,
                  "gyarados": 130}


def _k(species, traits, tendencies, social, emo, confidence, coverage, sd=0.14):
    soc, cur, cour, agg, play, indep, emp, adapt, persist = traits
    return PersonalityKernel(
        species=species, trait_sd=sd,
        baseline_traits={"sociability": soc, "curiosity": cur, "courage": cour,
                         "aggression": agg, "playfulness": play,
                         "independence": indep, "empathy": emp,
                         "adaptability": adapt, "persistence": persist},
        behavioral_tendencies=tendencies, social_preferences=social,
        emotional_characteristics=EmotionalCharacteristics(
            reactivity=emo[0], recovery=emo[1], attachment=emo[2]),
        confidence=confidence, evidence_coverage=coverage,
        evidence_ids=[r.id for r in evidence_for(species)])


KERNELS: dict[str, PersonalityKernel] = {k.species: k for k in [
    _k("pikachu", (0.62, 0.72, 0.58, 0.38, 0.66, 0.48, 0.55, 0.68, 0.60),
       ["investigative", "socially_responsive", "defensively_reactive", "protective"],
       {"familiar_companions": "high", "unfamiliar_organisms": "variable",
        "group_interaction": "moderate_to_high"},
       (0.75, 0.65, 0.70), 0.60, 0.55, sd=0.16),
    _k("bulbasaur", (0.48, 0.45, 0.50, 0.25, 0.40, 0.55, 0.55, 0.60, 0.68),
       ["calm", "enduring", "sun_seeking"],
       {"familiar_companions": "moderate", "unfamiliar_organisms": "cautious",
        "group_interaction": "low_to_moderate"},
       (0.35, 0.70, 0.55), 0.45, 0.40),
    _k("charmander", (0.45, 0.55, 0.55, 0.42, 0.55, 0.58, 0.45, 0.50, 0.58),
       ["emotionally_expressive", "heat_seeking", "spirited"],
       {"familiar_companions": "moderate", "unfamiliar_organisms": "variable",
        "group_interaction": "moderate"},
       (0.80, 0.55, 0.55), 0.50, 0.45),
    _k("squirtle", (0.50, 0.52, 0.48, 0.30, 0.58, 0.52, 0.50, 0.62, 0.55),
       ["defensive_withdrawal", "resilient", "aquatic_confident"],
       {"familiar_companions": "moderate", "unfamiliar_organisms": "cautious",
        "group_interaction": "moderate"},
       (0.50, 0.65, 0.55), 0.50, 0.45),
    _k("pidgeotto", (0.35, 0.50, 0.72, 0.68, 0.30, 0.78, 0.30, 0.55, 0.75),
       ["territorial", "patrolling", "vigilant", "predatory"],
       {"familiar_companions": "low", "unfamiliar_organisms": "hostile_in_territory",
        "group_interaction": "low"},
       (0.60, 0.55, 0.35), 0.62, 0.50),
    _k("caterpie", (0.38, 0.48, 0.25, 0.18, 0.35, 0.55, 0.35, 0.45, 0.70),
       ["camouflaging", "deterrent_defence", "tenacious_forager"],
       {"familiar_companions": "low_to_moderate", "unfamiliar_organisms": "avoidant",
        "group_interaction": "low"},
       (0.55, 0.60, 0.35), 0.55, 0.45),
    _k("gyarados", (0.18, 0.35, 0.85, 0.95, 0.10, 0.90, 0.08, 0.35, 0.85),
       ["rampaging", "territorial", "solitary", "slow_to_calm"],
       {"familiar_companions": "low", "unfamiliar_organisms": "hostile",
        "group_interaction": "very_low"},
       (0.95, 0.15, 0.20), 0.65, 0.50, sd=0.10),
    _k("machop", (0.55, 0.50, 0.75, 0.55, 0.45, 0.65, 0.40, 0.60, 0.95),
       ["training_driven", "goal_seeking", "physically_confident"],
       {"familiar_companions": "moderate", "unfamiliar_organisms": "confident",
        "group_interaction": "moderate"},
       (0.50, 0.75, 0.45), 0.58, 0.48),
    _k("oddish", (0.30, 0.40, 0.30, 0.20, 0.25, 0.75, 0.35, 0.55, 0.65),
       ["nocturnal", "avoidant_by_day", "wandering"],
       {"familiar_companions": "low", "unfamiliar_organisms": "avoidant",
        "group_interaction": "low"},
       (0.45, 0.60, 0.30), 0.50, 0.42),
    _k("abra", (0.25, 0.45, 0.28, 0.15, 0.20, 0.85, 0.45, 0.70, 0.40),
       ["escape_first", "danger_sensing", "sleep_dominant", "solitary"],
       {"familiar_companions": "low", "unfamiliar_organisms": "avoidant",
        "group_interaction": "very_low"},
       (0.65, 0.50, 0.30), 0.58, 0.48),
]}

# PPIL 1.2 scale-up: merge generated kernels for the remaining Gen 1
# species. Hand-curated kernels above always win on any overlap.
for _species, _profile in GENERATED_PROFILES.items():
    if _species not in KERNELS:
        KERNELS[_species] = PersonalityKernel(**_profile["kernel"])

# All covered species in National Dex order (151 when the generated
# profiles file is present; the 10 benchmarks otherwise).
_DEX = dict(_BENCHMARK_DEX)
_DEX.update({s: int(p.get("dex") or 10_000)
             for s, p in GENERATED_PROFILES.items()})
SPECIES = tuple(sorted(KERNELS, key=lambda s: (_DEX.get(s, 10_000), s)))


def derived_kernel(species: str) -> PersonalityKernel:
    """Species-independent fallback kernel for any novel species.

    Neutral baselines with low confidence/coverage, labelled derived:
    a new species gets a personality by supplying a profile, never by
    editing core code. Curated/generated kernels always win.
    """
    name = species.lower()
    return _k(name, (0.5,) * 9, ["derived_neutral_baseline"],
              {"familiar_companions": "moderate",
               "unfamiliar_organisms": "cautious",
               "group_interaction": "moderate"},
              (0.5, 0.5, 0.5), 0.2, 0.0)


def get_kernel(species: str) -> PersonalityKernel:
    return KERNELS.get(species.lower()) or derived_kernel(species)


def has_curated_kernel(species: str) -> bool:
    """True for registry species; novel species use derived_kernel
    in the core but are not presented as registry profiles via API."""
    return species.lower() in KERNELS


def species_profile(species: str) -> dict | None:
    if not has_curated_kernel(species):
        return None
    kernel = get_kernel(species)
    return {
        "species": kernel.species,
        "classification": kernel.classification,
        "kernel": kernel.model_dump(),
        "evidence": [r.model_dump() for r in evidence_for(kernel.species)],
        "note": ("Kernel values are evidence-derived model parameters with "
                 "stated confidence/coverage — not established canon. "
                 "Conflicting portrayals are preserved in the evidence "
                 "records, not averaged."),
    }
