"""PUCP engine: production, perception, interpretation, learning.

Deterministic local core — no LLM per event, no RNG consumed from any
simulation stream (all variation is hash-derived from event identity),
so seeded runs reproduce exactly and OFF is bit-identical.

Meaning is receiver-side: the sender emits a species-specific signal
form; the receiver interprets it through sensory capability,
familiarity, relationship/emotional context (defensive optional
inputs from the OSIA core) and learned conventions. Unfamiliar
signals are misunderstood or unrecognized until referential learning
— reinforced by successful outcomes — builds a convention. Observers
acquire interpretation at a weaker rate (cross-species spread), and
conventions are tracked per population/compartment with drift
variants. Cultural conventions are stored separately from genetic
and individual-experience records.
"""
from __future__ import annotations

import hashlib
import json
from collections import deque
from typing import Any, Callable

from .protocol import CONFUSABLE, SemanticIntent
from .repertoire import MODALITY_SENSE, repertoire_for

_HISTORY_CAP = 500
_LEARN_RATE = 0.34        # direct participant reinforcement
_OBSERVE_RATE = 0.18      # third-party observational acquisition
_DECAY = 0.995            # per-exposure forgetting of rivals
_RECOGNITION = 0.35       # association strength to count as known
_PROMOTION = 0.75         # convention strength -> established


def _hash01(*parts: Any) -> float:
    digest = hashlib.sha256(
        "|".join(str(p) for p in parts).encode()).hexdigest()
    return int(digest[:8], 16) / 0xFFFFFFFF


