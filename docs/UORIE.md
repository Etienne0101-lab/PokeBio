# UORIE — Universal Organism Rendering and Interaction Engine

The 3D organism subsystem: species model manifests, locomotion families,
animation, physics, navigation, and environment interaction, built on
PokeBio's existing Three.js / React Three Fiber foundation. The
simulation backend remains authoritative for biological state and
behaviour; the browser visualizes and executes spatial actions.

Milestones (judgment-based, Gen 1 first):

- **M1 — Model registry + validation + locomotion classification** ✅
  (this document, 2026-12-12)
- **M2 — Universal loader + UCAS animation** ✅ (2026-12-12)
- **M3 — Movement / navigation / physics / sensory / bridge** ✅
  (2026-12-12)
- **M4 — Integration wiring + backend redeploy + scale verification** ✅
  (2026-12-12)
- M5 — Scale + polish: LOD, asset streaming/caching, later generations,
  experience-event backend sync, orientation normalization audit.

## Asset policy (non-negotiable)

Finding a downloadable model, having permission to use it, and having a
model ready to move are three different things. Three classifications:

| Classification | Intended use |
|---|---|
| Development-only Pokémon assets | Internal testing, subject to applicable rights and terms |
| Creator-authorized Pokémon fan models | Only within the creator's actual permissions and underlying IP restrictions |
| Original or properly licensed creature assets | Publicly distributable PokeBio assets |

Rules:

- Pokémon models are Nintendo / Creatures / GAME FREAK IP. A source
  repository's MIT licence covers its software, not the character
  assets. Noncommercial / educational / open-source use does not by
  itself grant permission to distribute Pokémon models.
- **URL-only runtime loading** (same policy as official artwork):
  PokeBio never downloads, bundles, or redistributes model binaries.
  The registry stores URLs + metadata only; validation probing uses
  HTTP range requests for the GLB header + JSON chunk only.
- Every registry entry carries `licence_class`, source, and provenance.
  Current Gen 1 entries are all `development_only_url_load`.
- Public asset pipeline must preserve: model author, original source,
  asset licence, underlying IP status, attribution, modification
  history, redistribution permission, commercial-use permission, hash
  and version. An asset is never treated as publicly distributable
  merely because its repository is MIT-licensed.

## M1 — Model registry (2026-12-12)

Source verified live: `Pokemon-3D-api/assets` (974 regular models,
Draco-compressed GLB, WebP textures). URL pattern
`models/opt/regular/{dex}.glb`; registry primary URL is the jsDelivr
mirror, fallback is raw.githubusercontent. (jsDelivr ignores Range
requests, so probing goes through raw.githubusercontent, which returns
206; runtime loading uses the CDN.)

Pipeline: `backend/scripts/probe_model_registry.py` range-probes GLB
header + JSON chunk for dex 1–151 (meshes, skins/joints, animation clip
names, extensions, accessor bounds), caches metadata in
`backend/data/model_probe.json`, and builds the manifest
`backend/data/model_registry.json` (deterministic, sorted, no
timestamps, no binaries). Classification/derivation logic lives in
`backend/app/services/model_registry.py`; API in
`backend/app/routers/models.py`:

- `GET /api/v1/models` — coverage summary + species index
- `GET /api/v1/models/{species}` — full manifest entry (name or dex)

Manifest entry: species_id, name, types, model_url (+fallback), format,
source, licence_class, provenance, animation_status, animation_clips
(name + semantic guess), skeleton_joints, meshes, size_bytes,
extensions, bbox_dims_model_units, locomotion {family,
secondary_family, provenance, confidence}, scale_m (canonical height),
collider {capsule radius/height, length for long-bodied}, sensory
{vision/hearing/smell ranges, extra channels, communication channels},
interaction_capabilities.

### Coverage (probed 2026-12-12)

All **151 / 151** Gen 1 models exist at the source. Missing: none.

