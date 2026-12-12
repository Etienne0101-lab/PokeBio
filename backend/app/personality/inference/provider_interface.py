"""Inference provider interface + env-configured OpenAI-compatible
clients (Cloudflare Workers AI primary, Groq and OpenRouter optional).

No accounts are created and no keys are stored in code: providers read
environment variables at call time. With nothing configured the router
returns a clearly labelled local fallback — it never fabricates an AI
response. Free allowances change; providers are replaceable without
touching the personality engine.
"""
from __future__ import annotations

import os
from typing import Any, Protocol

import httpx


class InferenceError(Exception):
    pass


class Provider(Protocol):
    name: str

    def configured(self) -> bool: ...
    def model(self) -> str: ...
    def complete(self, messages: list[dict[str, str]]) -> str: ...


class OpenAICompatibleProvider:
    name = "base"
    base_url = ""
    default_model = ""
    model_env = ""
    key_env = ""

    def configured(self) -> bool:
        return bool(os.environ.get(self.key_env))

    def model(self) -> str:
        return os.environ.get(self.model_env, self.default_model)

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {os.environ[self.key_env]}",
                "Content-Type": "application/json"}

    def _url(self) -> str:
        return self.base_url.rstrip("/") + "/chat/completions"

    def complete(self, messages: list[dict[str, str]]) -> str:
        if not self.configured():
            raise InferenceError(f"{self.name} not configured ({self.key_env} unset)")
        try:
            resp = httpx.post(self._url(), headers=self._headers(), timeout=30.0,
                              json={"model": self.model(), "messages": messages,
                                    "temperature": 0.4, "max_tokens": 600})
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"]
        except Exception as exc:  # network, HTTP, or shape errors
            raise InferenceError(f"{self.name} request failed: {exc}") from exc


class CloudflareProvider(OpenAICompatibleProvider):
    """Cloudflare Workers AI (primary). Needs account id + API token;
    free allocation is metered in Neurons/day (check current pricing)."""
    name = "cloudflare"
    default_model = "@cf/meta/llama-3.1-8b-instruct-fp8-fast"
    model_env = "CLOUDFLARE_MODEL"
    key_env = "CLOUDFLARE_API_TOKEN"

    def configured(self) -> bool:
        return bool(os.environ.get("CLOUDFLARE_ACCOUNT_ID")
                    and os.environ.get(self.key_env))

    def _url(self) -> str:
        account = os.environ["CLOUDFLARE_ACCOUNT_ID"]
        return (f"https://api.cloudflare.com/client/v4/accounts/{account}"
                f"/ai/v1/chat/completions")


class GroqProvider(OpenAICompatibleProvider):
    name = "groq"
    base_url = "https://api.groq.com/openai/v1"
    default_model = "openai/gpt-oss-120b"
    model_env = "GROQ_MODEL"
    key_env = "GROQ_API_KEY"


class OpenRouterProvider(OpenAICompatibleProvider):
    name = "openrouter"
    base_url = "https://openrouter.ai/api/v1"
    default_model = "meta-llama/llama-3.3-70b-instruct:free"
    model_env = "OPENROUTER_MODEL"
    key_env = "OPENROUTER_API_KEY"


PROVIDERS: list[Provider] = [CloudflareProvider(), GroqProvider(),
                             OpenRouterProvider()]


def provider_status() -> list[dict[str, Any]]:
    """Configured-or-not only — never key material."""
    return [{"provider": p.name, "configured": p.configured(),
             "model": p.model()} for p in PROVIDERS]
