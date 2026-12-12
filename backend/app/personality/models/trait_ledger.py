"""Canonical trait ledger + governed merge (PPIL 1.4).

Stephen's directive (2026-12-12): a governed merge between the API
trait registry and the sim-world trait registry, mitigating the
determinism isolation with "full stack generative determinism".

Architecture: an append-only event ledger is the canonical source of
truth for the governed trait vocabulary. Both registries are
materialized projections of it:

- The API/inference path appends events as candidates are proposed
  (including inference provenance: prompt hash, model, provider,
  validator outcome), evidence accrues, and traits are accepted.
- A simulation/automation run pins a ledger version at start and
  works on that snapshot registry — merges never apply mid-run
  (snapshot isolation). At the run boundary, world-side changes are
  diffed into ledger events and a governed three-way merge combines
  the pinned base, the current ledger projection (API side), and the
  world registry.

Merge is CRDT-like and deterministic: evidence combines three-way
without double-counting shared base evidence, acceptance is monotonic
(accepted never demotes), provenance/species scope union, and genuine
conflicts (e.g. divergent locus_link) are recorded as merge_conflict
events awaiting explicit resolution — never auto-resolved silently.

Determinism contract: seed + ledger version (seq + content hash) +
inference event log replay reproduce the same registry, and hence the
same generative inputs, bit for bit. All values remain
evidence-derived model parameters, not canon.
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import os
from pathlib import Path
from typing import Any

from .trait_registry import (TraitDefinition, TraitRegistry,
                             normalize_trait_name)
from .traits import TRAITS

logger = logging.getLogger(__name__)

LEDGER_FILENAME = "trait_ledger.jsonl"

EVENT_TYPES = (
    "candidate_registered", "evidence_added", "trait_accepted",
    "trait_crystallized", "merge_applied", "merge_conflict",
    "conflict_resolved", "inference_recorded",
)
SOURCES = (
    "api_inference", "api_manual", "world_experience", "world_social",
    "world_heredity", "merge",
)


def _canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      default=str)


def registry_content_hash(registry: TraitRegistry) -> str:
    """Deterministic content hash of a registry projection."""
    payload = {
        "promotion_threshold": registry.promotion_threshold,
        "traits": [d.to_dict() for d in registry.all_traits()],
    }
    return hashlib.sha256(_canonical(payload).encode()).hexdigest()[:16]


def _definition_map(registry: TraitRegistry) -> dict[str, TraitDefinition]:
    return {d.name: d for d in registry.all_traits()}


def _clone_registry(registry: TraitRegistry) -> TraitRegistry:
    clone = TraitRegistry(
        promotion_threshold=registry.promotion_threshold)
    for definition in registry.all_traits():
        clone._traits[definition.name] = TraitDefinition.from_dict(
            copy.deepcopy(definition.to_dict()))
    return clone


# ---------------------------------------------------------------------------
# Governed three-way merge
# ---------------------------------------------------------------------------

def _merge_scope(base: list[str], a: list[str], b: list[str]) -> list[str]:
    """Species-scope merge. [] means general (all species), so the
    coverage union of general with anything is general."""
    if a == b:
        return list(a)
    if a == base:
        return list(b)
    if b == base:
        return list(a)
    if not a or not b:
        return []
    return sorted(set(a) | set(b))


def _merge_provenance(base: dict, a: dict, b: dict) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    sources = sorted({str(p.get("source")) for p in (base, a, b)
                      if p.get("source")})
    keys = sorted(set(base) | set(a) | set(b))
    for key in keys:
        if key == "sources":
            continue
        values = []
        for prov in (a, b):
            if key in prov and _canonical(prov[key]) not in [
                    _canonical(v) for v in values]:
                values.append(prov[key])
        if not values:
            if key in base:
                merged[key] = copy.deepcopy(base[key])
        elif len(values) == 1:
            merged[key] = copy.deepcopy(values[0])
        else:
            ordered = sorted(values, key=_canonical)
            merged[key] = copy.deepcopy(ordered[0])
            merged[f"{key}_variants"] = copy.deepcopy(ordered)
    if len(sources) > 1:
        merged["sources"] = sources
        if "source" not in merged:
            merged["source"] = sources[0]
    return merged


def _three_way(base: Any, a: Any, b: Any) -> tuple[Any, bool]:
    """(value, conflicted). Conflict only when both sides changed the
    same field away from base to different values; base wins."""
    if a == b:
        return a, False
    if a == base:
        return b, False
    if b == base:
        return a, False
    return base, True


def merge_registries(base: TraitRegistry, a: TraitRegistry,
                     b: TraitRegistry
                     ) -> tuple[TraitRegistry, list[dict[str, Any]]]:
    """Deterministic governed three-way merge of trait registries.

    Properties (tested): commutativity merge(base,a,b)==merge(base,b,a)
    modulo conflict a/b field ordering, idempotence merge(x,x,x)==x,
    monotonicity (accepted never demotes; evidence never decreases
    below either side's delta from base).
    """
    threshold = max(base.promotion_threshold, a.promotion_threshold,
                    b.promotion_threshold)
    # Three-way fast paths keep merge exactly idempotent: identical
    # sides merge to themselves, and a side unchanged from base yields
    # to the changed side, with no provenance enrichment drift.
    hash_base = registry_content_hash(base)
    hash_a, hash_b = registry_content_hash(a), registry_content_hash(b)
    if hash_a == hash_b:
        return _clone_registry(a), []
    if hash_a == hash_base:
        return _clone_registry(b), []
    if hash_b == hash_base:
        return _clone_registry(a), []
    merged = TraitRegistry(promotion_threshold=threshold)
    conflicts: list[dict[str, Any]] = []
    base_map, a_map, b_map = (_definition_map(base), _definition_map(a),
                              _definition_map(b))
    names = sorted(set(base_map) | set(a_map) | set(b_map))
    for name in names:
        bd, ad, bdd = base_map.get(name), a_map.get(name), b_map.get(name)
        present = [d for d in (ad, bdd) if d is not None]
        if not present:
            continue  # only in base; deletion is not a governed op
        kind = "core" if name in TRAITS else "emergent"
        base_ev = bd.evidence_count if bd else 0
        evidence = base_ev
        for side in (ad, bdd):
            if side is not None:
                evidence += max(0, side.evidence_count - base_ev)
        status = "accepted" if (
            kind == "core"
            or any(d.status == "accepted" for d in present)
            or evidence >= threshold) else "candidate"
        reasons = sorted({d.promotion_reason for d in present
                          if d.status == "accepted"
                          and d.promotion_reason})
        if status == "accepted" and kind == "core":
            reason = "core trait (PPIL 1.0)"
        elif reasons:
            reason = reasons[0]
        elif status == "accepted":
            reason = (f"evidence_count {evidence} reached promotion "
                      f"threshold {threshold} (governed merge)")
        else:
            reason = None

        def field(attr: str, default: Any) -> tuple[Any, Any, Any]:
            return (getattr(bd, attr) if bd else default,
                    getattr(ad, attr) if ad else default,
                    getattr(bdd, attr) if bdd else default)

        locus_base, locus_a, locus_b = field("locus_link", None)
        # A side that never saw the trait does not vote on its fields.
        if ad is None:
            locus, locus_conflict = locus_b, False
        elif bdd is None:
            locus, locus_conflict = locus_a, False
        else:
            locus, locus_conflict = _three_way(locus_base, locus_a, locus_b)
        if locus_conflict:
            conflicts.append({
                "trait": name, "field": "locus_link",
                "base": locus_base, "a": locus_a, "b": locus_b,
                "resolution": locus,
                "governance": "kept base; explicit resolve required"})

        desc_base, desc_a, desc_b = field("description", "")
        if ad is None:
            description, desc_conflict = desc_b, False
        elif bdd is None:
            description, desc_conflict = desc_a, False
        else:
            description, desc_conflict = _three_way(
                desc_base, desc_a, desc_b)
        if desc_conflict:
            conflicts.append({
                "trait": name, "field": "description",
                "base": desc_base, "a": desc_a, "b": desc_b,
                "resolution": description,
                "governance": "kept base; variants preserved in "
                              "provenance; explicit resolve required"})
        variants = sorted({d.description for d in present if d.description})

        her_base, her_a, her_b = field("heritable", True)
        if ad is None:
            heritable = her_b
        elif bdd is None:
            heritable = her_a
        else:
            heritable, _ = _three_way(her_base, her_a, her_b)

        provenance = _merge_provenance(
            bd.provenance if bd else {},
            ad.provenance if ad else {},
            bdd.provenance if bdd else {})
        if len(variants) > 1:
            provenance["description_variants"] = variants

        merged._traits[name] = TraitDefinition(
            name=name, kind=kind, description=description,
            status=status, heritable=bool(heritable),
            locus_link=locus, provenance=provenance,
            evidence_count=evidence,
            species_scope=_merge_scope(
                bd.species_scope if bd else [],
                ad.species_scope if ad else (bd.species_scope if bd else []),
                bdd.species_scope if bdd else (bd.species_scope if bd else [])),
            promotion_reason=reason)
    conflicts.sort(key=lambda c: (c["trait"], c["field"]))
    return merged, conflicts


def diff_registry_events(before: TraitRegistry, after: TraitRegistry,
                         source: str, context: str = ""
                         ) -> list[dict[str, Any]]:
    """Ledger events capturing before→after registry changes.

    New traits become candidate_registered (full definition snapshot),
    evidence growth becomes evidence_added with the delta, and status
    promotion becomes trait_accepted. Replaying these events onto
    `before` reproduces `after` (see TraitLedger.replay).
    """
    events: list[dict[str, Any]] = []
    before_map, after_map = _definition_map(before), _definition_map(after)
    for name in sorted(after_map):
        new = after_map[name]
        old = before_map.get(name)
        if old is None:
            events.append({
                "type": "candidate_registered", "source": source,
                "trait": name,
                "payload": {"definition": new.to_dict(),
                            "context": context},
                "provenance": dict(new.provenance)})
            continue
        delta = new.evidence_count - old.evidence_count
        if delta > 0:
            events.append({
                "type": "evidence_added", "source": source, "trait": name,
                "payload": {"delta": delta, "context": context,
                            "species_scope": list(new.species_scope)},
                "provenance": dict(new.provenance)})
        if old.status != "accepted" and new.status == "accepted":
            events.append({
                "type": "trait_accepted", "source": source, "trait": name,
                "payload": {"reason": new.promotion_reason or context},
                "provenance": dict(new.provenance)})
    return events


# ---------------------------------------------------------------------------
# Append-only ledger
# ---------------------------------------------------------------------------

class TraitLedger:
    """Append-only trait event log; replay projects a TraitRegistry."""

    def __init__(self, events: list[dict[str, Any]] | None = None,
                 path: Path | None = None):
        self._events: list[dict[str, Any]] = []
        self.path = Path(path) if path else None
        for event in events or []:
            self._append_local(event)

    # -- append ---------------------------------------------------------
    def _append_local(self, event: dict[str, Any]) -> dict[str, Any]:
        seq = len(self._events) + 1
        record = {
            "seq": seq,
            # Logical clock: seq is the timestamp authority, so replay
            # never depends on wall-clock. Wall time, when a caller
            # supplies it, rides in payload as provenance only.
            "timestamp": seq,
            "type": event["type"],
            "source": event.get("source", "merge"),
            "trait": event.get("trait"),
            "payload": copy.deepcopy(event.get("payload") or {}),
            "provenance": copy.deepcopy(event.get("provenance") or {}),
        }
        self._events.append(record)
        return record

    def append(self, event: dict[str, Any]) -> dict[str, Any]:
        """Append one event (and persist it when a path is bound)."""
        if event.get("type") not in EVENT_TYPES:
            raise ValueError(f"unknown ledger event type "
                             f"{event.get('type')!r}")
        record = self._append_local(event)
        if self.path is not None:
            self._persist_record(record)
        return record

    def extend(self, events: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [self.append(e) for e in events]

    def _persist_record(self, record: dict[str, Any]) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, sort_keys=True) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
        except Exception as exc:  # noqa: BLE001 - never break callers
            logger.warning("trait ledger append failed: %s", exc)

    # -- accessors --------------------------------------------------------
    @property
    def events(self) -> list[dict[str, Any]]:
        return copy.deepcopy(self._events)

    @property
    def seq(self) -> int:
        return len(self._events)

    def version(self) -> dict[str, Any]:
        """Ledger version: (seq, content hash of the projection)."""
        return {"seq": self.seq,
                "content_hash": registry_content_hash(self.replay())}

    def pending_conflicts(self) -> list[dict[str, Any]]:
        resolved = {
            (e["trait"], (e["payload"] or {}).get("field"))
            for e in self._events if e["type"] == "conflict_resolved"}
        pending = []
        for event in self._events:
            if event["type"] != "merge_conflict":
                continue
            conflict = dict(event["payload"].get("conflict") or {})
            if (conflict.get("trait"), conflict.get("field")) in resolved:
                continue
            pending.append({**conflict, "seq": event["seq"]})
        return pending

    # -- replay -----------------------------------------------------------
    def replay(self, upto_seq: int | None = None) -> TraitRegistry:
        """Project the registry at a ledger version. Deterministic:
        same event log → same registry and content hash."""
        registry = TraitRegistry()
        for event in self._events:
            if upto_seq is not None and event["seq"] > upto_seq:
                break
            self._apply(registry, event)
        return registry

    @staticmethod
    def _apply(registry: TraitRegistry, event: dict[str, Any]) -> None:
        etype, payload = event["type"], event.get("payload") or {}
        name = normalize_trait_name(event.get("trait") or "")
        if etype == "merge_applied":
            snapshot = payload.get("traits") or []
            threshold = payload.get("promotion_threshold")
            if threshold:
                registry.promotion_threshold = int(threshold)
            for raw in snapshot:
                definition = TraitDefinition.from_dict(
                    copy.deepcopy(raw))
                registry._traits[definition.name] = definition
            return
        if etype in ("merge_conflict", "inference_recorded"):
            return  # provenance/governance records; no projection effect
        if name is None:
            return
        if etype == "candidate_registered":
            snapshot = payload.get("definition")
            existing = registry._traits.get(name)
            if existing is None and isinstance(snapshot, dict):
                registry._traits[name] = TraitDefinition.from_dict(
                    copy.deepcopy(snapshot))
            elif existing is not None:
                existing.evidence_count += int(payload.get("delta", 1))
                registry._maybe_promote(existing)
            else:
                registry.register_candidate(
                    name, source=event.get("source", "merge"),
                    context=str(payload.get("context", "")),
                    species=payload.get("species"),
                    description=str(payload.get("description", "")),
                    locus_link=payload.get("locus_link"))
            return
        definition = registry._traits.get(name)
        if definition is None:
            definition = registry.register_candidate(
                name, source=event.get("source", "merge"),
                context=str(payload.get("context", "")),
                species=payload.get("species"))
            if definition is None:
                return
        if etype in ("evidence_added", "trait_crystallized"):
            definition.evidence_count += int(payload.get("delta", 1))
            scope = payload.get("species_scope")
            if isinstance(scope, list) and definition.species_scope:
                for species in scope:
                    if species not in definition.species_scope:
                        definition.species_scope.append(species)
            registry._maybe_promote(definition)
        elif etype == "trait_accepted":
            if definition.status != "accepted":
                definition.status = "accepted"
                definition.promotion_reason = str(
                    payload.get("reason", "explicit acceptance"))
        elif etype == "conflict_resolved":
            field_name = payload.get("field")
            if field_name in ("locus_link", "description", "heritable"):
                setattr(definition, field_name,
                        payload.get("chosen_value"))

    # -- governed merge ---------------------------------------------------
    def apply_governed_merge(self, base: TraitRegistry,
                             a: TraitRegistry, b: TraitRegistry,
                             context: str = ""
                             ) -> tuple[TraitRegistry,
                                        list[dict[str, Any]]]:
        """Merge two registry sides against their common base, append
        merge_conflict + merge_applied events, return (merged,
        conflicts). The merge_applied snapshot makes replay land
        exactly on the merged projection."""
        merged, conflicts = merge_registries(base, a, b)
        for conflict in conflicts:
            self.append({
                "type": "merge_conflict", "source": "merge",
                "trait": conflict["trait"],
                "payload": {"conflict": conflict, "context": context},
                "provenance": {"governance": "explicit resolve required"}})
        self.append({
            "type": "merge_applied", "source": "merge", "trait": None,
            "payload": {
                "context": context,
                "base_hash": registry_content_hash(base),
                "a_hash": registry_content_hash(a),
                "b_hash": registry_content_hash(b),
                "merged_hash": registry_content_hash(merged),
                "promotion_threshold": merged.promotion_threshold,
                "traits": [d.to_dict() for d in merged.all_traits()],
                "conflicts": conflicts},
            "provenance": {"governance": "three-way governed merge"}})
        return merged, conflicts

    def resolve_conflict(self, trait: str, field: str, chosen_value: Any,
                         reason: str = "explicit resolution"
                         ) -> dict[str, Any]:
        return self.append({
            "type": "conflict_resolved", "source": "api_manual",
            "trait": normalize_trait_name(trait) or trait,
            "payload": {"field": field, "chosen_value": chosen_value,
                        "reason": reason},
            "provenance": {"governance": "explicit resolution"}})

    # -- persistence --------------------------------------------------------
    @classmethod
    def load(cls, path: Path) -> "TraitLedger":
        """Load JSONL ledger; corrupt lines are skipped with a warning."""
        path = Path(path)
        events: list[dict[str, Any]] = []
        if path.exists():
            for lineno, line in enumerate(
                    path.read_text(encoding="utf-8").splitlines(), 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                    if not isinstance(record, dict) \
                            or record.get("type") not in EVENT_TYPES:
                        raise ValueError("not a ledger event")
                    events.append(record)
                except Exception as exc:  # noqa: BLE001 - tolerant load
                    logger.warning(
                        "trait ledger %s line %d skipped (%s)",
                        path, lineno, exc)
        return cls(events=events, path=path)

    def seed_from_registry(self, registry: TraitRegistry,
                           context: str = "seeded from registry file"
                           ) -> int:
        """Adopt an existing registry as the ledger's opening snapshot
        (migration when a registry file predates the ledger)."""
        emergent = [d for d in registry.all_traits()
                    if d.kind == "emergent"]
        if not emergent or self._events:
            return 0
        self.append({
            "type": "merge_applied", "source": "merge", "trait": None,
            "payload": {
                "context": context,
                "merged_hash": registry_content_hash(registry),
                "promotion_threshold": registry.promotion_threshold,
                "traits": [d.to_dict() for d in registry.all_traits()],
                "conflicts": []},
            "provenance": {"governance": "ledger adoption snapshot"}})
        return 1