| Animation status | Count | Meaning |
|---|---:|---|
| clips | 19 | rigged (or node-animated) with animation clips |
| rigged_no_clips | 100 | skeleton present, no clips — procedural animation target |
| static | 32 | no skin — procedural transform/morph or fallback rendering |
| missing | 0 | — |

- Rigged total: 117 / 151. Skeleton joints: min 2, median 37, max 110.
- Sizes: min 8.3 KB (snorlax), median 60.5 KB, mean 175 KB,
  total 26.4 MB if all were loaded (they are not; URL-loaded on demand).
  Outliers: mewtwo 7.6 MB and dragonite 5.7 MB carry full clip
  libraries (70 and 63 clips: idle/walk/run/jump/land/sleep/feed/
  attack/react…); weezing 1.5 MB. Next largest is bulbasaur 542 KB.
- Clips present: bulbasaur (9, incl. idle/walk/run/jump/ko/attack),
  charizard, beedrill, pikachu (1), wigglytuff (4), zubat, magnemite,
  grimer, muk, haunter, onix, ditto, eevee, vaporeon, jolteon,
  flareon, moltres (2), dragonite (63), mewtwo (70). Most single clips
  have opaque names (semantic "unknown") — M2 must not assume a shared
  clip vocabulary; procedural animation is the baseline, clips are a
  bonus where semantics are recognizable.
- Static (32): clefairy, golbat, poliwag, ponyta, magneton, shellder,
  gastly, drowzee, hypno, krabby, kingler, electrode, exeggcute,
  hitmonlee, lickitung, koffing, weezing, rhyhorn, chansey, tangela,
  horsea, seadra, goldeen, seaking, jynx, electabuzz, magmar, tauros,
  lapras, kabuto, kabutops, snorlax.
- Extensions: Draco + WebP on effectively all models (140/151 exactly
  that pair); a few add KHR_materials_specular / KHR_texture_transform /
  KHR_materials_unlit. Loader must support Draco decoding + WebP.

### Locomotion classification

Ten families, curated body-plan primary (+ secondary where apt, e.g.
squirtle bipedal/aquatic, gyarados aquatic/serpentine), provenance +
confidence per assignment; rule-based classifier (types/habitat/
ecology) retained as fallback for later generations. Debatable body
plans (diglett line, voltorb line, geodude line, exeggcute, porygon,
mew, abra) carry lower confidence (0.6).

| Family | Count |
|---|---:|
| bipedal | 48 |
| quadrupedal | 24 |
| avian | 14 |
| insectoid | 12 |
| aquatic | 12 |
| multilimbed | 10 |
| floating | 10 |
| plant | 9 |
| serpentine | 7 |
| amorphous | 5 |

Sensory ranges are family defaults scaled by canonical height
(provenance labelled); collider capsules derive from canonical height.
Both are model parameters for M3/M4 to refine, not measured data.

### Honest limits (M1)

- Probe reads metadata only: mesh quality, texture resolution, skin
  weight quality, and whether skeletons are usable for procedural
  animation are unvalidated until M2 loads models in the browser.
- Bounding-box dims are raw model units with unknown axis convention
  (several models are not Y-up at rest); scale_m therefore comes from
  canonical height, and M2 must normalize orientation/scale per model.
- Clip semantics are keyword guesses; most clips are "unknown".
- Sensory/collider values are labelled derivations, not measurements.
- All assets are development-only URL loads; a publicly distributable
  release needs original or properly licensed creature assets.

## M2 — Universal loader + UCAS animation (2026-12-12)

Frontend `frontend/src/organism3d/`:

- `assets/model-registry.ts` — manifest client, independent of the
  species database. Per-species `GET /api/v1/models/{species}` cached +
  in-flight deduped; bulk `GET /api/v1/models` index fetched once
  (`fetchManifestIndex`) to drive movement manifests for all organisms.
  Backend unreachable → local fallback manifest (dex-derived CDN URL +
  family defaults + demo-five ground truth). Provenance and
  `licence_class` retained on every manifest; URL-only loading.
