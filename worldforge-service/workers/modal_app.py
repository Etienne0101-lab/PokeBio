"""Modal deployment for HunyuanWorld-1.0 (RECOMMENDED hosted backend).

Defines a Modal GPU app: a Python-built image with the full upstream
stack, a GPU class that runs the two-stage pipeline, and an ASGI app
serving the shared worker job protocol (see workers/job_api.py) that
the POKÉBIO backend calls.

Deploy (from the repo root, after ``modal setup`` / ``modal token new``
and creating the secret — see docs/MODAL_DEPLOYMENT.md):

    modal deploy worldforge-service/workers/modal_app.py

GPU choice is a deploy-time environment variable (evaluated when this
module is imported by ``modal deploy``):

    WORLDFORGE_MODAL_GPU=A10G     # 24 GB, FP8 "lite" pipeline (default)
    WORLDFORGE_MODAL_GPU=A100-40GB  # 40 GB, full bf16 pipeline

The runner auto-enables FP8 when the attached GPU has < 32 GB VRAM,
so A10G/L4 always run the lite path. Costs (Modal list prices, billed
per second, $30/mo free credit on Starter): A10G ~$1.10/hr,
A100-40GB ~$2.10/hr. A full world takes minutes; expect roughly
$0.20-$0.50 per world inside the free credit.

Notes on the Modal 1.x API used here (verified against modal 1.7.0):
- ``@modal.asgi_app()`` serves a full FastAPI app (``web_endpoint`` is
  deprecated since 1.4 and raises in 1.4+ — do not use it).
- ``@app.cls`` takes ``gpu``, ``timeout``, ``scaledown_window``,
  ``volumes`` and ``secrets``. ``@modal.enter()`` runs once per
  container start; ``@modal.method()`` methods are invoked with
  ``.spawn()`` for async execution.
- Weights (~60-70 GB: FLUX.1-dev + FLUX.1-Fill-dev + LoRAs + MoGe +
  Grounding-DINO + ZIM) download once into the ``hunyuanworld-cache``
  Volume on first container start and are reused afterwards. The first
  1 TiB of Volume storage is free.
"""
from __future__ import annotations

import os
import sys

import modal

APP_NAME = "pokebio-worldforge"
VOLUME_NAME = "hunyuanworld-cache"
SECRET_NAME = "hunyuanworld-secrets"
CACHE_MOUNT = "/cache"
SERVICE_DIR = "/app/worldforge-service"

GPU = os.environ.get("WORLDFORGE_MODAL_GPU", "A10G")
TIMEOUT_S = int(os.environ.get("WORLDFORGE_MODAL_TIMEOUT_S", "1800"))

