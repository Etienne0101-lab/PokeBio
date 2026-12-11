"""AI Biological Reasoning Assistant (spec §12).

v1.0 ships a STRUCTURED LOCAL reasoning module plus a provider interface
for Ollama / llama.cpp / OpenAI-compatible / OpenRouter endpoints. The
assistant NEVER controls simulation ticks and NEVER presents a hypothesis
as established fact: every output is schema-validated and labelled with
its classification. Live LLM calls are opt-in (ENABLE_AI=true +
AI_PROVIDER configured); by default the assistant runs offline on the
seeded analogue/physiology knowledge and returns structured hypotheses.
"""
from __future__ import annotations

import os
from typing import Any

from ..models import Confidence
from .analogue_engine import discover_analogues

PROVIDER = os.environ.get("AI_PROVIDER", "local")
MODEL = os.environ.get("AI_MODEL", "qwen3-local")
ENABLE_AI = os.environ.get("ENABLE_AI", "false").lower() == "true"


def provider_info() -> dict[str, Any]:
    return {"provider": PROVIDER, "model": MODEL, "enabled": ENABLE_AI,
            "live_llm": ENABLE_AI and PROVIDER != "local",
            "note": "Local structured reasoning by default; live LLM is opt-in "
                    "and never drives simulation ticks."}


def interpret_species(pokemon: str, canonical: dict[str, Any]) -> dict[str, Any]:
    """Generate a structured, validated biological hypothesis for a species.

    Local mode: derives hypotheses from canonical types/abilities and the
    seeded analogue library. A live provider (when enabled) would receive
    the same schema-constrained prompt; its output passes the same
    validation pipeline in validation.py.
    """
    analogues = discover_analogues(pokemon)
    types = (canonical.get("canonical_data") or {}).get("types", [])
    hypotheses = []
    for a in analogues:
        hypotheses.append({
            "organism": pokemon,
            "hypothesis": a.analogue_trait,
            "mechanism": {
                "description": a.evidence,
                "classification": a.classification.value,
            },
            "behavioral_implications": [{
                "behavior": "electrical_reserve_regulation"
                if "electric" in a.analogue_trait else "adaptive_foraging",
                "trigger": "specialized_reserve_above_threshold",
                "action": "controlled_discharge"
                if "electric" in a.analogue_trait else "seek_resource",
                "confidence": round(a.score or 0.0, 2),
            }],
            "evidence": [{"source": a.source,
                          "relationship": a.classification.value + "_analogue"}],
        })
    contradictions: list[str] = []
    if "fire" in types and "water" in types:
        contradictions.append("fire and water types in one organism need "
                              "explicit compartmentalisation")
    return {
        "organism": pokemon,
        "provider": provider_info(),
        "canonical_types": types,
        "hypotheses": hypotheses,
        "contradictions": contradictions,
        "research_suggestions": [
            f"OpenAlex query: '{pokemon} analogue {a.analogue_trait} physiology'"
            for a in analogues[:3]
        ],
        "disclaimer": "Hypotheses are analytical interpretations with labelled "
                      "confidence; speculative items are not established fact.",
    }


def explain_model(profile: dict[str, Any]) -> dict[str, Any]:
    """Plain-language explanation of a generated organism model."""
    return {
        "organism": profile.get("pokemon"),
        "summary": (
            f"{profile.get('pokemon', '?').title()} is modelled as a hypothetical "
            "organism whose physiology (energy, hydration, fatigue, stress, "
            "specialised reserves) drives utility-based behavior selection. "
            "Behaviour emerges from physiological state, habitat and social "
            "context — not from fixed scripts."),
        "analogue_count": len(profile.get("analogues", [])),
        "speculative_count": sum(
            1 for a in profile.get("analogues", [])
            if a.get("classification") == "speculative"),
        "validation": profile.get("validation"),
    }
