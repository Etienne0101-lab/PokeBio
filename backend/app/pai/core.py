"""PAI 1.0 foundation: agent registry, improvement cycle, memory, queue.

Deterministic orchestrator first (no LangGraph/Temporal/OpenHands/
MLflow/Postgres — see docs/PAI.md viability assessment). All state is
structured JSON on the Volume ($POKEBIO_STATE_DIR/pai/memory.json),
capped, atomic-replace, in-memory authoritative when no Volume is
mounted (local dev). Nothing here applies, deploys or pushes.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path
from typing import Any

# --- Agent registry ---------------------------------------------------
# autonomy: 1 assisted (research/recommend), 2 supervised (experiments,
# proposals), 3 conditional (ONLY the existing bounded validated
# parameter auto-apply gate; no agent holds it directly — the gate in
# telemetry/auto_apply.py does, and PAI merely surfaces eligibility).
AGENTS: list[dict[str, Any]] = [
    {"id": "research", "name": "Scientific Research Agent", "autonomy": 1,
     "can": ["search_openalex", "search_europepmc", "search_pubmed",
             "propose_evidence", "flag_contradiction"],
     "cannot": ["adopt_evidence", "modify_registry", "modify_code"]},
    {"id": "modelling", "name": "Biological Modeling Agent", "autonomy": 2,
     "can": ["propose_model", "propose_parameters"],
     "cannot": ["adopt_model", "modify_genetics", "modify_code"]},
    {"id": "experimentation", "name": "Simulation Experimentation Agent",
     "autonomy": 2,
     "can": ["run_bounded_experiment", "report_experiment"],
     "cannot": ["modify_live_world", "adopt_model"]},
    {"id": "behaviour", "name": "Behavioral Intelligence Agent", "autonomy": 1,
     "can": ["analyse_behaviour", "propose_model"],
     "cannot": ["modify_behaviour_engine", "modify_code"]},
    {"id": "evolution", "name": "Evolutionary Intelligence Agent", "autonomy": 2,
     "can": ["run_bounded_experiment", "propose_model"],
     "cannot": ["modify_genetics", "modify_inheritance_rules"]},
    {"id": "engineering", "name": "Software Engineering Agent", "autonomy": 1,
     "can": ["analyse_repository", "propose_change"],
     "cannot": ["modify_code", "deploy", "push", "merge"]},
    {"id": "qa", "name": "Quality Assurance Agent", "autonomy": 2,
     "can": ["validate_proposal", "reject_proposal"],
     "cannot": ["propose_model", "adopt_model", "modify_eval_criteria"]},
    {"id": "orchestration", "name": "Orchestration Agent", "autonomy": 2,
     "can": ["schedule_cycle", "triage_proposals", "surface_rsi"],
     "cannot": ["adopt_model", "deploy", "push", "modify_eval_criteria"]},
]
AGENT_IDS = {a["id"] for a in AGENTS}

# --- Improvement cycle -------------------------------------------------
STAGES = ["observe", "diagnose", "research", "propose", "experiment",
          "validate", "adopt", "monitor"]
# Adoption is never a PAI action: the cycle may only *record* that a
# proposal became eligible for an existing gate / Stephen's decision.
ADOPT_MEANING = ("eligible for existing gate or Stephen decision; "
                 "PAI itself adopts nothing")

# Evaluation criteria are immutable from inside PAI: fixed here, hashed,
# and any proposal carrying criteria overrides is refused. Changing
# them is a code change Stephen approves for push like any other.
EVAL_CRITERIA: dict[str, Any] = {
    "version": 1,
    "min_metric_improvement": 0.02,
    "max_regression": 0.0,
    "requires_independent_qa": True,
    "requires_reproducible_seed": True,
    "evidence_queue_only": True,
    "auto_adopt": "bounded_validated_parameters_only_existing_gate",
}
EVAL_CRITERIA_HASH = hashlib.sha256(
    json.dumps(EVAL_CRITERIA, sort_keys=True).encode()).hexdigest()[:16]

MEMORY_KINDS = ["scientific", "model", "simulation", "engineering", "agent"]
CAPS = {"scientific": 500, "model": 300, "simulation": 300,
        "engineering": 300, "agent": 500, "proposals": 200,
        "evidence_queue": 500, "cycles": 100, "audit": 500}

# Proposal kinds and who may approve adoption.
PROPOSAL_KINDS = {
    "evidence": "stephen",            # authoritative evidence: Stephen
    "model_parameters": "stephen",    # physiology/behaviour params
    "genetics": "stephen",            # inheritance rules: always Stephen
    "architecture": "stephen",
    "code": "stephen",
    "bounded_parameter": "existing_gate",  # RSI auto-apply gates only
    "research_direction": "stephen",
}


def _now() -> float:
    return time.time()


def _id(prefix: str, payload: Any) -> str:
    h = hashlib.sha256(json.dumps(payload, sort_keys=True,
                                   default=str).encode()).hexdigest()[:12]
    return f"{prefix}-{h}"


class PaiStore:
    """Institutional memory + proposal/evidence queues + cycle log."""

    def __init__(self, path: Path | None = None) -> None:
        if path is None:
            base = os.environ.get("POKEBIO_STATE_DIR", "/state")
            path = Path(base) / "pai" / "memory.json"
        self.path = path
        self._lock = threading.Lock()
        self._data: dict[str, Any] | None = None

    def _blank(self) -> dict[str, Any]:
        return {"version": 1, "updated_at": None,
                "memory": {k: [] for k in MEMORY_KINDS},
                "proposals": [], "evidence_queue": [], "cycles": [],
                "audit": []}

    def _load(self) -> dict[str, Any]:
        if self._data is not None:
            return self._data
        try:
            data = json.loads(self.path.read_text())
            if not isinstance(data, dict) or "memory" not in data:
                raise ValueError("bad shape")
            for k in MEMORY_KINDS:
                data["memory"].setdefault(k, [])
            for k in ("proposals", "evidence_queue", "cycles", "audit"):
                data.setdefault(k, [])
        except Exception:
            data = self._blank()
        self._data = data
        return data

    def _save(self) -> None:
        data = self._data
        assert data is not None
        data["updated_at"] = _now()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, separators=(",", ":")))
            tmp.replace(self.path)
        except Exception:
            pass  # in-memory authoritative locally; Volume in prod

    def _audit(self, event: str, detail: dict[str, Any]) -> None:
        d = self._load()
        d["audit"].append({"at": _now(), "event": event, **detail})
        d["audit"] = d["audit"][-CAPS["audit"]:]

    # --- memory --------------------------------------------------------
    def remember(self, kind: str, record: dict[str, Any]) -> dict[str, Any]:
        if kind not in MEMORY_KINDS:
            raise ValueError(f"unknown memory kind {kind!r}")
        with self._lock:
            d = self._load()
            rec = {"id": _id(kind[:3], [kind, record, _now()]),
                   "at": _now(), **record}
            d["memory"][kind].append(rec)
            d["memory"][kind] = d["memory"][kind][-CAPS[kind]:]
            self._save()
            return rec

    def memory(self, kind: str | None = None,
               limit: int = 50) -> dict[str, Any]:
        d = self._load()
        kinds = [kind] if kind in MEMORY_KINDS else MEMORY_KINDS
        return {k: d["memory"][k][-limit:] for k in kinds}

    # --- evidence queue (proposed only, never authoritative) ----------
    def queue_evidence(self, items: list[dict[str, Any]]) -> dict[str, Any]:
        with self._lock:
            d = self._load()
            seen = {(e.get("source"), e.get("external_id"))
                    for e in d["evidence_queue"]}
            added = 0
            for it in items:
                key = (it.get("source"), it.get("external_id"))
                if key in seen:
                    continue
                seen.add(key)
                d["evidence_queue"].append(
                    {"id": _id("ev", key), "at": _now(),
                     "status": "proposed_evidence", **it})
                added += 1
            d["evidence_queue"] = d["evidence_queue"][-CAPS["evidence_queue"]:]
            self._audit("evidence_queued", {"added": added})
            self._save()
            return {"added": added, "queue_size": len(d["evidence_queue"]),
                    "label": "proposed evidence only — not authoritative "
                             "until Stephen approves"}

    def evidence_queue(self, limit: int = 50) -> list[dict[str, Any]]:
        return self._load()["evidence_queue"][-limit:]

    # --- proposals + approval workflow ---------------------------------
    def propose(self, *, agent: str, kind: str, title: str,
                summary: str = "", payload: dict[str, Any] | None = None,
                cycle_id: str | None = None) -> dict[str, Any]:
        if agent not in AGENT_IDS:
            raise ValueError(f"unknown agent {agent!r}")
        if kind not in PROPOSAL_KINDS:
            raise ValueError(f"unknown proposal kind {kind!r}")
        payload = payload or {}
        if "eval_criteria" in payload or "criteria" in payload:
            raise ValueError("evaluation criteria are immutable inside PAI")
        if agent == "qa":
            raise ValueError("QA validates; it does not propose "
                             "(proposer/validator separation)")
        with self._lock:
            d = self._load()
            prop = {
                "id": _id("pai", [agent, kind, title, _now()]),
                "at": _now(), "agent": agent, "kind": kind,
                "title": title[:200], "summary": summary[:2000],
                "payload": payload, "cycle_id": cycle_id,
                "status": "awaiting_stephen",
                "approval_route": PROPOSAL_KINDS[kind],
                "qa": None, "decision": None,
                "eval_criteria_hash": EVAL_CRITERIA_HASH,
                "auto_adopt": False,
            }
            d["proposals"].append(prop)
            d["proposals"] = d["proposals"][-CAPS["proposals"]:]
            self._audit("proposal_created",
                        {"id": prop["id"], "agent": agent, "kind": kind})
            self._save()
            return prop

    def proposals(self, status: str | None = None) -> list[dict[str, Any]]:
        ps = self._load()["proposals"]
        return [p for p in ps if status is None or p["status"] == status]

    def _find(self, proposal_id: str) -> dict[str, Any]:
        for p in self._load()["proposals"]:
            if p["id"] == proposal_id:
                return p
        raise KeyError(proposal_id)

    def qa_validate(self, proposal_id: str, verdict: dict[str, Any],
                    validator: str = "qa") -> dict[str, Any]:
        """Independent QA verdict. Proposer may not validate itself."""
        with self._lock:
            p = self._find(proposal_id)
            if validator == p["agent"]:
                raise ValueError("proposer cannot validate its own proposal")
            if validator != "qa":
                raise ValueError("only the QA agent validates")
            p["qa"] = {"at": _now(), "validator": validator, **verdict}
            if verdict.get("passed") is False:
                p["status"] = "qa_rejected"
            self._audit("qa_verdict", {"id": proposal_id,
                                       "passed": verdict.get("passed")})
            self._save()
            return p

    def decide(self, proposal_id: str, decision: str,
               note: str = "") -> dict[str, Any]:
        """Stephen's decision. Approval != adoption: it records the
        decision; applying remains the existing mechanisms (code push
        approval, registry edit, RSI bounded gate, ...)."""
        if decision not in ("approved", "rejected", "deferred"):
            raise ValueError(f"bad decision {decision!r}")
        with self._lock:
            p = self._find(proposal_id)
            p["decision"] = {"at": _now(), "decision": decision,
                             "note": note[:500], "by": "stephen"}
            p["status"] = {"approved": "approved_pending_application",
                           "rejected": "rejected",
                           "deferred": "deferred"}[decision]
            self._audit("stephen_decision",
                        {"id": proposal_id, "decision": decision})
            self._save()
            return p

    # --- improvement cycle ---------------------------------------------
    def cycle_advance(self, cycle_id: str | None, stage: str,
                      note: str = "", agent: str = "orchestration"
                      ) -> dict[str, Any]:
        if stage not in STAGES:
            raise ValueError(f"unknown stage {stage!r}")
        with self._lock:
            d = self._load()
            cycle = None
            if cycle_id:
                cycle = next((c for c in d["cycles"]
                              if c["id"] == cycle_id), None)
                if cycle is None:
                    raise KeyError(cycle_id)
            if cycle is None:
                if stage != STAGES[0]:
                    raise ValueError("a cycle starts at observe")
                cycle = {"id": _id("cyc", [_now(), note]),
                         "started_at": _now(), "stage": None, "log": []}
                d["cycles"].append(cycle)
                d["cycles"] = d["cycles"][-CAPS["cycles"]:]
            expected = STAGES[(STAGES.index(cycle["stage"]) + 1)
                              % len(STAGES)] if cycle["stage"] else STAGES[0]
            if stage != expected:
                raise ValueError(
                    f"cycle order enforced: expected {expected}, got {stage}")
            cycle["stage"] = stage
            entry = {"at": _now(), "stage": stage, "agent": agent,
                     "note": note[:1000]}
            if stage == "adopt":
                entry["meaning"] = ADOPT_MEANING
            cycle["log"].append(entry)
            self._audit("cycle_advance",
                        {"id": cycle["id"], "stage": stage})
            self._save()
            return cycle

    def cycles(self, limit: int = 20) -> list[dict[str, Any]]:
        return self._load()["cycles"][-limit:]

    def status(self) -> dict[str, Any]:
        d = self._load()
        return {
            "engine": "PAI (PokeBio Autonomous Intelligence)",
            "version": "1.0 foundation",
            "autonomy_mode": "Level 2 supervised; Level 3 only via "
                             "existing bounded validated auto-apply gate",
            "agents": AGENTS,
            "cycle_stages": STAGES,
            "eval_criteria": EVAL_CRITERIA,
            "eval_criteria_hash": EVAL_CRITERIA_HASH,
            "counts": {
                "memory": {k: len(d["memory"][k]) for k in MEMORY_KINDS},
                "proposals": len(d["proposals"]),
                "awaiting_stephen": sum(
                    1 for p in d["proposals"]
                    if p["status"] == "awaiting_stephen"),
                "evidence_queue": len(d["evidence_queue"]),
                "cycles": len(d["cycles"]),
            },
            "governance": [
                "no self-code-modification, deploy or push",
                "evidence enters proposed queue only",
                "proposer != validator (QA separation)",
                "evaluation criteria immutable inside PAI",
                "code/genetics/evidence/architecture: Stephen approval",
                "auto-adopt: bounded validated parameters via existing "
                "RSI gate only",
            ],
        }
