# POKÉBIO WorldForge — Build Report

Date: 2026-12-10/11 · Branch: `main` · Base: v1.0 commit `588dbde`

**HunyuanWorld generates the world. POKÉBIO makes it alive.**

WorldForge is an additive expansion of POKÉBIO v1.0. Nothing in v1.0 was
removed, renamed, or broken: all 33 pre-existing backend tests still pass,
all 14 existing frontend pages and routes are untouched, and the v1.0 API
surface is unchanged.

## Verification (all run in this environment)

| Check | Result |
|---|---|
| `python -m pytest backend/tests/ -q` (repo venv) | **53 passed, 1 warning, 0 failed** — 33 pre-existing + 20 new (19 worldforge + 1 world-sync file; the count grew to 20 with the unique-id test added after the live smoke test) |
| `npm run build` (frontend) | **Passes** (`tsc -b && vite build`, 11.5 s). One chunk-size warning (>500 kB bundle, pre-existing R3F/ECharts weight) — not a failure |
| Live API smoke test (uvicorn, ports 8002/8003) | `GET /worldforge/providers` → 5 providers, default `local`; `GET /worlds/living-forest` → 234 entities, 8 zones, 6 render meshes; `POST /generate` (local, seed 7) → job `ready`, world `local-7-b6a49516`; worlds list then shows both the generated world and the demo — generation no longer overwrites the demo (see "Fix found live" below) |
| Drought experiment, live endpoint, seed 42, 120 steps | Reproduced exactly — see table below |

## What is real

- **Provider-independent generation interface** (`backend/app/worldforge/generator.py`):
  abstract `WorldGenerationProvider` (`generate_panorama` / `generate_scene` /
  `get_job_status` / `retrieve_world`), job lifecycle
  queued → running_panorama → running_scene → analyzing → ready / failed,
  registry from env `WORLDFORGE_PROVIDER` (`local` | `manual` | `runpod` |
  `modal` | `huggingface`, default `local`). Cloud providers raise
  `ProviderNotConfigured` when their endpoint/key env vars are unset.
- **World management** (`scene_manager.py`): CRUD + versioning, asset manifest,
  `LocalStorage` under `world_assets/worlds/`, `S3Storage` (lazy boto3 import,
  S3-compatible via env).
- **Interpretation** (`world_interpreter.py`): POKÉBIO's rules map generated
  objects to environmental entities — the spec's tree example
  (`habitat_tree_001`, climbable / shade / shelter / nesting) is verified by
  test; all 10 categories (tree, grass, river, pond, waterfall, rock, cave,
  log, burrow, flower, clearing, nest) are covered.
- **Registry / habitat mapping** (`object_registry.py`, `habitat_mapper.py`):
  queries by category/role/zone, nearest resource; light/moisture/resource
  fields and microhabitats from terrain + vegetation density.
- **REST API** (`world_api.py`, prefix `/api/v1/worldforge`): generate,
  generate-from-image, jobs, worlds list/get, assets, analyze, populate,
  simulate, state, drought experiment, manual GLB/GLTF upload, fields.
- **Simulation integration** (`backend/app/simulation/`): `navigation.py`
  (grid navmesh from heightfield, slope limits, water barrier/traversable,
  A*), `environmental_interactions.py` (capabilities derived from morphology /
  physiology / behaviour — no hard-coded species logic in the core),
  `organism_controller.py` (need-driven movement, urgent-need interrupts,
  flee), `world_sync.py` (sim-authoritative render-state DTO + SHA-256 hash,
  deterministic per seed).
- **Living Forest demo** (`world_assets/environments/living_forest/living_forest.json`,
  built by `backend/app/worldforge/living_forest.py`): 240 m, 48×48
  heightfield, river + waterfall + pond, 234 entities, 8 zones, 6 render
  meshes / 365,808 triangles, 25 collision volumes, 5 nav surfaces, 7
  resource zones. Population: Pikachu 8, Bulbasaur 8, Caterpie 12,
  Pidgeotto 4, Squirtle 6, Oddish 10.
