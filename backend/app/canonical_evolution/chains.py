"""Evolution-chain graph (M3 Part B, chains.py).

Chains are built from the PokéAPI evolution-chain endpoint via
the existing cached client (24 h SQLite cache, seed fallback).
The seed file carries every chain containing a Gen 1 species
(dex 1-151; 78 chains, 188 species incl. later-generation chain
members such as Espeon / Steelix / Crobat, flagged by dex
number at parse time), fetched live 2026-12-11 and stored
verbatim with provenance — so all 151 resolve offline. Refresh
with backend/scripts/sync_canonical_evolution.py (merge-only,
idempotent). Any other species resolves live (cached) on
demand; a species whose chain cannot be fetched is reported as
unknown, never invented.

Chains are classified canonical_fictional_data, distinct from
biological interpretation. A canonical evolution never creates
a Darwinian species and an emergent variant never enters a
canonical chain.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .triggers import parse_detail

DATA_DIR = Path(__file__).resolve().parent / "data"
SEED_FILE = DATA_DIR / "canonical_evolution_chains.json"

# In-memory cache of parsed chains: {chain_id: parsed chain}.
_CHAINS: dict[str, dict[str, Any]] = {}
# {species: chain_id} for every species seen (seed + live).
_SPECIES_TO_CHAIN: dict[str, str] = {}
# {species: species_info} from the seed file / live species calls.
_SPECIES_INFO: dict[str, dict[str, Any]] = {}
_SEED_LOADED = False


def _load_seed() -> None:
    global _SEED_LOADED
    if _SEED_LOADED:
        return
    _SEED_LOADED = True
    if not SEED_FILE.exists():
        return
    raw = json.loads(SEED_FILE.read_text())
    # Species info FIRST: chain parsing reads is_baby from it.
    for species, info in raw.get("species_info", {}).items():
        _SPECIES_INFO[species] = dict(info)
        cid = info.get("evolution_chain_id")
        if cid is not None:
            _SPECIES_TO_CHAIN[species] = str(cid)
    for chain_id, chain_raw in raw.get("chains", {}).items():
        _CHAINS[str(chain_id)] = _parse_chain(chain_id, chain_raw)


def _dex_from_url(url: str | None) -> int | None:
    if not url:
        return None
    tail = url.rstrip("/").split("/")[-1]
    return int(tail) if tail.isdigit() else None


def _parse_node(node: dict[str, Any], stage: int) -> dict[str, Any]:
    species = (node.get("species") or {}).get("name", "")
    info = _SPECIES_INFO.get(species, {})
    dex = info.get("id") or _dex_from_url((node.get("species") or {}).get("url"))
    out: dict[str, Any] = {
        "species": species,
        "national_dex_number": dex,
        # Chains seeded for Gen 1 coverage include later-generation
        # members (dex > 151); flag them, never invent benchmarks.
        "generation_1": bool(dex is not None and dex <= 151),
        "stage_index": stage,
        "is_baby": bool(info.get("is_baby", node.get("is_baby", False))),
        "classification": "canonical_fictional_data",
        "evolves_to": []}
    for child in node.get("evolves_to", []) or []:
        child_species = (child.get("species") or {}).get("name", "")
        details = [parse_detail(d) for d in child.get("evolution_details", []) or []]
        out["evolves_to"].append({
            "to_species": child_species,
            "details": details,
            "node": _parse_node(child, stage + 1)})
    return out


def _parse_chain(chain_id: str | int, raw: dict[str, Any]) -> dict[str, Any]:
    root = _parse_node(raw.get("chain", {}), 0)
    # Index every species in the chain.
    def _index(node: dict[str, Any]) -> None:
        _SPECIES_TO_CHAIN[node["species"]] = str(chain_id)
        for edge in node["evolves_to"]:
            _index(edge["node"])
    _index(root)
    return {"chain_id": str(chain_id),
            "baby_trigger_item": (raw.get("baby_trigger_item") or {}).get("name"),
            "root": root,
            "classification": "canonical_fictional_data",
            "source": "PokéAPI evolution-chain"}


def _flatten(node: dict[str, Any]) -> list[dict[str, Any]]:
    out = [node]
    for edge in node["evolves_to"]:
        out.extend(_flatten(edge["node"]))
    return out


def get_chain(species: str) -> dict[str, Any] | None:
    """Parsed chain containing `species` (seed first, then live
    fetch through the cached client). None when unknown."""
    _load_seed()
    species = species.lower()
    cid = _SPECIES_TO_CHAIN.get(species)
    if cid is not None and cid in _CHAINS:
        return _CHAINS[cid]
    return fetch_chain_live(species)


def fetch_chain_live(species: str) -> dict[str, Any] | None:
    """Fetch one species' chain live from PokéAPI (cached client)
    and store it. Returns None when the species or its chain
    cannot be fetched — never invented."""
    from ..services.pokeapi_client import PokeApiClient
    _load_seed()
    species = species.lower()
    try:
        client = PokeApiClient()
        sp = client.fetch("pokemon-species", species)
    except Exception:
        return None
    url = (sp.get("evolution_chain") or {}).get("url", "")
    chain_id = url.rstrip("/").split("/")[-1] if url else None
    if not chain_id:
        return None
    if chain_id in _CHAINS:
        return _CHAINS[chain_id]
    try:
        raw = client.fetch("evolution-chain", chain_id)
    except Exception:
        return None
    _SPECIES_INFO[species] = {
        "id": sp.get("id"), "is_baby": bool(sp.get("is_baby")),
        "gender_rate": sp.get("gender_rate"),
        "growth_rate": (sp.get("growth_rate") or {}).get("name"),
        "evolution_chain_id": int(chain_id)}
    _CHAINS[chain_id] = _parse_chain(chain_id, raw)
    return _CHAINS[chain_id]


def chain_species(chain: dict[str, Any]) -> list[str]:
    return [n["species"] for n in _flatten(chain["root"])]


def species_info(species: str) -> dict[str, Any] | None:
    _load_seed()
    return _SPECIES_INFO.get(species.lower())


def list_chains() -> list[dict[str, Any]]:
    """All chains currently loaded (seed + live-fetched)."""
    _load_seed()
    return [{"chain_id": c["chain_id"],
             "species": chain_species(c),
             "gen1_species": [n["species"] for n in _flatten(c["root"])
                              if n.get("generation_1")],
             "root": c["root"]["species"]}
            for c in _CHAINS.values()]


def coverage() -> dict[str, Any]:
    """Coverage of the chain store: seeded species/chains, live
    species known to the store, and the total species count in
    the PokéAPI index (fetched live, cached)."""
    _load_seed()
    total = None
    try:
        from ..services.pokeapi_client import PokeApiClient
        total = PokeApiClient().list_pokemon(limit=1).get("count")
    except Exception:
        total = None
    gen1_dex = {i["id"] for i in _SPECIES_INFO.values()
                if isinstance(i.get("id"), int) and i["id"] <= 151}
    return {"seeded_species": len(_SPECIES_INFO),
            "seeded_chains": len(_CHAINS),
            "species_known": len(_SPECIES_TO_CHAIN),
            "gen1_species_seeded": len(gen1_dex),
            "gen1_species_total": 151,
            "later_generation_chain_members": sum(
                1 for i in _SPECIES_INFO.values()
                if isinstance(i.get("id"), int) and i["id"] > 151),
            "total_species_in_pokeapi_index": total,
            "note": ("Seeded chains cover every Gen 1 species "
                     "(dex 1-151) plus later-generation chain "
                     "members, flagged by dex number. Any other "
                     "species resolves live through the cached client; "
                     "unfetchable chains are reported unknown, never "
                     "invented."),
            "classification": "canonical_fictional_data"}


def sync_chains(limit: int = 10, offset: int = 0) -> dict[str, Any]:
    """Incrementally fetch chains for ALL species in the PokéAPI
    index, `limit` species at a time from `offset`. Each call is
    bounded; repeat with offset += limit until fetched ==
    total. Progress is reported, never hidden."""
    from ..services.pokeapi_client import PokeApiClient
    _load_seed()
    client = PokeApiClient()
    index = client.list_pokemon(limit=limit, offset=offset)
    results = index.get("results", [])
    fetched = failed = already = 0
    for entry in results:
        name = entry["name"]
        if name in _SPECIES_TO_CHAIN:
            already += 1
            continue
        chain = fetch_chain_live(name)
        if chain is None:
            failed += 1
        else:
            fetched += 1
    return {"offset": offset, "limit": limit,
            "total_in_index": index.get("count"),
            "fetched_this_call": fetched,
            "already_known": already, "failed": failed,
            "species_known": len(_SPECIES_TO_CHAIN),
            "next_offset": offset + len(results)}
