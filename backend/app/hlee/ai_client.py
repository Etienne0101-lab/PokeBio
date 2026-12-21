"""HLEE_API client: Gemini (Stephen confirmed 2026-12-21, separate key).

Key by env NAME only (HLEE_API); value never printed/returned/logged.
Gemini OpenAI-compatible endpoint by default; HLEE_API_BASE /
HLEE_API_MODEL / HLEE_API_MODEL_COMPLEX overrides win. Model 404s
(model unavailable to this key/project, as seen in P3DES) fall through
a fallback chain unless a model override is set. Absent key or
provider failure -> labelled local deterministic fallback. GitHub
project secrets are write-only and do not reach Modal; the same value
must exist in a Modal secret named HLEE_API containing variable
HLEE_API (modal_backend_app attaches it only when that secret object
exists, so deploy never breaks on its absence).
"""
from __future__ import annotations
import json, os, urllib.error, urllib.request

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/openai"
MODEL_ROUTINE = "gemini-3-flash-preview"
MODEL_COMPLEX = "gemini-3-pro-preview"
# 404-only fallback chain (P3DES-proven order).
FALLBACK_MODELS = ("gemini-3-flash-preview", "gemini-2.5-flash",
                   "gemini-2.5-flash-lite", "gemini-2.0-flash")


def status():
    return {"configured": bool(os.environ.get("HLEE_API")),
            "key_env_name": "HLEE_API" if os.environ.get("HLEE_API") else None,
            "supported_env_names": ["HLEE_API"],
            "provider": "gemini",
            "base_url": os.environ.get("HLEE_API_BASE", GEMINI_BASE),
            "model": os.environ.get("HLEE_API_MODEL", MODEL_ROUTINE),
            "model_complex": os.environ.get("HLEE_API_MODEL_COMPLEX",
                                            MODEL_COMPLEX)}


def _model_chain(complex_: bool) -> list:
    st = status()
    if os.environ.get("HLEE_API_MODEL") or (
            complex_ and os.environ.get("HLEE_API_MODEL_COMPLEX")):
        return [st["model_complex"] if complex_ else st["model"]]
    head = MODEL_COMPLEX if complex_ else MODEL_ROUTINE
    return [head] + [m for m in FALLBACK_MODELS if m != head]


def _local_fallback(context: dict, label: str) -> dict:
    return {"source": "local_deterministic_fallback", "label": label,
            "summary": f"Living Forest: {context.get('weather')}, "
                       f"soil moisture {context.get('soil_moisture')}, "
                       f"creek level {context.get('creek_level')}."}


def narrate(context: dict, complex_: bool = False) -> dict:
    key = os.environ.get("HLEE_API")
    if not key:
        return _local_fallback(
            context, "HLEE_API not configured in runtime; labelled local summary")
    base = status()["base_url"].rstrip("/")
    last_code = None
    for model in _model_chain(complex_):
        body = json.dumps({"model": model, "messages": [
            {"role": "system",
             "content": "Summarize this modelled forest state in 2 sentences."},
            {"role": "user", "content": json.dumps(context)[:2000]}]}).encode()
        req = urllib.request.Request(
            base + "/chat/completions", data=body,
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {key}"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                d = json.loads(r.read())
            return {"source": "gemini", "model": model,
                    "summary": d["choices"][0]["message"]["content"][:1000]}
        except urllib.error.HTTPError as e:  # never surface key/headers/body
            last_code = e.code
            if e.code != 404:
                break
            continue  # model unavailable to this key/project; try next
        except Exception:
            last_code = None
            break
    label = (f"HLEE_API Gemini provider error (HTTP {last_code})"
             if last_code else "HLEE_API Gemini network error")
    return _local_fallback(context, label + "; labelled local fallback")
