"""POKÉBIO v1.0 — FastAPI application entry point."""
import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .routers import ai, analogues, behavior, biology, exports, habitats, models, organisms, physiology, pokemon, simulations
from .autopoiesis import autopoiesis_api
from .canonical_evolution import canonical_evolution_api
from .evolution import evolution_api
from .genetics import genetics_api
from .population import population_api
from .personality.api import routes as personality_routes
from .worldforge import world_api as worldforge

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
app.include_router(personality_routes.router, prefix="/api/v1")

@app.get("/health")
def health():
    return {"status": "ok", "service": "pokebio", "version": "1.0.0"}

@app.get("/")
def root():
    return {"service": "POKÉBIO v1.0", "docs": "/docs",
            "openapi": "/openapi.json",
            "note": "Canonical Pokémon data (PokéAPI) is kept separate from "
                    "biological interpretation; see /api/v1/organisms."}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
