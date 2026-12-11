"""Lineage — inheritance, provenance, rollback and fork.

Every organism carries a lineage_id, a parent pointer, and a mutation
log. Offspring inherit a recombined policy genome (the average of the
parents' weights, plus 1–2 seeded mutations) — recombination, not
obfuscated copying. Every mutation keeps the genome snapshot it came
from, so a lineage can be rolled back to any adopted mutation, and a
lineage can be forked to explore a different evolutionary branch.
"""
from __future__ import annotations

import random
import uuid
from typing import Any

from .models import LineageRecord, PolicyGenome
from .mutation_engine import MutationPatch
from .selection import random_mutation

LINEAGES: dict[str, LineageRecord] = {}


def new_lineage_id() -> str:
    return f"lin_{uuid.uuid4().hex[:8]}"


def create_lineage(organism_id: str, species: str, genome: PolicyGenome,
                   step: int = 0, parent_lineage_id: str | None = None,
                   generation: int = 0) -> LineageRecord:
    rec = LineageRecord(
        lineage_id=new_lineage_id(), organism_id=organism_id, species=species,
        parent_lineage_id=parent_lineage_id, generation=generation,
        genome=genome.model_copy(deep=True), created_step=step)
    rec.genome_snapshots.append({"step": step, "genome": genome.model_dump(),
                                 "label": "founder" if generation == 0 else "inherited"})
    LINEAGES[rec.lineage_id] = rec
    if parent_lineage_id and parent_lineage_id in LINEAGES:
        LINEAGES[parent_lineage_id].children.append(rec.lineage_id)
    return rec


def recombine(a: PolicyGenome, b: PolicyGenome, rng: random.Random) -> PolicyGenome:
    """Average two genomes with a small seeded jitter — inheritance."""
    def avg(table_a: dict[str, float], table_b: dict[str, float],
            lo: float, hi: float) -> dict[str, float]:
        out: dict[str, float] = {}
        # Sorted key order is load-bearing: iterating the raw set would
        # make the rng.uniform draws land on different keys per process
        # (PYTHONHASHSEED randomises set order for strings), so the same
        # seed+config produced different offspring genomes — and different
        # forest trajectories — across processes. Sorting pins the draw
        # order, restoring cross-process determinism (G-M2-2/G-M2-4 fix).
        for key in sorted(set(table_a) | set(table_b)):
            v = (table_a.get(key, 1.0 if lo == 0.5 else 0.0)
                 + table_b.get(key, 1.0 if lo == 0.5 else 0.0)) / 2.0
            out[key] = max(lo, min(hi, v + rng.uniform(-0.05, 0.05)))
        return out
    return PolicyGenome(
        utility_weights=avg(a.utility_weights, b.utility_weights, 0.5, 2.0),
        behavior_costs=avg(a.behavior_costs, b.behavior_costs, -0.05, 0.05),
        personality=avg(a.personality, b.personality, 0.0, 1.0))


def spawn_offspring_genome(parent: PolicyGenome, rng: random.Random,
                           n_mutations: int = 2) -> tuple[PolicyGenome, list[MutationPatch]]:
    """Child genome = recombined parent + 1–2 seeded mutations."""
    child = recombine(parent, parent, rng)
    patches: list[MutationPatch] = []
    for _ in range(max(1, min(2, n_mutations))):
        patch = random_mutation(rng, reason="inherited variation")
        child = patch.apply_to(child)
        patches.append(patch)
    return child, patches


def record_mutation(lineage_id: str, mutation_id: str, genome: PolicyGenome,
                    step: int, label: str) -> None:
    rec = LINEAGES.get(lineage_id)
    if rec is None:
        return
    rec.mutation_ids.append(mutation_id)
    rec.genome = genome.model_copy(deep=True)
    rec.genome_snapshots.append({"step": step, "genome": genome.model_dump(),
                                 "label": label, "mutation_id": mutation_id})


def rollback(lineage_id: str, mutation_id: str) -> dict[str, Any]:
    """Restore the genome snapshot from before the given mutation.

    The mutation is marked rolled back; later snapshots are kept for
    audit (history is never rewritten, only the live genome moves).
    """
    rec = LINEAGES.get(lineage_id)
    if rec is None:
        raise KeyError(f"unknown lineage {lineage_id}")
    idx = next((i for i, s in enumerate(rec.genome_snapshots)
                if s.get("mutation_id") == mutation_id), None)
    if idx is None or idx == 0:
        raise ValueError(f"mutation {mutation_id} has no prior snapshot to roll back to")
    prior = rec.genome_snapshots[idx - 1]["genome"]
    rec.genome = PolicyGenome(**prior)
    rec.genome_snapshots.append({"step": rec.created_step, "genome": prior,
                                 "label": f"rollback of {mutation_id}"})
    return {"lineage_id": lineage_id, "rolled_back_mutation": mutation_id,
            "restored_genome": prior,
            "note": "History preserved; the live genome was restored to the "
                    "snapshot before the mutation."}


def fork(lineage_id: str, organism_id: str, step: int) -> LineageRecord:
    """Fork a lineage: same genome, new branch, generation +1."""
    rec = LINEAGES.get(lineage_id)
    if rec is None:
        raise KeyError(f"unknown lineage {lineage_id}")
    return create_lineage(organism_id, rec.species, rec.genome, step=step,
                          parent_lineage_id=lineage_id, generation=rec.generation + 1)


def graph(lineage_id: str) -> dict[str, Any]:
    """Lineage graph: the chain from the founder to this lineage, plus children.

    Milestone 2: when the lineage is recorded in the tskit pedigree
    store (backend/app/genetics/pedigree.py), the graph is backed by
    the tree sequence — node/edge counts and IBD come from the
    durable store, not from a parallel table. The tree sequence is
    append-only; rollback never rewrites it. Lineages with no
    pedigree record fall back to the v1.1 chain implementation.
    LineageRecord API is unchanged.
    """
    rec = LINEAGES.get(lineage_id)
    if rec is None:
        raise KeyError(f"unknown lineage {lineage_id}")
    chain: list[dict[str, Any]] = []
    cur: LineageRecord | None = rec
    while cur is not None:
        chain.append({"lineage_id": cur.lineage_id, "organism_id": cur.organism_id,
                      "species": cur.species, "generation": cur.generation,
                      "mutations": list(cur.mutation_ids),
                      "genome": cur.genome.model_dump()})
        cur = LINEAGES.get(cur.parent_lineage_id) if cur.parent_lineage_id else None
    chain.reverse()
    out: dict[str, Any] = {"lineage_id": lineage_id, "species": rec.species,
                           "generation": rec.generation, "chain": chain,
                           "children": list(rec.children),
                           "mutation_count": len(rec.mutation_ids),
                           "snapshots": len(rec.genome_snapshots)}
    try:
        from ..genetics.pedigree import PEDIGREE
        ped = PEDIGREE.graph(lineage_id)
        out["pedigree"] = ped
        out["tskit_backed"] = True
    except (ImportError, KeyError):
        out["tskit_backed"] = False
    return out
