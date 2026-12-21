# POKÉBIO — Architecture

_Last reconciled: 2026-12-21, against remote `main` head `982fd498`
(54 snapshot pushes recorded in the sync record). Live snapshot that day
(~13:00 ET, dated — values move): persistent world tick 3712, population
3,011 and advancing; species coverage 151/151 gaps {}; MoveForge 594 moves;
RSI corrections overlay v0 (empty), multilimbed parameter overlay v1.
M3 reconciliation below remains the record for the two red science gates._

## Principles (non-negotiable, spec §18)

1. **Physiology-first**: behavior emerges from physiological state, not scripts.
2. **Independent simulation engine**: organisms behave with the AI provider offline.
3. **Scientific traceability**: every interpretation carries source + confidence.
4. **Species-independent core**: no Pokémon-specific logic in the simulation engine.
5. **Modular physiology**: specialized organs are composable modules.
6. **Reproducible simulation**: seed + config + model version ⇒ identical results.
   Extended by PPIL 1.4: seed + trait-ledger version + inference event log
   ⇒ reproducible generative inputs and vocabulary.
7. **Foundation rule**: build and iterate on what exists; expansions merge
   into existing systems, never replace them wholesale.
8. **Honest gates**: pre-registered science gates that fail stay red and are
   reported as failures; fixes are on principle, never threshold-tuning.

## System overview (current)

```
Browser (React + TS + Tailwind + Three.js/R3F + ECharts)
  26 pages · UORIE/UPAAS 3D organisms · Living Forest/World/LWEE scenes
        │  /api/v1  (same-origin when served by the backend)
FastAPI backend ── Pydantic models ── SQLite default (Postgres-ready)
  ├─ Core: PokéAPI client, analogue, physiology, behavior, validation, export
  ├─ Simulation: ecosystem model (deterministic; Mesa 3 if installed)
  │    opt-in layers, OFF = bit-identical parity (Living Forest 11/8/106):
  │    personalities · tick learning · day/night · environments
  ├─ Autopoiesis v1.1: lifecycle, policy-genome mutation, shadow-sim selection
  ├─ Evolution M1: reproduction, development, parental care
  ├─ Evolution M2: 8-locus diploid genetics, tskit pedigree, heritability
  ├─ Evolution M3: population genetics, drift/FST/divergence (2 red gates, below)
  ├─ Canonical evolution: 78 chains / 151 Gen-1 dex, guarded lifecycle events
  ├─ PPIL 1.0–1.4: personality kernels (151), evidence registry, adaptive +
  │    hereditary emergent traits, tick learning + parent inheritance,
  │    governed trait ledger (snapshot isolation, CRDT-like merge)
  ├─ Environments: 151 niche profiles, 14 biomes, 20-compartment roaming
  ├─ WorldForge: HunyuanWorld generation (Modal GPU worker), same-origin
  │    proxy, decimated scene-web.glb, tandem live-simulation overlay
  ├─ UORIE: 151-species GLB model registry (URL-only), UCAS procedural +
  │    clip animation, autonomous movement/navigation/sensory/bridge
  ├─ OSIA + PUCP: emotions, directional relationships, groups, social
  │    learning/traditions; communication repertoires (151), receiver-side
  │    interpretation, learned conventions; Observatory UI
  ├─ Navigation: grassland navmesh (backend artifact) + A* profiles,
  │    organism picker, terrain-following habitat rendering
  ├─ UPAAS: 21-state animation machine, 19 expressions, per-species
  │    manifests, IK/springs, model-eyes face default (overlay opt-in),
  │    HD-enhanced runtime textures (labelled upscale)
  ├─ RSI lanes 1–4: motion telemetry, visual-QA regression (goldens
  │    re-baselined 2026-12-21, 15/15), shadow parameter evolution
  │    (multilimbed overlay v1 approved), orchestrator proposals;
  │    validated bounded-parameter auto-apply (gated, reversible, audited);
  │    weekly Monday 09:00 ET run
  ├─ P3DES: Gemini diagnosis, Blender 4.3.2 candidate worker, PQI,
  │    engineering memory; candidates never production-direct
  ├─ HLEE: Living Forest terrain/vegetation/hydrology/atmosphere, EIL
  │    spatial context, real-time Open-Meteo weather, type/ability
  │    affinity (151), Gemini narration (HLEE_API)
  ├─ MoveForge: 151 move pools / 594 moves, biological interpretation
  │    with evidence labels, physiological costs, autonomous planner,
  │    UPAAS-mapped execution + effects
  ├─ LWEE: companion interactions (accept/decline/…), bonding, memory,
  │    autonomous initiative, UPCP, evidence-only journal; GAME_ENGINE_API
  │    Gemini proposals only, deterministic fallback
  └─ PAI 1.0: governed 8-agent coordination over RSI/P3DES/HLEE, research
       proposed-evidence queue, bounded experiments, approval queue;
       adopts nothing itself
Persistent automation (Modal, CPU): API + 15-minute heartbeat advancing and
  persisting the living world (genetics, pedigree, learned behaviour,
  evolutionary dynamics, trait ledger, compartment state, health/mortality
  state); frontend served same-origin from the backend image. Native
  mortality/disease with a soft 500/species cap (no cull, births never gated)
  and all-151 seed-bank rescue keep the world bounded and diverse
  (docs/POPULATION_DYNAMICS.md). Inference is event-triggered only, never
  per-tick: Cloudflare Workers AI for PPIL interpretations; separate Gemini
  keys for P3DES, HLEE, and LWEE proposals.
```

