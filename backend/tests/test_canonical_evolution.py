"""Milestone 3 Part B tests — canonical individual evolution.

Chain parsing (10 benchmarks + Eevee/Magikarp/baby Pichu spot
checks), trigger gating (level/item/friendship/trade), transformation
preserving lineage + identity with re-derived physiology, pre-
evolution restrictions, and no interference with Part A statistics
(population frequencies unchanged by a canonical evolution event).
"""
from __future__ import annotations

import pytest

from app.canonical_evolution import chains as C
from app.canonical_evolution import evolution as E
from app.canonical_evolution import stages as ST
from app.canonical_evolution import triggers as TR
from app.genetics.models import BirthRecord
from app.genetics.pedigree import PEDIGREE
from app.population.frequencies import allele_frequency

BENCHMARKS = ["pikachu", "bulbasaur", "charmander", "squirtle",
              "pidgeotto", "caterpie", "gyarados", "machop", "oddish", "abra"]


def _facts(species, **over):
    facts = {"id": f"{species}_001", "species": species, "dev_stage": "adult",
             "mature": True, "energy": 0.9, "injury": 0.0, "age_ticks": 100}
    facts.update(over)
    return facts


# ----------------------------------------------------------------------
# Chain parsing
# ----------------------------------------------------------------------

def test_chains_cover_all_benchmarks():
    for species in BENCHMARKS:
        chain = C.get_chain(species)
        assert chain is not None, species
        assert chain["classification"] == "canonical_fictional_data"
        assert chain["chain_id"]


def test_chain_spot_checks_across_generations():
    # Caterpie -> Metapod -> Butterfree (level 7, level 10).
    chain = C.get_chain("caterpie")
    species = C.chain_species(chain)
    assert species == ["caterpie", "metapod", "butterfree"]
    # Pidgey -> Pidgeotto -> Pidgeot (level 18, level 36).
    assert C.chain_species(C.get_chain("pidgey")) == ["pidgey", "pidgeotto", "pidgeot"]
    # Magikarp -> Gyarados (level 20).
    assert C.chain_species(C.get_chain("magikarp")) == ["magikarp", "gyarados"]
    # Abra -> Kadabra -> Alakazam (level 16, trade).
    assert C.chain_species(C.get_chain("abra")) == ["abra", "kadabra", "alakazam"]
    # Eevee's eight branches.
    eevee = C.chain_species(C.get_chain("eevee"))
    assert set(eevee) == {"eevee", "vaporeon", "jolteon", "flareon", "espeon",
                          "umbreon", "leafeon", "glaceon", "sylveon"}
    # Baby Pichu is the root of the Pikachu chain.
    assert C.chain_species(C.get_chain("pikachu")) == ["pichu", "pikachu", "raichu"]
    info = C.species_info("pichu")
    assert info is not None and info["is_baby"] is True


def test_chain_trigger_details_are_canonical_data():
    chain = C.get_chain("bulbasaur")
    root = chain["root"]
    edge = root["evolves_to"][0]
    assert edge["to_species"] == "ivysaur"
    detail = edge["details"][0]
    assert detail["trigger"] == "level-up"
    assert detail["min_level"] == 16
    assert detail["classification"] == "canonical_fictional_data"


def test_stages_and_pre_evolutions():
    pichu = ST.stage_for("pichu")
    assert pichu["is_baby"] is True
    assert pichu["stage_label"] == "baby"
    assert pichu["evolves_to"] == ["pikachu"]
    assert "cannot breed" in " ".join(pichu["restrictions"])
    raichu = ST.stage_for("raichu")
    assert raichu["is_final"] is True
    assert raichu["pre_evolution"] == "pikachu"
    assert raichu["stage_index"] == 2
    assert C.get_chain("raichu") is not None
    # Unknown species -> no stage, never invented.
    assert ST.stage_for("missingno") is None
    assert C.get_chain("missingno") is None


# ----------------------------------------------------------------------
# Trigger gating
# ----------------------------------------------------------------------

