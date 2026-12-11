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
| AI | `GET /api/v1/ai/status`, `POST /api/v1/ai/interpret`, `POST /api/v1/ai/explain/{id}` |

Full reference: [docs/API.md](docs/API.md).

## Key formulas

- **AnalogueScore** = 0.25·Functional + 0.20·Physiological + 0.15·Morphological + 0.15·Behavioral + 0.15·Ecological + 0.10·EvidenceQuality
- **Energy(t+1)** = Energy + Intake − Basal − Activity − Specialized
- **BehaviorUtility** = Need × Relevance × Opportunity × Preference × Context − Cost − Risk (with hysteresis; instincts override on threat)
- **Autopoiesis fitness** = 0.40·survival + 0.30·energy_balance + 0.20·foraging_efficiency + 0.10·reproductive_drive — measured in a seeded shadow sim; a mutation is adopted only if it beats the control by > 0.01

## Benchmarks (151)

All of the original 151 Pokémon — each with canonical record, physiology, behavior tree, habitat, and validation report in `backend/data/seed_benchmarks.json`, plus official-artwork URLs. The original 10 (Pikachu · Bulbasaur · Charmander · Squirtle · Pidgeotto · Caterpie · Gyarados · Machop · Oddish · Abra) carry curated biological analogues; the other 141 are engine-generated through the same pipeline and validate, but have no analogues mapped yet — adding sourced analogues is the open follow-up.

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

Backend tests: **33 passed** — see [backend/tests/TEST_RESULTS.md](backend/tests/TEST_RESULTS.md).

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
  feedings −26% outside). **M3 design is blocked until G-M2-2 passes.**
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

## Deployment

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md). GitHub Pages alone is **not** sufficient for the full platform (it needs the backend); the frontend can be served statically, but persistence, ingestion, and simulation require the backend.

## Licensing & IP

- POKÉBIO software: **MIT** (see [LICENSE](LICENSE)).
- Canonical data: PokéAPI (software BSD-3-Clause; Pokémon IP/artwork rights remain with their owners). Sprites are referenced by URL only — **no Pokémon artwork is redistributed** in this repo. The 3D world renders organisms as official-artwork billboards loaded at runtime from the PokeAPI sprites host (`frontend/src/visualization/pokemonArtwork.ts`); habitat props use the official artwork of the Pokémon that looks like them (Exeggutor for trees, Geodude for rocks, Phantump for logs, Bellossom for flowers, Diglett for burrows). If the artwork host is unreachable, each object falls back to its old procedural shape.
- Biological data sources and their licenses: [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md).