# Base image: CUDA 12.4 devel (nvcc present for any source builds) +
# Python 3.11 + the full upstream stack. (Modal's 2026.10 image builder
# dropped Python 3.10 — the upstream code is 3.10-era and runs on 3.11;
# the RunPod Dockerfile still uses 3.10, where no such restriction applies.)
# The upstream checkout, Real-ESRGAN and ZIM are installed at image build time; model weights
# download at first container start into the Volume (see load()).
IMAGE = (
    modal.Image.from_registry(
        "nvidia/cuda:12.4.1-cudnn-devel-ubuntu22.04", add_python="3.11")
    .apt_install("git", "cmake", "build-essential", "ninja-build", "clang",
                 "libgl1", "libglib2.0-0", "libsm6", "libxext6", "ffmpeg")
    .pip_install_from_requirements("worldforge-service/requirements.txt")
    .run_commands(
        "git clone --depth 1 https://github.com/Tencent-Hunyuan/HunyuanWorld-1.0.git "
        "/app/hunyuanworld-upstream",
        # Real-ESRGAN (super-resolution), per the upstream README.
        "git clone --depth 1 https://github.com/xinntao/Real-ESRGAN.git /tmp/Real-ESRGAN "
        "&& cd /tmp/Real-ESRGAN && pip install basicsr-fixed facexlib gfpgan "
        "-r requirements.txt && python setup.py develop",
        # ZIM segmentation (pip install) + ONNX checkpoints. ZIM's setup
        # requires unpinned `onnx`, and current onnx (>=1.18) requires
        # numpy>=2 — left alone it upgrades numpy off the pinned 1.24.1
        # (broke the build 2026-12-11: ultralytics caps numpy at 2.1.1).
        # Pin onnx==1.17.0 (last release supporting numpy 1.x) so numpy
        # stays at 1.24.1; onnxruntime-gpu is already in requirements.txt.
        "git clone --depth 1 https://github.com/naver-ai/ZIM.git /tmp/ZIM "
        "&& cd /tmp/ZIM && pip install --no-cache-dir -e . 'onnx==1.17.0' "
        "&& mkdir -p /app/hunyuanworld-upstream/ZIM/zim_vit_l_2092 "
        "&& python -c \"import urllib.request; "
        "base='https://huggingface.co/naver-iv/zim-anything-vitl/resolve/main/zim_vit_l_2092/'; "
        "[urllib.request.urlretrieve(base+n, '/app/hunyuanworld-upstream/ZIM/zim_vit_l_2092/'+n) "
        "for n in ('encoder.onnx','decoder.onnx')]\"",
    )
    .env({"PYTHONPATH": SERVICE_DIR,
          "HUNYUANWORLD_UPSTREAM_DIR": "/app/hunyuanworld-upstream",
          "HUNYUANWORLD_CACHE_DIR": f"{CACHE_MOUNT}/hunyuanworld",
          "WORLDFORGE_JOBS_DIR": f"{CACHE_MOUNT}/jobs",
          # Dec 11 2026: the FP8 panorama step OOM'd on the A10G (needed
          # 232 MiB more than the 22.08 GiB available; 1.01 GiB was
          # reserved-but-unallocated). expandable_segments lets PyTorch
          # reuse freed segments instead of fragmenting the allocator;
          # max_split_size_mb caps block splitting for the same reason.
          # Together they are the best shot at fitting the panorama on
          # the A10G (half the A100's hourly rate — Stephen's directive
          # 2026-12-11 is to minimize free-credit burn per world). Both
          # are harmless on the A100.
          "PYTORCH_CUDA_ALLOC_CONF":
              "expandable_segments:True,max_split_size_mb:64",
          # CUDA arch list for source-built extensions (pytorch3d below):
          # A100 sm_80, A10G sm_86, L4 sm_89. Set here so the build step
          # after this one (and the runtime) both see it.
          "TORCH_CUDA_ARCH_LIST": "8.0;8.6;8.9"})
    # flash-attn + xformers + sageattention: installed separately, AFTER
    # torch, with --no-build-isolation (see requirements.txt — their
    # setup.py files import torch at build time, so pip's build isolation
    # fails). Needs ninja (apt, above) + the arch list. flash-attn
    # compiles CUDA kernels here (~10-20 min); that is expected.
    # xformers/sageattention install as wheels when available.
    # Kept as its own step (before pytorch3d) so its layer caches
    # separately and a pytorch3d failure does not redo the kernel compile.
    .run_commands(
        "python -m pip install --no-cache-dir --no-build-isolation "
        "'flash-attn==2.7.4.post1' 'xformers==0.0.28.post2' "
        "'sageattention==1.0.6'")
    # pytorch3d: same treatment, separate step. Its build links with
    # clang++ (needs the `clang` apt package — failed 2026-12-11 without
    # it) plus ninja and the arch list.
    # NOTE: both steps must come BEFORE add_local_dir — Modal forbids
    # build steps after add_local_* (failed the deploy 2026-12-11).
    .run_commands(
        "python -m pip install --no-cache-dir --no-build-isolation "
        "'pytorch3d @ git+https://github.com/facebookresearch/pytorch3d.git'")
    # System libs for open3d (hy3dworld imports it at panorama time):
    # libEGL.so.1 was missing and the first test generation failed at
    # `import open3d` (2026-12-11). libxrender1/libgomp1 are the usual
    # next missing libs for open3d/opencv. Kept as a SEPARATE late step
    # (not added to the early apt_install) so this change does not
    # rebuild the heavy pip/flash-attn/pytorch3d layers above.
    .apt_install("libegl1", "libxrender1", "libgomp1")
    # Python deps the upstream install lists but requirements.txt lacks:
    # ZIM imports easydict without declaring it (next failure after the
    # libEGL fix, 2026-12-11); utils3d and bitsandbytes are in the same
    # upstream install list. Also a late step, for the same rebuild
    # reason as the apt_install above.
    # CRITICAL: utils3d/bitsandbytes declare an unpinned `torch`
    # dependency, so a bare install replaced the pinned torch 2.5.0+cu124
    # with the newest torch — and flash-attn (compiled against 2.5.0)
    # then failed to load with an undefined-symbol error (2026-12-11,
    # third test job). Pin torch==2.5.0+cu124 IN THIS SAME COMMAND so
    # the resolver keeps 2.5.0 and picks compatible versions of the
    # other three; the +cu124 wheel needs the torch extra index.
    .run_commands(
        "python -m pip install --no-cache-dir "
        "--extra-index-url https://download.pytorch.org/whl/cu124 "
        "'easydict==1.13' utils3d bitsandbytes 'torch==2.5.0+cu124'")
    # MoGe V2 compat: utils3d 1.3 drifted from the API MoGe V2 (pinned
    # b942f00b) was written against, in three places found by successive
    # test generations on 2026-12-11:
    #   1. `utils3d.np.icosahedron` renamed to `create_icosahedron_mesh`
    #      (died in get_panorama_cameras; drop-in alias, identical
    #      signature and (12,3)/(20,3) return shapes, probe-verified).
    #   2. `utils3d.pt.sliding_window_2d` renamed to `sliding_window`
    #      (used by MoGe's live depth refinement; drop-in alias).
    #   3. `utils3d.np.unproject_cv(uv, depth, intrinsics, ...)` now
    #      REQUIRES depth; MoGe's panorama code omits it to get
    #      unit-depth ray directions (died in split_panorama_image
    #      after the panorama completed). Shim: depth=None -> ones,
    #      matching MoGe's own explicit-ones call sites elsewhere.
    #   4. `utils3d.np.uv_to_pixel(uv, size, ...)` now takes a (height,
    #      width) size tuple; MoGe's panorama code passes width=/height=
    #      kwargs. Shim: accept width/height, build the size tuple.
    #   5. `utils3d.numpy.image_uv(width=, height=)` (hy3dworld's
    #      pano_depth_utils) was renamed to `uv_map(height, width)`.
    #      Shim: image_uv(width, height) -> uv_map(height, width)
    #      (both return pixel-center UV grids).
    #   6. utils3d 1.3's numpy transforms use `ndarray.mT` (NumPy 2.0+)
    #      in 4 places; the stack pins numpy==1.24.1 (ultralytics/onnx
    #      compat), where .mT does not exist. Caught by the build-time
    #      assertion below on the first shim deploy attempt — before
    #      any GPU job. Patch: .mT -> .swapaxes(-1, -2) in
    #      utils3d/numpy/*.py only (torch tensors support .mT natively).
    # A signature audit of every utils3d function MoGe and hy3dworld
    # call (2026-12-11, against the pinned utils3d 1.3 commit 3fab839)
    # found these are the only drifts in the live path.
    # Append the compat lines to the installed utils3d __init__ files so
    # EVERY Python process in the image sees them: the demo runs as a
    # subprocess, so a runtime shim in the worker would not reach it.
    # Bare assignments do NOT work here (tried 2026-12-11, v7): utils3d's
    # __init__ provides its names lazily via module __getattr__, so bare
    # names are not in scope during module execution — and the installed
    # hash-based __init__ .pyc meant the patched source was not what ran.
    # Hence: import-based lines, bytecode caches cleared, and build-time
    # assertions in a fresh interpreter (below) so a broken shim fails
    # the deploy instead of a GPU job. Idempotent: only appends when the
    # marker is absent. Late step so it does not rebuild heavy layers.
    .run_commands(
        "python - <<'PYEOF'\n"
        "import pathlib, shutil\n"
        "import utils3d.numpy as _unp\n"
        "import utils3d.torch as _upt\n"
        "p = pathlib.Path(_unp.__file__)\n"
        "s = p.read_text()\n"
        "line = 'from .mesh import create_icosahedron_mesh as icosahedron'\n"
        "if line not in s:\n"
        "    s += '\\n# MoGe V2 compat: utils3d 1.3 renamed icosahedron\\n' + line + '\\n'\n"
        "shim = (\n"
        "    '\\n# MoGe V2 compat shims (utils3d 1.3 API drift):\\n'\n"
        "    '# unproject_cv requires depth (MoGe omits it for ray directions);\\n'\n"
        "    '# uv_to_pixel takes a size tuple (MoGe passes width/height);\\n'\n"
        "    '# image_uv was renamed to uv_map (hy3dworld still calls it).\\n'\n"
        "    'import numpy as _np\\n'\n"
        "    'from .transforms import unproject_cv as _unproject_cv_orig\\n'\n"
        "    'from .transforms import uv_to_pixel as _uv_to_pixel_orig\\n'\n"
        "    'from .maps import uv_map as _uv_map\\n'\n"
        "    'def unproject_cv(uv, depth=None, intrinsics=None, extrinsics=None):\\n'\n"
        "    '    if depth is None:\\n'\n"
        "    '        depth = _np.ones(uv.shape[:-1], dtype=uv.dtype)\\n'\n"
        "    '    return _unproject_cv_orig(uv, depth, intrinsics, extrinsics)\\n'\n"
        "    'def uv_to_pixel(uv, size=None, width=None, height=None, pixel_convention=\"integer-center\"):\\n'\n"
        "    '    if size is None:\\n'\n"
        "    '        size = (height, width)\\n'\n"
        "    '    return _uv_to_pixel_orig(uv, size, pixel_convention)\\n'\n"
        "    'def image_uv(width=None, height=None):\\n'\n"
        "    '    return _uv_map(height, width)\\n'\n"
        ")\n"
        "if '_unproject_cv_orig' not in s:\n"
        "    s += shim\n"
        "p.write_text(s)\n"
        "# utils3d 1.3 numpy transforms use ndarray.mT (NumPy 2.0+);\n"
        "# the stack pins numpy 1.24.1. Rewrite to swapaxes (equivalent).\n"
        "for _f in p.parent.glob('*.py'):\n"
        "    _src = _f.read_text()\n"
        "    if '.mT' in _src:\n"
        "        _f.write_text(_src.replace('.mT', '.swapaxes(-1, -2)'))\n"
        "        print('patched .mT in', _f.name)\n"
        "q = pathlib.Path(_upt.__file__)\n"
        "t = q.read_text()\n"
        "line2 = 'from .utils import sliding_window as sliding_window_2d'\n"
        "if line2 not in t:\n"
        "    q.write_text(t + '\\n# MoGe V2 compat: utils3d 1.3 renamed sliding_window_2d\\n' + line2 + '\\n')\n"
        "for _mod in (_unp, _upt):\n"
        "    shutil.rmtree(pathlib.Path(_mod.__file__).parent / '__pycache__', ignore_errors=True)\n"
        "print('utils3d MoGe-compat shims applied')\n"
        "PYEOF",
        # Build-time proof, in a fresh interpreter (what the demo
        # subprocess will see): fail the deploy, not a GPU job.
        "python -c \"import numpy as np, utils3d; "
        "assert hasattr(utils3d.np, 'icosahedron'), 'icosahedron alias missing'; "
        "assert hasattr(utils3d.pt, 'sliding_window_2d'), 'sliding_window_2d alias missing'; "
        "uv = np.full((1, 1, 2), 0.5, dtype=np.float32); "
        "out = utils3d.np.unproject_cv(uv, intrinsics=np.eye(3, dtype=np.float32)); "
        "assert out.shape == (1, 1, 3), out.shape; "
        "puv, pd = utils3d.np.project_cv(np.array([[[0., 0., 1.]]], dtype=np.float32), "
        "intrinsics=np.eye(3, dtype=np.float32)); "
        "assert puv.shape == (1, 1, 2) and pd.shape == (1, 1), (puv.shape, pd.shape); "
        "px = utils3d.np.uv_to_pixel(uv, width=100, height=50); "
        "assert px.shape == (1, 1, 2), px.shape; "
        "grid = utils3d.numpy.image_uv(width=4, height=2); "
        "assert grid.shape == (2, 4, 2), grid.shape; "
        "print('utils3d shims verified')\"",
    )
    # workdir BEFORE add_local_dir: Modal rejects ANY layer (even WORKDIR)
    # after add_local_* — it raises "tried to run a build step after
    # using image.add_local_*" when the next layer loads. add_local_dir
    # must be the literally last call in the chain (failed 2026-12-11).
    .workdir(SERVICE_DIR)
    .add_local_dir("worldforge-service", remote_path=SERVICE_DIR)
)

