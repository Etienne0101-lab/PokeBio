# HLEE — Hyperrealistic Living Environment Engine

Stephen directive 2026-12-21. Living Forest is the reference habitat.
Route: `/living-forest`. API: `/api/v1/hlee/*`.

## Phase 0 audit (actual architecture, reuse — no duplicates)
- Frontend React 18 + Vite + three 0.164 + R3F/drei; pages in
  `frontend/src/pages`, organism rendering `frontend/src/organism3d`
  (OrganismModel/UCAS/UPAAS, URL-only GLBs, model-eyes default).
- Backend FastAPI (`backend/app/main.py`, routers under `/api/v1`),
  Modal same-origin deploy (`backend/modal_backend_app.py`, 0.5 CPU,
  60s scaledown, Volume `/state`).
- Reused, not duplicated: environment compartments/biomes/niches
  (`backend/app/environment`), navmesh (`backend/app/navigation`),
  WorldForge generated worlds + panorama, OSIA social intelligence,
  PUCP communication, PPIL personality, UPAAS articulation, P3DES
  provider-client pattern, telemetry/RSI.
- Missing before HLEE: unified environmental state/clock/events,
  procedural terrain+classification, instanced vegetation ecology,
  weather, hydrology moisture, EIL spatial context, ecological
  persistence, spatial audio. HLEE adds exactly that layer.
- Conflicts avoided: no new engine, no Rapier (analytic interaction,
  consistent with existing physics stance), WebGL2 path only
  (WebGPU optional future), no bundled Pokémon assets.

## Implemented (Phase 1 + bounded 2–8 mechanics, verified)
- Core (`backend/app/hlee/core.py`): deterministic seeded state,
  clock, weather events, disturbance/recovery, versioned meaningful-
  state persistence on the Volume (`hlee_state.json`).
- Terrain: domain-warped multi-scale noise, creek carve following
  drainage, pond basin, slope/moisture classification (water, wet
  bank, rocky outcrop, moist floor, hillside, ridge, forest floor).
- Vegetation: suitability-gated placement (canopy/understory/ground),
  GPU instancing + wind sway in the scene, quality profiles
  low/medium/high/ultra.
- Atmosphere/lighting: continuous sun position from clock, weather
  (clear→thunderstorm/fog/snow), fog, rain particles, light intensity
  coupled to weather+canopy.
- Hydrology: creek tube + pond, level responds to rainfall, soil
  moisture propagation/evaporation, flooding hazard in EIL.
- EIL: `GET /hlee/context?x&z&organism_id` — temperature, humidity,
  light (canopy-shaded), wind exposure, precipitation, terrain,
  moisture, nearby water, shelter, food, hazards, visibility.
  Spatially varying; feeds OSIA/physiology/UPAAS consumers.
- Interaction: `POST /hlee/disturb` (cell disturbance, gradual
  recovery = succession model); benchmark five organisms in-scene via
  existing OrganismModel/UPAAS.
- Audio: opt-in synthesized spatial-ish forest noise (WebAudio,
  labelled synthesized; no recordings, no vocalization synthesis yet).
- AI: `HLEE_API` is a Gemini key (separate from P3DES; Stephen
  2026-12-21). Client defaults to Gemini's OpenAI-compatible endpoint
  (`https://generativelanguage.googleapis.com/v1beta/openai`), routine
  `gemini-3-flash-preview` / complex `gemini-3-pro-preview` with the
  P3DES 404-only fallback chain; `HLEE_API_BASE`/`HLEE_API_MODEL`/
  `HLEE_API_MODEL_COMPLEX` overrides win. Status reports
  provider `gemini`, configured + env name only, labelled local
  fallback. Modal deploy
  attaches the `HLEE_API` secret object only if it exists
  (deploy-safe). Stephen step if absent: modal.com → Secrets → create
  secret named `HLEE_API` containing variable `HLEE_API` = key, then
  redeploy. GitHub project secrets do not reach Modal.

## Honest partials / roadmap
Procedural low-poly vegetation (not photogrammetry/HD assets), shader
water (not fluid sim; no foam/caustics/refraction yet), analytic
interaction (no rigid bodies/footprints), synthesized audio (no
species vocalizations), EIL consumed via API (deep OSIA/physiology
wiring next), single habitat (architecture generalizes by seed/
classification rules), no terrain chunk streaming (120 m reference
world), shadows single cascade. Next: OSIA/physiology EIL wiring,
vegetation growth over automation ticks, WorldForge panorama blend,
per-organism disturbance from habitat movement, audio spatialization
by organism position.

## Real-time weather + type/ability affinity (2026-12-21)
- `GET /hlee/weather?lat&lon&label&apply` — Open-Meteo (free, no key)
  current + hourly forecast, backend cache 10 min, timeout 8 s.
  Default Brooklyn, NY (Stephen); frontend geolocation opt-in +
  location label; live/simulated toggle (live default, 5-min refresh).
  WMO codes + cloud cover map to HLEE weather; temperature, humidity,
  wind/gusts, precipitation, cloud, day/night and local clock drive
  scene atmosphere/lighting/hydrology (soil moisture, creek level).
  Source labelled `open_meteo` / `open_meteo_stale_cache` /
  `fallback_simulated` with provider `observed_at` — observations are
  never fabricated.
- Affinity engine (`backend/app/hlee/affinity.py`): all 151 species'
  types + abilities/hidden abilities from `seed_benchmarks.json` vs
  condition tags (rain/heavy_rain/thunderstorm/sunny/clear/snow/fog/
  wind/heat/cold/night/sandstorm). Canonical ability mechanics
  modelled: Rain Dish/Swift Swim/Hydration, Dry Skin, Chlorophyll/
  Flower Gift/Solar Power (tradeoff)/Leaf Guard, Ice Body/Snow Cloak/
  Slush Rush, Sand Veil/Rush/Force, Forecast, Cloud Nine/Air Lock,
  Lightning Rod, Keen Eye, etc. Score -1..+1 with reasons and
  modifiers (comfort, activity, hydration rate, thermal stress,
  foraging, shelter-seeking, speed boost). Modelled simulation
  parameters, not canon.
- `GET /hlee/affinity?species=a,b&conditions=` and
  `GET /hlee/context?species=` (affinity embedded in EIL context).
  Living Forest shows live panel + forecast, per-organism affinity
  chips, cast activity scaled by affinity and shelter posture when
  shelter-seeking > 0.5 (labelled).
