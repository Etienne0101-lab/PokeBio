"""WorldForge data models — Pydantic schemas for generated worlds.

Dual geometry is enforced by schema: every World carries a
``render_geometry`` (visual meshes, LOD, instancing) that is SEPARATE from
``sim_geometry`` (simplified terrain, collision volumes, nav surfaces,
resource zones). The renderer never decides behaviour; the simulation
only ever reads ``sim_geometry``.
"""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from ..models import utcnow_iso


class RenderMesh(BaseModel):
    id: str
    kind: str  # tree | rock | water | terrain | log | structure | ...
    lod_levels: int = 3
    instance_count: int = 1
    material: str = "standard"
    triangles: int = 0


class RenderGeometry(BaseModel):
    """Visual geometry only — never used for collision or navigation."""
    meshes: list[RenderMesh] = Field(default_factory=list)
    textures: list[str] = Field(default_factory=list)
    panorama_url: Optional[str] = None
    lod_enabled: bool = True
    instancing_enabled: bool = True

    def total_triangles(self) -> int:
        return sum(m.triangles * m.instance_count for m in self.meshes)


class CollisionVolume(BaseModel):
    id: str
    kind: str  # box | cylinder | sphere | terrain_patch
    center: list[float]  # [x, y, z] metres
    size: list[float]  # [sx, sy, sz] metres
    blocks: Literal["all", "terrestrial", "aquatic", "none"] = "terrestrial"


class NavSurface(BaseModel):
    id: str
    kind: Literal["walkable", "water", "climbable", "shelter", "nesting"] = "walkable"
    bounds: list[float]  # [x_min, z_min, x_max, z_max] metres
    max_slope_deg: float = 30.0


class ResourceZone(BaseModel):
    id: str
    resource: Literal["food", "water", "shelter", "nesting", "light"] = "food"
    center: list[float]
    radius_m: float = 5.0
    amount: float = Field(default=1.0, ge=0.0, le=1.0)
    species: list[str] = Field(default_factory=list)


class SimGeometry(BaseModel):
    """Simulation geometry only — collision, navigation, resources."""
    terrain_resolution: int = 48
    terrain_size_m: float = 240.0
    heightfield: list[list[float]] = Field(default_factory=list)
    water_level_m: float = 0.0
    collision_volumes: list[CollisionVolume] = Field(default_factory=list)
    nav_surfaces: list[NavSurface] = Field(default_factory=list)
    resource_zones: list[ResourceZone] = Field(default_factory=list)

    def height_at(self, x: float, z: float) -> float:
        """Bilinear-free nearest lookup on the heightfield (deterministic)."""
        n = len(self.heightfield)
        if n == 0:
            return 0.0
        half = self.terrain_size_m / 2.0
        ix = int((x + half) / self.terrain_size_m * n)
        iz = int((z + half) / self.terrain_size_m * n)
        ix = max(0, min(n - 1, ix))
        iz = max(0, min(n - 1, iz))
        return self.heightfield[iz][ix]


class EnvironmentalEntity(BaseModel):
    """One interpreted environmental object (spec §2B example schema)."""
    object_id: str
    category: str  # vegetation | water | rock | cave | log | flower | clearing | burrow | waterfall | pond
    subtype: str
    position: list[float]  # [x, y, z] metres
    properties: dict[str, Any] = Field(default_factory=dict)
    ecological_roles: list[str] = Field(default_factory=list)
    provenance: str = "pokebio_world_interpreter"  # POKÉBIO's rules, not HunyuanWorld output


class EnvironmentalZone(BaseModel):
    id: str
    name: str
    kind: str  # forest | clearing | riverine | pond | meadow | burrow_field | canopy
    bounds: list[float]  # [x_min, z_min, x_max, z_max]
    light: float = Field(default=0.7, ge=0.0, le=1.0)
    moisture: float = Field(default=0.5, ge=0.0, le=1.0)
    vegetation_density: float = Field(default=0.5, ge=0.0, le=1.0)
    water_available: float = Field(default=0.5, ge=0.0, le=1.0)
    food_available: float = Field(default=0.5, ge=0.0, le=1.0)
    shelter_available: float = Field(default=0.5, ge=0.0, le=1.0)
    description: Optional[str] = None


class AssetManifest(BaseModel):
    panorama: Optional[str] = None
    meshes: list[str] = Field(default_factory=list)
    textures: list[str] = Field(default_factory=list)
    collision: Optional[str] = None
    nav: Optional[str] = None
    metadata: Optional[str] = None
    storage: str = "local"  # local | s3


class GenerationJob(BaseModel):
    id: str
    provider: str
    status: Literal["queued", "running_panorama", "running_scene",
                    "analyzing", "ready", "failed"] = "queued"
    prompt: Optional[str] = None
    image_url: Optional[str] = None
    settings: dict[str, Any] = Field(default_factory=dict)
    world_id: Optional[str] = None
    progress: float = Field(default=0.0, ge=0.0, le=1.0)
    error: Optional[str] = None
    created_at: str = Field(default_factory=utcnow_iso)
    updated_at: str = Field(default_factory=utcnow_iso)


class World(BaseModel):
    id: str
    name: str
    biome: str = "temperate_forest"
    prompt: Optional[str] = None
    provider: str = "local"
    version: int = 1
    seed: int = 42
    size_m: float = 240.0
    weather: dict[str, Any] = Field(default_factory=dict)
    drought_factor: float = Field(default=0.0, ge=0.0, le=1.0)
    render_geometry: RenderGeometry = Field(default_factory=RenderGeometry)
    sim_geometry: SimGeometry = Field(default_factory=SimGeometry)
    entities: list[EnvironmentalEntity] = Field(default_factory=list)
    zones: list[EnvironmentalZone] = Field(default_factory=list)
    assets: AssetManifest = Field(default_factory=AssetManifest)
    license_note: str = (
        "World geometry generated by the configured provider. If the provider "
        "is HunyuanWorld-1.0, the Tencent HunyuanWorld-1.0 Community License "
        "applies to the model and its outputs — see docs/WORLDFORGE_LICENSE.md.")
    created_at: str = Field(default_factory=utcnow_iso)

    def zone_at(self, x: float, z: float) -> Optional[EnvironmentalZone]:
        """Most specific (smallest-area) zone containing the point.

        Zones overlap by design (the forest spans the whole map); the
        smallest containing zone is the microhabitat the organism is in.
        """
        best: Optional[EnvironmentalZone] = None
        best_area = float("inf")
        for zone in self.zones:
            x0, z0, x1, z1 = zone.bounds
            if x0 <= x <= x1 and z0 <= z <= z1:
                area = (x1 - x0) * (z1 - z0)
                if area < best_area:
                    best, best_area = zone, area
        return best
