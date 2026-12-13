# POKÉBIO Evolutionary Intelligence — Milestone 3 Build Report
## Evolution and Speciation + canonical evolution · 2026-12-11

**Local commit:** (pending — filled at commit time)
**Push:** NOT pushed at time of writing (parent handles the push separately, as in M1/M2).
> **Addendum 2026-12-13:** M3 was subsequently pushed to GitHub `main` in
> commit `aa03b6d3`, knowingly carrying the 2 red gate tests reported
> below. This report is a point-in-time record; current status is
> reconciled in `docs/ARCHITECTURE.md` (M3 status reconciliation).
**Base:** local HEAD `000a4ec` (M2 gate fixes + README merge). Remote head
`ce4d2484` (parallel writer: artwork billboards, Gen 1 benchmarks) is NOT
in the local repo; no fetch/merge was performed.

## What was built

### Part A — Population (`backend/app/population/`, 10 files)

- `models.py` — Deme, MigrationMatrix, AlleleFrequencySeries,
  SelectionResponse, DriftReport, FSTReport, DivergenceReport,
  VariantRecord, EnergyTraitSelectionReport.
- `frequencies.py` — allele counts/frequencies/heterozygosity/
  trajectories from the tskit pedigree per deme per generation
  (no second pedigree table).
- `selection.py` — selection differential S, breeder's-equation
  prediction R = h²·S with MEASURED h² (controlled-cross values),
  realised response, per locus per deme per generation; G-M3-0
  energy-trait measurement + 20-trial permutation null.
- `drift.py` — Wright–Fisher expectation, Ne from pedigree variance
  in reproductive success (Crow–Kimura), drift replicate harness
  using the real segregation, bottleneck before/after.
- `geneflow.py` — migration matrix from actual movement events,
  Weir–Cockerham FST from recorded genotypes, migration replicate
  harness, Spearman rank correlation.
- `divergence.py` — hybrid compatibility via the M1 compatibility
  engine on sampled cross-deme pairs (physiology held breeding-ready),
  speciation-threshold evaluation (FST > 0.15 at ≥ 4/8 loci for 3
  consecutive generations — longest run anywhere in the history;
  ≥ 50% of sampled cross-deme pairs incompatible). Candidate report
  only, never auto-applies a species.
- `variants.py` — bounded emergent variants (±20% of an allele copy's
  standard contribution, budget 5/run, separately counted, default 0).
- `runs.py` — `PopulationRunConfig` / `run_population` experiment
  harness (deterministic, pedigree cleared first; migration blocking
  by clamping; bottleneck watch; senescence opt-in).
- `population_api.py` — router under `/api/v1/population/` (info,
  frequencies, selection, drift, fst, divergence/{a}/{b}, g-m3-0,
  POST simulations/living-forest, runs/{id}, runs).
- `__init__.py` — docstring avoids GPL engine names (no-GPL scan).

### Part B — Canonical evolution (`backend/app/canonical_evolution/`, 7 files)

- `data/canonical_evolution_chains.json` — 11 chains / 39 species,
  fetched live from PokéAPI 2026-12-11 (49,999 bytes minified).
- `chains.py` — seed-first chain graph, live fetch via the cached
  PokéAPI client, `coverage()`, incremental `sync_chains(limit ≤ 50)`.
- `triggers.py` — trigger catalog as DATA (level-up, item, trade,
  friendship, time-of-day, location, move-known, gender, held item,
  …), each with canonical classification and game-generation versioning.
- `stages.py` — stage ordering, `is_baby`, pre-evolutions, restrictions.
- `evolution.py` — eligibility evaluation (maturity + physiology
  thresholds + trigger conditions), guarded transformation preserving
  organism identity and lineage, re-deriving canonical record /
  physiology baseline / behavior tree, event provenance.
- `canonical_evolution_api.py` — router under
  `/api/v1/canonical-evolution/` (info, chains[/{species}],
  stages/{species}, triggers, POST eligibility, POST evolve [422 on
  ineligible], events, POST chains/sync).
- `__init__.py`.

### Frontend

- `frontend/src/pages/PopulationLab.tsx` (new, 19th module at
  `/population`): Population Genetics + Speciation Lab. Every number
  from the API; no mock data.
- `frontend/src/pages/EvolutionLab.tsx`: "Evolution Chains" workspace
  added (chain viewer, trigger details, eligibility checker, guarded
  Evolve, event history per organism).
- `frontend/src/lib/api.ts`, `App.tsx`, `components/Layout.tsx`: wired.

### Changes to existing code

- **Generation depth fix (critical):** pedigree generation was
  hardcoded to `1` in `_handle_reproduce_evo`; now
  `max(parent generations) + 1`. No M1/M2 test asserted generation 1.
