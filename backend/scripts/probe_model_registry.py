#!/usr/bin/env python3
"""UORIE M1 — probe Pokemon-3D-api GLB assets and build the model registry.

Licence policy: models are Nintendo / Creatures / GAME FREAK IP; the
source repo's MIT licence covers software only. This script NEVER
downloads or stores model binaries. It issues HTTP range requests for
the GLB header + JSON chunk only (metadata: meshes, skins, animation
clip names, extensions, accessor bounds) and records URLs for runtime
loading. See docs/UORIE.md.

Outputs (deterministic, sorted, no timestamps):
  backend/data/model_probe.json     raw probe metadata per dex
  backend/data/model_registry.json  species model manifest (151 entries)

Usage:
  python3 backend/scripts/probe_model_registry.py [--refresh] [--build-only]
Default reuses the cached probe file when present; --refresh re-probes.
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app.services.model_registry import (  # noqa: E402
    LICENCE_CLASS, MODEL_SOURCE, MODEL_URL_FALLBACK, MODEL_URL_PRIMARY,
    classify_locomotion, clip_semantic, collider_profile,
    interaction_capabilities, sensory_profile,
)

DATA = BACKEND / "data"
PROBE_FILE = DATA / "model_probe.json"
REGISTRY_FILE = DATA / "model_registry.json"
BENCHMARKS_FILE = DATA / "seed_benchmarks.json"
USER_AGENT = "PokeBio-model-registry-probe/1.0 (metadata range requests only)"
GLB_MAGIC = 0x46546C67
JSON_CHUNK = 0x4E4F534A


def _range_get(url: str, start: int, end: int) -> tuple[int, dict, bytes]:
    req = urllib.request.Request(
        url, headers={"Range": f"bytes={start}-{end}",
                      "User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.status, dict(resp.headers), resp.read()


def probe_dex(dex: int) -> dict:
    """Range-probe one GLB: header + JSON chunk only, never the binary."""
    url = MODEL_URL_FALLBACK.format(dex=dex)
    result: dict = {"species_id": dex, "exists": False}
    try:
        status, headers, head = _range_get(url, 0, 8191)
    except urllib.error.HTTPError as exc:
        result["http_status"] = exc.code
        return result
    except Exception as exc:  # network error: record, don't crash the run
        result["error"] = f"{type(exc).__name__}: {exc}"
        return result
    if status not in (200, 206) or len(head) < 20:
        result["http_status"] = status
        return result
    magic, _version, total = struct.unpack_from("<III", head, 0)
    if magic != GLB_MAGIC:
        result["error"] = "not a GLB (bad magic)"
        return result
    chunk_len, chunk_type = struct.unpack_from("<II", head, 12)
    if chunk_type != JSON_CHUNK:
        result["error"] = "first chunk is not JSON"
        return result
    if 20 + chunk_len > len(head):
        _s, _h, head = _range_get(url, 0, 20 + chunk_len - 1)
    gltf = json.loads(head[20:20 + chunk_len])

    skins = gltf.get("skins", [])
    clips = [a.get("name", "") for a in gltf.get("animations", [])]
    mins = [float("inf")] * 3
    maxs = [float("-inf")] * 3
    found_bounds = False
    for mesh in gltf.get("meshes", []):
        for prim in mesh.get("primitives", []):
            pos = prim.get("attributes", {}).get("POSITION")
            if pos is None:
                continue
            acc = gltf.get("accessors", [])[pos]
            if "min" in acc and "max" in acc:
                found_bounds = True
                for i in range(3):
                    mins[i] = min(mins[i], acc["min"][i])
                    maxs[i] = max(maxs[i], acc["max"][i])
    result.update({
        "exists": True,
        "size_bytes": total,
        "meshes": len(gltf.get("meshes", [])),
        "skins": len(skins),
        "skeleton_joints": max((len(s.get("joints", [])) for s in skins),
                               default=0),
        "animation_clips": clips,
        "extensions": gltf.get("extensionsUsed", []),
        "bbox_min": [round(v, 4) for v in mins] if found_bounds else None,
        "bbox_max": [round(v, 4) for v in maxs] if found_bounds else None,
        "bbox_dims": ([round(maxs[i] - mins[i], 4) for i in range(3)]
                      if found_bounds else None),
    })
    return result


def probe_all(dexes: range = range(1, 152)) -> list[dict]:
    # Small concurrency, metadata-only range requests.
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(probe_dex, dexes))
    return sorted(results, key=lambda r: r["species_id"])


def build_registry(probe: list[dict]) -> dict:
    benchmarks = {b["national_dex_number"]: b for b in
                  json.loads(BENCHMARKS_FILE.read_text())["benchmarks"]}
    probe_by_dex = {p["species_id"]: p for p in probe}
    species = []
    for dex in range(1, 152):
        bench = benchmarks[dex]
        canonical = bench["canonical_data"]
        types = canonical.get("types", [])
        height_m = canonical.get("height_m")
        p = probe_by_dex.get(dex, {"exists": False})
        locomotion = classify_locomotion(
            dex, types, canonical.get("habitat"), bench.get("ecology"))
        clips = p.get("animation_clips", []) if p.get("exists") else []
        if not p.get("exists"):
            status = "missing"
        elif clips:
            status = "clips"
        elif p.get("skeleton_joints", 0) > 0:
            status = "rigged_no_clips"
        else:
            status = "static"
        species.append({
            "species_id": dex,
            "name": bench["pokemon"],
            "types": types,
            "model_url": MODEL_URL_PRIMARY.format(dex=dex),
            "model_url_fallback": MODEL_URL_FALLBACK.format(dex=dex),
            "format": "glb",
            "source": MODEL_SOURCE,
            "licence_class": LICENCE_CLASS,
            "provenance": ("URL-only runtime load; model IP Nintendo/"
                           "Creatures/GAME FREAK; source repo MIT covers "
                           "software only. See docs/UORIE.md."),
            "animation_status": status,
            "animation_clips": [
                {"name": name, "semantic": clip_semantic(name)}
                for name in clips],
            "skeleton_joints": p.get("skeleton_joints", 0),
            "meshes": p.get("meshes", 0),
            "size_bytes": p.get("size_bytes"),
            "extensions": p.get("extensions", []),
            "bbox_dims_model_units": p.get("bbox_dims"),
            "locomotion": locomotion,
            "scale_m": height_m,
            "scale_provenance": "canonical_height_m",
            "collider": collider_profile(locomotion["family"], height_m),
            "sensory": sensory_profile(
                locomotion["family"], height_m, types,
                bench.get("social_model", {}).get("communication_channels")),
            "interaction_capabilities": interaction_capabilities(
                dex, locomotion["family"], locomotion["secondary_family"],
                types),
        })
    return {
        "schema": "pokebio.model_registry/v1",
        "generation": 1,
        "count": len(species),
        "licence_class": LICENCE_CLASS,
        "source": MODEL_SOURCE,
        "species": species,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true",
                        help="re-probe instead of using the cached probe file")
    parser.add_argument("--build-only", action="store_true",
                        help="build registry from cached probe file only")
    args = parser.parse_args()

    if args.build_only or (PROBE_FILE.exists() and not args.refresh):
        if not PROBE_FILE.exists():
            print("no cached probe file; run without --build-only first",
                  file=sys.stderr)
            return 1
        probe = json.loads(PROBE_FILE.read_text())["probe"]
        print(f"using cached probe ({len(probe)} entries)")
    else:
        probe = probe_all()
        PROBE_FILE.write_text(json.dumps(
            {"schema": "pokebio.model_probe/v1", "probe": probe},
            indent=1, sort_keys=True) + "\n")
        print(f"probed {len(probe)} models -> {PROBE_FILE.name}")

    registry = build_registry(probe)
    REGISTRY_FILE.write_text(json.dumps(registry, indent=1, sort_keys=True) + "\n")
    from app.services.model_registry import registry_coverage
    coverage = registry_coverage(registry)
    print(json.dumps(coverage, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
