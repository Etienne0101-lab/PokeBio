"""Runtime navigation mesh: load a pre-generated artifact and sample it.

The artifact is produced offline by ``app.navigation.build`` (see
``backend/scripts/build_navmesh.py``) from a generated habitat GLB and
shipped in ``backend/data/navigation/<biome>.json``.  Runtime code is
stdlib-only: heights/masks/components are base64-encoded flat arrays
(row-major, ``iz * nx + ix``) in simulation coordinates — metres,
centred XZ origin, ground surface height in +Y — exactly matching the
frontend ``normalizeScene`` contract (larger horizontal extent scaled
to the terrain size, XZ centred, lowest scene point at y=0), so a
navmesh position maps 1:1 onto the rendered 3D scene.
"""
from __future__ import annotations

import base64
import json
import math
import os
from array import array
from pathlib import Path
from typing import Optional

# Cell mask bits (shared with build.py; do not renumber).
WALKABLE = 1
WATER = 2
OBSTACLE = 4
STEEP = 8
VEGETATION = 16
HAS_GROUND = 32

MASK_NAMES = {
    WALKABLE: "walkable", WATER: "water", OBSTACLE: "obstacle",
    STEEP: "steep", VEGETATION: "vegetation", HAS_GROUND: "has_ground",
}

_DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "navigation"


def navmesh_dir() -> Path:
    override = os.environ.get("POKEBIO_NAVMESH_DIR")
    return Path(override) if override else _DATA_DIR


def available_biomes() -> list[str]:
    d = navmesh_dir()
    if not d.is_dir():
        return []
    return sorted(p.stem for p in d.glob("*.json") if p.stem != "index")


def _decode(b64: str, typecode: str) -> array:
    raw = base64.b64decode(b64)
    arr = array(typecode)
    arr.frombytes(raw)
    if array(typecode).itemsize > 1 and _little_endian() is False:
        arr.byteswap()
    return arr


def _little_endian() -> bool:
    return array("H", [1]).tobytes() == b"\x01\x00"


class NavMesh:
    """Grid navmesh over one generated habitat scene."""

    def __init__(self, artifact: dict):
        self.artifact = artifact
        self.biome = artifact["biome"]
        self.world_id = artifact.get("world_id")
        grid = artifact["grid"]
        self.nx = int(grid["nx"])
        self.nz = int(grid["nz"])
        self.cell_m = float(grid["cell_m"])
        self.origin_x = float(grid["origin_x"])  # world x of cell (0,0) centre
        self.origin_z = float(grid["origin_z"])
        arrays = artifact["arrays"]
        self.heights = _decode(arrays["heights_f32_b64"], "f")
        self.mask = _decode(arrays["mask_u8_b64"], "B")
        self.slope_deg = _decode(arrays["slope_u8_b64"], "B")
        self.component = _decode(arrays["component_i16_b64"], "h")
        self.interaction_points = artifact.get("interaction_points", [])
        self.stats = artifact.get("stats", {})
        expected = self.nx * self.nz
        for name, arr in (("heights", self.heights), ("mask", self.mask),
                          ("slope", self.slope_deg),
                          ("component", self.component)):
            if len(arr) != expected:
                raise ValueError(
                    f"navmesh {self.biome}: {name} has {len(arr)} cells, "
                    f"expected {expected}")

    # -- coordinates ---------------------------------------------------
    def cell_of(self, x: float, z: float) -> tuple[int, int]:
        ix = int(round((x - self.origin_x) / self.cell_m))
        iz = int(round((z - self.origin_z) / self.cell_m))
        return (max(0, min(self.nx - 1, ix)),
                max(0, min(self.nz - 1, iz)))

    def centre_of(self, ix: int, iz: int) -> tuple[float, float]:
        return (self.origin_x + ix * self.cell_m,
                self.origin_z + iz * self.cell_m)

    def in_bounds(self, ix: int, iz: int) -> bool:
        return 0 <= ix < self.nx and 0 <= iz < self.nz

    def idx(self, ix: int, iz: int) -> int:
        return iz * self.nx + ix

    # -- sampling --------------------------------------------------------
    def height_at(self, x: float, z: float) -> float:
        """Bilinear ground height (metres) at simulation (x, z)."""
        fx = (x - self.origin_x) / self.cell_m
        fz = (z - self.origin_z) / self.cell_m
        ix = max(0, min(self.nx - 2, int(math.floor(fx))))
        iz = max(0, min(self.nz - 2, int(math.floor(fz))))
        tx = max(0.0, min(1.0, fx - ix))
        tz = max(0.0, min(1.0, fz - iz))
        h = self.heights
        top = h[self.idx(ix, iz)] * (1 - tx) + h[self.idx(ix + 1, iz)] * tx
        bot = (h[self.idx(ix, iz + 1)] * (1 - tx)
               + h[self.idx(ix + 1, iz + 1)] * tx)
        return top * (1 - tz) + bot * tz

    def cell_info(self, x: float, z: float) -> dict:
        ix, iz = self.cell_of(x, z)
        i = self.idx(ix, iz)
        mask = self.mask[i]
        return {
            "ix": ix, "iz": iz,
            "height_m": round(self.height_at(x, z), 3),
            "cell_height_m": round(float(self.heights[i]), 3),
            "slope_deg": int(self.slope_deg[i]),
            "mask": mask,
            "flags": [name for bit, name in MASK_NAMES.items()
                      if mask & bit],
            "component": int(self.component[i]),
        }

    def nearest_cell(self, x: float, z: float, predicate,
                     max_radius_cells: int = 64) -> Optional[tuple[int, int]]:
        """Nearest cell (expanding rings) satisfying ``predicate(ix, iz)``."""
        cx, cz = self.cell_of(x, z)
        if predicate(cx, cz):
            return cx, cz
        for radius in range(1, max_radius_cells + 1):
            best = None
            best_d2 = None
            for dz in range(-radius, radius + 1):
                for dx in (-radius, radius):
                    ix, iz = cx + dx, cz + dz
                    if self.in_bounds(ix, iz) and predicate(ix, iz):
                        d2 = dx * dx + dz * dz
                        if best_d2 is None or d2 < best_d2:
                            best, best_d2 = (ix, iz), d2
            for dx in range(-radius + 1, radius):
                for dz in (-radius, radius):
                    ix, iz = cx + dx, cz + dz
                    if self.in_bounds(ix, iz) and predicate(ix, iz):
                        d2 = dx * dx + dz * dz
                        if best_d2 is None or d2 < best_d2:
                            best, best_d2 = (ix, iz), d2
            if best is not None:
                return best
        return None

    def summary(self) -> dict:
        return {
            "biome": self.biome,
            "world_id": self.world_id,
            "grid": self.artifact["grid"],
            "bounds": self.artifact.get("bounds"),
            "transform": self.artifact.get("transform"),
            "stats": self.stats,
            "interaction_points": self.interaction_points,
            "classification": self.artifact.get("classification"),
            "generated_from": self.artifact.get("generated_from"),
            "version": self.artifact.get("version"),
        }


_CACHE: dict[str, NavMesh] = {}


def load_navmesh(biome: str = "grassland") -> Optional[NavMesh]:
    if biome in _CACHE:
        return _CACHE[biome]
    path = navmesh_dir() / f"{biome}.json"
    if not path.is_file():
        return None
    mesh = NavMesh(json.loads(path.read_text()))
    _CACHE[biome] = mesh
    return mesh
