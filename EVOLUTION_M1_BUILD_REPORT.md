# POKÉBIO Evolutionary Intelligence — Milestone 1 Build Report

Date: 2026-12-11 · Branch: `main` · Base: Autopoiesis commit `6d238ed`

**Breeding is not scripted.** Milestone 1 (Reproduction and
Breeding) adds the compatibility, development, and parental-care
engines on top of the v1.1 autopoietic lifecycle — as a sibling
module that depends on Autopoiesis, never a parallel system.

## Verification (all run in this environment)

| Check | Result |
|---|---|
| `python -m pytest backend/tests/ -q` (repo venv) | **96 passed, 1 warning, 0 failed** — 73 pre-existing + 23 new |
| `npm run build` (frontend) | **Passes** (`tsc -b && vite build`). Chunk-size warning is pre-existing |
| Live API smoke test (uvicorn, port 8005) | All endpoints 200; see below |

## Live smoke test (uvicorn, port 8005)

- `GET /api/v1/evolution` → milestone 1, workspaces
  `[breeding_laboratory, offspring_development]`, M2/M3 workspaces
  explicitly listed as not in M1.
- Compatibility (Pikachu male × Pikachu female, mature, healthy) →
  compatible, score 1.0, reasons name the egg-group match.
- `POST /evolution/breed` (seed 7) → offspring embryo
  `pikachu_offspring_7b5723`; advance 40 ticks → **juvenile** with
  events embryonic → incubation → hatching → juvenile.
- Living Forest run, 200 steps, seed 42, evolution on (live server):
  **10 autonomous pairings, 9 hatchings, 5 maturations,
  143 care feedings**; first pairing oddish_042 × oddish_046
  (utility 0.2011, step 75); first hatching oddish_049 (step 95,
  parents oddish_042/oddish_046) with stage physiology energy 0.6,
  max speed 0.35, temp tolerance 7.11 — stage scaling, measured.
- WorldForge Living Forest, 200 steps, seed 42, evolution on:
  **17 pairings, 17 juveniles** in the render state
  (`development_stage` + `sex` per agent).

## Decisive experiment (measured, in the test suite)

`test_decisive_thermal_tolerance_inheritance`: offspring of
high-tolerance parents (temp_tolerance 20) vs low-tolerance parents
(8), 20 ticks at 0 °C, no intake, activity 0.3 — high-tolerance
energy **0.297 vs 0.269**, thermal stress **0.241 vs 0.611**.
Inherited traits measurably change performance.

## What is real

- **Compatibility engine** (`evolution/reproduction.py`): hard blocks
  (egg-group mismatch, Ditto×Ditto, genderless without Ditto, same
  sex, immaturity, low energy/injury, low drive, same lineage,
  thermal mismatch) with named reasons; score reductions for
  inbreeding risk / unknown sex / low shelter. Eight mating systems
  as distinct models. Mate selection is spec §9.2 utility
  (Need × Relevance × Opportunity × Preference × Context − Cost −
  Risk), deterministic per seed; no candidate above the floor means
  no pairing.
- **Development engine** (`evolution/development.py`): 8 stages with
  per-strategy durations; stage scaling is a multiplier on the
  physiology engine (juvenile: speed 0.35×, basal 1.4×, temp
  tolerance 0.6×, recovery 0.7×; juvenile state energy 0.6, hunger
  0.5, social need 0.7, drive 0.0). Fixes the v1.1 honest limit:
  juveniles no longer spawn at adult physiology.
- **Parental care** (`evolution/parental_care.py`): nest-site
  selection (WorldForge shelter zones preferred), feeding (parent
  pays the transferred energy), protection, social learning into
  `learned_weights` — separate from the genome, decaying, never
  inherited, adjusting only a behavior preference by ≤ 0.2.
- **Canonical layer** (`evolution/canonical.py` +
  `data/canonical_breeding_rules.json`): PokéAPI pokemon-species /
  egg-group / gender / evolution-chain via the existing cached
  client (seed fallback offline); versioned, generation-tagged rules
  registry for Ditto, egg moves, ability/nature inheritance, IV-like
  variation, incubation, baby restrictions. Canonical data stays
  `canonical_fictional_data`.
- **Seed data** (`evolution/seed_data.py`): curated reference rows
  for all 10 benchmarks (maturation, lifespan, clutch, system,
  care, nest, egg group, sex ratio) with sources (PokéAPI growth
  rate, AnAge, BIRDBASE, EltonTraits/AVONET). NestWatch not used.
