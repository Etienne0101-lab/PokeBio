"""All-151 first-class coverage audit (Stephen directive 2026-12-21).

Every species must carry the full spectrum endowed to the benchmark
species: organism profile, PPIL personality profile, chronotype,
niche profile, PUCP signal repertoire, HLEE weather affinity,
biological analogue (or explicit no-analogue), canonical evolution
chain membership, seed-data lifespan (mortality), and 3D model
registry entry. Genetics/OSIA/social learning are species-generic
engines (apply to any agent), verified by construction + tests.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_DATA = Path(__file__).resolve().parents[2] / "data"


def _load(name: str) -> Any:
    try:
        return json.loads((_DATA / name).read_text(encoding="utf-8"))
    except Exception:
        return {}


def species_coverage() -> dict[str, Any]:
    from ..communication.repertoire import repertoire_for
    from ..hlee.affinity import affinity
    from ..services.organism_store import STORE
    from .daynight import chronotype_for

    profiles = STORE.list()
    species = [p.pokemon for p in profiles]
    niche = _load("niche_profiles.json")
    niche_species = {str(r.get("species"))
                     for r in (niche.get("profiles") or [])
                     if isinstance(r, dict)} \
        if isinstance(niche, dict) else set()
    ppil = _load("ppil_species_profiles.json")
    # 141 generated + 10 hand-curated originals in code = 151.
    ppil_species = set((ppil.get("profiles") or {}).keys()) | {
        "pikachu", "bulbasaur", "charmander", "squirtle", "pidgeotto",
        "caterpie", "gyarados", "machop", "oddish", "abra"} \
        if isinstance(ppil, dict) else set()
    analogues = _load("generated_analogues.json")
    analogue_species = {str(r.get("pokemon"))
                        for r in (analogues.get("analogues") or [])
                        if isinstance(r, dict)} \
        if isinstance(analogues, dict) else set()
    no_analogue = {str(r.get("pokemon")) if isinstance(r, dict)
                   else str(r)
                   for r in (analogues.get("no_analogue") or [])} \
        if isinstance(analogues, dict) else set()
    registry = _load("model_registry.json")
    registry_species = {str(s.get("name", "")).lower()
                        for s in (registry.get("species") or [])} \
        if isinstance(registry, dict) else set()
    chains = {}
    try:
        chains = json.loads(
            (Path(__file__).resolve().parents[1]
             / "canonical_evolution" / "data"
             / "canonical_evolution_chains.json").read_text(
                 encoding="utf-8"))
    except Exception:
        chains = {}
    chain_species: set[str] = set()
    if isinstance(chains, dict):
        def _walk(node: Any) -> None:
            if isinstance(node, dict):
                sp = node.get("species")
                if isinstance(sp, dict) and sp.get("name"):
                    chain_species.add(str(sp["name"]))
                for v in node.values():
                    _walk(v)
            elif isinstance(node, list):
                for v in node:
                    _walk(v)
        _walk(chains.get("chains") or {})
    from ..evolution.seed_data import get_species_row

    counts: dict[str, int] = {}
    gaps: dict[str, list[str]] = {}

    def check(name: str, ok: bool, sp: str) -> None:
        counts[name] = counts.get(name, 0) + (1 if ok else 0)
        if not ok:
            gaps.setdefault(name, []).append(sp)

    for sp in species:
        check("organism_profile", STORE.get(sp) is not None, sp)
        check("ppil_profile", sp in ppil_species, sp)
        try:
            check("chronotype", chronotype_for(sp) is not None, sp)
        except Exception:
            check("chronotype", False, sp)
        check("niche_profile", sp in niche_species, sp)
        rep = repertoire_for(sp)
        check("pucp_repertoire", bool(rep.get("modalities")), sp)
        aff = affinity(sp, ["rain", "sunny"])
        check("hlee_affinity", "error" not in aff, sp)
        profile = STORE.get(sp)
        check("analogue_or_explicit_none",
              sp in analogue_species or sp in no_analogue
              or bool(getattr(profile, "analogues", None)), sp)
        check("canonical_chain", sp in chain_species, sp)
        check("seed_lifespan", get_species_row(sp) is not None, sp)
        check("model_registry", sp in registry_species, sp)
    return {
        "species_total": len(species),
        "coverage_counts": counts,
        "gaps": {k: sorted(v) for k, v in gaps.items() if v},
        "generic_engines": [
            "genetics (synthetic diploid, Mendelian)",
            "OSIA social intelligence + social learning",
            "PPIL tick learning + heredity",
            "PUCP communication conventions",
            "native mortality/disease, per-species cap 500",
            "seed-bank rescue/reintroduction (all 151 founders)",
            "canonical evolution triggers",
            "environment compartments + niche comfort",
        ],
        "label": "coverage audit; derived/modelled values labelled "
                 "in their subsystems, not canon",
    }
