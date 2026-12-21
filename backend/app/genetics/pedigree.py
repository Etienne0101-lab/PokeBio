"""Pedigree and ancestry: tskit tree-sequence store (Milestone 2).

Every birth appends nodes/edges to a per-population tree sequence:
one individual per organism, two nodes per individual (one per
haplotype), and one edge per locus per transmitted haplotype from
the contributing parent's haplotype node to the child's haplotype
node, over the locus interval [i, i+1) of an 8-unit sequence. The
tree sequence IS the pedigree — there is no second, parallel
pedigree table to drift out of sync.

The Python-side parent map (organism -> parents) is derived from
the same birth records, and is what kinship / IBD path-counting
reads. `kinship()` is Wright's kinship coefficient phi (full sibs
0.25, parent-offspring 0.25, unrelated 0). `ibd()` is the
coancestry — twice the kinship (full sibs 0.5, parent-offspring
0.5, half sibs 0.25, first cousins 0.125, unrelated 0) — because
the design's inbreeding thresholds are on that scale: IBD > 0.25
blocks a pairing, 0.125–0.25 flags it and reduces the score.

The tree sequence is append-only history and is never rewritten —
rollback restores a genome snapshot (lineage.py), it does not edit
the pedigree. The store is in-memory and resets on server restart,
like every other M1/v1.1 registry; that is stated, not hidden.

tskit (MIT) is a direct dependency — same licence class as the core.
"""
from __future__ import annotations

import json
import time
from typing import Any, Optional

import tskit

from .models import BirthRecord, SyntheticGenome

SEQUENCE_LENGTH = 8.0  # one unit per locus, in LOCI order
_TIME_BASE = 1_000_000.0  # node time = base - birth_step*100 - generation
# (strictly decreasing along every parent -> child edge, which
# tskit requires: parent time must exceed child time; generation
# breaks same-step ties).


