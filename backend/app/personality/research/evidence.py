"""Personality Evidence Registry (PPIL 1.0 hand-curated 10 species,
scaled to all 151 Gen 1 species in PPIL 1.2).

Sources actually used (accessed 2026-12-11):
- Live PokéAPI `pokemon-species/{species}`: English Pokédex flavor-text
  entries across game versions, genus, habitat, capture_rate,
  base_happiness, egg groups.
- Repo `backend/data/seed_benchmarks.json` (PokéAPI-derived): types,
  base stats, habitat, social_model grouping, archetype.

Integrity rules: observations below are independently written factual
paraphrases with source references — no copied dialogue/scripts/manga.
Conflicting portrayals (e.g. Pikachu gathering socially vs. discharging
when angered) are kept as separate records, never averaged. Records
marked `inference` are low-confidence model judgements, flagged as such.
Kernel trait values trace to these records or are flagged low-confidence.
"""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

from ..models.traits import EvidenceRecord

logger = logging.getLogger(__name__)

_API = "https://pokeapi.co/api/v2/pokemon-species/"


def _e(species, trait, observation, source, confidence,
       source_type="pokedex", evidence_type="described_behavior",
       scope="species", generalization=True):
    return EvidenceRecord(
        id=f"{species}-{trait}-{int(hashlib.md5(f'{species}|{trait}|{observation}'.encode()).hexdigest()[:6],16) % 10**6:06d}",
        species=species, trait=trait, observation=observation,
        source_type=source_type, source=source, evidence_type=evidence_type,
        confidence=confidence, scope=scope,
        species_generalization=generalization,
        provenance=_API + species,
        license_status="reference_only_paraphrased; Pokemon IP separate")


def _dex(species, versions):
    return f"PokéAPI pokemon-species/{species} flavor_text_entries ({versions}), paraphrased"