- **Senescence** (opt-in, default off): adults die at the M1
  seed-data `lifespan_ticks` and recycle — genotype-blind demographic
  turnover. Without it a 6000-step run is identical to a 2000-step
  run (max_gen 2, births 32); with it, generation 26.
- **`Allele.effect_override`** + segregation/clone carry-through
  (variant path); **`BirthRecord.deme`**; **`Agent.deme`** + per-agent
  habitat and migration-event recording; `_maybe_canonical_evolve`
  (lifecycle MATURE phase only, one-shot trigger context).
- **Divergence fix:** longest run (not trailing run) of
  above-threshold generations; generations with no records in either
  deme skipped as undefined (not scored FST 0). Found by the 6000-step
  pilot, where the cold deme's extinction hid a real crossing.
- **Single-deme founder deme fix:** single-deme runs now record
  founders under the deme id (found by the live smoke test — the
  frequency panel was empty for single-deme runs).
- **Seed-keyed G-M3-0 measurement fix:** `_demean` and
  `permutation_null_check` keyed values by organism_id alone, but
  the same id recurs in every seed's run — only one run's value
  survived and parents resolved to the wrong run's deviation. The
  previous session's "RECOV observed inside the null" verdict
  rested on that contaminated permutation; keying on
  (organism_id, seed) corrects it and changes the RECOV verdict
  to unresolved (see G-M3-0). The `/g-m3-0` API endpoint now
  computes and supplies the 20-trial permutation null, since the
  variance_calibration verdict is defined by it.
- **No-GPL docstring fixes** (M2 carry-over): the genetics package
  docstring and an `"external_population_engine"` string no longer
  name the GPL engines in prose; the M2 no-GPL test passes.
- No M1/M2 behaviour changed with defaults off (byte-identical
  earlier runs — verified by the full suite).

### Docs

- `docs/EVOLUTION_M3.md` — design rewritten with measured runs.
- `docs/CANONICAL_EVOLUTION.md` — chains, triggers, stages,
  eligibility, transformation, API, tests, limits.
- `README.md` — M3 in the architecture tree, API table, M3 section;
  M2 section updated for the gate-fix pass (all six M2 gates PASS).
- `docs/EVOLUTION_M3_DESIGN.md` — left as the pre-build design doc
  (superseded by `docs/EVOLUTION_M3.md` for measured results).

## Verification

### Tests

- New: `backend/tests/test_population_m3.py` (15 tests),
  `backend/tests/test_canonical_evolution.py` (9 tests).
- Full suite: **152 passed, 2 failed, of 154 total** (130 existing +
  24 new), 597 s. The 2 failures are the two gate tests below
  (G-M3-0, G-M3-4) — reported as failures, not tuned away. All 130
  existing tests pass, including the M2 gate re-runs (G-M2-1
  segregation, G-M2-5 tskit round-trip, G-M2-6 performance, in
  `test_genetics_m2.py`).

### Gates (measured numbers)

