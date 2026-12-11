"""Provider-independent world generation (WorldForge component A).

``WorldGenerationProvider`` is the abstraction every GPU backend implements.
POKÉBIO never calls HunyuanWorld directly: the provider interface lets
RunPod, Modal, Hugging Face, a local procedural generator, or a manual
upload substitute without changing the frontend or the simulation engine.

Remote providers speak a real job protocol (see
worldforge-service/workers/job_api.py):

    POST /generate  {"prompt","image_url","settings","stage","world_id"}
                    -> {"job_id","status":"queued","world_id"}
    GET  /jobs/{job_id}   -> {"job_id","stage","status","progress",...}
    GET  /worlds/{world_id} -> merged panorama + scene payload
    GET  /worlds/{world_id}/assets/{filename}

RunPod is the exception: it speaks its own Serverless REST API
(POST /run, GET /status/{id}) — see RunPodProvider below. In both
cases generation is asynchronous (minutes per world); the provider
polls the remote job until it is ready or fails.

What the backend does with a generated world: the worker returns a
GLB mesh + panorama + semantic bounding boxes. The backend builds a
World whose *simulation* geometry is a Living-Forest-shaped scaffold
(same pattern as the manual-upload endpoint) and whose *render*
geometry references the generated GLB — full GLB -> heightfield /
entity derivation is follow-up work (see docs/WORLDFORGE_HOSTING.md).
``/analyze`` then interprets the world with POKÉBIO's own rules.

HunyuanWorld-1.0 inference is NOT executed in this environment (no GPU,
weights not downloaded). The RunPod / Modal / Hugging Face adapters are
deployable code that call the provider's own API; they raise
``ProviderNotConfigured`` until their env vars are set. The ``local``
provider is the working demo: it builds a seeded procedural world.
"""
from __future__ import annotations

import abc
import asyncio
import json
import os
import uuid
from typing import Any, Optional

from .models import GenerationJob, RenderMesh, World


class ProviderNotConfigured(RuntimeError):
    """Raised when a provider is selected but its credentials are absent."""


class WorldGenerationProvider(abc.ABC):
    """Async two-stage generation: panorama -> 3D scene (HunyuanWorld flow)."""

    name: str = "base"

    @abc.abstractmethod
    async def generate_panorama(self, prompt: str, settings: dict | None = None) -> dict:
        """Stage 1 — panoramic environmental representation."""
        raise NotImplementedError

    @abc.abstractmethod
    async def generate_scene(self, panorama: dict, settings: dict | None = None) -> dict:
        """Stage 2 — 3D scene reconstruction from the panorama."""
        raise NotImplementedError

    @abc.abstractmethod
    async def get_job_status(self, job_id: str) -> GenerationJob:
        raise NotImplementedError

    @abc.abstractmethod
    async def retrieve_world(self, world_id: str) -> World:
        raise NotImplementedError

    async def generate(self, prompt: str, settings: dict | None = None) -> World:
        """Convenience: run both stages and return a World."""
        pano = await self.generate_panorama(prompt, settings)
        scene = await self.generate_scene(pano, settings)
        return scene["world"]


class LocalProvider(WorldGenerationProvider):
    """Seeded procedural generator — the working demo provider.

    No GPU, no model weights. Deterministic for a given (prompt, seed):
    the prompt selects biome keywords, the seed drives the terrain RNG.
    """
    name = "local"

    async def generate_panorama(self, prompt: str, settings: dict | None = None) -> dict:
        return {"panorama_id": f"pano-{uuid.uuid4().hex[:8]}", "prompt": prompt,
                "mode": "procedural", "settings": settings or {}}

    async def generate_scene(self, panorama: dict, settings: dict | None = None) -> dict:
        from .living_forest import build_living_forest
        st = dict(settings or {})
        seed = int(st.get("seed", 42))
        name = st.get("name", "Procedural World")
        world = build_living_forest(seed=seed, name=name,
                                    prompt=panorama.get("prompt", ""))
        # The builder always returns id "living-forest" (the demo world).
        # Only the canonical demo keeps that id; any other generation gets
        # a unique id so it never overwrites the demo in WORLD_STORE.
        if not (seed == 42 and name == "Living Forest"):
            world.id = f"local-{seed}-{uuid.uuid4().hex[:8]}"
        return {"world": world, "panorama": panorama}

    async def get_job_status(self, job_id: str) -> GenerationJob:
        return GenerationJob(id=job_id, provider=self.name, status="ready",
                             progress=1.0)

    async def retrieve_world(self, world_id: str) -> World:
        from .scene_manager import WORLD_STORE
        world = WORLD_STORE.get(world_id)
        if world is None:
            raise KeyError(f"world not found: {world_id}")
        return world


