"""In-memory experience/relationship store (PPIL 1.0).

Deliberately process-local, like other PokeBio registries: it resets on
restart. Persistent storage is a PPIL 1.2 follow-up. Seeded generation
means individuals themselves are reproducible regardless.
"""
from __future__ import annotations

from typing import Any


class PersonalityMemory:
    def __init__(self) -> None:
        self.experiences: dict[str, list[dict[str, Any]]] = {}
        self.interpretations: list[dict[str, Any]] = []

    def record(self, individual_id: str, experience: dict[str, Any]) -> None:
        self.experiences.setdefault(individual_id, []).append(experience)

    def experiences_for(self, individual_id: str) -> list[dict[str, Any]]:
        return list(self.experiences.get(individual_id, []))

    def record_interpretation(self, record: dict[str, Any]) -> None:
        # Validated interpretations are stored so the same situation is
        # not re-asked of a provider repeatedly.
        self.interpretations.append(record)


MEMORY = PersonalityMemory()
