"""PASN core: conservation assessment, mutual adoption, egg incubation,
lifecycle, sanctuary generation/sync, conservation network.

Governance: PASN is an additive coordination layer over the existing
simulation. It never writes authoritative persistent-world state, never
force-extracts individuals, and never duplicates an identity: an adopted
or hatched organism keeps one globally unique id across the main world,
the sanctuary, and any downloaded package. Adoption is mutual — the
organism evaluates the player through PPIL traits + LWEE bond/affect and
may approach, hesitate, decline, or require more interaction. Eggs hatch
into new individuals with lineage + derived personality. Standalone
sanctuary packages are self-contained HTML interfaces to the same
identity (model URL-only, never bundled), with versioned snapshots and
an event log for conflict-aware sync. All values labelled modelled.
"""
from __future__ import annotations

import hashlib
import html
import json
import math
import os
import threading
import time
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

from ..living_world.core import individual_traits

SPECIES_CAP = 500            # soft per-species cap (native dynamics)
MIN_VIABLE = 24              # safeguard: never adopt below this wild count
SANCTUARY_CAPACITY = 6       # default places per player sanctuary
ELIGIBILITY_REASONS = ("population_pressure", "habitat_degradation",
                       "resource_scarcity", "displacement", "orphaned",
                       "unsuitable_environment", "conservation_program")
INCUBATION_SOURCES = ("exploration", "companion", "environment",
                      "incubator", "activity")
LIFECYCLE = ("egg", "newborn", "juvenile", "adolescent", "adult")
EGG_STAGES = ((0.0, "newly_received"), (0.2, "early_development"),
              (0.4, "developing"), (0.7, "near_hatching"),
              (0.9, "cracking"), (1.0, "ready_to_hatch"))
# Illustrative PokeBio incubation requirements (steps), by growth rate;
# species overrides are data, not base-system branches.
GROWTH_STEPS = {"fast": 2560, "medium-fast": 5120, "medium-slow": 7680,
                "slow": 10240, "erratic": 5120, "fluctuating": 7680}
BIOME_BY_TYPE = {"water": "wetland", "grass": "temperate_forest",
                 "fire": "volcanic", "ice": "tundra", "electric": "grassland",
                 "rock": "mountain", "ground": "desert", "ghost": "cave",
                 "dragon": "mountain", "fairy": "temperate_forest",
                 "psychic": "canopy", "dark": "temperate_forest",
                 "steel": "urban_edge", "poison": "wetland",
                 "bug": "temperate_forest", "flying": "canopy",
                 "fighting": "mountain", "normal": "grassland"}
CAPS = {"adoptions": 1000, "eggs": 1000, "sanctuaries": 500,
        "events": 4000, "audit": 500}


def _now() -> float:
    return time.time()


def _hash01(*parts: Any) -> float:
    h = hashlib.sha256(json.dumps(parts, sort_keys=True,
                                   default=str).encode()).hexdigest()
    return int(h[:12], 16) / float(16 ** 12)


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


_BENCH: dict[str, dict[str, Any]] | None = None


def species_profile(species: str) -> dict[str, Any]:
    """Canonical profile layer (seed benchmarks); generic fallback so the
    base system stays species-independent for novel species."""
    global _BENCH
    if _BENCH is None:
        _BENCH = {}
        try:
            p = Path(__file__).resolve().parents[2] / "data" / \
                "seed_benchmarks.json"
            for b in json.loads(p.read_text()).get("benchmarks", []):
                _BENCH[b["pokemon"]] = b
        except Exception:
            pass
    b = _BENCH.get(species) or {}
    c = b.get("canonical_data") or {}
    return {"species": species, "dex": b.get("national_dex_number"),
            "types": c.get("types") or ["normal"],
            "habitat": c.get("habitat") or "grassland",
            "growth_rate": c.get("growth_rate") or "medium-fast",
            "height_m": c.get("height_m"), "weight_kg": c.get("weight_kg"),
            "artwork_url": c.get("official_artwork_url")}


