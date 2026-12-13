"""Organism store: seed benchmarks + in-memory project persistence (v1.0).

Persistence: SQLite by default (DATABASE_URL); the store loads the 151
seeded Gen 1 benchmarks from backend/data/seed_benchmarks.json and keeps
user-created/edited profiles in a JSON file under backend/data/ so the
platform works with zero external services. Postgres migration path is
documented in docs/ARCHITECTURE.md.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..models import OrganismProfile
from .analogue_engine import discover_analogues
from .behavior_engine import default_behavior_rules, default_behavior_tree
from .validation import validate_organism

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
SEED_FILE = DATA_DIR / "seed_benchmarks.json"
USER_FILE = DATA_DIR / "organisms_user.json"


def _load_seed_profiles() -> dict[str, OrganismProfile]:
    profiles: dict[str, OrganismProfile] = {}
    if not SEED_FILE.exists():
        return profiles
    raw = json.loads(SEED_FILE.read_text())
    for entry in raw.get("benchmarks", []):
        try:
            profiles[entry["pokemon"]] = _profile_from_seed(entry)
        except Exception:
            continue
    return profiles


def _profile_from_seed(entry: dict[str, Any]) -> OrganismProfile:
    from ..models import (AnalogueMapping, BehaviorNode, BehaviorRule, CanonicalData,
                          Habitat, OrganismProfile, Personality, PhysiologyParams,
                          PhysiologyState, Provenance, SpecializedOrgan)
    analogues = [AnalogueMapping(**a) for a in entry.get("analogues", [])]
    for a in analogues:
        from .analogue_engine import analogue_score
        a.score = analogue_score({
            "functional": a.functional_similarity,
            "physiological": a.physiological_similarity,
            "morphological": a.morphological_similarity,
            "behavioral": a.behavioral_similarity,
            "ecological": a.ecological_similarity,
            "evidence": a.evidence_quality})
    def node(d: dict[str, Any]) -> BehaviorNode:
        return BehaviorNode(name=d["name"], type=d["type"],
                            description=d.get("description"),
                            energy_cost=d.get("energy_cost", 0.0),
                            duration_s=d.get("duration_s", 0.0),
                            children=[node(c) for c in d.get("children", [])])
    profile = OrganismProfile(
        id=f"org_{entry['pokemon']}",
        pokemon=entry["pokemon"],
        canonical_data=CanonicalData(**entry["canonical_data"]),
        data_provenance=Provenance(**entry["data_provenance"]),
        analogues=analogues,
        physiology=PhysiologyState(**entry.get("physiology", {})),
        physiology_params=PhysiologyParams(**entry.get("physiology_params", {})),
        specialized_organs=[SpecializedOrgan(**o)
                            for o in entry.get("specialized_organs", [])],
        behavior_tree=node(entry["behavior_tree"]) if entry.get("behavior_tree")
        else default_behavior_tree(entry["pokemon"]),
        behavior_rules=[BehaviorRule(**r) for r in entry.get("behavior_rules", [])]
        or default_behavior_rules(),
        personality=Personality(**entry.get("personality", {})),
        habitat=Habitat(**entry["habitat"]),
        ecology=entry.get("ecology", {}),
        social_model=entry.get("social_model", {}),
        morphology=entry.get("morphology", {}),
    )
    profile.validation = validate_organism(profile).model_dump(mode="json")
    return profile


class OrganismStore:
    def __init__(self) -> None:
        self._profiles: dict[str, OrganismProfile] = _load_seed_profiles()
        # Clones keyed by profile id, kept apart from the species
        # catalogue so cloning never overwrites the species profile.
        self._clones: dict[str, OrganismProfile] = {}
        self._load_user()

    def _load_user(self) -> None:
        if USER_FILE.exists():
            try:
                for raw in json.loads(USER_FILE.read_text()):
                    p = OrganismProfile(**raw)
                    if "_clone" in p.id:
                        self._clones[p.id] = p
                    else:
                        self._profiles[p.pokemon] = p
            except Exception:
                pass

    def _save_user(self) -> None:
        user = [p.model_dump(mode="json") for p in
                (*self._profiles.values(), *self._clones.values())
                if p.id.startswith("org_user_")]
        USER_FILE.write_text(json.dumps(user, indent=2))

    def add_clone(self, profile: OrganismProfile) -> OrganismProfile:
        profile.validation = validate_organism(profile).model_dump(mode="json")
        self._clones[profile.id] = profile
        self._save_user()
        return profile

    def get_clone(self, clone_id: str) -> OrganismProfile | None:
        return self._clones.get(clone_id)

    def list(self) -> list[OrganismProfile]:
        return list(self._profiles.values())

    def get(self, pokemon: str) -> OrganismProfile | None:
        return self._profiles.get(pokemon.lower())

    def upsert(self, profile: OrganismProfile) -> OrganismProfile:
        profile.validation = validate_organism(profile).model_dump(mode="json")
        self._profiles[profile.pokemon] = profile
        if profile.id.startswith("org_user_"):
            self._save_user()
        return profile

    def generate(self, pokemon: str, canonical: dict[str, Any]) -> OrganismProfile:
        """Generate a profile from canonical data + seeded analogues."""
        from ..models import (CanonicalData, Habitat, OrganismProfile, Provenance)
        existing = self.get(pokemon)
        if existing is not None:
            return existing
        c = canonical["canonical_data"]
        analogues = discover_analogues(pokemon)
        habitat = Habitat(name="Temperate Forest", biome="temperate_forest",
                          description="Default generated habitat; edit in Habitat Builder.")
        profile = OrganismProfile(
            id=f"org_user_{pokemon}", pokemon=pokemon,
            canonical_data=CanonicalData(**c),
            data_provenance=Provenance(**canonical["data_provenance"]),
            analogues=analogues,
            behavior_tree=default_behavior_tree(pokemon),
            behavior_rules=default_behavior_rules(),
            habitat=habitat,
        )
        return self.upsert(profile)


STORE = OrganismStore()
