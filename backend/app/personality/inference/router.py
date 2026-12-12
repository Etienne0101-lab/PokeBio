"""Prompt building, response validation, and the inference router.

The hosted model is an occasional interpreter: it receives the compact
species kernel + current context (not a rediscovery of the species) and
must return structured JSON. Malformed output is rejected, never
patched up and presented as valid.
"""
from __future__ import annotations

import json
from typing import Any

from ..models.trait_registry import REGISTRY, TraitRegistry
from ..models.traits import RESPONSES, TRAITS, IndividualPersonality
from ..synthesis.kernels import get_kernel
from .provider_interface import PROVIDERS, InferenceError, provider_status


def build_messages(species: str, context: str,
                   individual: IndividualPersonality | None = None
                   ) -> list[dict[str, str]]:
    kernel = get_kernel(species)
    kernel_summary = ({"baseline_traits": kernel.baseline_traits,
                       "behavioral_tendencies": kernel.behavioral_tendencies,
                       "confidence": kernel.confidence}
                      if kernel else {})
    individual_summary = ({"traits": individual.traits,
                           "emergent_traits": individual.emergent_traits,
                           "disposition": individual.disposition,
                           "mood": {k: v for k, v in
                                    individual.mood.intensities.items() if v > 0.05}}
                          if individual else None)
    system = (
        "You are the interpretation consultant for POKÉBIO's Personality "
        "Intelligence Layer. The organism is not a chatbot; interpret how "
        "its personality would tend to respond. Personality never overrides "
        "physiology. Kernel values are model parameters, not canon — do "
        "not claim otherwise. Reply with ONLY a JSON object: "
        '{"interpretation": str, "suggested_response": one of '
        f"{list(RESPONSES)}, \"confidence\": 0..1, "
        '"rationale_traits": [trait names]}. rationale_traits should use '
        f"these trait names: {list(TRAITS)}. If none of them capture the "
        "behaviour, you MAY propose ONE new snake_case trait label in "
        "rationale_traits; it will be recorded as a governed candidate "
        "for review, not treated as canon.")
    user = json.dumps({"species": species, "kernel": kernel_summary,
                       "individual": individual_summary, "context": context})
    return [{"role": "system", "content": system},
            {"role": "user", "content": user}]


