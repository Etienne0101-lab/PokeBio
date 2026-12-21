"""Ultra-efficient Modal deployment for the POKÉBIO backend.

Architecture
------------
- The existing FastAPI application is served by a CPU-only Modal ASGI
  function. It scales to zero after a short idle window; there is no
  always-on server to pay for.
- A Modal cron function wakes every 15 minutes, advances a bounded
  Living Forest simulation batch, applies fluid day/night waking
  routines, optionally asks Cloudflare Workers AI for a small number of
  event-triggered PPIL interpretations, persists state to a Modal
  Volume, and exits.
- PPIL trait-registry and personality-memory state also live on that
  Volume (``PPIL_DATA_DIR=/state/ppil``), so learned/candidate traits
  survive container replacement.
- Genetics (per-agent synthetic genomes + allele frequencies),
  pedigree (full tskit BirthRecords + ``automation/pedigree.trees``
  dump), learned behaviour (dispositions, emergent traits, learned
  weights, relationships, care records) and evolutionary dynamics
  (demes, migration, bottlenecks, selection history, cumulative
  counters, canonical-evolution history, RNG/step continuity) are
  serialized into the world state each run and restored the next —
  see app/simulation/world_persistence.py. Schema-1 state files
  still load.
- Secrets are referenced by name from Modal's secret store. They are
  never embedded in this file, encrypted into the repository, or baked
  into the image. If ``pokebio-backend-secrets`` does not exist yet,
  deployment proceeds without it and PPIL interpretation uses its
  clearly labelled local fallback. Re-running the same deploy command
  after Stephen creates the secret automatically attaches it.

Deploy from the repository root:

    PATH="$HOME/workspace/tools/modal-venv/bin:$PATH" \
      modal deploy backend/modal_backend_app.py

The optional deploy-time override is
``POKEBIO_BACKEND_SECRET_PRESENT=1|0|auto``. The default outside a
Modal container is ``auto``: hydrate the named secret if it exists and
deploy without it if it does not.
"""

from __future__ import annotations

import inspect
import json
import math
import os
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import modal

APP_NAME = "pokebio-backend"
VOLUME_NAME = "pokebio-state"
SECRET_NAME = "pokebio-backend-secrets"
# Stephen created the DeepSeek key as its own Modal secret object
# (screenshot 2026-12-19) rather than a variable inside
# pokebio-backend-secrets; attach it alongside so its variable
# reaches the backend environment.
AI_SECRET_NAME = "Pokebio6ai_api"
STATE_MOUNT = "/state"
BACKEND_DIR = "/app/backend"
WORLDFORGE_ENDPOINT = (
    "https://ecosparkinnovationsllc--pokebio-worldforge-api."
    "us-east.modal.run"
)
CLOUDFLARE_ACCOUNT_ID = "6ec95b51713b938adbebf62b504c1a95"

_LOCAL_BACKEND_DIR = Path(__file__).resolve().parent
_LOCAL_FRONTEND_DIST = _LOCAL_BACKEND_DIR.parent / "frontend" / "dist"
FRONTEND_DIST = "/app/frontend/dist"
# Same-origin SPA serving: when a fresh frontend build exists at
# deploy time it is baked into the image and served by the FastAPI
# app (see app/main.py POKEBIO_FRONTEND_DIST). Without a build the
# deployment is API-only, exactly as before.
_SERVE_FRONTEND = (_LOCAL_FRONTEND_DIST / "index.html").is_file()


def _secret_is_present(name: str = SECRET_NAME,
                       env_flag: str = "POKEBIO_BACKEND_SECRET_PRESENT") -> bool:
    """Resolve secret attachment at deploy time without reading values.

    ``auto`` is the normal deploy path. The resolved 1/0 value is put in
    the function environment so importing this module inside Modal does
    not perform a deploy-time lookup again.
    """
    in_modal_container = bool(
        os.environ.get("MODAL_TASK_ID")
        or os.environ.get("MODAL_CONTAINER_ID")
    )
    mode = os.environ.get(
        env_flag,
        "0" if in_modal_container else "auto",
    ).strip().lower()
    if mode in {"1", "true", "yes", "on"}:
        return True
    if mode in {"0", "false", "no", "off"}:
        return False
    try:
        modal.Secret.from_name(name).hydrate()
    except Exception:
        # Missing secret (the expected first-deploy state) or a local
        # unauthenticated import: deploy the labelled-fallback backend.
        return False
    return True


_SECRET_PRESENT = _secret_is_present()
SECRETS = ([modal.Secret.from_name(SECRET_NAME)]
           if _SECRET_PRESENT else [])
if _secret_is_present(AI_SECRET_NAME):
    SECRETS.append(modal.Secret.from_name(AI_SECRET_NAME))
# HLEE_API: attach only if the Modal secret object exists. Per-secret
# env flag: the shared backend flag would evaluate True in-container
# even when HLEE_API is absent, crash-looping on dep-count mismatch.
_HLEE_SECRET_PRESENT = _secret_is_present(
    "HLEE_API", "POKEBIO_HLEE_SECRET_PRESENT")
if _HLEE_SECRET_PRESENT:
    SECRETS.append(modal.Secret.from_name("HLEE_API"))
# GAME_ENGINE_API (LWEE Gemini assistant): same per-secret pattern.
_GAME_ENGINE_SECRET_PRESENT = _secret_is_present(
    "GAME_ENGINE_API", "POKEBIO_GAME_ENGINE_SECRET_PRESENT")
if _GAME_ENGINE_SECRET_PRESENT:
    SECRETS.append(modal.Secret.from_name("GAME_ENGINE_API"))

