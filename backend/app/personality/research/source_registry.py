"""Source registry: where personality evidence may come from, and the
rules for each category.

PPIL ingests only pokedex + game_data (via PokéAPI) and repo
benchmarks — now covering all 151 Gen 1 species (1.2). The other
categories are REGISTERED BUT NOT INGESTED: the ingestion pipeline
(EvidenceRecord schema with scope/generalization/provenance/
license_status, conflict preservation, confidence caps) is ready for
them, but each is licence-gated. Nothing is scraped or copied from
them until a licence review for that category is recorded here with
status "licence_reviewed" — see docs/PPIL.md "Evidence-source
honesty". No copyrighted text (dialogue, scripts, manga, episode
transcripts) is ever stored; future ingestion means independently
written factual observations with source references, exactly like
the Pokédex paraphrase rule.
"""
from __future__ import annotations

# status: "ingested" (in use) | "registered_not_ingested" (licence gate)
SOURCE_CATEGORIES = {
    "pokedex": {"used_in_1_0": True, "status": "ingested",
                "coverage": "151 Gen 1 species (10 hand-curated, 141 generated paraphrase-theme profiles)",
                "rule": "Factual paraphrase + version reference; no verbatim entry text stored in evidence records."},
    "game_data": {"used_in_1_0": True, "status": "ingested",
                  "coverage": "151 Gen 1 species",
                  "rule": "Mechanics (capture_rate, base_happiness, habitat, egg groups) as weak behavioural signals, flagged as such."},
    "repo_benchmark": {"used_in_1_0": True, "status": "ingested",
                       "coverage": "151 Gen 1 species (types/stats/habitat/archetype; placeholder social/personality fields excluded)",
                       "rule": "Existing PokeBio benchmark fields; conflicts with Pokédex portrayals are preserved, not resolved silently."},
    "mainline_games": {"used_in_1_0": False,
                       "status": "registered_not_ingested",
                       "licence_gate": "Licence review required before any ingestion; nature/dialogue observations only, independently written.",
                       "rule": "Future: nature/dialogue observations, licence review required."},
    "anime": {"used_in_1_0": False, "status": "registered_not_ingested",
              "licence_gate": "Licence review required; individual-character scope only, never generalised to species without flagging.",
              "rule": "Future: individual-character scope only; never generalised to species without flagging."},
    "manga": {"used_in_1_0": False, "status": "registered_not_ingested",
              "licence_gate": "Licence review required; independently written summaries only, no copied panels/text.",
              "rule": "Future: independently written summaries only; no copied panels/text."},
    "movies_specials": {"used_in_1_0": False,
                        "status": "registered_not_ingested",
                        "licence_gate": "Licence review required; observed-behaviour records only.",
                        "rule": "Future: observed-behaviour records, licence review required."},
    "spinoff_games": {"used_in_1_0": False,
                      "status": "registered_not_ingested",
                      "licence_gate": "Licence review required; behavioural observations only.",
                      "rule": "Future: behavioural observations, licence review required."},
    "community_reference": {"used_in_1_0": False,
                            "status": "registered_not_ingested",
                            "licence_gate": "Licence/terms review required; cross-reference only, lowest confidence tier.",
                            "rule": "Future: cross-reference only, lowest confidence tier."},
    "inference": {"used_in_1_0": True, "status": "ingested",
                  "coverage": "151 Gen 1 species (flagged, capped)",
                  "rule": "Model judgements from evidence/absence; always low-confidence and flagged, never presented as canon."},
}
