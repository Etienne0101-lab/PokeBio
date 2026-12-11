"""HunyuanWorld-1.0 two-stage pipeline wrapper.

Stage 1 — panorama generation (upstream ``demo_panogen.py``):
    text / image prompt -> panoramic environmental representation.
Stage 2 — 3D scene generation (upstream ``demo_scenegen.py``):
    panorama -> hierarchical 3D reconstruction + semantic decomposition
    + exported scene assets (meshes, textures, metadata).

ALL heavy imports (torch, diffusers, Real-ESRGAN, ZIM, Draco) are lazy,
inside the functions that need them: importing this module on a machine
without a GPU — or without the weights — must not fail. Quantization and
caching flags mirror the upstream repository's options.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Optional

MODEL_ID = os.environ.get("HUNYUANWORLD_MODEL_ID", "tencent/HunyuanWorld-1")
CACHE_DIR = os.environ.get("HUNYUANWORLD_CACHE_DIR", "./.cache/hunyuanworld")


@dataclass
class PipelineConfig:
    model_id: str = MODEL_ID
    cache_dir: str = CACHE_DIR
    device: str = "cuda"  # "cuda" on the GPU worker; "cpu" only for smoke tests
    dtype: str = "bfloat16"
    quantize: bool = False  # upstream quantization option: lower memory
    enable_cache: bool = True  # upstream caching option
    panorama_width: int = 2048
    panorama_height: int = 1024
    max_steps: int = 50


@dataclass
class PanoramaResult:
    panorama_id: str
    prompt: str
    image_path: str
    width: int = 2048
    height: int = 1024
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class SceneResult:
    world_id: str
    panorama_id: str
    mesh_path: str
    texture_paths: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    semantic_objects: list[dict[str, Any]] = field(default_factory=list)


def _require_torch(config: PipelineConfig):
    """Lazy GPU stack import — raises a clear error without a GPU install."""
    try:
        import torch  # noqa: F401
    except ImportError as exc:
        raise RuntimeError(
            "HunyuanWorld inference needs PyTorch 2.5.0+cu124 and the "
            "worldforge-service dependencies (see worldforge-service/"
            "requirements.txt). This environment has no GPU stack; use the "
            "local procedural provider instead.") from exc
    if config.device == "cuda":
        import torch
        if not torch.cuda.is_available():
            raise RuntimeError("HunyuanWorld worker requested cuda but no "
                               "GPU is visible on this host.")


def generate_panorama(prompt: str, image_path: Optional[str] = None,
                      config: Optional[PipelineConfig] = None) -> PanoramaResult:
    """Stage 1 — demo_panogen.py equivalent (text-to-world / image-to-world)."""
    cfg = config or PipelineConfig()
    _require_torch(cfg)
    # The real call lives in the upstream repo (Tencent/HunyuanWorld-1.0,
    # demo_panogen.py). This wrapper keeps the two-stage structure and the
    # call site stable; the worker below is what actually executes it.
    from hunyuanworld.panogen import run_panogen  # upstream module, lazy
    out = run_panogen(prompt=prompt, image_path=image_path, config=cfg)
    return PanoramaResult(panorama_id=out["panorama_id"], prompt=prompt,
                          image_path=out["image_path"], metadata=out.get("metadata", {}))


def generate_scene(panorama: PanoramaResult,
                   config: Optional[PipelineConfig] = None) -> SceneResult:
    """Stage 2 — demo_scenegen.py equivalent (panorama -> 3D world)."""
    cfg = config or PipelineConfig()
    _require_torch(cfg)
    from hunyuanworld.scenegen import run_scenegen  # upstream module, lazy
    out = run_scenegen(panorama_path=panorama.image_path, config=cfg)
    return SceneResult(world_id=out["world_id"], panorama_id=panorama.panorama_id,
                       mesh_path=out["mesh_path"],
                       texture_paths=out.get("texture_paths", []),
                       metadata=out.get("metadata", {}),
                       semantic_objects=out.get("semantic_objects", []))


def generate_world(prompt: str, image_path: Optional[str] = None,
                   config: Optional[PipelineConfig] = None) -> SceneResult:
    """Full two-stage run: panorama, then scene."""
    pano = generate_panorama(prompt, image_path=image_path, config=config)
    return generate_scene(pano, config=config)
