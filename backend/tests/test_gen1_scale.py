"""Gen 1 scale-up tests: canonical evolution + analogues at 151.

Chains seeded for every dex 1-151 (later-generation members flagged,
never benchmarked); analogues for 149/151 with honest labelling and
explicit no-analogue records for porygon/mewtwo; original 10 seeded
benchmarks/analogues unchanged in kind.
"""
from __future__ import annotations

import json
from pathlib import Path

from app.canonical_evolution import chains as C
from app.canonical_evolution import stages as ST
from app.services.analogue_engine import (GENERATED_ANALOGUES,
                                          NO_ANALOGUE_RECORDS,
                                          SEEDED_ANALOGUES,
                                          analogue_coverage,
                                          discover_analogues)
from app.services.analogue_rules import SEEDED_SPECIES

SEED = Path(__file__).resolve().parent.parent / "data" / "seed_benchmarks.json"


def _benchmarks():
    return {e["pokemon"]: e
            for e in json.loads(SEED.read_text())["benchmarks"]}


# ----------------------------------------------------------------------
# Canonical evolution coverage
# ----------------------------------------------------------------------

def test_all_gen1_species_have_seeded_chains():
    cov = C.coverage()
    assert cov["gen1_species_seeded"] == 151
    assert cov["gen1_species_total"] == 151
    assert cov["seeded_chains"] == 78
    for entry in _benchmarks().values():
        chain = C.get_chain(entry["pokemon"])
        assert chain is not None, entry["pokemon"]
        assert entry["pokemon"] in C.chain_species(chain)


def test_later_generation_members_flagged_not_benchmarked():
    # Eevee -> Espeon/Umbreon (Gen 2) etc. are canonical chain data.
    chain = C.get_chain("eevee")
    nodes = {}

    def walk(node):
        nodes[node["species"]] = node
        for edge in node["evolves_to"]:
            walk(edge["node"])
    walk(chain["root"])
    assert nodes["eevee"]["generation_1"] is True
    assert nodes["eevee"]["national_dex_number"] == 133
    assert nodes["espeon"]["generation_1"] is False
    assert nodes["espeon"]["national_dex_number"] == 196
    assert nodes["sylveon"]["generation_1"] is False
    # No benchmarks invented for later-generation members.
    benchmarks = _benchmarks()
    for name in ("espeon", "umbreon", "steelix", "scizor", "crobat",
                 "politoed", "slowking", "kingdra", "blissey", "porygon2"):
        assert name not in benchmarks
        assert ST.stage_for(name)["generation_1"] is False
    cov = C.coverage()
    assert cov["later_generation_chain_members"] == 37


def test_chain_spot_checks_still_pass():
    assert C.chain_species(C.get_chain("magikarp")) == ["magikarp", "gyarados"]
    assert C.chain_species(C.get_chain("pikachu")) == ["pichu", "pikachu", "raichu"]
    assert ST.stage_for("pichu")["is_baby"] is True
    eevee = C.chain_species(C.get_chain("eevee"))
    assert len(eevee) == 9  # eevee + 8 branches
    # Newly seeded lines: trade+item, friendship, stone branches.
    assert C.chain_species(C.get_chain("onix")) == ["onix", "steelix"]
    assert C.chain_species(C.get_chain("scyther")) == ["scyther", "scizor", "kleavor"]
    assert set(C.chain_species(C.get_chain("poliwag"))) == {
        "poliwag", "poliwhirl", "poliwrath", "politoed"}
    assert C.chain_species(C.get_chain("ditto")) == ["ditto"]  # no evolution
    assert C.chain_species(C.get_chain("mewtwo")) == ["mewtwo"]


# ----------------------------------------------------------------------
# Analogue coverage + honest labelling
# ----------------------------------------------------------------------

def test_analogue_coverage_149_of_151():
    cov = analogue_coverage()
    assert cov["seeded_species"] == 10
    assert cov["generated_species"] == 139
    assert cov["species_with_analogues"] == 149
    assert sorted(cov["no_analogue_species"]) == ["mewtwo", "porygon"]
    for record in NO_ANALOGUE_RECORDS:
        assert record["reason"]
        assert discover_analogues(record["pokemon"]) == []


def test_generated_rows_carry_honest_labelling():
    assert GENERATED_ANALOGUES
    for row in GENERATED_ANALOGUES:
        assert row["provenance"] in ("curated", "rule_based_inference")
        assert row["confidence"] in ("low", "moderate")
        assert row["rationale"]
        assert row["classification"] in ("direct", "functional", "speculative")
        # Inference, not literature: evidence quality stays modest.
        assert row["scores"]["evidence"] <= 0.60
    # Seeded originals untouched in kind: no generated provenance.
    for row in SEEDED_ANALOGUES:
        assert row["pokemon"] in SEEDED_SPECIES
        assert "provenance" not in row


def test_iconic_mappings_and_speculative_mechanisms():
    def organisms(name):
        return " | ".join(a.analogue_organism
                          for a in discover_analogues(name)).lower()
    assert "bear" in organisms("snorlax")
    assert "plesiosaur" in organisms("lapras")
    assert "amoeb" in organisms("ditto")
    assert "pterosaur" in organisms("charizard")
    # Fantastical mechanisms stay speculative.
    charizard = discover_analogues("charizard")
    flame = next(a for a in charizard
                 if a.pokemon_characteristic == "biological_flame")
    assert flame.classification.value == "speculative"
    assert flame.provenance == "rule_based_inference"
    gengar = discover_analogues("gengar")
    ghost_rows = [a for a in gengar if "ghost" in a.pokemon_characteristic
                  or "shadow" in a.pokemon_characteristic]
    assert ghost_rows
    assert all(a.classification.value == "speculative" for a in ghost_rows)


def test_benchmarks_carry_analogues_except_explicit_none():
    benchmarks = _benchmarks()
    assert len(benchmarks) == 151
    for name, entry in benchmarks.items():
        if name in ("porygon", "mewtwo"):
            assert entry["analogues"] == []
        else:
            assert entry["analogues"], name
        if name not in SEEDED_SPECIES and entry["analogues"]:
            for a in entry["analogues"]:
                assert a["provenance"] in ("curated", "rule_based_inference")
                assert a["confidence"] in ("low", "moderate")
                assert a["rationale"]