- **WorldForge Studio frontend** (`frontend/src/pages/WorldForgeStudio.tsx`,
  `components/worldforge/` ×5, `visualization/` ×6 incl. R3F `WorldRenderer`,
  `HabitatObjects`, `OrganismRenderer`, `NavigationOverlay`,
  `EnvironmentalEffects`): route `/worldforge`, nav entry added; Living
  Forest loads and runs in-browser from the backend; simulation is
  backend-authoritative, the renderer only displays.
- **Docs**: `docs/WORLDFORGE.md` (architecture, five components, API, dual
  geometry, roadmap phases 1–8), `docs/RUNPOD_DEPLOYMENT.md` (RunPod
  Serverless spec + Modal/HF alternatives), `docs/WORLDFORGE_LICENSE.md`
  (Tencent HunyuanWorld-1.0 Community License — see below).
- **Repo wiring**: `README.md` (WorldForge section + Living Forest
  quickstart), `docker-compose.yml` (optional `gpu` profile for
  `worldforge-service`; main app deploys without it), `.env.example`
  (`WORLDFORGE_PROVIDER`, `RUNPOD_*`, `MODAL_*`, `HF_*`, S3 vars — placeholders
  only, no real secrets), `.gitignore` (generated worlds, model weights/cache).

## Measured drought experiment — Living Forest, seed 42, 120 steps, 48 agents

Run live against the API endpoint (`POST /worldforge/worlds/living-forest/experiments/drought`).

| Metric | Baseline | Drought (0.8) | Shift |
|---|---|---|---|
| Alive (of 48) | 32 | 25 | −7 |
| Avg energy | 0.724 | 0.686 | −0.038 |
| Avg hydration | 0.436 | 0.086 | −0.350 |
| Avg hunger | 0.406 | 0.511 | +0.105 |
| Avg stress | 0.470 | 0.720 | +0.250 |
| Competition events | 5,463 | 8,187 | +2,724 |
| Predation events | 7 | 8 | +1 |
| Water-zone occupancy | 0.594 | 0.720 | +0.126 |

By-species survivors, baseline → drought: Bulbasaur 8→8, Caterpie 7→2,
Pidgeotto 1→1, Squirtle 6→3, Oddish 10→10, Pikachu 0→1. Competition counts
are per-pair-per-step co-location counts in shared resource zones — the
*drought increase* (+2,724) is the meaningful signal, not the absolute
magnitude. Across seeds 42/7/123 at 60 steps: 40–43/48 alive with all six
species present in most seeds; at 120 steps 25–32 alive. Pikachu is the
most fragile species (high activity cost + Pidgeotto predation) — a
scarcer-habitat calibration pass is a sensible follow-up, not an
architectural defect.

## Sim-tuning fixes applied (each fixed a real measured failure)

1. `zone_at()` returns the smallest-area containing zone (the whole-map
   forest zone previously shadowed all microhabitats).
2. Resource targeting picks the nearest zone and the nearest point of that
   zone (was the river-zone centre, mid-river ~90 m from a thirsty agent).
3. Urgent needs (hydration < 0.55, hunger > 0.4, energy < 0.65) interrupt an
   in-progress path each tick.
4. Forage thresholds lowered; exploration speed ×0.4 (agents burned their
   whole energy budget wandering before hunger triggered foraging).
5. Spawning near a resource the organism actually uses.
6. Exertion normalised by the species' own max speed.
7. Predator satiation cooldown (15 ticks) + reduced predation damage; prey
   flee to shelter within 12 m of a predator.
8. Competition changed from distance-based encounters to sharing a scarce
   resource zone, stress scaled by scarcity (drought had *reduced*
   distance-based competition because fewer agents were alive).

## Fix found live (after the first test run)

