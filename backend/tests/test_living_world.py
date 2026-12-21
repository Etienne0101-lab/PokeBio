from app.living_world import ai_client
from app.living_world.core import ACTIONS, BOND_DIMS, LivingWorldStore


def store(tmp_path):
    return LivingWorldStore(tmp_path / "lw" / "state.json")


def org(**kw):
    base = {"id": "org-1", "species": "pikachu", "energy": 0.9,
            "hunger": 0.8, "stress": 0.05, "sleep_state": "active"}
    return {**base, **kw}


def test_refusal_sleeping_and_physiology(tmp_path):
    s = store(tmp_path)
    r = s.interact("p", org(sleep_state="asleep", energy=0.2), "play")
    assert r["outcome"] in ("decline", "ignore", "independent_response")
    r2 = s.interact("p", org(), "feed")  # hungry -> likely accept
    assert r2["outcome"] in ("accept", "modify", "delay")
    assert set(r2["bond"]) == set(BOND_DIMS)


def test_bonding_from_events_and_boundary_respect(tmp_path):
    s = store(tmp_path)
    s.interact("p", org(sleep_state="asleep"), "pet")
    before = s.companion("org-1")["bond"]["respect"]
    r = s.interact("p", org(), "observe")
    assert r["bond"]["respect"] >= before
    comp = s.companion("org-1")
    assert comp["history"] and comp["memories"]
    assert all("event_id" in h for h in comp["history"])


def test_memory_influence_and_journal_evidence(tmp_path):
    s = store(tmp_path)
    for _ in range(3):
        s.interact("p", org(), "feed")
    r = s.interact("p", org(), "greet")
    assert any("memory valence" in x for x in r["reasons"])
    j = s.journal("p")["discoveries"]
    assert j and all(x["evidence_event_id"] for x in j)


def test_seeded_reproducibility(tmp_path):
    a, b = store(tmp_path / "a"), store(tmp_path / "b")
    ra = a.interact("p", org(), "play", seed=7)
    rb = b.interact("p", org(), "play", seed=7)
    assert ra["outcome"] == rb["outcome"] and ra["score"] == rb["score"]


def test_ai_disabled_and_status(tmp_path, monkeypatch):
    monkeypatch.delenv("GAME_ENGINE_API", raising=False)
    s = store(tmp_path)
    out = s.ai_propose(org(), "greet", use_ai=True)
    assert out["source"] == "deterministic_fallback"
    assert out["mutates_state"] is False
    st = ai_client.status()
    assert st["provider"] == "gemini" and st["configured"] is False
    assert st["key_env_name"] is None
    assert s.status()["ai"]["configured"] is False


def test_ai_transient_503_falls_through_model_chain(monkeypatch):
    import io
    import json as _json
    import urllib.error

    monkeypatch.setenv("GAME_ENGINE_API", "test-key-not-real")
    ai_client._CACHE.clear()
    calls = []

    def fake_urlopen(req, timeout=30):
        calls.append(_json.loads(req.data)["model"])
        if len(calls) == 1:
            raise urllib.error.HTTPError(
                req.full_url, 503, "overloaded", None, io.BytesIO(b""))
        body = _json.dumps({"choices": [{"message": {"content":
            _json.dumps({"tone": "gentle",
                         "suggested_action": "observe",
                         "rationale": "calm approach"})}}]}).encode()
        return io.BytesIO(body)

    monkeypatch.setattr(ai_client.urllib.request, "urlopen", fake_urlopen)
    out = ai_client.propose({"species": "pikachu", "action": "greet"})
    assert out["source"] == "gemini"
    assert out["proposal"]["suggested_action"] == "observe"
    assert len(calls) == 2  # 503 on first model, success on next
    ai_client._CACHE.clear()


def test_all_actions_and_habitat_and_initiative(tmp_path):
    s = store(tmp_path)
    for action in ACTIONS:
        r = s.interact("p", org(id=f"o-{action}"), action)
        assert r["outcome"] and r["communication"]["interpretations"]
    h = s.habitat_modify("p", "add_vegetation", "grassland", "bulbasaur")
    assert "approved" in h
    assert "proposals" in s.initiative("p")
    assert s.roster(limit=4)["organisms"]
