"""RSI Lane 4 orchestrator skeleton: triage + proposal generation.

Stephen approved the design 2026-12-14. Lanes 1-3 measure (motion
telemetry), visually verify (visual QA harness) and evolve
parameters in shadow. Lane 4 is the loop that turns their governed
candidates into *ranked, bounded proposals* for Stephen's one-line
decision:

    measure -> diagnose -> propose -> validate
            -> Stephen one-line decision -> apply -> remeasure

This skeleton implements diagnose/propose as pure, deterministic
functions over the existing candidate registries. It makes NO
external calls, writes NO state, and has NO code path that applies,
deploys or pushes anything: every proposal carries
``auto_apply: False`` and ``status: awaiting_stephen`` (or
``collecting_evidence`` when the underlying candidate has not yet
met its lane's evidence bar). Applying an approved proposal remains
the existing lane mechanisms (Lane 3 overlay approval, a code change
Stephen approves for push, etc.) — see docs/RSI_ORCHESTRATOR.md.

Triage score (0-100, documented, deterministic):

    score = 100 * severity * evidence_factor * confidence

- severity in [0,1]: how far the measured signal sits beyond its
  lane threshold (telemetry rolling mean / threshold, visual QA
  failure, evolution fitness gain), saturating.
- evidence_factor in [0.25,1]: log-scaled repeated evidence
  (breaching batches / samples / evolution runs); a single sighting
  never ranks at full weight.
- confidence in [0,1]: source reliability — Stephen screenshot
  1.0, visual QA render 0.8, motion telemetry proxy 0.7,
  shadow-evolution proxy fitness 0.5. Corroboration of the same
  species+kind by a second source raises confidence (capped 1.0).

Scores rank Stephen's attention; they are not proof a change is
correct. Proxy inputs stay labelled as proxies.
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any

# --- Triage constants (documented in docs/RSI_ORCHESTRATOR.md) -------
SOURCE_CONFIDENCE = {
    "screenshot": 1.0,      # Stephen's own visual ground truth
    "visual_qa": 0.8,       # headless render, pixel heuristics
    "telemetry": 0.7,       # runtime motion proxies
    "evolution": 0.5,       # shadow proxy fitness
    "validation": 0.9,      # automated manifest/audit checks
}
CORROBORATION_BOOST = 0.15
MAX_PROPOSALS = 50

# Candidate kind -> (bounded change description, likely files,
# expected metric movement, rollback). Files are *likely* touch
# points for a code proposal; parameter_set applies via the Lane 3
# overlay and touches no files.
KIND_PLAYBOOK: dict[str, dict[str, Any]] = {
    "grounding_offset": {
        "change": "per-species grounding offset (bounded ±0.2 m)",
        "files": ["frontend/src/organism3d/assets/model-audit.ts",
                  "frontend/src/organism3d/rendering/OrganismModel.tsx"],
        "expected": "ground_error mean falls below 0.08 threshold",
        "rollback": "remove the species offset entry (defaults restore)",
    },
    "eye_line_shift": {
        "change": "facial overlay eye-line shift (bounded ±0.1 plane widths)",
        "files": ["frontend/src/organism3d/upaas/facialOverlay.ts"],
        "expected": "overlay_error mean falls below 0.15 threshold",
        "rollback": "remove the FACE_CORRECTIONS entry",
    },
    "gait_amplitude": {
        "change": "gait amplitude gain (bounded 0.7-1.0)",
        "files": ["frontend/src/organism3d/animation/procedural.ts"],
        "expected": "foot_slide mean falls below 0.25 threshold",
        "rollback": "restore gain 1.0 / remove overlay entry",
    },
    "wing_fold_gain": {
        "change": "wing fold gain (bounded 0.7-1.3)",
        "files": ["frontend/src/organism3d/animation/procedural.ts",
                  "frontend/src/organism3d/upaas/UpaasAnimator.ts"],
        "expected": "wing_error mean falls below 0.20 threshold",
        "rollback": "restore gain 1.0 / remove overlay entry",
    },
    "rom_gain": {
        "change": "secondary-motion ROM gain (bounded 0.7-1.0)",
        "files": ["frontend/src/organism3d/upaas/UpaasAnimator.ts"],
        "expected": "rom_violations mean falls below 0.50 threshold",
        "rollback": "restore gain 1.0 / remove overlay entry",
    },
    "blend_time": {
        "change": "state blend-time factor (bounded 1.0-2.0)",
        "files": ["frontend/src/organism3d/upaas/universal.ts",
                  "frontend/src/organism3d/animation/procedural.ts"],
        "expected": "snap mean falls below 0.40 threshold",
        "rollback": "restore factor 1.0 / remove overlay entry",
    },
    "parameter_set": {
        "change": "approve shadow-evolved family parameter genome "
                  "(12 bounded genes, Lane 3 overlay)",
        "files": [],
        "expected": "family proxy fitness gain holds in live telemetry "
                    "before/after comparison",
        "rollback": "POST overlay revert restores shipped defaults",
    },
}
_VISUAL_QA_PLAYBOOK = {
    "change": "investigate + bounded rendering fix for the failing "
              "visual check (framing/registration/silhouette)",
    "files": ["frontend/src/organism3d/viewer/Organism3DViewer.tsx",
              "frontend/src/organism3d/viewer/framing.ts"],
    "expected": "visual QA capture passes; golden diff re-baselined "
                "only with Stephen's visual confirmation",
    "rollback": "revert the fix commit; golden frames unchanged",
}
_DEFAULT_PLAYBOOK = {
    "change": "bounded fix scoped in the proposal review",
    "files": [],
    "expected": "originating signal returns inside its threshold",
    "rollback": "revert the change; registries unchanged",
}

VALIDATION_GATES = [
    "frontend selftests pass",
    "backend targeted tests pass",
    "visual QA rerun: benchmark five + affected species pass",
    "telemetry before/after: originating metric moves as predicted "
    "(or proposal is reverted)",
    "Stephen screenshot confirmation for visual changes",
]


def _num(v: Any, default: float = 0.0) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return default
    f = float(v)
    return f if math.isfinite(f) else default


def _clamp01(v: float) -> float:
    return max(0.0, min(1.0, v))


def evidence_factor(batches: float, samples: float) -> float:
    """Log-scaled repeated-evidence weight in [0.25, 1].

    Full weight at the lanes' promotion bar (>=3 breaching batches
    and >=200 samples); a single sighting still surfaces at 0.25 so
    Stephen sees it, ranked low.
    """
    b = _clamp01(math.log1p(max(0.0, batches)) / math.log1p(3))
    s = _clamp01(math.log1p(max(0.0, samples)) / math.log1p(200))
    return round(0.25 + 0.75 * (0.5 * b + 0.5 * s), 4)


def triage_score(severity: float, batches: float, samples: float,
                 source: str, corroborated: bool = False) -> dict[str, Any]:
    confidence = SOURCE_CONFIDENCE.get(source, 0.5)
    if corroborated:
        confidence = min(1.0, confidence + CORROBORATION_BOOST)
    sev = _clamp01(severity)
    ev = evidence_factor(batches, samples)
    return {
        "score": round(100.0 * sev * ev * confidence, 2),
        "severity": round(sev, 4),
        "evidence_factor": ev,
        "confidence": round(confidence, 4),
        "source": source,
        "corroborated": corroborated,
        "formula": "100 * severity * evidence_factor * confidence",
    }


def _proposal_id(source: str, key: str) -> str:
    digest = hashlib.sha256(f"{source}:{key}".encode()).hexdigest()[:10]
    return f"rsi-{digest}"


def _base_proposal(source: str, key: str, cand: dict[str, Any],
                   severity: float, batches: float, samples: float,
                   title: str, bounded_change: dict[str, Any],
                   evidence: dict[str, Any]) -> dict[str, Any]:
    kind = str(cand.get("kind", "unknown"))
    play = KIND_PLAYBOOK.get(kind) or (
        _VISUAL_QA_PLAYBOOK if kind.startswith("visual_qa")
        else _DEFAULT_PLAYBOOK)
    ready = cand.get("status") == "ready_for_approval"
    return {
        "id": _proposal_id(source, key),
        "source": source,
        "species": cand.get("species"),
        "family": cand.get("family"),
        "state": cand.get("state"),
        "kind": kind,
        "title": title,
        "status": "awaiting_stephen" if ready else "collecting_evidence",
        "candidate_status": cand.get("status"),
        "triage": triage_score(severity, batches, samples, source),
        "evidence": evidence,
        "bounded_change": {
            "description": play["change"],
            **bounded_change,
        },
        "likely_files": play["files"],
        "expected_metric_movement": play["expected"],
        "validation_gates": list(VALIDATION_GATES),
        "rollback": play["rollback"],
        "decision_options": ["approve", "reject", "defer"],
        "governance": {
            "auto_apply": False,
            "auto_deploy": False,
            "auto_push": False,
            "decision": "Stephen one-line approve/reject/defer; "
                        "approval scope is this proposal only",
        },
    }


def proposals_from_telemetry(summary: dict[str, Any] | None
                             ) -> list[dict[str, Any]]:
    """Lane 1 candidates -> proposals. Severity saturates at 3x the
    candidate threshold on the rolling mean."""
    out = []
    for cand in (summary or {}).get("candidates", []) or []:
        if not isinstance(cand, dict) or cand.get("approved"):
            continue
        threshold = _num(cand.get("threshold"))
        mean = _num(cand.get("rolling_mean"))
        severity = _clamp01((mean / threshold - 1.0) / 2.0) \
            if threshold > 0 else 0.5
        # A breach at exactly threshold is still a breach: floor it.
        severity = max(0.2, severity)
        key = (f"{cand.get('species')}:{cand.get('state')}:"
               f"{cand.get('kind')}")
        out.append(_base_proposal(
            "telemetry", key, cand, severity,
            _num(cand.get("breach_batches")),
            _num(cand.get("breach_samples")),
            title=f"{cand.get('species')} {cand.get('state')}: "
                  f"{str(cand.get('kind')).replace('_', ' ')} "
                  f"({cand.get('metric')} mean {mean} vs "
                  f"threshold {threshold})",
            bounded_change={"suggested_delta":
                            cand.get("suggested_delta")},
            evidence={
                "metric": cand.get("metric"),
                "rolling_mean": mean, "threshold": threshold,
                "breach_batches": cand.get("breach_batches"),
                "breach_samples": cand.get("breach_samples"),
                "label": "telemetry-derived proxy, not visual proof",
            }))
    return out


def proposals_from_evolution(status: dict[str, Any] | None
                             ) -> list[dict[str, Any]]:
    """Lane 3 candidates -> proposals. Severity scales with proxy
    fitness gain (saturates at +3 points)."""
    out = []
    for cand in (status or {}).get("candidates", []) or []:
        if not isinstance(cand, dict) \
                or cand.get("status") in ("approved", "rejected",
                                          "reverted"):
            continue
        gain = _num(cand.get("fitness_gain"))
        severity = max(0.2, _clamp01(gain / 3.0))
        genome = cand.get("genome") or {}
        changed = {g: v for g, v in genome.items()
                   if isinstance(v, (int, float))
                   and abs(v - 1.0) > 0.05 and abs(v - 0.35) > 0.001}
        out.append(_base_proposal(
            "evolution", str(cand.get("id")), cand, severity,
            _num(cand.get("evidence_runs")),
            _num(cand.get("telemetry_samples")),
            title=f"{cand.get('family')} parameter set: proxy fitness "
                  f"+{gain:.2f} ({cand.get('baseline_source')} "
                  f"evidence)",
            bounded_change={"candidate_id": cand.get("id"),
                            "genes_changed": changed},
            evidence={
                "fitness": cand.get("fitness"),
                "fitness_gain": gain,
                "baseline_source": cand.get("baseline_source"),
                "telemetry_samples": cand.get("telemetry_samples"),
                "evidence_runs": cand.get("evidence_runs"),
                "label": "shadow proxy fitness, not visual truth",
            }))
    return out


def proposals_from_visual_qa(candidates: Any) -> list[dict[str, Any]]:
    """Lane 2 candidates (dict keyed by id, or list) -> proposals.
    A rendered failure is binary severity 0.8; repeated runs raise
    the evidence factor."""
    if isinstance(candidates, dict):
        rows = list(candidates.values())
    elif isinstance(candidates, list):
        rows = candidates
    else:
        rows = []
    out = []
    for cand in rows:
        if not isinstance(cand, dict) or cand.get("approved"):
            continue
        key = (f"{cand.get('species')}:{cand.get('state')}:"
               f"{cand.get('kind')}")
        out.append(_base_proposal(
            "visual_qa", key, cand, 0.8,
            _num(cand.get("breach_batches"), 1),
            _num(cand.get("breach_samples"), 1),
            title=f"{cand.get('species')} {cand.get('state')}: "
                  f"{str(cand.get('kind')).replace('_', ' ')} "
                  f"visual QA failure",
            bounded_change={"check": cand.get("metric")},
            evidence={
                "check": cand.get("metric"),
                "detail": cand.get("evidence"),
                "screenshot": cand.get("screenshot"),
                "breach_batches": cand.get("breach_batches"),
                "label": "headless render heuristic, not phone proof",
            }))
    return out


def proposals_from_screenshots(reports: Any) -> list[dict[str, Any]]:
    """Stephen screenshot reports (highest confidence) -> proposals.
    Each report: {species, state?, kind?, note}. A screenshot is
    visual ground truth, so severity 1.0 and ready immediately —
    the decision is still Stephen's."""
    out = []
    for i, rep in enumerate(reports or []):
        if not isinstance(rep, dict) or not rep.get("species"):
            continue
        cand = {"species": rep["species"],
                "state": rep.get("state", "idle"),
                "kind": rep.get("kind", "visual_defect"),
                "status": "ready_for_approval"}
        out.append(_base_proposal(
            "screenshot", f"{rep['species']}:{i}:{rep.get('note','')}",
            cand, 1.0, 3, 200,
            title=f"{rep['species']}: Stephen screenshot — "
                  f"{rep.get('note', 'visual defect')}",
            bounded_change={"note": rep.get("note")},
            evidence={"note": rep.get("note"),
                      "label": "Stephen visual ground truth"}))
    return out


