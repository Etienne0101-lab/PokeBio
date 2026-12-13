"""Navigation API: navmesh, pathfinding, height sampling.

Serves pre-generated navmesh artifacts (backend/data/navigation/)
built from generated habitat GLBs by scripts/build_navmesh.py.
Coordinates are simulation metres matching the rendered scene
(centred XZ origin, +Y up) — see docs/NAVIGATION.md.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from .mesh import available_biomes, load_navmesh
from .pathfind import FAMILY_PROFILE, PROFILES, find_path

router = APIRouter(prefix="/navigation", tags=["navigation"])


def _mesh_or_404(biome: str):
    mesh = load_navmesh(biome)
    if mesh is None:
        raise HTTPException(
            status_code=404,
            detail=f"no navmesh for biome '{biome}'; available: "
                   f"{available_biomes()} (generate with "
                   "scripts/build_navmesh.py once its GLB exists)")
    return mesh


@router.get("")
def navigation_index():
    return {
        "available_biomes": available_biomes(),
        "locomotion_profiles": {
            name: {"max_slope_deg": spec["max_slope_deg"],
                   "altitude_m": spec["altitude_m"],
                   "allow": list(spec["allow"]),
                   "description": spec["description"]}
            for name, spec in PROFILES.items()},
        "family_profiles": FAMILY_PROFILE,
        "endpoints": {
            "mesh": "GET /api/v1/navigation/mesh?biome=grassland",
            "path": "GET /api/v1/navigation/path?from=x,z&to=x,z"
                    "&locomotion=walk&biome=grassland",
            "height": "POST /api/v1/navigation/height "
                      "{points: [[x, z], ...], biome}",
        },
    }


@router.get("/mesh")
def navigation_mesh(biome: str = "grassland",
                    summary_only: bool = False):
    """Full navmesh artifact: grid, transform, stats, interaction
    points, and base64 flat arrays (heights f32, mask u8, slope u8,
    component i16; row-major iz*nx+ix)."""
    mesh = _mesh_or_404(biome)
    if summary_only:
        return mesh.summary()
    return mesh.artifact


def _parse_xz(value: str, name: str) -> tuple[float, float]:
    try:
        x_str, z_str = value.split(",")
        return float(x_str), float(z_str)
    except (ValueError, AttributeError):
        raise HTTPException(
            status_code=422,
            detail=f"'{name}' must be 'x,z' in simulation metres, "
                   f"got {value!r}")


@router.get("/path")
def navigation_path(
    from_: str = Query(..., alias="from"),
    to: str = Query(...),
    locomotion: str = "walk",
    biome: str = "grassland",
    smooth: bool = True,
):
    """A* path for a locomotion profile or UORIE family name
    (bipedal/quadrupedal/avian/serpentine/aquatic/insectoid/
    multilimbed/floating/amorphous; plant is rooted)."""
    mesh = _mesh_or_404(biome)
    start = _parse_xz(from_, "from")
    goal = _parse_xz(to, "to")
    result = find_path(mesh, start, goal, locomotion, smooth=smooth)
    result["biome"] = biome
    result["requested"] = {"from": list(start), "to": list(goal),
                           "locomotion": locomotion}
    return result


class HeightRequest(BaseModel):
    points: list[list[float]]
    biome: str = "grassland"


@router.post("/height")
def navigation_height(request: HeightRequest):
    """Batch ground-height + cell classification sampling."""
    mesh = _mesh_or_404(request.biome)
    if len(request.points) > 1000:
        raise HTTPException(status_code=422,
                            detail="at most 1000 points per request")
    samples = []
    for point in request.points:
        if len(point) != 2:
            raise HTTPException(status_code=422,
                                detail="each point must be [x, z]")
        x, z = float(point[0]), float(point[1])
        info = mesh.cell_info(x, z)
        samples.append({"x": x, "z": z, **info})
    return {"biome": request.biome, "samples": samples}
