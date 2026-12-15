"""Motion telemetry aggregation, quality scoring, correction candidates.

RSI Lane 1 (Stephen, 2026-12-14): the platform measures its own
real-time motion quality per species/state, scores it, and turns
threshold breaches into *governed correction candidates* — the same
promotion discipline as the PPIL trait ledger: candidate -> repeated
evidence -> Stephen's explicit approval. Candidates are NEVER
auto-applied; this module only records and ranks them.

Scores are telemetry-derived proxies (foot-slide estimate, ground
error, ROM violations, wing error, overlay registration estimate,
transition snap, frame time), not visual proof. Stephen's screenshot
loop remains the visual ground truth.

Storage: one bounded JSON document on the persistent Volume
($POKEBIO_STATE_DIR/telemetry/motion_quality.json), atomic replace.
Aggregate-only: no organism ids, no user data. The API is currently
unauthenticated (known, documented); ingestion is therefore bounded
by payload size, entry count, value ranges and a per-client rate
limit in the router.
"""
from __future__ import annotations

import json
import math
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

# --- Contract bounds -------------------------------------------------
MAX_ENTRIES_PER_BATCH = 64
MAX_SPECIES = 220          # 151 benchmarks + headroom, hard cap
MAX_STATES_PER_SPECIES = 24
MAX_SAMPLES_PER_ENTRY = 100_000
SPECIES_RE = re.compile(r"^[a-z0-9][a-z0-9\-']{0,40}$")
STATES = {
    "idle", "walk", "run", "escape", "jump", "land", "feed", "drink",
    "sleep", "play", "greet", "swim", "fly", "climb", "attack",
    "alert", "curious", "rest", "groom", "socialize", "recover",
    "turn", "perch", "glide", "approach", "display", "defend",
    "react", "ko", "investigate",
}
SOURCES = {"viewer", "habitat", "synthetic-seed"}

# metric -> (weight, normalisation scale: value at which penalty maxes)
# frame_ms is scored on excess over a 60fps frame (16.7ms).
METRIC_WEIGHTS: dict[str, tuple[float, float]] = {
    "foot_slide": (20.0, 0.50),    # m/s equivalent slide estimate
    "ground_error": (20.0, 0.30),  # m, mean |penetration/float|
    "rom_violations": (15.0, 2.0),  # per sample
    "wing_error": (15.0, 0.50),    # rad vs state expectation
    "overlay_error": (15.0, 0.50),  # eye extent vs head core (ratio-1)
    "snap": (10.0, 1.0),           # transition discontinuity magnitude
    "frame_ms": (5.0, 33.3),       # excess ms over 16.7
}
METRICS = tuple(METRIC_WEIGHTS)
# Signed auxiliary (not scored): mean signed ground offset, + = floating.
AUX_METRICS = ("ground_bias",)
VALUE_BOUNDS = {
    "foot_slide": (0.0, 5.0), "ground_error": (0.0, 3.0),
    "ground_bias": (-3.0, 3.0), "rom_violations": (0.0, 50.0),
    "wing_error": (0.0, 3.2), "overlay_error": (0.0, 3.0),
    "snap": (0.0, 10.0), "frame_ms": (0.0, 250.0),
}

# --- Correction candidate governance ---------------------------------
# metric -> (threshold on rolling mean, candidate kind, suggested
# direction). Promotion requires >= MIN_EVIDENCE_BATCHES breaching
# batches AND >= MIN_EVIDENCE_SAMPLES samples, then Stephen's explicit
# approval (approved flag stays False until he flips it; nothing in
# this codebase applies a candidate automatically).
CANDIDATE_RULES: dict[str, tuple[float, str]] = {
    "ground_error": (0.08, "grounding_offset"),
    "overlay_error": (0.15, "eye_line_shift"),
    "foot_slide": (0.25, "gait_amplitude"),
    "wing_error": (0.20, "wing_fold_gain"),
    "rom_violations": (0.50, "rom_gain"),
    "snap": (0.40, "blend_time"),
}
MIN_EVIDENCE_BATCHES = 3
MIN_EVIDENCE_SAMPLES = 200


def quality_score(means: dict[str, float | None]) -> float | None:
    """Weighted 0-100 score; weights renormalise over present metrics.

    penalty_i = weight_i * clamp(value_i / scale_i, 0, 1)
    (frame_ms: value = max(0, frame_ms - 16.7)).
    score = 100 - 100 * sum(penalty) / sum(weights present).
    Returns None when no scored metric is present.
    """
    penalty = 0.0
    weight_sum = 0.0
    for metric, (weight, scale) in METRIC_WEIGHTS.items():
        value = means.get(metric)
        if value is None or not math.isfinite(value):
            continue
        v = max(0.0, value - 16.7) if metric == "frame_ms" else max(0.0, value)
        penalty += weight * min(1.0, v / scale)
        weight_sum += weight
    if weight_sum == 0:
        return None
    return round(max(0.0, 100.0 - 100.0 * penalty / weight_sum), 2)


def _finite_number(v: Any) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    f = float(v)
    return f if math.isfinite(f) else None


