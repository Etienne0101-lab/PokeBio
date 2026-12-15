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
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .memory.store import MEMORY, PersonalityMemory
from .models.trait_ledger import LEDGER_FILENAME, TraitLedger
from .models.trait_registry import REGISTRY, TraitRegistry

logger = logging.getLogger(__name__)

ENV_DATA_DIR = "PPIL_DATA_DIR"
REGISTRY_FILENAME = "trait_registry.json"
MEMORY_FILENAME = "personality_memory.json"

# Canonical trait ledger (PPIL 1.4): when PPIL_DATA_DIR is set, the
# append-only ledger is the source of truth and REGISTRY is its
# materialized projection. None when persistence is off — behaviour
# is then exactly as before.
LEDGER: TraitLedger | None = None
_LEDGER_FILE_SIZE: int | None = None


def get_ledger() -> TraitLedger | None:
    """Canonical ledger, reloaded when another container appended.

    API and automation containers share the ledger file on the Volume;
    a warm container must not serve a stale projection. When the file
    size changed since we last saw it, reload and re-project REGISTRY
    from replay. Mutations made through ledger hooks are already in
    the file, so re-projection loses nothing governed."""
    global LEDGER, _LEDGER_FILE_SIZE
    if LEDGER is None or LEDGER.path is None:
        return LEDGER
    try:
        size = LEDGER.path.stat().st_size if LEDGER.path.exists() else 0
    except OSError:
        return LEDGER
    if _LEDGER_FILE_SIZE is not None and size != _LEDGER_FILE_SIZE:
        try:
            LEDGER = TraitLedger.load(LEDGER.path)
            REGISTRY.load_dict(LEDGER.replay().to_dict())
        except Exception as exc:  # noqa: BLE001
            logger.warning("trait ledger reload failed: %s", exc)
    _LEDGER_FILE_SIZE = size
    return LEDGER


def record_ledger_events(events: list[dict[str, Any]]) -> int:
    """Append events to the canonical ledger when enabled. No-op (0)
    when persistence is off; never raises into callers."""
    global _LEDGER_FILE_SIZE
    if LEDGER is None or not events:
        return 0
    try:
        LEDGER.extend(events)
        if LEDGER.path is not None and LEDGER.path.exists():
            _LEDGER_FILE_SIZE = LEDGER.path.stat().st_size
        return len(events)
    except Exception as exc:  # noqa: BLE001
        logger.warning("trait ledger record failed: %s", exc)
        return 0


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
            # Compact encoding (2026-12-15 step-cost pass): these
            # files are machine state, rewritten whole; indent +
            # sort_keys roughly doubled size and encode time for
            # zero readers. Load path is unchanged.
            json.dump(payload, fh, separators=(",", ":"))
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


# -- coalesced auto-save (2026-12-15 step-cost pass) ------------------
# Root cause of the ~270s/step cliff at pop ~565: every significant
# tick-learning event called memory.record(), whose on_change hook
# rewrote the ENTIRE personality_memory.json (indent=1, sort_keys,
# fsync) synchronously inside the sim step. The file grows with
# every significant event ever recorded, so one write cost seconds
# locally at 28 MB and minutes on the 0.5-CPU Modal container.
# Fix, behaviour-preserving: mutations mark the store dirty; saves
# coalesce to at most one per PPIL_SAVE_MIN_INTERVAL_S (default
# 30s) with a trailing timer, and automation defers saves entirely
# during stepping, flushing once at the run boundary (where it
# already force-saved). Durability window: <= interval for API
# mutations, one automation run for sim mutations — the same
# boundary the world state itself persists at.
_SAVE_LOCK = threading.Lock()
_PENDING_SAVERS: list["_CoalescedSaver"] = []
_DEFER_DEPTH = [0]


def _save_min_interval() -> float:
    try:
        return max(0.0, float(os.environ.get(
            "PPIL_SAVE_MIN_INTERVAL_S", "30")))
    except ValueError:
        return 30.0


