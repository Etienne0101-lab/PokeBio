"""Biological environment interaction (WorldForge component D).

Capabilities are DERIVED from an organism's own modelled data — never
hard-coded per species in the core:

* morphology["capabilities"] — explicit flags a profile declares
* canonical types — water => aquatic, flying => flight, grass => photosynthesis
* specialised organs — photosynthetic organ => photosynthesis + light seeking;
  electric organ => electrical signalling (not a movement capability)
* ecology["diet"] — herbivore => forage_vegetation
* habitat preferences — high humidity / aquatic habitat => moisture seeking

The Living Forest demo supplies capability overrides in its own population
config (living_forest.LIVING_FOREST_CAPABILITIES); the core merges those
in only when the caller passes them.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..models import OrganismProfile


@dataclass
class CapabilitySet:
    terrestrial: bool = True
    aquatic: bool = False
    flight: bool = False
    climbing: bool = False
    shelter_seeking: bool = True
    light_seeking: bool = False
    moisture_seeking: bool = False
    photosynthesis: bool = False
    forage_vegetation: bool = False
    nesting: bool = False
    hunting: bool = False
    social: bool = False
    max_slope_deg: float = 30.0
    swim_speed_ms: float = 0.0
    flags: set[str] = field(default_factory=set)

    def as_list(self) -> list[str]:
        out = [f for f in ("terrestrial", "aquatic", "flight", "climbing",
                           "shelter_seeking", "light_seeking", "moisture_seeking",
                           "photosynthesis", "forage_vegetation", "nesting",
                           "hunting", "social") if getattr(self, f)]
        return sorted(set(out) | self.flags)


def derive_capabilities(profile: OrganismProfile,
                        overrides: list[str] | None = None) -> CapabilitySet:
    caps = CapabilitySet()
    declared = set(profile.morphology.get("capabilities", []) or [])
    types = set(profile.canonical_data.types or [])
    organs = {o.name.lower() for o in profile.specialized_organs}
    ecology = profile.ecology or {}
    diet = str(ecology.get("diet", "")).lower()

    if "water" in types or any("gill" in o or "aqua" in o for o in organs):
        caps.aquatic = True
        caps.swim_speed_ms = max(1.0, profile.physiology_params.max_speed_ms * 0.6)
        caps.moisture_seeking = True
    if "flying" in types or "flight" in str(profile.morphology.get("locomotion", "")).lower():
        caps.flight = True
        caps.nesting = True
        caps.max_slope_deg = 90.0
    if any("photosynth" in o for o in organs) or "grass" in types:
        caps.photosynthesis = True
        caps.light_seeking = True
        caps.moisture_seeking = True
    if "herbivore" in diet or "herbivorous" in diet:
        caps.forage_vegetation = True
    if "arboreal" in str(ecology.get("habitat", "")).lower() or "climb" in declared:
        caps.climbing = True
    if "carnivore" in diet or "predator" in str(ecology.get("role", "")).lower():
        caps.hunting = True
    if profile.personality.sociability > 0.6:
        caps.social = True

    for flag in declared | set(overrides or []):
        if hasattr(caps, flag):
            setattr(caps, flag, True)
        caps.flags.add(flag)
    if "aquatic" in caps.flags:
        caps.aquatic = True
    return caps


def preferred_resources(caps: CapabilitySet) -> list[str]:
    """Resources an organism will actively seek, in priority order."""
    out = []
    if caps.photosynthesis:
        out += ["light", "water"]
    if caps.aquatic:
        out += ["water"]
    out += ["food", "shelter"]
    if caps.nesting:
        out.append("nesting")
    seen: list[str] = []
    for r in out:
        if r not in seen:
            seen.append(r)
    return seen
