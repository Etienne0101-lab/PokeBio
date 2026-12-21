from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from ..hlee import affinity as affinity_mod, ai_client, core, weather as weather_mod

router=APIRouter(tags=["hlee"])

@router.get("/hlee/status")
def status():
    return {"engine":"HLEE Living Forest","phase":"1 foundation + bounded 2-8 mechanics",
            "state":core.state().snapshot(),"ai":ai_client.status(),
            "quality_profiles":core.QUALITY,
            "reuse":["environment compartments","navigation navmesh","WorldForge",
                     "OSIA","UPAAS","OrganismModel"],
            "honest_partials":["procedural low-poly vegetation (not photogrammetry)",
              "shader water surface (not fluid sim)","synthesized spatial audio (frontend, opt-in)",
              "analytic interaction (no rigid bodies)",
              "weather affinity is modelled from canonical types/abilities"]}
@router.get("/hlee/terrain")
def terrain(n:int=Query(25,ge=5,le=65)):
    s=core.state(); pts=[]
    for iz in range(n):
        for ix in range(n):
            x=-60+120*ix/(n-1); z=-60+120*iz/(n-1)
            pts.append(core.classify(s.seed,x,z,s.soil_moisture))
    return {"seed":s.seed,"grid":n,"world_m":core.WORLD_M,"cells":pts}
@router.get("/hlee/vegetation")
def vegetation(quality:str="medium"):
    q=core.QUALITY.get(quality,core.QUALITY["medium"]); s=core.state()
    return {"quality":quality,"placements":core.vegetation(s.seed,q["trees"],s.soil_moisture)}
@router.get("/hlee/weather")
def weather(lat:float=weather_mod.DEFAULT_LAT,lon:float=weather_mod.DEFAULT_LON,
            label:str=weather_mod.DEFAULT_LABEL,apply:bool=True):
    """Real-time weather (Open-Meteo). apply=True drives HLEE state/scene."""
    live=weather_mod.live_weather(lat,lon,label[:80])
    snap=weather_mod.apply_live(core.state(),live) if apply else core.state().snapshot()
    if apply and live.get("weather"): core.save()
    return {**live,"state":snap}
@router.get("/hlee/affinity")
def affinity(species:str="pikachu",conditions:str|None=None):
    """Type/ability weather affinity; defaults to current HLEE conditions."""
    st=core.state()
    conds=(conditions.split(",") if conditions else
           st.conditions or weather_mod.conditions_for(
               st.weather,st.temperature_c,st.wind_kmh,st.is_day,st.cloud_cover))
    return {"weather":st.weather,"conditions":conds,
            "results":[affinity_mod.affinity(sp.strip(),conds)
                       for sp in species.split(",")[:24] if sp.strip()]}
@router.get("/hlee/context")
def context(x:float=0,z:float=0,organism_id:str|None=None,species:str|None=None):
    st=core.state()
    out=st.context(max(-60,min(60,x)),max(-60,min(60,z)),organism_id)
    sp=species or organism_id
    if sp:
        conds=st.conditions or weather_mod.conditions_for(
            st.weather,st.temperature_c,st.wind_kmh,st.is_day,st.cloud_cover)
        out["affinity"]=affinity_mod.affinity(sp,conds)
    return out
class Advance(BaseModel):
    hours:float=Field(1,gt=0,le=24); weather:str|None=None
@router.post("/hlee/advance")
def advance(body:Advance):
    snap=core.state().advance(body.hours,body.weather); core.save(); return snap
class Disturb(BaseModel):
    x:float; z:float; amount:float=Field(.3,gt=0,le=1)
@router.post("/hlee/disturb")
def disturb(body:Disturb):
    r=core.state().disturb(body.x,body.z,body.amount); core.save(); return r
@router.post("/hlee/narrate")
def narrate(): return ai_client.narrate(core.state().snapshot())
