"""Navmesh generation pipeline: generated habitat GLB -> grid navmesh.

Offline/build-time only (numpy); the runtime API serves the artifact
this produces.  Steps:

1. Decode the GLB (plain glTF binary in pure Python; meshopt-compressed
   GLBs via the node helper ``backend/scripts/decode_glb.mjs`` using
   @gltf-transform, the same tooling that produced scene-web.glb).
2. Apply node transforms, then the frontend ``normalizeScene``
   contract: larger horizontal extent scaled to the terrain size
   (default 240 m), XZ centred on origin, lowest scene point y=0.
   Navmesh coordinates therefore match the rendered scene 1:1.
3. Exclude sky/background shell layers (bounds spanning the whole
   scene on every axis + blue-dominant vertex colour, or named sky).
4. Rasterize triangle centroids into a grid (default 256x256,
   0.9375 m cells at 240 m).  Per cell: ground height = 20th
   percentile of up-facing triangle heights (the mesh is one surface
   including trees/props; max would be treetops, min falls into
   pits), slope from the height gradient, obstacle/water/vegetation
   classification from triangle orientation + vertex colour
   heuristics with recorded confidence.
5. Connected components over walkable cells; deterministic
   farthest-point interaction points (spawn/food/water/shelter/rest)
   inside the largest component.

Honest limits: vertex-colour classification is a heuristic (blue
paint is not necessarily water), the grid is a heightfield (no
overhangs/bridges/interiors), and HunyuanWorld scenes are layered
spherical shells, so walkable terrain is the central surface and the
shell walls classify steep/obstacle.
"""
from __future__ import annotations

import base64
import json
import math
import os
import struct
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

import numpy as np

from .mesh import HAS_GROUND, OBSTACLE, STEEP, VEGETATION, WALKABLE, WATER

ARTIFACT_VERSION = 1
UP_FACING_NY = 0.55
WALK_SLOPE_DEG = 35.0
STEEP_SLOPE_DEG = WALK_SLOPE_DEG  # steep = too steep to walk


# ---------------------------------------------------------------------------
# GLB decoding
# ---------------------------------------------------------------------------

def decode_glb(path: str | Path) -> list[dict]:
    """Return layers: [{name, positions Nx3 float64 scene coords,
    colors Nx3 float64 0..1 or None, indices Mx3 uint32}]."""
    path = Path(path)
    data = path.read_bytes()
    if data[:4] != b"glTF":
        raise ValueError(f"{path}: not a GLB file")
    json_len, _ = struct.unpack("<II", data[12:20])
    gltf = json.loads(data[20:20 + json_len])
    if "EXT_meshopt_compression" in gltf.get("extensionsUsed", []):
        return _decode_meshopt_glb(path)
    return _decode_plain_glb(gltf, data, 20 + json_len)


_COMPONENT_DTYPES = {5120: np.int8, 5121: np.uint8, 5122: np.int16,
                     5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_TYPE_COMPONENTS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def _accessor_array(gltf: dict, bin_chunk: bytes, index: int) -> np.ndarray:
    acc = gltf["accessors"][index]
    view = gltf["bufferViews"][acc["bufferView"]]
    dtype = _COMPONENT_DTYPES[acc["componentType"]]
    ncomp = _TYPE_COMPONENTS[acc["type"]]
    offset = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    count = acc["count"] * ncomp
    arr = np.frombuffer(bin_chunk, dtype=dtype, count=count,
                        offset=offset).astype(np.float64)
    if acc.get("normalized"):
        info = np.iinfo(dtype)
        arr = np.maximum(arr / info.max, -1.0) if info.min < 0 \
            else arr / info.max
    return arr.reshape(acc["count"], ncomp)


def _node_matrix(node: dict) -> np.ndarray:
    if "matrix" in node:
        return np.array(node["matrix"], dtype=np.float64).reshape(4, 4).T
    t = np.array(node.get("translation", [0, 0, 0]), dtype=np.float64)
    s = np.array(node.get("scale", [1, 1, 1]), dtype=np.float64)
    x, y, z, w = node.get("rotation", [0, 0, 0, 1])
    rot = np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ])
    mat = np.eye(4)
    mat[:3, :3] = rot @ np.diag(s)
    mat[:3, 3] = t
    return mat


