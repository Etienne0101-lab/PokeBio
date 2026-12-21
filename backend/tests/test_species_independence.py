"""Architecture guard: the base system is species-independent.

A synthetic novel species (never in any registry) must run through
the core simulation, PPIL, OSIA, PUCP, chronotype, HLEE affinity and
reproduction compatibility by supplying a profile only — no core
code edits. Curated species tables are profile-layer data with
generic fallbacks, never logic branches in the base layers.
"""
import re
from pathlib import Path

from app.communication.repertoire import repertoire_for
from app.evolution.models import OrganismDescriptor
from app.evolution.reproduction import check_compatibility
from app.hlee.affinity import affinity
from app.models import (BehaviorNode, BehaviorRule, CanonicalData,
                        Habitat, OrganismProfile, Provenance)
from app.personality.engines.generator import generate_individual
from app.personality.synthesis.kernels import derived_kernel, get_kernel
from app.routers.habitats import _HABITATS
from app.simulation.daynight import chronotype_for
from app.simulation.ecology_relations import derive_relations
from app.simulation.ecosystem import EcosystemModel


def _profile(name, weight, diet, types):
    return OrganismProfile(
        id=name, pokemon=name,
        canonical_data=CanonicalData(types=types, weight_kg=weight,
                                     height_m=1.0),
        data_provenance=Provenance(source="synthetic_test"),
        behavior_tree=BehaviorNode(name="root", type="selector"),
        behavior_rules=[BehaviorRule(
            behavior="seek_food", trigger="hunger",
            physiological_need=0.6, relevance=0.8, opportunity=0.7,
            preference=0.6)],
        habitat=Habitat(name="Test Forest", biome="temperate_forest"),
        ecology={"diet": diet})


def _novel_profiles():
    return {
        "novelpredator": _profile("novelpredator", 80.0, "carnivore",
                                  ["normal"]),
        "novelprey": _profile("novelprey", 5.0, "herbivore", ["grass"]),
        "novelgrazer": _profile("novelgrazer", 6.0, "herbivore",
                                ["grass"]),
    }


def test_novel_species_relations_derived_from_profile():
    pred, comp = derive_relations(_novel_profiles())
    assert "novelprey" in pred["novelpredator"]
    assert "novelgrazer" in comp["novelprey"]


def test_novel_species_runs_core_end_to_end():
    profiles = _novel_profiles()
    model = EcosystemModel(
        profiles, _HABITATS["temperate_forest"],
        {"novelpredator": 2, "novelprey": 6, "novelgrazer": 4},
        seed=42, personalities=True, osia=True, communication=True,
        day_night=True, mortality=True)
    result = model.run(30)
    assert result["steps_run"] == 30
    assert result["metrics"]["population"] > 0
    # PPIL attached via derived kernel, not skipped.
    assert all(a.personality is not None for a in model.agents if a.alive)
    assert "novelprey" in model.predator_prey["novelpredator"]


def test_novel_species_subsystem_fallbacks():
    kernel = get_kernel("novelprey")
    assert kernel.species == "novelprey"
    assert kernel.confidence == derived_kernel("novelprey").confidence
    individual = generate_individual("novelprey", seed=1, index=0)
    assert individual.species == "novelprey"
    assert repertoire_for("novelprey")["modalities"]
    assert chronotype_for("novelprey").provenance == "default"
    aff = affinity("novelprey", ["sunny"], types=["grass"],
                   abilities=["chlorophyll"])
    assert "error" not in aff and aff["affinity_score"] > 0


def test_universal_breeder_is_data_not_species_name():
    rules = {"ditto_compatibility": {
        "universal_breeder_species": ["novelshifter"]}}
    a = OrganismDescriptor(species="novelshifter", sex="genderless",
                           mature=True, energy=0.9,
                           reproductive_drive=0.9)
    b = OrganismDescriptor(species="novelprey", sex="genderless",
                           mature=True, energy=0.9,
                           reproductive_drive=0.9)
    result = check_compatibility(a, b, egg_groups_a=[], egg_groups_b=[],
                                 rules=rules)
    assert result.ditto_involved
    assert not any("egg-group" in block for block in result.blocks)


def test_base_layers_have_no_species_logic_branches():
    """Guard: core logic files must not branch on species names.

    Curated data tables (kernels, chronotypes, repertoires, analogue
    rules, seed data, evidence) are profile-layer data and excluded;
    they all sit behind generic fallbacks proven above.
    """
    app = Path(__file__).resolve().parents[1] / "app"
    logic_files = [
        "simulation/ecosystem.py", "simulation/world_sync.py",
        "social_intelligence/engine.py", "evolution/reproduction.py",
        "genetics/genetics_api.py", "hlee/affinity.py",
        "evolution/evolution_api.py",
        "moveforge/planner.py", "living_world/core.py",
    ]
    species = ["pikachu", "bulbasaur", "gyarados", "pidgeotto",
               "oddish", "ditto", "eevee"]
    pattern = re.compile(
        r"""(?:==|!=|in)\s*\(?\s*["'](?:%s)["']""" % "|".join(species))
    offenders = []
    for rel in logic_files:
        text = (app / rel).read_text()
        # Presentation fallback cast in living_world is labelled UI
        # data, not simulation logic; exclude that one assignment.
        text = re.sub(r"cast = \[.*?\]", "cast = []", text, flags=re.S)
        for i, line in enumerate(text.splitlines(), 1):
            if pattern.search(line):
                offenders.append(f"{rel}:{i}:{line.strip()}")
    assert offenders == []