- **Wiring** (`simulation/ecosystem.py`, `simulation/world_sync.py`,
  `worldforge/world_api.py`): `EcosystemModel(evolution=True)` /
  `run_world_simulation(..., evolution=True)` — both default off, so
  v1.0 / WorldForge / Autopoiesis runs are unchanged. The reproduce
  phase now runs mate-seeking → selection → compatibility →
  fertilization → incubation → hatching → stage-scaled juvenile.
  Breeding/development events surface in the WorldForge render state.
- **API** (`evolution/evolution_api.py`, `/api/v1/evolution/`):
  info, breeding-rules, seed-data, canonical records, compatibility,
  mate-selection, breed (422 on blocked pairings), offspring
  development / advance, parental care, events, living-forest run.
- **Frontend** (`frontend/src/pages/EvolutionLab.tsx`, route
  `/evolution`, 17th module): Breeding Laboratory + Offspring
  Development only — no M2/M3 workspaces, not even as placeholders.
  Every number comes from the API.

## Fixes found during the build (each a real measured failure)

1. **Evolution flag never reached the agents**: `EcosystemModel`
   set `self.autopoiesis = autopoiesis or evolution` but agent
   creation tested the raw `autopoiesis` parameter — with
   `evolution=True` alone, no agent got a lifecycle and zero phases
   fired. Fixed by normalising the local first.
2. **Pairings never happened in sparse populations**: with 12 agents
   in 100×100 space, a mate was almost never within the 25-unit
   pairing radius when the guard fired (0 pairings in 400 steps).
   Fixed architecturally, not by widening the radius: reproductively
   ready adults now *seek* mates — directed movement toward the
   nearest mature conspecific at the same speed budget. 300 steps:
   2 pairings, 2 hatchings, 2 juveniles.
3. **Pairing-failure spam**: a failed courtship did not spend the
   reproduction cooldown, so the guard re-fired every tick (3,651
   failures in one run). A failed attempt now spends the cooldown
   (101 failures, then 86 in the final run).
4. **WorldForge reproduce could never fire**: `world_sync` never
   built reproductive drive, so the guard's drive threshold was
   unreachable in-world (0 pairings in 120 steps). Drive now builds
   under energy surplus exactly as in the 2D model (adults only when
   evolution is on). 200 steps: 17 pairings.
5. **Frontend TS**: `unknown && JSX` is not a valid ReactNode —
   fixed with a typed view of the API payload.

## Architectural mitigations (as assigned)

- No scripted breeding: selection runs inside the sim; the API/UI
  override passes the same guards (422 on blocked pairings).
- Reproduction only via the lifecycle reproduce guard; no scheduler,
  cron, UI timer, or parallel loop.
- Offspring behavior emerges from inherited physiology/personality
  + parental-care learning; no behavior tree is cloned.
- Development is a physiology-engine multiplier, not special-case code.
- AI never decides pairings or per-tick behavior; deterministic
  rules + seeded RNG; every breeding event records its seed.
- Canonical / biological / speculative labels preserved; caps
  (2× population, 50-tick cooldown, 5 mutations) unchanged.
- Determinism verified: same-seed reruns byte-identical stats.

## What is NOT run here (honest limits)

- Shadow sims still use the 2D ecosystem model, not the nav-aware
  WorldForge sim (same caveat as v1.1).
- No live LLM was called; the module works with AI fully disabled.
- In-memory registries (development, care, breeding events) reset
  on server restart (same pattern as v1.0/v1.1).
- Mate convergence is density-dependent: sparse populations pair
  rarely; pairing failures are recorded, not hidden.
- Sex ratios in the seed rows are reference values (PokéAPI
  `gender_rate` is null in the current seed file); assignment is
  seeded and deterministic, but the ratios are speculative.
- Docker Compose not validated (no Docker in this environment).

## New / changed files

**Backend (new):** `backend/app/evolution/` (`__init__`, `models`,
`seed_data`, `canonical`, `reproduction`, `development`,
`parental_care`, `evolution_api`, `data/canonical_breeding_rules.json`).
**Backend (changed):** `backend/app/main.py` (router),
`backend/app/simulation/ecosystem.py` (opt-in evolution + mate-seeking
+ stage-scaled juveniles + care), `backend/app/simulation/world_sync.py`
(opt-in evolution, drive build, render-state stages),
`backend/app/worldforge/world_api.py` (simulate accepts the flag).
**Tests (new):** `backend/tests/test_evolution_m1.py` (23 tests).
**Frontend (new):** `frontend/src/pages/EvolutionLab.tsx`.
**Frontend (changed):** `frontend/src/App.tsx` (route),
`frontend/src/components/Layout.tsx` (nav),
`frontend/src/lib/api.ts` (evolution calls).
**Docs (new):** `docs/EVOLUTION_M1.md`. **Changed:** `README.md`.
