"""Environment asset registry APIs — compartment biome scenes.

Serves registry metadata (prompt specs, status, proxy asset URLs,
decimation stats); scene binaries stream via the WorldForge proxy.

On-demand generation (Stephen, 2026-12-12): compartments generate
upon a frontend request, not all at once. POST /{biome}/request is
the tap: live returns immediately, in-flight is idempotent,
spec_only/failed passes the credit-budget guard and submits an
async WorldForge job (job id back in seconds). GET endpoints
refresh in-flight entries from worker state (request-driven; the
automation cron is never burdened). See docs/ENVIRONMENT_ASSETS.md.
Path is /environment-assets to avoid clashing with the
/environments compartments surface.
"""
from fastapi import APIRouter, HTTPException, Request

from ..services.environment_assets import registry_summary
from ..services.environment_generation import estimate_cost
from ..services.environment_orchestration import (
    IN_FLIGHT, budget_posture, merged_registry, refresh_entry,
    request_compartment,
)

router = APIRouter(prefix="/environment-assets", tags=["environment-assets"])


@router.get("")
async def get_environment_assets():
    """Registry + status summary + generation cost/budget posture.

    In-flight entries are refreshed from the worker first so the
    frontend list view converges without a separate poller.
    """
    registry = merged_registry()
    refreshed = []
    for entry in registry.get("biomes", []):
        if entry.get("status") in IN_FLIGHT:
            refreshed.append(await refresh_entry(entry["biome"]))
        else:
            refreshed.append(entry)
    registry["biomes"] = refreshed
    return {
        "schema": registry.get("schema"),
        "asset_policy": registry.get("asset_policy"),
        "summary": registry_summary(registry),
        "generation": {
            "cost_estimate": estimate_cost(),
            "budget_guard": budget_posture(),
            # Backward-compatible alias (first registry pass).
            "budget_guard_default": budget_posture(),
            "on_demand": True,
            "note": "POST /environment-assets/{biome}/request "
                    "generates a compartment on frontend request; "
                    "budget guard caps protect the free credit",
        },
        "biomes": registry.get("biomes", []),
    }


@router.get("/{biome}")
async def get_environment_asset(biome: str):
    """Full asset entry for one biome (in-flight state refreshed)."""
    entry = await refresh_entry(biome)
    if entry is None:
        raise HTTPException(
            status_code=404,
            detail=f"no environment asset entry for biome {biome!r}")
    return entry


@router.post("/{biome}/request")
async def request_environment_asset(biome: str, request: Request):
    """Generate this compartment on demand (frontend tap = approval).

    Returns {biome, status, job_id, source_world_id, assets,
    estimated_cost_usd, message, entry}. Status is one of live,
    queued, generating, decimating, budget_blocked, failed.
    Idempotent while a generation is in flight.
    """
    ua = request.headers.get("user-agent", "")[:80]
    source = f"frontend_request ({ua})" if ua else "frontend_request"
    result = await request_compartment(biome, source=source)
    if result is None:
        raise HTTPException(
            status_code=404,
            detail=f"no environment asset entry for biome {biome!r}")
    return result