def _decode_plain_glb(gltf: dict, data: bytes, bin_start: int) -> list[dict]:
    # Skip the BIN chunk header (length + type) if present.
    if len(data) > bin_start + 8:
        bin_chunk = data[bin_start + 8:]
    else:
        bin_chunk = b""
    layers = []
    nodes = gltf.get("nodes", [])

    def visit(node_idx: int, parent: np.ndarray):
        node = nodes[node_idx]
        mat = parent @ _node_matrix(node)
        if "mesh" in node:
            mesh = gltf["meshes"][node["mesh"]]
            for prim in mesh["primitives"]:
                pos = _accessor_array(gltf, bin_chunk,
                                      prim["attributes"]["POSITION"])
                pos = pos @ mat[:3, :3].T + mat[:3, 3]
                colors = None
                if "COLOR_0" in prim["attributes"]:
                    colors = _accessor_array(
                        gltf, bin_chunk, prim["attributes"]["COLOR_0"])[:, :3]
                if "indices" in prim:
                    idx = _accessor_array(gltf, bin_chunk,
                                          prim["indices"]).astype(np.uint32)
                    idx = idx.reshape(-1, 3)
                else:
                    idx = np.arange(len(pos), dtype=np.uint32).reshape(-1, 3)
                layers.append({"name": node.get("name", f"node{node_idx}"),
                               "positions": pos, "colors": colors,
                               "indices": idx})
        for child in node.get("children", []):
            visit(child, mat)

    scene = gltf["scenes"][gltf.get("scene", 0)]
    for root in scene["nodes"]:
        visit(root, np.eye(4))
    return layers


def _decode_meshopt_glb(path: Path) -> list[dict]:
    """Decode via node + @gltf-transform (meshopt/quantization aware).

    Module resolution: $POKEBIO_GLTF_NODE_MODULES, else the current
    working directory's node_modules, else the decimation scratch dir.
    """
    helper = Path(__file__).resolve().parents[2] / "scripts" / "decode_glb.mjs"
    if not helper.is_file():
        raise RuntimeError(f"meshopt decode helper missing: {helper}")
    candidates = [os.environ.get("POKEBIO_GLTF_NODE_MODULES"),
                  str(Path.cwd() / "node_modules"),
                  str(Path.home() / "workspace/scratch/world-decimate"
                      / "node_modules")]
    modules = next((c for c in candidates
                    if c and (Path(c) / "@gltf-transform").is_dir()), None)
    if modules is None:
        raise RuntimeError(
            "meshopt GLB needs @gltf-transform: set "
            "POKEBIO_GLTF_NODE_MODULES to a node_modules containing it")
    with tempfile.TemporaryDirectory(prefix="pokebio-navmesh-") as tmp:
        env = {**os.environ, "POKEBIO_GLTF_NODE_MODULES": modules}
        subprocess.run(["node", str(helper), str(path), tmp],
                       check=True, env=env, capture_output=True, text=True)
        manifest = json.loads((Path(tmp) / "manifest.json").read_text())
        layers = []
        for entry in manifest:
            pos = np.fromfile(Path(tmp) / entry["positions"],
                              dtype=np.float32).reshape(-1, 3).astype(np.float64)
            colors = None
            if entry.get("colors"):
                colors = (np.fromfile(Path(tmp) / entry["colors"],
                                      dtype=np.uint8).reshape(-1, 4)[:, :3]
                          .astype(np.float64) / 255.0)
            idx = np.fromfile(Path(tmp) / entry["indices"],
                              dtype=np.uint32).reshape(-1, 3)
            layers.append({"name": entry["name"], "positions": pos,
                           "colors": colors, "indices": idx})
        return layers


# ---------------------------------------------------------------------------
# Navmesh construction
# ---------------------------------------------------------------------------

def _is_sky_layer(layer: dict, scene_min: np.ndarray,
                  scene_max: np.ndarray) -> bool:
    if "sky" in layer["name"].lower():
        return True
    pos = layer["positions"]
    span = pos.max(axis=0) - pos.min(axis=0)
    scene_span = scene_max - scene_min
    covers_scene = bool(np.all(span >= 0.95 * scene_span))
    colors = layer["colors"]
    blue_dominant = colors is not None and \
        float(colors[:, 2].mean()) > float(colors[:, 0].mean()) + 0.15
    return covers_scene and blue_dominant


