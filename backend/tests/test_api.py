from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_health():
    assert client.get("/health").json()["status"] == "ok"

def test_list_organisms_has_ten_benchmarks():
    r = client.get("/api/v1/organisms")
    assert r.status_code == 200
    assert r.json()["count"] >= 10

def test_get_pikachu_profile():
    r = client.get("/api/v1/organisms/pikachu")
    assert r.status_code == 200
    body = r.json()
    assert body["canonical_data"]["types"] == ["electric"]
    assert body["analogues"][0]["analogue_organism"] == "Electrophorus electricus"

def test_analogues_endpoint():
    r = client.get("/api/v1/analogues/pikachu")
    assert r.status_code == 200
    assert len(r.json()["analogues"]) >= 2

def test_validate_endpoint():
    r = client.post("/api/v1/organisms/charmander/validate")
    assert r.status_code == 200
    assert "scores" in r.json()
    assert r.json()["scores"]["canonical_consistency"] == 1.0

def test_habitats_presets():
    r = client.get("/api/v1/habitats")
    assert r.status_code == 200
    names = {h["biome"] for h in r.json()["habitats"]}
    assert len(names) >= 10

def test_simulation_endpoint_deterministic():
    payload = {"population": {"pikachu": 5, "bulbasaur": 5}, "steps": 20, "seed": 42}
    r1 = client.post("/api/v1/simulations", json=payload)
    r2 = client.post("/api/v1/simulations", json=payload)
    assert r1.status_code == 200
    assert r1.json()["metrics"] == r2.json()["metrics"]

def test_export_zip_endpoint():
    r = client.post("/api/v1/exports/organism", json={"pokemon": "pikachu"})
    assert r.status_code == 200
    job_id = r.json()["job_id"]
    dl = client.get(f"/api/v1/exports/{job_id}")
    assert dl.status_code == 200
    assert dl.headers["content-type"] == "application/zip"

def test_ai_status_and_interpret_offline():
    r = client.get("/api/v1/ai/status")
    assert r.status_code == 200
    assert r.json()["live_llm"] is False  # default: local structured reasoning
    r2 = client.post("/api/v1/ai/interpret", json={"pokemon": "pikachu"})
    assert r2.status_code in (200, 502)  # 502 only if PokéAPI + seed fallback both fail

def test_unknown_organism_404():
    assert client.get("/api/v1/organisms/notapokemon").status_code == 404