class PedigreeStore:
    """Append-only pedigree store backed by a tskit tree sequence."""

    def __init__(self) -> None:
        self.records: dict[str, BirthRecord] = {}
        self.order: list[str] = []
        self._ts: tskit.TreeSequence | None = None
        self._ts_dirty = True

    # -- recording ------------------------------------------------------
    def record_birth(self, record: BirthRecord) -> BirthRecord:
        # Measured phenotype (G-M2-2 fix): fill in the environmental
        # deviation + measured trait values when the creator did not
        # supply them. Derived deterministically from (seed,
        # organism_id) — see genetics/environment.py — so this never
        # touches the simulation's RNG stream and cannot change any
        # trajectory. The parents' measured phenotypes are derived
        # the same way from (seed, parent_id); when a parent's own
        # record exists its stored measured values are used instead
        # (identical by construction — same derivation).
        if not record.measured_trait_values and len(record.trait_values) == 8:
            from .environment import measured_trait_values as _measured
            measured, dev = _measured(record.trait_values, record.seed,
                                      record.organism_id)
            record.env_deviation = dev
            record.measured_trait_values = measured
        if not record.measured_parent_traits and record.parent_traits:
            from .environment import env_deviation as _dev
            mpt: dict[str, dict[str, float]] = {}
            for pid, pt in record.parent_traits.items():
                parent_rec = self.records.get(pid)
                if (parent_rec is not None
                        and parent_rec.measured_trait_values):
                    mpt[pid] = dict(parent_rec.measured_trait_values)
                elif len(pt) == 8:
                    dev = _dev(record.seed, pid)
                    mpt[pid] = {locus: round(pt[locus] + dev[locus], 4)
                                for locus in pt}
            if mpt:
                record.measured_parent_traits = mpt
        self.records[record.organism_id] = record
        if record.organism_id not in self.order:
            self.order.append(record.organism_id)
        self._ts_dirty = True
        return record

    def record_founder(self, organism_id: str, species: str,
                       genotype: SyntheticGenome,
                       trait_values: dict[str, float],
                       birth_step: int = 0, seed: int = 42,
                       lineage_id: str = "", deme: str = "") -> BirthRecord:
        rec = BirthRecord(
            organism_id=organism_id, species=species, parents=[],
            lineage_id=lineage_id, generation=0, birth_step=birth_step,
            seed=seed, genotype=genotype, trait_values=trait_values,
            parent_traits={}, mutation_events=[], mode="founder",
            deme=deme)
        return self.record_birth(rec)

    def set_deme(self, organism_id: str, deme: str) -> None:
        """Re-assign the recorded deme of one organism (population
        harness bookkeeping only — never changes a genotype, a trait
        value, or any frequency the record already contributed)."""
        rec = self.records.get(organism_id)
        if rec is not None:
            rec.deme = deme

    def get(self, organism_id: str) -> BirthRecord | None:
        return self.records.get(organism_id)

    def __len__(self) -> int:
        return len(self.records)

    def clear(self) -> None:
        self.records.clear()
        self.order.clear()
        self._ts = None
        self._ts_dirty = True

    # -- parent map / kinship -------------------------------------------
    def parents_of(self, organism_id: str) -> list[str]:
        rec = self.records.get(organism_id)
        return list(rec.parents) if rec else []

    def _ancestors_with_distance(self, organism_id: str,
                                 max_depth: int = 12) -> dict[str, int]:
        """All ancestors (including self at distance 0) with the
        shortest generational distance."""
        out: dict[str, int] = {organism_id: 0}
        frontier = [(organism_id, 0)]
        while frontier:
            cur, d = frontier.pop()
            if d >= max_depth:
                continue
            for p in self.parents_of(cur):
                if p not in out or out[p] > d + 1:
                    out[p] = d + 1
                    frontier.append((p, d + 1))
        return out

    def _paths(self, start: str, target: str,
               blocked: set[str], max_depth: int = 12) -> list[int]:
        """Lengths (in edges) of all simple paths from start up to
        target following parent links, never passing through a blocked
        node (blocked = other common ancestors). Returns a list of
        path lengths; empty when unreachable."""
        if start == target:
            return [0]
        found: list[int] = []
        stack = [(start, 0, {start})]
        while stack:
            cur, d, seen = stack.pop()
            if d >= max_depth:
                continue
            for p in self.parents_of(cur):
                if p in seen or p in blocked:
                    continue
                if p == target:
                    found.append(d + 1)
                else:
                    stack.append((p, d + 1, seen | {p}))
        return found

    def _paths_down(self, start: str, target: str,
                    blocked: set[str], max_depth: int = 12) -> list[int]:
        """Path lengths from ancestor `start` DOWN to `target`
        following child links (reverse of parent links)."""
        children: dict[str, list[str]] = {}
        for oid, rec in self.records.items():
            for p in rec.parents:
                children.setdefault(p, []).append(oid)
        if start == target:
            return [0]
        found: list[int] = []
        stack = [(start, 0, {start})]
        while stack:
            cur, d, seen = stack.pop()
            if d >= max_depth:
                continue
            for ch in children.get(cur, []):
                if ch in seen or ch in blocked:
                    continue
                if ch == target:
                    found.append(d + 1)
                else:
                    stack.append((ch, d + 1, seen | {ch}))
        return found

    def kinship(self, a: str, b: str) -> float:
        """Kinship coefficient phi(a, b), tabular recursion.

        phi(x, y) = (phi(parent1(x), y) + phi(parent2(x), y)) / 2
        expanding the younger individual; founders unrelated,
        phi(x, x) = 0.5 (inbreeding not tracked, as before).
        Mathematically equivalent to Wright's path method but
        memoised: the path enumeration was exponential in a deep,
        inbred pedigree (167 IBD calls = 149s at pop 7,031,
        freezing automation). Depth-capped at 24 generations;
        contributions beyond that are < (1/2)^24."""
        if a == b:
            return 0.5
        if a not in self.records or b not in self.records:
            return 0.0
        memo: dict[tuple[str, str], float] = {}

        def gen(oid: str) -> int:
            rec = self.records.get(oid)
            return int(getattr(rec, "generation", 0) or 0) if rec else 0

        def phi(x: str, y: str, depth: int) -> float:
            if x == y:
                return 0.5
            if depth > 24 or x not in self.records \
                    or y not in self.records:
                return 0.0
            key = (x, y) if x < y else (y, x)
            if key in memo:
                return memo[key]
            # Expand the younger (higher generation); tie: expand x.
            if gen(y) > gen(x):
                x, y = y, x
            parents = self.parents_of(x)
            if not parents:
                memo[key] = 0.0
                return 0.0
            total = sum(phi(p, y, depth + 1) for p in parents)
            value = total / (2.0 if len(parents) > 1 else 2.0)
            memo[key] = value
            return value

        return round(phi(a, b, 0), 4)

    def ibd(self, a: str, b: str) -> float:
        """IBD fraction between two organisms = coancestry, twice
        the kinship coefficient (Wright path method over the
        recorded pedigree). Full sibs 0.5, parent-offspring 0.5,
        half sibs 0.25, first cousins 0.125, unrelated 0. This is
        the scale the design's inbreeding thresholds use: > 0.25
        blocks a pairing, 0.125-0.25 flags it. Self-IBD is 1.0."""
        return min(1.0, 2.0 * self.kinship(a, b))

    # -- tskit tree sequence --------------------------------------------
    def to_tree_sequence(self) -> tskit.TreeSequence:
        """Build (or reuse the cached) tree sequence from the birth
        records. Rebuilt only when records changed."""
        if self._ts is not None and not self._ts_dirty:
            return self._ts
        tables = tskit.TableCollection(sequence_length=SEQUENCE_LENGTH)
        node_of: dict[tuple[str, int], int] = {}
        ind_of: dict[str, int] = {}
        for oid in self.order:
            rec = self.records[oid]
            meta = json.dumps({
                "organism_id": oid, "species": rec.species,
                "lineage_id": rec.lineage_id, "generation": rec.generation,
                "birth_step": rec.birth_step,
                "genotype": rec.genotype.model_dump(mode="json"),
            }).encode()
            ind = tables.individuals.add_row(metadata=meta)
            ind_of[oid] = ind
            for hap in (0, 1):
                node_of[(oid, hap)] = tables.nodes.add_row(
                    flags=tskit.NODE_IS_SAMPLE,
                    time=_TIME_BASE - rec.birth_step * 100 - rec.generation,
                    individual=ind)
        for oid in self.order:
            rec = self.records[oid]
            for locus_idx in range(8):
                lg = rec.genotype.loci[
                    ["THERM", "SIZE", "METAB", "SPEED",
                     "HYDRO", "RECOV", "BOLD", "SOC"][locus_idx]]
                for hap in (0, 1):
                    allele = lg.alleles[hap]
                    if allele.origin in ("founder", "controlled", ""):
                        continue
                    parent = allele.origin
                    # node_of is keyed by (organism_id, haplotype):
                    # a bare organism id is never a key, so the
                    # lookup must use the transmitted haplotype.
                    if (parent, allele.haplotype) not in node_of:
                        continue
                    tables.edges.add_row(
                        left=float(locus_idx), right=float(locus_idx + 1),
                        parent=node_of[(parent, allele.haplotype)],
                        child=node_of[(oid, hap)])
        tables.sort()
        self._ts = tables.tree_sequence()
        self._ts_dirty = False
        return self._ts

    def dump_bytes(self) -> bytes:
        """Serialise the tree sequence (round-trip test + export).
        tskit writes to a real file, so this goes via a temp file."""
        import os
        import tempfile
        fd, path = tempfile.mkstemp(suffix=".trees")
        try:
            os.close(fd)
            self.to_tree_sequence().dump(path)
            with open(path, "rb") as fh:
                return fh.read()
        finally:
            os.unlink(path)

    @classmethod
    def from_tree_sequence(cls, ts: tskit.TreeSequence) -> "PedigreeStore":
        """Rebuild a store from a tree sequence: individuals carry
        the genotype in metadata; edges rebuild the parent map."""
        store = cls()
        node_ind: dict[int, str] = {}
        for ind in ts.individuals():
            meta = ind.metadata
            if isinstance(meta, (bytes, bytearray)):
                meta = json.loads(meta.decode())
            oid = meta["organism_id"]
            node_ind[ind.id] = oid
            genotype = SyntheticGenome(**meta["genotype"])
            rec = BirthRecord(
                organism_id=oid, species=meta["species"],
                parents=[], lineage_id=meta.get("lineage_id", ""),
                generation=meta.get("generation", 0),
                birth_step=meta.get("birth_step", 0),
                genotype=genotype, mode="imported")
            store.records[oid] = rec
            store.order.append(oid)
        node_to_ind: dict[int, str] = {}
        for node in ts.nodes():
            if node.individual >= 0:
                node_to_ind[node.id] = node_ind[node.individual]
        parents: dict[str, set[str]] = {}
        for edge in ts.edges():
            child = node_to_ind.get(edge.child)
            parent = node_to_ind.get(edge.parent)
            if child and parent and child != parent:
                parents.setdefault(child, set()).add(parent)
        for oid, ps in parents.items():
            if oid in store.records:
                store.records[oid].parents = sorted(ps)
        store._ts_dirty = True
        return store

    @classmethod
    def load_bytes(cls, data: bytes) -> "PedigreeStore":
        import os
        import tempfile
        fd, path = tempfile.mkstemp(suffix=".trees")
        try:
            os.close(fd)
            with open(path, "wb") as fh:
                fh.write(data)
            return cls.from_tree_sequence(tskit.load(path))
        finally:
            os.unlink(path)

    def stats(self) -> dict[str, Any]:
        base = {"organisms": len(self.records),
                "births_recorded": len(self.records)}
        try:
            ts = self.to_tree_sequence()
        except Exception as exc:  # tskit time-ordering on restored
            # pedigrees must not break dynamics persistence.
            return {**base, "tskit_error": str(exc)[:200]}
        return {**base,
                "tskit_individuals": ts.num_individuals,
                "tskit_nodes": ts.num_nodes,
                "tskit_edges": ts.num_edges,
                "sequence_length": ts.sequence_length}

    def graph(self, lineage_id: str) -> dict[str, Any]:
        """Pedigree graph for one lineage: the focal organism, its
        ancestors and descendants, plus IBD for every pair in the
        family. Raises KeyError for an unknown lineage."""
        focal = [r for r in self.records.values()
                 if r.lineage_id == lineage_id]
        if not focal:
            raise KeyError(f"unknown lineage {lineage_id}")
        root = focal[0]
        family = set(self._ancestors_with_distance(root.organism_id))
        # descendants: reverse BFS from the focal organism
        children: dict[str, list[str]] = {}
        for oid, rec in self.records.items():
            for p in rec.parents:
                children.setdefault(p, []).append(oid)
        stack = [root.organism_id]
        while stack:
            cur = stack.pop()
            for ch in children.get(cur, []):
                if ch not in family:
                    family.add(ch)
                    stack.append(ch)
        nodes = [{"organism_id": oid,
                  "species": self.records[oid].species,
                  "generation": self.records[oid].generation,
                  "genotype": self.records[oid].genotype.summary(),
                  "lineage_id": self.records[oid].lineage_id}
                 for oid in sorted(family)]
        edges = [{"from": p, "to": oid}
                 for oid in sorted(family)
                 for p in self.records[oid].parents if p in family]
        fam = sorted(family)
        ibd_pairs = []
        for i in range(len(fam)):
            for j in range(i + 1, len(fam)):
                v = self.ibd(fam[i], fam[j])
                if v > 0:
                    ibd_pairs.append({"a": fam[i], "b": fam[j], "ibd": v})
        ts = self.to_tree_sequence()
        return {"lineage_id": lineage_id, "focal_organism": root.organism_id,
                "species": root.species, "nodes": nodes, "edges": edges,
                "ibd_pairs": ibd_pairs,
                "tskit": {"individuals": ts.num_individuals,
                          "nodes": ts.num_nodes, "edges": ts.num_edges},
                "note": "IBD is the coancestry (2x Wright kinship) from "
                        "the recorded pedigree. Tree sequence is "
                        "append-only; rollback never rewrites it."}


# Module-level store (same pattern as LINEAGES / _DEVELOPMENT:
# in-memory, resets on server restart).
PEDIGREE = PedigreeStore()
