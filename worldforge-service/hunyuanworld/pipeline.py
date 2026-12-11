"""HunyuanWorld-1.0 two-stage pipeline wrapper.

Stage 1 — panorama generation (upstream ``demo_panogen.py``):
    text / image prompt -> panoramic environmental representation.
Stage 2 — 3D scene generation (upstream ``demo_scenegen.py``):
    panorama -> hierarchical 3D reconstruction + semantic decomposition
    + exported scene assets (meshes, textures, metadata).

The upstream entry points are CLI scripts, not importable functions:
``worldforge-service/hunyuanworld/upstream_adapter.py`` drives them as
subprocesses (cwd = the upstream checkout) and converts the PLY layers
to a single GLB. ALL heavy imports (torch, diffusers, Real-ESRGAN, ZIM,
Draco) live in the subprocess; importing this module on a machine
without a GPU — or without the weights — must not fail. Quantization
and caching flags mirror the upstream repository's options.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from .upstream_adapter import (
    DEFAULT_CLASSES,
    DEFAULT_LABELS_FG1,
    DEFAULT_LABELS_FG2,
    convert_ply_to_glb,
    new_world_id,
    read_fg_bboxes,
    run_panorama as _adapter_run_panorama,
    run_scene as _adapter_run_scene,
)

MODEL_ID = os.environ.get("HUNYUANWORLD_MODEL_ID", "tencent/HunyuanWorld-1")
CACHE_DIR = os.environ.get("HUNYUANWORLD_CACHE_DIR", "./.cache/hunyuanworld")
UPSTREAM_DIR = os.environ.get("HUNYUANWORLD_UPSTREAM_DIR", "")
JOBS_DIR = os.environ.get("WORLDFORGE_JOBS_DIR", "./worldforge-jobs")


@dataclass
class PipelineConfig:
    model_id: str = MODEL_ID
    cache_dir: str = CACHE_DIR
    device: str = "cuda"  # "cuda" on the GPU worker; "cpu" only for smoke tests
    dtype: str = "bfloat16"
    quantize: bool = False  # upstream FP8 "lite" path: --fp8_gemm --fp8_attention
    enable_cache: bool = True  # upstream DeepCache: --cache
    panorama_width: int = 1920  # upstream demo fixes 1920x960; kept for record
    panorama_height: int = 1024
    max_steps: int = 50  # upstream demo fixes 50 steps; kept for record
    seed: int = 42
    labels_fg1: tuple[str, ...] = DEFAULT_LABELS_FG1
    labels_fg2: tuple[str, ...] = DEFAULT_LABELS_FG2
    classes: str = DEFAULT_CLASSES  # "outdoor" for POKÉBIO habitats
    upstream_dir: str = UPSTREAM_DIR
    jobs_dir: str = JOBS_DIR
    export_drc: bool = False  # Draco export needs the draco binary installed
    timeout_s: int = 1800  # per stage; a full world takes minutes


@dataclass
class PanoramaResult:
    panorama_id: str
    prompt: str
    image_path: str
    width: int = 1920
    height: int = 960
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
    """Lazy GPU stack check — raises a clear error without a GPU install."""
    if config.device != "cuda":
        return
    try:
        import torch
    except ImportError as exc:
        raise RuntimeError(
            "HunyuanWorld inference needs PyTorch 2.5.0+cu124 and the "
            "worldforge-service dependencies (see worldforge-service/"
            "requirements.txt). This environment has no GPU stack; use the "
            "local procedural provider instead.") from exc
    if not torch.cuda.is_available():
        raise RuntimeError("HunyuanWorld worker requested cuda but no "
                           "GPU is visible on this host.")


def _stage_dir(config: PipelineConfig, world_id: str) -> Path:
    out = Path(config.jobs_dir) / world_id
    out.mkdir(parents=True, exist_ok=True)
    return out


def generate_panorama(prompt: str, image_path: Optional[str] = None,
                      config: Optional[PipelineConfig] = None) -> PanoramaResult:
    """Stage 1 — upstream demo_panogen.py (text/image -> panorama.png)."""
    cfg = config or PipelineConfig()
    _require_torch(cfg)
    world_id = new_world_id()
    out_dir = _stage_dir(cfg, world_id)
    pano_path = _adapter_run_panorama(
        prompt, image_path=image_path, output_dir=out_dir, seed=cfg.seed,
        fp8=cfg.quantize, cache=cfg.enable_cache,
        upstream_dir=cfg.upstream_dir, timeout_s=cfg.timeout_s)
    return PanoramaResult(
        panorama_id=f"pano-{world_id[3:]}", prompt=prompt,
        image_path=str(pano_path), width=cfg.panorama_width,
        height=960, metadata={"world_id": world_id, "output_dir": str(out_dir),
                              "model": cfg.model_id, "quantize": cfg.quantize})


def generate_scene(panorama: PanoramaResult,
                   config: Optional[PipelineConfig] = None) -> SceneResult:
    """Stage 2 — upstream demo_scenegen.py (panorama -> PLY layers -> GLB)."""
    cfg = config or PipelineConfig()
    _require_torch(cfg)
    world_id = str(panorama.metadata.get("world_id") or new_world_id())
    out_dir = _stage_dir(cfg, world_id)
    ply_paths = _adapter_run_scene(
        panorama.image_path, output_dir=out_dir,
        labels_fg1=cfg.labels_fg1, labels_fg2=cfg.labels_fg2,
        classes=cfg.classes, seed=cfg.seed, fp8=cfg.quantize,
        cache=cfg.enable_cache, export_drc=cfg.export_drc,
        upstream_dir=cfg.upstream_dir, timeout_s=cfg.timeout_s)
    glb_path = convert_ply_to_glb(ply_paths, out_dir / "scene.glb")
    mesh_path = str(glb_path) if glb_path else str(ply_paths[0])
    return SceneResult(
        world_id=world_id, panorama_id=panorama.panorama_id,
        mesh_path=mesh_path,
        texture_paths=[panorama.image_path, *[str(p) for p in ply_paths]],
        metadata={"output_dir": str(out_dir), "model": cfg.model_id,
                  "quantize": cfg.quantize, "ply_layers": len(ply_paths),
                  "glb": bool(glb_path)},
        semantic_objects=read_fg_bboxes(out_dir))


def generate_world(prompt: str, image_path: Optional[str] = None,
                   config: Optional[PipelineConfig] = None) -> SceneResult:
    """Full two-stage run: panorama, then scene."""
    pano = generate_panorama(prompt, image_path=image_path, config=config)
    return generate_scene(pano, config=config)