EVIDENCE: list[EvidenceRecord] = [
    # --- pikachu: social gathering AND defensive discharge both preserved ---
    _e("pikachu", "sociability", "Groups of Pikachu gathering together is described as a normal occurrence.", _dex("pikachu", "red"), 0.7),
    _e("pikachu", "curiosity", "Described as monitoring its surroundings with raised tail and reacting to novel objects it encounters.", _dex("pikachu", "yellow, ruby"), 0.7),
    _e("pikachu", "aggression", "Described as discharging stored electricity immediately when angered and biting if its tail is yanked — a defensive, reactive portrayal that coexists with the social one.", _dex("pikachu", "crystal, yellow"), 0.75),
    _e("pikachu", "adaptability", "Described as using electricity instrumentally, e.g. roasting hard berries to make them edible; characterised as intelligent.", _dex("pikachu", "gold"), 0.6),
    _e("pikachu", "reactivity", "Emotional arousal (anger, being startled awake) is described as producing immediate electrical discharge.", _dex("pikachu", "crystal, sapphire"), 0.65),
    _e("pikachu", "sociability", "Repo benchmark social_model grouping is small_groups; capture_rate 190 and base_happiness 70 in game data suggest a comparatively approachable species.", "seed_benchmarks.json; PokéAPI game_data", 0.55, source_type="game_data", evidence_type="game_mechanic"),
    # --- bulbasaur ---
    _e("bulbasaur", "persistence", "Described as able to go days without eating, drawing on stored bulb energy.", _dex("bulbasaur", "yellow"), 0.7),
    _e("bulbasaur", "playfulness", "Described napping in bright sunlight while its seed grows — a calm, low-arousal portrayal.", _dex("bulbasaur", "ruby"), 0.55),
    _e("bulbasaur", "independence", "Repo benchmark grouping is solitary_or_pairs; plant-animal composite archetype with photosynthetic reserve.", "seed_benchmarks.json", 0.5, source_type="repo_benchmark", evidence_type="inference", generalization=False),
    _e("bulbasaur", "aggression", "No aggressive behaviour is described in the sampled Pokédex entries; low aggression is a low-confidence inference from absence, not a stated fact.", _dex("bulbasaur", "red..firered sample"), 0.35, source_type="inference", evidence_type="inference", generalization=False),
    # --- charmander ---
    _e("charmander", "reactivity", "Tail flame is described as an indicator of emotions: wavering when happy/enjoying itself, blazing when enraged.", _dex("charmander", "ruby, emerald"), 0.75),
    _e("charmander", "aggression", "Enraged state is explicitly described (flame burns fiercely), though no predatory behaviour is described.", _dex("charmander", "ruby"), 0.55),
    _e("charmander", "adaptability", "Described as preferring hot places, with steam spouting from its tail in rain — environmental sensitivity.", _dex("charmander", "red"), 0.6),
    _e("charmander", "persistence", "Flame vigour is tied to life force/health and persists even when wet if healthy.", _dex("charmander", "crystal, gold"), 0.55),
    # --- squirtle ---
    _e("squirtle", "courage", "Described as withdrawing into its shell when in danger or threatened rather than confronting — a defensive-avoidant portrayal.", _dex("squirtle", "yellow, crystal"), 0.7),
    _e("squirtle", "aggression", "Described spraying water/foam at prey and when threatened; aggression appears defensive/foraging, not territorial.", _dex("squirtle", "red, yellow, crystal"), 0.6),
    _e("squirtle", "adaptability", "Shell shape described as minimising water resistance for high-speed swimming; bounces back out when poked.", _dex("squirtle", "ruby, silver"), 0.55),
    _e("squirtle", "playfulness", "Playfulness is not directly described; a moderate value is a low-confidence inference from the resilient, bouncy portrayal.", _dex("squirtle", "silver"), 0.3, source_type="inference", evidence_type="inference", generalization=False),
    # --- pidgeotto ---
    _e("pidgeotto", "aggression", "Described as very protective of a sprawling territory, fiercely pecking intruders and showing no mercy to violators.", _dex("pidgeotto", "red, ruby, emerald"), 0.85),
    _e("pidgeotto", "independence", "Described constantly flying around a large territory alone in search of prey, carrying prey to its nest.", _dex("pidgeotto", "yellow, silver"), 0.75),
    _e("pidgeotto", "persistence", "Described as full of vitality, patrolling continuously with outstanding vision and a sharp lookout.", _dex("pidgeotto", "yellow, gold, crystal"), 0.7),
    _e("pidgeotto", "sociability", "Repo benchmark grouping is small_groups, which sits in tension with the solitary territorial Pokédex portrayal; both are preserved.", "seed_benchmarks.json", 0.45, source_type="repo_benchmark", evidence_type="inference", generalization=False),
    # --- caterpie ---
    _e("caterpie", "courage", "Defence is described as releasing a horrible stench and camouflaging in foliage — avoidance/deterrence, not confrontation.", _dex("caterpie", "yellow, gold, crystal"), 0.75),
    _e("caterpie", "persistence", "Described as tirelessly/tenaciously climbing slopes, walls and trees to forage.", _dex("caterpie", "red, silver"), 0.75),
    _e("caterpie", "curiosity", "Voracious appetite described, devouring leaves bigger than its body; foraging drive is high, exploratory curiosity is inferred.", _dex("caterpie", "ruby, emerald"), 0.5),
    _e("caterpie", "aggression", "No offensive aggression described; capture_rate 255 (maximum) in game data suggests a very non-resistant species.", "PokéAPI game_data", 0.6, source_type="game_data", evidence_type="game_mechanic"),
    # --- gyarados ---
    _e("gyarados", "aggression", "Described across many versions as vicious, rampaging, and remaining enraged until everything around it is demolished; rampages recorded lasting a month.", _dex("gyarados", "red, yellow, silver, sapphire"), 0.9),
    _e("gyarados", "persistence", "Rage is described as not calming until destruction is complete — extreme persistence of arousal, implying very slow emotional recovery.", _dex("gyarados", "silver, sapphire"), 0.8),
    _e("gyarados", "recovery", "Slow recovery inferred from month-long rampage records.", _dex("gyarados", "sapphire"), 0.65, source_type="inference", evidence_type="inference", generalization=False),
    _e("gyarados", "sociability", "Described as rarely seen in the wild; repo grouping solitary_or_pairs. Habitat differs between sources (repo: sea; live PokéAPI: waters-edge) — preserved, not resolved.", "seed_benchmarks.json; PokéAPI", 0.55, source_type="game_data", evidence_type="game_mechanic"),
    _e("gyarados", "empathy", "Wildly violent nature is attributed in-universe to brain restructuring on evolution; near-zero empathy is a model inference from the rampage descriptions.", _dex("gyarados", "ruby"), 0.45, source_type="inference", evidence_type="inference", generalization=False),
    # --- machop ---
    _e("machop", "persistence", "Described as loving to work out, training in all martial-arts styles, never satisfied even after training hard all day.", _dex("machop", "red, yellow, silver"), 0.85),
    _e("machop", "curiosity", "Some individuals are described as travelling the world seeking to master all martial arts — exploratory, goal-directed behaviour.", _dex("machop", "sapphire"), 0.6),
    _e("machop", "courage", "Very powerful despite small size; mastery of many martial arts described as making it very tough.", _dex("machop", "yellow"), 0.65),
    _e("machop", "aggression", "Strength is framed as training/self-improvement rather than hostility; moderate aggression is a low-confidence inference.", _dex("machop", "red, gold"), 0.4, source_type="inference", evidence_type="inference", generalization=False),
    # --- oddish ---
    _e("oddish", "independence", "Described burying itself in soil by day and wandering alone at night scattering seeds.", _dex("oddish", "red, gold, ruby"), 0.75),
    _e("oddish", "courage", "Described staying still/underground by day to avoid the sun and shrieking if yanked from the ground — avoidant portrayal.", _dex("oddish", "yellow, crystal"), 0.65),
    _e("oddish", "curiosity", "Described roaming far and wide at night and searching for fertile soil — nocturnal exploration.", _dex("oddish", "silver, sapphire"), 0.6),
    _e("oddish", "sociability", "No social behaviour described in sampled entries; capture_rate 255 suggests low resistance. Low sociability is a low-confidence inference.", "PokéAPI game_data; pokedex sample", 0.4, source_type="inference", evidence_type="inference", generalization=False),
    # --- abra ---
    _e("abra", "courage", "Described as sensing impending danger/attacks and teleporting to safety, even while asleep — escape-first portrayal.", _dex("abra", "red, gold, ruby"), 0.85),
    _e("abra", "independence", "Sleeps 18 hours a day and moves by teleportation; repo grouping solitary_or_pairs. Habitat differs between sources (repo: grassland; live PokéAPI: urban) — preserved.", _dex("abra", "yellow, sapphire"), 0.7),
    _e("abra", "empathy", "Mind-reading ability is described; whether that implies empathy is not stated — moderate empathy is a flagged low-confidence inference.", _dex("abra", "red"), 0.3, source_type="inference", evidence_type="inference", generalization=False),
    _e("abra", "persistence", "Sleep need is described as absolute: without 18 hours it loses telekinetic ability — low sustained-activity persistence.", _dex("abra", "sapphire"), 0.65),
    _e("abra", "adaptability", "Random teleportation and self-hypnosis to enable escape suggest flexible avoidance strategies.", _dex("abra", "silver, crystal"), 0.55),
]