- `assets/asset-loader.ts` — lazy GLTFLoader + DRACOLoader (decoder from
  CDN on first use; artwork-only sessions pay nothing). Templates cached
  per URL with reference counting + small LRU; per-instance
  SkeletonUtils clone, shared geometry, cloned materials (sleep dimming
  never leaks across organisms). Any failure resolves to null →
  artwork billboard → coloured sphere. The scene never breaks offline.
- `animation/AnimationController.ts` — UCAS semantic vocabulary
  (REST/MOVEMENT/SOCIAL/SURVIVAL/ENVIRONMENTAL: idle, sleep, walk, run,
  jump, swim, fly, feed, display, play, react, escape, investigate…).
  Shipped clip names pattern-mapped onto semantic states, crossfaded,
  locomotion clip speed scaled by actual velocity; reports which states
  have real clips. No species-specific logic.
- `animation/procedural.ts` — procedural layer for the 100
  rigged-no-clips + 32 static models (and as an aliveness layer under
  real clips): whole-body bob/tilt/squash-stretch/hover/undulation that
  works on any model, plus bone-name-heuristic wing flap, spine/tail
  sine chains, head bob/droop at small amplitudes so axis-convention
  surprises read as organic sway, never breakage.
- `rendering/OrganismModel.tsx` — one organism as a real GLB: manifest →
  template → clone → semantic controller + procedural layer, sleep/death
  material treatment, Zzz, blob shadow (no shadow maps on phones),
  display height compressed by power curve (relative size order
  preserved: Gyarados towers over Pikachu). M4 added the imperative
  `drive` channel (below).

Scale verification: nearest-24 full models cap (`MAX_FULL_MODELS`,
camera-distance ranked with 15% incumbent hysteresis, LOD cutoff 170
units, selected organism always full); the rest are artwork billboards.
Median model 60.5 KB; 24 concurrent templates worst-case ≈ a few MB of
downloads, deduped per species.

## M3 — Movement / navigation / physics / sensory / bridge (2026-12-12)

- `movement/MovementController.ts` — kinematic locomotion per family:
  ground families terrain-follow with walk/run by speed fraction; avian
  takeoff → cruise → landing/perch arcs; aquatic swim depth bounds +
  breach hop; serpentine undulation phase; floating hover bob. Output
  contract: velocity, heading, semantic animState, speedMps,
  speedFraction, gaitPhase, airborne. Velocity/turn limits scale with
  body size; energy gates run/fly; intent `sleep` forces sleep anim.
- `navigation/` — Reynolds steering (seek/arrive/wander/separation/
  obstacle avoidance) + spatial hash + nav-grid A* for long ground
  goals around concave prop clusters (built once per world, A* only on
  goal assignment, never per frame).
- `physics/PhysicsWorld.ts` — analytic capsule-vs-circle/AABB solver,
  ground clamp, agent separation, raycast/sensor queries behind a
  swap-in interface. **Rapier decision (measured 2026-12-12):**
  `@dimforge/rapier3d-compat` 0.21.0 is 15.0 MB unpacked (WASM inlined
  base64), `@dimforge/rapier3d` 5.0 MB + separate .wasm fetch —
  disproportionate for capsule character movement in a phone-light
  habitat viewer. The interface mirrors a Rapier character-controller
  wrapper, so Rapier can slot in lazy-loaded if rigid-body dynamics
  become a requirement. **Recast decision:** `@recast-navigation/core`
  180 KB + `@recast-navigation/wasm` ~2.0 MB unpacked plus navmesh
  generation — deferred; grid A* + steering covers habitat-scale
  routing, Recast is the documented upgrade if true 3D navmeshes are
  needed.
