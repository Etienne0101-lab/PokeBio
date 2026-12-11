"""Modal deployment for HunyuanWorld-1.0 (alternative hosted backend).

Defines a Modal GPU app: image with the worldforge-service dependencies,
a GPU function that runs the two-stage pipeline, and a web endpoint the
POKÉBIO backend calls through the provider interface.

Deploy:  modal deploy worldforge-service/workers/modal_app.py
"""
from __future__ import annotations

import modal

IMAGE = (
    modal.Image.from_dockerfile("worldforge-service/Dockerfile")
    .pip_install("fastapi", "uvicorn", "httpx", "boto3")
)
APP = modal.App("pokebio-worldforge")


@APP.cls(gpu="A10G", timeout=1800, image=IMAGE,
         volumes={"/cache": modal.Volume.from_name("hunyuanworld-cache")})
class HunyuanWorldWorker:
    @modal.enter()
    def load(self):
        import os
        os.environ.setdefault("HUNYUANWORLD_CACHE_DIR", "/cache")
        from hunyuanworld.pipeline import PipelineConfig
        self.config = PipelineConfig(device="cuda")

    @modal.method()
    def generate(self, prompt: str, image_url: str | None = None) -> dict:
        from hunyuanworld.pipeline import generate_panorama, generate_scene
        pano = generate_panorama(prompt, image_path=image_url, config=self.config)
        scene = generate_scene(pano, config=self.config)
        return {"world_id": scene.world_id,
                "panorama_id": pano.panorama_id,
                "mesh_path": scene.mesh_path,
                "semantic_objects": scene.semantic_objects,
                "metadata": scene.metadata}


@APP.function(image=IMAGE)
@modal.web_endpoint(method="POST")
def generate_web(payload: dict) -> dict:
    worker = HunyuanWorldWorker()
    return worker.generate.remote(payload.get("prompt", ""),
                                  payload.get("image_url"))
