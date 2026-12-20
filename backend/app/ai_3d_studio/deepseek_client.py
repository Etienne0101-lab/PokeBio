"""Provider-agnostic DeepSeek-compatible client.

Key comes from the environment (Modal secret
``pokebio-backend-secrets``), referenced by NAME only: the value is
never printed, logged, returned, or embedded in code. Preferred env
name is ``pokebio6ai_api`` (matching Stephen's GitHub project secret
name), then ``POKEBIO_API`` / ``DEEPSEEK_API_KEY``. Note: GitHub
Actions secrets are write-only and do not reach Modal — the same
value must be added to the Modal secret for runtime use. Absent key
-> ``configured`` is False and callers use labelled local diagnosis.
Model ids and base URL are configurable by environment.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

KEY_ENV_NAMES = ("Pokebio6ai_api", "pokebio6ai_api",
                 "POKEBIO_API", "DEEPSEEK_API_KEY")
GEMINI_KEY_ENV_NAMES = ("Pokebio6ai_api", "pokebio6ai_api")
PROVIDER_DEFAULTS = {
    "gemini": {"base_url": "https://generativelanguage.googleapis.com"
                           "/v1beta/openai",
               "model_routine": "gemini-3-flash-preview",
               "model_complex": "gemini-3-pro-preview"},
    "deepseek": {"base_url": "https://api.deepseek.com",
                 "model_routine": "deepseek-chat",
                 "model_complex": "deepseek-chat"},
}


class DeepSeekProviderError(RuntimeError):
    """Provider failure with status + error type/message only.

    Never carries the key, request headers, or raw response body.
    """

    def __init__(self, status: int | None, error_type: str,
                 message: str, provider: str = "deepseek") -> None:
        self.status = status
        self.error_type = error_type[:80]
        self.message = message[:300]
        self.provider = provider
        where = f"HTTP {status}" if status else "network error"
        super().__init__(
            f"{provider} provider error ({where}, "
            f"{self.error_type}): {self.message}")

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
        self._key_env_name = next(
            (n for n in KEY_ENV_NAMES if os.environ.get(n)), None)
        self._key = (os.environ[self._key_env_name]
                     if self._key_env_name else None)
        # Stephen confirmed 2026-12-19: Pokebio6ai_api value is a
        # Gemini key; POKEBIO_API remains the DeepSeek key.
        self.provider = ("gemini" if self._key_env_name
                         in GEMINI_KEY_ENV_NAMES else "deepseek")
        defaults = PROVIDER_DEFAULTS[self.provider]
        self.base_url = os.environ.get(
            "POKEBIO_API_BASE", defaults["base_url"]).rstrip("/")
        self.model_routine = os.environ.get(
            "POKEBIO_API_MODEL", defaults["model_routine"])
        self.model_complex = os.environ.get(
            "POKEBIO_API_MODEL_COMPLEX", defaults["model_complex"])
        self.timeout_s = float(os.environ.get("POKEBIO_API_TIMEOUT_S",
                                              "20"))

    @property
    def configured(self) -> bool:
        """Presence boolean only — never the value."""
        return bool(self._key)

    def status(self) -> dict[str, Any]:
        return {"configured": self.configured,
                "provider": self.provider,
                "key_env_name": self._key_env_name,
                "key_env_names_supported": list(KEY_ENV_NAMES),
                "model_routine": self.model_routine,
                "model_complex": self.model_complex,
                "tool_calling": True,
                "base_url": self.base_url,
                "label": (f"configured via environment secret "
                          f"({self._key_env_name})"
                          if self.configured else
                          "unconfigured: none of pokebio6ai_api / "
                          "POKEBIO_API / DEEPSEEK_API_KEY present in "
                          "backend environment; local deterministic "
                          "diagnosis is used and labelled")}

    def chat(self, system: str, user: str,
             complex_task: bool = False) -> dict[str, Any]:
        """One bounded chat completion. Raises on any failure; the
        caller falls back to labelled local diagnosis."""
        if not self.configured:
            raise RuntimeError("provider unconfigured")
        primary = (self.model_complex if complex_task
                   else self.model_routine)
        candidates = [primary]
        if self.provider == "gemini" and not os.environ.get(
                "POKEBIO_API_MODEL"):
            for alt in ("gemini-3-flash-preview", "gemini-2.5-flash",
                        "gemini-2.5-flash-lite", "gemini-2.0-flash"):
                if alt not in candidates:
                    candidates.append(alt)
        last_error = None
        for model in candidates:
            try:
                return self._chat_once(system, user, model)
            except DeepSeekProviderError as exc:
                last_error = exc
                if exc.status != 404:
                    raise
        raise last_error

    def _chat_once(self, system: str, user: str,
                   model: str) -> dict[str, Any]:
        payload = {
            "model": model,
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
        try:
            with urllib.request.urlopen(
                    req, timeout=self.timeout_s) as resp:
                data = json.load(resp)
        except urllib.error.HTTPError as exc:
            raise self._provider_error(exc) from None
        except urllib.error.URLError as exc:
            raise DeepSeekProviderError(
                None, "url_error", self._scrub(str(exc.reason)),
                provider=self.provider) from None
        msg = data["choices"][0]["message"]
        return {"content": (msg.get("content") or "")[:4000],
                "tool_calls": [
                    {"name": tc["function"]["name"],
                     "arguments": tc["function"].get("arguments", "")[:500]}
                    for tc in (msg.get("tool_calls") or [])][:8],
                "model": payload["model"],
                "provider": self.provider}

    # -- error surfacing (status/type/message only, never the key) ----
    def _scrub(self, text: str) -> str:
        if self._key:
            text = text.replace(self._key, "[redacted]")
        return text.strip()[:300]

    def _provider_error(
            self, exc: urllib.error.HTTPError) -> DeepSeekProviderError:
        error_type, message = "http_error", exc.reason or ""
        try:
            body = json.loads(exc.read(4096).decode(
                "utf-8", "replace"))
            if isinstance(body, list) and body:
                body = body[0]
            err = body.get("error") or {} if isinstance(
                body, dict) else {}
            if isinstance(err, dict):
                error_type = str(err.get("type") or err.get("status")
                                 or err.get("code") or error_type)
                message = str(err.get("message") or message)
            elif err:
                message = str(err)
        except Exception:
            pass  # non-JSON body: status + reason is all we surface
        return DeepSeekProviderError(
            exc.code, self._scrub(error_type), self._scrub(message),
            provider=self.provider)
