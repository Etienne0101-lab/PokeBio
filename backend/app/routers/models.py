"""UORIE M1 — 3D model registry APIs.

Models are URL-loaded at runtime only (development_only_url_load);
this API serves manifest metadata, never model binaries. See
docs/UORIE.md for the asset policy.
"""
from fastapi import APIRouter, HTTPException

from ..services.model_registry import (
    get_species_entry, load_registry, registry_coverage,
)

router = APIRouter(prefix="/models", tags=["models"])


@router.get("")
def get_models():
    """Registry summary + Gen 1 coverage (exist/rigged/animated)."""
    registry = load_registry()
    return {
        "schema": registry.get("schema"),
        "generation": registry.get("generation"),
        "coverage": registry_coverage(registry),
        "species": [
            {
                "species_id": e["species_id"],
                "name": e["name"],
                "animation_status": e["animation_status"],
                "locomotion_family": e["locomotion"]["family"],
                "model_url": e["model_url"],
            }
            for e in registry.get("species", [])
        ],
    }


@router.get("/{species}")
def get_model(species: str):
    """Full manifest entry for one species (name or dex number)."""
    entry = get_species_entry(species)
    if entry is None:
        raise HTTPException(
            status_code=404,
            detail=f"no model manifest entry for {species!r} "
                   f"(registry covers Gen 1 dex 1-151)")
    return entry
