from app.services.analogue_engine import analogue_score, discover_analogues, DEFAULT_WEIGHTS

def test_score_matches_spec_formula():
    s = {"functional": 1.0, "physiological": 1.0, "morphological": 1.0,
         "behavioral": 1.0, "ecological": 1.0, "evidence": 1.0}
    assert analogue_score(s) == 1.0
    s2 = {"functional": 0.92, "physiological": 0.85, "morphological": 0.45,
          "behavioral": 0.70, "ecological": 0.40, "evidence": 0.98}
    expected = (0.25*0.92 + 0.20*0.85 + 0.15*0.45 + 0.15*0.70 + 0.15*0.40 + 0.10*0.98)
    assert abs(analogue_score(s2) - round(expected, 4)) < 1e-9

def test_weights_sum_to_one():
    assert abs(sum(DEFAULT_WEIGHTS.values()) - 1.0) < 1e-9

def test_pikachu_electric_eel_ranked_first():
    results = discover_analogues("pikachu")
    eel = next(r for r in results if r.analogue_organism == "Electrophorus electricus")
    # Highest functional similarity of any Pikachu analogue; top-3 overall.
    assert eel.functional_similarity == max(r.functional_similarity for r in results)
    assert results.index(eel) < 3
    assert eel.classification.value == "functional"

def test_charmander_flame_is_speculative():
    results = discover_analogues("charmander")
    flame = next(r for r in results if r.pokemon_characteristic == "biological_flame")
    assert flame.classification.value == "speculative"

def test_scores_sorted_descending():
    for name in ("pikachu", "bulbasaur", "abra"):
        scores = [r.score for r in discover_analogues(name)]
        assert scores == sorted(scores, reverse=True)

def test_unknown_species_empty():
    assert discover_analogues("notapokemon") == []
