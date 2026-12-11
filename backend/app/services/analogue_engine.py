"""Biological analogue engine (spec §7).

AnalogueScore = 0.25*Functional + 0.20*Physiological + 0.15*Morphological
              + 0.15*Behavioral + 0.15*Ecological + 0.10*EvidenceQuality
Weights are configurable. Classification is per-characteristic, never
per whole Pokémon. Scores are ranking aids, not scientific certainty.
"""
from __future__ import annotations

from typing import Any

from ..models import AnalogueMapping, Confidence

DEFAULT_WEIGHTS = {
    "functional": 0.25,
    "physiological": 0.20,
    "morphological": 0.15,
    "behavioral": 0.15,
    "ecological": 0.15,
    "evidence": 0.10,
}

# Seeded real-world analogue library (spec §7.2 + §13 benchmarks).
# Evidence strings are short, sourced summaries — not verbatim text.
SEEDED_ANALOGUES: list[dict[str, Any]] = [
    {"pokemon": "pikachu", "characteristic": "electrical_discharge",
     "organism": "Electrophorus electricus", "trait": "electric_discharge",
     "classification": "functional",
     "scores": {"functional": 0.92, "physiological": 0.85, "morphological": 0.45,
                "behavioral": 0.70, "ecological": 0.40, "evidence": 0.98},
     "evidence": "Electric eels generate high-voltage discharges from stacked electrocytes; documented in peer-reviewed physiology literature.",
     "source": "Electric fish physiology (Electrophorus electricus)"},
    {"pokemon": "pikachu", "characteristic": "electroreception",
     "organism": "Amblyraja radiata / elasmobranchs", "trait": "electroreception",
     "classification": "functional",
     "scores": {"functional": 0.85, "physiological": 0.80, "morphological": 0.35,
                "behavioral": 0.65, "ecological": 0.45, "evidence": 0.95},
     "evidence": "Sharks and rays detect weak electric fields via ampullae of Lorenzini.",
     "source": "Elasmobranch electroreception literature"},
    {"pokemon": "pikachu", "characteristic": "small_mammal_body_plan",
     "organism": "Mus musculus / small rodents", "trait": "small_mammal_morphology",
     "classification": "direct",
     "scores": {"functional": 0.80, "physiological": 0.88, "morphological": 0.85,
                "behavioral": 0.75, "ecological": 0.70, "evidence": 0.97},
     "evidence": "PanTHERIA mammalian life-history traits; small-rodent body plan, metabolism and sociality.",
     "source": "PanTHERIA / mammalian trait datasets"},
    {"pokemon": "bulbasaur", "characteristic": "photosynthetic_bulb",
     "organism": "Plantae (general) / TRY trait database", "trait": "photosynthesis",
     "classification": "functional",
     "scores": {"functional": 0.90, "physiological": 0.75, "morphological": 0.60,
                "behavioral": 0.30, "ecological": 0.80, "evidence": 0.96},
     "evidence": "Photosynthetic tissue converts light, water and CO2 into chemical energy; TRY plant functional traits.",
     "source": "TRY Plant Trait Database"},
    {"pokemon": "bulbasaur", "characteristic": "plant_animal_symbiosis",
     "organism": "Mutualistic plant-animal systems", "trait": "mutualism",
     "classification": "functional",
     "scores": {"functional": 0.85, "physiological": 0.70, "morphological": 0.50,
                "behavioral": 0.55, "ecological": 0.85, "evidence": 0.90},
     "evidence": "Documented mutualisms (e.g. myrmecophytes, lichens) couple plant and animal partners.",
     "source": "Mutualism literature / Encyclopedia of Life"},
    {"pokemon": "charmander", "characteristic": "biological_flame",
     "organism": "Thermogenic organisms (e.g. Arum spp., brown adipose tissue)",
     "trait": "biological_heat_production",
     "classification": "speculative",
     "scores": {"functional": 0.60, "physiological": 0.55, "morphological": 0.30,
                "behavioral": 0.50, "ecological": 0.45, "evidence": 0.70},
     "evidence": "No known animal sustains an open flame; thermogenesis (BAT, thermogenic plants) is the closest functional analogue. Flame itself is SPECULATIVE.",
     "source": "Thermogenesis literature — flame mechanism speculative"},
    {"pokemon": "charmander", "characteristic": "ectotherm_thermoregulation",
     "organism": "Lacertilia (lizards)", "trait": "behavioral_thermoregulation",
     "classification": "functional",
     "scores": {"functional": 0.85, "physiological": 0.80, "morphological": 0.70,
                "behavioral": 0.80, "ecological": 0.75, "evidence": 0.94},
     "evidence": "Reptiles behaviourally regulate body temperature via basking and shelter use.",
     "source": "Reptile thermal biology"},
    {"pokemon": "squirtle", "characteristic": "semi_aquatic_adaptation",
     "organism": "Testudines (turtles)", "trait": "semi_aquatic_locomotion",
     "classification": "direct",
     "scores": {"functional": 0.90, "physiological": 0.85, "morphological": 0.88,
                "behavioral": 0.75, "ecological": 0.85, "evidence": 0.96},
     "evidence": "Turtles combine aquatic swimming with terrestrial locomotion and shell-based defence.",
     "source": "Chelonian natural history / Animal Diversity Web"},
    {"pokemon": "pidgeotto", "characteristic": "avian_flight_predation",
     "organism": "Falco / Accipiter (raptors)", "trait": "powered_flight_hunting",
     "classification": "functional",
     "scores": {"functional": 0.92, "physiological": 0.85, "morphological": 0.85,
                "behavioral": 0.88, "ecological": 0.80, "evidence": 0.97},
     "evidence": "AVONET bird morphology/ecology traits; raptor flight, vision and hunting behaviour.",
     "source": "AVONET / raptor ethology"},
    {"pokemon": "caterpie", "characteristic": "herbivorous_larva",
     "organism": "Lepidoptera larvae", "trait": "larval_herbivory",
     "classification": "direct",
     "scores": {"functional": 0.92, "physiological": 0.88, "morphological": 0.90,
                "behavioral": 0.80, "ecological": 0.85, "evidence": 0.96},
     "evidence": "Caterpillar feeding, growth and metamorphosis are directly documented.",
     "source": "Lepidopteran life-history literature"},
    {"pokemon": "gyarados", "characteristic": "large_aquatic_predator",
     "organism": "Large predatory fish (e.g. Esox, Sphyraena)", "trait": "aquatic_predation",
     "classification": "functional",
     "scores": {"functional": 0.90, "physiological": 0.82, "morphological": 0.75,
                "behavioral": 0.85, "ecological": 0.80, "evidence": 0.94},
     "evidence": "EltonTraits trophic data; large piscivores show ambush/chase predation and territoriality.",
     "source": "EltonTraits / predatory fish ethology"},
    {"pokemon": "machop", "characteristic": "muscular_terrestrial_locomotion",
     "organism": "Primates / cursorial mammals", "trait": "musculoskeletal_power",
     "classification": "functional",
     "scores": {"functional": 0.85, "physiological": 0.85, "morphological": 0.70,
                "behavioral": 0.70, "ecological": 0.65, "evidence": 0.93},
     "evidence": "Musculoskeletal scaling: locomotion cost, strength and endurance follow body-mass scaling laws.",
     "source": "BioNumbers / mammalian biomechanics"},
    {"pokemon": "oddish", "characteristic": "plant_like_physiology",
     "organism": "Plantae / geophytes", "trait": "photosynthesis_and_dormancy",
     "classification": "functional",
     "scores": {"functional": 0.88, "physiological": 0.78, "morphological": 0.65,
                "behavioral": 0.35, "ecological": 0.85, "evidence": 0.95},
     "evidence": "Geophytes combine photosynthesis with underground storage and nocturnal activity patterns.",
     "source": "TRY Plant Trait Database"},
    {"pokemon": "abra", "characteristic": "sensory_cognitive_specialization",
     "organism": "Corvidae / cephalopods (cognition analogues)", "trait": "advanced_cognition",
     "classification": "functional",
     "scores": {"functional": 0.75, "physiological": 0.70, "morphological": 0.40,
                "behavioral": 0.80, "ecological": 0.60, "evidence": 0.88},
     "evidence": "Corvid and cephalopod cognition is documented; telekinesis/psychic powers themselves are SPECULATIVE with no real analogue.",
     "source": "Animal cognition literature — psychic mechanism speculative"},
    {"pokemon": "abra", "characteristic": "sleep_dominated_physiology",
     "organism": "Chiroptera (bats) / sleep physiology", "trait": "extended_sleep",
     "classification": "functional",
     "scores": {"functional": 0.80, "physiological": 0.82, "morphological": 0.45,
                "behavioral": 0.70, "ecological": 0.55, "evidence": 0.90},
     "evidence": "Extended sleep/rest cycles and sensory specialisation are documented in bats and other taxa.",
     "source": "Sleep physiology literature"},
]


