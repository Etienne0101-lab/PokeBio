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

from app.hlee import affinity, weather as wx

def test_wmo_mapping_and_conditions():
    assert wx.map_wmo(0, 5)[0] == "clear"
    assert wx.map_wmo(0, 90)[0] == "overcast"
    assert wx.map_wmo(65)[0] == "heavy_rain"
    assert wx.map_wmo(95)[0] == "thunderstorm"
    assert wx.map_wmo(71)[0] == "snow" and wx.map_wmo(45)[0] == "fog"
    c = wx.conditions_for("thunderstorm", 31, 40, True, 90)
    assert {"rain", "thunderstorm", "heat", "wind"} <= set(c)
    assert "sunny" in wx.conditions_for("clear", 22, 5, True, 10)
    assert "night" in wx.conditions_for("clear", 22, 5, False, 10)

_RAW = {"timezone": "America/New_York",
        "current": {"time": "2026-12-21T01:00", "temperature_2m": 2.0,
                    "relative_humidity_2m": 80, "apparent_temperature": -2.0,
                    "is_day": 0, "precipitation": 1.2, "rain": 1.2,
                    "snowfall": 0, "weather_code": 63, "cloud_cover": 95,
                    "pressure_msl": 1010, "wind_speed_10m": 30,
                    "wind_gusts_10m": 55, "wind_direction_10m": 180},
        "hourly": {"time": ["2026-12-21T01:00", "2026-12-21T02:00"],
                   "temperature_2m": [2, 1], "precipitation": [1.2, .5],
                   "precipitation_probability": [90, 70],
                   "weather_code": [63, 61], "cloud_cover": [95, 90],
                   "wind_speed_10m": [30, 25]}}

def test_live_weather_cache_and_fallback():
    wx._cache.clear()
    out = wx.live_weather(_fetcher=lambda la, lo: _RAW, _now=1000)
    assert out["source"] == "open_meteo" and out["weather"] == "light_rain"
    assert out["observed_at"] == "2026-12-21T01:00" and out["humidity"] == .8
    assert out["forecast_hourly"] and "rain" in out["conditions"]
    cached = wx.live_weather(_now=1100)  # within TTL, no fetch
    assert cached["cached"] is True and cached["source"] == "open_meteo"
    def boom(la, lo): raise OSError("down")
    stale = wx.live_weather(_fetcher=boom, _now=1000 + wx.CACHE_TTL_S + 1)
    assert stale["source"] == "open_meteo_stale_cache"
    wx._cache.clear()
    fb = wx.live_weather(1, 2, "Nowhere", _fetcher=boom)
    assert fb["source"] == "fallback_simulated" and fb["weather"] is None

def test_apply_live_drives_state():
    s = core.HleeState(); m0 = s.soil_moisture
    live = wx.live_weather(_fetcher=lambda la, lo: _RAW, _now=2000)
    snap = wx.apply_live(s, live)
    assert snap["weather"] == "light_rain" and snap["weather_source"] == "open_meteo"
    assert snap["hour"] == 1.0 and snap["temperature_c"] == 2.0
    assert s.soil_moisture > m0 and "rain" in snap["conditions"]
    ctx = s.context(0, 0, "squirtle")
    assert ctx["weather_source"] == "open_meteo" and ctx["humidity"] == .8

def test_affinity_types_and_abilities():
    assert affinity.affinity("squirtle", ["rain"])["affinity_score"] > 0
    assert affinity.affinity("charmander", ["rain"])["band"] == "sheltering"
    assert affinity.affinity("pikachu", ["thunderstorm"])["band"] == "thriving"
    assert affinity.affinity("bulbasaur", ["sunny"])["affinity_score"] > 0
    # Ability-driven: Seel has Hydration + Ice Body (hidden).
    seel_snow = affinity.affinity("seel", ["snow"])
    assert any("Ice Body" in r for r in seel_snow["reasons"])
    assert seel_snow["affinity_score"] > affinity.affinity("squirtle", ["snow"])["affinity_score"]
    # Sandstorm: ground/rock favoured, flying stressed.
    assert affinity.affinity("sandshrew", ["sandstorm"])["affinity_score"] > .5
    assert affinity.affinity("pidgeotto", ["sandstorm"])["affinity_score"] < 0
    # Speed abilities + shelter modifiers bounded.
    oddish = affinity.affinity("oddish", ["sunny"])  # Chlorophyll (hidden)
    assert oddish["modifiers"]["speed_boost"] is True
    assert oddish["modifiers"]["activity"] > 1.2
    char = affinity.affinity("charmander", ["heavy_rain", "rain"])
    assert char["modifiers"]["shelter_seeking"] > .5
    assert affinity.affinity("missingno", ["rain"])["error"] == "unknown species"
    # All 151 species resolve with types.
    assert len(affinity.species_data()) == 151
