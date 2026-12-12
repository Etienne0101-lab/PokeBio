"""Same-origin proxy for the WorldForge (HunyuanWorld) worker API.

The worker API (Modal) sends no CORS headers, so a browser served
from the PokeBio backend origin cannot fetch world metadata or
assets directly ("TypeError: Failed to fetch", seen live
2026-12-12). This router proxies the worker under the backend's own
origin:

    GET /api/v1/worldforge/generated/health
    GET /api/v1/worldforge/generated/worlds
    GET /api/v1/worldforge/generated/worlds/{world_id}
    GET /api/v1/worldforge/generated/worlds/{world_id}/assets/{name}
    GET /api/v1/worldforge/generated/jobs/{job_id}

The ``generated`` segment keeps these distinct from the backend's
own local worlds at /api/v1/worldforge/worlds (Living Forest etc.),
which are untouched.

Upstream base: env WORLDFORGE_ENDPOINT_URL, else MODAL_ENDPOINT_URL
(already set by the Modal backend deployment), else the deployed
worker URL. Asset responses stream with Range passthrough so the
~310 MB scene GLB is never buffered in backend memory. Errors are
mapped honestly: upstream status/body pass through; transport
failures become 502 with detail. Nothing here writes to simulation
persistence, the trait ledger, or automation state.
"""
from __future__ import annotations

import os
import re
from typing import Any, Optional

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.background import BackgroundTask

router = APIRouter(prefix="/worldforge/generated", tags=["worldforge-generated"])

DEFAULT_UPSTREAM = (
    "https://ecosparkinnovationsllc--pokebio-worldforge-api"
    ".us-east.modal.run"
)
PROXY_PREFIX = "/api/v1/worldforge/generated"

# World ids / asset names: single path segment, no traversal.
_SEGMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

_JSON_TIMEOUT = httpx.Timeout(connect=10.0, read=45.0, write=10.0, pool=10.0)
_STREAM_TIMEOUT = httpx.Timeout(connect=10.0, read=120.0, write=10.0, pool=10.0)

# Test seam: tests monkeypatch this to inject an httpx.MockTransport.
_transport: Optional[httpx.AsyncBaseTransport] = None


def upstream_base() -> str:
    return (
        os.environ.get("WORLDFORGE_ENDPOINT_URL")
        or os.environ.get("MODAL_ENDPOINT_URL")
        or DEFAULT_UPSTREAM
    ).rstrip("/")


def _client(timeout: httpx.Timeout) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=upstream_base(), timeout=timeout,
        transport=_transport, follow_redirects=True)


def _check_segment(value: str, label: str) -> str:
    if not _SEGMENT.match(value) or ".." in value:
        raise HTTPException(status_code=400, detail=f"bad {label}")
    return value


def _rewrite_asset_urls(node: Any) -> Any:
    """Point worker-relative asset paths back through this proxy."""
    if isinstance(node, str):
        if node.startswith("/worlds/"):
            return PROXY_PREFIX + node
        return node
    if isinstance(node, dict):
        return {k: _rewrite_asset_urls(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_rewrite_asset_urls(v) for v in node]
    return node


async def _proxy_json(path: str) -> JSONResponse:
    try:
        async with _client(_JSON_TIMEOUT) as client:
            resp = await client.get(path)
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"worldforge worker unreachable: {exc}") from exc
    try:
        payload = resp.json()
    except ValueError:
        payload = {"detail": resp.text[:500]}
    if resp.status_code == 200:
        payload = _rewrite_asset_urls(payload)
    return JSONResponse(status_code=resp.status_code, content=payload)


@router.get("/health")
async def generated_health():
    """Worker health, proxied (adds proxy/upstream provenance)."""
    result = await _proxy_json("/health")
    if result.status_code == 200:
        import json
        payload = json.loads(result.body)
        payload["proxy"] = "pokebio-backend"
        payload["upstream"] = upstream_base()
        return JSONResponse(content=payload)
    return result


@router.get("/worlds")
async def generated_worlds():
    """List generated worlds.

    The worker API has no list endpoint (verified 2026-12-12:
    GET /worlds -> 404); say so honestly and surface configured
    known world ids instead of inventing a catalogue.
    """
    try:
        async with _client(_JSON_TIMEOUT) as client:
            resp = await client.get("/worlds")
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"worldforge worker unreachable: {exc}") from exc
    if resp.status_code == 200:
        return JSONResponse(content=_rewrite_asset_urls(resp.json()))
    known = [w.strip() for w in os.environ.get(
        "WORLDFORGE_KNOWN_WORLD_IDS", "hw-24dbc464315e").split(",")
        if w.strip()]
    return {
        "worlds": [{"world_id": w} for w in known],
        "list_supported": False,
        "note": "worker API has no list endpoint; fetch metadata "
                "by world_id. known_world_ids come from "
                "WORLDFORGE_KNOWN_WORLD_IDS config.",
    }


@router.get("/worlds/{world_id}")
async def generated_world(world_id: str):
    _check_segment(world_id, "world_id")
    return await _proxy_json(f"/worlds/{world_id}")


@router.get("/jobs/{job_id}")
async def generated_job(job_id: str):
    _check_segment(job_id, "job_id")
    return await _proxy_json(f"/jobs/{job_id}")


@router.get("/worlds/{world_id}/assets/{filename}")
async def generated_asset(world_id: str, filename: str, request: Request):
    """Stream a world asset (panorama / scene GLB) with Range support."""
    _check_segment(world_id, "world_id")
    _check_segment(filename, "filename")
    headers = {}
    for name in ("range", "if-range", "if-none-match", "if-modified-since"):
        if name in request.headers:
            headers[name] = request.headers[name]
    client = _client(_STREAM_TIMEOUT)
    req = client.build_request(
        "GET", f"/worlds/{world_id}/assets/{filename}", headers=headers)
    try:
        resp = await client.send(req, stream=True)
    except httpx.HTTPError as exc:
        await client.aclose()
        raise HTTPException(
            status_code=502,
            detail=f"worldforge worker unreachable: {exc}") from exc

    passthrough = {}
    for name in ("content-type", "content-length", "content-range",
                 "accept-ranges", "etag", "last-modified",
                 "content-disposition"):
        if name in resp.headers:
            passthrough[name] = resp.headers[name]
    passthrough.setdefault("accept-ranges", "bytes")

    async def _close():
        await resp.aclose()
        await client.aclose()

    return StreamingResponse(
        resp.aiter_raw(), status_code=resp.status_code,
        headers=passthrough, background=BackgroundTask(_close))
