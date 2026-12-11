"""Bridge to the real upstream HunyuanWorld-1.0 code (Tencent-Hunyuan/HunyuanWorld-1.0).

Ground truth (read from the upstream repo, Dec 2026):
- The upstream package is ``hy3dworld`` with ``Text2PanoramaPipelines``,
  ``Image2PanoramaPipelines``, ``LayerDecomposition``, ``WorldComposer``
  and ``process_file``. There are NO ``hunyuanworld.panogen.run_panogen`` /
  ``hunyuanworld.scenegen.run_scenegen`` functions — the entry points are
  the CLI scripts ``demo_panogen.py`` and ``demo_scenegen.py``.
- Stage 1 (panogen) loads FLUX.1-dev (text) or FLUX.1-Fill-dev (image)
  plus the ``tencent/HunyuanWorld-1`` LoRA subfolder, and writes a
  1920x960 ``panorama.png`` (50 diffusion steps, guidance 30).
- Stage 2 (scenegen) loads Real-ESRGAN (x2 SR), ZIM vit_l segmentation
  (ONNX checkpoints, hardcoded relative path ``./ZIM/zim_vit_l_2092``),
  Grounding-DINO-tiny, FLUX.1-Fill-dev + PanoInpaint-Scene/Sky LoRAs and
  a MoGe depth model (``Ruicheng/moge-vitl``), and writes
  ``mesh_layer{0,1,2}.ply`` (Open3D) plus ``fg1.json`` / ``fg2.json``
  foreground bounding boxes. It does NOT emit GLB — conversion is ours.
- ``--fp8_gemm`` / ``--fp8_attention`` (AngelSlim) is the "lite" path:
  full pipeline needs ~32 GB VRAM, FP8 needs <17 GB (RTX 4090 class).

This adapter therefore drives the upstream demo CLIs as subprocesses
(with cwd = the upstream checkout, so its relative paths resolve) and
converts the PLY layers to a single GLB with trimesh. Nothing here
imports torch: the heavy stack lives only in the subprocess.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any, Optional

# Gated on Hugging Face: accept the licence on each model page, then use a
# read token. FLUX.1-dev / Fill-dev are under the FLUX.1 [dev]
# Non-Commercial License — weights may not be used commercially.
GATED_REPOS = (
    "black-forest-labs/FLUX.1-dev",
    "black-forest-labs/FLUX.1-Fill-dev",
)
WEIGHT_REPOS = GATED_REPOS + (
    "tencent/HunyuanWorld-1",
    "IDEA-Research/grounding-dino-tiny",
    "Ruicheng/moge-vitl",
)

ZIM_ENCODER_URL = ("https://huggingface.co/naver-iv/zim-anything-vitl/resolve/main/"
                   "zim_vit_l_2092/encoder.onnx")
ZIM_DECODER_URL = ("https://huggingface.co/naver-iv/zim-anything-vitl/resolve/main/"
                   "zim_vit_l_2092/decoder.onnx")

DEFAULT_LABELS_FG1 = ("trees", "stones")
DEFAULT_LABELS_FG2 = ("mountains",)
DEFAULT_CLASSES = "outdoor"


def find_upstream_dir(explicit: str = "") -> Path:
    """Locate the Tencent-Hunyuan/HunyuanWorld-1.0 checkout."""
    candidates = []
    if explicit:
        candidates.append(Path(explicit))
    env = os.environ.get("HUNYUANWORLD_UPSTREAM_DIR", "")
    if env:
        candidates.append(Path(env))
    candidates += [
        Path("/app/hunyuanworld-upstream"),
        Path.cwd() / "HunyuanWorld-1.0",
        Path(__file__).resolve().parent.parent.parent / "HunyuanWorld-1.0",
    ]
    for cand in candidates:
        if (cand / "demo_panogen.py").exists() and (cand / "demo_scenegen.py").exists():
            return cand
    raise RuntimeError(
        "HunyuanWorld upstream checkout not found. Clone it first:\n"
        "  git clone https://github.com/Tencent-Hunyuan/HunyuanWorld-1.0.git\n"
        "and set HUNYUANWORLD_UPSTREAM_DIR to the checkout (or place it at "
        "/app/hunyuanworld-upstream). The demo modules are not vendored in "
        "this repo; see worldforge-service/README.md.")


def zim_dir(upstream_dir: Path) -> Path:
    """ZIM checkpoints live at a hardcoded relative path in upstream code."""
    return upstream_dir / "ZIM" / "zim_vit_l_2092"


def ensure_zim_checkpoints(upstream_dir: Path) -> Path:
    """Download the ZIM vit_l ONNX checkpoints if they are not present."""
    import urllib.request

    target = zim_dir(upstream_dir)
    target.mkdir(parents=True, exist_ok=True)
    for name, url in (("encoder.onnx", ZIM_ENCODER_URL),
                      ("decoder.onnx", ZIM_DECODER_URL)):
        dest = target / name
        if dest.exists() and dest.stat().st_size > 0:
            continue
        print(f"Downloading ZIM {name} ...")
        urllib.request.urlretrieve(url, dest)
    return target


def ensure_upstream(upstream_dir: str = "") -> Path:
    """Locate the checkout and make sure ZIM checkpoints are present."""
    path = find_upstream_dir(upstream_dir)
    ensure_zim_checkpoints(path)
    return path


def download_weights(cache_dir: str = "", token: str = "") -> None:
    """Pre-download all model weights into the HF cache.

    FLUX.1-dev / FLUX.1-Fill-dev are gated: the Hugging Face account must
    have accepted their licences and HF_TOKEN must be set, otherwise the
    download fails with 401. Raises a RuntimeError naming the gated repos.
    """
    from huggingface_hub import snapshot_download

    token = token or os.environ.get("HF_TOKEN", "")
    cache = cache_dir or os.environ.get("HUNYUANWORLD_CACHE_DIR", "")
    kwargs: dict[str, Any] = {"token": token or None}
    if cache:
        kwargs["cache_dir"] = cache
    for repo in WEIGHT_REPOS:
        try:
            snapshot_download(repo_id=repo, **kwargs)
        except Exception as exc:  # noqa: BLE001 - re-raise with guidance
            gated = " (gated repo — accept its licence on huggingface.co "\
                    "and set HF_TOKEN)" if repo in GATED_REPOS else ""
            raise RuntimeError(
                f"Failed to download weights for {repo}{gated}: {exc}") from exc


def _run_demo(script: str, argv: list[str], upstream_dir: Path,
              timeout_s: int) -> str:
    """Run one upstream demo CLI; return combined output (raises on failure)."""
    env = dict(os.environ)
    env.setdefault("PYTHONUNBUFFERED", "1")
    env.setdefault("CUDA_VISIBLE_DEVICES", "0")
    cmd = [sys.executable, str(upstream_dir / script), *argv]
    try:
        proc = subprocess.run(cmd, cwd=str(upstream_dir), env=env,
                              capture_output=True, text=True,
                              timeout=timeout_s)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(
            f"{script} timed out after {timeout_s}s (a full world takes "
            f"minutes; raise the timeout, it is not a crash)") from exc
    tail = "\n".join((proc.stdout + proc.stderr).splitlines()[-40:])
    if proc.returncode != 0:
        raise RuntimeError(f"{script} failed (exit {proc.returncode}):\n{tail}")
    return tail


def run_panorama(prompt: str, image_path: Optional[str] = None,
                 output_dir: str | Path = "output_panorama", seed: int = 42,
                 fp8: bool = False, cache: bool = False,
                 upstream_dir: str = "", timeout_s: int = 1800) -> Path:
    """Stage 1 — upstream demo_panogen.py. Returns the panorama.png path."""
    upstream = find_upstream_dir(upstream_dir)
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    argv = ["--prompt", prompt, "--seed", str(seed),
            "--output_path", str(out)]
    if image_path:
        argv += ["--image_path", str(image_path)]
    if fp8:
        argv += ["--fp8_gemm", "--fp8_attention"]
    if cache:
        argv += ["--cache"]
    _run_demo("demo_panogen.py", argv, upstream, timeout_s)
    pano = out / "panorama.png"
    if not pano.exists():
        raise RuntimeError(f"demo_panogen.py finished but {pano} is missing")
    return pano


def run_scene(panorama_path: str | Path, output_dir: str | Path,
              labels_fg1: tuple[str, ...] = DEFAULT_LABELS_FG1,
              labels_fg2: tuple[str, ...] = DEFAULT_LABELS_FG2,
              classes: str = DEFAULT_CLASSES, seed: int = 42,
              fp8: bool = False, cache: bool = False, export_drc: bool = False,
              upstream_dir: str = "", timeout_s: int = 1800) -> list[Path]:
    """Stage 2 — upstream demo_scenegen.py. Returns mesh_layer*.ply paths."""
    upstream = ensure_upstream(upstream_dir)
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    argv = ["--image_path", str(panorama_path),
            "--labels_fg1", *labels_fg1,
            "--labels_fg2", *labels_fg2,
            "--classes", classes, "--seed", str(seed),
            "--output_path", str(out)]
    if fp8:
        argv += ["--fp8_gemm", "--fp8_attention"]
    if cache:
        argv += ["--cache"]
    if export_drc:
        argv += ["--export_drc", "True"]
    _run_demo("demo_scenegen.py", argv, upstream, timeout_s)
    meshes = sorted(out.glob("mesh_layer*.ply"))
    if not meshes:
        raise RuntimeError(f"demo_scenegen.py finished but no mesh_layer*.ply "
                           f"in {out}")
    return meshes


def read_fg_bboxes(output_dir: str | Path) -> list[dict[str, Any]]:
    """Foreground bounding boxes (label/score/bbox) written by scenegen.

    These are 2D panorama coordinates, not 3D positions: POKÉBIO's
    /analyze step (or a later mesh-derived placement pass) turns them into
    world entities. They are still useful as a semantic inventory.
    """
    out = Path(output_dir)
    objects: list[dict[str, Any]] = []
    for layer, name in ((0, "fg1.json"), (1, "fg2.json")):
        path = out / name
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text())
        except Exception:
            continue
        for box in data.get("bboxes", []):
            objects.append({"label": box.get("label"), "bbox": box.get("bbox"),
                            "score": box.get("score"), "layer": layer})
    return objects


def convert_ply_to_glb(ply_paths: list[Path], output_path: str | Path) -> Optional[Path]:
    """Merge the PLY layers into one GLB (trimesh). None if trimesh absent."""
    try:
        import trimesh
    except ImportError:
        return None
    scene = trimesh.Scene()
    for i, ply in enumerate(ply_paths):
        mesh = trimesh.load(str(ply), force="mesh")
        scene.add_geometry(mesh, geom_name=f"layer{i}")
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    scene.export(str(out))
    return out


def new_world_id() -> str:
    return f"hw-{uuid.uuid4().hex[:12]}"
