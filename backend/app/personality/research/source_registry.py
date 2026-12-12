"""Source registry: where personality evidence may come from, and the
rules for each category. PPIL 1.0 actually ingests only pokedex +
game_data (via PokéAPI) and repo benchmarks; the other categories are
registered for future, licence-reviewed ingestion — nothing is scraped
or copied from them in 1.0."""
from __future__ import annotations

SOURCE_CATEGORIES = {
    "pokedex": {"used_in_1_0": True,
                "rule": "Factual paraphrase + version reference; no verbatim entry text stored in evidence records."},
    "game_data": {"used_in_1_0": True,
                  "rule": "Mechanics (capture_rate, base_happiness, habitat, egg groups) as weak behavioural signals, flagged as such."},
    "repo_benchmark": {"used_in_1_0": True,
                       "rule": "Existing PokeBio benchmark fields; conflicts with Pokédex portrayals are preserved, not resolved silently."},
    "mainline_games": {"used_in_1_0": False, "rule": "Future: nature/dialogue observations, licence review required."},
    "anime": {"used_in_1_0": False,
              "rule": "Future: individual-character scope only; never generalised to species without flagging."},
    "manga": {"used_in_1_0": False, "rule": "Future: independently written summaries only; no copied panels/text."},
    "movies_specials": {"used_in_1_0": False, "rule": "Future: observed-behaviour records, licence review required."},
    "spinoff_games": {"used_in_1_0": False, "rule": "Future: behavioural observations, licence review required."},
    "community_reference": {"used_in_1_0": False, "rule": "Future: cross-reference only, lowest confidence tier."},
    "inference": {"used_in_1_0": True,
                  "rule": "Model judgements from evidence/absence; always low-confidence and flagged, never presented as canon."},
}
