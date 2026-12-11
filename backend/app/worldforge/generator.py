"""Provider-independent world generation (WorldForge component A).

``WorldGenerationProvider`` is the abstraction every GPU backend implements.
POKÉBIO never calls HunyuanWorld directly: the provider interface lets
RunPod, Modal, Hugging Face, a local procedural generator, or a manual
upload substitute without changing the frontend or the simulation engine.

HunyuanWorld-1.0 inference is NOT executed in this environment (no GPU,
weights not downloaded). The RunPod / Modal / Hugging Face adapters are
deployable code that call the provider's own API; they raise
``ProviderNotConfigured`` until their env vars are set. The ``local``
provider is the working demo: it builds a seeded procedural world.
"""
from __future__ import annotations

import abc
import os
import uuid
from typing import Any, Optional

from .models import GenerationJob, World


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


class _RemoteProvider(WorldGenerationProvider):
    """Base for cloud GPU providers: config from env, lazy HTTP calls."""
    name = "remote"
    env_endpoint: str = ""
    env_key: str = ""

    def _config(self) -> tuple[str, str]:
        endpoint = os.environ.get(self.env_endpoint, "")
        key = os.environ.get(self.env_key, "")
        if not endpoint or not key:
            raise ProviderNotConfigured(
                f"{self.name} provider needs {self.env_endpoint} and "
                f"{self.env_key} set (see docs/RUNPOD_DEPLOYMENT.md)")
        return endpoint, key

    async def _post(self, path: str, payload: dict) -> dict:
        import httpx
        endpoint, key = self._config()
        async with httpx.AsyncClient(timeout=120.0) as client:
            r = await client.post(endpoint.rstrip("/") + path, json=payload,
                                  headers={"Authorization": f"Bearer {key}"})
            r.raise_for_status()
            return r.json()

    async def generate_panorama(self, prompt: str, settings: dict | None = None) -> dict:
        return await self._post("/panorama", {"prompt": prompt, "settings": settings or {}})

    async def generate_scene(self, panorama: dict, settings: dict | None = None) -> dict:
        return await self._post("/scene", {"panorama": panorama, "settings": settings or {}})

    async def get_job_status(self, job_id: str) -> GenerationJob:
        data = await self._post(f"/jobs/{job_id}", {})
        return GenerationJob(id=job_id, provider=self.name,
                             status=data.get("status", "queued"),
                             progress=float(data.get("progress", 0.0)),
                             world_id=data.get("world_id"))

    async def retrieve_world(self, world_id: str) -> World:
        data = await self._post(f"/worlds/{world_id}", {})
        return World(**data["world"])


class RunPodProvider(_RemoteProvider):
    """RunPod Serverless worker (recommended hosted backend)."""
    name = "runpod"
    env_endpoint = "RUNPOD_ENDPOINT_URL"
    env_key = "RUNPOD_API_KEY"


class ModalProvider(_RemoteProvider):
    """Modal GPU function + web endpoint."""
    name = "modal"
    env_endpoint = "MODAL_ENDPOINT_URL"
    env_key = "MODAL_API_KEY"


class HuggingFaceProvider(_RemoteProvider):
    """Hugging Face Space / Inference Endpoint running the worldforge-service."""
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