def _cell_percentile(cell_idx: np.ndarray, values: np.ndarray,
                     n_cells: int, pct: float) -> np.ndarray:
    """Per-cell percentile of values (NaN where a cell has no samples)."""
    out = np.full(n_cells, np.nan)
    if len(values) == 0:
        return out
    order = np.lexsort((values, cell_idx))
    sorted_cells = cell_idx[order]
    sorted_values = values[order]
    starts = np.searchsorted(sorted_cells, np.arange(n_cells), side="left")
    ends = np.searchsorted(sorted_cells, np.arange(n_cells), side="right")
    counts = ends - starts
    has = counts > 0
    pick = starts[has] + np.minimum(
        counts[has] - 1, (counts[has] * pct).astype(int))
    out[has] = sorted_values[pick]
    return out


def _fill_nan(grid: np.ndarray) -> np.ndarray:
    """Diffusion-fill NaN cells from neighbours (heightfield only)."""
    filled = grid.copy()
    for _ in range(max(grid.shape)):
        missing = np.isnan(filled)
        if not missing.any():
            break
        padded = np.pad(np.where(missing, 0.0, filled), 1)
        counts = np.pad((~missing).astype(float), 1)
        neigh_sum = (padded[:-2, 1:-1] + padded[2:, 1:-1]
                     + padded[1:-1, :-2] + padded[1:-1, 2:])
        neigh_n = (counts[:-2, 1:-1] + counts[2:, 1:-1]
                   + counts[1:-1, :-2] + counts[1:-1, 2:])
        can = missing & (neigh_n > 0)
        if not can.any():
            filled[missing] = 0.0
            break
        filled[can] = neigh_sum[can] / neigh_n[can]
    return np.where(np.isnan(filled), 0.0, filled)


def _components(walkable: np.ndarray) -> tuple[np.ndarray, list[dict]]:
    """4-connected component labels over walkable cells (union-find)."""
    nz, nx = walkable.shape
    parent = np.arange(nx * nz)

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    flat = walkable.ravel()
    idx = np.arange(nx * nz).reshape(nz, nx)
    pairs = []
    right = walkable[:, :-1] & walkable[:, 1:]
    pairs.append((idx[:, :-1][right], idx[:, 1:][right]))
    down = walkable[:-1, :] & walkable[1:, :]
    pairs.append((idx[:-1, :][down], idx[1:, :][down]))
    for a_arr, b_arr in pairs:
        for a, b in zip(a_arr.tolist(), b_arr.tolist()):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra
    labels = np.full(nx * nz, -1, dtype=np.int16)
    roots: dict[int, int] = {}
    sizes: dict[int, int] = {}
    for cell in np.flatnonzero(flat).tolist():
        root = find(cell)
        if root not in roots:
            roots[root] = len(roots)
        labels[cell] = roots[root]
        sizes[roots[root]] = sizes.get(roots[root], 0) + 1
    components = [{"id": cid, "cells": sizes[cid]}
                  for cid in sorted(sizes, key=lambda c: -sizes[c])]
    return labels.reshape(nz, nx), components


def _farthest_points(candidates: np.ndarray, count: int,
                     seed: np.ndarray) -> list[np.ndarray]:
    """Deterministic farthest-point sampling over candidate (x, z)."""
    if len(candidates) == 0 or count == 0:
        return []
    chosen = [candidates[int(np.argmin(
        ((candidates - seed) ** 2).sum(axis=1)))]]
    while len(chosen) < count:
        dists = np.min([((candidates - c) ** 2).sum(axis=1)
                        for c in chosen], axis=0)
        nxt = candidates[int(np.argmax(dists))]
        if any(np.array_equal(nxt, c) for c in chosen):
            break
        chosen.append(nxt)
    return chosen