class CommunicationEngine:
    """One engine per world/model (isolation, like the trait registry).

    ``ledger_hook`` (optional) is called once when a convention first
    reaches established strength — the trait-ledger design hook; the
    engine never forces ledger writes.
    """

    def __init__(self, history_cap: int = _HISTORY_CAP,
                 ledger_hook: Callable[[dict[str, Any]], None] | None = None):
        self.history: deque[dict[str, Any]] = deque(maxlen=history_cap)
        # (receiver_id, signal_id) -> {meaning: strength, ...}
        self.associations: dict[tuple[str, str], dict[str, Any]] = {}
        # (population, signal_id) -> convention record
        self.conventions: dict[tuple[str, str], dict[str, Any]] = {}
        self.ledger_hook = ledger_hook
        self._counter = 0
        self.stats = {"events": 0, "understood": 0, "misunderstood": 0,
                      "unrecognized": 0, "conventions_established": 0}

    # -- layer 2: signal production ------------------------------------
    def produce(self, sender_id: str, sender_species: str,
                intent: SemanticIntent, tick: int,
                variant: int = 0) -> dict[str, Any]:
        repertoire = repertoire_for(sender_species)
        modalities = repertoire["modalities"][:3]
        if intent.urgency >= 0.8 and len(repertoire["modalities"]) > 3:
            modalities = repertoire["modalities"][:4]
        signal_id = (f"{sender_species.lower()}:{intent.meaning}"
                     f":v{variant}")
        return {
            "signal_id": signal_id,
            "modalities": modalities,
            "variant": variant,
            "parameters": {
                "urgency": round(intent.urgency, 3),
                "intensity": round(0.4 + 0.6 * intent.urgency, 3),
                "repetitions": 1 + int(intent.urgency * 3),
                "form_token": hashlib.sha256(
                    signal_id.encode()).hexdigest()[:10],
            },
        }

    # -- layer 3: perception + interpretation --------------------------
    def _association(self, receiver_id: str,
                     signal_id: str) -> dict[str, Any]:
        return self.associations.setdefault(
            (receiver_id, signal_id),
            {"strengths": {}, "exposures": 0, "successes": 0})

    def interpret(self, signal: dict[str, Any], receiver_id: str,
                  receiver_species: str,
                  context: dict[str, Any] | None = None) -> dict[str, Any]:
        context = context or {}
        repertoire = repertoire_for(receiver_species)
        senses = set(repertoire["perception_senses"])
        perceived = [m for m in signal.get("modalities") or []
                     if MODALITY_SENSE.get(m) in senses]
        sensory_score = (len(perceived) /
                         max(1, len(signal.get("modalities") or [])))
        familiarity = max(0.0, min(1.0,
                                   float(context.get("familiarity", 0.0))))
        trust = max(-1.0, min(1.0, float(context.get("trust", 0.0))))
        fear = max(0.0, min(1.0, float(context.get("fear", 0.0))))

        assoc = self.associations.get((receiver_id, signal["signal_id"]))
        strengths = (assoc or {}).get("strengths") or {}
        best_meaning, best_strength = None, 0.0
        for meaning, strength in strengths.items():
            if strength > best_strength:
                best_meaning, best_strength = meaning, strength

        if sensory_score == 0:
            return {"recognized": False, "meaning": None,
                    "confidence": 0.0, "perceived_modalities": [],
                    "basis": "not_perceived"}
        if best_meaning and best_strength >= _RECOGNITION:
            confidence = min(0.98, 0.35 + 0.55 * best_strength
                             + 0.1 * familiarity + 0.05 * trust
                             - 0.1 * fear)
            return {"recognized": True, "meaning": best_meaning,
                    "confidence": round(max(0.05, confidence), 3),
                    "perceived_modalities": perceived,
                    "basis": "learned_convention"}
        # Unfamiliar: context-cued guess. A visible target cues the
        # environmental concept; fear biases toward threat readings.
        cue = context.get("visible_target")
        if fear >= 0.6:
            guess, basis = "warning:danger", "fear_biased_guess"
        elif cue:
            guess, basis = f"resource_discovery:{cue}", "context_cue"
        else:
            guess, basis = None, "unrecognized"
        confidence = round(0.15 + 0.25 * sensory_score
                           + 0.1 * familiarity, 3) if guess else 0.1
        return {"recognized": False, "meaning": guess,
                "confidence": confidence,
                "perceived_modalities": perceived, "basis": basis}

    # -- learning --------------------------------------------------------
    def _reinforce(self, receiver_id: str, signal_id: str, meaning: str,
                   rate: float, success: bool) -> float:
        assoc = self._association(receiver_id, signal_id)
        assoc["exposures"] += 1
        strengths = assoc["strengths"]
        for rival in list(strengths):
            if rival != meaning:
                strengths[rival] *= _DECAY
        current = strengths.get(meaning, 0.0)
        if success:
            assoc["successes"] += 1
            current = current + rate * (1.0 - current)
        else:
            current = current * 0.9
        strengths[meaning] = round(current, 4)
        return strengths[meaning]

    def _record_convention(self, population: str, signal: dict[str, Any],
                           meaning: str, participants: list[str],
                           tick: int, success: bool,
                           strength: float) -> dict[str, Any]:
        key = (population, signal["signal_id"])
        record = self.conventions.get(key)
        if record is None:
            record = {"population": population,
                      "signal_id": signal["signal_id"],
                      "meaning": meaning, "strength": 0.0,
                      "exposures": 0, "successes": 0,
                      "participants": [], "variants": [signal["variant"]],
                      "first_tick": tick, "last_tick": tick,
                      "established": False,
                      "provenance": "emergent_referential_learning"}
            self.conventions[key] = record
        record["exposures"] += 1
        record["successes"] += int(success)
        record["last_tick"] = tick
        record["strength"] = round(max(record["strength"], strength), 4)
        for participant in participants:
            if participant not in record["participants"]:
                record["participants"].append(participant)
        if signal["variant"] not in record["variants"]:
            record["variants"].append(signal["variant"])
        if (not record["established"]
                and record["strength"] >= _PROMOTION):
            record["established"] = True
            self.stats["conventions_established"] += 1
            if self.ledger_hook is not None:
                try:
                    self.ledger_hook(dict(record))
                except Exception:
                    pass  # hook must never break communication
        return record

    def observe(self, event: dict[str, Any], observer_id: str,
                observer_species: str,
                population: str = "default") -> dict[str, Any]:
        """Third-party observational acquisition (weaker than direct)."""
        intent = event["semantic_intent"]
        meaning = (f"{intent['primary']}:{intent['target']}"
                   if intent.get("target") else intent["primary"])
        success = bool(event.get("outcome_success",
                                 event.get("understood")))
        strength = self._reinforce(
            observer_id, event["signal"]["signal_id"], meaning,
            _OBSERVE_RATE, success)
        self._record_convention(population, event["signal"], meaning,
                                [observer_id], event["tick"],
                                success, strength)
        return {"observer_id": observer_id, "meaning": meaning,
                "association_strength": strength}

    # -- full exchange ---------------------------------------------------
    def communicate(self, sender_id: str, sender_species: str,
                    receiver_id: str, receiver_species: str,
                    intent: SemanticIntent, tick: int,
                    context: dict[str, Any] | None = None,
                    observers: list[tuple[str, str]] | None = None,
                    population: str = "default",
                    variant: int = 0,
                    outcome_success: bool | None = None
                    ) -> dict[str, Any]:
        context = dict(context or {})
        self._counter += 1
        signal = self.produce(sender_id, sender_species, intent, tick,
                              variant=variant)
        interpretation = self.interpret(signal, receiver_id,
                                        receiver_species, context)
        understood = bool(interpretation["recognized"]
                          and interpretation["meaning"] == intent.meaning)
        misunderstood = bool(interpretation["meaning"]
                             and interpretation["meaning"] != intent.meaning)
        # Referential outcome: did the joint activity succeed? Defaults
        # to understood-or-context-cued; callers may supply ground truth
        # (e.g. receiver reached the food) — that is what teaches.
        if outcome_success is None:
            outcome_success = understood or (
                interpretation["basis"] == "context_cue"
                and interpretation["meaning"] == intent.meaning)
        strength = self._reinforce(receiver_id, signal["signal_id"],
                                   intent.meaning, _LEARN_RATE,
                                   bool(outcome_success))
        convention = self._record_convention(
            population, signal, intent.meaning,
            [sender_id, receiver_id], tick, bool(outcome_success),
            strength)
        response = self._response(intent, understood, misunderstood)
        event = {
            "message_id": f"msg_{self._counter:06d}",
            "sender_id": sender_id, "sender_species": sender_species,
            "receivers": [receiver_id],
            "receiver_species": receiver_species,
            "tick": tick,
            "semantic_intent": intent.to_dict(),
            "signal": signal,
            "emotional_context": {
                k: context[k] for k in
                ("excitement", "affection", "fear", "trust")
                if k in context},
            "context": {k: context[k] for k in
                        ("visible_target", "compartment_id", "biome",
                         "familiarity") if k in context},
            "receiver_interpretation": interpretation,
            "response": response,
            "confidence": interpretation["confidence"],
            "understood": understood,
            "misunderstood": misunderstood,
            "outcome_success": bool(outcome_success),
            "association_strength": strength,
            "convention": {"population": population,
                           "strength": convention["strength"],
                           "established": convention["established"]},
            "provenance": "pucp_deterministic_local_core",
            # OSIA social-event contract compatibility.
            "id": f"msg_{self._counter:06d}",
            "participants": [sender_id, receiver_id],
            "type": "communication",
            "result": ("understood" if understood else
                       "misunderstood" if misunderstood else "unrecognized"),
        }
        self.history.append(event)
        self.stats["events"] += 1
        self.stats["understood"] += int(understood)
        self.stats["misunderstood"] += int(misunderstood)
        self.stats["unrecognized"] += int(
            not understood and not misunderstood)
        for observer_id, observer_species in observers or []:
            self.observe(event, observer_id, observer_species,
                         population=population)
        return event

    @staticmethod
    def _response(intent: SemanticIntent, understood: bool,
                  misunderstood: bool) -> dict[str, Any]:
        if misunderstood:
            return {"behavior": "hesitate_or_misrespond",
                    "success": False}
        if not understood:
            return {"behavior": "orient_toward_sender", "success": False}
        behavior = {
            "resource_discovery": "approach_sender_or_target",
            "warning": "flee_or_take_cover",
            "greeting": "approach_sender",
            "play_invitation": "join_play",
            "follow_me": "follow_sender",
            "help": "approach_sender",
            "territory": "keep_distance",
            "courtship": "courtship_response",
        }.get(intent.primary, "acknowledge")
        return {"behavior": behavior, "success": True}

    def drift_variant(self, population: str, signal_id: str) -> int:
        """Deterministic convention drift: established conventions may
        spawn a variant form in a population (dialect formation)."""
        record = self.conventions.get((population, signal_id))
        if record is None or not record["established"]:
            return 0
        return max(record["variants"]) + 1

    # -- views / persistence ---------------------------------------------
    def recent_events(self, organism: str | None = None,
                      limit: int = 50) -> list[dict[str, Any]]:
        events = list(self.history)
        if organism:
            events = [e for e in events
                      if organism in e["participants"]
                      or organism in (e["sender_species"],
                                      e["receiver_species"])]
        return events[-max(1, limit):]

    def convention_list(self, population: str | None = None
                        ) -> list[dict[str, Any]]:
        records = [dict(r) for r in self.conventions.values()
                   if population is None
                   or r["population"] == population]
        return sorted(records,
                      key=lambda r: (-r["strength"], r["signal_id"]))

    def serialize(self) -> dict[str, Any]:
        return {
            "counter": self._counter,
            "stats": dict(self.stats),
            "associations": [
                {"receiver_id": receiver, "signal_id": signal, **assoc}
                for (receiver, signal), assoc in self.associations.items()],
            "conventions": self.convention_list(),
            "history": list(self.history)[-100:],
        }

    def restore(self, payload: Any) -> dict[str, Any]:
        if not isinstance(payload, dict):
            return {"restored": False}
        try:
            self._counter = int(payload.get("counter") or 0)
            if isinstance(payload.get("stats"), dict):
                self.stats.update(payload["stats"])
            self.associations = {
                (str(a["receiver_id"]), str(a["signal_id"])): {
                    "strengths": dict(a.get("strengths") or {}),
                    "exposures": int(a.get("exposures") or 0),
                    "successes": int(a.get("successes") or 0)}
                for a in payload.get("associations") or []
                if isinstance(a, dict)}
            self.conventions = {
                (str(c["population"]), str(c["signal_id"])): dict(c)
                for c in payload.get("conventions") or []
                if isinstance(c, dict)}
            self.history = deque(
                (e for e in payload.get("history") or []
                 if isinstance(e, dict)), maxlen=self.history.maxlen)
            return {"restored": True,
                    "conventions": len(self.conventions),
                    "associations": len(self.associations)}
        except Exception as exc:  # never break automation on bad state
            return {"restored": False, "error": str(exc)}


