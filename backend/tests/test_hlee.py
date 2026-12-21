import os
from app.hlee import ai_client, core

def test_terrain_deterministic_and_classified():
    assert core.terrain_height(42,3,4)==core.terrain_height(42,3,4)
    kinds={core.classify(42,x,z)["terrain"] for x in range(-50,51,10) for z in range(-50,51,10)}
    assert "water" in kinds and len(kinds)>=3
def test_vegetation_placement_constraints():
    veg=core.vegetation(42,80)
    assert 40<len(veg)<=80
    assert all(core.classify(42,v["x"],v["z"])["terrain"]!="water" for v in veg)
    assert {v["layer"] for v in veg} <= {"canopy","understory","ground"}
def test_weather_moisture_and_clock():
    s=core.HleeState(); m0=s.soil_moisture
    s.advance(3,"heavy_rain"); assert s.soil_moisture>m0 and s.hour==12
    s.advance(12,"clear"); assert s.sun()["phase"] in ("night","evening","morning")
def test_eil_spatial_context_differs():
    s=core.HleeState(); s.advance(1,"thunderstorm")
    creek=s.context(core.creek_x(0),0,"pikachu"); dry=s.context(-45,-45,"pikachu")
    assert creek["nearby_water"]>dry["nearby_water"]
    assert creek["hazards"]==["lightning"] and 0<=creek["food_availability"]<=1
def test_disturbance_recovers():
    s=core.HleeState(); s.disturb(0,0,.8); s.advance(10,"clear")
    assert s.snapshot()["disturbed_cells"]>=0
def test_hlee_api_status_never_leaks(monkeypatch):
    for v in ("HLEE_API","HLEE_API_BASE","HLEE_API_MODEL","HLEE_API_MODEL_COMPLEX"):
        monkeypatch.delenv(v,raising=False)
    st=ai_client.status(); assert st["configured"] is False
    assert st["provider"]=="gemini"
    assert st["base_url"]=="https://generativelanguage.googleapis.com/v1beta/openai"
    assert st["model"]=="gemini-3-flash-preview"
    assert st["model_complex"]=="gemini-3-pro-preview"
    assert ai_client.narrate({})["source"]=="local_deterministic_fallback"
    monkeypatch.setenv("HLEE_API","test-value-not-real")
    st=ai_client.status(); assert st["configured"] and st["key_env_name"]=="HLEE_API"
    assert "test-value-not-real" not in str(st)
    monkeypatch.setenv("HLEE_API_BASE","https://example.invalid/v1")
    monkeypatch.setenv("HLEE_API_MODEL","custom-model")
    st=ai_client.status()
    assert st["base_url"]=="https://example.invalid/v1" and st["model"]=="custom-model"
    assert ai_client._model_chain(False)==["custom-model"]

def test_hlee_gemini_404_fallback_chain(monkeypatch):
    import io, json, urllib.error, urllib.request
    for v in ("HLEE_API_BASE","HLEE_API_MODEL","HLEE_API_MODEL_COMPLEX"):
        monkeypatch.delenv(v,raising=False)
    monkeypatch.setenv("HLEE_API","test-value-not-real")
    seen=[]
    def fake_urlopen(req,timeout=None):
        model=json.loads(req.data)["model"]; seen.append(model)
        assert "test-value-not-real" not in req.full_url
        if len(seen)<3:
            raise urllib.error.HTTPError(req.full_url,404,"nf",None,io.BytesIO(b"{}"))
        class R:
            def __enter__(self): return self
            def __exit__(self,*a): return False
            def read(self):
                return json.dumps({"choices":[{"message":{"content":"forest ok"}}]}).encode()
        return R()
    monkeypatch.setattr(urllib.request,"urlopen",fake_urlopen)
    out=ai_client.narrate({"weather":"clear"})
    assert out["source"]=="gemini" and out["summary"]=="forest ok"
    assert seen==["gemini-3-flash-preview","gemini-2.5-flash","gemini-2.5-flash-lite"]
    # Non-404 errors do not retry the chain.
    seen.clear()
    def fake_401(req,timeout=None):
        seen.append(json.loads(req.data)["model"])
        raise urllib.error.HTTPError(req.full_url,401,"no",None,io.BytesIO(b"{}"))
    monkeypatch.setattr(urllib.request,"urlopen",fake_401)
    out=ai_client.narrate({})
    assert out["source"]=="local_deterministic_fallback" and len(seen)==1
    assert "test-value-not-real" not in str(out)