## Module map

```
frontend/                  Vite + React + TypeScript + Tailwind
  src/lib/api.ts           Backend client (+ defensive normalization)
  src/pages/*              26 pages (Dashboard … Living World; see README routes)
  src/components/          Layout (phone-compact nav), HabitatScene,
                           worldforge/ (GlbEnvironment, GlbWorldViewer,
                           generatedWorld heightfield, LiveSimulation)
  src/organism3d/          UORIE: assets, animation, rendering, movement,
                           navigation, physics, interaction, bridge
  src/visualization/       OrganismRenderer, WorldRenderer, DayNightSky,
                           CompartmentOverlay, pokemonArtwork (URL-only)
backend/
  app/main.py              FastAPI app, /api/v1 routers, CORS,
                           env-gated same-origin SPA serving
  app/models.py            Pydantic models; canonical vs interpretation split
  app/services/            pokeapi_client, analogue/physiology/behavior/
                           validation engines, organism_store, export,
                           ai_assistant, model_registry, environment_assets,
                           environment_generation, environment_orchestration
  app/simulation/          ecosystem.py, daynight.py, world_persistence.py
  app/autopoiesis/         lifecycle, mutation, lineage, shadow simulation
  app/evolution/           M1 reproduction / development / parental care
  app/genetics/            M2 genome, segregation, pedigree, heritability
  app/population/          M3 frequencies, selection, drift, FST, divergence
  app/canonical_evolution/ chains (78), triggers, stages, guarded evolve
  app/personality/         PPIL: models (incl. trait_ledger), engines
                           (heredity, tick_learning, evolution_carry),
                           inference (providers + validator), memory, api
  app/environment/         biomes, niches (comfort), compartments (roaming)
  app/worldforge/          world generation providers + job handling
  app/social_intelligence/ OSIA engine (emotions/relationships/learning)
  app/communication/       PUCP repertoires, interpretation, conventions
  app/navigation/          navmesh build/query, locomotion profiles
  app/telemetry/           RSI lanes: motion_quality, param_evolution,
                           rsi_orchestrator, auto_apply (gated overlay)
  app/ai_3d_studio/        P3DES agents, diagnostics/PQI, Blender worker
  app/hlee/                terrain/vegetation/hydrology core, weather
                           (Open-Meteo), affinity, Gemini client
  app/moveforge/           registry, interpreter, planner, effects
  app/living_world/        LWEE interactions/bonding/memory/journal, AI client
  app/pai/                 agent registry, cycle, memory, research, experiments
  app/routers/             pokemon, biology, analogues, organisms, physiology,
                           behavior, habitats, simulations, exports, ai,
                           models, environments, environment_assets,
                           persistent_world, worldforge_proxy, social,
                           telemetry, ai_3d_studio, hlee, pai, moveforge,
                           living_world
  modal_backend_app.py     Modal deployment: API, automation heartbeat,
                           decimate_compartment CPU function
  data/                    seed_benchmarks.json (151), generated_analogues.json
                           (229 rows; porygon + mewtwo explicit no-analogue),
                           ppil_species_profiles.json (141 generated + 10
                           curated kernels = 151), model_registry.json (151),
                           niche_profiles.json (151), environment_assets.json
  db/init.sql              Postgres schema (migration target)
worldforge-service/        HunyuanWorld worker (Modal GPU; see hosting docs)
```

## Data model

