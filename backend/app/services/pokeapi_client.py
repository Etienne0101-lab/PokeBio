"""PokéAPI client — live fetch with local SQLite/JSON cache.

Canonical data only. Nothing fetched here is a biological claim.
Source: https://pokeapi.co/api/v2/  (PokéAPI software BSD-3-Clause;
Pokémon IP / artwork rights remain with their owners — sprites are
referenced by URL only, never redistributed.)
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Any, Optional

import httpx

POKEAPI_BASE_URL = os.environ.get("POKEAPI_BASE_URL", "https://pokeapi.co/api/v2/")
# Official artwork host (PokeAPI sprites repo). Artwork is referenced by
# URL only and never downloaded, bundled or redistributed by POKÉBIO —
# the 3D renderer loads these PNGs at runtime; see
# frontend/src/visualization/pokemonArtwork.ts.
SPRITES_BASE_URL = "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon"


def official_artwork_url(dex: int) -> str:
    return f"{SPRITES_BASE_URL}/other/official-artwork/{dex}.png"


def artwork_urls(dex: int) -> list[str]:
    return [
        official_artwork_url(dex),
        f"{SPRITES_BASE_URL}/other/home/{dex}.png",
        f"{SPRITES_BASE_URL}/{dex}.png",
    ]


CACHE_DB = Path(os.environ.get("POKEBIO_CACHE_DB", str(Path(__file__).resolve().parent.parent.parent / "data" / "pokeapi_cache.db")))
CACHE_TTL_S = int(os.environ.get("POKEAPI_CACHE_TTL_S", "86400"))  # 24 h

_FALLBACK = Path(__file__).resolve().parent.parent.parent / "data" / "seed_benchmarks.json"


def _connect() -> sqlite3.Connection:
    CACHE_DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(CACHE_DB)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS pokeapi_cache "
        "(key TEXT PRIMARY KEY, payload TEXT, fetched_at REAL)"
    )
    return conn


class PokeApiClient:
    def __init__(self, base_url: str = POKEAPI_BASE_URL, timeout: float = 15.0):
        self.base_url = base_url.rstrip("/") + "/"
        self.timeout = timeout

    # -- cache ---------------------------------------------------------
    def _cache_get(self, key: str) -> Optional[dict[str, Any]]:
        try:
            with _connect() as conn:
                row = conn.execute(
                    "SELECT payload, fetched_at FROM pokeapi_cache WHERE key=?", (key,)
                ).fetchone()
            if row and (time.time() - row[1]) < CACHE_TTL_S:
                return json.loads(row[0])
        except Exception:
            pass
        return None

    def _cache_put(self, key: str, payload: dict[str, Any]) -> None:
        try:
            with _connect() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO pokeapi_cache VALUES (?,?,?)",
                    (key, json.dumps(payload), time.time()),
                )
                conn.commit()
        except Exception:
            pass

    # -- live fetch ----------------------------------------------------
    def _http_client(self) -> httpx.Client:
        # Pass the proxy explicitly with trust_env=False: httpx's env
        # parsing chokes on bracketed IPv6 entries in this sandbox's
        # NO_PROXY list, while direct egress is blocked.
        proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("HTTP_PROXY")
        # Prefer the system CA bundle (includes egress-proxy CA in sandboxed
        # environments); fall back to httpx/certifi defaults elsewhere.
        verify = os.environ.get("SSL_CERT_FILE")
        if not verify:
            for candidate in ("/etc/ssl/certs/ca-certificates.crt",
                              "/etc/pki/tls/certs/ca-bundle.crt"):
                if os.path.exists(candidate):
                    verify = candidate
                    break
        return httpx.Client(timeout=self.timeout, proxy=proxy, trust_env=False,
                            verify=verify if verify else True)

    def fetch(self, resource: str, name_or_id: str | int) -> dict[str, Any]:
        """Fetch one resource; cached, with seed-file fallback offline."""
        key = f"{resource}/{name_or_id}"
        cached = self._cache_get(key)
        if cached is not None:
            return cached
        try:
            with self._http_client() as client:
                resp = client.get(f"{self.base_url}{resource}/{name_or_id}")
                resp.raise_for_status()
                payload = resp.json()
            self._cache_put(key, payload)
            return payload
        except Exception:
            fallback = self._seed_fallback(resource, str(name_or_id))
            if fallback is not None:
                return fallback
            raise

    def _seed_fallback(self, resource: str, name: str) -> Optional[dict[str, Any]]:
        if resource not in ("pokemon", "pokemon-species"):
            return None
        try:
            seeds = json.loads(_FALLBACK.read_text())
        except Exception:
            return None
        for entry in seeds.get("benchmarks", []):
            if entry["pokemon"] == name or str(entry.get("national_dex_number")) == name:
                if resource == "pokemon":
                    c = entry["canonical_data"]
                    dex = entry["national_dex_number"]
                    return {
                        "name": entry["pokemon"],
                        "id": dex,
                        "height": int(round(c["height_m"] * 10)),
                        "weight": int(round(c["weight_kg"] * 10)),
                        "types": [{"type": {"name": t}} for t in c["types"]],
                        "abilities": [{"ability": {"name": a}, "is_hidden": False}
                                      for a in c["abilities"]],
                        "stats": [{"base_stat": v, "stat": {"name": k}}
                                  for k, v in c["base_stats"].items()],
                        "sprites": {
                            "front_default": c.get("sprite_url"),
                            "other": {
                                "official-artwork": {
                                    "front_default": official_artwork_url(dex)},
                                "home": {
                                    "front_default": artwork_urls(dex)[1]},
                            },
                        },
                        "_pokebio_seed_fallback": True,
                    }
                return {
                    "name": entry["pokemon"],
                    "id": entry["national_dex_number"],
                    "habitat": {"name": c.get("habitat")} if c.get("habitat") else None,
                    "growth_rate": {"name": c.get("growth_rate")},
                    "flavor_text_entries": [
                        {"flavor_text": c.get("flavor_text", ""),
                         "language": {"name": "en"}}
                    ],
                    "_pokebio_seed_fallback": True,
                }
        return None

    # -- normalisation -------------------------------------------------
    def get_species(self, name_or_id: str | int) -> dict[str, Any]:
        """Return a normalised canonical record (spec §5.4 shape)."""
        poke = self.fetch("pokemon", name_or_id)
        try:
            species = self.fetch("pokemon-species", name_or_id)
        except Exception:
            species = {}
        flavor = ""
        for entry in species.get("flavor_text_entries", []):
            if entry.get("language", {}).get("name") == "en":
                flavor = " ".join(entry.get("flavor_text", "").split())
                break
        from datetime import datetime, timezone

        sprites = poke.get("sprites") or {}
        other_sprites = sprites.get("other") or {}
        official = (other_sprites.get("official-artwork") or {}).get("front_default")
        home = (other_sprites.get("home") or {}).get("front_default")
        front = sprites.get("front_default")
        dex = poke.get("id")
        if not official and isinstance(dex, int):
            # Deterministic URL for the species' official artwork; the
            # renderer loads it by URL only, nothing is redistributed.
            official = official_artwork_url(dex)
        artwork = [u for u in (official, home, front) if u]

        canonical = {
            "types": [t["type"]["name"] for t in poke.get("types", [])],
            "height_m": poke.get("height", 0) / 10.0,
            "weight_kg": poke.get("weight", 0) / 10.0,
            "abilities": [a["ability"]["name"] for a in poke.get("abilities", [])
                          if not a.get("is_hidden")],
            "hidden_abilities": [a["ability"]["name"] for a in poke.get("abilities", [])
                                 if a.get("is_hidden")],
            "base_stats": {s["stat"]["name"]: s["base_stat"]
                           for s in poke.get("stats", [])},
            "moves": [m["move"]["name"] for m in poke.get("moves", [])][:40],
            "habitat": (species.get("habitat") or {}).get("name"),
            "growth_rate": (species.get("growth_rate") or {}).get("name"),
            "gender_rate": species.get("gender_rate"),
            "flavor_text": flavor,
            "sprite_url": front,
            "official_artwork_url": official,
            "artwork_urls": artwork,
        }
        return {
            "species": poke.get("name"),
            "national_dex_number": poke.get("id"),
            "canonical_data": canonical,
            "data_provenance": {
                "source": "PokeAPI",
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
                "classification": "canonical_fictional_data",
                "url": f"{self.base_url}pokemon/{poke.get('name')}",
            },
            "forms": [poke.get("name")],
            "evolution_chain": [],
        }

    def list_pokemon(self, limit: int = 151, offset: int = 0) -> dict[str, Any]:
        cached = self._cache_get(f"pokemon-list/{limit}/{offset}")
        if cached is not None:
            return cached
        with self._http_client() as client:
            resp = client.get(f"{self.base_url}pokemon",
                              params={"limit": limit, "offset": offset})
            resp.raise_for_status()
            payload = resp.json()
        self._cache_put(f"pokemon-list/{limit}/{offset}", payload)
        return payload

    def sync_incremental(self, names: list[str]) -> dict[str, Any]:
        """Incremental sync: refresh only the named species (spec §5.3)."""
        synced, failed = [], []
        for name in names:
            try:
                self.fetch("pokemon", name)
                self.fetch("pokemon-species", name)
                synced.append(name)
            except Exception as exc:  # noqa: BLE001 - record and continue
                failed.append({"name": name, "error": str(exc)})
        return {"synced": synced, "failed": failed, "count": len(synced)}