RUNTIME_ENV = {
    "PYTHONPATH": BACKEND_DIR,
    "PYTHONUNBUFFERED": "1",
    # Persistent PPIL state. The personality package loads/saves the
    # trait registry and memory below this directory when it is set.
    "PPIL_DATA_DIR": f"{STATE_MOUNT}/ppil",
    "POKEBIO_STATE_DIR": STATE_MOUNT,
    "POKEBIO_CACHE_DB": f"{STATE_MOUNT}/cache/pokeapi_cache.db",
    # Backend -> already-deployed GPU WorldForge worker. Generation is
    # still explicit/event-triggered; merely wiring the endpoint does
    # not start a GPU container.
    "WORLDFORGE_PROVIDER": "modal",
    "MODAL_ENDPOINT_URL": WORLDFORGE_ENDPOINT,
    # P3DES Blender worker: separate CPU-only Modal app executing
    # candidate operations; dispatch is explicit/rate-limited and
    # merely wiring the endpoint starts no container.
    "BLENDER_WORKER_URL": os.environ.get(
        "BLENDER_WORKER_URL",
        "https://ecosparkinnovationsllc--pokebio-blender-worker-api"
        ".us-east.modal.run"),
    "WORLDFORGE_JOBS_DIR": f"{STATE_MOUNT}/worldforge-jobs",
    # Account ID is an identifier, not a credential. The token, when
    # Stephen creates the Modal secret, arrives only via that secret.
    "CLOUDFLARE_ACCOUNT_ID": CLOUDFLARE_ACCOUNT_ID,
    "CLOUDFLARE_MODEL": "@cf/meta/llama-3.1-8b-instruct-fp8-fast",
    "POKEBIO_BACKEND_SECRET_PRESENT": "1" if _SECRET_PRESENT else "0",
    "POKEBIO_HLEE_SECRET_PRESENT": "1" if _HLEE_SECRET_PRESENT else "0",
    "POKEBIO_GAME_ENGINE_SECRET_PRESENT": (
        "1" if _GAME_ENGINE_SECRET_PRESENT else "0"),
    "POKEBIO_AUTOMATION_TIMEZONE": os.environ.get(
        "POKEBIO_AUTOMATION_TIMEZONE", "America/New_York"),
    "POKEBIO_AUTOMATION_STEPS": os.environ.get(
        "POKEBIO_AUTOMATION_STEPS", "12"),
    "POKEBIO_AUTOMATION_MAX_INTERPRETATIONS": os.environ.get(
        "POKEBIO_AUTOMATION_MAX_INTERPRETATIONS", "3"),
    "POKEBIO_AUTOMATION_LEARNING_FRACTION": os.environ.get(
        "POKEBIO_AUTOMATION_LEARNING_FRACTION", "0.5"),
    # Virtual-environment compartments ON in automation per Stephen's
    # directive 2026-12-12 (reversible: deploy with =0 to resume prior
    # dynamics; compartment state persists additively either way).
    "POKEBIO_AUTOMATION_ENVIRONMENTS": os.environ.get(
        "POKEBIO_AUTOMATION_ENVIRONMENTS", "1"),
    # OSIA social intelligence + PUCP communication ON in automation
    # per Stephen's directive 2026-12-13 (reversible: deploy with =0
    # to resume prior dynamics; social/communication state persists
    # additively either way).
    "POKEBIO_AUTOMATION_OSIA": os.environ.get(
        "POKEBIO_AUTOMATION_OSIA", "1"),
    "POKEBIO_AUTOMATION_COMMUNICATION": os.environ.get(
        "POKEBIO_AUTOMATION_COMMUNICATION", "1"),
    # Compute budget (Stephen directives 2026-12-13): efficiency
    # first, never inhibit organism growth/communication. Carrying
    # capacity is a generous environmental resource reference only
    # (resource competition eases in well above current population;
    # reproduction is never gated). Wall-time guard bounds billed
    # container seconds per run. 0 disables the reference.
    "POKEBIO_AUTOMATION_CARRYING_CAPACITY": os.environ.get(
        "POKEBIO_AUTOMATION_CARRYING_CAPACITY", "300"),
    "POKEBIO_AUTOMATION_MAX_RUN_SECONDS": os.environ.get(
        "POKEBIO_AUTOMATION_MAX_RUN_SECONDS", "600"),
    # Biodiversity rebalance ON in automation per Stephen directive
    # 2026-12-15 (reversible: deploy with =0 to resume prior
    # dynamics). Resource abundance, niche differentiation,
    # frequency-dependent access/drive, seed-bank rescue.
    "POKEBIO_AUTOMATION_BIODIVERSITY": os.environ.get(
        "POKEBIO_AUTOMATION_BIODIVERSITY", "1"),
    # Native mortality/disease + per-species soft cap 500 ON per
    # Stephen directive 2026-12-21 (reversible =0). Aging, natural
    # death, density-dependent disease; cap emerges, no hard cull.
    "POKEBIO_AUTOMATION_MORTALITY": os.environ.get(
        "POKEBIO_AUTOMATION_MORTALITY", "1"),
    "POKEBIO_AUTOMATION_SPECIES_CAP": os.environ.get(
        "POKEBIO_AUTOMATION_SPECIES_CAP", "500"),
    # The deployed API is intended for Stephen's frontend/tools. Direct
    # non-browser access is unaffected by CORS; see the automation doc
    # for the current no-auth limitation.
    "CORS_ORIGINS": os.environ.get("CORS_ORIGINS", "*"),
}
if _SERVE_FRONTEND:
    RUNTIME_ENV["POKEBIO_FRONTEND_DIST"] = FRONTEND_DIST

# add_local_dir must be the final image layer: Modal rejects build
# layers after add_local_*. The 129 MB PokéAPI cache, tests, scripts and
# bytecode are excluded; runtime seed/profile JSON is included. The
# built frontend (frontend/dist, ~1.3 MB) rides as a second local
# layer when present at deploy time.
IMAGE = (
    modal.Image.debian_slim(python_version="3.11")
    .pip_install_from_requirements(
        str(_LOCAL_BACKEND_DIR / "requirements.txt"))
    .env(RUNTIME_ENV)
    .workdir(BACKEND_DIR)
    .add_local_dir(
        str(_LOCAL_BACKEND_DIR),
        remote_path=BACKEND_DIR,
        ignore=[
            "data/pokeapi_cache.db",
            "**/__pycache__/**",
            "*.pyc",
            "tests/**",
            "scripts/**",
            "db/**",
        ],
    )
)
if _SERVE_FRONTEND:
    IMAGE = IMAGE.add_local_dir(
        str(_LOCAL_FRONTEND_DIST),
        remote_path=FRONTEND_DIST,
    )

APP = modal.App(APP_NAME)
STATE_VOLUME = modal.Volume.from_name(VOLUME_NAME, create_if_missing=True)

# ---------------------------------------------------------------------------
# Persistent automation state
# ---------------------------------------------------------------------------

_AUTOMATION_DIR = Path(STATE_MOUNT) / "automation"
_STATE_PATH = _AUTOMATION_DIR / "world_state.json"
_EVENT_LOG_PATH = _AUTOMATION_DIR / "events.jsonl"
_LOCK_PATH = _AUTOMATION_DIR / "advance.lock"
_STATE_SCHEMA = 2
# Schema 1 state files (pre-dynamics-persistence) still load; missing
# genetics/pedigree/learned/evolutionary fields start fresh for that
# subsystem and are persisted from that run on.
_LOADABLE_SCHEMAS = {1, 2}
_PEDIGREE_TREES_PATH = _AUTOMATION_DIR / "pedigree.trees"
_SLOT_SECONDS = 15 * 60
_MAX_RECENT_EVENTS = 50  # each entry carries continuity/build detail; 50 is ample audit history and bounds state size
_MAX_EVENT_LOG_BYTES = 1_000_000

_NOCTURNAL = {
    "oddish", "gloom", "vileplume", "clefairy", "clefable", "zubat",
    "golbat", "venonat", "venomoth", "meowth", "persian", "gastly",
    "haunter", "gengar",
}
_SLEEP_DOMINANT = {"abra", "snorlax"}
_CREPUSCULAR = {"pidgey", "pidgeotto", "pidgeot", "rattata", "raticate"}


def _volume_sync(action: str) -> None:
    """Best-effort Volume commit/reload; state writes remain atomic."""
    try:
        getattr(STATE_VOLUME, action)()
    except Exception as exc:  # noqa: BLE001 - logged, not fatal
        print(json.dumps({
            "event": "volume_sync_warning",
            "action": action,
            "error": str(exc),
        }))


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}")
    tmp.write_text(json.dumps(payload, indent=1, sort_keys=True) + "\n",
                   encoding="utf-8")
    os.replace(tmp, path)


def _load_state() -> dict[str, Any]:
    try:
        data = json.loads(_STATE_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("schema") in _LOADABLE_SCHEMAS:
            return data
    except Exception:
        pass
    return {
        "schema": _STATE_SCHEMA,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "world_tick": 0,
        "run_count": 0,
        "last_slot": None,
        "last_tick_at": None,
        "last_phase": None,
        "agents": [],
        "recent_events": [],
        "interpretations": [],
    }


def _append_event_log(events: list[dict[str, Any]]) -> None:
    if not events:
        return
    _EVENT_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _EVENT_LOG_PATH.open("a", encoding="utf-8") as fh:
        for event in events:
            fh.write(json.dumps(event, sort_keys=True) + "\n")
    try:
        if _EVENT_LOG_PATH.stat().st_size > _MAX_EVENT_LOG_BYTES:
            lines = _EVENT_LOG_PATH.read_text(
                encoding="utf-8", errors="replace").splitlines()[-500:]
            tmp = _EVENT_LOG_PATH.with_name(
                f"{_EVENT_LOG_PATH.name}.tmp-{os.getpid()}")
            tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
            os.replace(tmp, _EVENT_LOG_PATH)
    except Exception:
        pass


def _acquire_lock(now_epoch: float, force: bool) -> bool:
    """Single-writer guard, backed by max_containers=1 on the function."""
    _AUTOMATION_DIR.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(_LOCK_PATH, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        try:
            age = now_epoch - _LOCK_PATH.stat().st_mtime
        except Exception:
            age = 0
        if age < 600 and not force:
            return False
        try:
            _LOCK_PATH.unlink()
            fd = os.open(_LOCK_PATH, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except Exception:
            return False
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"pid": os.getpid(), "at": now_epoch}))
    return True