PostgreSQL is the authoritative store in production; **SQLite is the
default** so the platform runs with zero external services. The persistent
automation world lives on a Modal Volume: world state JSON (schema-versioned,
backward-compatible loads), pedigree tree sequence, PPIL trait ledger
(append-only JSONL), personality memory, environment compartment state.
A dedicated **Neo4j service remains deferred** until graph traversal
complexity justifies it (spec §4).

## Key algorithms

- **AnalogueScore** = 0.25·Functional + 0.20·Physiological + 0.15·Morphological
  + 0.15·Behavioral + 0.15·Ecological + 0.10·EvidenceQuality (weights configurable).
- **Physiology tick**: Energy(t+1) = Energy + Intake − Basal − Activity − Specialized;
  Hydration and Fatigue follow the spec §8.3 equations; all values clamped 0..1.
- **Behavior selection**: instinct override (threat ⇒ escape) → utility max
  with a +0.08 hysteresis bonus for the current behavior. PPIL disposition,
  emergent traits, emotion/social context (OSIA) modulate
  utility within bounded factors; instincts are never scaled.
- **Simulation tick** (§13.3): environment → resources → senses → physiology →
  instincts → utility decision → movement → competition/predation → social →
  memory → population changes → metrics. Fixed agent order + seeded RNG.
  Opt-in layers (personalities, day/night, environments) insert into this
  pipeline; with all layers off the Living Forest baseline is bit-identical
  (11 pairings / 8 hatchings / 106 care feedings, 200 steps, seed 42).
- **Trait ledger merge** (PPIL 1.4): three-way merge (base, API projection,
  world registry) at automation run boundaries only — snapshot isolation
  during runs; evidence combines without double-counting shared base;
  acceptance is monotonic; genuine conflicts are recorded for explicit
  governance, never auto-resolved.
- **Compartment roaming**: comfort + need-weighted resources scored over
  reachable compartments, hysteresis settling, home-range fidelity;
  physiology coupling bounded (basal ×0.90–1.15, recovery ×0.85–1.20,
  water loss ×0.85–1.20).

## AI layer

Structured, schema-validated reasoning; never drives per-tick behavior and
never directly mutates authoritative simulation state. PPIL inference is
env-configured (Cloudflare Workers AI verified live) with a labelled LOCAL
FALLBACK; every interpretation is a trait-ledger event. Three separate
Gemini keys serve bounded proposal/diagnosis roles, each with deterministic
fallback and model-chain fallthrough on 404/429/5xx: P3DES diagnosis
(`Pokebio6ai_api`), HLEE narration (`HLEE_API`), LWEE player-interaction
proposals (`GAME_ENGINE_API`, daily budget, `mutates_state: false`).
Secret values live only in Modal secrets, never in the repository.
The assistant (`/api/v1/ai`) remains structured local reasoning by default.

## Evolution M3 — status reconciliation (2026-12-13)

An external review flagged an apparent discrepancy: the M3 build report
described a local build "not yet pushed" with 2 failed tests of 154, while
the README described M3 results as published. Both were true at different
times; the record is:

- **M3 was pushed** to GitHub `main` in commit `aa03b6d3` (37 files),
  knowingly carrying **2 red science-gate tests**. It has since been built
  on by PPIL 1.0–1.4 (`80696849`…`328ba9de`), UORIE (`fb5c8881`), tandem
  persistent world (`0a8027a5`), virtual environments (`51fd5d7c`,
  `b94f5251`) and frontend functionality fixes (`362bbc14`).
- **The 2 red gates are pre-registered science gates, not regressions:**
  - **G-M3-4 speciation candidate — FAIL.** The blocked pair crosses the
    divergence threshold, but so does the migration control: measured
    migration 0.004 (24 events / 3000 steps) is too weak to counteract
    drift in demes of Ne ≈ 10, and the cold deme collapses in both runs.
    The divergence measurement works; the gene-flow treatment is too weak.
  - **G-M3-0 energy-trait variance pathway — PARTIAL.** METAB resolves to
    variance calibration; RECOV does not — observed heritability slope
    0.231 sits below the permutation null ([0.255, 0.703]), i.e. real
    negative genotype–environment cross-covariance, mechanism unidentified.
  - All other M3 gates pass (G-M3-1/2/3/5/6); behaviour parity is
    bit-identical. Last full suite: **218 passed / 2 failed** — exactly
    these two gates (run before environments/frontend work; targeted
    neighbour suites green since; a fresh full-suite run is due).