def build_proposals(telemetry_summary: dict[str, Any] | None = None,
                    evolution_status: dict[str, Any] | None = None,
                    visual_qa_candidates: Any = None,
                    screenshot_reports: Any = None,
                    limit: int = MAX_PROPOSALS) -> dict[str, Any]:
    """Merge all lane registries into one ranked proposal list.

    Pure and deterministic: same inputs -> same proposals, same
    order (score desc, then id for stable ties). Corroboration:
    same species+kind from >=2 sources boosts each proposal's
    confidence and is recorded on it.
    """
    proposals = (
        proposals_from_telemetry(telemetry_summary)
        + proposals_from_evolution(evolution_status)
        + proposals_from_visual_qa(visual_qa_candidates)
        + proposals_from_screenshots(screenshot_reports))
    # Corroboration across sources for the same species+kind.
    sources_by_key: dict[tuple, set] = {}
    for p in proposals:
        key = (p["species"], p["kind"])
        sources_by_key.setdefault(key, set()).add(p["source"])
    for p in proposals:
        others = sources_by_key[(p["species"], p["kind"])] - {p["source"]}
        if others:
            # Only confidence (and therefore score) moves; severity
            # and evidence factor are preserved exactly.
            t = p["triage"]
            t["confidence"] = round(min(
                1.0, t["confidence"] + CORROBORATION_BOOST), 4)
            t["corroborated"] = True
            t["score"] = round(100.0 * t["severity"]
                               * t["evidence_factor"]
                               * t["confidence"], 2)
            p["corroborated_by"] = sorted(others)
    proposals.sort(key=lambda p: (-p["triage"]["score"], p["id"]))
    awaiting = [p for p in proposals
                if p["status"] == "awaiting_stephen"]
    return {
        "label": "RSI Lane 4 proposals: ranked, bounded, awaiting "
                 "Stephen's one-line decision; nothing auto-applies, "
                 "auto-deploys or auto-pushes",
        "proposals": proposals[:max(0, limit)],
        "counts": {
            "total": len(proposals),
            "awaiting_stephen": len(awaiting),
            "collecting_evidence": len(proposals) - len(awaiting),
            "by_source": {
                s: sum(1 for p in proposals if p["source"] == s)
                for s in sorted({p["source"] for p in proposals})},
        },
        "governance": {
            "auto_apply": False, "auto_deploy": False,
            "auto_push": False,
            "decision": "Stephen approve/reject/defer per proposal; "
                        "one approval covers that proposal only",
            "audit": "decisions recorded by the applying lane "
                     "(overlay version / commit / candidate status)",
        },
        "inputs": {
            "telemetry_candidates":
                len((telemetry_summary or {}).get("candidates") or []),
            "evolution_candidates":
                len((evolution_status or {}).get("candidates") or []),
            "visual_qa_candidates":
                len(visual_qa_candidates)
                if isinstance(visual_qa_candidates, (dict, list)) else 0,
            "screenshot_reports": len(screenshot_reports or []),
        },
    }


def load_visual_qa_candidates(path: str | None) -> Any:
    """Bounded optional read of the Lane 2 candidate registry when
    it is present on the serving filesystem (it normally lives in
    the workspace, not the Volume; absence is honest empty)."""
    if not path:
        return None
    try:
        from pathlib import Path
        p = Path(path)
        if not p.is_file() or p.stat().st_size > 512 * 1024:
            return None
        data = json.loads(p.read_text())
        return data if isinstance(data, (dict, list)) else None
    except Exception:
        return None