def build_navmesh(layers: list[dict], biome: str,
                  world_id: Optional[str] = None,
                  target_size_m: float = 240.0, grid_n: int = 256,
                  source_name: str = "",
                  slope_blur_cells: int = 0,
                  obstacle_frac_max: float = 0.5) -> dict:
    """Build the navmesh artifact dict from decoded GLB layers."""
    if not layers:
        raise ValueError("no geometry layers")
    scene_min = np.min([l["positions"].min(axis=0) for l in layers], axis=0)
    scene_max = np.max([l["positions"].max(axis=0) for l in layers], axis=0)
    scene_size = scene_max - scene_min
    centre = (scene_min + scene_max) / 2.0
    scale = target_size_m / max(scene_size[0], scene_size[2], 1e-6)

    def to_sim(pos: np.ndarray) -> np.ndarray:
        out = np.empty_like(pos)
        out[:, 0] = (pos[:, 0] - centre[0]) * scale
        out[:, 1] = (pos[:, 1] - scene_min[1]) * scale
        out[:, 2] = (pos[:, 2] - centre[2]) * scale
        return out

    excluded, used = [], []
    cents, normals, tri_colors = [], [], []
    total_tris = 0
    for layer in layers:
        if _is_sky_layer(layer, scene_min, scene_max):
            excluded.append(layer["name"])
            continue
        used.append(layer["name"])
        pos = to_sim(layer["positions"])
        idx = layer["indices"]
        total_tris += len(idx)
        a, b, c = pos[idx[:, 0]], pos[idx[:, 1]], pos[idx[:, 2]]
        cents.append((a + b + c) / 3.0)
        nrm = np.cross(b - a, c - a)
        length = np.linalg.norm(nrm, axis=1)
        length[length == 0] = 1.0
        normals.append(nrm / length[:, None])
        if layer["colors"] is not None:
            col = layer["colors"]
            tri_colors.append((col[idx[:, 0]] + col[idx[:, 1]]
                               + col[idx[:, 2]]) / 3.0)
        else:
            tri_colors.append(np.full((len(idx), 3), 0.5))
    if not cents:
        raise ValueError("all layers classified as sky/background")
    cen = np.vstack(cents)
    nrm = np.vstack(normals)
    col = np.vstack(tri_colors)

    cell_m = target_size_m / grid_n
    origin = -target_size_m / 2.0 + cell_m / 2.0
    ix = np.clip(((cen[:, 0] + target_size_m / 2.0) / cell_m).astype(int),
                 0, grid_n - 1)
    iz = np.clip(((cen[:, 2] + target_size_m / 2.0) / cell_m).astype(int),
                 0, grid_n - 1)
    cell = iz * grid_n + ix
    n_cells = grid_n * grid_n

    up = nrm[:, 1] > UP_FACING_NY
    steep_tri = np.abs(nrm[:, 1]) < 0.35
    # Ground height: low percentile of up-facing surface heights
    # (frontend heightfield contract), falling back to any surface
    # where no up-facing triangle lands.  The generated scene is a
    # layered hemisphere shell, so floor-like cells are a minority of
    # the grid; slope is measured over a multi-cell baseline below.
    ground = _cell_percentile(cell[up], cen[up, 1], n_cells, 0.20)
    fallback = _cell_percentile(cell, cen[:, 1], n_cells, 0.20)
    has_ground = ~np.isnan(fallback)
    ground = np.where(np.isnan(ground), fallback, ground)
    heights_grid = _fill_nan(ground.reshape(grid_n, grid_n))
    # One smoothing pass (matches frontend heightfield behaviour).
    padded = np.pad(heights_grid, 1, mode="edge")
    heights_grid = sum(padded[dz:dz + grid_n, dx:dx + grid_n]
                       for dz in range(3) for dx in range(3)) / 9.0
    # Slope over a multi-cell baseline: generated geometry is dense
    # props/vegetation, so per-cell gradient is noise, not terrain.
    slope_base = heights_grid
    for _ in range(slope_blur_cells):
        padded = np.pad(slope_base, 1, mode="edge")
        slope_base = sum(padded[dz:dz + grid_n, dx:dx + grid_n]
                         for dz in range(3) for dx in range(3)) / 9.0
    grad_z, grad_x = np.gradient(slope_base, cell_m)
    slope_deg = np.degrees(np.arctan(np.hypot(grad_x, grad_z)))

    def cell_fraction(mask_tri: np.ndarray) -> np.ndarray:
        counts = np.bincount(cell, minlength=n_cells).astype(float)
        hits = np.bincount(cell[mask_tri], minlength=n_cells).astype(float)
        return np.where(counts > 0, hits / np.maximum(counts, 1), 0.0)

    # Obstacle: many steep triangles near ground level (trunks, walls,
    # shell walls) rather than a walkable surface.
    ground_flat = heights_grid.ravel()
    near_ground_steep = steep_tri & \
        (cen[:, 1] < ground_flat[cell] + 3.0)
    obstacle_frac = cell_fraction(near_ground_steep)
    up_frac = cell_fraction(up)

    # Colour heuristics on up-facing triangles near ground level.
    near_ground_up = up & (cen[:, 1] < ground_flat[cell] + 2.0)
    blue = (col[:, 2] > col[:, 0] + 0.10) & (col[:, 2] > col[:, 1] + 0.04)
    green = (col[:, 1] > col[:, 0] + 0.04) & (col[:, 1] > col[:, 2] + 0.04)
    water_frac = cell_fraction(near_ground_up & blue)
    veg_frac = cell_fraction(near_ground_up & green)

    has_ground_grid = has_ground.reshape(grid_n, grid_n)
    obstacle = (obstacle_frac.reshape(grid_n, grid_n)
                > obstacle_frac_max) \
        & has_ground_grid
    water = (water_frac.reshape(grid_n, grid_n) > 0.45) \
        & (slope_deg < 12.0) & has_ground_grid
    vegetation = (veg_frac.reshape(grid_n, grid_n) > 0.35) & has_ground_grid
    steep = (slope_deg > STEEP_SLOPE_DEG) & has_ground_grid
    walkable = has_ground_grid & (slope_deg <= WALK_SLOPE_DEG) \
        & ~water & ~obstacle & (up_frac.reshape(grid_n, grid_n) > 0.05)
    # Drop isolated walkable specks (no walkable 4-neighbour).
    neigh = np.zeros_like(walkable, dtype=int)
    neigh[1:, :] += walkable[:-1, :]
    neigh[:-1, :] += walkable[1:, :]
    neigh[:, 1:] += walkable[:, :-1]
    neigh[:, :-1] += walkable[:, 1:]
    walkable &= neigh >= 1

    mask = np.zeros((grid_n, grid_n), dtype=np.uint8)
    mask[walkable] |= WALKABLE
    mask[water] |= WATER
    mask[obstacle] |= OBSTACLE
    mask[steep] |= STEEP
    mask[vegetation] |= VEGETATION
    mask[has_ground_grid] |= HAS_GROUND

    labels, components = _components(walkable)
    largest = components[0]["id"] if components else -1

    interaction = _interaction_points(
        walkable, water, vegetation, obstacle, slope_deg, heights_grid,
        labels, largest, origin, cell_m)

    def b64(arr: np.ndarray) -> str:
        return base64.b64encode(
            np.ascontiguousarray(arr).tobytes()).decode("ascii")

    walkable_cells = int(walkable.sum())
    artifact = {
        "version": ARTIFACT_VERSION,
        "biome": biome,
        "world_id": world_id,
        "generated_from": {
            "source": source_name,
            "layers_used": used,
            "layers_excluded_sky": excluded,
            "triangles_rasterized": int(total_tris),
            "method": "triangle-centroid rasterization; ground = 20th "
                      "percentile of up-facing triangle heights "
                      "(frontend heightfield contract)",
        },
        "grid": {"nx": grid_n, "nz": grid_n, "cell_m": cell_m,
                 "origin_x": origin, "origin_z": origin,
                 "row_major": "iz * nx + ix; ix east (+x), iz south (+z)"},
        "bounds": {"min_x": -target_size_m / 2, "max_x": target_size_m / 2,
                   "min_z": -target_size_m / 2, "max_z": target_size_m / 2,
                   "min_y": 0.0,
                   "max_y": round(float(scene_size[1] * scale), 3)},
        "transform": {
            "scale": scale,
            "offset": [round(float(-centre[0] * scale), 6),
                       round(float(-scene_min[1] * scale), 6),
                       round(float(-centre[2] * scale), 6)],
            "axis": "glTF Y-up to simulation Y-up, no axis swap or "
                    "flip: sim = scene * scale + offset per axis "
                    "(x east, y up, z south)",
            "scene_to_sim_scale": scale,
            "scene_centre": [round(float(v), 6) for v in centre],
            "scene_min_y": round(float(scene_min[1]), 6),
            "target_size_m": target_size_m,
            "contract": "sim_x=(scene_x-centre_x)*scale; "
                        "sim_y=(scene_y-min_y)*scale; "
                        "sim_z=(scene_z-centre_z)*scale; matches "
                        "frontend normalizeScene",
        },
        "classification": {
            "walk_slope_max_deg": WALK_SLOPE_DEG,
            "steep_slope_min_deg": STEEP_SLOPE_DEG,
            "water": "blue-dominant vertex colour on flat near-ground "
                     "up-facing triangles; heuristic, low confidence",
            "obstacle": ">50% steep triangles within 3 m of ground",
            "vegetation": "green-dominant near-ground up-facing "
                          "triangles; heuristic",
            "confidence": "geometry (walkable/slope/components) high; "
                          "colour classes low",
        },
        "stats": {
            "cells": n_cells,
            "walkable_cells": walkable_cells,
            "walkable_pct": round(100.0 * walkable_cells / n_cells, 2),
            "geometry_cells": int(has_ground_grid.sum()),
            "walkable_pct_of_geometry": round(
                100.0 * walkable_cells
                / max(int(has_ground_grid.sum()), 1), 2),
            "water_cells": int(water.sum()),
            "obstacle_cells": int(obstacle.sum()),
            "steep_cells": int(steep.sum()),
            "vegetation_cells": int(vegetation.sum()),
            "components": len(components),
            "largest_component_cells": components[0]["cells"]
            if components else 0,
            "component_sizes_top10": [c["cells"] for c in components[:10]],
        },
        "interaction_points": interaction,
        "arrays": {
            "heights_f32_b64": b64(heights_grid.astype("<f4")),
            "mask_u8_b64": b64(mask),
            "slope_u8_b64": b64(np.clip(slope_deg, 0, 255).astype(np.uint8)),
            "component_i16_b64": b64(labels.astype("<i2")),
        },
    }
    return artifact


