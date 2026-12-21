"""LWEE core: player presence, contextual interactions, companion
bonding, individual memory, autonomous initiative, UPCP communication,
naturalist journal, habitat modification, optional edge-AI proposals.

Governance: LWEE never maintains a competing physiology/behaviour
model and never writes authoritative simulation state. It consumes
organism context (persistent-world roster + PPIL species kernels +
caller-supplied state), evaluates interaction *requests*
deterministically, and records outcomes/bonds/memories/discoveries in
its own Volume store. Organisms accept/decline/ignore/delay/modify/
misinterpret — the player requests, never commands. Edge AI returns
schema-validated proposals only; deterministic fallback is complete
with AI disabled. Affect is a behavioural model, not evidence of
subjective consciousness.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import threading
import time
from pathlib import Path
from typing import Any

from .ai_client import status as ai_status

ACTIONS = ("greet", "call", "pet", "feed", "play", "give_object",
           "invite_follow", "communicate", "observe", "rest_together",
           "explore_together", "teach", "offer_enrichment")
OUTCOMES = ("accept", "decline", "ignore", "delay", "modify",
            "misinterpret", "independent_response")
BOND_DIMS = ("familiarity", "trust", "affection", "comfort", "respect",
             "cooperation", "attachment", "playfulness")
MILESTONES = ((0.0, "unfamiliar"), (0.08, "recognizes_player"),
              (0.2, "comfortable"), (0.35, "familiar_companion"),
              (0.5, "trusted_companion"), (0.68, "close_friend"),
              (0.85, "deep_attachment"))
HABITAT_MODS = ("add_vegetation", "create_shelter", "water_feature",
                "enrichment_object", "habitat_compartment")
CAPS = {"interactions": 2000, "memories": 4000, "discoveries": 1000,
        "habitat_mods": 500, "initiative": 500, "audit": 500}
AI_DAILY_BUDGET = 50

# action -> (base appeal, energy demand, intimacy, animation state)
ACTION_PROFILE = {
    "greet": (0.55, 0.02, 0.1, "greet"), "call": (0.45, 0.05, 0.2, "call"),
    "pet": (0.4, 0.02, 0.8, "social"), "feed": (0.6, 0.02, 0.4, "eat"),
    "play": (0.5, 0.35, 0.6, "play"), "give_object": (0.5, 0.05, 0.4, "social"),
    "invite_follow": (0.35, 0.3, 0.7, "walk"),
    "communicate": (0.5, 0.05, 0.3, "call"), "observe": (0.8, 0.0, 0.0, "idle"),
    "rest_together": (0.45, 0.0, 0.6, "sleep"),
    "explore_together": (0.4, 0.4, 0.6, "walk"),
    "teach": (0.35, 0.2, 0.5, "social"),
    "offer_enrichment": (0.55, 0.1, 0.3, "play"),
}
MODIFY_TO = {"play": "observe", "invite_follow": "explore_together",
             "pet": "greet", "teach": "play", "explore_together": "observe"}


def _now() -> float:
    return time.time()


def _hash01(*parts: Any) -> float:
    h = hashlib.sha256(json.dumps(parts, sort_keys=True,
                                   default=str).encode()).hexdigest()
    return int(h[:12], 16) / float(16 ** 12)


def _id(prefix: str, *parts: Any) -> str:
    return f"{prefix}-" + hashlib.sha256(
        json.dumps(parts, sort_keys=True, default=str).encode()
    ).hexdigest()[:12]


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


_PPIL: dict[str, Any] | None = None


def species_traits(species: str) -> dict[str, float]:
    """PPIL species kernel traits (evidence-derived, not canon);
    neutral 0.5 where no profile exists."""
    global _PPIL
    if _PPIL is None:
        try:
            p = Path(__file__).resolve().parents[2] / "data" / \
                "ppil_species_profiles.json"
            _PPIL = json.loads(p.read_text()).get("profiles", {})
        except Exception:
            _PPIL = {}
    prof = _PPIL.get(species) or {}
    traits = ((prof.get("kernel") or {}).get("baseline_traits") or {})
    keys = ("sociability", "curiosity", "playfulness", "independence",
            "courage", "empathy", "adaptability", "aggression",
            "persistence")
    return {k: _clamp(float(traits.get(k, 0.5))) for k in keys}


def individual_traits(species: str, organism_id: str) -> dict[str, float]:
    """Species kernel + deterministic individual variation (±0.15)."""
    base = species_traits(species)
    return {k: round(_clamp(v + (_hash01(organism_id, k) - 0.5) * 0.3), 4)
            for k, v in base.items()}


def affect_for(ctx: dict[str, Any], traits: dict[str, float],
               bond: dict[str, float]) -> dict[str, float]:
    """Deterministic affective state from physiology/personality/bond.
    Behavioural model only — not a consciousness claim."""
    energy = _clamp(float(ctx.get("energy", 0.8)))
    hunger = _clamp(float(ctx.get("hunger", 0.3)))
    stress = _clamp(float(ctx.get("stress", 0.1)))
    sleeping = ctx.get("sleep_state") in ("asleep", "drowsy")
    valence = _clamp(0.5 + 0.3 * (energy - 0.5) - 0.35 * hunger
                     - 0.4 * stress + 0.2 * bond.get("comfort", 0))
    return {
        "valence": round(valence, 4),
        "arousal": round(_clamp(0.15 if sleeping else
                                0.3 + 0.4 * energy + 0.3 * stress), 4),
        "fear": round(_clamp(stress * (1.2 - traits["courage"])
                             * (1 - 0.6 * bond.get("trust", 0))), 4),
        "curiosity": round(_clamp(traits["curiosity"]
                                  * (0.5 + 0.5 * energy)), 4),
        "excitement": round(_clamp(traits["playfulness"] * energy
                                   * (1 - stress)), 4),
        "frustration": round(_clamp(hunger * 0.6 + stress * 0.4), 4),
        "contentment": round(_clamp(valence * (1 - hunger * 0.5)), 4),
        "social_comfort": round(_clamp(0.4 * traits["sociability"]
                                       + 0.6 * bond.get("comfort", 0)), 4),
        "loneliness": round(_clamp(traits["sociability"]
                                   * (1 - bond.get("attachment", 0))
                                   * 0.7), 4),
        "social_attachment": round(_clamp(bond.get("attachment", 0)), 4),
    }


class LivingWorldStore:
    def __init__(self, path: Path | None = None) -> None:
        if path is None:
            base = os.environ.get("POKEBIO_STATE_DIR", "/state")
            path = Path(base) / "living_world" / "state.json"
        self.path = path
        self._lock = threading.Lock()
        self._data: dict[str, Any] | None = None

    def _blank(self) -> dict[str, Any]:
        return {"version": 1, "updated_at": None, "sessions": {},
                "bonds": {}, "interactions": [], "memories": [],
                "discoveries": [], "habitat_mods": [], "initiative": [],
                "ai_calls": {}, "audit": []}

    def _load(self) -> dict[str, Any]:
        if self._data is not None:
            return self._data
        try:
            data = json.loads(self.path.read_text())
            if not isinstance(data, dict) or "bonds" not in data:
                raise ValueError("bad shape")
            for k, v in self._blank().items():
                data.setdefault(k, v)
        except Exception:
            data = self._blank()
        self._data = data
        return data

    def _save(self) -> None:
        assert self._data is not None
        self._data["updated_at"] = _now()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._data, separators=(",", ":")))
            tmp.replace(self.path)
        except Exception:
            pass  # in-memory locally; Volume in prod

    # --- roster ------------------------------------------------------
    def roster(self, limit: int = 24) -> dict[str, Any]:
        """Sample of real persistent-world individuals (diverse
        species first); labelled benchmark fallback when no state."""
        base = os.environ.get("POKEBIO_STATE_DIR", "/state")
        path = Path(base) / "automation" / "world_state.json"
        try:
            state = json.loads(path.read_text())
            agents = [a for a in state.get("agents") or []
                      if isinstance(a, dict) and a.get("alive", True)]
        except Exception:
            agents = []
        if not agents:
            cast = ["pikachu", "bulbasaur", "pidgeotto", "squirtle",
                    "gyarados", "eevee", "charmander", "oddish"]
            return {"source": "benchmark_fallback_labelled",
                    "world_tick": None, "population": None,
                    "organisms": [self._organism_view(
                        {"id": f"bench-{s}", "species": s}) for s in cast]}
        agents.sort(key=lambda a: _hash01(a.get("id")))
        picked, seen = [], set()
        for a in agents:  # diverse species first
            if a.get("species") not in seen:
                picked.append(a); seen.add(a.get("species"))
            if len(picked) >= limit:
                break
        if len(picked) < limit:
            for a in agents:
                if a not in picked:
                    picked.append(a)
                if len(picked) >= limit:
                    break
        return {"source": "persistent_automation",
                "world_tick": state.get("world_tick"),
                "population": len(agents),
                "last_tick_at": state.get("last_tick_at"),
                "organisms": [self._organism_view(a) for a in picked]}

    def _ctx(self, agent: dict[str, Any]) -> dict[str, Any]:
        phys = agent.get("physiology") or {}
        sleep = agent.get("sleep_state")
        if isinstance(sleep, dict):
            sleep = sleep.get("state")
        return {"energy": phys.get("energy", agent.get("energy", 0.8)),
                "hydration": phys.get("hydration",
                                      agent.get("hydration", 0.8)),
                "hunger": phys.get("hunger", agent.get("hunger", 0.3)),
                "stress": phys.get("stress", agent.get("stress", 0.1)),
                "sleep_state": sleep,
                "behavior": agent.get("behavior") or "idle",
                "compartment_id": agent.get("compartment_id"),
                "age_ticks": agent.get("age_ticks"),
                "dev_stage": agent.get("dev_stage")}

    def _bond(self, organism_id: str) -> dict[str, Any]:
        d = self._load()
        b = d["bonds"].get(organism_id)
        if b is None:
            b = {k: 0.0 for k in BOND_DIMS}
            b.update({"organism_id": organism_id, "history": [],
                      "interactions": 0, "last_outcome": None,
                      "last_action": None})
            d["bonds"][organism_id] = b
        return b

    @staticmethod
    def milestone(bond: dict[str, float]) -> str:
        score = sum(bond.get(k, 0) for k in BOND_DIMS) / len(BOND_DIMS)
        name = MILESTONES[0][1]
        for threshold, label in MILESTONES:
            if score >= threshold:
                name = label
        return name

    def _organism_view(self, agent: dict[str, Any]) -> dict[str, Any]:
        oid, species = str(agent.get("id", "")), str(agent.get("species", ""))
        ctx = self._ctx(agent)
        traits = individual_traits(species, oid)
        bond = self._bond(oid)
        return {"id": oid, "species": species, "context": ctx,
                "traits": traits,
                "affect": affect_for(ctx, traits, bond),
                "bond": {k: round(bond[k], 4) for k in BOND_DIMS},
                "milestone": self.milestone(bond),
                "interactions": bond["interactions"]}

    # --- sessions / presence -----------------------------------------
    def session(self, player_id: str, biome: str = "grassland",
                position: list[float] | None = None) -> dict[str, Any]:
        with self._lock:
            d = self._load()
            s = {"player_id": player_id, "biome": biome,
                 "position": position or [0, 0, 0],
                 "started_at": _now(), "presence": "present"}
            d["sessions"][player_id] = s
            self._save()
            return s

    # --- interaction engine ------------------------------------------
    def interact(self, player_id: str, organism: dict[str, Any],
                 action: str, distance_m: float = 3.0,
                 weather: str | None = None,
                 seed: int = 42) -> dict[str, Any]:
        if action not in ACTIONS:
            raise ValueError(f"unknown action {action!r}")
        with self._lock:
            return self._interact(player_id, organism, action,
                                  distance_m, weather, seed)

    def _interact(self, player_id, organism, action, distance_m,
                  weather, seed):
        d = self._load()
        oid = str(organism.get("id", ""))
        species = str(organism.get("species", ""))
        if not oid or not species:
            raise ValueError("organism id and species required")
        ctx = {**self._ctx(organism),
               **{k: organism[k] for k in
                  ("energy", "hydration", "hunger", "stress",
                   "sleep_state", "behavior") if k in organism}}
        traits = individual_traits(species, oid)
        bond = self._bond(oid)
        affect = affect_for(ctx, traits, bond)
        base, demand, intimacy, anim = ACTION_PROFILE[action]
        energy = _clamp(float(ctx["energy"])); hunger = _clamp(float(ctx["hunger"]))
        stress = _clamp(float(ctx["stress"]))
        sleeping = ctx.get("sleep_state") in ("asleep", "drowsy")
        reasons: list[str] = []
        score = base
        # physiology
        if sleeping and action not in ("observe", "rest_together"):
            score -= 0.55; reasons.append("sleeping — autonomy protected")
        if action == "feed":
            score += 0.45 * hunger; reasons.append(f"hunger {hunger:.2f}")
        if demand > energy:
            score -= 0.5 * (demand - energy) * 2
            reasons.append("insufficient energy for demand")
        if action in ("rest_together",) :
            score += 0.3 * (1 - energy)
        if action == "play":
            score += 0.25 * traits["playfulness"] * energy
        score += 0.2 * traits["sociability"] - 0.15 * traits["independence"] * intimacy
        score += 0.25 * bond["trust"] + 0.15 * bond["familiarity"]
        score -= intimacy * 0.35 * (1 - bond["comfort"])
        score -= 0.3 * affect["fear"] + 0.15 * stress
        score += 0.15 * affect["curiosity"] if action in (
            "greet", "give_object", "offer_enrichment", "communicate") else 0
        if distance_m > 15:
            score -= 0.4; reasons.append("too far to engage")
        elif distance_m > 8 and action in ("pet", "feed", "give_object"):
            score -= 0.3; reasons.append("out of comfortable reach")
        if weather in ("heavy_rain", "thunderstorm") and action in (
                "play", "explore_together"):
            score -= 0.2; reasons.append(f"{weather} discourages activity")
        # memory influence: recent valenced memories of this player
        mems = [m for m in d["memories"]
                if m["organism_id"] == oid and m.get("player_id") == player_id]
        if mems:
            recent = mems[-5:]
            mv = sum(m["valence"] * m["salience"] for m in recent) / len(recent)
            score += 0.2 * mv
            reasons.append(f"memory valence {mv:+.2f} from {len(recent)} memories")
        # boundary respect: gentle follow-up after a refusal builds trust
        respected = (bond.get("last_outcome") in ("decline", "ignore")
                     and action in ("observe", "greet", "rest_together"))
        jitter = (_hash01(seed, oid, action, bond["interactions"]) - 0.5) * 0.12
        score = _clamp(score + jitter, -0.5, 1.2)
        # outcome selection (deterministic given seed+state)
        if action == "communicate" and bond["familiarity"] < 0.15 \
                and _hash01(seed, oid, "misread", bond["interactions"]) < 0.35:
            outcome = "misinterpret"
        elif score >= 0.62:
            outcome = "accept"
        elif score >= 0.5 and action in MODIFY_TO:
            outcome = "modify"
        elif score >= 0.45:
            outcome = "delay"
        elif score >= 0.32:
            outcome = "ignore" if traits["independence"] > 0.55 else "decline"
        elif _hash01(seed, oid, "indep", bond["interactions"]) < 0.25:
            outcome = "independent_response"
        else:
            outcome = "decline"
        effective = MODIFY_TO[action] if outcome == "modify" else action
        quality = {"accept": 1.0, "modify": 0.55, "delay": 0.25,
                   "misinterpret": 0.1, "ignore": -0.15,
                   "independent_response": 0.2, "decline": -0.3}[outcome]
        if respected:
            quality += 0.5
            reasons.append("boundary respected after refusal")
        # bonding: quality/context/personality, never raw count
        deltas = {}
        gain = 0.04 * quality * (0.6 + 0.4 * traits["sociability"])
        for dim, w in (("familiarity", 1.0), ("trust", 0.8),
                       ("affection", 0.7), ("comfort", 0.9),
                       ("cooperation", 0.6), ("attachment", 0.35),
                       ("playfulness", 0.8 if action in ("play", "offer_enrichment") else 0.2),
                       ("respect", 1.2 if respected else 0.3)):
            delta = gain * w * (1 - bond[dim]) if gain > 0 else gain * w * bond[dim]
            bond[dim] = round(_clamp(bond[dim] + delta), 4)
            deltas[dim] = round(delta, 4)
        bond["interactions"] += 1
        bond["last_outcome"], bond["last_action"] = outcome, action
        event_id = _id("evt", seed, oid, action, bond["interactions"],
                       round(score, 4))
        record = {"id": event_id, "at": _now(), "player_id": player_id,
                  "organism_id": oid, "species": species, "action": action,
                  "effective_action": effective, "outcome": outcome,
                  "score": round(score, 4), "reasons": reasons,
                  "bond_deltas": deltas, "milestone": self.milestone(bond),
                  "animation_state": ACTION_PROFILE[effective][3]
                  if outcome in ("accept", "modify") else "idle",
                  "weather": weather, "distance_m": distance_m}
        d["interactions"].append(record)
        d["interactions"] = d["interactions"][-CAPS["interactions"]:]
        bond["history"].append({"event_id": event_id, "action": action,
                                 "outcome": outcome, "at": record["at"]})
        bond["history"] = bond["history"][-100:]
        # memory formation (salience-gated, not every tick)
        salience = _clamp(0.3 + 0.4 * abs(quality) + 0.3 * intimacy)
        mem = {"id": _id("mem", event_id), "organism_id": oid,
               "species": species, "player_id": player_id,
               "kind": "social", "event_id": event_id,
               "at": record["at"], "context": action, "outcome": outcome,
               "valence": round(quality, 3), "salience": round(salience, 3),
               "confidence": 0.95}
        d["memories"].append(mem)
        d["memories"] = d["memories"][-CAPS["memories"]:]
        record["memory_id"] = mem["id"]
        record["communication"] = self._signal(species, oid, outcome,
                                               affect, bond)
        self._discover(d, player_id, "species_encounter", species,
                       event_id, f"First recorded encounter with {species}")
        if outcome == "accept":
            self._discover(d, player_id, "accepted_interaction",
                           f"{species}:{action}", event_id,
                           f"{species} accepted {action}")
        self._discover(d, player_id, "milestone",
                       f"{oid}:{record['milestone']}", event_id,
                       f"Bond milestone {record['milestone']} with {species}")
        self._save()
        return {**record, "affect": affect, "traits": traits,
                "bond": {k: bond[k] for k in BOND_DIMS}}

    def _signal(self, species, oid, outcome, affect, bond):
        """UPCP over PUCP: contextual signal, multiple interpretations."""
        try:
            from ..communication.repertoire import repertoire_for
            rep = repertoire_for(species)
            modalities = rep.get("modalities") or ["vocal", "posture"]
        except Exception:
            modalities = ["vocal", "posture"]
        intent = {"accept": "affiliative", "decline": "boundary",
                  "ignore": "disengaged", "delay": "hesitant",
                  "modify": "counter_offer", "misinterpret": "uncertain",
                  "independent_response": "self_directed"}[outcome]
        conf = round(_clamp(0.35 + 0.5 * bond["familiarity"]), 3)
        return {"signal_id": _id("sig", oid, outcome, bond["interactions"]),
                "organism_id": oid, "species": species,
                "modality": modalities[0] if modalities else "posture",
                "modalities": modalities, "intent": intent,
                "intensity": round(_clamp(0.3 + affect["arousal"] * 0.6), 3),
                "interpretations": [
                    {"meaning": intent, "confidence": conf},
                    {"meaning": "context_dependent_alternative",
                     "confidence": round(1 - conf, 3)}],
                "note": "interpretation, not literal speech; "
                        "meaning is contextual, never fixed"}

    def _discover(self, d, player_id, kind, key, event_id, title):
        if any(x["player_id"] == player_id and x["kind"] == kind
               and x["key"] == key for x in d["discoveries"]):
            return None
        rec = {"id": _id("disc", player_id, kind, key), "at": _now(),
               "player_id": player_id, "kind": kind, "key": key,
               "title": title, "evidence_event_id": event_id}
        d["discoveries"].append(rec)
        d["discoveries"] = d["discoveries"][-CAPS["discoveries"]:]
        return rec

    # --- initiative / journal / habitat / AI --------------------------
    def initiative(self, player_id: str, seed: int = 42) -> dict[str, Any]:
        """Autonomous social initiative proposals from bond/affect/
        personality with cooldown — emergent, not scripted encounters."""
        with self._lock:
            d = self._load()
            roster = self.roster(limit=24)["organisms"]
            proposals = []
            for org in roster:
                bond = self._bond(org["id"])
                last = max([i["at"] for i in d["initiative"]
                            if i["organism_id"] == org["id"]], default=0)
                if _now() - last < 900:  # 15-min cooldown
                    continue
                drive = (0.4 * org["affect"]["loneliness"]
                         + 0.3 * org["traits"]["sociability"]
                         + 0.3 * bond["attachment"]
                         + (_hash01(seed, org["id"], int(_now() // 900)) - 0.5) * 0.2)
                if drive > 0.42:
                    kind = ("approach_player" if bond["attachment"] > 0.2
                            else "invite_play" if org["traits"]["playfulness"] > 0.6
                            else "greet_companion")
                    rec = {"id": _id("init", org["id"], int(_now() // 900)),
                           "at": _now(), "organism_id": org["id"],
                           "species": org["species"], "kind": kind,
                           "drive": round(drive, 3),
                           "reason": "social motivation from affect/"
                                     "personality/attachment"}
                    proposals.append(rec)
                    d["initiative"].append(rec)
            d["initiative"] = d["initiative"][-CAPS["initiative"]:]
            self._save()
            return {"proposals": proposals[:10],
                    "note": "proposals only; organisms retain autonomy"}

    def journal(self, player_id: str) -> dict[str, Any]:
        d = self._load()
        return {"player_id": player_id,
                "discoveries": [x for x in d["discoveries"]
                                if x["player_id"] == player_id][-200:],
                "note": "evidence-backed only; no fabricated discoveries"}

    def companion(self, organism_id: str) -> dict[str, Any]:
        d = self._load()
        bond = self._bond(organism_id)
        mems = []
        for m in d["memories"]:
            if m["organism_id"] == organism_id:
                age_h = max(0.0, (_now() - m["at"]) / 3600)
                mems.append({**m, "effective_salience": round(
                    m["salience"] * math.exp(-age_h / 720), 4)})
        return {"organism_id": organism_id,
                "bond": {k: bond[k] for k in BOND_DIMS},
                "milestone": self.milestone(bond),
                "interactions": bond["interactions"],
                "history": bond["history"][-50:],
                "memories": mems[-50:]}

    def habitat_modify(self, player_id: str, kind: str, biome: str,
                       species: str | None = None) -> dict[str, Any]:
        if kind not in HABITAT_MODS:
            raise ValueError(f"unknown habitat modification {kind!r}")
        with self._lock:
            d = self._load()
            # ecological validation: niche suitability when species given
            suitability, reasons = 0.7, []
            if species:
                try:
                    from ..hlee.affinity import affinity
                    aff = affinity(species, ["clear"])
                    suitability = _clamp(0.6 + 0.3 * aff.get("score", 0))
                except Exception:
                    reasons.append("affinity unavailable; neutral suitability")
            approved = suitability >= 0.45
            rec = {"id": _id("hab", player_id, kind, biome, _now()),
                   "at": _now(), "player_id": player_id, "kind": kind,
                   "biome": biome, "species": species,
                   "approved": approved,
                   "suitability": round(suitability, 3),
                   "effect": ("ecological state proposal recorded; "
                              "authoritative environment remains "
                              "HLEE/compartments" if approved else
                              "rejected by ecological validation"),
                   "reasons": reasons}
            d["habitat_mods"].append(rec)
            d["habitat_mods"] = d["habitat_mods"][-CAPS["habitat_mods"]:]
            if approved:
                self._discover(d, player_id, "habitat_modification",
                               f"{kind}:{biome}", rec["id"],
                               f"Habitat modification {kind} in {biome}")
            self._save()
            return rec

    def ai_propose(self, organism: dict[str, Any], action: str,
                   use_ai: bool = False) -> dict[str, Any]:
        """Optional edge-AI personality proposal. Schema-validated,
        budget-capped, never mutates state; deterministic fallback."""
        oid, species = str(organism.get("id", "")), str(organism.get("species", ""))
        traits = individual_traits(species, oid)
        bond = self._bond(oid)
        fallback = {"source": "deterministic_fallback",
                    "proposal": {"tone": "gentle" if bond["trust"] < 0.3
                                 else "familiar",
                                 "suggested_action": action,
                                 "rationale": "personality/bond-derived"},
                    "mutates_state": False}
        if not use_ai:
            return fallback
        day = time.strftime("%Y-%m-%d", time.gmtime())
        with self._lock:
            d = self._load()
            if d["ai_calls"].get(day, 0) >= AI_DAILY_BUDGET:
                return {**fallback, "source": "budget_exhausted_fallback"}
            d["ai_calls"][day] = d["ai_calls"].get(day, 0) + 1
            self._save()
        try:
            from .ai_client import propose
            out = propose({"species": species, "action": action,
                           "traits": traits,
                           "bond_milestone": self.milestone(bond)})
            if out.get("source") != "gemini" or "proposal" not in out:
                return {**fallback, "label": out.get("label")}
            return {"source": "gemini", "model": out.get("model"),
                    "cached": out.get("cached", False),
                    "proposal": out["proposal"],
                    "mutates_state": False,
                    "note": "GAME_ENGINE_API proposal only; "
                            "organism still decides"}
        except Exception:
            return fallback

    def status(self) -> dict[str, Any]:
        d = self._load()
        roster = self.roster(limit=1)
        return {"system": "LWEE Living World Experience",
                "actions": list(ACTIONS), "outcomes": list(OUTCOMES),
                "bond_dimensions": list(BOND_DIMS),
                "sessions": len(d["sessions"]), "bonds": len(d["bonds"]),
                "interactions": len(d["interactions"]),
                "memories": len(d["memories"]),
                "discoveries": len(d["discoveries"]),
                "habitat_mods": len(d["habitat_mods"]),
                "roster_source": roster["source"],
                "world_tick": roster.get("world_tick"),
                "population": roster.get("population"),
                "ai": {**ai_status(), "optional": True,
                       "daily_budget": AI_DAILY_BUDGET},
                "governance": "player requests, organism decides; "
                              "no competing physiology; AI proposals only"}
