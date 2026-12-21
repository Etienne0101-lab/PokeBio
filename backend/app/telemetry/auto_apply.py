"""Validated auto-implementation of RSI proposals (Stephen, 2026-12-20).

Stephen authorized automating implementation of proposals that are
*demonstrated through rigorous validation*, instead of per-item
approval. Scope is deliberately narrow — bounded parameter
corrections only, applied as a reversible overlay the frontend reads:

AUTO-APPLY (all gates must pass):
  evidence   telemetry ready (>=3 breaching batches AND >=200 breach
             samples) OR screenshot-corroborated defect
  bounds     kind in PLAYBOOK_BOUNDS and |delta| within bound
  validation selftests_pass AND visual_qa_pass supplied by the
             validating run (weekly RSI / harness), not assumed
  metric     predicted/observed before->after improvement supplied
             (after < before for error metrics)
  reversible overlay entry + audit log + digest entry; revert API

NEVER auto: code changes, new species geometry, kinds outside the
playbook, deltas outside bounds, insufficient evidence. Those remain
Stephen-approval proposals exactly as before.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

MIN_BATCHES = 3
MIN_SAMPLES = 200
# kind -> max |delta| (mirrors KIND_PLAYBOOK bounds in rsi_orchestrator)
PLAYBOOK_BOUNDS = {
    "grounding_offset": 0.2,     # metres
    "eye_line_shift": 0.1,       # plane widths
    "gait_amplitude": 0.3,       # gain deviation from 1.0
    "wing_fold_gain": 0.3,
    "rom_gain": 0.3,
    "blend_time": 1.0,
}
MAX_AUDIT = 200


def evaluate_gates(candidate: dict[str, Any],
                   validation: dict[str, Any] | None) -> dict[str, Any]:
    """Pure gate evaluation. Returns {eligible, reasons[], failed[]}.

    ``validation`` is evidence from the validating run:
    {selftests_pass, visual_qa_pass, metric_before, metric_after,
     screenshot_corroborated}. Missing validation never passes.
    """
    v = validation or {}
    kind = str(candidate.get("kind", ""))
    delta = candidate.get("suggested_delta")
    reasons: list[str] = []
    failed: list[str] = []

    batches = candidate.get("breach_batches") or 0
    samples = candidate.get("breach_samples") or 0
    telemetry_ready = batches >= MIN_BATCHES and samples >= MIN_SAMPLES
    screenshot = bool(v.get("screenshot_corroborated")
                      or candidate.get("source") == "screenshot")
    if telemetry_ready:
        reasons.append(f"telemetry ready ({batches} batches/"
                       f"{samples} samples)")
    elif screenshot:
        reasons.append("screenshot-corroborated defect")
    else:
        failed.append(f"insufficient evidence ({batches}/"
                      f"{MIN_BATCHES} batches, {samples}/"
                      f"{MIN_SAMPLES} samples, no screenshot)")

    bound = PLAYBOOK_BOUNDS.get(kind)
    if bound is None:
        failed.append(f"kind {kind!r} outside auto-apply playbook "
                      "(Stephen approval required)")
    elif not isinstance(delta, (int, float)) or isinstance(delta, bool):
        failed.append("no numeric suggested_delta")
    elif abs(float(delta)) > bound:
        failed.append(f"delta {delta} exceeds playbook bound ±{bound}")
    else:
        reasons.append(f"bounded delta {delta} within ±{bound}")

    if v.get("selftests_pass") is True:
        reasons.append("selftests pass")
    else:
        failed.append("selftests not demonstrated passing")
    if v.get("visual_qa_pass") is True:
        reasons.append("visual QA pass")
    else:
        failed.append("visual QA not demonstrated passing")

    before, after = v.get("metric_before"), v.get("metric_after")
    if isinstance(before, (int, float)) and isinstance(after, (int, float)) \
            and float(after) < float(before):
        reasons.append(f"metric improves {before} -> {after}")
    else:
        failed.append("before/after metric improvement not demonstrated")

    return {"eligible": not failed, "reasons": reasons, "failed": failed,
            "governance": "validated auto-apply (Stephen 2026-12-20); "
                          "bounded overlay only, reversible, audited; "
                          "code/geometry/out-of-bounds still Stephen"}


class CorrectionOverlayStore:
    """Reversible per-species correction overlay + audit/digest log."""

    def __init__(self, path: Path | None = None) -> None:
        if path is None:
            base = os.environ.get("POKEBIO_STATE_DIR", "/state")
            path = Path(base) / "telemetry" / "correction_overlay.json"
        self.path = path
        self._lock = threading.Lock()
        self._data: dict[str, Any] | None = None

    def _load(self) -> dict[str, Any]:
        if self._data is not None:
            return self._data
        try:
            data = json.loads(self.path.read_text())
            if not isinstance(data, dict) or "overlay" not in data:
                raise ValueError("bad shape")
        except Exception:
            data = {"version": 1, "overlay": {}, "overlay_version": 0,
                    "audit": [], "updated_at": None}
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
            pass

    def auto_apply(self, candidate: dict[str, Any],
                   validation: dict[str, Any] | None) -> dict[str, Any]:
        """Apply iff every gate passes; otherwise record refusal."""
        gates = evaluate_gates(candidate, validation)
        species = str(candidate.get("species", "")).lower()
        kind = str(candidate.get("kind", ""))
        with self._lock:
            data = self._load()
            entry = {"at": time.time(), "species": species, "kind": kind,
                     "delta": candidate.get("suggested_delta"),
                     "gates": gates,
                     "digest": None}
            if not gates["eligible"] or not species:
                entry["action"] = "refused"
                entry["digest"] = (f"auto-apply refused {species} "
                                   f"{kind}: {'; '.join(gates['failed'])}")
                data["audit"] = (data["audit"] + [entry])[-MAX_AUDIT:]
                self._save()
                return {"applied": False, **entry}
            data["overlay_version"] = int(data.get("overlay_version", 0)) + 1
            data["overlay"].setdefault(species, {})[kind] = {
                "delta": float(candidate["suggested_delta"]),
                "version": data["overlay_version"],
                "applied_at": time.time(),
                "evidence": gates["reasons"],
                "reversible": True}
            entry["action"] = "auto_applied"
            entry["overlay_version"] = data["overlay_version"]
            entry["digest"] = (
                f"auto-applied {species} {kind} "
                f"delta={candidate['suggested_delta']} "
                f"(v{data['overlay_version']}; "
                f"{'; '.join(gates['reasons'])}) — revert via API")
            data["audit"] = (data["audit"] + [entry])[-MAX_AUDIT:]
            self._save()
            return {"applied": True, **entry}

    def revert(self, species: str, kind: str | None = None) -> dict[str, Any]:
        with self._lock:
            data = self._load()
            sp = data["overlay"].get(species.lower(), {})
            removed = {}
            if kind:
                if kind in sp:
                    removed[kind] = sp.pop(kind)
            else:
                removed = dict(sp)
                sp.clear()
            if not sp:
                data["overlay"].pop(species.lower(), None)
            if removed:
                data["overlay_version"] = \
                    int(data.get("overlay_version", 0)) + 1
                data["audit"] = (data["audit"] + [{
                    "at": time.time(), "action": "reverted",
                    "species": species.lower(), "kind": kind,
                    "digest": f"reverted {species} {kind or 'all'} "
                              f"corrections"}])[-MAX_AUDIT:]
                self._save()
            return {"species": species.lower(), "reverted": removed,
                    "overlay_version": data["overlay_version"]}

    def status(self) -> dict[str, Any]:
        with self._lock:
            data = self._load()
            return {
                "label": "validated auto-applied bounded corrections "
                         "(Stephen 2026-12-20); reversible overlay, "
                         "audited; code/geometry/out-of-bounds "
                         "proposals still require Stephen",
                "overlay": data["overlay"],
                "overlay_version": data["overlay_version"],
                "audit_tail": data["audit"][-20:],
                "digest": [a["digest"] for a in data["audit"][-20:]
                           if a.get("digest")],
                "gates": {"min_batches": MIN_BATCHES,
                          "min_samples": MIN_SAMPLES,
                          "playbook_bounds": PLAYBOOK_BOUNDS,
                          "requires": ["evidence", "bounds",
                                       "selftests_pass",
                                       "visual_qa_pass",
                                       "metric improvement"]},
            }
