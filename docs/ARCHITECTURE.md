# POKÉBIO — Architecture

_Last reconciled: 2026-12-13, against remote `main` head `362bbc14`
(16 snapshot pushes recorded in the sync record; see
[M3 status reconciliation](#evolution-m3--status-reconciliation-2026-12-13))._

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
  20 studio pages · UORIE 3D organisms · compartment overlay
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
  └─ OSIA: Organic Social Intelligence — IN PROGRESS (2026-12-13),
       emotions / relationships / social learning / communication;
       not yet landed, do not treat as operational
Persistent automation (Modal, CPU): API + 15-minute heartbeat advancing and
  persisting the living world (genetics, pedigree, learned behaviour,
  evolutionary dynamics, trait ledger, compartment state); frontend served
  same-origin from the backend image. Edge inference (Cloudflare Workers AI)
  is event-triggered only, never per-tick.
```

## Module map

```
frontend/                  Vite + React + TypeScript + Tailwind
  src/lib/api.ts           Backend client (+ defensive normalization)
  src/pages/*              20 studio pages (Dashboard … Personality Lab)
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
  app/routers/             pokemon, biology, analogues, organisms, physiology,
                           behavior, habitats, simulations, exports, ai,
                           models, environments, environment_assets,
                           persistent_world, worldforge_proxy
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
  emergent traits, emotion/social context (OSIA, in progress) modulate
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

Structured, schema-validated reasoning; never drives per-tick behavior.
PPIL inference providers are env-configured (Cloudflare Workers AI verified
live; Groq/OpenRouter fallbacks documented, accounts optional) with a
labelled LOCAL FALLBACK when unconfigured. Every interpretation is recorded
as a trait-ledger event (prompt hash, provider, model, validator outcome,
candidates proposed). The assistant (`/api/v1/ai`) remains structured local
reasoning by default; live LLM calls are opt-in only.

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
| OSIA social intelligence | in progress (2026-12-13) — design doc pending | pending | pending — acceptance benchmarks defined in blueprint, not yet implemented |

Known registry gaps: `docs/API.md` predates PPIL/UORIE/environments/
persistent-world endpoints (per-subsystem docs carry those contracts);
OSIA has no design doc or tests yet; no single implementation-report index
(build reports live at repo root, point-in-time).

## What is real vs stubbed (current)

- Real: everything in the registry above except OSIA; 151 benchmarks with
  analogues for 149/151 (porygon + mewtwo explicit no-analogue); persistent
  living world on Modal automation; HD generated environment in the live
  habitat; on-demand compartment generation (first real generation is a
  deliberate frontend tap, budget-guarded).
- In progress: OSIA (emotions, relationships, social learning, PUCP
  communication, Communication Observatory) — being built 2026-12-13.
- Deferred / honest limits: Neo4j; Postgres (schema provided, SQLite
  default); M3 v2 gate fixes; API authentication before public production
  (currently unauthenticated); ledger compaction policy; Rapier/Recast
  (evaluated, deferred on bundle size — analytic physics + steering/A*
  behind compatible interfaces); curated analogue literature sourcing.
