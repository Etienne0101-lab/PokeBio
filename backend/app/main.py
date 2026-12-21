"""POKÉBIO v1.0 — FastAPI application entry point."""
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .routers import ai, ai_3d_studio, hlee, living_world, moveforge, pai, pasn, analogues, behavior, biology, environment_assets, environments, exports, habitats, models, organisms, persistent_world, physiology, pokemon, simulations, social, telemetry, worldforge_proxy
from .autopoiesis import autopoiesis_api
from .canonical_evolution import canonical_evolution_api
from .evolution import evolution_api
from .genetics import genetics_api
from .population import population_api
from .personality.api import routes as personality_routes
from .worldforge import world_api as worldforge
from .communication import api as communication_api
from .navigation import api as navigation_api

app = FastAPI(title="POKÉBIO v1.0",
              description="Biomimetic Organism Intelligence & Behavior Generation Studio. "
                          "Physiology drives behavior; behavior drives interactions; "
                          "interactions drive ecological outcomes.",
              version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("CORS_ORIGINS", "http://localhost:5173,http://localhost:3000").split(","),
    allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

for r in (pokemon, biology, analogues, organisms, physiology, behavior,
          habitats, simulations, exports, ai, models):
    app.include_router(r.router, prefix="/api/v1")
app.include_router(autopoiesis_api.router, prefix="/api/v1")
app.include_router(evolution_api.router, prefix="/api/v1")
app.include_router(genetics_api.router, prefix="/api/v1")
app.include_router(population_api.router, prefix="/api/v1")
app.include_router(canonical_evolution_api.router, prefix="/api/v1")
app.include_router(worldforge.router, prefix="/api/v1")
app.include_router(worldforge_proxy.router, prefix="/api/v1")
app.include_router(persistent_world.router, prefix="/api/v1")
app.include_router(environment_assets.router, prefix="/api/v1")
app.include_router(environments.router, prefix="/api/v1")
app.include_router(personality_routes.router, prefix="/api/v1")
app.include_router(communication_api.router, prefix="/api/v1")
app.include_router(social.router, prefix="/api/v1")
app.include_router(navigation_api.router, prefix="/api/v1")
app.include_router(telemetry.router, prefix="/api/v1")
app.include_router(ai_3d_studio.router, prefix="/api/v1")
app.include_router(hlee.router, prefix="/api/v1")
app.include_router(pai.router, prefix="/api/v1")
app.include_router(moveforge.router, prefix="/api/v1")
app.include_router(living_world.router, prefix="/api/v1")
app.include_router(pasn.router, prefix="/api/v1")

@app.get("/health")
def health():
    return {"status": "ok", "service": "pokebio", "version": "1.0.0"}

# ---------------------------------------------------------------------------
# Optional same-origin frontend serving (Modal deployment).
#
# When POKEBIO_FRONTEND_DIST points at a built frontend/dist containing
# index.html, the SPA is served from this app: hashed /assets/* files
# with immutable caching, index.html (no-cache) for / and every
# client-side route. API routes are registered above and always take
# precedence; unmatched /api/* paths still return JSON 404, never the
# SPA shell. Unset (local dev), behaviour is exactly as before: JSON
# root, Vite dev server serves the frontend separately.
# ---------------------------------------------------------------------------

_FRONTEND_DIST = Path(os.environ.get("POKEBIO_FRONTEND_DIST", ""))
_FRONTEND_INDEX = _FRONTEND_DIST / "index.html"
_SERVE_FRONTEND = bool(os.environ.get("POKEBIO_FRONTEND_DIST")) \
    and _FRONTEND_INDEX.is_file()


class _ImmutableStaticFiles(StaticFiles):
    """Hashed build assets never change under the same name."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers["Cache-Control"] = \
                "public, max-age=31536000, immutable"
        return response


if _SERVE_FRONTEND:
    _assets_dir = _FRONTEND_DIST / "assets"
    if _assets_dir.is_dir():
        app.mount("/assets", _ImmutableStaticFiles(directory=_assets_dir),
                  name="frontend-assets")

    @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    def spa_root():
        return FileResponse(_FRONTEND_INDEX, media_type="text/html",
                            headers={"Cache-Control": "no-store"})

    @app.api_route("/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def spa_fallback(full_path: str):
        # Registered last: only unmatched paths reach here. API and
        # docs namespaces keep their JSON semantics.
        if full_path == "api" or full_path.startswith("api/") \
                or full_path in {"health", "docs", "redoc", "openapi.json"}:
            raise HTTPException(status_code=404, detail="Not Found")
        # Real files at the dist root (favicon etc.), traversal-safe.
        candidate = (_FRONTEND_DIST / full_path).resolve()
        if candidate.is_file() and candidate.is_relative_to(
                _FRONTEND_DIST.resolve()):
            return FileResponse(candidate)
        # A missing file with an extension is a genuine 404, not a
        # client-side route.
        if "." in Path(full_path).name:
            raise HTTPException(status_code=404, detail="Not Found")
        return FileResponse(_FRONTEND_INDEX, media_type="text/html",
                            headers={"Cache-Control": "no-store"})
else:
    @app.get("/")
    def root():
        return {"service": "POKÉBIO v1.0", "docs": "/docs",
                "openapi": "/openapi.json",
                "note": "Canonical Pokémon data (PokéAPI) is kept separate from "
                        "biological interpretation; see /api/v1/organisms."}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