- **Why they stay red:** thresholds were pre-registered; tuning them to
  pass would destroy the measurement. The repo knowingly carries the two
  red tests until an **M3 v2 fix-on-principle pass**: a strong gene-flow
  control (narrower demes / faster species / higher migration treatment)
  for G-M3-4, and identification + modelling of the RECOV
  genotype–environment covariance for G-M3-0. No doc should claim M3 is
  fully green, and none should claim it is unpushed — both would be wrong.
- Historical build reports (`EVOLUTION_M3_BUILD_REPORT.md` etc.) are
  point-in-time records; their "not pushed" lines describe the moment of
  writing and are superseded by this note and the sync record.

## Subsystem registry

Rule (adopted 2026-12-13): every subsystem carries a design document, an
API reference, and independently verifiable acceptance tests. Gaps are
listed honestly rather than papered over.

| Subsystem | Design doc | API | Acceptance tests |
|---|---|---|---|
| Core (ingestion, analogues, physiology, behavior, validation, export) | this file, [DATA_SOURCES.md](DATA_SOURCES.md) | [API.md](API.md) | `test_api.py`, `test_analogue.py`, `test_physiology.py`, `test_behavior.py`, `test_simulation.py`, `test_export.py`, `test_gen1_scale.py` |
| WorldForge generation + hosting | [WORLDFORGE.md](WORLDFORGE.md), [WORLDFORGE_HOSTING.md](WORLDFORGE_HOSTING.md), [WORLDFORGE_LICENSE.md](WORLDFORGE_LICENSE.md) | `/api/v1/worldforge/*`, proxy `/api/v1/worldforge/generated/*` | `test_worldforge.py`, `test_worldforge_proxy.py`, `test_world_sync.py` |
| Autopoiesis | [AUTOPOIESIS.md](AUTOPOIESIS.md) | `/api/v1/autopoiesis/*` | `test_autopoiesis.py` |
| Evolution M1 reproduction | [EVOLUTION_M1.md](EVOLUTION_M1.md) | `/api/v1/evolution/*` | `test_evolution_m1.py` |
| Evolution M2 genetics | [EVOLUTION_M2.md](EVOLUTION_M2.md) | `/api/v1/genetics/*` | `test_genetics_m2.py` (6/6 gates PASS) |
| Evolution M3 population | [EVOLUTION_M3.md](EVOLUTION_M3.md), [EVOLUTION_M3_DESIGN.md](EVOLUTION_M3_DESIGN.md) | `/api/v1/population/*` | `test_population_m3.py` (**2 red gates**, above) |
| Canonical evolution | [CANONICAL_EVOLUTION.md](CANONICAL_EVOLUTION.md) | `/api/v1/canonical-evolution/*` | `test_canonical_evolution.py` |
| PPIL personality 1.0–1.4 | [PPIL.md](PPIL.md) | `/api/v1/personality/*` | `test_personality_ppil.py`, `test_personality_adaptive.py`, `test_personality_scale.py`, `test_trait_ledger.py`, `test_daynight_learning.py` |
| Persistent automation | [BACKEND_AUTOMATION.md](BACKEND_AUTOMATION.md), [MODAL_DEPLOYMENT.md](MODAL_DEPLOYMENT.md) | `/api/v1/persistent-world`, `/health` | `test_world_persistence.py`, `test_persistent_world.py` |
| UORIE 3D organisms | [UORIE.md](UORIE.md) | `/api/v1/models/*` | `test_model_registry.py` |
| Environments / compartments | [ENVIRONMENTS.md](ENVIRONMENTS.md) | `/api/v1/environments/*` | `test_environments.py` |
| Environment assets / on-demand generation | [ENVIRONMENT_ASSETS.md](ENVIRONMENT_ASSETS.md) | `/api/v1/environment-assets/*` | `test_environment_assets.py`, `test_environment_orchestration.py` |
| Deployment | [DEPLOYMENT.md](DEPLOYMENT.md), [RUNPOD_DEPLOYMENT.md](RUNPOD_DEPLOYMENT.md) | — | live health/endpoint verification per deploy |
| OSIA social intelligence | [OSIA.md](OSIA.md) | `/api/v1/social/*` | `test_social_intelligence.py` |
| PUCP communication | [PUCP.md](PUCP.md) | `/api/v1/communication/*` | `test_communication.py` |
| Navigation / navmesh | [NAVIGATION.md](NAVIGATION.md) | `/api/v1/navigation/*` | navigation tests + frontend selftests |
| UPAAS animation | [UPAAS.md](UPAAS.md), [MODEL_AUDIT.md](MODEL_AUDIT.md), [OVERHAUL_VALIDATION.md](OVERHAUL_VALIDATION.md) | frontend runtime + `/api/v1/models/*` | UPAAS selftests (239 at last count), visual QA 15/15 |
| RSI lanes 1–4 + auto-apply | [MOTION_TELEMETRY.md](MOTION_TELEMETRY.md), [VISUAL_QA.md](VISUAL_QA.md), [PARAM_EVOLUTION.md](PARAM_EVOLUTION.md), [RSI_ORCHESTRATOR.md](RSI_ORCHESTRATOR.md) | `/api/v1/telemetry/*` | `test_motion_telemetry.py`, `test_param_evolution.py`, `test_rsi_orchestrator.py`, `test_auto_apply.py` |
| P3DES 3D studio | [P3DES.md](P3DES.md) | `/api/v1/studio/*` | `test_ai_3d_studio.py`, `test_blender_worker.py` |
| Population dynamics / mortality | [POPULATION_DYNAMICS.md](POPULATION_DYNAMICS.md), [BIODIVERSITY_REBALANCE.md](BIODIVERSITY_REBALANCE.md), [STEP_COST.md](STEP_COST.md) | persistent-world + species-coverage | `test_mortality_dynamics.py`, `test_biodiversity_rebalance.py` |
| HLEE Living Forest | [HLEE.md](HLEE.md) | `/api/v1/hlee/*` | `test_hlee.py` |
| MoveForge | [MOVEFORGE.md](MOVEFORGE.md) | `/api/v1/moveforge/*` | `test_moveforge.py` |
| LWEE Living World | [LWEE.md](LWEE.md) | `/api/v1/living-world/*` | `test_living_world.py` |
| PAI autonomous intelligence | [PAI.md](PAI.md) | `/api/v1/pai/*` | `test_pai.py` |

