"""Navigation: navmesh generation from generated habitat GLBs,
locomotion-aware A* pathfinding, terrain height sampling.

See docs/NAVIGATION.md.  Runtime modules (mesh, pathfind, api) are
stdlib-only; build.py is the offline numpy pipeline.
"""
from .mesh import NavMesh, available_biomes, load_navmesh
from .pathfind import FAMILY_PROFILE, PROFILES, find_path

__all__ = ["NavMesh", "available_biomes", "load_navmesh",
           "FAMILY_PROFILE", "PROFILES", "find_path"]
