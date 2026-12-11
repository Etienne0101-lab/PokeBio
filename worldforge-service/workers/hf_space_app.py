"""Hugging Face Space app for HunyuanWorld-1.0 (prototype hosting).

Serves TWO things on one port (``$PORT``, default 7860):
1. The shared worker job protocol (POST /generate, GET /jobs/{id},
   GET /worlds/{id}, GET /worlds/{id}/assets/...) — the same contract
   the POKÉBIO backend calls for Modal. See workers/job_api.py.
2. A small Gradio demo UI at / (generate a world from the browser).

Deploy as a Space (see docs/WORLDFORGE_HOSTING.md for the exact
Space README frontmatter): copy ``worldforge-service/`` into the Space
repo and set ``app_file: workers/hf_space_app.py``. The Space needs a
PAID GPU hardware tier (1x L4 $0.80/hr, A10G $1.00/hr, A100 $2.50/hr)
and a PRO account ($9/mo) to create it — a free account cannot create
a GPU Space. Disk is NOT persistent across restarts: the ~60-70 GB of
weights re-download on every restart, so prefer the Docker-SDK Space
with the worldforge-service image (same image as RunPod) and a large
disk tier.

ZeroGPU (the free shared GPU) is NOT a viable host for this service:
it only attaches a GPU per @spaces.GPU call (default 60 s, quota
5 min/day on a free account, and the quota belongs to the *visitor*,
not the Space owner), while one world takes minutes. At most it can
demo a single panorama stage with a raised duration — and even that
consumes the whole daily quota.
"""
from __future__ import annotations

import os
import sys

# When HF runs `python workers/hf_space_app.py`, sys.path[0] is the
# workers/ dir, not the service root — fix that first.
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

JOBS_DIR = os.environ.get("WORLDFORGE_JOBS_DIR", "./worldforge-jobs")
BASE_URL = os.environ.get("WORLDFORGE_WORKER_PUBLIC_URL", "")

try:
    import gradio as gr
except ImportError:  # pragma: no cover - Space-only dependency
    gr = None

from fastapi import FastAPI  # noqa: E402

from workers.job_api import JobStore, build_app, make_runner  # noqa: E402

STORE = JobStore(JOBS_DIR)
RUNNER = make_runner(JOBS_DIR, base_url=BASE_URL)

app: FastAPI = build_app(
    STORE, RUNNER, JOBS_DIR, base_url=BASE_URL,
    worker_token=os.environ.get("WORLDFORGE_WORKER_TOKEN", ""))


def _generate_via_jobs(prompt: str, image=None) -> tuple[str, str | None, str | None]:
    """Gradio entry point: submit a full-pipeline job and poll it.

    Runs in the Gradio worker thread; on a paid GPU Space this blocks
    for minutes, which is expected. Returns (summary, panorama, GLB).
    """
    job = STORE.create("full", prompt,
                       image if isinstance(image, str) else None, {})
    result = RUNNER("full", job, lambda frac, status: STORE.update(
        job["job_id"], progress=frac, status=status))
    STORE.update(job["job_id"], status="ready", progress=1.0,
                 world_id=result.get("world_id"), result=result)
    world_id = result["world_id"]
    pano = os.path.join(JOBS_DIR, world_id, "panorama.png")
    mesh = os.path.join(JOBS_DIR, world_id, "scene.glb")
    summary = (f"World {world_id} generated.\n"
               f"Mesh: {mesh if os.path.exists(mesh) else 'n/a (see logs)'}\n"
               f"Semantic objects: {len(result.get('scene', {}).get('semantic_objects', []))}")
    return summary, pano if os.path.exists(pano) else None, \
        mesh if os.path.exists(mesh) else None


def build_demo():
    if gr is None:
        raise RuntimeError("gradio is required for the HF Space app")
    with gr.Blocks(title="POKÉBIO WorldForge — HunyuanWorld-1.0") as demo:
        gr.Markdown(
            "# POKÉBIO WorldForge\n"
            "Generate a 3D habitat with HunyuanWorld-1.0. "
            "Powered by Tencent HunyuanWorld-1.0 (Community License); "
            "this service is not endorsed or sponsored by Tencent.")
        prompt = gr.Textbox(
            label="World prompt",
            value="vast temperate forest with a river and waterfall")
        image = gr.Image(label="Reference image (optional)", type="filepath")
        out = gr.Textbox(label="Result")
        pano_out = gr.Image(label="Panorama")
        mesh_out = gr.File(label="World mesh (GLB)")
        btn = gr.Button("Generate world")
        btn.click(_generate_via_jobs, inputs=[prompt, image],
                  outputs=[out, pano_out, mesh_out])
    return demo


if __name__ == "__main__":
    import uvicorn
    # Mount the Gradio demo on the same FastAPI app that serves the
    # job protocol, so one process serves both on $PORT.
    demo = build_demo()
    app = gr.mount_gradio_app(app, demo, path="/")
    uvicorn.run(app, host="0.0.0.0",
                port=int(os.environ.get("PORT", "7860")))
