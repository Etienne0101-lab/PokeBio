"""Persistent engineering memory: per-species technical record.

Derived record (audit + PQI + defects) merged with persisted history
(diagnoses, plans, decisions) on the Volume, capped. This is what
lets the studio resume without rediscovering known problems.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

MAX_HISTORY_PER_SPECIES = 50
MAX_SPECIES = 200


class EngineeringMemory:
    def __init__(self, path: Path | None = None) -> None:
        if path is None:
            base = os.environ.get("POKEBIO_STATE_DIR", "/state")
            path = Path(base) / "ai_3d_studio" / "engineering_memory.json"
        self.path = path
        self._data: dict[str, Any] | None = None

    def _load(self) -> dict[str, Any]:
        if self._data is None:
            try:
                self._data = json.loads(self.path.read_text())
            except (OSError, ValueError):
                self._data = {"species": {}}
        return self._data

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._data))
            tmp.replace(self.path)
        except OSError:
            pass  # read-only environments: memory stays in-process

    def record_event(self, species: str, kind: str,
                     summary: str) -> None:
        data = self._load()
        entry = data["species"].setdefault(species, {"history": []})
        entry["history"].append(
            {"ts": time.time(), "kind": kind, "summary": summary[:300]})
        entry["history"] = entry["history"][-MAX_HISTORY_PER_SPECIES:]
        if len(data["species"]) > MAX_SPECIES:
            oldest = sorted(data["species"],
                            key=lambda s: (data["species"][s]["history"]
                                           or [{"ts": 0}])[-1]["ts"])
            for s in oldest[:len(data["species"]) - MAX_SPECIES]:
                del data["species"][s]
        self._save()

    def history(self, species: str) -> list[dict[str, Any]]:
        return list(self._load()["species"].get(species, {})
                    .get("history", []))

    @staticmethod
    def record(species: str, audit: dict[str, Any], pqi: dict[str, Any],
               defects: list[dict[str, Any]],
               history: list[dict[str, Any]]) -> dict[str, Any]:
        worst = max(defects, key=lambda d: {"low": 1, "medium": 2,
                                            "high": 3,
                                            "critical": 4}[d["severity"]],
                    default=None)
        return {
            "species": species,
            "dex": audit.get("dex"),
            "family": audit.get("family"),
            "secondary_family": audit.get("secondaryFamily"),
            "asset_version": "audit-2026-12-14",
            "engineering_status": ("under_refinement" if defects
                                   else "passed"),
            "geometry": {"status": ("needs_improvement" if any(
                d["pqi_dimension"] == "geometry_topology"
                for d in defects) else "passed"),
                "animation_status": audit.get("animationStatus"),
                "joints": audit.get("joints"),
                "mapped_bones": audit.get("mappedBones"),
                "clips": audit.get("clips"),
                "blendshapes": audit.get("blendshapes")},
            "rigging": {"status": ("needs_improvement" if any(
                d["pqi_dimension"] in ("skeleton_architecture",
                                       "skinning_deformation")
                for d in defects) else "passed"),
                "multi_head": audit.get("multiHead"),
                "wing_source": audit.get("wingSource")},
            "animation": {"status": ("needs_improvement" if any(
                d["pqi_dimension"] == "animation_quality"
                for d in defects) else "passed"),
                "movement_coverage": (audit.get("movement") or {})
                .get("coverage")},
            "facial": {"mode": audit.get("faceMode"),
                       "correction": audit.get("faceCorrection")},
            "upaas_compatibility": (
                "full" if pqi["dimensions"]["upaas_compatibility"] >= 75
                else "partial" if pqi["dimensions"]
                ["upaas_compatibility"] >= 50 else "limited"),
            "pqi": pqi,
            "defects": defects,
            "next_priority": (worst["kind"] if worst else None),
            "history": history,
        }