# -- observatory rendering -------------------------------------------------

_TRANSLATIONS: dict[str, str] = {
    "resource_discovery:food": "There is food over here — come and see.",
    "resource_discovery:water": "There is water over here.",
    "resource_discovery:shelter": "There is shelter over here.",
    "warning:danger": "Danger — get away or take cover!",
    "greeting": "Hello — I recognize you.",
    "play_invitation": "Come and play with me.",
    "follow_me": "Follow me.",
    "help": "I need help over here.",
    "territory": "This place is mine — keep your distance.",
    "courtship": "I am interested in you as a mate.",
    "investigate:here": "Something interesting is here.",
    "affiliation": "I am comfortable with you.",
    "rest:safe_place": "This is a safe place to rest.",
}

DISCLAIMER = ("Explanatory interpretation of a structured semantic "
              "event — not a claim that the organism literally spoke "
              "English. Confidence reflects receiver-side recognition, "
              "not translation certainty.")


def render_event(event: dict[str, Any], mode: str = "observer"
                 ) -> dict[str, Any]:
    intent = event.get("semantic_intent") or {}
    meaning = (f"{intent.get('primary')}:{intent.get('target')}"
               if intent.get("target") else str(intent.get("primary")))
    signal = event.get("signal") or {}
    interpretation = event.get("receiver_interpretation") or {}
    base = {"message_id": event.get("message_id"),
            "sender_id": event.get("sender_id"),
            "receivers": event.get("receivers"),
            "tick": event.get("tick"),
            "confidence": event.get("confidence"),
            "understood": event.get("understood"),
            "disclaimer": DISCLAIMER}
    if mode == "semantic":
        return {**base, "mode": "semantic",
                "concepts": [c for c in (intent.get("primary"),
                                         intent.get("secondary"),
                                         intent.get("target")) if c],
                "meaning": meaning,
                "interpreted_meaning": interpretation.get("meaning")}
    if mode == "natural":
        return {**base, "mode": "natural",
                "translation": _TRANSLATIONS.get(
                    meaning,
                    f"Signal concerning {meaning.replace(':', ' / ')}."),
                "response": event.get("response")}
    return {**base, "mode": "observer",
            "signal": signal,
            "interpretation": interpretation,
            "emotional_context": event.get("emotional_context"),
            "response": event.get("response")}


def event_to_json(event: dict[str, Any]) -> str:
    return json.dumps(event, sort_keys=True, default=str)