def analogue_score(scores: dict[str, float],
                   weights: dict[str, float] | None = None) -> float:
    """Spec §7.3 ranking function. Weights must sum to ~1; normalised if not."""
    w = dict(weights or DEFAULT_WEIGHTS)
    total = sum(w.values())
    if total <= 0:
        raise ValueError("analogue weights must sum to a positive value")
    w = {k: v / total for k, v in w.items()}
    return round(
        w["functional"] * scores["functional"]
        + w["physiological"] * scores["physiological"]
        + w["morphological"] * scores["morphological"]
        + w["behavioral"] * scores["behavioral"]
        + w["ecological"] * scores["ecological"]
        + w["evidence"] * scores["evidence"],
        4,
    )


def _to_mapping(row: dict[str, Any],
                weights: dict[str, float] | None = None) -> AnalogueMapping:
    return AnalogueMapping(
        pokemon=row["pokemon"],
        pokemon_characteristic=row["characteristic"],
        analogue_organism=row["organism"],
        analogue_trait=row["trait"],
        classification=Confidence(row["classification"]),
        functional_similarity=row["scores"]["functional"],
        physiological_similarity=row["scores"]["physiological"],
        morphological_similarity=row["scores"]["morphological"],
        behavioral_similarity=row["scores"]["behavioral"],
        ecological_similarity=row["scores"]["ecological"],
        evidence_quality=row["scores"]["evidence"],
        score=analogue_score(row["scores"], weights),
        evidence=row["evidence"],
        source=row["source"],
    )


def discover_analogues(pokemon: str, min_score: float = 0.0,
                       weights: dict[str, float] | None = None,
                       limit: int = 20) -> list[AnalogueMapping]:
    """Rank seeded analogues for a species by AnalogueScore (descending)."""
    name = pokemon.lower()
    results = [_to_mapping(r, weights) for r in SEEDED_ANALOGUES
               if r["pokemon"] == name]
    results = [r for r in results if (r.score or 0) >= min_score]
    results.sort(key=lambda m: m.score or 0, reverse=True)
    return results[:limit]


def discover_for_characteristics(pokemon: str, characteristics: list[str],
                                 weights: dict[str, float] | None = None
                                 ) -> list[AnalogueMapping]:
    """Concept-extraction style lookup: match by characteristic keywords."""
    wanted = {c.lower() for c in characteristics}
    rows = [r for r in SEEDED_ANALOGUES
            if r["pokemon"] == pokemon.lower()
            and (r["characteristic"] in wanted
                 or any(w in r["characteristic"] for w in wanted))]
    out = [_to_mapping(r, weights) for r in rows]
    out.sort(key=lambda m: m.score or 0, reverse=True)
    return out
