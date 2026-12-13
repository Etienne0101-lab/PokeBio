"""Environment asset registry + generation orchestration tests."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from fastapi.testclient import TestClient

from app.main import app
from app.services.environment_assets import (
    BIOME_SPECS, STATUSES, build_registry, derive_prompt_spec,
    get_biome_entry, load_registry, registry_summary,
)
from app.services.environment_generation import (
    budget_guard, build_job_payload, can_transition, estimate_cost,
    transition,
)
import decimate_world

client = TestClient(app)


def test_registry_covers_catalogue_with_valid_statuses():
    registry = load_registry()
    assert {e["biome"] for e in registry["biomes"]} == set(BIOME_SPECS)
    for e in registry["biomes"]:
        assert e["status"] in STATUSES
        assert e["prompt_spec"]["prompt"]
        assert e["decimation"]["profile"] in decimate_world.PROFILES
    summary = registry_summary(registry)
    assert summary["total_biomes"] == len(BIOME_SPECS)
    assert summary["live_biomes"] == ["grassland"]


def test_live_world_entry_has_real_stats_and_proxy_urls():
    e = get_biome_entry("grassland")
    assert e["status"] == "live"
    assert e["source_world_id"] == "hw-24dbc464315e"
    assert e["stats"]["source_bytes"] == 325_588_728
    assert e["stats"]["web_bytes"] == 7_373_272
    assert e["assets"]["scene_web_glb"].endswith(
        "/worlds/hw-24dbc464315e/assets/scene-web.glb")
    # No binaries bundled: URLs are proxy paths, never file paths.
    assert all(v.startswith("/api/v1/") for v in e["assets"].values())


def test_prompt_spec_derivation_is_deterministic():
    for biome in BIOME_SPECS:
        assert derive_prompt_spec(biome) == derive_prompt_spec(biome)
    cave = derive_prompt_spec("cave")["prompt"]
    assert "bioluminescent" in cave  # light_level 0.1
    assert "bright midday" in derive_prompt_spec("desert")["prompt"]


def test_decimation_profiles_ordered_and_sane():
    p = decimate_world.PROFILES
    assert p["lite"][0] < p["phone"][0] < p["balanced"][0]
    assert p["lite"][2] < p["phone"][2] < p["balanced"][2]
    assert p["phone"][:2] == (0.12, 0.0015)  # measured profile


def test_lifecycle_forward_only_with_failure_return():
    assert transition("spec_only", "queued") == "queued"
    assert transition("generating", "spec_only") == "spec_only"
    assert not can_transition("live", "queued")
    assert not can_transition("spec_only", "live")
    try:
        transition("queued", "live")
        raise AssertionError("illegal transition accepted")
    except ValueError:
        pass


def test_cost_estimate_brackets_measured_anchor():
    est = estimate_cost()
    lo, hi = est["est_cost_usd"]
    assert lo <= est["measured_anchor_usd"] <= hi
    assert 0.3 < lo < hi < 1.0  # ~$0.35-0.70/world on A100-40GB


def test_budget_guard_caps_and_reserve():
    assert budget_guard(0)["allowed"]
    assert not budget_guard(12)["allowed"]  # monthly cap
    tight = budget_guard(11, max_worlds_per_month=100,
                         reserve_fraction=0.9)
    assert not tight["allowed"]  # reserve breach
    assert budget_guard(0)["requires_stephen_approval"]


def test_job_payload_carries_spec_and_approval_gate():
    payload = build_job_payload("wetland")
    assert payload["async"] is True
    assert payload["metadata"]["biome"] == "wetland"
    assert payload["metadata"]["requires_stephen_approval"]
    assert payload["prompt"] == derive_prompt_spec("wetland")["prompt"]


def test_api_endpoints():
    r = client.get("/api/v1/environment-assets")
    assert r.status_code == 200
    body = r.json()
    assert body["summary"]["total_biomes"] == len(BIOME_SPECS)
    assert body["generation"]["budget_guard_default"]["allowed"]
    r = client.get("/api/v1/environment-assets/grassland")
    assert r.status_code == 200 and r.json()["status"] == "live"
    assert client.get("/api/v1/environment-assets/nope").status_code == 404


def test_registry_file_matches_builder():
    on_disk = load_registry()
    built = build_registry()
    assert [e["biome"] for e in on_disk["biomes"]] == \
           [e["biome"] for e in built["biomes"]]