def incubation_requirement(species: str) -> int:
    return GROWTH_STEPS.get(species_profile(species)["growth_rate"], 5120)


def lifecycle_stage(age_ticks: float | None, species: str) -> str:
    if age_ticks is None:
        return "adult"
    scale = incubation_requirement(species) / 5120.0
    for limit, stage in ((48, "newborn"), (240, "juvenile"),
                         (720, "adolescent")):
        if age_ticks < limit * scale:
            return stage
    return "adult"


class PasnStore:
    def __init__(self, path: Path | None = None) -> None:
        if path is None:
            base = os.environ.get("POKEBIO_STATE_DIR", "/state")
            path = Path(base) / "pasn" / "state.json"
        self.path = path
        self._lock = threading.Lock()
        self._data: dict[str, Any] | None = None

    # -- persistence -------------------------------------------------
    def _blank(self) -> dict[str, Any]:
        return {"version": 1, "updated_at": None, "adoptions": {},
                "eggs": {}, "sanctuaries": {}, "individuals": {},
                "events": [], "audit": []}

    def _load(self) -> dict[str, Any]:
        if self._data is not None:
            return self._data
        try:
            self._data = {**self._blank(),
                          **json.loads(self.path.read_text())}
        except Exception:
            self._data = self._blank()
        return self._data

    def _save(self) -> None:
        d = self._load()
        d["updated_at"] = _now()
        for k, cap in CAPS.items():
            if isinstance(d.get(k), list):
                d[k] = d[k][-cap:]
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(d))
            tmp.replace(self.path)
        except Exception:
            pass  # in-memory state remains authoritative for the process

    def _event(self, kind: str, **kw: Any) -> dict[str, Any]:
        ev = {"event_id": f"pasn-{uuid.uuid4().hex[:12]}", "kind": kind,
              "at": _now(), **kw}
        self._load()["events"].append(ev)
        return ev

    # -- live population ---------------------------------------------
    def _world(self) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        base = os.environ.get("POKEBIO_STATE_DIR", "/state")
        try:
            state = json.loads((Path(base) / "automation" /
                                "world_state.json").read_text())
            agents = [a for a in state.get("agents") or []
                      if isinstance(a, dict) and a.get("alive", True)]
            return agents, {"source": "persistent_automation",
                            "world_tick": state.get("world_tick"),
                            "last_tick_at": state.get("last_tick_at")}
        except Exception:
            cast = ["pikachu", "bulbasaur", "oddish", "squirtle", "eevee"]
            return ([{"id": f"bench-{s}-{i}", "species": s}
                     for s in cast for i in range(30)],
                    {"source": "benchmark_fallback_labelled",
                     "world_tick": None, "last_tick_at": None})

    def assessment(self) -> dict[str, Any]:
        agents, meta = self._world()
        counts = Counter(a.get("species") for a in agents)
        adopted_ids = {a["organism_id"] for a in
                       self._load()["adoptions"].values()
                       if a["status"] == "adopted"}
        rows = []
        for species, n in counts.most_common():
            if not species:
                continue
            pressure = n / SPECIES_CAP
            # Carrying reference: soft cap scaled by observed share of
            # compartments is unknown per species; cap is the reference.
            stress = _clamp((pressure - 0.6) / 0.8)
            intervention = ("assisted_adoption" if n > SPECIES_CAP else
                            "monitor" if pressure > 0.6 else "none")
            rows.append({
                "species": species, "population": n,
                "carrying_reference": SPECIES_CAP,
                "above_reference": max(0, n - SPECIES_CAP),
                "pressure_ratio": round(pressure, 3),
                "habitat_stress": round(stress, 3),
                "food_availability": round(_clamp(1 - stress * 0.8), 3),
                "genetic_diversity_proxy": round(
                    _clamp(math.log1p(n) / math.log1p(SPECIES_CAP)), 3),
                "min_viable_safeguard": MIN_VIABLE,
                "adoptable_headroom": max(0, n - MIN_VIABLE),
                "recommended_intervention": intervention,
                "label": "modelled_assessment_not_canon"})
        candidates = self._candidates(agents, counts, adopted_ids)
        return {**meta, "population": len(agents),
                "species_present": len(counts),
                "assessments": rows[:40],
                "candidates": candidates,
                "safeguards": {
                    "min_viable_wild": MIN_VIABLE,
                    "forced_extraction": False,
                    "social_essential_protected": True,
                    "genetic_diversity_considered": True,
                    "return_to_conservation_supported": True}}

    def _candidates(self, agents, counts, adopted_ids, limit=24):
        out, seen = [], Counter()
        ranked = sorted(agents, key=lambda a: (
            -(counts[a.get("species")] / SPECIES_CAP),
            _hash01(a.get("id"))))
        for a in ranked:
            species, oid = a.get("species"), a.get("id")
            if not species or not oid or oid in adopted_ids:
                continue
            n = counts[species]
            if n - seen[species] <= MIN_VIABLE:
                continue  # safeguard: minimum viable wild population
            pressure = n / SPECIES_CAP
            phys = a.get("physiology") or {}
            stress = float(phys.get("stress", a.get("stress", 0.1)) or 0.1)
            hunger = float(phys.get("hunger", a.get("hunger", 0.3)) or 0.3)
            age = a.get("age_ticks")
            reasons = []
            if pressure > 1:
                reasons.append("population_pressure")
            if hunger > 0.65:
                reasons.append("resource_scarcity")
            if stress > 0.5:
                reasons.append("habitat_degradation")
            if age is not None and age < 48:
                reasons.append("orphaned")
            if not reasons and pressure <= 0.6:
                continue
            if not reasons:
                reasons.append("conservation_program")
            # Social-essential proxy: parents of many / very old founders
            # are protected from extraction.
            if a.get("offspring_count", 0) >= 8:
                continue
            seen[species] += 1
            out.append({"organism_id": oid, "species": species,
                        "reasons": reasons,
                        "population": n,
                        "pressure_ratio": round(pressure, 3),
                        "lifecycle_stage": lifecycle_stage(age, species),
                        "traits": individual_traits(species, oid),
                        "context": {"energy": phys.get("energy", 0.8),
                                    "hunger": hunger, "stress": stress,
                                    "sleep_state": a.get("sleep_state")},
                        "profile": species_profile(species)})
            if len(out) >= limit:
                break
        return out

    # -- sanctuary / habitat suitability -----------------------------
    def sanctuary(self, player_id: str, biome: str | None = None) -> dict:
        d = self._load()
        s = d["sanctuaries"].get(player_id)
        if s is None:
            s = {"player_id": player_id, "biome": biome or "grassland",
                 "capacity": SANCTUARY_CAPACITY, "residents": [],
                 "resources": {"food": 0.8, "water": 0.8, "shelter": 0.7,
                               "space": 0.8},
                 "version": 1, "created_at": _now()}
            d["sanctuaries"][player_id] = s
            self._event("sanctuary_created", player_id=player_id)
            self._save()
        elif biome:
            s["biome"] = biome
            self._save()
        return {**s, "occupancy": len(s["residents"]),
                "places_free": s["capacity"] - len(s["residents"])}

    def suitability(self, player_id: str, species: str) -> dict[str, Any]:
        s = self.sanctuary(player_id)
        prof = species_profile(species)
        preferred = BIOME_BY_TYPE.get(prof["types"][0], "grassland")
        biome_fit = 1.0 if s["biome"] == preferred else 0.55
        res = s["resources"]
        score = _clamp(0.4 * biome_fit + 0.2 * res["food"] +
                       0.2 * res["water"] + 0.1 * res["shelter"] +
                       0.1 * res["space"])
        return {"species": species, "preferred_biome": preferred,
                "sanctuary_biome": s["biome"], "score": round(score, 3),
                "suitable": score >= 0.45 and s["places_free"] > 0,
                "places_free": s["places_free"],
                "label": "modelled_suitability"}

    # -- mutual adoption ---------------------------------------------
    def adopt(self, player_id: str, organism_id: str, species: str,
              context: dict[str, Any] | None = None,
              interactions: int = 0, seed: int = 42) -> dict[str, Any]:
        with self._lock:
            d = self._load()
            if organism_id in d["adoptions"] and \
                    d["adoptions"][organism_id]["status"] == "adopted":
                raise ValueError("already adopted (identity not duplicated)")
            suit = self.suitability(player_id, species)
            if suit["places_free"] <= 0:
                raise ValueError("sanctuary at capacity")
            traits = individual_traits(species, organism_id)
            ctx = context or {}
            energy = _clamp(float(ctx.get("energy", 0.8)))
            stress = _clamp(float(ctx.get("stress", 0.1)))
            sleeping = ctx.get("sleep_state") in ("asleep", "drowsy")
            score = (0.3 * traits["sociability"] + 0.2 * traits["curiosity"]
                     + 0.15 * traits["empathy"] + 0.2 * suit["score"]
                     + 0.15 * _clamp(interactions / 5)
                     - 0.25 * traits["independence"] - 0.3 * stress
                     - (0.3 if sleeping else 0) + 0.1 * (energy - 0.5)
                     + (_hash01(organism_id, player_id, seed) - 0.5) * 0.1)
            if score >= 0.42:
                outcome = "accept"
            elif score >= 0.3:
                outcome = "approach_cautiously"
            elif score >= 0.18:
                outcome = "require_more_interaction"
            else:
                outcome = "decline"
            ev = self._event("adoption_evaluation", player_id=player_id,
                             organism_id=organism_id, species=species,
                             outcome=outcome, score=round(score, 3))
            result = {"organism_id": organism_id, "species": species,
                      "outcome": outcome, "score": round(score, 3),
                      "suitability": suit, "traits": traits,
                      "event_id": ev["event_id"],
                      "reasons": [
                          f"sociability {traits['sociability']:.2f}",
                          f"independence {traits['independence']:.2f}",
                          f"habitat suitability {suit['score']:.2f}",
                          f"prior interactions {interactions}",
                          "organism decides; adoption is mutual"]}
            if outcome == "accept":
                rec = {"organism_id": organism_id, "species": species,
                       "player_id": player_id, "status": "adopted",
                       "adopted_at": _now(), "event_id": ev["event_id"],
                       "lifecycle_stage": lifecycle_stage(
                           ctx.get("age_ticks"), species)}
                d["adoptions"][organism_id] = rec
                s = d["sanctuaries"][player_id]
                if organism_id not in s["residents"]:
                    s["residents"].append(organism_id)
                s["version"] += 1
                result["adoption"] = rec
                result["sanctuary"] = self.sanctuary(player_id)
            self._save()
            return result

    def return_to_conservation(self, player_id: str,
                               organism_id: str) -> dict[str, Any]:
        with self._lock:
            d = self._load()
            rec = d["adoptions"].get(organism_id)
            if not rec or rec["player_id"] != player_id:
                raise ValueError("no such adoption for player")
            rec["status"] = "returned_to_conservation"
            s = d["sanctuaries"].get(player_id)
            if s and organism_id in s["residents"]:
                s["residents"].remove(organism_id)
                s["version"] += 1
            ev = self._event("returned_to_conservation",
                             player_id=player_id, organism_id=organism_id)
            self._save()
            return {"organism_id": organism_id, "status": rec["status"],
                    "event_id": ev["event_id"]}

    # -- eggs ---------------------------------------------------------
    def create_egg(self, player_id: str, species: str,
                   parents: list[str] | None = None,
                   source: str = "conservation_program") -> dict[str, Any]:
        with self._lock:
            egg_id = f"egg-{uuid.uuid4().hex[:12]}"
            prof = species_profile(species)
            egg = {"egg_id": egg_id, "player_id": player_id,
                   "species": species, "known_species": True,
                   "parents": parents or [], "source": source,
                   "required_steps": incubation_requirement(species),
                   "progress_steps": 0.0, "status": "incubating",
                   "environment_preference":
                       BIOME_BY_TYPE.get(prof["types"][0], "grassland"),
                   "developmental_traits": {
                       "vigor": round(_hash01(egg_id, "vigor"), 3),
                       "temperament_seed": round(
                           _hash01(egg_id, "temperament"), 3)},
                   "created_at": _now(), "hatched_organism_id": None}
            self._load()["eggs"][egg_id] = egg
            self._event("egg_received", player_id=player_id,
                        egg_id=egg_id, species=species)
            self._save()
            return self._egg_view(egg)

    def _egg_view(self, egg: dict[str, Any]) -> dict[str, Any]:
        frac = _clamp(egg["progress_steps"] / max(1, egg["required_steps"]))
        stage = EGG_STAGES[0][1]
        for limit, name in EGG_STAGES:
            if frac >= limit:
                stage = name
        signs = {"movement": round(_clamp(frac * 1.2 - 0.1), 3),
                 "warmth": round(0.3 + 0.5 * frac, 3),
                 "shell_markings": round(_clamp(frac * 1.1), 3),
                 "sounds": round(_clamp(frac * 1.3 - 0.3), 3),
                 "cracks": round(_clamp((frac - 0.85) / 0.15), 3)}
        return {**egg, "progress_fraction": round(frac, 4),
                "stage": stage, "observable_signs": signs}

    def incubate(self, egg_id: str, steps: float, source: str,
                 environment: str | None = None,
                 incubator_quality: float = 0.0) -> dict[str, Any]:
        if source not in INCUBATION_SOURCES:
            raise ValueError(f"source must be one of {INCUBATION_SOURCES}")
        if steps < 0 or steps > 20000:
            raise ValueError("steps out of bounds")
        with self._lock:
            egg = self._load()["eggs"].get(egg_id)
            if not egg:
                raise ValueError("unknown egg")
            if egg["status"] != "incubating":
                raise ValueError("egg already hatched")
            mult = 1.0
            if source == "environment" and \
                    environment == egg["environment_preference"]:
                mult = 1.25
            if source == "incubator":
                mult = 1.0 + 0.5 * _clamp(incubator_quality)
            if source == "companion":
                mult = 1.1
            egg["progress_steps"] = min(
                float(egg["required_steps"]),
                egg["progress_steps"] + steps * mult)
            ev = self._event("incubation_progress", egg_id=egg_id,
                             source=source, steps=steps, multiplier=mult)
            view = self._egg_view(egg)
            view["event_id"] = ev["event_id"]
            view["multiplier"] = mult
            self._save()
            return view

    def hatch(self, egg_id: str) -> dict[str, Any]:
        with self._lock:
            d = self._load()
            egg = d["eggs"].get(egg_id)
            if not egg:
                raise ValueError("unknown egg")
            if egg["status"] == "hatched":
                raise ValueError("already hatched (identity not duplicated)")
            if egg["progress_steps"] < egg["required_steps"]:
                raise ValueError("not ready to hatch")
            oid = f"{egg['species']}-hatch-{uuid.uuid4().hex[:10]}"
            egg["status"] = "hatched"
            egg["hatched_organism_id"] = oid
            individual = {"organism_id": oid, "species": egg["species"],
                          "player_id": egg["player_id"], "origin": "egg",
                          "parents": egg["parents"], "egg_id": egg_id,
                          "lifecycle_stage": "newborn", "age_ticks": 0,
                          "traits": individual_traits(egg["species"], oid),
                          "born_at": _now()}
            d["individuals"][oid] = individual
            s = self.sanctuary(egg["player_id"])
            if oid not in d["sanctuaries"][egg["player_id"]]["residents"] \
                    and s["places_free"] > 0:
                d["sanctuaries"][egg["player_id"]]["residents"].append(oid)
                d["sanctuaries"][egg["player_id"]]["version"] += 1
            ev = self._event("hatched", egg_id=egg_id, organism_id=oid,
                             species=egg["species"])
            self._save()
            return {"egg": self._egg_view(egg), "individual": individual,
                    "event_id": ev["event_id"],
                    "sanctuary": self.sanctuary(egg["player_id"])}

    def advance_lifecycle(self, organism_id: str,
                          ticks: float) -> dict[str, Any]:
        with self._lock:
            ind = self._load()["individuals"].get(organism_id)
            if not ind:
                raise ValueError("unknown individual")
            ind["age_ticks"] = float(ind.get("age_ticks") or 0) + ticks
            ind["lifecycle_stage"] = lifecycle_stage(
                ind["age_ticks"], ind["species"])
            self._event("lifecycle_advance", organism_id=organism_id,
                        stage=ind["lifecycle_stage"])
            self._save()
            return ind

    # -- sanctuary package + sync ------------------------------------
    def sanctuary_package(self, player_id: str) -> dict[str, Any]:
        s = self.sanctuary(player_id)
        d = self._load()
        residents = []
        for oid in s["residents"]:
            rec = d["adoptions"].get(oid) or d["individuals"].get(oid) or {}
            species = rec.get("species", "eevee")
            prof = species_profile(species)
            residents.append({
                "organism_id": oid, "species": species,
                "dex": prof["dex"], "artwork_url": prof["artwork_url"],
                "model_url": (f"https://cdn.jsdelivr.net/gh/"
                              f"Pokemon-3D-api/assets@main/models/opt/"
                              f"regular/{prof['dex']}.glb"
                              if prof["dex"] else None),
                "model_policy": "url_only_never_bundled",
                "traits": individual_traits(species, oid),
                "lifecycle_stage": rec.get("lifecycle_stage", "adult")})
        snapshot = {"schema": "pasn-sanctuary/1", "player_id": player_id,
                    "biome": s["biome"], "version": s["version"],
                    "residents": residents, "resources": s["resources"],
                    "identity_policy": "same_individual_no_duplication",
                    "generated_at": _now()}
        snapshot["checksum"] = hashlib.sha256(json.dumps(
            snapshot, sort_keys=True).encode()).hexdigest()[:16]
        return snapshot

    def sanctuary_html(self, player_id: str) -> str:
        snap = self.sanctuary_package(player_id)
        data = json.dumps(snap).replace("</", "<\\/")
        names = ", ".join(html.escape(r["species"].title())
                          for r in snap["residents"]) or "No residents yet"
        return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>PokeBio Sanctuary — {html.escape(player_id)}</title>
