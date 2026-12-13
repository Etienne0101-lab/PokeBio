#!/usr/bin/env python3
"""Build a navmesh artifact from a generated habitat GLB.

Usage:
    python scripts/build_navmesh.py <scene-web.glb> --biome grassland \
        [--world-id hw-...] [--grid 256] [--size-m 240] \
        [--out data/navigation/grassland.json]

Reusable per compartment: when a new biome GLB is generated/decimated,
run this against it and the API serves it immediately (artifact ships
in backend/data/navigation/, included in the Modal image).
Meshopt GLBs need node + @gltf-transform; set
POKEBIO_GLTF_NODE_MODULES to a node_modules containing it.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.navigation.build import build_navmesh, decode_glb  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("glb", help="path to scene GLB (decimated web GLB)")
    parser.add_argument("--biome", required=True)
    parser.add_argument("--world-id", default=None)
    parser.add_argument("--grid", type=int, default=256)
    parser.add_argument("--size-m", type=float, default=240.0,
                        help="terrain size the frontend scales to")
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    layers = decode_glb(args.glb)
    artifact = build_navmesh(
        layers, biome=args.biome, world_id=args.world_id,
        target_size_m=args.size_m, grid_n=args.grid,
        source_name=Path(args.glb).name)
    out = Path(args.out) if args.out else (
        Path(__file__).resolve().parent.parent / "data" / "navigation"
        / f"{args.biome}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(artifact))
    stats = artifact["stats"]
    print(f"navmesh {args.biome}: {stats['walkable_cells']} walkable "
          f"cells ({stats['walkable_pct']}%), {stats['components']} "
          f"components (largest {stats['largest_component_cells']}), "
          f"water {stats['water_cells']}, obstacle "
          f"{stats['obstacle_cells']}, "
          f"{len(artifact['interaction_points'])} interaction points")
    print(f"wrote {out} ({out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
