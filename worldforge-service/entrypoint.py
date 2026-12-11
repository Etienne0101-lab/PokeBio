"""Docker image entrypoint — one image, three runtimes.

``WORLDFORGE_RUNTIME`` selects what the container does (default: runpod):

- ``runpod`` — RunPod Serverless worker (``workers.runpod_handler``).
- ``space``  — Hugging Face Space: uvicorn serving the FastAPI job
  protocol + Gradio demo (``workers.hf_space_app``) on ``$PORT``.
- ``smoke``  — import + config check only (no GPU, no weights); used by
  CI / local validation of the worker code.

RunPod sets no runtime variable, so it defaults to ``runpod``. The HF
Docker Space sets ``WORLDFORGE_RUNTIME=space`` in its Variables.
"""
from __future__ import annotations

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)


def main() -> int:
    runtime = os.environ.get("WORLDFORGE_RUNTIME", "runpod").lower()
    if runtime == "smoke":
        import workers.job_api  # noqa: F401
        import hunyuanworld.pipeline  # noqa: F401
        import hunyuanworld.upstream_adapter  # noqa: F401
        print("worldforge-service imports OK (smoke test, no GPU touched)")
        return 0
    if runtime == "space":
        import uvicorn
        import gradio as gr
        from workers.hf_space_app import app as api_app, build_demo
        mounted = gr.mount_gradio_app(api_app, build_demo(), path="/")
        uvicorn.run(mounted, host="0.0.0.0",
                    port=int(os.environ.get("PORT", "7860")))
        return 0
    if runtime == "runpod":
        import runpod
        from workers.runpod_handler import handler
        runpod.serverless.start({"handler": handler})
        return 0
    print(f"unknown WORLDFORGE_RUNTIME: {runtime!r} "
          f"(expected runpod|space|smoke)", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
