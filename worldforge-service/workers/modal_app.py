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
# Python 3.10 + the full upstream stack. The upstream checkout,
# Real-ESRGAN and ZIM are installed at image build time; model weights
# download at first container start into the Volume (see load()).
IMAGE = (
    modal.Image.from_registry(
        "nvidia/cuda:12.4.1-cudnn-devel-ubuntu22.04", add_python="3.10")
    .apt_install("git", "cmake", "build-essential", "libgl1", "libglib2.0-0",
                 "libsm6", "libxext6", "ffmpeg")
    .pip_install_from_requirements("worldforge-service/requirements.txt")
    .run_commands(
        "git clone --depth 1 https://github.com/Tencent-Hunyuan/HunyuanWorld-1.0.git "
        "/app/hunyuanworld-upstream",
        # Real-ESRGAN (super-resolution), per the upstream README.
        "git clone --depth 1 https://github.com/xinntao/Real-ESRGAN.git /tmp/Real-ESRGAN "
        "&& cd /tmp/Real-ESRGAN && pip install basicsr-fixed facexlib gfpgan "
        "-r requirements.txt && python setup.py develop",
        # ZIM segmentation (pip install) + ONNX checkpoints.
        "git clone --depth 1 https://github.com/naver-ai/ZIM.git /tmp/ZIM "
        "&& cd /tmp/ZIM && pip install -e . "
        "&& mkdir -p /app/hunyuanworld-upstream/ZIM/zim_vit_l_2092 "
        "&& python -c \"import urllib.request; "
        "base='https://huggingface.co/naver-iv/zim-anything-vitl/resolve/main/zim_vit_l_2092/'; "
        "[urllib.request.urlretrieve(base+n, '/app/hunyuanworld-upstream/ZIM/zim_vit_l_2092/'+n) "
        "for n in ('encoder.onnx','decoder.onnx')]\"",
    )
    .add_local_dir("worldforge-service", remote_path=SERVICE_DIR)
    .env({"PYTHONPATH": SERVICE_DIR,
          "HUNYUANWORLD_UPSTREAM_DIR": "/app/hunyuanworld-upstream",
          "HUNYUANWORLD_CACHE_DIR": f"{CACHE_MOUNT}/hunyuanworld",
          "WORLDFORGE_JOBS_DIR": f"{CACHE_MOUNT}/jobs"})
    .workdir(SERVICE_DIR)
)

APP = modal.App(APP_NAME)
CACHE_VOLUME = modal.Volume.from_name(VOLUME_NAME, create_if_missing=True)
SECRETS = [modal.Secret.from_name(SECRET_NAME)]


@APP.cls(gpu=GPU, timeout=TIMEOUT_S, scaledown_window=600, image=IMAGE,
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
        shared job store (a Volume file), so the ASGI app can poll it."""
        sys.path.insert(0, SERVICE_DIR)
        from workers.job_api import JobStore, make_runner
        store = JobStore(f"{CACHE_MOUNT}/jobs")
        base_url = os.environ.get("WORLDFORGE_WORKER_PUBLIC_URL", "")
        runner = make_runner(f"{CACHE_MOUNT}/jobs", base_url=base_url)

        def _progress(frac: float, status: str):
            store.update(job["job_id"], progress=frac, status=status)

        return runner(stage, job, _progress)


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

    return build_app(store, dispatch, f"{CACHE_MOUNT}/jobs",
                     base_url=base_url,
                     worker_token=os.environ.get("WORLDFORGE_WORKER_TOKEN", ""))
