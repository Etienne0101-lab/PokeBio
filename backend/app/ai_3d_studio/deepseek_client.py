"""Provider-agnostic DeepSeek-compatible client.

Key comes from the POKEBIO_API environment variable (Modal secret
``pokebio-backend-secrets``), referenced by NAME only: the value is
never printed, logged, returned, or embedded in code. Absent key ->
``configured`` is False and callers use labelled local diagnosis.
Model ids and base URL are configurable by environment.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

KEY_ENV_NAMES = ("POKEBIO_API", "DEEPSEEK_API_KEY")

# Structured engineering tools exposed to the model (function calling).
TOOL_SCHEMAS = [
    {"type": "function", "function": {
        "name": name,
        "description": desc,
        "parameters": {"type": "object", "properties": {
            "species": {"type": "string"},
            "detail": {"type": "string"}},
            "required": ["species"]}}}
    for name, desc in [
        ("inspect_mesh", "Inspect geometry/topology of a species model"),
        ("analyze_anatomy", "Analyze anatomical structure and rig"),
        ("generate_skeleton", "Plan skeleton generation (candidate)"),
        ("generate_locomotion", "Plan locomotion animation (candidate)"),
        ("generate_facial_expression", "Plan facial controls (candidate)"),
        ("render_model_turntable", "Plan visual inspection renders"),
        ("calculate_quality_score", "Compute PQI quality score"),
        ("validate_gltf_export", "Validate candidate GLB export"),
    ]]


class DeepSeekClient:
    def __init__(self) -> None:
        self._key = next((os.environ[n] for n in KEY_ENV_NAMES
                          if os.environ.get(n)), None)
        self.base_url = os.environ.get(
            "POKEBIO_API_BASE", "https://api.deepseek.com").rstrip("/")
        self.model_routine = os.environ.get(
            "POKEBIO_API_MODEL", "deepseek-chat")
        self.model_complex = os.environ.get(
            "POKEBIO_API_MODEL_COMPLEX", self.model_routine)
        self.timeout_s = float(os.environ.get("POKEBIO_API_TIMEOUT_S",
                                              "20"))

    @property
    def configured(self) -> bool:
        """Presence boolean only — never the value."""
        return bool(self._key)

    def status(self) -> dict[str, Any]:
        return {"configured": self.configured,
                "provider": "deepseek-compatible",
                "key_env_name": "POKEBIO_API",
                "model_routine": self.model_routine,
                "model_complex": self.model_complex,
                "tool_calling": True,
                "label": ("configured via environment secret"
                          if self.configured else
                          "unconfigured: POKEBIO_API not present in "
                          "backend environment; local deterministic "
                          "diagnosis is used and labelled")}

    def chat(self, system: str, user: str,
             complex_task: bool = False) -> dict[str, Any]:
        """One bounded chat completion. Raises on any failure; the
        caller falls back to labelled local diagnosis."""
        if not self.configured:
            raise RuntimeError("deepseek unconfigured")
        payload = {
            "model": (self.model_complex if complex_task
                      else self.model_routine),
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user[:6000]}],
            "tools": TOOL_SCHEMAS,
            "temperature": 0.2,
            "max_tokens": 1200,
        }
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {self._key}"},
            method="POST")
        with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
            data = json.load(resp)
        msg = data["choices"][0]["message"]
        return {"content": (msg.get("content") or "")[:4000],
                "tool_calls": [
                    {"name": tc["function"]["name"],
                     "arguments": tc["function"].get("arguments", "")[:500]}
                    for tc in (msg.get("tool_calls") or [])][:8],
                "model": payload["model"]}