APP = modal.App(APP_NAME)
CACHE_VOLUME = modal.Volume.from_name(VOLUME_NAME, create_if_missing=True)
SECRETS = [modal.Secret.from_name(SECRET_NAME)]


# scaledown_window=60 (was 600): Stephen's directive 2026-12-11 is to
# minimize free-credit burn per world. A warm GPU container bills per
# second while idle, so a 10-minute window wastes up to ~$0.32 (A100)
# after every sparse job; 60 s keeps back-to-back worlds warm while
# cutting idle billing ~10x. The next sparse world pays a cold start
# (weights are already in the Volume, so it is a load, not a download).
@APP.cls(gpu=GPU, timeout=TIMEOUT_S, scaledown_window=60, image=IMAGE,
         volumes={CACHE_MOUNT: CACHE_VOLUME}, secrets=SECRETS)
class HunyuanWorldWorker:
    @modal.enter()
    def load(self):
        """First container start: make sure the weights are in the Volume.

        Downloads are ~60-70 GB the first time (FLUX.1-dev + Fill-dev are
        gated on Hugging Face: the account behind HF_TOKEN must have
        accepted their licences). Later starts reuse the Volume.
        """
        from hunyuanworld.upstream_adapter import download_weights
        download_weights()
        os.makedirs(f"{CACHE_MOUNT}/jobs", exist_ok=True)

    @modal.method()
    def run_stage(self, stage: str, job: dict) -> dict:
        """Run one pipeline stage on the GPU. Progress is written to the
        shared job store (a Volume file), so the ASGI app can poll it.

        The worker marks the job's terminal state itself (running at
        start, ready/failed at end): the ASGI container has a 60 s
        timeout and dies long before a minutes-long GPU stage finishes,
        so the API-side bookkeeping in job_api._run can never record
        the outcome — the first test job (2026-12-11) stayed "queued"
        forever after the GPU call failed, with nothing to report it.

        Volume sync is explicit (diagnosed 2026-12-11 after the first
        successful generation still showed "queued"): each container
        mounts its own Volume snapshot. The API commits after creating
        the job file; the worker reloads before reading it (otherwise
        JobStore.update finds no file and silently no-ops) and commits
        after every state update so the API can see it.
        """
        sys.path.insert(0, SERVICE_DIR)
        from workers.job_api import JobStore, make_runner

        def _sync(fn):
            try:
                fn()
            except Exception:  # noqa: BLE001 - sync must not kill a job
                pass

        _sync(CACHE_VOLUME.commit)   # flush anything from a previous job
        _sync(CACHE_VOLUME.reload)   # see the API-created job file
        store = JobStore(f"{CACHE_MOUNT}/jobs")
        base_url = os.environ.get("WORLDFORGE_WORKER_PUBLIC_URL", "")
        runner = make_runner(f"{CACHE_MOUNT}/jobs", base_url=base_url)

        def _progress(frac: float, status: str):
            store.update(job["job_id"], progress=frac, status=status)

        store.update(job["job_id"], status="running", progress=0.05)
        _sync(CACHE_VOLUME.commit)
        try:
            result = runner(stage, job, _progress)
        except Exception as exc:  # noqa: BLE001 - recorded in the job store
            store.update(job["job_id"], status="failed", error=str(exc))
            _sync(CACHE_VOLUME.commit)
            raise
        store.update(job["job_id"], status="ready", progress=1.0,
                     world_id=result.get("world_id"), result=result)
        _sync(CACHE_VOLUME.commit)
        return result