Known registry gaps: no single implementation-report index (build reports
live at repo root, point-in-time); `docs/API.md` is the endpoint index,
per-subsystem docs carry the detailed contracts.

## What is real vs stubbed (2026-12-21)

- Real and live: everything in the registry above; 151 benchmarks with
  analogues for 149/151; persistent world advancing on Modal automation
  (tick 3712 / pop 3,011 at the dated snapshot) under native
  mortality/disease and the soft 500/species cap; OSIA/PUCP social and
  communication state; HLEE real-time weather + affinity; MoveForge
  151/151 pools; LWEE companion interactions; RSI weekly run with gated
  auto-apply (overlay empty) and approved multilimbed overlay v1; P3DES
  Gemini + Blender candidate worker; PAI research/experiment queues.
- Honest partials: HLEE vegetation procedural low-poly, shader water,
  analytic interaction, synthesized audio, EIL not yet deep-wired into
  OSIA/physiology mutation; MoveForge 2D effect overlay, procedural motion
  (not per-move authored clips), not yet in the persistent behaviour loop;
  LWEE initiative/habitat actions are validated proposals; PAI agents are
  governed deterministic roles, not autonomous LLM agents; affinity, cost,
  and mortality parameters are modelled, not canon.
- Deferred / open: API authentication before public production (currently
  unauthenticated — top budget/security risk); 13 of 14 biomes `spec_only`
  (generation is an owner tap, budget-guarded); M3 v2 gate fixes
  (G-M3-4 FAIL, G-M3-0 PARTIAL stay red); FLUX/HunyuanWorld licence review
  before commercial use; Neo4j; Postgres (schema provided, SQLite default);
  ledger compaction; curated analogue literature sourcing; async backend
  WorldForge generation on the older path.
- Licensing: software MIT; Pokémon models/artwork URL-only runtime loads,
  never bundled or redistributed (see README Licensing & IP).

## Species-independence guarantee

The base system — simulation, physiology, behaviour, genetics,
reproduction, PPIL, OSIA, PUCP, HLEE, MoveForge, LWEE and PAI — is
**species-independent**: core logic never branches on a species name.
Species enter as profiles/data (canonical data, physiology parameters,
ecology diet/prey/competitors, personality kernels, chronotypes,
repertoires, canonical breeding rules). Curated tables for known
species are profile-layer data behind generic fallbacks: a novel
species supplies a profile and participates fully (derived ecology
relations, derived PPIL kernel, derived repertoire/chronotype,
profile-driven weather affinity, data-driven universal breeders).
Guarded by `backend/tests/test_species_independence.py`, which runs
synthetic novel predator/prey/grazer species end-to-end and fails if
base logic files gain species-name branches.
