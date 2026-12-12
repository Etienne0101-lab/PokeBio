"""Open-but-governed trait vocabulary (PPIL 1.1).

Stephen's directive (2026-12-11): behaviour must support adaptive
modification and evolutionary adaptation over time and through lineage,
fully integrated and hereditary with evolutionary, social, and
behavioural intelligence — "we want to have leverage to add to the
accepted traits in certain cases."

So the trait vocabulary is OPEN but GOVERNED. The 9 core traits are
accepted and immutable. New behavioural labels — proposed by hosted
inference, crystallized from repeated experience, transmitted socially,
or arising by mutation in heredity — are recorded as *candidates* with
provenance and an evidence count, never silently discarded and never
silently canonized. A candidate is promoted to *accepted* when its
evidence count reaches the promotion threshold (default 3) or by
explicit acceptance. Accepted emergent traits can be expressed by
generated individuals, inherited by offspring, spread socially, and
reported to selection. Candidates are not auto-expressed by the
generator, but an individual who acquired one through experience or
social learning keeps expressing it, and offspring can inherit it —
acquired adaptation first, hereditary assimilation via selection in
later generations (Baldwin-effect framing).

All values remain evidence-derived model parameters, not canon.
The registry is serializable (to_dict/from_dict) and persists to disk
when PPIL_DATA_DIR is set (personality/persistence.py, PPIL 1.2).
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from .traits import TRAITS

PROMOTION_THRESHOLD = 3
_MAX_NAME_LEN = 40
_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{2,39}$")

# Keyword heuristics linking an emergent label to an M2 locus, applied
# only at registration time and recorded on the definition. BOLD is the
# M2 boldness locus, SOC the sociability locus. This is a modelling
# convenience, not a claim about real genetics.
_LOCUS_KEYWORDS = {
    "BOLD": ("bold", "defens", "vigil", "guard", "territor", "assert",
             "dominan", "confront"),
    "SOC": ("social", "affiliat", "sooth", "groom", "cooperat",
            "companion", "bond", "nurtur"),
}


def normalize_trait_name(raw: Any) -> str | None:
    """Normalize a proposed label to snake_case, or None if garbage.

    Accepts human/model variation ("Defensively Reactive",
    "defensively-reactive") and rejects empty, over-long, or
    non-snake_case labels without raising — callers (especially the
    inference validator) must never crash on a model's label.
    """
    if not isinstance(raw, str):
        return None
    name = raw.strip().lower()
    name = re.sub(r"[\s\-]+", "_", name)
    name = re.sub(r"_+", "_", name).strip("_")
    if len(name) > _MAX_NAME_LEN or not _NAME_RE.match(name):
        return None
    return name


def infer_locus_link(name: str) -> str | None:
    for locus, keywords in _LOCUS_KEYWORDS.items():
        if any(k in name for k in keywords):
            return locus
    return None


@dataclass
class TraitDefinition:
    name: str
    kind: str = "emergent"            # core | emergent
    description: str = ""
    status: str = "candidate"         # candidate | accepted
    heritable: bool = True
    locus_link: str | None = None     # "BOLD" | "SOC" | None
    provenance: dict[str, Any] = field(default_factory=dict)
    evidence_count: int = 0
    species_scope: list[str] = field(default_factory=list)  # [] = general
    promotion_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TraitDefinition":
        return cls(**{k: data[k] for k in cls.__dataclass_fields__
                      if k in data})


class TraitRegistry:
    """Governed registry of core + emergent behavioural traits."""

    def __init__(self, promotion_threshold: int = PROMOTION_THRESHOLD):
        self.promotion_threshold = promotion_threshold
        # Optional persistence hook (see personality/persistence.py):
        # called after every mutation; failures inside the hook are
        # the hook's problem — it must never raise into callers.
        self.on_change = None
        self._traits: dict[str, TraitDefinition] = {}
        for name in TRAITS:
            self._traits[name] = TraitDefinition(
                name=name, kind="core", status="accepted", heritable=True,
                locus_link=("SOC" if name == "sociability" else
                            "BOLD" if name == "courage" else None),
                provenance={"source": "ppil_1_0_core",
                            "first_seen": "PPIL 1.0 core trait vocabulary"},
                evidence_count=0,
                promotion_reason="core trait (PPIL 1.0)")

    def _notify(self) -> None:
        if self.on_change is not None:
            try:
                self.on_change()
            except Exception:  # noqa: BLE001 - persistence never breaks callers
                pass

    # -- queries ---------------------------------------------------------
    def get(self, name: str) -> TraitDefinition | None:
        normalized = normalize_trait_name(name)
        return self._traits.get(normalized) if normalized else None

    def is_accepted(self, name: str) -> bool:
        definition = self.get(name)
        return definition is not None and definition.status == "accepted"

    def is_known(self, name: str) -> bool:
        return self.get(name) is not None

    def all_traits(self) -> list[TraitDefinition]:
        core = [self._traits[t] for t in TRAITS]
        emergent = sorted(
            (d for d in self._traits.values() if d.kind == "emergent"),
            key=lambda d: d.name)
        return core + emergent

    def accepted_emergent_for_species(
            self, species: str) -> list[TraitDefinition]:
        species = species.lower()
        return [d for d in self.all_traits()
                if d.kind == "emergent" and d.status == "accepted"
                and (not d.species_scope or species in d.species_scope)]

    # -- mutation --------------------------------------------------------
    def register_candidate(
            self, name: Any, source: str, context: str = "",
            species: str | None = None, description: str = "",
            locus_link: str | None = None,
            heritable: bool = True) -> TraitDefinition | None:
        """Record one piece of evidence for a proposed trait.

        Creates the candidate on first sight, increments evidence_count
        afterwards, and auto-promotes at the threshold. Returns the
        definition, or None if the label is garbage. Registering a core
        or already-accepted trait just counts evidence; core traits can
        never be demoted or removed.
        """
        normalized = normalize_trait_name(name)
        if normalized is None:
            return None
        existing = self._traits.get(normalized)
        if existing is not None:
            existing.evidence_count += 1
            if species and existing.kind == "emergent" \
                    and species.lower() not in existing.species_scope \
                    and existing.species_scope:
                existing.species_scope.append(species.lower())
            self._maybe_promote(existing)
            self._notify()
            return existing
        definition = TraitDefinition(
            name=normalized, kind="emergent", status="candidate",
            description=description, heritable=heritable,
            locus_link=locus_link or infer_locus_link(normalized),
            provenance={"source": source, "first_seen": context,
                        "species": species.lower() if species else None},
            evidence_count=1,
            species_scope=[species.lower()] if species else [])
        self._traits[normalized] = definition
        self._maybe_promote(definition)
        self._notify()
        return definition

    def _maybe_promote(self, definition: TraitDefinition) -> bool:
        if definition.status == "candidate" \
                and definition.evidence_count >= self.promotion_threshold:
            definition.status = "accepted"
            definition.promotion_reason = (
                f"evidence_count {definition.evidence_count} reached "
                f"promotion threshold {self.promotion_threshold}")
            return True
        return False

    def accept_trait(self, name: str,
                     reason: str = "explicit acceptance"
                     ) -> TraitDefinition | None:
        """Explicitly promote a candidate. None if unknown/garbage."""
        definition = self.get(name)
        if definition is None:
            return None
        if definition.status != "accepted":
            definition.status = "accepted"
            definition.promotion_reason = reason
            self._notify()
        return definition

    # -- serialization ---------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {"promotion_threshold": self.promotion_threshold,
                "traits": [d.to_dict() for d in self.all_traits()],
                "classification":
                    "evidence_derived_model_parameters_not_canon"}

    def load_dict(self, data: dict[str, Any]) -> None:
        """Restore emergent traits from a to_dict() payload in place
        (core traits are reseeded, never imported). Used by
        persistence to restore the process-wide REGISTRY singleton."""
        self.promotion_threshold = int(
            data.get("promotion_threshold", self.promotion_threshold))
        for name in [n for n, d in self._traits.items()
                     if d.kind == "emergent"]:
            del self._traits[name]
        for raw in data.get("traits", []):
            definition = TraitDefinition.from_dict(raw)
            if definition.kind != "core":
                self._traits[definition.name] = definition

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TraitRegistry":
        registry = cls(promotion_threshold=int(
            data.get("promotion_threshold", PROMOTION_THRESHOLD)))
        for raw in data.get("traits", []):
            definition = TraitDefinition.from_dict(raw)
            if definition.kind == "core":
                continue  # core traits are reseeded, never imported
            registry._traits[definition.name] = definition
        return registry


# Process-wide registry used by the API, validator, and engines when no
# explicit registry is passed. Persisted when PPIL_DATA_DIR is set
# (see personality/persistence.py). Tests should pass their own
# TraitRegistry.
REGISTRY = TraitRegistry()