def test_trigger_gating_level_item_friendship_trade():
    # Level-up: caterpie -> metapod at 7.
    r = E.evaluate_eligibility(_facts("caterpie"), {"trigger": "level-up", "level": 7})
    assert r["eligible"] and r["target_species"] == "metapod"
    r = E.evaluate_eligibility(_facts("caterpie"), {"trigger": "level-up", "level": 6})
    assert not r["eligible"]
    # Item: pikachu -> raichu with a thunder stone; wrong stone blocks.
    r = E.evaluate_eligibility(_facts("pikachu"), {"trigger": "use-item", "item": "thunder-stone"})
    assert r["eligible"] and r["target_species"] == "raichu"
    r = E.evaluate_eligibility(_facts("pikachu"), {"trigger": "use-item", "item": "water-stone"})
    assert not r["eligible"]
    # Friendship + time of day: eevee -> espeon (day) / umbreon (night).
    ctx_day = {"trigger": "level-up", "happiness": 200, "time_of_day": "day"}
    r = E.evaluate_eligibility(_facts("eevee"), ctx_day)
    assert r["eligible"] and r["target_species"] == "espeon"
    ctx_night = {"trigger": "level-up", "happiness": 200, "time_of_day": "night"}
    r = E.evaluate_eligibility(_facts("eevee"), ctx_night)
    assert r["eligible"] and r["target_species"] == "umbreon"
    # Low happiness blocks both.
    r = E.evaluate_eligibility(_facts("eevee"), {"trigger": "level-up", "happiness": 50, "time_of_day": "day"})
    assert not r["eligible"]
    # Trade: kadabra -> alakazam on trade; level-up does not.
    r = E.evaluate_eligibility(_facts("kadabra"), {"trigger": "trade", "traded": True})
    assert r["eligible"] and r["target_species"] == "alakazam"
    r = E.evaluate_eligibility(_facts("kadabra"), {"trigger": "level-up", "level": 40})
    assert not r["eligible"]
    # Unknown trigger kinds never satisfy.
    ok, reasons = TR.trigger_satisfied({"trigger": "phase-of-moon"}, {"trigger": "phase-of-moon"})
    assert not ok and "unsupported" in reasons[0]


def test_eligibility_guards_cannot_be_bypassed():
    # Immature / juvenile cannot evolve.
    r = E.evaluate_eligibility(_facts("caterpie", dev_stage="juvenile", mature=False),
                               {"trigger": "level-up", "level": 7})
    assert not r["eligible"]
    # Low energy blocks.
    r = E.evaluate_eligibility(_facts("caterpie", energy=0.2),
                               {"trigger": "level-up", "level": 7})
    assert not r["eligible"]
    # Severe injury blocks.
    r = E.evaluate_eligibility(_facts("caterpie", injury=0.8),
                               {"trigger": "level-up", "level": 7})
    assert not r["eligible"]
    # Final stage cannot evolve.
    r = E.evaluate_eligibility(_facts("raichu"), {"trigger": "level-up", "level": 99})
    assert not r["eligible"]
    # No trigger context -> ineligible.
    r = E.evaluate_eligibility(_facts("caterpie"), {})
    assert not r["eligible"]
    # evolve_organism_record raises on ineligible (API maps to 422).
    with pytest.raises(ValueError):
        E.evolve_organism_record(_facts("caterpie"), {"trigger": "level-up", "level": 6})


def test_pre_evolution_restrictions():
    # A baby CAN evolve forward (Pichu -> Pikachu on friendship).
    r = E.evaluate_eligibility(_facts("pichu", age_ticks=100),
                               {"trigger": "level-up", "happiness": 220})
    assert r["eligible"] and r["target_species"] == "pikachu"
    # ...but the baby restriction is on breeding, and it is recorded
    # in the stage metadata, not as an evolution block.
    assert ST.stage_for("pichu")["is_baby"] is True


# ----------------------------------------------------------------------
# Transformation preserves identity + lineage, re-derives physiology
# ----------------------------------------------------------------------

def test_evolve_preserves_identity_and_lineage():
    E.clear_events()
    facts = _facts("pikachu", id="pikachu_007")
    facts["lineage_id"] = "lin_pikachu_007"
    event = E.evolve_organism_record(facts, {"trigger": "use-item", "item": "thunder-stone"})
    assert event["organism_id"] == "pikachu_007"
    assert event["lineage_id"] == "lin_pikachu_007"
    assert event["from_species"] == "pikachu"
    assert event["to_species"] == "raichu"
    assert event["identity_preserved"] is True
    assert event["classification"] == "canonical_fictional_data"
    assert E.evolution_events("pikachu_007")[0]["to_species"] == "raichu"


def test_canonical_evolution_does_not_change_population_frequencies():
    """Part A / Part B non-interference: a canonical evolution
    changes an organism's species label, never its genotype, so
    allele frequencies computed from the pedigree are identical
    before and after the event."""
    from app.genetics import genome as G
    from app.genetics import traits as T
    from app.models import PhysiologyParams
    PEDIGREE.clear()
    base = PhysiologyParams()
    for i, gt in enumerate(["TT", "Tt", "tt", "Tt"]):
        g = G.homozygous_genotype("pikachu", {"THERM": gt}, seed=7)
        PEDIGREE.record_birth(BirthRecord(
            organism_id=f"pikachu_{i}", species="pikachu", genotype=g,
            trait_values=T.trait_values(g, base, 0.5), generation=0,
            deme="forest"))
    before = {l: allele_frequency(list(PEDIGREE.records.values()), l, "forest")
              for l in ["THERM", "SIZE", "METAB"]}
    # Evolve one organism canonically (API-level record).
    E.evolve_organism_record(
        {"id": "pikachu_0", "species": "pikachu", "dev_stage": "adult",
         "mature": True, "energy": 0.9, "injury": 0.0, "age_ticks": 100},
        {"trigger": "use-item", "item": "thunder-stone"})
    after = {l: allele_frequency(list(PEDIGREE.records.values()), l, "forest")
             for l in ["THERM", "SIZE", "METAB"]}
    assert before == after