- `interaction/SensoryInterface.ts` — species-dependent perception:
  vision cone+range with obstacle occlusion raycast, hearing radius,
  smell gradient, labelled special senses from the manifest (e.g.
  electroreception, short-range radius, data-driven). ~5 Hz sensing,
  staggered per agent, via spatial hash.
- `bridge/BehaviorActionAdapter.ts` + `contracts.ts` — behaviour-to-
  action bridge: backend behaviour strings + physiology needs + PPIL
  personality + sleep/chronotype → spatial Goal + semantic animation
  state. Backend authoritative for *why*; this layer decides *where/how*
  between sim ticks and re-anchors to authoritative state each tick.
  Defensive normalization of backend DTOs and manifests (below).

## M4 — Integration wiring (2026-12-12)

`bridge/AutonomousOrganisms.tsx` now drives `OrganismModel`:

- Per-frame `OrganismDrive` channel: movement output (animState mapped
  to UCAS vocabulary — flee→escape, perch→idle, rest identity — speed,
  heading, flight height, energy) written imperatively each frame;
  OrganismModel reads it in `useFrame`. No React re-render per frame
  for up to 24 models. Props remain the static fallback path
  (OrganismRenderer unchanged).
- Shared cap coordination: same `MAX_FULL_MODELS = 24`, same
  nearest-first ranking + hysteresis + LOD cutoff as OrganismRenderer;
  autonomous agents beyond the cap stay billboards; the WorldRenderer
  3D-models toggle now governs both paths.
- Sleep: asleep organisms get desired velocity 0 (movement stops,
  decelerating through the controller) AND drive semantic state
  `sleep` with zero gait velocity; sleep tint/Zzz via props.
- Real manifests flow: bulk `GET /api/v1/models` fetched once (151
  summaries: family, animation status, model URL) → contracts
  normalization → movement/sensory manifests; full per-species
  manifests resolve lazily through `fetchManifest` when a model loads.
  Runtimes created before the index arrives upgrade in place when it
  lands (family/scale change rebuilds movement+senses, goal/position
  kept). Backend unreachable → inferred/local fallback manifests.
- Backend redeployed (`pokebio-backend`, CPU-only, secret auto-attached;
  image includes `backend/data/model_registry.json` — only the 129 MB
  PokéAPI cache DB is ignored). Verified live 2026-12-12: `/health`
  200; `GET /api/v1/models` coverage 151/151 (19 clips / 100
  rigged-no-clips / 32 static, missing []); pikachu manifest bipedal,
  `development_only_url_load`, 45 joints, 146,152 bytes; personality
  151 species; trait ledger seq 8, no conflicts; interpret
  `hosted_inference` via Cloudflare.

### Manifest shape reconciliation (frontend-side fixes)

Backend M1 shape vs M2/M3 frontend contracts differed; reconciled in
frontend normalization only, backend untouched:

| Field | Backend | Frontend handling |
|---|---|---|
| family | `locomotion.family` nested, spelled `multilimbed` | contracts: `multi_limb`; assets: `multi-limbed`; flat `locomotion_family` (bulk index) also accepted |
| secondary | `locomotion.secondary_family` | read nested + flat |
| capabilities | `interaction_capabilities` | merged with `capabilities` |
| clips | `animation_clips: [{name, semantic}]` | names extracted; string arrays still accepted |
| special senses | `sensory.extra_channels` | merged into contracts `sensory.special` |
| scale/collider/sensory | `scale_m`, `collider.radius_m/height_m`, `sensory.*_m` | already aligned |

### Experience events — proposed backend sync (not yet wired)

Goal completion emits `ExperienceEvent` client-side via the
`onExperience` callback. The existing `POST /personality/encounter`
does not cleanly fit: it generates an individual from species+seed (or
takes a full individual payload) and has no persistent organism
identity, so posting there would mutate a generated stand-in, not the
sim organism — misleading. No new backend surface was added in M4.
Proposed additive endpoint when organism identity persistence lands:

