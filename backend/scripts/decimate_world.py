#!/usr/bin/env python3
"""Miniaturize a generated world GLB for phone streaming (CPU only).

Proven pipeline (hw-24dbc464315e, 2026-12-12): gltf-transform
weld -> simplify (meshoptimizer) -> meshopt compression took
scene.glb 325,588,728 B / 16.37M tris to scene-web.glb
7,373,272 B / 1.96M tris at ratio 0.12, error 0.0015.

Usage:
  decimate_world.py INPUT.glb [--profile phone|balanced|lite]
                    [--output scene-web.glb] [--stats stats.json]
                    [--inspect-only]
  decimate_world.py https://.../scene.glb --profile phone

INPUT may be a local path or http(s) URL (downloaded to a temp file;
generated worlds are Stephen's assets — never commit binaries to repo).
Requires gltf-transform CLI: found via $GLTF_TRANSFORM, PATH, or
~/workspace/scratch/world-decimate/node_modules/.bin/gltf-transform.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

PROFILES = {
    # name: (simplify ratio, error bound, target bytes, note)
    "lite":     (0.06, 0.0025, 4_500_000,  "~3.8MB measured on hw-24dbc464315e"),
    "phone":    (0.12, 0.0015, 8_000_000,  "7.0MiB measured; default"),
    "balanced": (0.20, 0.0010, 13_000_000, "~12MB projected; higher fidelity"),
}


def find_gltf_transform() -> str | None:
    env = os.environ.get("GLTF_TRANSFORM")
    if env and Path(env).exists():
        return env
    on_path = shutil.which("gltf-transform")
    if on_path:
        return on_path
    scratch = (Path.home() / "workspace/scratch/world-decimate"
               / "node_modules/.bin/gltf-transform")
    return str(scratch) if scratch.exists() else None


def inspect_glb(path: Path) -> dict:
    """Header + JSON-chunk stats without loading geometry."""
    data = path.read_bytes()[: 64 * 1024 * 1024]
    if data[:4] != b"glTF":
        raise ValueError(f"{path} is not a GLB (bad magic)")
    _magic, _ver, total = struct.unpack("<III", data[:12])
    clen, _ctype = struct.unpack("<II", data[12:20])
    gltf = json.loads(data[20:20 + clen])
    tris = verts = 0
    for mesh in gltf.get("meshes", []):
        for prim in mesh.get("primitives", []):
            pos = gltf["accessors"][prim["attributes"]["POSITION"]]
            verts += pos["count"]
            if "indices" in prim:
                tris += gltf["accessors"][prim["indices"]]["count"] // 3
            else:
                tris += pos["count"] // 3
    return {
        "bytes": path.stat().st_size,
        "declared_bytes": total,
        "meshes": len(gltf.get("meshes", [])),
        "vertices": verts,
        "triangles": tris,
        "extensions_used": gltf.get("extensionsUsed", []),
        "extensions_required": gltf.get("extensionsRequired", []),
    }


def run(cmd: list[str]) -> None:
    print("+", " ".join(cmd), file=sys.stderr)
    # CLI chatter goes to stderr so stdout stays pure stats JSON.
    subprocess.run(cmd, check=True, stdout=sys.stderr)


def decimate(src: Path, out: Path, profile: str) -> dict:
    ratio, error, _target, _note = PROFILES[profile]
    cli = find_gltf_transform()
    if cli is None:
        raise RuntimeError(
            "gltf-transform CLI not found; npm i @gltf-transform/cli "
            "or set GLTF_TRANSFORM")
    before = inspect_glb(src)
    with tempfile.TemporaryDirectory() as td:
        welded = Path(td) / "welded.glb"
        simplified = Path(td) / "simplified.glb"
        run([cli, "weld", str(src), str(welded)])
        run([cli, "simplify", str(welded), str(simplified),
             "--ratio", str(ratio), "--error", str(error)])
        run([cli, "meshopt", str(simplified), str(out)])
    # Validation: parses, meshopt extension present, size sane.
    after = inspect_glb(out)
    if "EXT_meshopt_compression" not in after["extensions_used"]:
        raise RuntimeError("output missing EXT_meshopt_compression")
    if after["bytes"] >= before["bytes"]:
        raise RuntimeError("decimation did not shrink the asset")
    return {
        "profile": profile, "ratio": ratio, "error": error,
        "before": before, "after": after,
        "size_reduction_x": round(before["bytes"] / after["bytes"], 1),
        "frontend_requirement": "loader must register MeshoptDecoder "
                                "(EXT_meshopt_compression is required)",
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", help="GLB path or http(s) URL")
    ap.add_argument("--profile", choices=sorted(PROFILES), default="phone")
    ap.add_argument("--output", default="scene-web.glb")
    ap.add_argument("--stats", help="write stats JSON to this path")
    ap.add_argument("--inspect-only", action="store_true",
                    help="report input stats + profile plan, no processing")
    args = ap.parse_args()

    src = Path(args.input)
    tmp = None
    if args.input.startswith(("http://", "https://")):
        tmp = tempfile.NamedTemporaryFile(suffix=".glb", delete=False)
        print(f"downloading {args.input}", file=sys.stderr)
        with urllib.request.urlopen(args.input) as r:
            shutil.copyfileobj(r, tmp)
        tmp.close()
        src = Path(tmp.name)
    try:
        if args.inspect_only:
            ratio, error, target, note = PROFILES[args.profile]
            result = {"input": inspect_glb(src),
                      "profile": args.profile, "ratio": ratio,
                      "error": error, "target_bytes": target, "note": note}
        else:
            result = decimate(src, Path(args.output), args.profile)
            result["output"] = args.output
    finally:
        if tmp:
            Path(tmp.name).unlink(missing_ok=True)
    text = json.dumps(result, indent=2)
    print(text)
    if args.stats:
        Path(args.stats).write_text(text + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