@APP.function(image=IMAGE, timeout=60, volumes={CACHE_MOUNT: CACHE_VOLUME},
              secrets=SECRETS)
@modal.asgi_app()
def api():
    """Public HTTP surface: the shared worker job protocol.

    GPU work is dispatched with .spawn() to HunyuanWorldWorker; this
    function only enqueues and polls, so it needs no GPU itself.
    Asset URLs are relative (base_url unset) — the POKÉBIO backend joins
    them against MODAL_ENDPOINT_URL, which it already knows.
    """
    sys.path.insert(0, SERVICE_DIR)
    from workers.job_api import JobStore, build_app, make_runner

    store = JobStore(f"{CACHE_MOUNT}/jobs")
    base_url = os.environ.get("WORLDFORGE_WORKER_PUBLIC_URL", "")

    def dispatch(stage: str, job: dict, progress) -> dict:
        call = HunyuanWorldWorker().run_stage.spawn(stage, job)
        return call.get()

    def _sync_write():
        # Commit so the worker container's snapshot includes the job file.
        try:
            CACHE_VOLUME.commit()
        except Exception:  # noqa: BLE001 - best effort; reads also reload
            pass

    def _sync_read():
        # Reload so reads see the worker's committed state updates
        # instead of this container's mount-time snapshot.
        try:
            CACHE_VOLUME.reload()
        except Exception:  # noqa: BLE001 - uncommitted local writes; serve local view
            pass

    return build_app(store, dispatch, f"{CACHE_MOUNT}/jobs",
                     base_url=base_url,
                     worker_token=os.environ.get("WORLDFORGE_WORKER_TOKEN", ""),
                     sync_write=_sync_write, sync_read=_sync_read)


# `modal deploy` looks up a lowercase `app` in this module.
app = APP
