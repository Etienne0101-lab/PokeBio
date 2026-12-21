"""GAME_ENGINE_API: dedicated Gemini assistant for LWEE player
interaction. Schema-validated proposals only — never mutates state.
Deterministic fallback keeps LWEE fully functional AI-disabled.
Event-triggered only (explicit ai-propose calls), budget-capped in
core, response-cached here. Key by env name only; never surfaced.
"""
from __future__ import annotations

import hashlib
import json
import os
import urllib.error
import urllib.request

BASE = "https://generativelanguage.googleapis.com/v1beta/openai"
ROUTINE = "gemini-3-flash-preview"
COMPLEX = "gemini-3-pro-preview"
_CACHE: dict[str, dict] = {}


def status() -> dict:
    key = os.environ.get("GAME_ENGINE_API")
    return {"provider": "gemini", "configured": bool(key),
            "key_env_name": "GAME_ENGINE_API" if key else None,
            "base_url": os.environ.get("GAME_ENGINE_API_BASE", BASE),
            "model": os.environ.get("GAME_ENGINE_API_MODEL", ROUTINE),
            "model_complex": os.environ.get(
                "GAME_ENGINE_API_MODEL_COMPLEX", COMPLEX),
            "mutates_state": False, "event_triggered_only": True}


def _chain(complex_: bool) -> list[str]:
    override = os.environ.get("GAME_ENGINE_API_MODEL")
    if override:
        return [override]
    head = COMPLEX if complex_ else ROUTINE
    return [head, ROUTINE, "gemini-2.5-flash", "gemini-2.5-flash-lite",
            "gemini-2.0-flash"]


def propose(context: dict, complex_: bool = False) -> dict:
    """Return {source, model?, proposal:{tone,suggested_action,
    rationale}} or labelled deterministic fallback."""
    cache_key = hashlib.sha256(json.dumps(
        context, sort_keys=True, default=str).encode()).hexdigest()
    if cache_key in _CACHE:
        return {**_CACHE[cache_key], "cached": True}
    key = os.environ.get("GAME_ENGINE_API")
    if not key:
        return {"source": "deterministic_fallback",
                "label": "GAME_ENGINE_API not configured in runtime"}
    base = status()["base_url"].rstrip("/")
    last_code = None
    for model in _chain(complex_):
        body = json.dumps({"model": model, "messages": [
            {"role": "system", "content":
             "You assist a biologically-grounded artificial-life "
             "experience. Reply ONLY with JSON "
             '{"tone":str,"suggested_action":str,"rationale":str} '
             "proposing how the player might interact. The organism "
             "decides; never claim control or consciousness."},
            {"role": "user", "content": json.dumps(context)[:2000]}],
            "response_format": {"type": "json_object"}}).encode()
        req = urllib.request.Request(
            base + "/chat/completions", data=body,
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {key}"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                d = json.loads(r.read())
            raw = d["choices"][0]["message"]["content"]
            parsed = json.loads(raw)
            # schema validation: exact bounded string fields
            proposal = {k: str(parsed[k])[:500] for k in
                        ("tone", "suggested_action", "rationale")}
            out = {"source": "gemini", "model": model,
                   "proposal": proposal}
            if len(_CACHE) > 200:
                _CACHE.clear()
            _CACHE[cache_key] = out
            return out
        except urllib.error.HTTPError as e:  # never surface key/body
            last_code = e.code
            # 404 = model unavailable for this key; 429/5xx = transient
            # provider overload (common on preview models). Both fall
            # through to the next model in the chain; auth/client
            # errors (400/401/403) stop immediately.
            if e.code not in (404, 429, 500, 502, 503, 504):
                break
        except Exception:
            break
    return {"source": "deterministic_fallback",
            "label": f"GAME_ENGINE_API provider error (HTTP {last_code})"
                     if last_code else "GAME_ENGINE_API network/schema error"}
