"""RunPod Serverless handler for HunyuanWorld-1.0 (alternative hosting).

Deploy: build worldforge-service/Dockerfile, push the image to a registry,
create a RunPod Serverless endpoint from it. On worker init the model
weights (tencent/HunyuanWorld-1 + FLUX.1-dev/Fill-dev) are downloaded once
into the cache dir; attach a RunPod network volume at /cache so later
cold starts reuse them instead of re-downloading ~60-70 GB.

Job input:
    {"prompt": str, "image_url": str | null,
     "settings": {"stage": "panorama"|"scene"|"full", "seed": int,
                  "quantize": bool, "labels_fg1": [...],
                  "labels_fg2": [...], "classes": "outdoor",
                  "panorama": {"panorama_id": str, "image_url": str}}}
Job output (in the RunPod /status response):
    {"world_id": str, "panorama": {...}, "scene": {...}, "assets": {...},
     "provider": "runpod", "model": ...}

RunPod Serverless workers are ephemeral and the backend cannot fetch
files from them, so object storage is REQUIRED here (unlike Modal/HF,
which serve assets over HTTP): set S3_BUCKET (+ S3_ENDPOINT_URL for
S3-compatible stores). Without a bucket the handler returns local paths
only and the backend cannot retrieve the assets.

Pricing (RunPod list, Nov 2026, per-second billing, no free tier):
serverless 24 GB GPUs (L4/A10G class) ~$0.75/hr, A100 80GB ~$2.99/hr.
Prepaid account with a card on file; there is no free credit.
See docs/RUNPOD_DEPLOYMENT.md.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from hunyuanworld.pipeline import (
    PanoramaResult, PipelineConfig, generate_panorama, generate_scene,
)
from hunyuanworld.upstream_adapter import download_weights, new_world_id

MODEL_ID = os.environ.get("HUNYUANWORLD_MODEL_ID", "tencent/HunyuanWorld-1")
JOBS_DIR = os.environ.get("WORLDFORGE_JOBS_DIR", "/tmp/worldforge-jobs")


def _s3_client():
    import boto3
    return boto3.client("s3", endpoint_url=os.environ.get("S3_ENDPOINT_URL") or None)


def _store_file(local_path: str, world_id: str) -> str:
    """Upload one file to object storage; return its key (or local path)."""
    bucket = os.environ.get("S3_BUCKET", "")
    name = Path(local_path).name
    key = f"worldforge/worlds/{world_id}/{name}"
    if not bucket:
        return local_path
    _s3_client().upload_file(local_path, bucket, key)
    endpoint = os.environ.get("S3_ENDPOINT_URL", "").rstrip("/")
    if endpoint:
        return f"{endpoint}/{bucket}/{key}"
    return f"s3://{bucket}/{key}"


def _store_assets(world_id: str, paths: list[str]) -> dict[str, Any]:
    bucket = os.environ.get("S3_BUCKET", "")
    urls = {Path(p).name: _store_file(p, world_id) for p in paths}
    return {"storage": "s3" if bucket else "local", "bucket": bucket or None,
            "files": urls}


def _download(url: str, dest: Path) -> Path:
    import httpx
    dest.parent.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=300.0, follow_redirects=True) as client:
        r = client.get(url)
        r.raise_for_status()
        dest.write_bytes(r.content)
    return dest


def handler(job: dict[str, Any]) -> dict[str, Any]:
    """RunPod entry point: runpod.serverless.start({"handler": handler})."""
    payload = job.get("input", {}) or {}
    prompt = payload.get("prompt", "")
    image_url = payload.get("image_url")
    settings = payload.get("settings", {}) or {}
    stage = settings.get("stage", "full")
    if stage not in ("panorama", "scene", "full"):
        raise ValueError(f"unknown stage: {stage!r}")

    # Weights download once per worker (cached on the network volume).
    download_weights()

    world_id = settings.get("world_id") or new_world_id()
    config = PipelineConfig(
        quantize=bool(settings.get("quantize", False)),
        enable_cache=bool(settings.get("enable_cache", True)),
        seed=int(settings.get("seed", 42)),
        labels_fg1=tuple(settings.get("labels_fg1") or ("trees", "stones")),
        labels_fg2=tuple(settings.get("labels_fg2") or ("mountains",)),
        classes=str(settings.get("classes", "outdoor")),
        timeout_s=int(settings.get("timeout_s", 1800)),
        jobs_dir=JOBS_DIR,
    )
    result: dict[str, Any] = {"world_id": world_id, "provider": "runpod",
                              "model": MODEL_ID, "stage": stage}
    pano = None
    if stage in ("panorama", "full"):
        local_image = None
        if image_url and image_url.startswith(("http://", "https://")):
            local_image = _download(image_url, Path(JOBS_DIR) / world_id / "reference.png")
            image_url = str(local_image)
        pano = generate_panorama(prompt, image_path=image_url, config=config)
        world_id = str(pano.metadata.get("world_id") or world_id)
        result["world_id"] = world_id
        pano_url = _store_file(pano.image_path, world_id)
        result["panorama"] = {"panorama_id": pano.panorama_id,
                              "prompt": prompt, "image_url": pano_url}
    if stage in ("scene", "full"):
        if pano is None:
            pano_ref = settings.get("panorama") or {}
            pano_url = pano_ref.get("image_url") or ""
            pano_id = pano_ref.get("panorama_id") or f"pano-{world_id[3:]}"
            local_pano = Path(JOBS_DIR) / world_id / "panorama.png"
            if pano_url.startswith(("http://", "https://")):
                _download(pano_url, local_pano)
            elif pano_url:
                local_pano = Path(pano_url)
            pano = PanoramaResult(panorama_id=pano_id, prompt=prompt,
                                  image_path=str(local_pano),
                                  metadata={"world_id": world_id})
        scene = generate_scene(pano, config=config)
        files = [scene.mesh_path, pano.image_path, *scene.texture_paths]
        assets = _store_assets(world_id, sorted(set(files)))
        result["panorama"] = result.get("panorama") or {
            "panorama_id": pano.panorama_id, "prompt": prompt,
            "image_url": assets["files"].get("panorama.png")}
        result["scene"] = {
            "mesh_url": assets["files"].get(Path(scene.mesh_path).name),
            "texture_urls": [assets["files"].get(Path(p).name)
                             for p in scene.texture_paths],
            "semantic_objects": scene.semantic_objects,
            "metadata": scene.metadata}
        result["assets"] = assets
    if not os.environ.get("S3_BUCKET"):
        result["warning"] = ("no S3_BUCKET set: assets are local paths on an "
                             "ephemeral worker and the backend cannot fetch "
                             "them — set S3_BUCKET (see docs/RUNPOD_DEPLOYMENT.md)")
    return result


if __name__ == "__main__":
    import runpod
    runpod.serverless.start({"handler": handler})
