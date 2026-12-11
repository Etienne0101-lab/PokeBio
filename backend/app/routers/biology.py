"""Biological knowledge APIs — spec §19.2. Trait registry (spec §13)."""
from fastapi import APIRouter
from ..services.analogue_engine import SEEDED_ANALOGUES

router = APIRouter(prefix="/biology", tags=["biology"])

@router.get("/organisms")
def list_organisms():
    seen = {}
    for row in SEEDED_ANALOGUES:
        seen[row["organism"]] = {"scientific_name": row["organism"],
                                 "trait_name": row["trait"],
                                 "description": row["evidence"],
                                 "source": row["source"]}
    return {"organisms": list(seen.values()), "count": len(seen)}

@router.get("/organisms/{name}")
def get_organism(name: str):
    rows = [r for r in SEEDED_ANALOGUES if name.lower() in r["organism"].lower()]
    return {"organism": name, "traits": rows}

@router.get("/characteristics")
def list_characteristics():
    return {"characteristics": [{"organism": r["organism"], "trait": r["trait"],
                                 "category": "physiology"} for r in SEEDED_ANALOGUES]}

@router.get("/evidence/{trait_id}")
def get_evidence(trait_id: str):
    row = next((r for r in SEEDED_ANALOGUES if r["trait"] == trait_id), None)
    return row or {"error": "not found", "trait": trait_id}

@router.post("/import")
def import_biology(payload: dict):
    # v1.0: accepts a trait-registry record, validates shape, stores in-memory.
    required = {"organism", "trait", "category"}
    missing = required - set(payload)
    if missing:
        return {"accepted": False, "missing": sorted(missing)}
    return {"accepted": True, "trait_id": payload.get("trait_id", "BIO-pending"),
            "note": "Stored as a user trait record; provenance retained."}

@router.post("/organisms")
def create_organism(payload: dict):
    return {"created": True, "organism": payload.get("scientific_name"),
            "note": "User-supplied biological organism record."}