class _CoalescedSaver:
    def __init__(self, save_fn, label: str) -> None:
        self._save_fn = save_fn
        self._label = label
        self._dirty = False
        self._last_save = 0.0
        self._timer: threading.Timer | None = None
        _PENDING_SAVERS.append(self)

    def notify(self) -> None:
        with _SAVE_LOCK:
            self._dirty = True
            if _DEFER_DEPTH[0] > 0:
                return
            wait = _save_min_interval() - (time.time() - self._last_save)
            if wait <= 0:
                self._flush_locked()
            elif self._timer is None:
                self._timer = threading.Timer(wait, self._trailing)
                self._timer.daemon = True
                self._timer.start()

    def _trailing(self) -> None:
        with _SAVE_LOCK:
            self._timer = None
            if self._dirty and _DEFER_DEPTH[0] == 0:
                self._flush_locked()

    def _flush_locked(self) -> None:
        if not self._dirty:
            return
        self._dirty = False
        self._last_save = time.time()
        try:
            self._save_fn()
        except Exception as exc:  # noqa: BLE001
            logger.warning("PPIL %s save failed: %s", self._label, exc)

    def flush(self) -> None:
        with _SAVE_LOCK:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            self._flush_locked()


def flush_pending_saves() -> None:
    """Write every dirty PPIL store now (run-boundary durability)."""
    for saver in list(_PENDING_SAVERS):
        saver.flush()


@contextmanager
def defer_saves(flush_on_exit: bool = True) -> Iterator[None]:
    """Suppress auto-saves inside the block; flush on exit.

    Automation wraps stepping in this (flush_on_exit=False, its
    persist phase force-saves) so no whole-file write can land
    inside a sim step."""
    with _SAVE_LOCK:
        _DEFER_DEPTH[0] += 1
    try:
        yield
    finally:
        with _SAVE_LOCK:
            _DEFER_DEPTH[0] -= 1
        if _DEFER_DEPTH[0] == 0 and flush_on_exit:
            flush_pending_saves()


def attach_persistence(registry: TraitRegistry,
                       memory: PersonalityMemory,
                       directory: Path) -> dict[str, Any]:
    """Load state from `directory` (if present) and auto-save both
    stores on mutation (coalesced; see _CoalescedSaver). Returns a
    small status summary."""
    directory = Path(directory)
    registry_path = directory / REGISTRY_FILENAME
    memory_path = directory / MEMORY_FILENAME
    loaded_registry = load_registry(registry, registry_path)
    loaded_memory = load_memory(memory, memory_path)

    registry.on_change = _CoalescedSaver(
        lambda: save_registry(registry, registry_path),
        "trait registry").notify
    memory.on_change = _CoalescedSaver(
        lambda: save_memory(memory, memory_path),
        "personality memory").notify
    return {"data_dir": str(directory),
            "registry_loaded": loaded_registry,
            "memory_loaded": loaded_memory,
            "registry_path": str(registry_path),
            "memory_path": str(memory_path)}


def init_from_env() -> dict[str, Any] | None:
    """Wire the process-wide singletons when PPIL_DATA_DIR is set.

    Called once from personality/__init__.py. No-op (None) when the
    env var is unset, preserving pre-1.2 behaviour exactly.

    PPIL 1.4: the append-only trait ledger is canonical. On startup
    the ledger loads (corrupt lines skipped), seeds itself from a
    pre-ledger registry file when empty, and REGISTRY becomes the
    replayed projection. trait_registry.json remains as a projection
    cache, re-saved on mutation as before."""
    global LEDGER, _LEDGER_FILE_SIZE
    directory = data_dir()
    if directory is None:
        return None
    status = attach_persistence(REGISTRY, MEMORY, directory)
    try:
        LEDGER = TraitLedger.load(directory / LEDGER_FILENAME)
        seeded = LEDGER.seed_from_registry(REGISTRY)
        _LEDGER_FILE_SIZE = (
            LEDGER.path.stat().st_size
            if LEDGER.path is not None and LEDGER.path.exists() else 0)
        projection = LEDGER.replay()
        # REGISTRY := ledger projection (core reseeded by load_dict;
        # emergent state comes from replay).
        REGISTRY.load_dict(projection.to_dict())
        status["ledger"] = {
            "path": str(directory / LEDGER_FILENAME),
            "seeded_from_registry": bool(seeded),
            "version": LEDGER.version(),
            "pending_conflicts": len(LEDGER.pending_conflicts()),
        }
    except Exception as exc:  # noqa: BLE001 - never crash startup
        logger.warning("trait ledger init failed (%s); "
                       "registry file remains authoritative", exc)
        LEDGER = None
        status["ledger"] = {"error": str(exc)}
    logger.info("PPIL persistence enabled: %s", status)
    return status