class ManualProvider(WorldGenerationProvider):
    """Manual upload provider — user-supplied GLB/GLTF + metadata.

    POKÉBIO never depends on one generation model: a world uploaded through
    POST /worldforge/worlds/{id}/upload is interpreted the same way as a
    generated one.
    """
    name = "manual"

    async def generate_panorama(self, prompt: str, settings: dict | None = None) -> dict:
        raise ProviderNotConfigured(
            "manual provider has no generation stage; upload a world instead")

    async def generate_scene(self, panorama: dict, settings: dict | None = None) -> dict:
        raise ProviderNotConfigured(
            "manual provider has no generation stage; upload a world instead")

    async def get_job_status(self, job_id: str) -> GenerationJob:
        return GenerationJob(id=job_id, provider=self.name, status="failed",
                             error="manual provider has no generation jobs")

    async def retrieve_world(self, world_id: str) -> World:
        from .scene_manager import WORLD_STORE
        world = WORLD_STORE.get(world_id)
        if world is None:
            raise KeyError(f"world not found: {world_id}")
        return world


def _job_timeout_s() -> float:
    return float(os.environ.get("WORLDFORGE_JOB_TIMEOUT_S", "1800"))


def _job_poll_s() -> float:
    return float(os.environ.get("WORLDFORGE_JOB_POLL_S", "10"))


_WORKER_STATUS_TO_JOB = {
    "queued": "queued",
    "running_panorama": "running_panorama",
    "running_scene": "running_scene",
    "converting": "analyzing",
    "ready": "ready",
    "failed": "failed",
}


def _world_from_payload(data: dict, provider_name: str,
                        abs_url=lambda url: url) -> World:
    """Build a World from a worker's merged panorama + scene payload.

    Simulation geometry is a Living-Forest-shaped scaffold (same pattern
    as the manual-upload endpoint): the generated GLB is referenced as
    the render asset, and /analyze interprets entities with POKÉBIO's
    own rules. The mesh itself is NOT parsed into a heightfield here —
    that derivation is follow-up work (docs/WORLDFORGE_HOSTING.md).
    ``abs_url`` turns the worker's relative asset paths into absolute
    URLs against the endpoint the backend knows.
    """
    from .living_forest import build_living_forest

    world_id = data["world_id"]
    scene = data.get("scene") or {}
    panorama = data.get("panorama") or {}
    assets = data.get("assets") or {}
    metadata = dict(scene.get("metadata") or {})
    metadata["semantic_objects"] = scene.get("semantic_objects") or []
    metadata["mesh_url"] = abs_url(scene.get("mesh_url") or "")
    metadata["panorama_url"] = abs_url(panorama.get("image_url") or "")
    seed = int((data.get("settings") or {}).get("seed", 42))
    world = build_living_forest(seed=seed, name=data.get("name") or world_id,
                                prompt=data.get("prompt", ""))
    world.id = world_id
    world.provider = provider_name
    world.prompt = data.get("prompt") or panorama.get("prompt")
    world.seed = seed
    mesh_url = abs_url(scene.get("mesh_url") or "")
    mesh_name = mesh_url.rsplit("/", 1)[-1] if mesh_url else "scene.glb"
    world.assets.panorama = abs_url(panorama.get("image_url") or "")
    world.assets.meshes = [mesh_name]
    world.assets.textures = [abs_url(u) for u in (scene.get("texture_urls") or [])]
    world.assets.metadata = json.dumps(metadata)
    world.assets.storage = "s3" if mesh_url.startswith("s3://") else "remote"
    world.render_geometry.panorama_url = abs_url(panorama.get("image_url") or "")
    world.render_geometry.meshes = [
        RenderMesh(id="generated_scene", kind="mesh", lod_levels=1,
                   instance_count=1, material="generated",
                   triangles=int(metadata.get("triangles", 0)))]
    world.render_geometry.textures = [abs_url(u) for u in (scene.get("texture_urls") or [])]
    world.entities = []  # filled by POST /worlds/{id}/analyze
    return world


