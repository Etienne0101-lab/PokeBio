# POKÉBIO v1.1 Autopoiesis — Build Report

Date: 2026-12-10/11 · Branch: `main` · Base: WorldForge commit `919c13c`

**The organism maintains, modifies, and reproduces itself.**

Autopoiesis is an additive expansion of POKÉBIO v1.0 + WorldForge.
Nothing in v1.0 or WorldForge was removed, renamed, or broken: all 53
pre-existing backend tests still pass, all 15 existing frontend pages
and routes are untouched, and the v1.0/WorldForge API surfaces are
unchanged (new behavior is opt-in behind `autopoiesis=True` /
`"autopoiesis": true`).

The supplied v0 `autopoietic-organism` demo contributed the *concept*
(7-phase lifecycle) only. Its implementation was not ported: no timer
phase cycling, no `exec()` of generated code, no base64 "replication",
no hardcoded API key, no random-walk stats, no mock generator.

## Verification (all run in this environment)

| Check | Result |
|---|---|
| `python -m pytest backend/tests/ -q` (repo venv) | **73 passed, 1 warning, 0 failed** — 53 pre-existing + 20 new |
| `npm run build` (frontend) | **Passes** (`tsc -b && vite build`). Chunk-size warning is pre-existing (R3F/ECharts weight) |
| Live API smoke test (uvicorn, port 8004) | All endpoints 200; see "Live smoke test" below |

## Live smoke test (uvicorn, port 8004)

Tracked Pikachu, seed 42:
- `initialize → grow` (tick 1) → `mature` (tick 40) → `mutate` (tick 50),
  with a mutation auto-proposed at the boundary — phases from physiology
  guards, not a timer.
- Proposed mutation `seek_food +0.25` (rule-based, labelled
  `speculative`) → shadow-sim verdict **ADOPTED, fitness delta +0.0227**
  (control 0.7303 vs mutant 0.7530).
- Exhausted physiology (energy 0.2, fatigue 0.7) → **dormancy** on the
  next tick; recycle → **1.554 kg biomass**.
- Living Forest run, 120 steps, seed 42: **410 phase transitions, 100
  mutations proposed (5 adopted / 95 rejected), 35 offspring
  (population 48 → 69, under the 2× cap), 10.835 kg biomass recycled**,
  final phases 62 mature / 7 grow / 14 recycle, deterministic on re-run.
- WorldForge `simulate` with `"autopoiesis": true` (30 steps): 48 phase
  transitions, `lifecycle_phase` present in the render state
  (`grow` at 30 steps; maturity/mutations need ≥ 40 ticks).

## What is real

- **Lifecycle** (`backend/app/autopoiesis/lifecycle.py`): pure guard
  function `evaluate_transition` — recycle (dead) > dormancy
  (energy < 0.25 and fatigue > 0.6; exit energy > 0.55, fatigue < 0.4)
  > reproduce (mature, energy > 0.7, drive > 0.5, 50-tick cooldown)
  > mutate (mature, age % 25 == 0, budget left) > grow (age < 40) >
  mature. Dormancy throttles the tick (activity 0, resting recovery,
  no move/interact). Recycle returns
  `weight_kg × 0.6 × (0.3 + 0.7·energy)` kg to the nutrient pool, which
  boosts food intake. Reproductive drive builds 6× faster under energy
  surplus, so reproduction is surplus-gated.
- **Policy genome** (`models.py`, `mutation_engine.py`): utility
  weights (0.5–2.0), behavior costs (±0.05), personality (0–1) as
  validated JSON patches. Three gates: schema validation, physiological
  consistency (patched profile must still validate; feeding/drinking
  can never be disabled), 5-category plausibility re-scored on the
  patched profile. State-driven needs make the genome load-bearing:
  behavior selection uses live physiology, and intake is gated on
  actually foraging/drinking — so a genome change measurably changes
  fitness.
- **Selection** (`selection.py`): head-to-head seeded shadow sims
  (4 agents, 60 steps), fitness =
  0.40·survival + 0.30·energy_balance + 0.20·foraging_efficiency +
  0.10·reproductive_drive; adoption needs delta > 0.01. Verdicts are
  cached on (species, genome, patch, steps, seed). Measured reference:
  `seek_food +0.25` adopted (+0.0227); `seek_food −0.50` rejected
  (−0.6779, all four shadow agents starve); deterministic on repeat.
- **Lineage** (`lineage.py`): recombination + 1–2 seeded mutations per
  offspring, genome snapshots per adopted mutation, rollback (history
  preserved, live genome restored), fork, graph queries.
