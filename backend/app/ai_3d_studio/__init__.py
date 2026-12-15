"""P3DES — PokeBio Autonomous 3D Engineering Studio.

Async engineering subsystem, separate from the live simulation.
DeepSeek (provider-agnostic client) directs; deterministic tools
diagnose; Blender worker plans/executes candidate operations;
validation gates; Stephen approves. Nothing auto-applies.
"""
from .studio import Studio

__all__ = ["Studio"]