# PPIL 1.2 scale-up: generated profiles for the other 141 Gen 1
# species, produced by scripts/generate_ppil_profiles.py using the
# same method (PokéAPI flavor-text theme lexicon, paraphrase-only +
# game data + repo benchmarks). The 10 hand-curated species above are
# excluded from the generated file and remain authoritative. A
# missing/corrupt generated file degrades to the original 10 with a
# warning — never a crash.
_GENERATED_FILE = (Path(__file__).resolve().parents[3]
                   / "data" / "ppil_species_profiles.json")


def _load_generated_profiles() -> dict:
    try:
        payload = json.loads(_GENERATED_FILE.read_text())
        profiles = payload.get("profiles", {})
        if not isinstance(profiles, dict):
            raise ValueError("profiles is not an object")
        return profiles
    except Exception as exc:  # noqa: BLE001 - degrade, never crash import
        logger.warning("PPIL generated profiles unavailable (%s); "
                       "serving hand-curated species only", exc)
        return {}


GENERATED_PROFILES: dict = _load_generated_profiles()

for _species, _profile in sorted(GENERATED_PROFILES.items()):
    for _raw in _profile.get("evidence", []):
        EVIDENCE.append(EvidenceRecord(**_raw))

_BY_SPECIES: dict[str, list[EvidenceRecord]] = {}
for _rec in EVIDENCE:
    _BY_SPECIES.setdefault(_rec.species, []).append(_rec)


def evidence_for(species: str) -> list[EvidenceRecord]:
    return list(_BY_SPECIES.get(species.lower(), []))


def evidence_by_id(record_id: str) -> EvidenceRecord | None:
    return next((r for r in EVIDENCE if r.id == record_id), None)