The local provider's builder always returned `id="living-forest"`, so a
`POST /generate` with a different seed/name silently overwrote the demo
world in the store. Fixed in `generator.py`: only the canonical demo
(seed 42, name "Living Forest") keeps `living-forest`; any other
generation gets a unique id (`local-{seed}-{uuid8}`). Covered by
`test_local_provider_generated_worlds_have_unique_ids` and re-verified
live (generated `local-7-b6a49516` coexists with `living-forest`).

## What is NOT run here (honest limits)

- **HunyuanWorld GPU inference was NOT executed in this environment.**
  No GPU, weights not downloaded, upstream demo modules (`demo_panogen.py` /
  `demo_scenegen.py`) are not vendored — they must be checked out/mounted
  from Tencent/HunyuanWorld-1.0 at deploy time. The two-stage wrapper
  (`worldforge-service/hunyuanworld/pipeline.py`) preserves the upstream
  structure with lazy torch imports, but it has not run end-to-end.
- **RunPod / Modal / Hugging Face adapters are deployable code, not
  live-tested endpoints.** No RunPod endpoint, Modal app, or HF Space was
  created or called; no credentials were used. They are the next deploy
  step, per `docs/RUNPOD_DEPLOYMENT.md`.
- **Docker Compose was not validated** (no Docker in this environment) —
  same caveat as v1.0; the `worldforge-service` compose profile is
  declarative and optional.
- **The local procedural Living Forest is the working demo now.** It is
  deterministic, fully exercised by tests and the live API, and it is what
  the Studio shows by default.

## Licensing

HunyuanWorld-1.0 is under the **Tencent HunyuanWorld-1.0 Community
License, NOT MIT/Apache**: EU/UK/South Korea exclusion, commercial
licensing above 1M MAU, hosted-service provider identification + no Tencent
endorsement, outputs not usable to improve unrelated AI models. WorldForge
is isolated behind the provider interface so another engine can substitute;
POKÉBIO core stays MIT. Full detail: `docs/WORLDFORGE_LICENSE.md`.

## New / changed files

**Backend (new):** `backend/app/worldforge/` (`__init__`, `models`,
`generator`, `living_forest`, `world_interpreter`, `object_registry`,
`habitat_mapper`, `scene_manager`, `world_api`), `backend/app/simulation/`
(`navigation`, `environmental_interactions`, `organism_controller`,
`world_sync`).
**Backend (changed):** `backend/app/main.py` (router), `backend/requirements.txt`
(`python-multipart`, needed by the upload endpoint).
**Service (new):** `worldforge-service/` (`hunyuanworld/__init__`,
`hunyuanworld/pipeline`, `workers/runpod_handler`, `workers/modal_app`,
`workers/hf_space_app`, `workers/__init__`, `Dockerfile`, `requirements.txt`,
`README.md`, `generated_worlds/.gitkeep`).
**World data:** `world_assets/environments/living_forest/living_forest.json`.
**Tests (new):** `backend/tests/test_worldforge.py`,
`backend/tests/test_world_sync.py`.
**Frontend (new):** `frontend/src/pages/WorldForgeStudio.tsx`,
`frontend/src/components/worldforge/` (WorldGenerator, HabitatEditor,
PopulationManager, LiveSimulation, EcologicalAnalytics),
`frontend/src/visualization/` (WorldRenderer, OrganismRenderer,
HabitatObjects, NavigationOverlay, EnvironmentalEffects, worldTypes).
**Frontend (changed):** `frontend/src/App.tsx` (route), `frontend/src/components/Layout.tsx`
(nav), `frontend/src/lib/api.ts` (worldforge calls).
**Docs (new):** `docs/WORLDFORGE.md`, `docs/RUNPOD_DEPLOYMENT.md`,
`docs/WORLDFORGE_LICENSE.md`. **Changed:** `README.md`,
`docker-compose.yml`, `.env.example`, `.gitignore`.
