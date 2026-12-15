"""Personality memory store (PPIL 1.0, persistence added PPIL 1.2).

Experiences and validated interpretations per individual. When
PPIL_DATA_DIR is set, the process-wide MEMORY singleton persists to
disk via personality/persistence.py and reloads on startup; otherwise
it is process-local (seeded generation keeps individuals reproducible
regardless). Tests should use their own PersonalityMemory instances.
"""
from __future__ import annotations

from typing import Any


# Bounded retention (2026-12-15 step-cost pass): experiences are
# significant-event records appended forever; unbounded growth made
# the whole-file save cost minutes per write. Keep the most recent
# MAX_EXPERIENCES_PER_INDIVIDUAL per organism (recall surfaces use
# recent history) and cap interpretations likewise. This is the one
# behaviour-visible approximation in the pass: ancient significant
# events beyond the cap are forgotten.
MAX_EXPERIENCES_PER_INDIVIDUAL = 200
MAX_INTERPRETATIONS = 1000


class PersonalityMemory:
    def __init__(self) -> None:
        self.experiences: dict[str, list[dict[str, Any]]] = {}
        self.interpretations: list[dict[str, Any]] = []
        # Optional persistence hook (see personality/persistence.py).
        self.on_change = None

    def _notify(self) -> None:
        if self.on_change is not None:
            try:
                self.on_change()
            except Exception:  # noqa: BLE001 - persistence never breaks callers
                pass

    def record(self, individual_id: str, experience: dict[str, Any]) -> None:
        entries = self.experiences.setdefault(individual_id, [])
        entries.append(experience)
        if len(entries) > MAX_EXPERIENCES_PER_INDIVIDUAL:
            del entries[:len(entries) - MAX_EXPERIENCES_PER_INDIVIDUAL]
        self._notify()

    def experiences_for(self, individual_id: str) -> list[dict[str, Any]]:
        return list(self.experiences.get(individual_id, []))

    def record_interpretation(self, record: dict[str, Any]) -> None:
        # Validated interpretations are stored so the same situation is
        # not re-asked of a provider repeatedly.
        self.interpretations.append(record)
        if len(self.interpretations) > MAX_INTERPRETATIONS:
            del self.interpretations[
                :len(self.interpretations) - MAX_INTERPRETATIONS]
        self._notify()

    # -- serialization (PPIL 1.2 persistence) ---------------------------
    def to_dict(self) -> dict[str, Any]:
        return {"experiences": self.experiences,
                "interpretations": self.interpretations,
                "classification":
                    "evidence_derived_model_parameters_not_canon"}

    def load_dict(self, data: dict[str, Any]) -> None:
        experiences = data.get("experiences", {})
        interpretations = data.get("interpretations", [])
        if not isinstance(experiences, dict) \
                or not isinstance(interpretations, list):
            raise ValueError("malformed personality memory payload")
        self.experiences = {
            str(k): list(v)[-MAX_EXPERIENCES_PER_INDIVIDUAL:]
            for k, v in experiences.items()}
        self.interpretations = list(interpretations)[-MAX_INTERPRETATIONS:]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PersonalityMemory":
        memory = cls()
        memory.load_dict(data)
        return memory


MEMORY = PersonalityMemory()