def _release_lock() -> None:
    try:
        _LOCK_PATH.unlink()
    except Exception:
        pass


def _solar_context(now: datetime) -> dict[str, Any]:
    """Fluid local day/night context (fixed approximate solar window).

    This is an automation-layer routine signal, not a claim of precise
    astronomy. Light and activity vary continuously through dawn/dusk
    rather than flipping at a hard boundary.
    """
    hour = now.hour + now.minute / 60.0 + now.second / 3600.0
    sunrise, sunset = 6.5, 19.5
    if sunrise <= hour <= sunset:
        light = math.sin(math.pi * (hour - sunrise) / (sunset - sunrise))
    else:
        # Smooth twilight shoulders around the fixed solar window.
        distance = min(abs(hour - sunrise), abs(hour - sunset),
                       abs(hour - (sunrise + 24)), abs(hour - (sunset - 24)))
        light = max(0.0, 0.18 * math.exp(-(distance ** 2) / 0.35))
    light = max(0.0, min(1.0, light))
    if light >= 0.72:
        phase = "day"
    elif light <= 0.08:
        phase = "night"
    elif hour < 12:
        phase = "dawn"
    else:
        phase = "dusk"
    return {
        "local_time": now.isoformat(),
        "local_hour": round(hour, 4),
        "timezone": str(now.tzinfo),
        "phase": phase,
        "light_level": round(light, 4),
        "temperature_offset_c": round((light - 0.45) * 4.0, 3),
    }


def _routine_for(species: str, personality: Any = None) -> str:
    # Prefer the simulation's native chronotype table when present.
    try:
        from app.simulation.daynight import chronotype_for
        chronotype = str(chronotype_for(species).chronotype)
        if chronotype in {"diurnal", "nocturnal", "crepuscular",
                          "cathemeral"}:
            return chronotype
    except Exception:
        pass
    tendencies: list[str] = []
    kernel = None
    try:
        from app.personality.synthesis.kernels import get_kernel
        kernel = get_kernel(species)
    except Exception:
        kernel = None
    if kernel is not None:
        tendencies = [str(t).lower()
                      for t in getattr(kernel, "behavioral_tendencies", [])]
    text = " ".join(tendencies)
    if species in _SLEEP_DOMINANT or "sleep_dominant" in text:
        return "sleep_dominant"
    if species in _NOCTURNAL or "nocturnal" in text:
        return "nocturnal"
    if species in _CREPUSCULAR or "crepuscular" in text:
        return "crepuscular"
    return "diurnal"


def _activity_score(routine: str, light: float) -> float:
    if routine == "nocturnal":
        return max(0.0, min(1.0, 1.05 - light))
    if routine == "crepuscular":
        return max(0.0, min(1.0, 1.0 - abs(light - 0.35) * 1.7))
    if routine == "sleep_dominant":
        return max(0.0, min(1.0, 0.18 + light * 0.35))
    if routine == "cathemeral":
        return max(0.0, min(1.0, 0.55 + (light - 0.5) * 0.4))
    return max(0.0, min(1.0, 0.08 + light * 0.92))


def _apply_waking_routines(model: Any, solar: dict[str, Any],
                           prior_agents: list[dict[str, Any]]) -> dict[str, Any]:
    """Apply continuous waking/sleeping routines around a sim batch.

    Newer simulation code may grow native day/night support; this layer
    remains compatible because it only sets documented agent state and
    records routine state. Physiology remains a hard constraint: a
    routine never forces exertion, it only biases rest/recovery.
    """
    prior_by_id = {str(a.get("id")): a for a in prior_agents}
    counts: Counter[str] = Counter()
    transitions: list[dict[str, Any]] = []
    light = float(solar["light_level"])
    for agent in getattr(model, "agents", []):
        if not getattr(agent, "alive", True):
            counts["dead"] += 1
            continue
        routine = _routine_for(agent.species, getattr(agent, "personality", None))
        score = _activity_score(routine, light)
        prior = prior_by_id.get(str(agent.id), {})
        prior_state = str(prior.get("routine_state") or "awake")
        if score >= 0.45:
            state = "awake"
        elif score <= 0.30:
            state = "asleep"
        else:
            state = prior_state if prior_state in {"awake", "asleep"} else "drowsy"
        counts[state] += 1
        counts[f"routine:{routine}"] += 1
        agent.routine = routine
        agent.routine_state = state
        agent.activity_score = round(score, 4)
        physiology = getattr(agent, "state", None)
        if physiology is not None:
            if state == "asleep":
                if hasattr(physiology, "fatigue"):
                    physiology.fatigue = max(
                        0.0, float(physiology.fatigue) - 0.03)
                if hasattr(physiology, "energy"):
                    physiology.energy = min(
                        1.0, float(physiology.energy) + 0.015)
                if hasattr(physiology, "stress"):
                    physiology.stress = max(
                        0.0, float(physiology.stress) - 0.01)
            elif state == "awake" and hasattr(physiology, "fatigue"):
                physiology.fatigue = min(
                    1.0, float(physiology.fatigue) + 0.004 * score)
        if prior and prior_state != state:
            transitions.append({
                "type": "routine_transition",
                "agent": agent.id,
                "species": agent.species,
                "routine": routine,
                "from": prior_state,
                "to": state,
                "activity_score": round(score, 4),
            })
    return {"counts": dict(counts), "transitions": transitions[:50]}


def _serialize_agents(model: Any) -> list[dict[str, Any]]:
    # Genetics / learned / canonical per-agent dynamics (additive
    # layer; see app/simulation/world_persistence.py).
    try:
        from app.simulation.world_persistence import (
            serialize_agent_dynamics)
    except Exception:
        serialize_agent_dynamics = None  # type: ignore[assignment]
    agents: list[dict[str, Any]] = []
    for agent in getattr(model, "agents", []):
        personality = getattr(agent, "personality", None)
        personality_data = None
        if personality is not None:
            try:
                personality_data = personality.model_dump()
                # Compaction: attachments were unbounded (state-file
                # bloat at scale); keep strongest 24 bonds.
                att = personality_data.get("attachments")
                if isinstance(att, dict) and len(att) > 24:
                    personality_data["attachments"] = dict(sorted(
                        att.items(),
                        key=lambda kv: -abs(float(kv[1]))
                        if isinstance(kv[1], (int, float)) else 0)[:24])
            except Exception:
                personality_data = None
        physiology = getattr(agent, "state", None)
        try:
            physiology_data = physiology.model_dump() if physiology else {}
        except Exception:
            physiology_data = {}
        record = {
            "id": agent.id,
            "species": agent.species,
            "x": round(float(getattr(agent, "x", 0.0)), 4),
            "y": round(float(getattr(agent, "y", 0.0)), 4),
            "alive": bool(getattr(agent, "alive", True)),
            "behavior": getattr(agent, "current_behavior", None),
            "age_ticks": int(getattr(agent, "age_ticks", 0) or 0),
            "dev_stage": getattr(agent, "dev_stage", "adult"),
            "parents": list(getattr(agent, "parents", ()) or ()),
            "routine": getattr(agent, "routine", None),
            "routine_state": getattr(agent, "routine_state", None),
            "activity_score": getattr(agent, "activity_score", None),
            "chronotype": getattr(agent, "chronotype", None),
            "sleep_state": (
                {
                    "wakefulness": sleep.wakefulness,
                    "sleep_pressure": sleep.sleep_pressure,
                    "state": sleep.state,
                    "state_ticks": sleep.state_ticks,
                    "total_sleep_ticks": sleep.total_sleep_ticks,
                }
                if (sleep := getattr(agent, "sleep_state", None)) is not None
                else None
            ),
            "physiology": physiology_data,
            "personality": personality_data,
        }
        if serialize_agent_dynamics is not None:
            try:
                record.update(serialize_agent_dynamics(agent))
            except Exception:
                pass
        agents.append(record)
    return agents


