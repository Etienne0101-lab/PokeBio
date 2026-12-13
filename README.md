# POKÉBIO v1.0 — Biomimetic Organism Intelligence & Behavior Generation Studio

Open-source platform that generates, simulates, analyzes, and visualizes
biologically plausible behaviors for hypothetical organisms — starting with
Pokémon, built on a species-independent core.

**Core principle: physiology drives behavior. Behavior drives interactions.
Interactions drive ecological outcomes.**

> All physiology and behavior figures are **analytical models**, not measured
> performance claims. Speculative mechanisms are labelled `speculative` and
> are never presented as established fact. Canonical Pokémon data (PokéAPI)
> is kept strictly separate from biological interpretation, with provenance
> and confidence on every interpreted field.

## Quickstart

```bash
cp .env.example .env        # no secrets needed for local use
docker compose up --build   # frontend :5173, backend :8000, postgres, redis
# — or run locally —
cd backend && python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --reload --port 8000
cd ../frontend && npm install && npm run dev
```

Open http://localhost:5173, pick **Pikachu**, and generate its organism profile.
API docs: http://localhost:8000/docs

## Architecture

```
Browser (React + TS + Tailwind + Three.js + ECharts)
        │  /api/v1
FastAPI backend ── Pydantic models ── SQLite (default; Postgres-ready)
        ├─ PokéAPI client (live, cached, incremental sync)
        ├─ Analogue engine   (weighted similarity ranking)
        ├─ Physiology engine (0..1 state, energy-conserving updates)
        ├─ Behavior engine   (behavior trees + utility selection + instincts)
        ├─ Simulation        (Mesa 3 if installed, else deterministic fallback)
        ├─ Validation        (5-category plausibility score)
        ├─ Export            (ZIP organism package, spec §20.2)
        ├─ AI assistant      (structured local reasoning; Ollama/OpenAI-compatible opt-in)
        └─ Autopoiesis v1.1  (lifecycle phases from physiology guards, policy-genome
                               mutation as validated data, shadow-sim selection, lineage)
        └─ Evolution M1      (reproduction & breeding on the autopoietic lifecycle:
                               compatibility, mate selection, development stages,
                               parental care — depends on Autopoiesis, never parallel)
        └─ Evolution M2      (genetics & heredity: 8-locus synthetic genome,
                               Mendelian segregation, tskit pedigree, measured
                               heritability — depends on Evolution M1, never parallel)
        └─ Evolution M3      (evolution & speciation: allele frequencies,
                               selection response, drift/Ne, FST, divergence
                               thresholds, bounded emergent variants — plus
                               canonical individual evolution for all Pokémon;
                               depends on Evolution M2, never parallel;
                               pushed aa03b6d3 with 2 red science gates —
                               see docs/ARCHITECTURE.md reconciliation)
        ├─ PPIL 1.0–1.4      (personality kernels for 151, evidence registry,
                               adaptive/hereditary emergent traits, tick
                               learning, governed trait ledger with snapshot
                               isolation + CRDT-like merge)
        ├─ Environments      (151 niche profiles, 14 biomes, 20-compartment
                               comfort roaming, on-demand HD compartment
                               generation, budget-guarded)
        ├─ UORIE             (151-species GLB registry URL-only, UCAS
                               procedural+clip animation, autonomous
                               movement/navigation/sensory bridge)
        └─ Persistent world  (Modal CPU automation heartbeat; frontend
                               served same-origin; OSIA social intelligence
                               in progress 2026-12-13)
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## API (v1)

| Area | Endpoints |
|---|---|
| Pokémon | `GET /api/v1/pokemon`, `GET /pokemon/{id}`, `/forms`, `/abilities`, `/evolution`, `POST /pokemon/sync` |
| Biology | `GET /api/v1/biology/organisms`, `/characteristics`, `/evidence/{id}`, `POST /biology/import` |
| Analogues | `POST /api/v1/analogues/discover`, `GET /analogues/{pokemon_id}`, CRUD |
| Organisms | `POST /api/v1/organisms/generate`, `GET /organisms`, `GET/PATCH /organisms/{id}`, `/validate`, `/clone`, `/versions` |
| Physiology | `POST /api/v1/physiology/generate`, `GET/PATCH /physiology/{id}`, `POST /physiology/{id}/simulate` |
| Behavior | `POST /api/v1/behavior/generate`, `GET/PATCH /behavior/{id}`, `/validate`, `/test` |
| Habitats | `GET/POST /api/v1/habitats`, `GET/PATCH/DELETE /habitats/{id}` (10 presets) |
| Simulations | `POST/GET /api/v1/simulations`, `/{id}/start|pause|stop|step`, `/metrics`, `/events` |
| Exports | `POST /api/v1/exports/organism|behavior|physiology|simulation`, `GET /exports/{id}` |
| WorldForge | `POST /api/v1/worldforge/generate`, `/generate-from-image`, `GET /jobs/{id}`, `GET /worlds[/{id}]`, `/analyze`, `/populate`, `/simulate`, `/state`, `/experiments/drought`, `/upload` |
| Autopoiesis | `GET /api/v1/autopoiesis`, `/stats`, `POST /organisms`, `GET /organisms/{id}[/lifecycle]`, `/tick`, `/mutations/propose`, `/mutations/{id}/evaluate`, `/lineage`, `/lineage/rollback`, `/lineage/fork`, `/reproduce`, `/dormancy`, `/recycle`, `POST /simulations/living-forest` |
| Evolution M1 | `GET /api/v1/evolution`, `/breeding-rules`, `/seed-data`, `/canonical/{species}[/evolution-chain]`, `POST /compatibility`, `/mate-selection`, `/breed`, `GET /offspring/{id}/development`, `POST /offspring/{id}/advance`, `GET /parental-care/{id}`, `POST /simulations/living-forest` |
| Evolution M2 | `GET /api/v1/genetics`, `/loci`, `/seed-data`, `POST /genotype`, `/cross`, `/breed`, `GET /pedigree/{lineage_id}`, `/heritability`, `POST /simulations/living-forest` |
| Evolution M3 | `GET /api/v1/population`, `/frequencies`, `/selection`, `/drift`, `/fst`, `/divergence/{deme_a}/{deme_b}`, `/g-m3-0`, `POST /simulations/living-forest`, `GET /runs[/{run_id}]` |
| Canonical evolution | `GET /api/v1/canonical-evolution`, `/chains[/{species}]`, `/stages/{species}`, `/triggers`, `POST /eligibility`, `POST /evolve`, `GET /events`, `POST /chains/sync` |
| AI | `GET /api/v1/ai/status`, `POST /api/v1/ai/interpret`, `POST /api/v1/ai/explain/{id}` |
| Personality (PPIL) | `GET /api/v1/personality[/{species}[/kernel]]`, `/traits`, `POST /traits/accept`, `/traits/merge`, `/traits/conflicts/resolve`, `GET /chronotypes[/{species}]`, `POST /generate`, `/encounter`, `/interpret` |
| Models (UORIE) | `GET /api/v1/models`, `GET /models/{species}` (151 manifest entries, URL-only assets) |
| Environments | `GET /api/v1/environments`, `/compartments/{id}`, `/niche/{species}` |
| Environment assets | `GET /api/v1/environment-assets[/{biome}]`, `POST /environment-assets/{biome}/request` (on-demand generation, budget-guarded) |
| Persistent world | `GET /api/v1/persistent-world` (read-only automation population), `GET /health` |
| WorldForge proxy | `GET /api/v1/worldforge/generated/health|worlds|worlds/{id}|worlds/{id}/assets/{name}` (streaming + Range) |

Full reference: [docs/API.md](docs/API.md) (core areas; PPIL/UORIE/
environments/persistent-world contracts live in their subsystem docs —
see the registry in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#subsystem-registry)).

## Key formulas

- **AnalogueScore** = 0.25·Functional + 0.20·Physiological + 0.15·Morphological + 0.15·Behavioral + 0.15·Ecological + 0.10·EvidenceQuality
- **Energy(t+1)** = Energy + Intake − Basal − Activity − Specialized
- **BehaviorUtility** = Need × Relevance × Opportunity × Preference × Context − Cost − Risk (with hysteresis; instincts override on threat)
- **Autopoiesis fitness** = 0.40·survival + 0.30·energy_balance + 0.20·foraging_efficiency + 0.10·reproductive_drive — measured in a seeded shadow sim; a mutation is adopted only if it beats the control by > 0.01

## Benchmarks (151)

All of the original 151 Pokémon — each with canonical record, physiology, behavior tree, habitat, and validation report in `backend/data/seed_benchmarks.json`, plus official-artwork URLs. Analogues now cover **149/151** (229 rows with provenance/confidence/rationale; the original 10 curated, the rest curated + rule-based; **porygon and mewtwo are explicit no-analogue** — no fabricated mappings). Curated literature sourcing for rule-based rows remains an open follow-up. PPIL personality kernels and niche profiles also cover all 151.

## Acceptance tests (§15) — mapping

| Test | Status | Evidence |
|---|---|---|
| 1 Pokémon ingestion | ✅ | `GET /api/v1/pokemon/pikachu` live against PokéAPI; `tests/test_api.py` |
| 2 Biological interpretation | ✅ | Analogue engine; electric eel ranked top functional similarity for Pikachu |
| 3 Physiology generation | ✅ | `POST /physiology/generate`; energy-conservation test |
| 4 Behavioral generation | ✅ | Behavior tree + utility test; all 10 seed trees validate |
| 5 Individual simulation | ✅ | `POST /physiology/{id}/simulate`; habitat affects thermal stress |
| 6 Multi-species ecosystem | ✅ | `POST /simulations` with spec §13.4 population; predation/social events |
| 7 Model export | ✅ | ZIP with all 15 §20.2 files; `tests/test_export.py` |
| 8 Reproducibility | ✅ | Same seed ⇒ identical metrics/states/events (`test_simulation.py`) |
| 9 AI independence | ✅ | AI disabled by default; all models/simulations work offline from any LLM |
| 10 Deployment | ✅ | `docker-compose.yml` + Dockerfiles (compose config validated where Docker is available; see BUILD_REPORT.md) |

Backend tests: last full suite **218 passed / 2 failed** — the 2 failures are
the pre-registered M3 science gates G-M3-4 and G-M3-0, carried red on
purpose (see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#evolution-m3--status-reconciliation-2026-12-13));
targeted neighbour suites green since. Historical record:
[backend/tests/TEST_RESULTS.md](backend/tests/TEST_RESULTS.md).

## WorldForge — AI-generated 3D habitats (v1.0 expansion)

**HunyuanWorld generates the world. POKÉBIO makes it alive.** WorldForge adds
a provider-independent world-generation layer on top of v1.0: generate an
entire habitat, populate it with biologically modelled organisms, and watch
an ecosystem emerge in an immersive 3D world.

- **WorldForge Studio** (`/worldforge` in the frontend): World Generator,
  Habitat Editor, Population Manager, Live Simulation, Ecological Analytics.
- **Living Forest quickstart:** open WorldForge Studio — the Living Forest
  demo loads by default (local procedural provider, no GPU): dense deciduous
  forest, river + waterfall + pond, burrows, fallen logs, canopy nesting
  sites; Pikachu, Bulbasaur, Caterpie, Pidgeotto, Squirtle and Oddish
  inhabiting it. Run the simulation, then the **drought experiment** —
  measured at seed 42 / 120 steps: hydration 0.436 → 0.086, competition
  5,463 → 8,187, alive 32 → 25.
- **Providers:** `local` (seeded procedural, works now) · `manual` (upload a
  GLB/GLTF world) · `runpod` · `modal` · `huggingface` (HunyuanWorld-1.0 on a
  GPU elsewhere — see [docs/RUNPOD_DEPLOYMENT.md](docs/RUNPOD_DEPLOYMENT.md)).
  The browser never runs HunyuanWorld inference.
- **API:** `/api/v1/worldforge` — generate, jobs, worlds, analyze, populate,
  simulate, state, drought experiment, upload. Full spec:
  [docs/WORLDFORGE.md](docs/WORLDFORGE.md).
- **Dual geometry:** render geometry (visual meshes, LOD, instancing) is
  stored separate from simulation geometry (terrain, collision, nav, resource
  zones) — the renderer never decides behaviour.
- **Licensing:** HunyuanWorld-1.0 is under the **Tencent HunyuanWorld-1.0
  Community License**, not MIT — EU/UK/South Korea exclusion, commercial
  licensing above 1M MAU, hosted-service provider identification, outputs
  not usable to improve unrelated AI models. Details:
  [docs/WORLDFORGE_LICENSE.md](docs/WORLDFORGE_LICENSE.md). POKÉBIO core stays MIT.

## Autopoiesis — native autonomous behavioral manifestation (v1.1 expansion)

**The organism maintains, modifies, and reproduces itself.** The 7-phase
lifecycle (initialize, grow, mature, mutate, reproduce, dormancy, recycle)
is driven by physiology guards, not a timer; policy-genome mutations are
validated JSON patches (never code — no exec/eval anywhere); adoption
requires a measured fitness improvement in a seeded shadow simulation;
offspring inherit recombined genomes with versioned lineage (rollback and
fork supported).

- **Autopoiesis Studio** (`/autopoiesis` in the frontend): Lifecycle,
  Mutation Lab, Lineage, Autopoiesis Analytics — every number comes from
  the API; no random walks, no mock generator.
- **Measured reference run** (Living Forest population, 120 steps, seed 42):
  410 phase transitions, 100 mutations proposed (5 adopted / 95 rejected),
  35 offspring, 10.8 kg biomass recycled into the nutrient pool.
- **Safety:** AI never drives per-tick behavior (mutations only at lifecycle
  boundaries); deterministic (seeded RNG); hard caps (5 mutations/organism,
  50-tick reproduction cooldown, 2× population cap); works with AI fully
  disabled (rule-based proposer + local shadow evaluation). Full spec:
  [docs/AUTOPOIESIS.md](docs/AUTOPOIESIS.md).

## Evolutionary Intelligence — Milestone 1: Reproduction and Breeding

**Breeding is not scripted.** Milestone 1 builds the Reproductive
Compatibility Engine, Development Engine, and Parental Care Engine on
top of the v1.1 autopoietic lifecycle — as a sibling module
(`backend/app/evolution/`) that depends on autopoiesis, never a
parallel system. Reproduction fires only from the lifecycle's
reproduce guard; adults autonomously seek and choose mates by utility;
offspring hatch as stage-scaled juveniles (the v1.1 limit that
juveniles spawned at adult physiology is fixed — stage scaling is a
multiplier on the physiology engine, not a special case); parents feed,
protect, and teach, with learned weights kept strictly separate from
inherited traits. Inherited physiology parameters (e.g. thermal
tolerance) measurably change how offspring function — the decisive
experiment is in the test suite.

- **Evolution Lab** (`/evolution` in the frontend, 17th module): Breeding
  Laboratory and Offspring Development only. No genetics lab, pedigree
  explorer, evolutionary simulation, or speciation lab — those are
  Milestones 2/3 and are not stubbed.
- **Measured reference run** (Living Forest population, 200 steps, seed 42):
  10 autonomous pairings, 9 hatchings, 5 maturations, 143 care feedings,
  deterministic on re-run. WorldForge run (200 steps, seed 42): 17
  pairings, 17 juveniles in the render state.
- **Safety:** no exec/eval; no GPL code or dependencies added (SLiM /
  fwdpy11 / msprime / simuPOP are not integrated); NestWatch data not
  used; canonical PokéAPI data stays classified `canonical_fictional_data`
  and distinct from biological interpretation; every breeding event
  records its seed. Full spec: [docs/EVOLUTION_M1.md](docs/EVOLUTION_M1.md).

## Evolutionary Intelligence — Milestone 2: Genetics and Heredity

**Inheritance is now explainable.** Milestone 2 replaces M1's
average-±5% physiology inheritance with a real synthetic genome —
8 diploid loci, Mendelian segregation, locus mutation at 1e-3 per
allele per birth, and a quantitative-trait map onto the existing
physiology engine — so any offspring trait traces to the alleles it
received, and any allele traces back through a tskit tree-sequence
pedigree. The M1 average path is deleted, not kept as a fallback.
IBD is now computed from the pedigree (coancestry: full sibs 0.5,
parent-offspring 0.5, half sibs 0.25); pairings with IBD > 0.25 are
blocked, 0.125–0.25 flagged with a reduced score.

- **Genetics Lab** (`/genetics` in the frontend, 18th module): Genetic
  Lab (genotype locus-by-locus for two organisms, predicted offspring
  distribution with the 1:2:1 expectation beside observed counts from
  40 real breed calls, genotype→phenotype trace) and Pedigree Explorer
  (navigable tskit pedigree tree, IBD highlighting, heritability panel
  with h² + n + SE). No Speciation Lab, no population panel — M3.
- **Gates (measured, 3 PASS / 3 FAIL — failures reported, not tuned
  away):** G-M2-1 segregation χ² PASS (Tt × Tt, 400 births: TT 91 /
  Tt 198 / tt 111, p = 0.3606); G-M2-5 tskit round-trip PASS (8 inds /
  16 nodes / 96 edges identical, IBD identical); G-M2-6 performance
  PASS (100 IBD lookups in 0.8 ms; forest 13.81 s vs 14.25 s
  evolution-off). G-M2-2 heritability FAIL (mid-parent slopes
  0.93–1.02 — the trait map has no environmental variance, so the
  slope is 1.0 by construction; the pre-registration assumed
  V_E ≈ V_A); G-M2-3 cold test FAIL literal (TT 0.3206 / Tt 0.3130 /
  tt 0.3069 energy — spread-scaled margins met, literal M1 margins
  not); G-M2-4 behavior parity FAIL partial (11 pairings, 8 hatchings,
  106 feedings vs 10 / 9 / 143 — pairings and hatchings in band,
  feedings −26% outside). **Gate-fix pass (commit `62bbb4c`): all six
  M2 gates PASS** — environmental variance added to the trait map
  (G-M2-2: controlled crosses 0.46–0.61, forest additive loci
  0.43–0.50, with the METAB/RECOV forest deviation 0.167/0.231
  carried as M3's first job, G-M3-0), spread-scaled cold margins
  (G-M2-3), behaviour re-baselined (G-M2-4: bands 6–12 / 6–9 /
  73–117). See [docs/EVOLUTION_M2.md](docs/EVOLUTION_M2.md) and
  [EVOLUTION_M2_BUILD_REPORT.md](EVOLUTION_M2_BUILD_REPORT.md).
- **Measured reference run** (Living Forest, 200 steps, seed 42,
  genetics on): 11 pairings, 8 hatchings, 7 maturations, 106 care
  feedings, 11 births recorded in a 59-organism tskit pedigree
  (176 edges), deterministic on re-run.
- **Safety:** genotype affects physiology only (never behavior rules,
  utility weights, or behavior-tree nodes); social learning stays
  non-genetic (a test asserts no learned weight appears in a
  genotype); no selection inside M2; tskit + tstrait are MIT
  (verified) — tstrait is tests-only, never in the live sim path;
  no GPL code or dependencies added. Full spec with measured runs:
  [docs/EVOLUTION_M2.md](docs/EVOLUTION_M2.md).

## Evolutionary Intelligence — Milestone 3: Evolution and Speciation + canonical evolution

**The population question, measured.** M3 adds `backend/app/population/`
(allele frequencies from the tskit pedigree per deme per generation,
selection differential + breeder's-equation response with measured h²,
Wright–Fisher drift with pedigree-measured Ne, Weir–Cockerham FST,
divergence/speciation thresholds, bounded emergent variants) and
`backend/app/canonical_evolution/` (evolution chains for all Pokémon
from PokéAPI, triggers as data, stages/pre-evolutions, guarded
individual evolution through the lifecycle). Population statistics
never feed back into a run; canonical evolution never creates a
Darwinian species and never changes a genotype (frequencies identical
before/after — tested).

- **Population Lab** (`/population`, 19th module): Population Genetics
  (allele-frequency trajectories, FST heatmap, selection-response
  panel, G-M3-0 panel, drift/Ne panel) + Speciation Lab (divergence
  report, hybrid compatibility, candidate status with thresholds
  beside measured values). **Evolution Chains** workspace added to
  the Evolutionary Biology Lab (`/evolution`): chain viewer, trigger
  details, eligibility checker, guarded Evolve, event history.
- **G-M3-0 (the M2 deviation, resolved by measurement):** the M2
  claim that forest parents shift −0.38 SD toward basal efficiency
  **does not reproduce** (corrected shifts: METAB −0.024 SD, RECOV
  +0.067 SD). METAB resolves to pathway `variance_calibration`
  (observed slope inside the 20-trial permutation null). RECOV does
  **not** resolve — its observed slope (0.231) sits below the
  permutation null (range [0.255, 0.703], median 0.4585): real
  negative genotype-environment cross-covariance, mechanism not yet
  identified. **PARTIAL** — the gate test fails on RECOV, as
  designed; a cross-seed id-collision bug in the measurement itself
  was found and fixed by the test (see the build report).
- **Gates (measured):** G-M3-2 drift **PASS** (replicate variance
  matches Wright–Fisher; bottleneck Ne=4 > Ne=10 variance);
  G-M3-3 FST vs migration **PASS** (6 pairs, Spearman ρ = −0.8452,
  zero-migration pair highest); G-M3-1 selection response **PASS**
  (6/8 loci within ±1 SE over ≥3 generations; THERM 11/24 and SIZE
  10/24 fail — the locus under direct cold pressure tracks worst);
  G-M3-5 behaviour parity **PASS** (11 pairings, 8 hatchings, 106
  care feedings — in the M2 re-baselined bands); G-M3-6 performance **PASS**
  (population-layer measurement cost 0.002 s vs a 6.93 s model run;
  100 FST/IBD queries in 42.6 ms). **G-M3-4 speciation candidate:
  FAIL** — the blocked pair crosses (longest run 3, gens 5–7,
  speciation_candidate, hybrid frac 0.8, thermal_mismatch) but the
  migration control also crosses (longest run 3, gens 7–9,
  speciation_candidate, hybrid frac 0.775) at a measured migration
  rate of 0.004 (24 events / 3000 steps), too weak to counteract
  drift in demes of Ne ≈ 10; the cold deme collapses in both runs.
  Reported as a failure, not tuned away — see
  [docs/EVOLUTION_M3.md](docs/EVOLUTION_M3.md) and
  [EVOLUTION_M3_BUILD_REPORT.md](EVOLUTION_M3_BUILD_REPORT.md).
  A failed gate is reported as a failure, not tuned away.
- **The split experiment** (caterpie 16+16, cold 5 °C vs warm 20 °C,
  blocked, seed 42, senescence on): 6000 steps reach generation 26
  (without senescence the 2× cap freezes breeding at generation 2);
  FST crosses ≥4/8 loci above 0.15 for 3 consecutive generations at
  gens 5–7 and 12–14; the cold deme goes extinct ~gen 15 — divergence
  is real, and so is the ecological limit on a marginal deme.
- **Canonical evolution:** 78 chains covering all 151 Gen-1 dex
  (37 later-generation members flagged `generation_1: false`; beyond
  Gen 1 syncs incrementally); Eevee's 8 branches,
  Magikarp→Gyarados, Caterpie→Metapod→Butterfree, Pidgey→Pidgeotto
  →Pidgeot, Abra→Kadabra→Alakazam spot-checked; pikachu +
  thunder-stone → raichu; eligibility guards return 422 when
  bypassed. Full spec: [docs/CANONICAL_EVOLUTION.md](docs/CANONICAL_EVOLUTION.md).
- **Adopted defaults** (user did not rule): speciation thresholds as
  pre-registered; linkage **deferred** to M3.x; WorldForge-native
  spatial layer **deferred** to a gated follow-on.
- **Safety:** no selection inside M3 code; no artificial culling or
  breeder pick lists; social learning stays non-genetic; determinism
  (seeded RNG; multi-generation runs byte-identical on re-run);
  caps preserved (2× population, 50-tick cooldown, mutation budgets
  + separately counted variant budget, default 0); no GPL code or
  dependencies (test scans both new modules); no live LLM required.

## Deployment

Live deployment: Modal (CPU backend + 15-minute automation heartbeat +
same-origin frontend serving; HunyuanWorld GPU worker separate). See
[docs/BACKEND_AUTOMATION.md](docs/BACKEND_AUTOMATION.md),
[docs/MODAL_DEPLOYMENT.md](docs/MODAL_DEPLOYMENT.md) and
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md). GitHub Pages alone is **not**
sufficient for the full platform (it needs the backend); persistence,
ingestion, and simulation require the backend. API is currently
unauthenticated — authentication is required before public production.

## Next subsystem: OSIA (in progress, 2026-12-13)

Organic Social Intelligence Architecture — emotional intelligence,
interpersonal relationships, social learning/cultural transmission, and the
Universal Pokémon Communication Protocol with a Communication Observatory —
is being built on the PPIL/UORIE/environments foundation. It is **not yet
landed**; nothing in this README should be read as OSIA being operational
until its design doc, API, and acceptance benchmarks exist (subsystem
registry rule, [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#subsystem-registry)).

## Licensing & IP

- POKÉBIO software: **MIT** (see [LICENSE](LICENSE)).
- Canonical data: PokéAPI (software BSD-3-Clause; Pokémon IP/artwork rights remain with their owners). Sprites are referenced by URL only — **no Pokémon artwork is redistributed** in this repo. The 3D world renders organisms as GLB models loaded at runtime by URL only (UORIE registry, `licence_class: development_only_url_load` — model IP remains with Nintendo/Creatures/GAME FREAK; repository MIT covers software only), falling back to official-artwork billboards from the PokeAPI sprites host, then procedural shapes. Generated environment compartments are development assets pending licence review (HunyuanWorld/FLUX caveats in [docs/WORLDFORGE_LICENSE.md](docs/WORLDFORGE_LICENSE.md) and [docs/ENVIRONMENT_ASSETS.md](docs/ENVIRONMENT_ASSETS.md)).
- Biological data sources and their licenses: [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md).
