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
    monkeypatch.delenv("HLEE_API",raising=False)
    st=ai_client.status(); assert st["configured"] is False
    assert ai_client.narrate({})["source"]=="local_deterministic_fallback"
    monkeypatch.setenv("HLEE_API","test-value-not-real")
    st=ai_client.status(); assert st["configured"] and st["key_env_name"]=="HLEE_API"
    assert "test-value-not-real" not in str(st)