class _RemoteProvider(WorldGenerationProvider):
    """Base for cloud GPU providers speaking the worker job protocol.

    Config from env, lazy HTTP calls. ``env_key`` is optional: Modal
    web URLs are unguessable, and a shared worker token
    (WORLDFORGE_WORKER_TOKEN) is only enforced when the worker was
    deployed with one — the backend sends it when set.
    """
    name = "remote"
    env_endpoint: str = ""
    env_key: str = ""

    def _config(self) -> tuple[str, str]:
        endpoint = os.environ.get(self.env_endpoint, "")
        key = os.environ.get(self.env_key, "") if self.env_key else ""
        if not endpoint:
            raise ProviderNotConfigured(
                f"{self.name} provider needs {self.env_endpoint} set "
                f"(see docs/WORLDFORGE_HOSTING.md)")
        return endpoint, key

    def _headers(self) -> dict[str, str]:
        _, key = self._config()
        return {"Authorization": f"Bearer {key}"} if key else {}

    def _abs_url(self, url: str) -> str:
        if not url:
            return url
        if url.startswith(("http://", "https://", "s3://")):
            return url
        endpoint, _ = self._config()
        return endpoint.rstrip("/") + "/" + url.lstrip("/")

    async def _request(self, method: str, path: str,
                       payload: dict | None = None,
                       timeout: float = 60.0) -> dict:
        import httpx
        endpoint, _ = self._config()
        url = endpoint.rstrip("/") + path
        # trust_env=False: the sandbox's NO_PROXY list contains bracketed
        # IPv6 literals httpx cannot parse, and provider endpoints are
        # direct HTTPS calls that must never go through an egress proxy.
        async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
            r = await client.request(method, url, json=payload,
                                     headers=self._headers())
            r.raise_for_status()
            return r.json()

    async def _submit(self, stage: str, prompt: str,
                      settings: dict | None, image_url: str | None = None,
                      world_id: str | None = None) -> dict:
        payload: dict[str, Any] = {"prompt": prompt, "stage": stage,
                                   "settings": settings or {}}
        if image_url:
            payload["image_url"] = image_url
        if world_id:
            payload["world_id"] = world_id
        return await self._request("POST", "/generate", payload)

    async def _poll_job(self, job_id: str) -> dict:
        """Poll GET /jobs/{id} until ready/failed or the timeout hits."""
        deadline = asyncio.get_running_loop().time() + _job_timeout_s()
        last: dict = {}
        while True:
            last = await self._request("GET", f"/jobs/{job_id}")
            status = last.get("status", "")
            if status in ("ready", "failed"):
                return last
            if asyncio.get_running_loop().time() > deadline:
                raise TimeoutError(
                    f"worker job {job_id} did not finish within "
                    f"{_job_timeout_s():.0f}s (last status: {status})")
            await asyncio.sleep(_job_poll_s())

    async def generate_panorama(self, prompt: str, settings: dict | None = None) -> dict:
        submitted = await self._submit("panorama", prompt, settings)
        job = await self._poll_job(submitted["job_id"])
        if job.get("status") == "failed":
            raise RuntimeError(f"panorama job failed: {job.get('error')}")
        result = job.get("result") or {}
        pano = result.get("panorama") or {}
        return {"panorama_id": pano.get("panorama_id"),
                "prompt": prompt,
                "image_url": self._abs_url(pano.get("image_url", "")),
                "world_id": result.get("world_id"),
                "settings": settings or {}}

    async def generate_scene(self, panorama: dict, settings: dict | None = None) -> dict:
        submitted = await self._submit(
            "scene", panorama.get("prompt", ""), settings,
            world_id=panorama.get("world_id"))
        job = await self._poll_job(submitted["job_id"])
        if job.get("status") == "failed":
            raise RuntimeError(f"scene job failed: {job.get('error')}")
        world_id = (job.get("result") or {}).get("world_id") \
            or panorama.get("world_id")
        data = await self._request("GET", f"/worlds/{world_id}")
        data.setdefault("prompt", panorama.get("prompt", ""))
        data.setdefault("settings", settings or {})
        world = _world_from_payload(data, self.name, self._abs_url)
        return {"world": world, "panorama": panorama}

    async def get_job_status(self, job_id: str) -> GenerationJob:
        data = await self._request("GET", f"/jobs/{job_id}")
        status = _WORKER_STATUS_TO_JOB.get(data.get("status", ""), "queued")
        return GenerationJob(id=job_id, provider=self.name, status=status,
                             progress=float(data.get("progress", 0.0)),
                             world_id=data.get("world_id"),
                             error=data.get("error"))

    async def retrieve_world(self, world_id: str) -> World:
        data = await self._request("GET", f"/worlds/{world_id}")
        return _world_from_payload(data, self.name)


