"""PPIL persistence (PPIL 1.2): trait registry + personality memory.

Closes the PPIL 1.1 honest limit "registry/memory are in-memory and
reset on restart".

Design:
- Opt-in via the PPIL_DATA_DIR environment variable. When set, the
  process-wide REGISTRY and MEMORY singletons load from
  ``$PPIL_DATA_DIR/trait_registry.json`` and
  ``$PPIL_DATA_DIR/personality_memory.json`` on startup (if present)
  and atomically re-save on every mutation. When unset, behaviour is
  exactly as before (process-local) — tests and default runs never
  write into the repo or anywhere else.
- Atomic writes: write to a temp file in the same directory, fsync,
  then os.replace. A crash mid-write cannot corrupt the state file.
- Corrupt/unreadable state file: log a warning and start fresh.
  Persistence must never crash the application or a caller; save
  failures are logged and swallowed.
- Explicit save/load helpers are provided for tests and tooling with
  caller-chosen paths (tmp dirs in tests).
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any

from .memory.store import MEMORY, PersonalityMemory
from .models.trait_registry import REGISTRY, TraitRegistry

logger = logging.getLogger(__name__)

ENV_DATA_DIR = "PPIL_DATA_DIR"
REGISTRY_FILENAME = "trait_registry.json"
MEMORY_FILENAME = "personality_memory.json"


def data_dir() -> Path | None:
    """Configured PPIL data directory, or None (persistence off)."""
    raw = os.environ.get(ENV_DATA_DIR, "").strip()
    return Path(raw).expanduser() if raw else None


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=1, sort_keys=True)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _load_json(path: Path) -> dict[str, Any] | None:
    """Parsed JSON object, or None when absent/corrupt (warns)."""
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("state file is not a JSON object")
        return data
    except Exception as exc:  # noqa: BLE001 - start fresh, never crash
        logger.warning("PPIL state file %s unreadable (%s); "
                       "starting fresh", path, exc)
        return None


# -- explicit save/load (tests, tooling, caller-chosen paths) ----------
def save_registry(registry: TraitRegistry, path: Path) -> None:
    atomic_write_json(Path(path), registry.to_dict())


def load_registry(registry: TraitRegistry, path: Path) -> bool:
    """Restore into `registry` in place. False when absent/corrupt."""
    data = _load_json(Path(path))
    if data is None:
        return False
    try:
        registry.load_dict(data)
    except Exception as exc:  # noqa: BLE001
        logger.warning("PPIL trait registry %s malformed (%s); "
                       "starting fresh", path, exc)
        return False
    return True


def save_memory(memory: PersonalityMemory, path: Path) -> None:
    atomic_write_json(Path(path), memory.to_dict())


def load_memory(memory: PersonalityMemory, path: Path) -> bool:
    data = _load_json(Path(path))
    if data is None:
        return False
    try:
        memory.load_dict(data)
    except Exception as exc:  # noqa: BLE001
        logger.warning("PPIL personality memory %s malformed (%s); "
                       "starting fresh", path, exc)
        return False
    return True


def attach_persistence(registry: TraitRegistry,
                       memory: PersonalityMemory,
                       directory: Path) -> dict[str, Any]:
    """Load state from `directory` (if present) and auto-save both
    stores on every mutation. Returns a small status summary."""
    directory = Path(directory)
    registry_path = directory / REGISTRY_FILENAME
    memory_path = directory / MEMORY_FILENAME
    loaded_registry = load_registry(registry, registry_path)
    loaded_memory = load_memory(memory, memory_path)

    def _save_registry() -> None:
        try:
            save_registry(registry, registry_path)
        except Exception as exc:  # noqa: BLE001
            logger.warning("PPIL trait registry save failed: %s", exc)

    def _save_memory() -> None:
        try:
            save_memory(memory, memory_path)
        except Exception as exc:  # noqa: BLE001
            logger.warning("PPIL personality memory save failed: %s", exc)

    registry.on_change = _save_registry
    memory.on_change = _save_memory
    return {"data_dir": str(directory),
            "registry_loaded": loaded_registry,
            "memory_loaded": loaded_memory,
            "registry_path": str(registry_path),
            "memory_path": str(memory_path)}


def init_from_env() -> dict[str, Any] | None:
    """Wire the process-wide singletons when PPIL_DATA_DIR is set.

    Called once from personality/__init__.py. No-op (None) when the
    env var is unset, preserving pre-1.2 behaviour exactly."""
    directory = data_dir()
    if directory is None:
        return None
    status = attach_persistence(REGISTRY, MEMORY, directory)
    logger.info("PPIL persistence enabled: %s", status)
    return status
