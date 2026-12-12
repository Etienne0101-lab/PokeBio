# WorldForge generation service — GPU worker (HunyuanWorld-1.0).
# Python 3.10 + PyTorch 2.5.0+cu124 per the upstream repository.
#
# Build (from the repo root; the build context is the repo root):
#   docker build -t <registry>/pokebio-worldforge:1.0 -f worldforge-service/Dockerfile .
# The image is large (CUDA devel + torch + the full upstream stack,
# ~15-20 GB) and the first build takes 30-60 minutes, mostly the
# pytorch3d source build and the pip install. That is expected.
#
# The upstream HunyuanWorld-1.0 code is cloned at build time into
# /app/hunyuanworld-upstream (it is NOT vendored in this repo). Model
# weights (~60-70 GB) are NOT baked into the image: they download on
# first container start into /cache (attach a RunPod network volume
# there, or a Modal Volume) using HF_TOKEN.
#
# Runtime is selected with WORLDFORGE_RUNTIME (see entrypoint.py):
#   runpod (default) — RunPod Serverless worker
#   space            — HF Space (uvicorn + Gradio on $PORT)
#   smoke            — import/config check only, no GPU
FROM nvidia/cuda:12.4.1-cudnn-devel-ubuntu22.04

ENV PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive \
    HUNYUANWORLD_CACHE_DIR=/cache/hunyuanworld \
    HUNYUANWORLD_UPSTREAM_DIR=/app/hunyuanworld-upstream \
    WORLDFORGE_JOBS_DIR=/cache/jobs \
    HF_HOME=/cache/huggingface \
    PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True,max_split_size_mb:64

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3.10 python3.10-venv python3-pip git cmake build-essential ninja-build clang \
    libgl1 libglib2.0-0 libsm6 libxext6 ffmpeg \
    libegl1 libxrender1 libgomp1 \
    && rm -rf /var/lib/apt/lists/*
# libegl1/libxrender1/libgomp1: open3d (imported by hy3dworld at panorama
# time) needs libEGL.so.1 — the first Modal test generation failed on
# `import open3d` without it (2026-12-11).

WORKDIR /app
COPY worldforge-service/requirements.txt ./requirements.txt
RUN python3.10 -m pip install --no-cache-dir -r requirements.txt
# flash-attn, xformers, sageattention first (own layer, so a pytorch3d
# failure does not redo the ~10-20 min flash-attn kernel compile), then
# pytorch3d (needs clang++ to link — same failure as the Modal image,
# 2026-12-11; clang is in the apt list above).
RUN TORCH_CUDA_ARCH_LIST="8.0;8.6;8.9" python3.10 -m pip install --no-cache-dir \
    --no-build-isolation 'flash-attn==2.7.4.post1' 'xformers==0.0.28.post2' \
    'sageattention==1.0.6'
RUN TORCH_CUDA_ARCH_LIST="8.0;8.6;8.9" python3.10 -m pip install --no-cache-dir \
    --no-build-isolation \
    'pytorch3d @ git+https://github.com/facebookresearch/pytorch3d.git'

# easydict (imported by ZIM without being declared), utils3d and
# bitsandbytes are in the upstream install list but not in
# requirements.txt — the same gap that failed the first Modal test
# generations (2026-12-11). Pin torch==2.5.0+cu124 in the same command:
# utils3d/bitsandbytes declare an unpinned torch dependency, and a bare
# install replaced the pinned 2.5.0 with the newest torch, breaking the
# flash-attn extension compiled against 2.5.0 (undefined-symbol error).
RUN python3.10 -m pip install --no-cache-dir \
    --extra-index-url https://download.pytorch.org/whl/cu124 \
    'easydict==1.13' utils3d bitsandbytes 'torch==2.5.0+cu124'

# MoGe V2 compat: utils3d 1.3 drifted from the API MoGe V2 (pinned
# b942f00b) was written against, in five places found by successive
# test generations + a signature audit on 2026-12-11: (1)
# `utils3d.np.icosahedron` renamed to `create_icosahedron_mesh`
# (drop-in alias); (2) `utils3d.pt.sliding_window_2d` renamed to
# `sliding_window` (drop-in alias, used by MoGe's live depth
# refinement); (3) `utils3d.np.unproject_cv(uv, depth, intrinsics, ...)`
# now REQUIRES depth, which MoGe's panorama code omits to get
# unit-depth ray directions (shim: depth=None -> ones, matching MoGe's
# own explicit-ones call sites); (4) `utils3d.np.uv_to_pixel` now takes
# a (height, width) size tuple, MoGe passes width=/height= kwargs
# (shim builds the tuple); (5) `utils3d.numpy.image_uv(width=, height=)`
# (hy3dworld) renamed to `uv_map(height, width)` (shim forwards);
# (6) utils3d 1.3's numpy transforms use `ndarray.mT` (NumPy 2.0+) in
# 4 places, but the stack pins numpy==1.24.1 (patch: .mT ->
# .swapaxes(-1, -2) in utils3d/numpy/*.py only; torch tensors support
# .mT natively). A signature audit of every utils3d function MoGe and
# hy3dworld call (against the pinned utils3d 1.3 commit 3fab839) found
# these are the only drifts in the live path.
# Append the compat lines to the installed utils3d __init__ files so
# every Python process in the image sees them (the demo runs as a
# subprocess, so a runtime shim in the worker would not reach it).
# Bare assignments do not work: utils3d's __init__ provides its names
# lazily via module __getattr__, so bare names are not in scope during
# module execution, and the installed hash-based __init__ .pyc meant
# patched source was not what ran (Modal v7, 2026-12-11). Hence
# import-based lines, bytecode caches cleared, and build-time
# assertions in a fresh interpreter so a broken shim fails the build,
# not a GPU job. Idempotent: only appends when the marker is absent.
RUN python3.10 - <<'PYEOF'
import pathlib, shutil
import utils3d.numpy as _unp
import utils3d.torch as _upt
p = pathlib.Path(_unp.__file__)
s = p.read_text()
line = 'from .mesh import create_icosahedron_mesh as icosahedron'
if line not in s:
    s += '\n# MoGe V2 compat: utils3d 1.3 renamed icosahedron\n' + line + '\n'
shim = (
    '\n# MoGe V2 compat shims (utils3d 1.3 API drift):\n'
    '# unproject_cv requires depth (MoGe omits it for ray directions);\n'
    '# uv_to_pixel takes a size tuple (MoGe passes width/height);\n'
    '# image_uv was renamed to uv_map (hy3dworld still calls it).\n'
    'import numpy as _np\n'
    'from .transforms import unproject_cv as _unproject_cv_orig\n'
    'from .transforms import uv_to_pixel as _uv_to_pixel_orig\n'
    'from .maps import uv_map as _uv_map\n'
    'def unproject_cv(uv, depth=None, intrinsics=None, extrinsics=None):\n'
    '    if depth is None:\n'
    '        depth = _np.ones(uv.shape[:-1], dtype=uv.dtype)\n'
    '    return _unproject_cv_orig(uv, depth, intrinsics, extrinsics)\n'
    'def uv_to_pixel(uv, size=None, width=None, height=None, pixel_convention="integer-center"):\n'
    '    if size is None:\n'
    '        size = (height, width)\n'
    '    return _uv_to_pixel_orig(uv, size, pixel_convention)\n'
    'def image_uv(width=None, height=None):\n'
    '    return _uv_map(height, width)\n'
)
if '_unproject_cv_orig' not in s:
    s += shim
p.write_text(s)
# utils3d 1.3 numpy transforms use ndarray.mT (NumPy 2.0+);
# the stack pins numpy 1.24.1. Rewrite to swapaxes (equivalent).
for _f in p.parent.glob('*.py'):
    _src = _f.read_text()
    if '.mT' in _src:
        _f.write_text(_src.replace('.mT', '.swapaxes(-1, -2)'))
        print('patched .mT in', _f.name)
q = pathlib.Path(_upt.__file__)
t = q.read_text()
line2 = 'from .utils import sliding_window as sliding_window_2d'
if line2 not in t:
    q.write_text(t + '\n# MoGe V2 compat: utils3d 1.3 renamed sliding_window_2d\n' + line2 + '\n')
for _mod in (_unp, _upt):
    shutil.rmtree(pathlib.Path(_mod.__file__).parent / '__pycache__', ignore_errors=True)
print('utils3d MoGe-compat shims applied')
PYEOF
RUN python3.10 -c "import numpy as np, utils3d; assert hasattr(utils3d.np, 'icosahedron'), 'icosahedron alias missing'; assert hasattr(utils3d.pt, 'sliding_window_2d'), 'sliding_window_2d alias missing'; uv = np.full((1, 1, 2), 0.5, dtype=np.float32); out = utils3d.np.unproject_cv(uv, intrinsics=np.eye(3, dtype=np.float32)); assert out.shape == (1, 1, 3), out.shape; puv, pd = utils3d.np.project_cv(np.array([[[0., 0., 1.]]], dtype=np.float32), intrinsics=np.eye(3, dtype=np.float32)); assert puv.shape == (1, 1, 2) and pd.shape == (1, 1), (puv.shape, pd.shape); px = utils3d.np.uv_to_pixel(uv, width=100, height=50); assert px.shape == (1, 1, 2), px.shape; grid = utils3d.numpy.image_uv(width=4, height=2); assert grid.shape == (2, 4, 2), grid.shape; print('utils3d shims verified')"

# Upstream HunyuanWorld-1.0 checkout (demo scripts + hy3dworld package).
RUN git clone --depth 1 https://github.com/Tencent-Hunyuan/HunyuanWorld-1.0.git \
    /app/hunyuanworld-upstream

# Real-ESRGAN (super-resolution), per the upstream README.
RUN git clone --depth 1 https://github.com/xinntao/Real-ESRGAN.git /tmp/Real-ESRGAN \
    && cd /tmp/Real-ESRGAN \
    && python3.10 -m pip install --no-cache-dir basicsr-fixed facexlib gfpgan \
        -r requirements.txt \
    && python3.10 setup.py develop

# ZIM segmentation: pip install + ONNX checkpoints into the path the
# upstream code hardcodes (./ZIM/zim_vit_l_2092 relative to the checkout).
# ZIM requires unpinned `onnx`; current onnx (>=1.18) needs numpy>=2 and
# would upgrade numpy off the pinned 1.24.1 (same failure as the Modal
# image, 2026-12-11). Pin onnx==1.17.0, last release supporting numpy 1.x.
RUN git clone --depth 1 https://github.com/naver-ai/ZIM.git /tmp/ZIM \
    && cd /tmp/ZIM && python3.10 -m pip install --no-cache-dir -e . 'onnx==1.17.0' \
    && mkdir -p /app/hunyuanworld-upstream/ZIM/zim_vit_l_2092 \
    && python3.10 -c "import urllib.request; \
        base='https://huggingface.co/naver-iv/zim-anything-vitl/resolve/main/zim_vit_l_2092/'; \
        [urllib.request.urlretrieve(base+n, '/app/hunyuanworld-upstream/ZIM/zim_vit_l_2092/'+n) \
         for n in ('encoder.onnx','decoder.onnx')]"

# Draco mesh compression is optional (only for --export_drc). Uncomment
# to build it (~10 min); the default pipeline exports GLB via trimesh.
# RUN git clone --depth 1 https://github.com/google/draco.git /tmp/draco \
#     && mkdir -p /tmp/draco/build && cd /tmp/draco/build \
#     && cmake .. && make -j$(nproc) && make install

COPY worldforge-service/ ./worldforge-service/
WORKDIR /app/worldforge-service
ENV PYTHONPATH=/app/worldforge-service

# Default runtime is RunPod Serverless; override WORLDFORGE_RUNTIME
# for HF Spaces (space) or import checks (smoke).
CMD ["python", "entrypoint.py"]
