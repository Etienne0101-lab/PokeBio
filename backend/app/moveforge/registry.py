"""MoveForge registry — canonical move pools for the original 151.

Data: backend/data/moveforge.json, built by
backend/scripts/build_moveforge_data.py from PokéAPI (learnsets via the
existing local PokéAPI cache; move/version-group details fetched).
Generation-specific learnsets are preserved; filters never collapse
generations into one ambiguous pool unless explicitly requested.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent.parent / "data" / "moveforge.json"


@lru_cache(maxsize=1)
def _data() -> dict:
    return json.loads(DATA.read_text())


def provenance() -> dict:
    return _data()["provenance"]


def species_names() -> list[str]:
    return sorted(_data()["species"], key=lambda s: _data()["species"][s]["dex"])


def species_info(species: str) -> dict | None:
    s = _data()["species"].get(species.lower())
    if not s:
        return None
    return {"species": species.lower(), "dex": s["dex"], "types": s["types"],
            "abilities": s["abilities"],
            "hidden_abilities": s["hidden_abilities"],
            "move_count": len(s["learnset"])}


def move_by_id(mid: int | str) -> dict | None:
    m = _data()["moves"].get(str(mid))
    return {"id": int(mid), **m} if m else None


def move_by_name(name: str) -> dict | None:
    name = name.lower().replace(" ", "-")
    for mid, m in _data()["moves"].items():
        if m["name"] == name:
            return {"id": int(mid), **m}
    return None


def all_moves() -> list[dict]:
    return [{"id": int(i), **m} for i, m in sorted(
        _data()["moves"].items(), key=lambda kv: int(kv[0]))]


def learnset(species: str, generation: int | None = None,
             scope: str = "all", method: str | None = None,
             move_type: str | None = None, category: str | None = None,
             max_level: int | None = None) -> dict | None:
    """Queryable move pool with generation/method/type filters.

    scope: gen1 (learnable in Gen I), gen1-moves (Gen I-introduced moves
    learnable in any generation), later (learnable only after Gen I),
    all (expanded repertoire). `generation=N` restricts to learnable in
    that generation. Each entry preserves every version-group detail.
    """
    d = _data()
    s = d["species"].get(species.lower())
    if not s:
        return None
    vgs, vg_gen, methods = (d["version_groups"],
                            d["version_group_generation"],
                            d["learn_methods"])
    out = []
    for mid, details in s["learnset"].items():
        mv = d["moves"][mid]
        expanded = [{"version_group": vgs[a], "generation": vg_gen[a],
                     "method": methods[b], "level": c}
                    for a, b, c in details]
        gens = {e["generation"] for e in expanded}
        if generation is not None and generation not in gens:
            continue
        if scope == "gen1" and 1 not in gens:
            continue
        if scope == "gen1-moves" and mv["generation"] != 1:
            continue
        if scope == "later" and gens == {1}:
            continue
        if method and not any(e["method"] == method for e in expanded):
            continue
        if move_type and mv["type"] != move_type:
            continue
        if category and mv["category"] != category:
            continue
        if max_level is not None and not any(
                e["method"] == "level-up" and e["level"] <= max_level
                for e in expanded):
            continue
        out.append({"id": int(mid), **mv, "learn_details": expanded,
                    "generations_learnable": sorted(g for g in gens if g),
                    "stab": mv["type"] in s["types"]})
    out.sort(key=lambda m: (m["generation"], m["name"]))
    return {"species": species.lower(), "dex": s["dex"], "types": s["types"],
            "scope": scope, "generation": generation, "count": len(out),
            "moves": out}


def can_learn(species: str, move_name: str,
              generation: int | None = None) -> bool:
    pool = learnset(species, generation=generation)
    if not pool:
        return False
    name = move_name.lower().replace(" ", "-")
    return any(m["name"] == name for m in pool["moves"])


def coverage() -> dict:
    d = _data()
    per = {name: len(s["learnset"]) for name, s in d["species"].items()}
    gen1 = {name: learnset(name, scope="gen1")["count"] for name in per}
    return {
        "species_with_pools": sum(1 for v in per.values() if v > 0),
        "species_total": len(per),
        "distinct_moves": len(d["moves"]),
        "gen1_moves": sum(1 for m in d["moves"].values()
                          if m["generation"] == 1),
        "min_pool": min(per.values()), "max_pool": max(per.values()),
        "species_without_gen1_pool": [n for n, v in gen1.items() if v == 0],
        "provenance": d["provenance"],
    }
