"""HLEE core: deterministic Living Forest environmental state + EIL.

Phase 1 foundation with real (bounded) Phase 2-8 mechanics: seeded
terrain classification, vegetation placement, weather/clock, hydrology
moisture, spatial environmental context, ecological persistence.
Reuses existing compartments/navmesh/WorldForge/OSIA/UPAAS — this is
the environmental layer feeding them, not a duplicate simulation.
Values are modelled simulation parameters, labelled as such.
"""
from __future__ import annotations
import hashlib, json, math, os, time
from pathlib import Path

WORLD_M = 120.0
WEATHERS = ("clear","partly_cloudy","overcast","light_rain","heavy_rain",
            "thunderstorm","fog","mist","snow","sandstorm")
QUALITY = {"low":{"trees":60,"grass":400,"shadow":512},
           "medium":{"trees":140,"grass":1200,"shadow":1024},
           "high":{"trees":260,"grass":3000,"shadow":2048},
           "ultra":{"trees":420,"grass":6000,"shadow":2048}}

def _rand(seed:int, *keys) -> float:
    h=hashlib.sha256(f"{seed}:{'/'.join(map(str,keys))}".encode()).digest()
    return int.from_bytes(h[:8],"big")/2**64

def _noise(seed,x,z,scale):
    xi,zi=math.floor(x/scale),math.floor(z/scale)
    xf,zf=x/scale-xi,z/scale-zi
    u,v=xf*xf*(3-2*xf),zf*zf*(3-2*zf)
    a,b=_rand(seed,xi,zi,scale),_rand(seed,xi+1,zi,scale)
    c,d=_rand(seed,xi,zi+1,scale),_rand(seed,xi+1,zi+1,scale)
    return a+(b-a)*u+(c-a)*v+(a-b-c+d)*u*v

def creek_x(z): return 14*math.sin(z/38)+6*math.sin(z/13+1.7)
def terrain_height(seed,x,z):
    # domain-warped multi-scale hills, creek carve, pond depression
    wx=x+10*(_noise(seed,x,z,55)-.5); wz=z+10*(_noise(seed+7,x,z,55)-.5)
    h=7*_noise(seed,wx,wz,52)+3.2*_noise(seed+3,wx,wz,23)+1.1*_noise(seed+5,wx,wz,9)-5.4
    d=abs(x-creek_x(z)); h-=3.4*math.exp(-(d/7)**2)          # creek channel
    pd=math.hypot(x-34,z-30); h-=2.6*math.exp(-(pd/16)**2)  # pond basin
    edge=max(abs(x),abs(z))/(WORLD_M/2); h+=6*max(0,edge-.82)**2*8
    return round(h,4)

def classify(seed,x,z,moisture=.5):
    h=terrain_height(seed,x,z); e=1.5
    slope=math.hypot(terrain_height(seed,x+e,z)-terrain_height(seed,x-e,z),
                     terrain_height(seed,x,z+e)-terrain_height(seed,x,z-e))/(2*e)
    dcreek=abs(x-creek_x(z)); dpond=math.hypot(x-34,z-30)
    water = h < -2.55 and (dcreek<9 or dpond<18)
    if water: kind="water"
    elif slope>.55: kind="rocky_outcrop"
    elif dcreek<8 or dpond<20: kind="wet_bank"
    elif moisture>.62: kind="moist_forest_floor"
    elif slope>.3: kind="hillside"
    elif h>2.2: kind="ridge"
    else: kind="forest_floor"
    return {"x":x,"z":z,"height_m":h,"slope":round(slope,4),"terrain":kind,
            "soil_moisture":round(min(1,max(0,moisture+(.25 if kind in("wet_bank","water") else 0)-slope*.15)),4),
            "distance_to_water_m":round(min(dcreek,abs(dpond-14)),2),
            "vegetation_suitability":round(0 if water else min(1,max(0,.95-slope*1.1+moisture*.25)),4)}

def vegetation(seed,count,moisture=.5):
    out=[]; i=0
    while len(out)<count and i<count*30:
        i+=1; x=(_rand(seed,"vx",i)-.5)*WORLD_M*.94; z=(_rand(seed,"vz",i)-.5)*WORLD_M*.94
        c=classify(seed,x,z,moisture)
        if _rand(seed,"va",i) > c["vegetation_suitability"]: continue
        layer=("canopy" if _rand(seed,"vl",i)<.34 else
               "understory" if _rand(seed,"vl",i)<.62 else "ground")
        out.append({"id":f"veg-{len(out)}","x":round(x,2),"z":round(z,2),
                    "y":c["height_m"],"layer":layer,
                    "scale":round(.7+_rand(seed,"vs",i)*.9,3),
                    "rotation":round(_rand(seed,"vr",i)*6.283,3),
                    "growth":round(.35+_rand(seed,"vg",i)*.65,3)})
    return out

