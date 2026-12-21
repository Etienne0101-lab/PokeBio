#!/usr/bin/env python3
"""Build normalized MoveForge data for the original 151.

Learnsets come from the existing PokéAPI cache (backend/data/pokeapi_cache.db,
populated by app.services.pokeapi_client); move details + version-group ->
generation mapping are fetched from PokéAPI (https://pokeapi.co, software
BSD-3-Clause; Pokémon IP remains Nintendo/Creatures/GAME FREAK — factual
game data only, no assets). Output: backend/data/moveforge.json (compact,
indexed). Re-run to incrementally refresh; records are keyed by id so
re-runs never duplicate.
"""
import json, sqlite3, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "moveforge.json"
CACHE = ROOT / "data" / "pokeapi_cache.db"
API = "https://pokeapi.co/api/v2"

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "PokeBio-MoveForge/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def main():
    db = sqlite3.connect(CACHE)
    species, move_ids = {}, set()
    for dex in range(1, 152):
        row = db.execute("SELECT payload FROM pokeapi_cache WHERE key=?",
                         (f"pokemon/{dex}",)).fetchone()
        if not row:
            row = db.execute("SELECT payload FROM pokeapi_cache WHERE key LIKE 'pokemon/%' "
                             "AND json_extract(payload,'$.id')=?", (dex,)).fetchone()
        if not row:
            print(f"MISSING pokemon/{dex}", file=sys.stderr); continue
        p = json.loads(row[0])
        learn = {}
        for m in p.get("moves", []):
            mid = int(m["move"]["url"].rstrip("/").split("/")[-1])
            move_ids.add(mid)
            learn[str(mid)] = [
                [d["version_group"]["name"], d["move_learn_method"]["name"],
                 d["level_learned_at"]]
                for d in m["version_group_details"]]
        species[p["name"]] = {
            "dex": dex,
            "types": [t["type"]["name"] for t in p["types"]],
            "abilities": [a["ability"]["name"] for a in p["abilities"]
                          if not a["is_hidden"]],
            "hidden_abilities": [a["ability"]["name"] for a in p["abilities"]
                                 if a["is_hidden"]],
            "learnset": learn,
        }
    print(f"species {len(species)} distinct moves {len(move_ids)}")

    # version-group -> generation
    vg_list = get(f"{API}/version-group?limit=100")["results"]
    def vg_gen(v):
        d = get(v["url"])
        return v["name"], int(d["generation"]["url"].rstrip("/").split("/")[-1])
    with ThreadPoolExecutor(16) as ex:
        vg_gen_map = dict(ex.map(vg_gen, vg_list))

    def move_detail(mid):
        d = get(f"{API}/move/{mid}")
        meta = d.get("meta") or {}
        return str(mid), {
            "name": d["name"], "type": d["type"]["name"],
            "category": d["damage_class"]["name"],
            "power": d["power"], "accuracy": d["accuracy"], "pp": d["pp"],
            "priority": d["priority"], "target": d["target"]["name"],
            "generation": int(d["generation"]["url"].rstrip("/").split("/")[-1]),
            "ailment": (meta.get("ailment") or {}).get("name"),
            "ailment_chance": meta.get("ailment_chance"),
            "healing": meta.get("healing"), "drain": meta.get("drain"),
            "crit_rate": meta.get("crit_rate"), "flinch_chance": meta.get("flinch_chance"),
            "stat_chance": meta.get("stat_chance"),
            "stat_changes": [{"stat": s["stat"]["name"], "change": s["change"]}
                             for s in d.get("stat_changes", [])],
            "effect_chance": d.get("effect_chance"),
        }
    with ThreadPoolExecutor(16) as ex:
        moves = dict(ex.map(move_detail, sorted(move_ids)))
    print(f"move details {len(moves)}")

    # compact indexing for learnset detail tuples
    vgs = sorted({d[0] for s in species.values()
                  for v in s["learnset"].values() for d in v})
    methods = sorted({d[1] for s in species.values()
                      for v in s["learnset"].values() for d in v})
    vg_i = {v: i for i, v in enumerate(vgs)}
    m_i = {m: i for i, m in enumerate(methods)}
    for s in species.values():
        s["learnset"] = {mid: [[vg_i[a], m_i[b], c] for a, b, c in v]
                         for mid, v in s["learnset"].items()}

    data = {
        "provenance": {
            "source": "PokéAPI https://pokeapi.co/api/v2 (pokemon learnsets via "
                      "existing local cache; move + version-group details fetched)",
            "license": "PokéAPI software BSD-3-Clause; Pokémon names/data are "
                       "Nintendo/Creatures/GAME FREAK IP — factual reference data "
                       "only, no assets redistributed",
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "species_count": len(species), "move_count": len(moves),
        },
        "version_groups": vgs,
        "version_group_generation": [vg_gen_map.get(v) for v in vgs],
        "learn_methods": methods,
        "moves": moves,
        "species": species,
    }
    OUT.write_text(json.dumps(data, separators=(",", ":")))
    print(f"wrote {OUT} {OUT.stat().st_size/1e6:.2f} MB")

if __name__ == "__main__":
    main()
