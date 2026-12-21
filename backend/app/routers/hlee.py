from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from ..hlee import ai_client, core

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
              "analytic interaction (no rigid bodies)"]}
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
@router.get("/hlee/context")
def context(x:float=0,z:float=0,organism_id:str|None=None):
    return core.state().context(max(-60,min(60,x)),max(-60,min(60,z)),organism_id)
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