def _interaction_points(walkable, water, vegetation, obstacle, slope_deg,
                        heights, labels, largest, origin, cell_m):
    """Deterministic spawn/food/water/shelter/rest points, all inside
    the largest walkable component (water points on its shore)."""
    in_main = labels == largest

    def candidates(mask_grid):
        izs, ixs = np.nonzero(mask_grid)
        if len(ixs) == 0:
            return np.empty((0, 2))
        return np.column_stack([origin + ixs * cell_m,
                                origin + izs * cell_m])

    def make(kind, pts, note):
        out = []
        for x, z in pts:
            ix = int(round((x - origin) / cell_m))
            iz = int(round((z - origin) / cell_m))
            out.append({"kind": kind, "x": round(float(x), 3),
                        "y": round(float(heights[iz, ix]), 3),
                        "z": round(float(z), 3), "note": note})
        return out

    points = []
    main_candidates = candidates(in_main)
    if len(main_candidates) == 0:
        return points
    centroid = main_candidates.mean(axis=0)
    points += make("spawn", _farthest_points(main_candidates, 6, centroid),
                   "spread across largest walkable component")
    food = candidates(in_main & vegetation)
    if len(food):
        points += make("food", _farthest_points(food, 6, centroid),
                       "vegetation-classified walkable cells "
                       "(colour heuristic)")
    # Water interaction from shore cells of the main component.
    shore = np.zeros_like(walkable)
    shore[1:, :] |= water[:-1, :]
    shore[:-1, :] |= water[1:, :]
    shore[:, 1:] |= water[:, :-1]
    shore[:, :-1] |= water[:, 1:]
    water_pts = candidates(in_main & shore)
    if len(water_pts):
        points += make("water", _farthest_points(water_pts, 4, centroid),
                       "shore cells adjacent to water-classified cells "
                       "(colour heuristic, low confidence)")
    else:
        # Honest fallback: lowest walkable cells, labelled as such.
        low = in_main & (heights <= np.percentile(heights[in_main], 5))
        points += make("water", _farthest_points(candidates(low), 4,
                                                 centroid),
                       "no water-classified cells reached; lowest "
                       "walkable cells (fallback, not verified water)")
    near_obstacle = np.zeros_like(walkable)
    near_obstacle[1:, :] |= obstacle[:-1, :]
    near_obstacle[:-1, :] |= obstacle[1:, :]
    near_obstacle[:, 1:] |= obstacle[:, :-1]
    near_obstacle[:, :-1] |= obstacle[:, 1:]
    shelter = candidates(in_main & near_obstacle & (slope_deg < 20))
    if len(shelter):
        points += make("shelter", _farthest_points(shelter, 4, centroid),
                       "walkable cells beside obstacle structure")
    rest = candidates(in_main & (slope_deg < 8))
    if len(rest):
        points += make("rest", _farthest_points(rest, 4, centroid),
                       "flattest walkable cells")
    return points
