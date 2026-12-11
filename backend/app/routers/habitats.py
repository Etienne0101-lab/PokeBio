"""Habitat APIs — spec §19.7."""
from fastapi import APIRouter, HTTPException
from ..models import Habitat

router = APIRouter(prefix="/habitats", tags=["habitats"])
_HABITATS: dict[str, Habitat] = {}

PRESETS = [
    ("tropical_rainforest", "Tropical Rainforest", 27.0, 0.9, 0.9, 0.8, 0.9, 0.9, 0.8),
    ("temperate_forest", "Temperate Forest", 18.0, 0.6, 0.5, 0.7, 0.7, 0.7, 0.8),
    ("grassland", "Grassland", 22.0, 0.4, 0.4, 0.8, 0.4, 0.6, 0.5),
    ("desert", "Desert", 34.0, 0.1, 0.05, 1.0, 0.1, 0.3, 0.1),
    ("mountain", "Mountain", 8.0, 0.5, 0.4, 0.6, 0.5, 0.4, 0.3),
    ("wetland", "Wetland", 20.0, 0.9, 0.8, 0.6, 1.0, 0.8, 0.9),
    ("freshwater_lake", "Freshwater Lake", 16.0, 0.8, 0.5, 0.6, 1.0, 0.7, 0.4),
    ("river", "River", 15.0, 0.8, 0.6, 0.6, 1.0, 0.7, 0.5),
    ("coastal", "Coastal Ecosystem", 19.0, 0.7, 0.5, 0.7, 0.9, 0.7, 0.5),
    ("snow", "Snow-covered Environment", -5.0, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2),
]
for _id, _name, _t, _h, _p, _l, _w, _f, _v in PRESETS:
    _HABITATS[_id] = Habitat(id=_id, name=_name, biome=_id, temperature_c=_t,
                             humidity=_h, precipitation=_p, light_level=_l,
                             water_available=_w, food_available=_f,
                             vegetation_density=_v)

@router.get("")
def list_habitats():
    return {"habitats": [h.model_dump(mode="json") for h in _HABITATS.values()]}

@router.post("")
def create_habitat(payload: dict):
    h = Habitat(**payload)
    h.id = h.id or h.name.lower().replace(" ", "_")
    _HABITATS[h.id] = h
    return h.model_dump(mode="json")

@router.get("/{habitat_id}")
def get_habitat(habitat_id: str):
    h = _HABITATS.get(habitat_id)
    if h is None:
        raise HTTPException(status_code=404, detail="habitat not found")
    return h.model_dump(mode="json")

@router.patch("/{habitat_id}")
def update_habitat(habitat_id: str, payload: dict):
    h = _HABITATS.get(habitat_id)
    if h is None:
        raise HTTPException(status_code=404, detail="habitat not found")
    _HABITATS[habitat_id] = h.model_copy(update=payload)
    return _HABITATS[habitat_id].model_dump(mode="json")

@router.delete("/{habitat_id}")
def delete_habitat(habitat_id: str):
    if habitat_id not in _HABITATS:
        raise HTTPException(status_code=404, detail="habitat not found")
    del _HABITATS[habitat_id]
    return {"deleted": habitat_id}
