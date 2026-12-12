"""UORIE M1 — model registry, locomotion classification, API."""
import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from app.services.model_registry import (
    LICENCE_CLASS, LOCOMOTION_FAMILIES, classify_locomotion,
    get_species_entry, load_registry, registry_coverage,
)

client = TestClient(app)
REGISTRY = load_registry()
SPECIES = REGISTRY["species"]


def test_registry_covers_gen1_151():
    assert len(SPECIES) == 151
    assert [e["species_id"] for e in SPECIES] == list(range(1, 152))


def test_manifest_schema_and_licence_policy():
    for entry in SPECIES:
        assert entry["licence_class"] == LICENCE_CLASS
        assert entry["format"] == "glb"
        assert entry["model_url"].endswith(
            f"/models/opt/regular/{entry['species_id']}.glb")
        assert entry["model_url_fallback"].startswith(
            "https://raw.githubusercontent.com/")
        assert entry["animation_status"] in (
            "clips", "rigged_no_clips", "static", "missing")
        assert entry["locomotion"]["family"] in LOCOMOTION_FAMILIES
        assert entry["locomotion"]["provenance"]
        assert 0 < entry["locomotion"]["confidence"] <= 1
        assert entry["scale_m"] > 0
        assert entry["collider"]["radius_m"] > 0
        assert entry["sensory"]["vision_m"] > 0
        assert entry["interaction_capabilities"]


def test_no_model_binaries_in_repo_data():
    data_dir = Path(__file__).resolve().parent.parent / "data"
    assert not list(data_dir.rglob("*.glb"))


def test_coverage_counts_consistent():
    coverage = registry_coverage(REGISTRY)
    assert coverage["total"] == 151
    assert sum(coverage["by_animation_status"].values()) == 151
    assert sum(coverage["by_locomotion_family"].values()) == 151
    # Verified live 2026-12-12: every Gen 1 model exists at the source.
    assert coverage["missing"] == []


def test_classification_spot_checks():
    expected = {
        "pikachu": ("bipedal", None),
        "bulbasaur": ("quadrupedal", "plant"),
        "pidgeotto": ("avian", None),
        "gyarados": ("aquatic", "serpentine"),
        "onix": ("serpentine", None),
        "ditto": ("amorphous", None),
        "magnemite": ("floating", None),
        "squirtle": ("bipedal", "aquatic"),
    }
    for name, (family, secondary) in expected.items():
        entry = get_species_entry(name)
        assert entry is not None, name
        assert entry["locomotion"]["family"] == family, name
        assert entry["locomotion"]["secondary_family"] == secondary, name


def test_rule_classifier_fallback():
    result = classify_locomotion(999, ["bug", "flying"], "forest", {})
    assert (result["family"], result["secondary_family"]) == ("insectoid", "avian")
    assert result["provenance"] == "rule_based_types_habitat_ecology"
    result = classify_locomotion(999, ["water"], "sea", {"aquatic": True})
    assert result["family"] == "aquatic"


def test_models_api_summary():
    resp = client.get("/api/v1/models")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["coverage"]["total"] == 151
    assert len(payload["species"]) == 151


def test_models_api_species_by_name_and_dex():
    by_name = client.get("/api/v1/models/pikachu")
    by_dex = client.get("/api/v1/models/25")
    assert by_name.status_code == by_dex.status_code == 200
    assert by_name.json() == by_dex.json()
    entry = by_name.json()
    assert entry["species_id"] == 25
    assert entry["locomotion"]["family"] == "bipedal"
    assert entry["licence_class"] == LICENCE_CLASS


def test_models_api_unknown_404():
    assert client.get("/api/v1/models/missingno").status_code == 404
    assert client.get("/api/v1/models/152").status_code == 404


def test_registry_file_deterministic_shape():
    raw = json.loads(
        (Path(__file__).resolve().parent.parent
         / "data" / "model_registry.json").read_text())
    assert raw["count"] == 151
    assert raw["schema"] == "pokebio.model_registry/v1"
