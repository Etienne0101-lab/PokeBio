"""Scene manager — world CRUD, versioning, asset manifest, storage.

Storage abstraction: local disk now (``world_assets/worlds/``), S3-compatible
via env (``WORLDFORGE_STORAGE=s3``, ``S3_BUCKET``) — the S3 backend lazy-
imports boto3 and raises a clear error when it is not installed, so the
main app never depends on it. Worlds are versioned: every save bumps
``version`` and keeps the previous JSON under ``versions/``.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

from .living_forest import build_living_forest
from .models import World

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
WORLD_DIR = REPO_ROOT / "world_assets" / "worlds"
LIVING_FOREST_FILE = (REPO_ROOT / "world_assets" / "environments"
                      / "living_forest" / "living_forest.json")


class StorageBackend:
    def save(self, world: World) -> str:
        raise NotImplementedError

    def load(self, world_id: str) -> Optional[World]:
        raise NotImplementedError


class LocalStorage(StorageBackend):
    def __init__(self, base: Path = WORLD_DIR):
        self.base = base
        self.base.mkdir(parents=True, exist_ok=True)

    def save(self, world: World) -> str:
        path = self.base / f"{world.id}.json"
        if path.exists():
            versions = self.base / "versions"
            versions.mkdir(exist_ok=True)
            old = json.loads(path.read_text())
            (versions / f"{world.id}-v{old.get('version', 1)}.json").write_text(
                json.dumps(old, indent=1))
        path.write_text(world.model_dump_json(indent=1))
        return str(path)

    def load(self, world_id: str) -> Optional[World]:
        path = self.base / f"{world_id}.json"
        if not path.exists():
            return None
        return World(**json.loads(path.read_text()))


class S3Storage(StorageBackend):
    """S3-compatible object storage (lazy boto3 import)."""

    def __init__(self):
        import boto3  # noqa: PLC0415  (optional dependency)
        self.bucket = os.environ["S3_BUCKET"]
        self.s3 = boto3.client(
            "s3", endpoint_url=os.environ.get("S3_ENDPOINT_URL") or None,
            aws_access_key_id=os.environ.get("S3_ACCESS_KEY"),
            aws_secret_access_key=os.environ.get("S3_SECRET_KEY"))

    def _key(self, world_id: str) -> str:
        return f"worldforge/worlds/{world_id}.json"

    def save(self, world: World) -> str:
        self.s3.put_object(Bucket=self.bucket, Key=self._key(world.id),
                           Body=world.model_dump_json().encode(),
                           ContentType="application/json")
        return f"s3://{self.bucket}/{self._key(world.id)}"

    def load(self, world_id: str) -> Optional[World]:
        try:
            obj = self.s3.get_object(Bucket=self.bucket, Key=self._key(world_id))
            return World(**json.loads(obj["Body"].read()))
        except Exception:
            return None


def get_storage() -> StorageBackend:
    if os.environ.get("WORLDFORGE_STORAGE", "local").lower() == "s3":
        return S3Storage()
    return LocalStorage()


class WorldStore:
    """In-memory registry backed by storage; Living Forest is built-in."""

    def __init__(self):
        self._worlds: dict[str, World] = {}
        self._loaded_living_forest = False

    def _ensure_living_forest(self) -> None:
        if self._loaded_living_forest:
            return
        self._loaded_living_forest = True
        if LIVING_FOREST_FILE.exists():
            try:
                self._worlds["living-forest"] = World(
                    **json.loads(LIVING_FOREST_FILE.read_text()))
                return
            except Exception:
                pass
        self._worlds["living-forest"] = build_living_forest(seed=42)

    def get(self, world_id: str) -> Optional[World]:
        self._ensure_living_forest()
        world = self._worlds.get(world_id)
        if world is None:
            world = get_storage().load(world_id)
            if world is not None:
                self._worlds[world_id] = world
        return world

    def list(self) -> list[World]:
        self._ensure_living_forest()
        return list(self._worlds.values())

    def save(self, world: World) -> World:
        world.version += 1
        self._worlds[world.id] = world
        get_storage().save(world)
        return world

    def add(self, world: World) -> World:
        self._worlds[world.id] = world
        get_storage().save(world)
        return world


WORLD_STORE = WorldStore()
