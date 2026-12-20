"""P3DES studio tests: PQI, defects, governance, unconfigured client."""
import os

os.environ.setdefault("POKEBIO_STATE_DIR", "/tmp/p3des-test-state")

from app.ai_3d_studio import agents as agents_mod
from app.ai_3d_studio import blender_worker, diagnostics
from app.ai_3d_studio.deepseek_client import (DeepSeekClient,
                                               DeepSeekProviderError)
from app.ai_3d_studio.studio import BENCHMARK_FIVE, Studio


def test_pqi_weights_and_benchmark():
    assert abs(sum(diagnostics.PQI_WEIGHTS.values()) - 1.0) < 1e-9
    s = Studio()
    assert len(s.species) == 151
    for sp in BENCHMARK_FIVE:
        rec = s.species_record(sp)
        assert 0 <= rec["pqi"]["pqi"] <= 100
        assert set(rec["pqi"]["dimensions"]) == set(
            diagnostics.PQI_WEIGHTS)


def test_agents_and_assignment_coverage():
    assert len(agents_mod.AGENTS) == 8
    for kind in diagnostics.defect.__globals__["DEFECT_KINDS"]:
        agent, operation, _, priority = agents_mod.assign(
            {"kind": kind, "severity": "high"})
        assert agent in {a["id"] for a in agents_mod.AGENTS}
        assert operation in blender_worker.OPERATIONS
        assert priority == 75


def test_plan_governance_never_auto_applies():
    s = Studio()
    plan = s.refinement_plan("pikachu", "improve tail articulation")
    assert plan["status"] == "awaiting_stephen_decision"
    assert plan["governance"] == {"auto_apply": False,
                                  "auto_deploy": False,
                                  "auto_push": False}
    assert plan["rsi_candidate"]["approved"] is False
    assert plan["rsi_candidate"]["applied"] is False
    assert all(t["candidate_only"] for t in plan["tasks"])
    assert all(t["blender_plan"]["candidate_working_copy_only"]
               for t in plan["tasks"])


def test_diagnose_unconfigured_is_labelled_local(monkeypatch):
    monkeypatch.delenv("pokebio6ai_api", raising=False)
    monkeypatch.delenv("POKEBIO_API", raising=False)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    client = DeepSeekClient()
    assert client.configured is False
    assert "unconfigured" in client.status()["label"]
    s = Studio()
    s.client = client
    d = s.diagnose("bulbasaur")
    assert d["diagnosis"]["source"] == "local_deterministic"


def test_blender_dry_run_honest():
    st = blender_worker.status()
    assert st["operations_registered"] >= 30
    plan = blender_worker.operation_plan("generate_skeleton", "oddish")
    assert plan["candidate_working_copy_only"] is True
    if not st["available"]:
        assert plan["execution"] == "dry_run"
        assert blender_worker.run_operation(
            "inspect_mesh", "/nonexistent.glb")["executed"] is False


def test_unknown_species():
    s = Studio()
    try:
        s.species_record("missingno")
        raise AssertionError("expected KeyError")
    except KeyError:
        pass


def test_provider_error_surfaces_status_without_key(monkeypatch):
    import io
    import json
    import urllib.error
    import urllib.request

    monkeypatch.setenv("POKEBIO_API", "test-key-not-real")
    client = DeepSeekClient()
    body = json.dumps({"error": {
        "type": "authentication_error",
        "message": "Authentication Fails, key test-key-not-real bad",
        "code": "invalid_request_error"}}).encode()

    def boom(req, timeout=None):
        raise urllib.error.HTTPError(
            req.full_url, 401, "Unauthorized", {}, io.BytesIO(body))

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    try:
        client.chat("s", "u")
        raise AssertionError("expected DeepSeekProviderError")
    except DeepSeekProviderError as exc:
        assert exc.status == 401
        assert exc.error_type == "authentication_error"
        assert "Authentication Fails" in str(exc)
        assert "test-key-not-real" not in str(exc)
        assert "[redacted]" in str(exc)


def test_pokebio6ai_api_env_priority_and_status_name(monkeypatch):
    monkeypatch.setenv("POKEBIO_API", "fallback-not-real")
    monkeypatch.setenv("pokebio6ai_api", "preferred-not-real")
    client = DeepSeekClient()
    assert client.configured is True
    st = client.status()
    assert st["key_env_name"] == "pokebio6ai_api"
    assert "preferred-not-real" not in str(st)
    monkeypatch.delenv("pokebio6ai_api")
    assert DeepSeekClient().status()["key_env_name"] == "POKEBIO_API"


def test_gemini_provider_selection_and_overrides(monkeypatch):
    for n in ("Pokebio6ai_api", "pokebio6ai_api", "POKEBIO_API",
              "DEEPSEEK_API_KEY", "POKEBIO_API_BASE",
              "POKEBIO_API_MODEL", "POKEBIO_API_MODEL_COMPLEX"):
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setenv("Pokebio6ai_api", "gemini-not-real")
    c = DeepSeekClient()
    assert c.provider == "gemini"
    assert c.base_url.endswith("/v1beta/openai")
    assert c.model_routine == "gemini-3-flash-preview"
    assert c.model_complex == "gemini-3-pro-preview"
    assert c.status()["provider"] == "gemini"
    monkeypatch.setenv("POKEBIO_API_MODEL", "custom-model")
    assert DeepSeekClient().model_routine == "custom-model"
    monkeypatch.delenv("Pokebio6ai_api")
    monkeypatch.delenv("POKEBIO_API_MODEL")
    monkeypatch.setenv("POKEBIO_API", "deepseek-not-real")
    c2 = DeepSeekClient()
    assert c2.provider == "deepseek"
    assert c2.model_routine == "deepseek-chat"
