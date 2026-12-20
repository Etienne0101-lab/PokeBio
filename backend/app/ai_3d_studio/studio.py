"""Chief Architect orchestrator + C3DRO refinement engine.

Cycle: inspect (audit/telemetry) -> diagnose (DeepSeek if configured,
else labelled deterministic local) -> plan (specialist tasks +
Blender operation plans) -> candidate proposal in RSI governance
format -> Stephen decision. Async and separate from the live sim;
DeepSeek never computes live bone positions.
"""
from __future__ import annotations

import json
from typing import Any

from . import agents as agents_mod
from . import blender_worker, diagnostics
from .deepseek_client import DeepSeekClient
from .engineering_memory import EngineeringMemory
from .schemas import plan as make_plan
from .schemas import task as make_task

BENCHMARK_FIVE = ["pikachu", "bulbasaur", "pidgeotto", "squirtle",
                  "gyarados"]


class Studio:
    def __init__(self, telemetry_store: Any = None) -> None:
        self.audit = diagnostics.load_audit()
        self.species: dict[str, Any] = self.audit.get("species", {})
        self.client = DeepSeekClient()
        self.memory = EngineeringMemory()
        self._telemetry = telemetry_store

    # -- evidence -----------------------------------------------------
    def _telemetry_score(self, species: str) -> float | None:
        if self._telemetry is None:
            try:
                from ..telemetry.motion_quality import MotionQualityStore
                self._telemetry = MotionQualityStore()
            except Exception:
                return None
        try:
            view = self._telemetry.species_view(species)
            return view.get("score") if view else None
        except Exception:
            return None

    def _audit_for(self, species: str) -> dict[str, Any]:
        if species not in self.species:
            raise KeyError(species)
        return self.species[species]

    # -- status / records ---------------------------------------------
    def status(self) -> dict[str, Any]:
        ranking = self.pqi_ranking(limit=151)
        pqis = [r["pqi"] for r in ranking]
        return {
            "studio": "P3DES — PokeBio Autonomous 3D Engineering Studio",
            "species_tracked": len(self.species),
            "benchmark_five": BENCHMARK_FIVE,
            "deepseek": self.client.status(),
            "blender": blender_worker.status(),
            "agents": len(agents_mod.AGENTS),
            "pqi_mean": round(sum(pqis) / len(pqis), 1) if pqis else None,
            "pqi_worst": ranking[:5],
            "pqi_best": ranking[-5:][::-1] if ranking else [],
            "governance": "candidate assets only; nothing auto-applies, "
                          "auto-deploys or auto-pushes; Stephen approves",
            "licence": "models/textures URL-only; Blender work on "
                       "candidate working copies, never bundled",
            "division_of_responsibility": {
                "osia": "personality, emotions, relationships",
                "behavior_engine": "intended behavior selection",
                "upaas": "behavior -> anatomical movement (local, "
                         "deterministic)",
                "c3dro": "continuous animation/articulation quality",
                "blender": "candidate asset creation/modification",
                "deepseek": "engineering direction, diagnosis, planning "
                            "(never live bone positions)"},
        }

    def pqi_ranking(self, limit: int = 20) -> list[dict[str, Any]]:
        rows = []
        for sp, a in self.species.items():
            q = diagnostics.pqi(sp, a, self._telemetry_score(sp))
            rows.append({"species": sp, "dex": a.get("dex"),
                         "family": a.get("family"), "pqi": q["pqi"],
                         "animation_status": a.get("animationStatus")})
        rows.sort(key=lambda r: r["pqi"])
        return rows[:max(1, min(limit, 151))]

    def species_record(self, species: str) -> dict[str, Any]:
        a = self._audit_for(species)
        score = self._telemetry_score(species)
        q = diagnostics.pqi(species, a, score)
        defects = diagnostics.defects_for(species, a, score)
        return EngineeringMemory.record(
            species, a, q, defects, self.memory.history(species))

    # -- diagnosis ------------------------------------------------------
    def diagnose(self, species: str,
                 instruction: str = "") -> dict[str, Any]:
        record = self.species_record(species)
        local = {
            "source": "local_deterministic",
            "label": "deterministic diagnosis from audit/telemetry "
                     "evidence (no LLM)",
            "summary": (f"{species}: PQI {record['pqi']['pqi']}, "
                        f"{len(record['defects'])} open defects, next "
                        f"priority {record['next_priority']}"),
            "defects": record["defects"],
        }
        result: dict[str, Any] = {"species": species, "record": record,
                                  "diagnosis": local,
                                  "instruction": instruction[:500]}
        if self.client.configured:
            try:
                reply = self.client.chat(
                    "You are the Chief 3D Architect of P3DES. Diagnose "
                    "from the structured evidence only; propose bounded "
                    "candidate corrections; never claim visual inspection "
                    "you did not perform. Reply with a text diagnosis "
                    "first; tool calls are optional supplements.",
                    json.dumps({"species": species,
                                "instruction": instruction[:500],
                                "pqi": record["pqi"],
                                "defects": record["defects"]})[:6000],
                    complex_task=bool(instruction))
                result["diagnosis"] = {
                    "source": reply.get("provider", "deepseek"),
                    "model": reply["model"],
                    "label": f"{reply.get('provider', 'deepseek')} "
                             "diagnosis over structured evidence; "
                             "tools/plans remain governed",
                    "summary": reply["content"] or (
                        "Model requested engineering tools: " +
                        ", ".join(tc["name"] for tc in
                                  reply["tool_calls"])),
                    "tool_calls": reply["tool_calls"],
                    "defects": record["defects"]}
            except Exception as exc:  # never leak key material
                # DeepSeekProviderError str is status/type/message only
                # (key scrubbed at source); other exceptions: type only.
                detail = (str(exc)[:400]
                          if type(exc).__name__
                          == "DeepSeekProviderError"
                          else type(exc).__name__)
                result["diagnosis"] = {
                    **local,
                    "label": local["label"] + f"; provider call failed "
                             f"({detail}), fell back locally"}
        self.memory.record_event(
            species, "diagnose",
            f"{result['diagnosis']['source']}: "
            f"{result['diagnosis']['summary'][:200]}")
        return result

    # -- refinement plan (C3DRO) ---------------------------------------
    def refinement_plan(self, species: str,
                        instruction: str = "") -> dict[str, Any]:
        record = self.species_record(species)
        tasks = []
        for d in record["defects"]:
            agent, operation, description, priority = \
                agents_mod.assign(d)
            t = make_task(species, d["id"], agent, operation,
                          description, priority)
            t["blender_plan"] = blender_worker.operation_plan(
                operation, species)
            tasks.append(t)
        tasks.sort(key=lambda t: -t["priority"])
        p = make_plan(species, tasks,
                      "c3dro_deterministic" if not instruction
                      else "interactive_instruction")
        p["instruction"] = instruction[:500]
        p["pqi_before"] = record["pqi"]["pqi"]
        p["expected_outcome"] = (
            "candidate revision with recomputed PQI + visual QA + "
            "telemetry before/after; retained only if measurably "
            "better and Stephen approves")
        # RSI-governance-compatible candidate envelope.
        p["rsi_candidate"] = {
            "id": f"{species}:p3des_plan:{p['id']}",
            "status": "awaiting_stephen_decision",
            "approved": False, "applied": False,
            "evidence": {"pqi": record["pqi"]["pqi"],
                         "defects": len(record["defects"]),
                         "label": "audit/telemetry evidence proxy"}}
        self.memory.record_event(
            species, "plan",
            f"{p['id']}: {len(tasks)} tasks, "
            f"next {record['next_priority']}")
        return p