```
POST /api/v1/personality/experience
{
  "organism_id": "string (sim agent id)",
  "species": "pikachu",
  "kind": "fed|drank|rested|socialized|fled|explored|displayed|played|perched|investigated",
  "valence": -1.0..1.0,
  "at": [x, y, z],
  "sim_behavior": "string (backend behaviour at completion)",
  "timestamp_ms": 0
}
```

Server side should record into PPIL memory/experience learning keyed by
organism_id (creating the individual record on first event), append a
ledger event, and return the updated disposition summary. Until then
the callback is the integration point; events are not persisted.

### Performance budget

- ≤24 full GLB models, ≤40 autonomous agents (movement/senses/physics),
  remainder billboards/spheres.
- Sensing 5 Hz staggered; A* on goal assignment only; steering/physics
  O(agents × neighbours) via spatial hash; drive channel allocation-
  free per frame (one reused object per runtime).
- Model downloads: median 60.5 KB, per-species template dedupe, LRU
  disposal; Draco decoder fetched once from CDN on first model.
- No shadow maps (blob shadows), no physics WASM, no navmesh WASM.

### Honest limits (M2–M4)

- **No live render test yet**: build passes and the backend surface is
  verified live, but no model has been visually rendered in a browser
  in this pipeline — first real render is a human button press.
  Orientation caveat: several source models are not Y-up at rest and
  bbox axis conventions vary; scale/orientation normalization is
  heuristic (bounds-centred, feet at min-Y) and may show rotated or
  sunk models for some species until audited per species (M5).
- Clip semantics are keyword guesses; most shipped clips are opaque —
  procedural animation is the baseline, clips a bonus.
- Sensory/collider/family values are labelled derivations with
  provenance/confidence, not measurements; debatable body plans carry
  lower confidence.
- Client-side movement is an execution layer between authoritative sim
  ticks, not a second simulation: drift re-anchors (snap beyond 25
  units), and experience events do not yet persist server-side.
- All assets remain `development_only_url_load`; a publicly
  distributable release needs original or properly licensed creature
  assets (see Asset policy).

## HD texture enhancement (2026-12-14)

Registry GLBs ship small embedded WebP textures — benchmark five
sampled 2026-12-14: Pikachu 128×256…256×256, Bulbasaur
512×512…1024×512, Pidgeotto 64×64…256×256, Squirtle 256×256…512×256,
Gyarados 64×64…512×256. Native HD assets do not exist for these
models, so `frontend/src/organism3d/rendering/hdTextures.ts` enhances
what ships, client-side at runtime only (models/textures remain
URL-only, never bundled or redistributed):

- Immediate: sRGB colour space on colour/emissive maps, linear space
  on data maps, renderer-max anisotropy, trilinear mipmaps, and
  family-aware PBR tuning (roughness/metalness/env intensity;
  clearcoat only on physical materials of wet/sleek families; vertex
  colours, transparency, alphaTest and side preserved).
- Async (idle-scheduled, swapped in when ready, first render never
  blocks): canvas upscale 2×/4× capped at 2048px (1024px on
  phone/low-memory devices), unsharp mask + mild contrast/saturation,
  luminance-derived bump and roughness-variation maps. Row-chunked,
  max 2 concurrent enhancements, no per-frame cost.
- Cache: per-source-texture bundles, refcounted, byte-budgeted LRU
  (48 MB constrained / 128 MB desktop; only unreferenced bundles
  evict). One species in a habitat enhances once.
- Applies to every full model (viewer + habitat L0/L1); artwork
  billboards unchanged. Global toggle in viewer + habitat, persisted;
  toggle-off restores exact original material state.
- Honest label: "HD-enhanced runtime textures (upscaled/sharpened
  client-side)" — enhancement of low-res sources, not native HD
  assets; it cannot invent detail the source never had.
