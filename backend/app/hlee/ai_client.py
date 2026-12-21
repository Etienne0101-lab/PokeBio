"""HLEE_API generic OpenAI-compatible client (provider unknown).

Key by env NAME only (HLEE_API); value never printed/returned/logged.
Base/model overrides: HLEE_API_BASE / HLEE_API_MODEL. Absent key or
provider failure -> labelled local deterministic fallback. GitHub
project secrets are write-only and do not reach Modal; the same value
must exist in a Modal secret attached to the backend (modal_backend_app
attaches HLEE_API only when that secret object exists, so deploy never
breaks on its absence).
"""
from __future__ import annotations
import json, os, urllib.error, urllib.request

def status():
    return {"configured": bool(os.environ.get("HLEE_API")),
            "key_env_name": "HLEE_API" if os.environ.get("HLEE_API") else None,
            "supported_env_names": ["HLEE_API"],
            "base_url": os.environ.get("HLEE_API_BASE","https://api.openai.com/v1"),
            "model": os.environ.get("HLEE_API_MODEL","gpt-4o-mini"),
            "provider": "generic_openai_compatible (provider unconfirmed)"}

def narrate(context: dict) -> dict:
    key=os.environ.get("HLEE_API")
    if not key:
        return {"source":"local_deterministic_fallback",
                "label":"HLEE_API not configured in runtime; labelled local summary",
                "summary":f"Living Forest: {context.get('weather')}, "
                          f"soil moisture {context.get('soil_moisture')}, "
                          f"creek level {context.get('creek_level')}."}
    body=json.dumps({"model":status()["model"],"messages":[
        {"role":"system","content":"Summarize this modelled forest state in 2 sentences."},
        {"role":"user","content":json.dumps(context)[:2000]}]}).encode()
    req=urllib.request.Request(status()["base_url"].rstrip("/")+"/chat/completions",
        data=body,headers={"Content-Type":"application/json",
                           "Authorization":f"Bearer {key}"})
    try:
        with urllib.request.urlopen(req,timeout=30) as r:
            d=json.loads(r.read())
        return {"source":"hlee_api","model":status()["model"],
                "summary":d["choices"][0]["message"]["content"][:1000]}
    except Exception as e:  # never surface key/headers/body
        code=getattr(e,"code",None)
        return {"source":"local_deterministic_fallback",
                "label":f"HLEE_API provider error (HTTP {code})" if code else "HLEE_API network error",
                "summary":"Labelled local fallback; environmental state unchanged."}