<style>body{{font-family:system-ui;background:#0b1f16;color:#e7f5ec;margin:0;padding:24px}}
.card{{max-width:720px;margin:auto;background:#123324;border-radius:16px;padding:24px}}
button{{background:#22c55e;border:0;border-radius:8px;padding:10px 16px;font-weight:600}}
img{{max-width:220px}} .log{{white-space:pre-wrap;font-size:13px;opacity:.85}}</style></head>
<body><div class="card"><h1>🌿 PokeBio Sanctuary</h1>
<p>Biome: {html.escape(snap['biome'])} · Residents: {names}</p>
<div id="stage"></div><p id="status"></p>
<button onclick="act('explore')">Explore</button>
<button onclick="act('feed')">Feed</button>
<button onclick="act('play')">Play</button>
<button onclick="act('rest')">Rest</button>
<p class="log" id="log"></p></div>
<script>
const SNAP={data}; const KEY='pasn-sanctuary-'+SNAP.player_id;
let save=JSON.parse(localStorage.getItem(KEY)||'null')||
 {{version:SNAP.version,events:[],state:{{energy:.8,hunger:.3,steps:0}}}};
const r=SNAP.residents[0];
document.getElementById('stage').innerHTML=r&&r.artwork_url?
 '<img alt="'+r.species+'" src="'+r.artwork_url+'">':'<p>Your sanctuary awaits its first resident.</p>';
function render(){{document.getElementById('status').textContent=r?
 (r.species+' · '+r.lifecycle_stage+' · energy '+save.state.energy.toFixed(2)+
  ' · hunger '+save.state.hunger.toFixed(2)+' · steps '+save.state.steps):
 'Empty sanctuary'; document.getElementById('log').textContent=
 save.events.slice(-8).map(e=>e.kind+' @ '+new Date(e.at).toLocaleTimeString()).join('\\n');}}
function act(kind){{const s=save.state;
 if(kind==='explore'){{s.steps+=120;s.energy=Math.max(0,s.energy-.05);s.hunger=Math.min(1,s.hunger+.04);}}
 if(kind==='feed'){{s.hunger=Math.max(0,s.hunger-.3);}}
 if(kind==='play'){{s.energy=Math.max(0,s.energy-.1);s.steps+=40;}}
 if(kind==='rest'){{s.energy=Math.min(1,s.energy+.3);}}
 save.events.push({{kind,at:Date.now(),organism_id:r?r.organism_id:null}});
 save.version++; localStorage.setItem(KEY,JSON.stringify(save)); render();}}
render();
</script></body></html>"""

    def sync(self, player_id: str, client_version: int,
             events: list[dict[str, Any]]) -> dict[str, Any]:
        """Conflict-aware sync: server snapshot wins on identity/roster;
        client events are appended (deduped by kind+at+organism)."""
        with self._lock:
            d = self._load()
            s = self.sanctuary(player_id)
            seen = {(e.get("kind"), e.get("at"), e.get("organism_id"))
                    for e in d["events"]}
            accepted = 0
            for e in events[:200]:
                key = (e.get("kind"), e.get("at"), e.get("organism_id"))
                if key in seen or e.get("organism_id") not in s["residents"]:
                    continue
                self._event("sanctuary_sync_event", player_id=player_id,
                            client_event=e)
                seen.add(key)
                accepted += 1
            conflict = client_version != s["version"]
            if accepted:
                d["sanctuaries"][player_id]["version"] += 1
            self._save()
            return {"accepted_events": accepted, "conflict": conflict,
                    "resolution": "server_identity_roster_wins_events_merged",
                    "snapshot": self.sanctuary_package(player_id)}

    # -- network / status ---------------------------------------------
    def network(self) -> dict[str, Any]:
        d = self._load()
        assess = self.assessment()
        by_biome: Counter = Counter()
        for s in d["sanctuaries"].values():
            by_biome[s["biome"]] += 1
        return {"sanctuaries": len(d["sanctuaries"]),
                "by_biome": dict(by_biome),
                "adoptions_active": sum(
                    1 for a in d["adoptions"].values()
                    if a["status"] == "adopted"),
                "eggs_incubating": sum(1 for e in d["eggs"].values()
                                       if e["status"] == "incubating"),
                "hatched": len(d["individuals"]),
                "species_needing_intervention": [
                    r["species"] for r in assess["assessments"]
                    if r["recommended_intervention"] == "assisted_adoption"],
                "candidates_available": len(assess["candidates"]),
                "label": "voluntary_conservation_network"}

    def status(self) -> dict[str, Any]:
        d = self._load()
        return {"system": "PASN", "version": 1,
                "milestones": ["1.0 assessment", "1.1 adoption center",
                               "1.2 egg incubation", "1.3 lifecycle",
                               "2.0 standalone sanctuary package",
                               "2.1 autonomous local habitat",
                               "2.2 offline persistence + sync",
                               "3.0 multi-organism sanctuary",
                               "3.1 conservation network"],
                "adoptions": len(d["adoptions"]), "eggs": len(d["eggs"]),
                "sanctuaries": len(d["sanctuaries"]),
                "individuals": len(d["individuals"]),
                "events": len(d["events"]),
                "governance": "mutual_adoption_no_forced_extraction_"
                              "identity_never_duplicated"}

    def player_state(self, player_id: str) -> dict[str, Any]:
        d = self._load()
        return {"sanctuary": self.sanctuary(player_id),
                "adoptions": [a for a in d["adoptions"].values()
                              if a["player_id"] == player_id],
                "eggs": [self._egg_view(e) for e in d["eggs"].values()
                         if e["player_id"] == player_id],
                "individuals": [i for i in d["individuals"].values()
                                if i["player_id"] == player_id],
                "events": [e for e in d["events"]
                           if e.get("player_id") == player_id][-30:]}
