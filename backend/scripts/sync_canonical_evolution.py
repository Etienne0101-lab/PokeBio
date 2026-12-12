#!/usr/bin/env python3
"""Sync canonical evolution chains for all 151 Gen 1 species.

Fetches pokemon-species for dex 1-151 through the cached PokéAPI
client, collects every evolution chain those species belong to
(including later-generation chain members such as Espeon, Steelix
or Crobat — canonical chain data, flagged by dex number at parse
time in chains.py; no benchmarks are invented for them), and merges
them into backend/app/canonical_evolution/data/
canonical_evolution_chains.json.

Merge rules (foundation rule — iterate, never replace):
  * Existing chain payloads and species_info entries are kept
    verbatim. A refetched payload that differs from the stored one
    is reported, not overwritten.
  * Output is deterministic: chains sorted by numeric id,
    species_info sorted by dex number, stable JSON formatting.
  * Re-running is idempotent.

Usage:  python3 backend/scripts/sync_canonical_evolution.py [--check]
  --check  report coverage/diffs without writing.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app.services.pokeapi_client import PokeApiClient  # noqa: E402

SEED_FILE = (BACKEND / "app" / "canonical_evolution" / "data"
             / "canonical_evolution_chains.json")
GEN1_DEX = range(1, 152)

NOTE = (
    "Canonical evolution chains fetched live from PokéAPI "
    "(https://pokeapi.co/api/v2/evolution-chain/) 2026-12-11; "
    "extended the same day to every chain containing a Gen 1 "
    "species (dex 1-151) via backend/scripts/"
    "sync_canonical_evolution.py. Chains may include "
    "later-generation members (dex > 151, e.g. Espeon, Steelix, "
    "Crobat): they are canonical chain data only, flagged by dex "
    "number when parsed; no benchmarks/kernels are invented for "
    "them. Classification: canonical_fictional_data. Raw payloads "
    "are stored verbatim; parsing happens in chains.py."
)


def _chain_member_names(node: dict) -> list[str]:
    names = [node["species"]["name"]]
    for child in node.get("evolves_to", []) or []:
        names.extend(_chain_member_names(child))
    return names


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true",
                    help="report only; do not write the seed file")
    args = ap.parse_args()

    client = PokeApiClient()
    existing = json.loads(SEED_FILE.read_text()) if SEED_FILE.exists() else {}
    chains: dict[str, dict] = dict(existing.get("chains", {}))
    species_info: dict[str, dict] = dict(existing.get("species_info", {}))
    diffs: list[str] = []
    fetched_chains = fetched_species = 0

    # 1. Gen 1 species -> chain ids.
    gen1_chain_ids: set[int] = set()
    for dex in GEN1_DEX:
        sp = client.fetch("pokemon-species", dex)
        url = (sp.get("evolution_chain") or {}).get("url", "")
        chain_id = int(url.rstrip("/").split("/")[-1])
        gen1_chain_ids.add(chain_id)
        info = {"id": sp.get("id"), "is_baby": bool(sp.get("is_baby")),
                "gender_rate": sp.get("gender_rate"),
                "growth_rate": (sp.get("growth_rate") or {}).get("name"),
                "evolution_chain_id": chain_id}
        name = sp["name"]
        if name in species_info:
            if species_info[name] != info:
                diffs.append(f"species_info {name}: stored "
                             f"{species_info[name]} != fetched {info} (kept stored)")
        else:
            species_info[name] = info
            fetched_species += 1

    # 2. Every chain containing a Gen 1 species, verbatim.
    member_names: set[str] = set()
    for chain_id in sorted(gen1_chain_ids):
        raw = client.fetch("evolution-chain", chain_id)
        member_names.update(_chain_member_names(raw["chain"]))
        key = str(chain_id)
        if key in chains:
            if chains[key] != raw:
                diffs.append(f"chain {key}: refetched payload differs "
                             "from stored (kept stored)")
        else:
            chains[key] = raw
            fetched_chains += 1

    # 3. species_info for later-generation chain members too, so
    #    is_baby / gender / growth resolve for the whole chain.
    for name in sorted(member_names):
        if name in species_info:
            continue
        sp = client.fetch("pokemon-species", name)
        url = (sp.get("evolution_chain") or {}).get("url", "")
        species_info[name] = {
            "id": sp.get("id"), "is_baby": bool(sp.get("is_baby")),
            "gender_rate": sp.get("gender_rate"),
            "growth_rate": (sp.get("growth_rate") or {}).get("name"),
            "evolution_chain_id": int(url.rstrip("/").split("/")[-1])}
        fetched_species += 1

    gen1_covered = sorted(d for d in GEN1_DEX
                          if any(i.get("id") == d for i in species_info.values()))
    later_gen = sorted(n for n, i in species_info.items()
                       if (i.get("id") or 0) > 151)
    print(f"chains: {len(chains)} total ({fetched_chains} new), "
          f"species_info: {len(species_info)} ({fetched_species} new)")
    print(f"Gen 1 dex covered: {len(gen1_covered)}/151"
          + (f" missing: {sorted(set(GEN1_DEX) - set(gen1_covered))}"
             if len(gen1_covered) < 151 else ""))
    print(f"later-generation chain members (dex>151): {len(later_gen)} "
          f"{later_gen}")
    for d in diffs:
        print("DIFF:", d)
    if len(gen1_covered) != 151:
        print("ERROR: incomplete Gen 1 coverage; not writing.")
        return 1
    if args.check:
        print("--check: seed file not written.")
        return 0

    out = {
        "note": NOTE,
        "classification": "canonical_fictional_data",
        "source": "PokéAPI evolution-chain + pokemon-species",
        "chains": {k: chains[k] for k in sorted(chains, key=int)},
        "species_info": dict(sorted(
            species_info.items(),
            key=lambda kv: (kv[1].get("id") is None, kv[1].get("id") or 0))),
    }
    SEED_FILE.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {SEED_FILE} ({SEED_FILE.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