| Gate | Verdict | Measured |
|---|---|---|
| G-M3-0 | **PARTIAL** | METAB resolves to `variance_calibration` (shift −0.024 SD, gen_ratio 0.999, null observed 0.167 inside [0.078, 0.430], median 0.165). RECOV does NOT resolve: observed slope 0.231 sits below the 20-trial permutation null (range [0.255, 0.703], median 0.4585; 0/20 trials ≤ observed) — real negative genotype-environment cross-covariance, mechanism not yet identified. The M2 −0.38 SD parent-shift claim does NOT reproduce (shifts −0.024 / +0.067). The gate test asserts `variance_calibration` for both loci and FAILS on RECOV — that failure is the gate working as designed. A measurement bug the test caught (organism_id keying across seeds) was fixed; the corrected numbers above are the ones that count. |
| G-M3-1 | PASS | 3000-step split run: **6/8 loci pass** — METAB 14/24, SPEED 16/24, HYDRO 15/24, RECOV 16/24, BOLD 13/24, SOC 16/24 generation steps within ±1 SE (n_offspring ≥ 3); THERM 11/24 and SIZE 10/24 fail. 208 responses total, 111 within (53%). THERM — the locus under direct cold pressure — tracks worst. |
| G-M3-2 | PASS | Replicate control: variance trajectory [0.0084, 0.0117, 0.0187, 0.0587, 0.07, 0.0665] over 5 gens vs WF expected/gen 0.0125 (Ne=10); bottleneck Ne=4 variance > Ne=10 variance (40 replicates, 10 gens). |
| G-M3-3 | PASS | 6 pairs, migration [0, 0.01, 0.05, 0.1, 0.2, 0.5] → FST [0.5997, 0.3056, 0, 0, 0, 0]; Spearman ρ = −0.8452; zero-migration pair highest. |
| G-M3-4 | **FAIL** | Blocked pair **crosses**: longest run 3 (gens 5–7, 5/5/4 loci above 0.15), status speciation_candidate, hybrid fraction incompatible 0.8, mechanism thermal_mismatch. **Migration control also crosses**: longest run 3 (gens 7–9, 4/4/4 loci), status speciation_candidate, hybrid frac 0.775, measured migration rate 0.004 (24 events / 3000 steps) — too weak to counteract drift in demes of Ne ≈ 10; cold deme collapses in both runs (final census 18 and 1). The control clause fails as pre-registered; the divergence measurement itself works (both runs cross), the experiment's gene-flow treatment is too weak. Follow-on: a strong gene-flow control (narrower demes / faster species). |
| G-M3-5 | PASS | Living Forest 200 steps seed 42: **11 pairings, 8 hatchings, 106 care feedings** — in the M2 re-baselined bands 6–12 / 6–9 / 73–117 (identical to the M2 genetics-on reference 11/8/106). |
| G-M3-6 | PASS | Population-layer measurement cost **0.002 s vs a 6.93 s model run** (ratio 0.000 — the layer is essentially free; the 6.93 s is the v1.1 autopoiesis shadow sims, not M3); **100 FST/IBD queries in 42.6 ms** (< 100 ms). |
| G-M2-1 (re-run) | PASS | Part of the full suite (152 passed). |
| G-M2-5 (re-run) | PASS | Part of the full suite (152 passed). |
| G-M2-6 (re-run) | PASS | Part of the full suite (152 passed). |

### Frontend build

`npm run build` passes (7.92 s, only a chunk-size warning).

### Live uvicorn smoke test (port 8123, 2026-12-11)

- `GET /api/v1/population` → 200 (module info, linkage deferred,
  variant budget 5, safety statement).
- `GET /api/v1/canonical-evolution` → 200 (coverage: 39 seeded
  species / 11 chains / PokéAPI index 1351).
- `GET /canonical-evolution/chains/eevee` → 200 (chain 67, 8 branches).
- `GET /canonical-evolution/stages/pichu` → 200 (baby, is_baby true,
  evolves to pikachu).
- `POST /eligibility` pikachu + thunder-stone → eligible → raichu.
- `POST /evolve` pikachu + thunder-stone → 200, event recorded
  (identity_preserved, canonical_fictional_data).
- `POST /evolve` caterpie level 6 → **422** (level 6 < min_level 7).
- `POST /population/simulations/living-forest` (caterpie 8, 50 steps,
  seed 42) → 200, run_id `pop_cd874ac5`.
- `GET /population/frequencies`, `/drift`, `/g-m3-0` → 200.
- Multi-generation Living Forest run with allele-frequency movement
  and a speciation candidate: the 6000-step split pilot (see
  docs/EVOLUTION_M3.md, "The split experiment") and the G-M3-4
  gate test runs.

## Adopted defaults (user did not rule)

- Speciation thresholds as pre-registered (FST > 0.15 at ≥ 4/8 loci
  for 3 generations; ≥ 50% of cross-deme pairs incompatible).
- Linkage **deferred** to M3.x (independent assortment stays;
  no `linkage.py`).
- WorldForge-native spatial layer **deferred** to a gated follow-on
  (no worldforge simulation endpoint; 2D demes first).

## Honest limits

- Shadow sims still 2D, not WorldForge-native; in-memory registries
  reset on restart; Docker Compose unvalidated; no live LLM.
- Multi-generation runs are long: a 6000-step split run takes ~10 min
  on this VM (dominated by the v1.1 autopoiesis shadow sims, not the
  population layer). The API rejects steps > 3000.
- The cold deme of the split experiment goes extinct at generation
  ~15 (5 °C is marginal for caterpie); divergence is measured over a
  finite window.
- The open-migration control at this spatial scale is weak (24
  migration events / 3000 steps, rate 0.004): it tests an open
  boundary, not high gene flow — and it crossed the diverging
  threshold too, so **G-M3-4 FAILS on the control clause as
  pre-registered** (see the gate table). A strong gene-flow control
  (narrower demes / faster species) is a follow-on.
- The G-M3-6 whole-run on/off comparison is confounded by the v1.1
  autopoiesis verdict cache (first run in a process pays ~6 s of
  uncached shadow sims, the second reuses them); the gate is
  measured on the layer's own cost instead (see the test docstring).
- Canonical seed file covers 11 chains / 39 species; the remaining
  1312 species sync incrementally on demand.
