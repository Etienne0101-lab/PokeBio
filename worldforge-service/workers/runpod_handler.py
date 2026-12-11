"""RunPod Serverless handler for HunyuanWorld-1.0 (recommended hosting).

Deploy: build worldforge-service/Dockerfile, push the image to a registry,
create a RunPod Serverless endpoint from it. On worker init the model
weights (tencent/HunyuanWorld-1) are downloaded once into the cache dir;
each job then runs panorama -> scene, stores the outputs in object storage
(S3-compatible, env S3_BUCKET), and returns metadata + asset locations.
The worker scales to zero when idle — no GPU is kept running.

Job input:
    {"prompt": str, "image_url": str | null, "settings": {...}}
Job output:
    {"world_id": str, "panorama": {...}, "scene": {...}, "assets": {...}}
"""
from __future__ import annotations

import os
from typing import Any

from hunyuanworld.pipeline import (
    PipelineConfig, generate_panorama, generate_scene,
)


def _store_assets(world_id: str, scene) -> dict[str, Any]:
    """Persist generated assets to object storage (local disk fallback)."""
    bucket = os.environ.get("S3_BUCKET", "")
    if not bucket:
        return {"storage": "local", "mesh_path": scene.mesh_path,
                "texture_paths": scene.texture_paths}
    import boto3
    s3 = boto3.client("s3", endpoint_url=os.environ.get("S3_ENDPOINT_URL") or None)
    key = f"worldforge/worlds/{world_id}/scene.glb"
    s3.upload_file(scene.mesh_path, bucket, key)
    return {"storage": "s3", "bucket": bucket, "key": key,
            "texture_paths": scene.texture_paths}


def handler(job: dict[str, Any]) -> dict[str, Any]:
    """RunPod entry point: runpod.serverless.start({"handler": handler})."""
    payload = job.get("input", {}) or {}
    prompt = payload.get("prompt", "")
    image_url = payload.get("image_url")
    settings = payload.get("settings", {}) or {}
    config = PipelineConfig(
        quantize=bool(settings.get("quantize", False)),
        enable_cache=bool(settings.get("enable_cache", True)),
        device=os.environ.get("WORLDFORGE_DEVICE", "cuda"),
    )
    pano = generate_panorama(prompt, image_path=image_url, config=config)
    scene = generate_scene(pano, config=config)
    assets = _store_assets(scene.world_id, scene)
    return {"world_id": scene.world_id, "panorama": {
                "panorama_id": pano.panorama_id, "prompt": pano.prompt,
                "image_path": pano.image_path},
            "scene": {"mesh_path": scene.mesh_path,
                      "semantic_objects": scene.semantic_objects,
                      "metadata": scene.metadata},
            "assets": assets,
            "provider": "runpod", "model": config.model_id}


if __name__ == "__main__":
    import runpod
    runpod.serverless.start({"handler": handler})