- **Simulation wiring** (`simulation/ecosystem.py`, `simulation/world_sync.py`):
  `EcosystemModel(..., autopoiesis=False)` and
  `run_world_simulation(..., autopoiesis=False)` — both default off, so
  v1.0 and the published WorldForge drought numbers reproduce exactly.
  When on: phases emerge, dormancy throttles, mutations evaluate at
  boundaries, reproduction spawns inheriting juveniles, deaths recycle.
  `POST /worldforge/worlds/{id}/simulate` accepts `"autopoiesis": true`;
  `lifecycle_phase` surfaces in the render state.
- **API** (`autopoiesis/autopoiesis_api.py`, `/api/v1/autopoiesis/`):
  info, stats, tracked organisms (create/get/tick), propose, evaluate,
  lineage graph/rollback/fork, reproduce, dormancy, recycle, and
  `POST /simulations/living-forest`.
- **Frontend** (`frontend/src/pages/AutopoiesisStudio.tsx`, route
  `/autopoiesis`, 16th module): Lifecycle, Mutation Lab, Lineage,
  Analytics panels. Every number comes from the API — no random walks,
  no mock generator.
- **Docs**: `docs/AUTOPOIESIS.md` (architecture, phases, selection,
  safety rules, API table, measured reference run); README (module
  line, API table row, formula, v1.1 section).

## Fixes found during the build (each a real measured failure)

1. **Two age counters**: `Agent.age_ticks` and `LifecycleState.age_ticks`
   diverged — the guard read the lifecycle counter, which never moved,
   so no phase ever fired. Fixed by making `LifecycleState.age_ticks`
   authoritative and mirroring it to the agent DTO.
2. **Recovery competed with foraging**: `recover_energy` need was
   `max(1−energy, fatigue)`, so a hungry, low-energy organism rested
   instead of eating and starved. Changed to fatigue-only — an energy
   deficit is answered by foraging, not rest.
3. **Shadow habitat too scarce to measure**: food 0.35 starved every
   shadow agent (survival 0 for control and mutant alike). Raised to
   0.6 — still below the temperate-forest 0.7, but viable, so fitness
   differences are measurable.
4. **Reproduction could never fire in a run**: drive grows 0.001/tick
   from 0.1, so the 0.8 threshold was unreachable in 120 steps. Drive
   now builds 6× faster under energy surplus and the threshold is 0.5.
5. **Shadow-sim cost**: 100+ evaluations per 120-step run took ~10 s.
   Verdicts are now cached on their exact inputs (pure function) —
   a 120-step Living Forest run takes ~6 s.

## What is NOT run here (honest limits)

- **Shadow sims use the 2D ecosystem model, not the nav-aware
  WorldForge sim.** Fitness is measured in a simpler world than the
  Living Forest; the verdict mechanism is identical, but the fitness
  numbers are not WorldForge-native.
- **No live LLM was called.** The AI proposer falls back to the
  rule-based proposer when no live provider is configured (same as
  v1.0's AI assistant). The provider path is structured-output-only
  and passes the same validation gates.
- **Dormancy did not fire in the benign reference run** (energy stays
  high, fatigue ~0). It is covered by guard tests with crafted
  exhausted states and fires naturally in harsher habitats.
- **Juveniles spawn at adult physiology** (no juvenile growth stage
  yet). Growth staging is a follow-up.
- **The in-memory organism/lineage registry resets on server restart**
  (same pattern as v1.0 simulation runs); persistence is a follow-up.
- **Docker Compose not validated** (no Docker in this environment) —
  same caveat as v1.0/WorldForge.

## New / changed files

**Backend (new):** `backend/app/autopoiesis/` (`__init__`, `models`,
`lifecycle`, `mutation_engine`, `selection`, `lineage`,
`autopoiesis_api`).
**Backend (changed):** `backend/app/main.py` (router),
`backend/app/simulation/ecosystem.py` (opt-in autopoiesis +
genome_effects), `backend/app/simulation/world_sync.py` (opt-in
autopoiesis, render-state phase), `backend/app/worldforge/world_api.py`
(simulate accepts the flag).
**Tests (new):** `backend/tests/test_autopoiesis.py` (20 tests).
**Frontend (new):** `frontend/src/pages/AutopoiesisStudio.tsx`.
**Frontend (changed):** `frontend/src/App.tsx` (route),
`frontend/src/components/Layout.tsx` (nav),
`frontend/src/lib/api.ts` (autopoiesis calls).
**Docs (new):** `docs/AUTOPOIESIS.md`. **Changed:** `README.md`.