def _overlay_prior_agents(model: Any,
                          prior_agents: list[dict[str, Any]]) -> int:
    """Restore compact persistent agent state onto a fresh model.

    The simulation model itself is not a durable serialized object.
    This overlay preserves identity, position, physiology, routine,
    full PPIL personality, synthetic genome, policy genome, lifecycle,
    learned weights/relationships/memory, deme and canonical
    evolution history across scheduled containers (genetics/pedigree/
    learned/evolutionary persistence, 2026-12-12).
    """
    if not prior_agents:
        return 0
    by_species: dict[str, list[dict[str, Any]]] = {}
    by_id: dict[str, dict[str, Any]] = {}
    for prior in prior_agents:
        if prior.get("alive", True):
            by_species.setdefault(str(prior.get("species")), []).append(prior)
            by_id[str(prior.get("id"))] = prior
    species_cursor: dict[str, int] = {}
    restored = 0
    personality_cls = None
    try:
        from app.personality.models.traits import IndividualPersonality
        personality_cls = IndividualPersonality
    except Exception:
        personality_cls = None
    try:
        from app.simulation.world_persistence import (
            restore_agent_dynamics)
    except Exception:
        restore_agent_dynamics = None  # type: ignore[assignment]
    for agent in getattr(model, "agents", []):
        # Exact prior identity via dict (was O(n^2) queue scan/remove
        # at 6,496 conspecifics); fallback species cursor.
        prior = by_id.pop(str(agent.id), None)
        if prior is None:
            queue = by_species.get(agent.species) or []
            cursor = species_cursor.get(agent.species, 0)
            prior = None
            while cursor < len(queue):
                cand = queue[cursor]
                cursor += 1
                if str(cand.get("id")) in by_id:
                    prior = by_id.pop(str(cand.get("id")))
                    break
            species_cursor[agent.species] = cursor
            if prior is None:
                continue
        agent.id = str(prior.get("id") or agent.id)
        agent.x = float(prior.get("x", agent.x))
        agent.y = float(prior.get("y", agent.y))
        agent.alive = bool(prior.get("alive", True))
        if prior.get("behavior"):
            agent.current_behavior = str(prior["behavior"])
        agent.age_ticks = int(prior.get("age_ticks") or agent.age_ticks or 0)
        if prior.get("dev_stage"):
            agent.dev_stage = str(prior["dev_stage"])
        if prior.get("parents"):
            agent.parents = tuple(str(p) for p in prior["parents"])
        physiology = prior.get("physiology") or {}
        state = getattr(agent, "state", None)
        if state is not None and isinstance(physiology, dict):
            for key, value in physiology.items():
                if hasattr(state, key):
                    try:
                        setattr(state, key, value)
                    except Exception:
                        pass
        personality_data = prior.get("personality")
        if personality_cls is not None and isinstance(personality_data, dict):
            try:
                agent.personality = personality_cls.model_validate(
                    personality_data)
            except Exception:
                pass
        if prior.get("chronotype"):
            agent.chronotype = str(prior["chronotype"])
        sleep_data = prior.get("sleep_state")
        if isinstance(sleep_data, dict):
            try:
                from app.simulation.daynight import SleepState
                agent.sleep_state = SleepState(
                    wakefulness=float(sleep_data.get("wakefulness", 0.85)),
                    sleep_pressure=float(
                        sleep_data.get("sleep_pressure", 0.2)),
                    state=str(sleep_data.get("state", "active")),
                    state_ticks=int(sleep_data.get("state_ticks", 0)),
                    total_sleep_ticks=int(
                        sleep_data.get("total_sleep_ticks", 0)),
                )
            except Exception:
                pass
        if restore_agent_dynamics is not None:
            try:
                restore_agent_dynamics(agent, prior)
            except Exception:
                pass
        restored += 1
    return restored


def _build_model(prior_agents: list[dict[str, Any]], solar: dict[str, Any],
                 seed: int,
                 prior_state: dict[str, Any] | None = None
                 ) -> tuple[Any, dict[str, Any]]:
    """Feature-detect simulation capabilities at deploy/run time."""
    if BACKEND_DIR not in sys.path:
        sys.path.insert(0, BACKEND_DIR)
    from app.routers.habitats import _HABITATS
    from app.services.organism_store import STORE
    from app.simulation.ecosystem import EcosystemModel
    from app.worldforge.living_forest import LIVING_FOREST_POPULATION

    alive_prior = [a for a in prior_agents if a.get("alive", True)]
    if alive_prior:
        population = dict(Counter(str(a["species"]) for a in alive_prior))
    else:
        population = {species: int(cfg["count"])
                      for species, cfg in LIVING_FOREST_POPULATION.items()}
    profiles = {}
    for species in population:
        profile = STORE.get(species)
        if profile is not None:
            profiles[species] = profile
    # Founder profiles ride along even when extinct in-world so
    # seed-bank rescue can reintroduce them (biodiversity mode).
    # All 151 species first-class (Stephen 2026-12-21): every
    # profile is a founder/rescue candidate, per-species cap 500.
    all_species = [p.pokemon for p in STORE.list()]
    for species in all_species:
        if species not in profiles:
            profile = STORE.get(species)
            if profile is not None:
                profiles[species] = profile
    population = {s: c for s, c in population.items() if s in profiles}
    if not population:
        raise RuntimeError("no Living Forest profiles available")

    habitat = _HABITATS["temperate_forest"]
    try:
        updates: dict[str, Any] = {}
        if hasattr(habitat, "light_level"):
            updates["light_level"] = solar["light_level"]
        if hasattr(habitat, "temperature_c"):
            updates["temperature_c"] = (
                float(habitat.temperature_c)
                + float(solar["temperature_offset_c"]))
        if updates:
            habitat = habitat.model_copy(update=updates)
    except Exception:
        pass

    params = inspect.signature(EcosystemModel.__init__).parameters
    kwargs: dict[str, Any] = {"seed": seed}
    try:
        learning_fraction = float(os.environ.get(
            "POKEBIO_AUTOMATION_LEARNING_FRACTION", "0.5"))
    except ValueError:
        learning_fraction = 0.5
    learning_fraction = max(0.0, min(1.0, learning_fraction))
    # Virtual-environment compartments (2026-12-12): feature-
    # detected and env-gated, DEFAULT OFF so the living persistent
    # world is untouched until Stephen flips
    # POKEBIO_AUTOMATION_ENVIRONMENTS=1. When on, compartment state
    # persists via dynamics.environment (additive schema) and
    # restores boundary-safely like the trait ledger.
    environments_enabled = os.environ.get(
        "POKEBIO_AUTOMATION_ENVIRONMENTS", "0").strip().lower() in (
            "1", "true", "yes", "on")
    osia_enabled = os.environ.get(
        "POKEBIO_AUTOMATION_OSIA", "0").strip().lower() in (
            "1", "true", "yes", "on")
    communication_enabled = os.environ.get(
        "POKEBIO_AUTOMATION_COMMUNICATION", "0").strip().lower() in (
            "1", "true", "yes", "on")
    try:
        carrying_capacity = int(os.environ.get(
            "POKEBIO_AUTOMATION_CARRYING_CAPACITY", "300"))
    except ValueError:
        carrying_capacity = 300
    # Generous environmental reference; 0/negative disables. It
    # never gates reproduction — see EcosystemModel docstring.
    carrying_capacity = (max(100, min(1000, carrying_capacity))
                         if carrying_capacity > 0 else None)
    for name, value in (
        ("autopoiesis", True),
        ("evolution", True),
        ("personalities", True),
        # Some personalities learn tick-by-tick (deterministic subset);
        # offspring inherit from sim parents when the engine supports it.
        ("personality_learning", True),
        ("learning_fraction", learning_fraction),
        ("social_learning_interval", 4),
        # Native fluid circadian cycle, aligned to local time. 96 ticks
        # per day means the default 12-step batch advances 3 sim-hours
        # per 15-minute automation run (accelerated, bounded).
        ("day_night", True),
        ("cycle_ticks", 96),
        ("start_hour", float(solar.get("local_hour", 8.0))),
        ("circadian", True),
        ("time_of_day", solar["local_time"]),
        ("phase", solar["phase"]),
        ("light_level", solar["light_level"]),
        ("solar_phase", solar["phase"]),
        ("environments", environments_enabled),
        ("osia", osia_enabled),
        ("communication", communication_enabled),
        ("carrying_capacity", carrying_capacity),
        ("biodiversity", (
            {"founder_species": all_species,
             "rescue_interval": 48, "rescue_threshold": 4,
             "rescue_count": 2}
            if os.environ.get(
                "POKEBIO_AUTOMATION_BIODIVERSITY", "0").strip().lower()
            in ("1", "true", "yes", "on") else False)),
        ("mortality", (
            {"species_cap": int(os.environ.get(
                "POKEBIO_AUTOMATION_SPECIES_CAP", "500") or 500),
             "phase_in_ticks": 96}
            if os.environ.get(
                "POKEBIO_AUTOMATION_MORTALITY", "0").strip().lower()
            in ("1", "true", "yes", "on") else False)),
    ):
        if name in params:
            kwargs[name] = value
    # World-owned trait registry (isolation fix 2026-12-12): restore
    # the persistent world's registry BEFORE construction so founder
    # generation expresses its accepted emergent traits, and tick
    # learning crystallizes into it — never the process-global
    # REGISTRY. Migration: pre-isolation states have no dynamics
    # trait_registry; adopt $PPIL_DATA_DIR/trait_registry.json.
    if "trait_registry" in params:
        try:
            from app.personality.models.trait_registry import TraitRegistry
            registry = TraitRegistry()
            payload = ((prior_state or {}).get("dynamics") or {}).get(
                "trait_registry")
            if isinstance(payload, dict) and payload.get("traits"):
                registry.load_dict(payload)
            else:
                from app.personality import persistence as _ppil_persist
                _dir = _ppil_persist.data_dir()
                if _dir is not None:
                    _ppil_persist.load_registry(
                        registry, _dir / _ppil_persist.REGISTRY_FILENAME)
            kwargs["trait_registry"] = registry
        except Exception:  # noqa: BLE001 - model creates a fresh one
            pass
    model = EcosystemModel(profiles, habitat, population, **kwargs)
    restored = _overlay_prior_agents(model, prior_agents)
    # Prevent newborn ID collisions after restoring a population whose
    # historical IDs run ahead of the current headcount (deaths).
    suffixes = []
    for agent in getattr(model, "agents", []):
        tail = str(agent.id).rsplit("_", 1)[-1]
        if tail.isdigit():
            suffixes.append(int(tail))
    if suffixes and hasattr(model, "_agent_counter"):
        model._agent_counter = max(model._agent_counter, max(suffixes))
    # Genetics/pedigree/learned/evolutionary dynamics restore:
    # pedigree records (persisted history wins over the fresh founder
    # records construction just wrote), step count, RNG, cumulative
    # counters, population/canonical registries, care records.
    dynamics_restore: dict[str, Any] = {}
    try:
        from app.simulation.world_persistence import (
            restore_model_dynamics)
        dynamics_restore = restore_model_dynamics(
            model, (prior_state or {}).get("dynamics"))
    except Exception as exc:  # noqa: BLE001 - automation must persist
        dynamics_restore = {"error": str(exc)}
    return model, {
        "population": population,
        "constructor_kwargs": sorted(kwargs),
        "restored_agents": restored,
        "dynamics_restore": dynamics_restore,
        "personalities_supported": "personalities" in params,
        "native_day_night_supported": any(
            name in params for name in
            ("day_night", "circadian", "time_of_day", "solar_phase")),
    }