def validate_batch(payload: Any) -> tuple[list[dict[str, Any]], str]:
    """Validate an ingestion payload. Returns (entries, error)."""
    if not isinstance(payload, dict):
        return [], "payload must be an object"
    source = payload.get("source", "viewer")
    if source not in SOURCES:
        return [], f"unknown source {source!r}"
    raw = payload.get("entries")
    if not isinstance(raw, list) or not raw:
        return [], "entries must be a non-empty list"
    if len(raw) > MAX_ENTRIES_PER_BATCH:
        return [], f"too many entries (>{MAX_ENTRIES_PER_BATCH})"
    entries: list[dict[str, Any]] = []
    for i, e in enumerate(raw):
        if not isinstance(e, dict):
            return [], f"entries[{i}] must be an object"
        species = str(e.get("species", "")).strip().lower()
        state = str(e.get("state", "")).strip().lower()
        if not SPECIES_RE.match(species):
            return [], f"entries[{i}].species invalid"
        if state not in STATES:
            return [], f"entries[{i}].state {state!r} not in vocabulary"
        samples = e.get("samples")
        if (isinstance(samples, bool) or not isinstance(samples, int)
                or not (1 <= samples <= MAX_SAMPLES_PER_ENTRY)):
            return [], f"entries[{i}].samples out of bounds"
        means_in = e.get("means")
        if not isinstance(means_in, dict) or not means_in:
            return [], f"entries[{i}].means must be a non-empty object"
        means: dict[str, float] = {}
        for metric, value in means_in.items():
            if metric not in VALUE_BOUNDS:
                return [], f"entries[{i}].means.{metric} unknown metric"
            f = _finite_number(value)
            lo, hi = VALUE_BOUNDS[metric]
            if f is None or not (lo <= f <= hi):
                return [], f"entries[{i}].means.{metric} out of bounds"
            means[metric] = f
        if not any(m in METRIC_WEIGHTS for m in means):
            return [], f"entries[{i}] has no scored metric"
        entries.append({"species": species, "state": state,
                        "samples": samples, "means": means,
                        "source": source})
    return entries, ""