def validate_interpretation(raw: str,
                            registry: TraitRegistry | None = None,
                            species: str | None = None) -> dict[str, Any]:
    """Parse + validate structured provider output. Raises ValueError on
    anything malformed — callers must not present it as an interpretation.

    Trait labels are the one open part (PPIL 1.1): known core/accepted
    traits stay in rationale_traits; unknown labels are registered as
    governed emergent candidates (source="inference") and returned in
    emergent_candidates instead of being silently discarded — Stephen's
    directive that the accepted vocabulary must be extendable in
    certain cases. An otherwise valid interpretation is never rejected
    for an unknown label. Garbage labels are dropped."""
    registry = registry if registry is not None else REGISTRY
    text = raw.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.startswith("json"):
            text = text[4:]
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError) as exc:
        raise ValueError(f"provider output is not JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("provider output is not a JSON object")
    interpretation = data.get("interpretation")
    if not isinstance(interpretation, str) or not interpretation.strip():
        raise ValueError("missing interpretation text")
    response = data.get("suggested_response")
    if response not in RESPONSES:
        raise ValueError(f"suggested_response {response!r} not in {RESPONSES}")
    confidence = data.get("confidence")
    if not isinstance(confidence, (int, float)) or not 0.0 <= confidence <= 1.0:
        raise ValueError("confidence must be a number in 0..1")
    rationale = data.get("rationale_traits", [])
    if not isinstance(rationale, list):
        raise ValueError("rationale_traits must be a list of trait names")
    # Models sometimes echo behavioural-tendency labels (e.g.
    # "defensively_reactive") alongside real traits — observed live
    # 2026-12-11 against Cloudflare Llama 3.1 8B. PPIL 1.1: such
    # labels are leverage, not noise. Each unknown label is registered
    # as an emergent candidate with provenance and an evidence count;
    # repeated evidence promotes it to accepted (see trait_registry).
    # The interpretation text, response, and confidence above remain
    # strictly validated.
    known: list[str] = []
    emergent_candidates: list[dict[str, Any]] = []
    for label in rationale:
        if registry.is_accepted(label):
            name = registry.get(label).name  # normalized
            if name not in known:
                known.append(name)
            continue
        definition = registry.register_candidate(
            label, source="inference",
            context=f"interpretation rationale for {species or 'unknown'}",
            species=species)
        if definition is None:
            continue  # garbage label; drop, never crash
        if definition.status == "accepted":
            # This very registration crossed the promotion threshold.
            if definition.name not in known:
                known.append(definition.name)
        emergent_candidates.append({
            "name": definition.name, "status": definition.status,
            "evidence_count": definition.evidence_count,
            "locus_link": definition.locus_link,
            "classification": "governed_candidate_not_canon"})
    return {"interpretation": interpretation.strip(),
            "suggested_response": response,
            "confidence": float(confidence),
            "rationale_traits": known,
            "emergent_candidates": emergent_candidates}


def local_fallback(species: str, context: str,
                   individual: IndividualPersonality | None = None,
                   reason: str = "no inference provider configured"
                   ) -> dict[str, Any]:
    """Rule-based interpretation from kernel + individual traits.
    Always labelled as local fallback — never dressed up as AI output."""
    from ..engines.dynamics import encounter_scores
    from ..models.traits import Encounter
    from ..engines.generator import generate_individual
    kernel = get_kernel(species)
    subject = individual or generate_individual(species, seed=42, index=0)
    scores = encounter_scores(subject, Encounter(description=context))
    response = max(scores, key=scores.get)
    top_traits = sorted(subject.traits.items(), key=lambda kv: -kv[1])[:3]
    tendencies = ", ".join(kernel.behavioral_tendencies) if kernel else "unknown"
    return {
        "interpretation": (
            f"Local rule-based reading: a {species} individual led by "
            f"{', '.join(f'{t} {v:.2f}' for t, v in top_traits)} "
            f"(species tendencies: {tendencies}) would most likely "
            f"{response.replace('_', ' ')} in this situation. "
            f"Context considered: {context[:200]}"),
        "suggested_response": response,
        "confidence": 0.35,
        "rationale_traits": [t for t, _ in top_traits],
        "emergent_candidates": [],
        "source": "local_fallback",
        "provider": None, "model": None,
        "label": "LOCAL FALLBACK — not an AI model response",
        "fallback_reason": reason,
    }


def _record_inference_ledger(species: str, messages: list[dict[str, str]],
                             before: TraitRegistry | None,
                             result: dict[str, Any],
                             outcome: str) -> None:
    """Append inference provenance + trait-candidate diff events to
    the canonical ledger (PPIL 1.4), when persistence is enabled.

    Generative inputs become replayable/auditable: prompt hash, model,
    provider, validator outcome, candidates proposed. No-op when the
    ledger is absent — behaviour is then exactly as before."""
    try:
        from .. import persistence as _persistence
        if _persistence.get_ledger() is None:
            return
        import hashlib
        from ..models.trait_ledger import diff_registry_events
        events: list[dict[str, Any]] = []
        if before is not None:
            events.extend(diff_registry_events(
                before, REGISTRY, source="api_inference",
                context=f"interpretation rationale for {species}"))
        events.append({
            "type": "inference_recorded", "source": "api_inference",
            "trait": None,
            "payload": {
                "species": species,
                "prompt_hash": hashlib.sha256(
                    json.dumps(messages, sort_keys=True).encode()
                ).hexdigest()[:16],
                "provider": result.get("provider"),
                "model": result.get("model"),
                "outcome": outcome,
                "suggested_response": result.get("suggested_response"),
                "confidence": result.get("confidence"),
                "candidates_proposed": [
                    c.get("name") for c in
                    result.get("emergent_candidates", [])],
            },
            "provenance": {"governance": "generative input audit"}})
        _persistence.record_ledger_events(events)
    except Exception:  # noqa: BLE001 - ledger never breaks inference
        pass


def _registry_snapshot() -> TraitRegistry | None:
    try:
        from .. import persistence as _persistence
        if _persistence.get_ledger() is None:
            return None
        return TraitRegistry.from_dict(REGISTRY.to_dict())
    except Exception:  # noqa: BLE001
        return None


def interpret(species: str, context: str,
              individual: IndividualPersonality | None = None) -> dict[str, Any]:
    """Try configured providers in order; fall back (labelled) otherwise."""
    messages = build_messages(species, context, individual)
    before = _registry_snapshot()
    errors = []
    for provider in PROVIDERS:
        if not provider.configured():
            continue
        try:
            result = validate_interpretation(provider.complete(messages),
                                             species=species)
            result = {**result, "source": "hosted_inference",
                      "provider": provider.name, "model": provider.model(),
                      "label": f"Hosted inference via {provider.name}"}
            _record_inference_ledger(species, messages, before, result,
                                     outcome="hosted_inference")
            return result
        except (InferenceError, ValueError) as exc:
            errors.append(f"{provider.name}: {exc}")
    reason = ("; ".join(errors) if errors
              else "no inference provider configured")
    result = local_fallback(species, context, individual, reason=reason)
    _record_inference_ledger(species, messages, before, result,
                             outcome="local_fallback")
    return result


__all__ = ["build_messages", "validate_interpretation", "local_fallback",
           "interpret", "provider_status"]