class RunPodProvider(_RemoteProvider):
    """RunPod Serverless worker — speaks RunPod's native REST API.

    POST {endpoint}/run {"input": {...}} -> {"id": job_id}
    GET  {endpoint}/status/{job_id} -> {"status", "output", "error"}
    The handler (workers/runpod_handler.py) runs one stage per job and
    returns the panorama/scene payload in ``output``; assets live in
    object storage (S3_BUCKET is required — the worker is ephemeral).
    """
    name = "runpod"
    env_endpoint = "RUNPOD_ENDPOINT_URL"
    env_key = "RUNPOD_API_KEY"

    _RUNPOD_STATUS_TO_JOB = {
        "IN_QUEUE": "queued",
        "IN_PROGRESS": "running_scene",
        "COMPLETED": "ready",
        "FAILED": "failed",
        "TIMED_OUT": "failed",
        "CANCELLED": "failed",
    }

    async def _runpod_run(self, payload: dict) -> str:
        data = await self._request("POST", "/run", {"input": payload})
        job_id = data.get("id")
        if not job_id:
            raise RuntimeError(f"RunPod /run did not return a job id: {data}")
        return str(job_id)

    async def _runpod_poll(self, job_id: str) -> dict:
        deadline = asyncio.get_running_loop().time() + _job_timeout_s()
        while True:
            data = await self._request("GET", f"/status/{job_id}")
            status = data.get("status", "")
            if status in ("COMPLETED", "FAILED", "TIMED_OUT", "CANCELLED"):
                if status != "COMPLETED":
                    raise RuntimeError(
                        f"RunPod job {job_id} ended {status}: "
                        f"{data.get('error')}")
                return data.get("output") or {}
            if asyncio.get_running_loop().time() > deadline:
                raise TimeoutError(
                    f"RunPod job {job_id} did not finish within "
                    f"{_job_timeout_s():.0f}s")
            await asyncio.sleep(_job_poll_s())

    async def generate_panorama(self, prompt: str, settings: dict | None = None) -> dict:
        job_id = await self._runpod_run(
            {"prompt": prompt, "settings": {**(settings or {}),
                                            "stage": "panorama"}})
        output = await self._runpod_poll(job_id)
        pano = output.get("panorama") or {}
        return {"panorama_id": pano.get("panorama_id"), "prompt": prompt,
                "image_url": pano.get("image_url", ""),
                "world_id": output.get("world_id"),
                "settings": settings or {}}

    async def generate_scene(self, panorama: dict, settings: dict | None = None) -> dict:
        job_id = await self._runpod_run(
            {"prompt": panorama.get("prompt", ""),
             "settings": {**(settings or {}), "stage": "scene",
                          "panorama": {"panorama_id": panorama.get("panorama_id"),
                                       "image_url": panorama.get("image_url")},
                          "world_id": panorama.get("world_id")}})
        output = await self._runpod_poll(job_id)
        output.setdefault("prompt", panorama.get("prompt", ""))
        output.setdefault("settings", settings or {})
        world = _world_from_payload(output, self.name)
        return {"world": world, "panorama": panorama}

    async def get_job_status(self, job_id: str) -> GenerationJob:
        data = await self._request("GET", f"/status/{job_id}")
        status = self._RUNPOD_STATUS_TO_JOB.get(data.get("status", ""), "queued")
        return GenerationJob(id=job_id, provider=self.name, status=status,
                             progress=1.0 if status == "ready" else 0.5,
                             error=data.get("error"))

    async def retrieve_world(self, world_id: str) -> World:
        raise KeyError(
            "RunPod has no GET /worlds endpoint: the world payload only "
            "exists in the completed /status/{job_id} response. Use "
            "generate() (which returns the World) or fetch the RunPod job "
            "status directly.")


class ModalProvider(_RemoteProvider):
    """Modal GPU function + ASGI endpoint (workers/modal_app.py).

    MODAL_ENDPOINT_URL is the deployed web URL (shown by ``modal deploy``);
    MODAL_API_KEY is the optional shared worker token
    (WORLDFORGE_WORKER_TOKEN) — set it only if the worker was deployed
    with one.
    """
    name = "modal"
    env_endpoint = "MODAL_ENDPOINT_URL"
    env_key = "MODAL_API_KEY"


class HuggingFaceProvider(_RemoteProvider):
    """Hugging Face Space running the worldforge-service (workers/hf_space_app.py).

    HF_SPACE_URL is the Space's public URL
    (https://<user>-<space>.hf.space). HF_API_TOKEN is the Hugging Face
    token: required by HF's gateway for a private Space, and needed at
    deploy time for the gated FLUX weights.
    """
    name = "huggingface"
    env_endpoint = "HF_SPACE_URL"
    env_key = "HF_API_TOKEN"


_PROVIDERS: dict[str, type[WorldGenerationProvider]] = {
    "local": LocalProvider,
    "manual": ManualProvider,
    "runpod": RunPodProvider,
    "modal": ModalProvider,
    "huggingface": HuggingFaceProvider,
}


def list_providers() -> list[str]:
    return sorted(_PROVIDERS)


def get_provider(name: Optional[str] = None) -> WorldGenerationProvider:
    """Select provider from env WORLDFORGE_PROVIDER (default: local)."""
    key = (name or os.environ.get("WORLDFORGE_PROVIDER", "local")).lower()
    cls = _PROVIDERS.get(key)
    if cls is None:
        raise ValueError(f"unknown WorldForge provider: {key!r} "
                         f"(known: {', '.join(list_providers())})")
    return cls()


def new_job_id() -> str:
    return f"wfjob-{uuid.uuid4().hex[:12]}"