class HleeState:
    """Authoritative (meaningful-state-only) persistence, versioned."""
    VERSION=1
    def __init__(self,seed=42):
        self.seed=seed; self.tick=0; self.hour=9.0; self.weather="clear"
        self.soil_moisture=.52; self.creek_level=.45; self.disturbance={}
        self.events=[]
        # Live-weather overlay (real observations via Open-Meteo; None in
        # simulated mode). See app/hlee/weather.py.
        self.weather_source="simulated"; self.location_label=None
        self.observed_at=None; self.temperature_c=None; self.humidity=None
        self.wind_kmh=None; self.cloud_cover=None; self.precipitation_mm=None
        self.is_day=True; self.conditions=[]
    def advance(self,hours=1.0,weather=None):
        self.tick+=1; self.hour=(self.hour+hours)%24
        if weather in WEATHERS and weather!=self.weather:
            self.weather=weather; self.weather_source="simulated"
            self.observed_at=None; self.conditions=[]
            self.events.append({"tick":self.tick,"type":"weather","weather":weather})
        rain={"light_rain":.06,"heavy_rain":.14,"thunderstorm":.18,"snow":.03}.get(self.weather,0)
        evap=.012 if 8<self.hour<18 else .004
        self.soil_moisture=min(1,max(.05,self.soil_moisture+rain*hours-evap*hours))
        self.creek_level=min(1,max(.1,self.creek_level+(rain*1.6-.015)*hours))
        for k in list(self.disturbance):
            self.disturbance[k]*=max(0,1-.08*hours)
            if self.disturbance[k]<.01: del self.disturbance[k]
        self.events=self.events[-50:]
        return self.snapshot()
    def disturb(self,x,z,amount=.3):
        k=f"{round(x/6)},{round(z/6)}"
        self.disturbance[k]=min(1,self.disturbance.get(k,0)+amount)
        return {"cell":k,"disturbance":round(self.disturbance[k],3),
                "recovery":"gradual (ecological succession model)"}
    def sun(self):
        a=(self.hour-6)/12*math.pi
        elev=math.sin(a) if 6<=self.hour<=18 else -math.sin((self.hour-18)/12*math.pi)*.4
        return {"hour":round(self.hour,2),"sun_elevation":round(elev,3),
                "light_intensity":round(max(.04,min(1,elev*1.15))*
                    {"overcast":.55,"heavy_rain":.45,"thunderstorm":.4,"fog":.6,"sandstorm":.5}.get(self.weather,1),3),
                "phase":"night" if elev<=0 else "morning" if self.hour<10 else
                        "midday" if self.hour<15 else "evening"}
    def snapshot(self):
        return {"version":self.VERSION,"seed":self.seed,"tick":self.tick,
                "weather":self.weather,"soil_moisture":round(self.soil_moisture,4),
                "creek_level":round(self.creek_level,4),**self.sun(),
                "disturbed_cells":len(self.disturbance),"events":self.events[-10:],
                "weather_source":self.weather_source,
                "location_label":self.location_label,
                "observed_at":self.observed_at,
                "temperature_c":self.temperature_c,"humidity":self.humidity,
                "wind_kmh":self.wind_kmh,"cloud_cover":self.cloud_cover,
                "precipitation_mm":self.precipitation_mm,
                "is_day":self.is_day,"conditions":self.conditions,
                "label":"modelled environmental simulation state"}
    def context(self,x,z,organism_id=None):
        c=classify(self.seed,x,z,self.soil_moisture); s=self.sun()
        canopy=min(1,sum(1 for v in vegetation(self.seed,140,self.soil_moisture)
                         if math.hypot(v["x"]-x,v["z"]-z)<9)/14)
        rain=self.weather in("light_rain","heavy_rain","thunderstorm")
        return {"organism_id":organism_id,"position":{"x":x,"y":c["height_m"],"z":z},
          "temperature_c":round((self.temperature_c if self.temperature_c is not None
              else 14+9*s["light_intensity"]-(4 if rain else 0))-c["height_m"]*.4,2),
          "humidity":round(self.humidity if self.humidity is not None
              else min(1,.35+self.soil_moisture*.5+(.2 if rain else 0)),3),
          "light_intensity":round(s["light_intensity"]*(1-canopy*.65),3),
          "wind_exposure":round(max(.05,1-canopy*.7)*(
              min(1,self.wind_kmh/60) if self.wind_kmh is not None
              else {"thunderstorm":1,"heavy_rain":.7}.get(self.weather,.35)),3),
          "precipitation":1.0 if rain else 0.0,"weather":self.weather,
          "terrain_type":c["terrain"],"soil_moisture":c["soil_moisture"],
          "nearby_water":round(max(0,1-c["distance_to_water_m"]/30),3),
          "shelter_availability":round(canopy,3),
          "food_availability":round(c["vegetation_suitability"]*(0.5+self.soil_moisture*.6),3),
          "weather_source":self.weather_source,"observed_at":self.observed_at,
          "conditions":self.conditions,
          "hazards":(["lightning"] if self.weather=="thunderstorm" else
                     ["sandstorm"] if self.weather=="sandstorm" else
                     ["flooding"] if self.creek_level>.85 and c["terrain"]=="wet_bank" else []),
          "visibility":round({"fog":.25,"mist":.5,"heavy_rain":.55,"sandstorm":.3}.get(self.weather,1)*max(.15,s["light_intensity"]),3),
          "label":"EIL modelled spatial context for OSIA/physiology/UPAAS"}

_state=HleeState()
def state(): return _state
def persist_path():
    d=os.environ.get("POKEBIO_STATE_DIR","")
    return Path(d)/"hlee_state.json" if d else None
def save():
    p=persist_path()
    if p:
        p.parent.mkdir(parents=True,exist_ok=True)
        tmp=p.with_suffix(".tmp"); tmp.write_text(json.dumps(_state.snapshot()))
        tmp.replace(p)
    return {"persisted":bool(p),"path":str(p) if p else None}
def load():
    p=persist_path()
    if p and p.is_file():
        try:
            d=json.loads(p.read_text())
            _state.tick=d.get("tick",0); _state.hour=d.get("hour",9)
            _state.weather=d.get("weather","clear")
            _state.soil_moisture=d.get("soil_moisture",.52)
            _state.creek_level=d.get("creek_level",.45)
        except Exception: pass
    return _state.snapshot()
load()