class MotionQualityStore:
    """Bounded rolling aggregates + candidate registry, Volume-backed."""

    def __init__(self, path: Path | None = None) -> None:
        if path is None:
            base = os.environ.get("POKEBIO_STATE_DIR", "/state")
            path = Path(base) / "telemetry" / "motion_quality.json"
        self.path = path
        self._lock = threading.Lock()
        self._data: dict[str, Any] | None = None

    # -- persistence ---------------------------------------------------
    def _load(self) -> dict[str, Any]:
        if self._data is not None:
            return self._data
        try:
            data = json.loads(self.path.read_text())
            if not isinstance(data, dict) or "species" not in data:
                raise ValueError("bad shape")
        except Exception:
            data = {"version": 1, "species": {}, "candidates": {},
                    "batches": 0, "updated_at": None}
        self._data = data
        return data

    def _save(self) -> None:
        data = self._data
        assert data is not None
        data["updated_at"] = time.time()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, separators=(",", ":")))
            tmp.replace(self.path)
        except Exception:
            # Read-only/absent Volume (local dev): keep serving from
            # memory rather than failing ingestion.
            pass

    # -- ingestion -----------------------------------------------------
    def ingest(self, entries: list[dict[str, Any]]) -> dict[str, Any]:
        with self._lock:
            data = self._load()
            data["batches"] = int(data.get("batches", 0)) + 1
            accepted = dropped = 0
            for e in entries:
                sp = data["species"].get(e["species"])
                if sp is None:
                    if len(data["species"]) >= MAX_SPECIES:
                        dropped += 1
                        continue
                    sp = data["species"][e["species"]] = {"states": {}}
                st = sp["states"].get(e["state"])
                if st is None:
                    if len(sp["states"]) >= MAX_STATES_PER_SPECIES:
                        dropped += 1
                        continue
                    st = sp["states"][e["state"]] = {
                        "samples": 0, "batches": 0, "sums": {},
                        "counts": {}, "max": {}, "last_seen": None,
                        "sources": {}}
                n = e["samples"]
                st["samples"] += n
                st["batches"] += 1
                st["last_seen"] = time.time()
                st["sources"][e["source"]] = \
                    st["sources"].get(e["source"], 0) + n
                for metric, mean in e["means"].items():
                    st["sums"][metric] = st["sums"].get(metric, 0.0) + mean * n
                    st["counts"][metric] = st["counts"].get(metric, 0) + n
                    st["max"][metric] = max(st["max"].get(metric, mean), mean)
                accepted += 1
                self._update_candidates(data, e)
            self._save()
            return {"accepted": accepted, "dropped": dropped,
                    "batches_total": data["batches"]}

    def _means(self, st: dict[str, Any]) -> dict[str, float]:
        return {m: st["sums"][m] / st["counts"][m]
                for m in st["sums"] if st["counts"].get(m)}

    def _update_candidates(self, data: dict[str, Any],
                           entry: dict[str, Any]) -> None:
        """Threshold breach on the *batch* mean records evidence;
        status derives from accumulated evidence. Never auto-apply."""
        sp = data["species"][entry["species"]]
        st = sp["states"][entry["state"]]
        for metric, (threshold, kind) in CANDIDATE_RULES.items():
            value = entry["means"].get(metric)
            if value is None or value <= threshold:
                continue
            key = f"{entry['species']}:{entry['state']}:{kind}"
            cand = data["candidates"].get(key)
            if cand is None:
                cand = data["candidates"][key] = {
                    "species": entry["species"], "state": entry["state"],
                    "kind": kind, "metric": metric, "threshold": threshold,
                    "breach_batches": 0, "breach_samples": 0,
                    "first_seen": time.time(), "last_seen": None,
                    "approved": False, "applied": False}
            cand["breach_batches"] += 1
            cand["breach_samples"] += entry["samples"]
            cand["last_seen"] = time.time()
            cand["rolling_mean"] = round(
                self._means(st).get(metric, value), 4)
            cand["suggested_delta"] = self._suggested_delta(
                kind, cand["rolling_mean"],
                self._means(st).get("ground_bias"))
            cand["status"] = (
                "ready_for_approval"
                if cand["breach_batches"] >= MIN_EVIDENCE_BATCHES
                and cand["breach_samples"] >= MIN_EVIDENCE_SAMPLES
                else "collecting_evidence")

    @staticmethod
    def _suggested_delta(kind: str, rolling_mean: float,
                         ground_bias: float | None) -> float:
        """Bounded, conservative first-step suggestion (not applied)."""
        if kind == "grounding_offset" and ground_bias is not None:
            return round(max(-0.2, min(0.2, -0.5 * ground_bias)), 4)
        if kind == "eye_line_shift":
            return round(-min(0.1, 0.25 * rolling_mean), 4)
        if kind in ("gait_amplitude", "wing_fold_gain", "rom_gain"):
            return round(max(0.7, 1.0 - 0.3 * rolling_mean), 4)  # gain <1
        if kind == "blend_time":
            return round(min(2.0, 1.0 + 0.5 * rolling_mean), 4)  # factor >1
        return 0.0

    # -- reads ---------------------------------------------------------
    def _state_view(self, st: dict[str, Any]) -> dict[str, Any]:
        means = {m: round(v, 4) for m, v in self._means(st).items()}
        return {"samples": st["samples"], "batches": st["batches"],
                "means": means,
                "max": {m: round(v, 4) for m, v in st["max"].items()},
                "score": quality_score(means),
                "last_seen": st["last_seen"], "sources": st["sources"]}

    def summary(self, worst_limit: int = 15) -> dict[str, Any]:
        with self._lock:
            data = self._load()
            species_rows = []
            for name, sp in data["species"].items():
                states = {s: self._state_view(st)
                          for s, st in sp["states"].items()}
                scored = [v["score"] for v in states.values()
                          if v["score"] is not None]
                samples = sum(v["samples"] for v in states.values())
                # Sample-weighted species score across states.
                weighted = None
                if scored:
                    num = sum(v["score"] * v["samples"]
                              for v in states.values()
                              if v["score"] is not None)
                    den = sum(v["samples"] for v in states.values()
                              if v["score"] is not None)
                    weighted = round(num / den, 2) if den else None
                species_rows.append({
                    "species": name, "score": weighted,
                    "worst_state_score": min(scored) if scored else None,
                    "samples": samples, "states": states})
            ranked = sorted(
                (r for r in species_rows if r["score"] is not None),
                key=lambda r: r["score"])
            cands = sorted(data["candidates"].values(),
                           key=lambda c: -c["breach_batches"])
            return {
                "label": "telemetry-derived proxy scores, not visual proof",
                "species_tracked": len(species_rows),
                "batches_total": data.get("batches", 0),
                "updated_at": data.get("updated_at"),
                "worst_offenders": ranked[:worst_limit],
                "best": ranked[-5:][::-1] if ranked else [],
                "candidates": cands,
                "candidate_governance": {
                    "min_evidence_batches": MIN_EVIDENCE_BATCHES,
                    "min_evidence_samples": MIN_EVIDENCE_SAMPLES,
                    "auto_apply": False,
                    "promotion": "repeated evidence + Stephen approval",
                },
            }

    def all_species_rows(self) -> list[dict[str, Any]]:
        """Full per-species rows for Lane 3 family aggregation
        (summary() truncates its ranked lists for the panel)."""
        with self._lock:
            data = self._load()
            return [{"species": name,
                     "states": {s: self._state_view(st)
                                for s, st in sp["states"].items()}}
                    for name, sp in data["species"].items()]

    def species_view(self, species: str) -> dict[str, Any] | None:
        with self._lock:
            data = self._load()
            sp = data["species"].get(species.lower())
            if sp is None:
                return None
            states = {s: self._state_view(st)
                      for s, st in sp["states"].items()}
            cands = [c for c in data["candidates"].values()
                     if c["species"] == species.lower()]
            return {"species": species.lower(), "states": states,
                    "candidates": cands,
                    "label": "telemetry-derived proxy scores, "
                             "not visual proof"}