def _maybe_interpret(model: Any, solar: dict[str, Any],
                     phase_changed: bool,
                     notable_events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Event-triggered edge-AI interpretations, hard-capped at five.

    No Cloudflare token -> no call and no fake generative output. The
    ordinary PPIL API still returns its labelled local fallback.
    """
    if not (os.environ.get("CLOUDFLARE_ACCOUNT_ID")
            and os.environ.get("CLOUDFLARE_API_TOKEN")):
        return []
    significant = [
        e for e in notable_events
        if str(e.get("type", "")).lower() in {
            "birth", "hatching", "evolution", "canonical_evolution",
        }
    ]
    if not (phase_changed or significant):
        return []
    try:
        cap = int(os.environ.get(
            "POKEBIO_AUTOMATION_MAX_INTERPRETATIONS", "3"))
    except ValueError:
        cap = 3
    cap = max(0, min(5, cap))
    if cap == 0:
        return []
    try:
        from app.personality.inference.router import interpret
    except Exception as exc:
        return [{"error": f"interpret import failed: {exc}"}]

    candidates = [
        agent for agent in getattr(model, "agents", [])
        if getattr(agent, "alive", True)
        and getattr(agent, "routine_state", "awake") == "awake"
    ][:cap]
    results: list[dict[str, Any]] = []
    for agent in candidates:
        context = (
            f"Persistent Living Forest automation at {solar['local_time']} "
            f"({solar['phase']}, light {solar['light_level']:.2f}). "
            f"This {agent.species} follows a "
            f"{getattr(agent, 'routine', 'diurnal')} routine, is currently "
            f"{getattr(agent, 'routine_state', 'awake')}, and last behaved "
            f"as {getattr(agent, 'current_behavior', 'unknown')}. "
            f"Notable recent events: "
            f"{json.dumps(notable_events[:5], default=str)[:600]}"
        )
        try:
            result = interpret(
                agent.species, context,
                getattr(agent, "personality", None))
            results.append({
                "agent": agent.id,
                "species": agent.species,
                "source": result.get("source"),
                "provider": result.get("provider"),
                "model": result.get("model"),
                "suggested_response": result.get("suggested_response"),
                "confidence": result.get("confidence"),
                "interpretation": result.get("interpretation"),
                "emergent_candidates": result.get("emergent_candidates", []),
            })
        except Exception as exc:  # noqa: BLE001 - automation must persist
            results.append({
                "agent": agent.id,
                "species": agent.species,
                "error": str(exc),
            })
    return results


def _trait_ledger_start(state: dict[str, Any]) -> dict[str, Any]:
    """Run-boundary governed merge (PPIL 1.4, snapshot isolation).

    Loads the canonical trait ledger, merges the API-side projection
    with the persistent world's prior registry against their stored
    common base, and pins the merged snapshot for this run: it is
    injected via dynamics["trait_registry"] so _build_model constructs
    the model with exactly that registry. Merges never apply mid-run.
    Returns boundary info for the end-of-run merge; {} when the ledger
    is unavailable (automation then behaves as before)."""
    try:
        if BACKEND_DIR not in sys.path:
            sys.path.insert(0, BACKEND_DIR)
        from app.personality import persistence as _ppil
        from app.personality.models.trait_ledger import (
            merge_registries, registry_content_hash)
        from app.personality.models.trait_registry import TraitRegistry
        ledger = _ppil.get_ledger()
        if ledger is None:
            return {}
        canonical = ledger.replay()
        dynamics = state.get("dynamics") or {}
        world_payload = dynamics.get("trait_registry")
        world = TraitRegistry()
        if isinstance(world_payload, dict) and world_payload.get("traits"):
            world.load_dict(world_payload)
        else:
            world = canonical
        stored = state.get("trait_ledger") or {}
        base_payload = stored.get("base_registry")
        base = TraitRegistry()
        if isinstance(base_payload, dict) and base_payload.get("traits"):
            base.load_dict(base_payload)
        else:
            # First governed boundary: canonical is the adoption base.
            base = canonical
        merged, conflicts = merge_registries(base, canonical, world)
        if conflicts or registry_content_hash(merged) != \
                registry_content_hash(canonical):
            merged, conflicts = ledger.apply_governed_merge(
                base, canonical, world,
                context="automation run boundary (start)")
        # Pin snapshot for the run via the dynamics channel _build_model
        # already reads; record base for the end-of-run merge.
        state.setdefault("dynamics", {})["trait_registry"] = \
            merged.to_dict()
        return {
            "pinned_version": ledger.version(),
            "snapshot": merged,
            "start_conflicts": conflicts,
        }
    except Exception as exc:  # noqa: BLE001 - automation must persist
        print(json.dumps({"event": "trait_ledger_start_warning",
                          "error": str(exc)}))
        return {}


def _trait_ledger_finish(state: dict[str, Any], model: Any,
                         boundary: dict[str, Any],
                         dynamics: dict[str, Any],
                         run_count: int, world_tick: int
                         ) -> dict[str, Any]:
    """End-of-run governed merge: append world diff events, merge
    API-side events accrued during the run against the pinned snapshot
    and the world registry, persist ledger version + merge base in
    state, and point dynamics at the merged canonical registry."""
    if not boundary:
        return {}
    try:
        from app.personality import persistence as _ppil
        from app.personality.models.trait_ledger import (
            diff_registry_events, merge_registries,
            registry_content_hash)
        ledger = _ppil.get_ledger()
        world = getattr(model, "trait_registry", None)
        if ledger is None or world is None:
            return {}
        snapshot = boundary["snapshot"]
        seq_before_diff = ledger.seq
        diff_events = diff_registry_events(
            snapshot, world, source="world_experience",
            context=f"automation run {run_count} tick {world_tick}")
        if diff_events:
            _ppil.record_ledger_events(diff_events)
        # API side = ledger projection excluding the world diff just
        # appended (inference/manual events during the run included).
        api_side = ledger.replay(upto_seq=seq_before_diff)
        merged, conflicts = merge_registries(snapshot, api_side, world)
        canonical_now = ledger.replay()
        if conflicts or registry_content_hash(merged) != \
                registry_content_hash(canonical_now):
            merged, conflicts = ledger.apply_governed_merge(
                snapshot, api_side, world,
                context="automation run boundary (end)")
        dynamics["trait_registry"] = merged.to_dict()
        info = {
            "pinned_version": boundary.get("pinned_version"),
            "version": ledger.version(),
            "base_registry": merged.to_dict(),
            "world_events_appended": len(diff_events),
            "start_conflicts": boundary.get("start_conflicts", []),
            "conflicts": conflicts,
            "pending_conflicts": ledger.pending_conflicts(),
        }
        state["trait_ledger"] = info
        return {k: v for k, v in info.items() if k != "base_registry"}
    except Exception as exc:  # noqa: BLE001 - automation must persist
        print(json.dumps({"event": "trait_ledger_finish_warning",
                          "error": str(exc)}))
        return {"error": str(exc)}


def _advance_world(force: bool = False) -> dict[str, Any]:
    started = time.time()
    phase_times: dict[str, float] = {}
    _phase_mark = [started]

    def _mark(name: str) -> None:
        now = time.time()
        phase_times[name] = round(now - _phase_mark[0], 3)
        _phase_mark[0] = now
    slot = int(started // _SLOT_SECONDS)
    _volume_sync("reload")
    if not _acquire_lock(started, force):
        result = {"status": "skipped_locked", "slot": slot}
        print(json.dumps({"event": "automation", **result}))
        return result
    try:
        state = _load_state()
        last_slot = state.get("last_slot")
        if not force and isinstance(last_slot, int) and last_slot >= slot:
            result = {
                "status": "skipped_already_advanced",
                "slot": slot,
                "world_tick": state.get("world_tick", 0),
                "last_tick_at": state.get("last_tick_at"),
            }
            print(json.dumps({"event": "automation", **result}))
            return result

        tz_name = os.environ.get(
            "POKEBIO_AUTOMATION_TIMEZONE", "America/New_York")
        try:
            tz = ZoneInfo(tz_name)
        except Exception:
            tz = timezone.utc
            tz_name = "UTC"
        now_local = datetime.fromtimestamp(started, tz=tz)
        solar = _solar_context(now_local)
        phase_changed = state.get("last_phase") not in (None, solar["phase"])
        prior_agents = list(state.get("agents") or [])
        seed = 42 + int(state.get("run_count") or 0)
        # Governed trait-ledger merge at the run boundary; pins the
        # snapshot registry the model is built with (PPIL 1.4).
        ledger_boundary = _trait_ledger_start(state)
        _mark("load_ledger")
        model, build_info = _build_model(
            prior_agents, solar, seed, prior_state=state)
        _mark("build_model")

        routine_before = _apply_waking_routines(model, solar, prior_agents)
        try:
            steps = int(os.environ.get("POKEBIO_AUTOMATION_STEPS", "12"))
        except ValueError:
            steps = 12
        steps = max(1, min(60, steps))
        # Compute budget (2026-12-13): adapt batch size to observed
        # run cost and population so billed container time stays
        # bounded as the world grows; the in-run wall-time guard
        # below is the hard bound. Fewer steps = slower sim clock,
        # never skipped persistence.
        try:
            max_run_seconds = float(os.environ.get(
                "POKEBIO_AUTOMATION_MAX_RUN_SECONDS", "300"))
        except ValueError:
            max_run_seconds = 300.0
        # Budget inside the 900s function timeout; the stepping
        # guard reserves ~60s for persistence (2026-12-15 stall:
        # build+persist alone exceeded the old 300s timeout at
        # pop 563, freezing the world at tick 2111).
        max_run_seconds = max(60.0, min(840.0, max_run_seconds))
        prior_duration = float(state.get("last_duration_s") or 0)
        prior_population = sum(
            1 for a in prior_agents if a.get("alive", True))
        # Step-cost pass (2026-12-15): the pop>=500 cap of 3 was
        # stall mitigation for the PPIL whole-file-write cliff,
        # now fixed at the root; the deadline guard below remains
        # the hard bound, so batch size adapts to observed duration
        # only.
        if prior_duration > 240:
            steps = min(steps, 6)
        elif prior_duration > 120:
            steps = min(steps, 8)
        # Population-adaptive batch (2026-12-21 stall): at thousands
        # of agents each step is seconds even bounded; fewer steps
        # per run while over-cap mortality brings census down.
        if prior_population > 3000:
            steps = min(steps, 4)
        elif prior_population > 1500:
            steps = min(steps, 6)
        elif prior_population > 800:
            steps = min(steps, 8)
        steps_planned = steps
        steps_done = 0
        run_result: dict[str, Any] = {}
        if hasattr(model, "step"):
            # No whole-file PPIL write may land inside a sim step
            # (2026-12-15: that was the ~270s/step cliff). Saves
            # coalesce and flush at this boundary; the persist
            # phase below force-saves regardless.
            from app.personality.persistence import defer_saves
            with defer_saves(flush_on_exit=False):
                for _ in range(steps):
                    # Deadline-aware guard: minimum 1 step so the
                    # world always advances; stop when elapsed +
                    # 60s persistence reserve would exceed budget.
                    if steps_done >= 1 and \
                            time.time() - started + 60.0 > max_run_seconds:
                        break
                    model.step()
                    steps_done += 1
            steps = steps_done
            run_result = {
                "metrics": (model.metrics_history[-1]
                            if getattr(model, "metrics_history", None)
                            else {})}
        elif hasattr(model, "run"):
            run_result = model.run(steps) or {}
        _mark("stepping")
        routine_after = _apply_waking_routines(
            model, solar, _serialize_agents(model))

        model_events: list[dict[str, Any]] = []
        for source in (
            getattr(model, "events", []),
            getattr(model, "evolution_events", []),
            getattr(model, "autopoiesis_events", []),
            getattr(model, "canonical_evolution_events", []),
        ):
            if isinstance(source, list):
                model_events.extend(
                    e for e in source if isinstance(e, dict))
        notable = [
            e for e in model_events
            if str(e.get("type", "")).lower() in {
                "birth", "hatching", "death", "evolution",
                "canonical_evolution", "phase_transition",
            }
        ][-20:]
        # Sync the API-side global projection to the canonical ledger
        # before interpretations, so inference candidate diffs are
        # recorded against canonical state. The model registry stays
        # pinned (snapshot isolation) — inference proposals merge at
        # the run boundary, never mid-run.
        if ledger_boundary:
            try:
                from app.personality import persistence as _ppil_sync
                from app.personality.models.trait_registry import REGISTRY
                _ledger = _ppil_sync.get_ledger()
                if _ledger is not None:
                    REGISTRY.load_dict(_ledger.replay().to_dict())
            except Exception:  # noqa: BLE001
                pass
        _mark("events")
        interpretations = (
            _maybe_interpret(model, solar, phase_changed, notable)
            if time.time() - started + 60.0 <= max_run_seconds else [])
        _mark("interpretations")

        world_tick = int(state.get("world_tick") or 0) + steps
        # Serialize evolutionary/learned dynamics BEFORE agents so
        # per-agent canonical evolution history is up to date in the
        # agent records. Pedigree records + .trees dump + PPIL
        # registry/memory files are written every run.
        dynamics: dict[str, Any] = {}
        ppil_persistence: dict[str, Any] = {}
        try:
            from app.simulation.world_persistence import (
                force_ppil_persistence_save, pedigree_trees_bytes,
                serialize_model_dynamics)
            dynamics = serialize_model_dynamics(
                model, state.get("dynamics"), world_tick)
            trees = pedigree_trees_bytes()
            if trees:
                _PEDIGREE_TREES_PATH.parent.mkdir(
                    parents=True, exist_ok=True)
                tmp_trees = _PEDIGREE_TREES_PATH.with_name(
                    f"{_PEDIGREE_TREES_PATH.name}.tmp-{os.getpid()}")
                tmp_trees.write_bytes(trees)
                os.replace(tmp_trees, _PEDIGREE_TREES_PATH)
            # End-of-run governed merge (PPIL 1.4): world diff events
            # append to the canonical ledger; API-side events accrued
            # during the run merge against the pinned snapshot.
            # dynamics["trait_registry"] becomes the merged canonical.
            ledger_info = _trait_ledger_finish(
                state, model, ledger_boundary, dynamics,
                int(state.get("run_count") or 0) + 1, world_tick)
            # Persist the merged canonical registry, so
            # trait_registry.json reflects the governed vocabulary.
            _merged_registry = None
            try:
                from app.personality.models.trait_registry import \
                    TraitRegistry as _TR
                _payload = dynamics.get("trait_registry")
                if isinstance(_payload, dict) and _payload.get("traits"):
                    _merged_registry = _TR()
                    _merged_registry.load_dict(_payload)
            except Exception:  # noqa: BLE001
                _merged_registry = None
            ppil_persistence = force_ppil_persistence_save(
                _merged_registry
                if _merged_registry is not None
                else getattr(model, "trait_registry", None))
            if ledger_info:
                ppil_persistence = {**ppil_persistence,
                                    "trait_ledger": ledger_info}
        except Exception as exc:  # noqa: BLE001 - automation must persist
            dynamics = dict(state.get("dynamics") or {})
            ppil_persistence = {"error": str(exc)}

        _mark("dynamics_persist")
        agents = _serialize_agents(model)
        alive = sum(1 for a in agents if a["alive"])
        run_count = int(state.get("run_count") or 0) + 1
        # Continuity evidence: same genome hashes / pedigree size /
        # learned disposition across runs proves persistence, not
        # recreation.
        continuity = {
            "genome_hashes": {
                a["id"]: a.get("genome_hash") for a in agents[:8]},
            "pedigree": (dynamics.get("pedigree") or {}).get("stats"),
            "pedigree_records_kept": (
                dynamics.get("pedigree") or {}).get("kept_records"),
            "mean_heterozygosity": (
                dynamics.get("allele_frequencies") or {}
            ).get("mean_heterozygosity"),
            "disposition_sample": {
                a["id"]: (a.get("personality") or {}).get("disposition")
                for a in agents[:3]},
            "ppil_persistence": ppil_persistence,
        }
        event = {
            "type": "automation_run",
            "at": datetime.now(timezone.utc).isoformat(),
            "slot": slot,
            "forced": bool(force),
            "world_tick": world_tick,
            "steps": steps,
            "phase": solar["phase"],
            "light_level": solar["light_level"],
            "population": alive,
            "routine_counts": routine_after["counts"],
            "routine_transitions": (
                routine_before["transitions"]
                + routine_after["transitions"])[:50],
            "notable_events": notable,
            "interpretations": interpretations,
            "continuity": continuity,
            "build": build_info,
            "duration_s": round(time.time() - started, 3),
            "steps_planned": steps_planned,
            "max_run_seconds": max_run_seconds,
            "regulation": (run_result.get("metrics") or {}).get(
                "regulation"),
            "biodiversity": (run_result.get("metrics") or {}).get(
                "biodiversity"),
            "mortality": (run_result.get("metrics") or {}).get(
                "mortality"),
            "phase_times_s": phase_times,
        }
        recent = list(state.get("recent_events") or [])
        recent.append(event)
        state.update({
            "schema": _STATE_SCHEMA,
            "world_tick": world_tick,
            "run_count": run_count,
            "last_slot": slot,
            "last_tick_at": event["at"],
            "last_phase": solar["phase"],
            "solar": solar,
            "agents": agents,
            "dynamics": dynamics,
            "recent_events": recent[-_MAX_RECENT_EVENTS:],
            "interpretations": (
                list(state.get("interpretations") or [])
                + interpretations)[-100:],
            "metrics": run_result.get("metrics", {}),
            "last_duration_s": event["duration_s"],
            "last_population": alive,
            "secret_attached": _SECRET_PRESENT,
            "cloudflare_configured": bool(
                os.environ.get("CLOUDFLARE_ACCOUNT_ID")
                and os.environ.get("CLOUDFLARE_API_TOKEN")),
        })
        _mark("serialize_agents")
        event["phase_times_s"] = phase_times
        _atomic_write_json(_STATE_PATH, state)
        _append_event_log([event])
        _volume_sync("commit")
        _mark("write_commit")
        result = {
            "status": "advanced",
            "slot": slot,
            "world_tick": world_tick,
            "run_count": run_count,
            "phase": solar["phase"],
            "light_level": solar["light_level"],
            "population": alive,
            "steps": steps,
            "interpretations": len(interpretations),
            "continuity": continuity,
            "cloudflare_configured": state["cloudflare_configured"],
            "duration_s": event["duration_s"],
            "phase_times_s": phase_times,
            "steps_planned": steps_planned,
        }
        print(json.dumps({"event": "automation", **result}))
        return result
    finally:
        _release_lock()
        _volume_sync("commit")


# ---------------------------------------------------------------------------
# Modal functions
# ---------------------------------------------------------------------------

@APP.function(
    image=IMAGE,
    secrets=SECRETS,
    volumes={STATE_MOUNT: STATE_VOLUME},
    env=RUNTIME_ENV,
    cpu=0.5,
    memory=1024,
    timeout=1800,
    scaledown_window=60,
    max_containers=4,
)
@modal.asgi_app()
def api():
    """Serve the existing FastAPI backend; scale to zero when idle."""
    if BACKEND_DIR not in sys.path:
        sys.path.insert(0, BACKEND_DIR)
    _volume_sync("reload")
    from app.main import app as fastapi_app
    # On-demand compartment generation: register the decimation
    # spawn trigger + Volume sync hooks with the orchestration
    # service. Automation/ledger/persistence paths are untouched.
    try:
        from app.services import environment_orchestration as _orch
        _orch.set_decimation_trigger(
            lambda biome, world_id: decimate_compartment.spawn(
                biome, world_id))
        _orch.set_volume_sync(
            lambda: _volume_sync("commit"),
            lambda: _volume_sync("reload"))
    except Exception as exc:  # noqa: BLE001 - API must still serve
        print(json.dumps({"event": "orchestration_hook_warning",
                          "error": str(exc)}))
    # Freshness: a warm API container otherwise serves its start-up
    # Volume snapshot indefinitely while frontend polling keeps it
    # alive, so automation advances (tick/comfort/ledger) would not
    # appear until scale-to-zero. Throttled reload (<=1/min) before
    # state-reading requests keeps the live view current; reload is
    # read-only and best-effort via _volume_sync.
    _last_reload = [time.time()]

    async def _fresh_app(scope, receive, send):
        if scope.get("type") == "http" and \
                time.time() - _last_reload[0] > 60:
            _last_reload[0] = time.time()
            _volume_sync("reload")
        await fastapi_app(scope, receive, send)

    return _fresh_app


# ---------------------------------------------------------------------------
# Compartment decimation (on-demand generation completion pipeline)
#
# Decimation site decision (2026-12-12): dedicated Modal CPU
# function. The API container (0.5 CPU / 1 GiB) must never decimate
# a ~310 MB scene in the request path, and the GPU WorldForge app
# stays untouched. This function mounts the worker Volume directly
# (no 310 MB HTTP transfer), runs the proven gltf-transform
# weld -> simplify (phone profile 0.12/0.0015) -> meshopt pipeline,
# writes scene-web.glb beside scene.glb, and promotes the registry
# state entry to live with measured stats. Spawned by the API when
# a generation job reports ready; idempotent if scene-web.glb
# already exists. CPU-only, scales to zero, no cron.
# ---------------------------------------------------------------------------

WORLDFORGE_VOLUME_NAME = "hunyuanworld-cache"
WORLDFORGE_MOUNT = "/cache"
DECIMATE_IMAGE = (
    modal.Image.from_registry("node:20-bookworm-slim", add_python="3.11")
    .run_commands("npm install -g @gltf-transform/cli@4.5.1")
    .env(RUNTIME_ENV)
    .add_local_dir(
        str(_LOCAL_BACKEND_DIR),
        remote_path=BACKEND_DIR,
        ignore=[
            "data/pokeapi_cache.db",
            "**/__pycache__/**",
            "*.pyc",
            "tests/**",
            "scripts/**",
            "db/**",
        ],
    )
)
WORLDFORGE_VOLUME = modal.Volume.from_name(WORLDFORGE_VOLUME_NAME)


def _inspect_glb(path: Path) -> dict[str, Any]:
    """Header + JSON-chunk stats without loading geometry."""
    import struct
    with path.open("rb") as fh:
        head = fh.read(20)
        if head[:4] != b"glTF":
            raise ValueError(f"{path} is not a GLB (bad magic)")
        clen = struct.unpack("<I", head[12:16])[0]
        gltf = json.loads(fh.read(clen))
    tris = verts = 0
    for mesh in gltf.get("meshes", []):
        for prim in mesh.get("primitives", []):
            pos = gltf["accessors"][prim["attributes"]["POSITION"]]
            verts += pos["count"]
            if "indices" in prim:
                tris += gltf["accessors"][prim["indices"]]["count"] // 3
            else:
                tris += pos["count"] // 3
    return {"bytes": path.stat().st_size, "vertices": verts,
            "triangles": tris,
            "extensions_used": gltf.get("extensionsUsed", [])}


def _update_env_state(biome: str, **fields: Any) -> None:
    """Promote/fail a compartment in the orchestration state file."""
    state_path = Path(STATE_MOUNT) / "environment_assets_state.json"
    try:
        state = json.loads(state_path.read_text())
    except Exception:
        state = {"schema": "pokebio.environment_assets_state/1",
                 "entries": {}, "audit": []}
    entry = state.setdefault("entries", {}).setdefault(biome, {})
    entry.update(fields)
    entry["updated_at"] = datetime.now(timezone.utc).isoformat()
    state.setdefault("audit", []).append({
        "at": entry["updated_at"], "biome": biome,
        "action": fields.get("status", "decimation_update"),
        "job_id": entry.get("job_id"), "source": "decimate_function",
        "estimated_cost_usd": 0.59, "detail": fields.get("failure_reason"),
    })
    _atomic_write_json(state_path, state)


@APP.function(
    image=DECIMATE_IMAGE,
    volumes={STATE_MOUNT: STATE_VOLUME,
             WORLDFORGE_MOUNT: WORLDFORGE_VOLUME},
    env=RUNTIME_ENV,
    cpu=2.0,
    memory=8192,
    timeout=1800,
    scaledown_window=10,
    max_containers=2,
)
def decimate_compartment(biome: str, world_id: str) -> dict[str, Any]:
    """Miniaturize scene.glb -> scene-web.glb; promote entry to live."""
    import subprocess
    import tempfile
    _volume_sync("reload")
    try:
        WORLDFORGE_VOLUME.reload()
    except Exception:
        pass
    world_dir = Path(WORLDFORGE_MOUNT) / "jobs" / world_id
    src = world_dir / "scene.glb"
    out = world_dir / "scene-web.glb"
    try:
        if not src.is_file():
            raise FileNotFoundError(f"scene.glb not on Volume: {src}")
        before = _inspect_glb(src)
        if out.is_file():
            after = _inspect_glb(out)
            note = "scene-web.glb already present; promoted as-is"
        else:
            with tempfile.TemporaryDirectory() as td:
                welded = Path(td) / "welded.glb"
                simplified = Path(td) / "simplified.glb"
                tmp_out = Path(td) / "scene-web.glb"
                for cmd in (
                    ["gltf-transform", "weld", str(src), str(welded)],
                    ["gltf-transform", "simplify", str(welded),
                     str(simplified), "--ratio", "0.12",
                     "--error", "0.0015"],
                    ["gltf-transform", "meshopt", str(simplified),
                     str(tmp_out)],
                ):
                    subprocess.run(cmd, check=True,
                                   capture_output=True, text=True)
                after = _inspect_glb(tmp_out)
                if "EXT_meshopt_compression" not in \
                        after["extensions_used"]:
                    raise RuntimeError(
                        "output missing EXT_meshopt_compression")
                if after["bytes"] >= before["bytes"]:
                    raise RuntimeError("decimation did not shrink asset")
                tmp_out.replace(out)
            note = "decimated phone profile 0.12/0.0015"
        panorama = world_dir / "panorama.png"
        stats = {
            "source_bytes": before["bytes"],
            "web_bytes": after["bytes"],
            "source_triangles": before["triangles"],
            "web_triangles": after["triangles"],
            "source_vertices": before["vertices"],
            "web_vertices": after["vertices"],
        }
        if panorama.is_file():
            stats["panorama_bytes"] = panorama.stat().st_size
        proxy = f"/api/v1/worldforge/generated/worlds/{world_id}/assets"
        _update_env_state(
            biome, status="live", source_world_id=world_id,
            stats=stats, failure_reason=None,
            assets={"scene_glb": f"{proxy}/scene.glb",
                    "scene_web_glb": f"{proxy}/scene-web.glb",
                    "panorama": f"{proxy}/panorama.png"})
        try:
            WORLDFORGE_VOLUME.commit()
        except Exception:
            pass
        _volume_sync("commit")
        return {"biome": biome, "world_id": world_id, "status": "live",
                "stats": stats, "note": note}
    except Exception as exc:  # noqa: BLE001 - recorded in state
        _update_env_state(biome, status="failed",
                          failure_reason=f"decimation: {exc}")
        _volume_sync("commit")
        return {"biome": biome, "world_id": world_id,
                "status": "failed", "error": str(exc)}


@APP.function(
    image=IMAGE,
    secrets=SECRETS,
    volumes={STATE_MOUNT: STATE_VOLUME},
    env=RUNTIME_ENV,
    # Deploy-time kill switch: POKEBIO_AUTOMATION_ENABLED=0 redeploys
    # the same function without a cron schedule (manual calls still work).
    schedule=(
        modal.Cron("*/15 * * * *")
        if os.environ.get("POKEBIO_AUTOMATION_ENABLED", "1").strip().lower()
        not in {"0", "false", "no", "off"}
        else None
    ),
    cpu=1.0,
    memory=2048,
    timeout=900,
    # Cron containers gain nothing from staying warm for 15 minutes.
    scaledown_window=10,
    max_containers=1,
)
def advance_persistent_world(force: bool = False) -> dict[str, Any]:
    """Cron entrypoint: advance the persistent world every 15 minutes."""
    return _advance_world(force=force)


# Modal's deploy CLI also accepts the lowercase convention used by the
# WorldForge app.
app = APP
