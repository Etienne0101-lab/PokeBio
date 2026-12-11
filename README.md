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
        └─ AI assistant      (structured local reasoning; Ollama/OpenAI-compatible opt-in)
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
| AI | `GET /api/v1/ai/status`, `POST /api/v1/ai/interpret`, `POST /api/v1/ai/explain/{id}` |

Full reference: [docs/API.md](docs/API.md).

## Key formulas

- **AnalogueScore** = 0.25·Functional + 0.20·Physiological + 0.15·Morphological + 0.15·Behavioral + 0.15·Ecological + 0.10·EvidenceQuality
- **Energy(t+1)** = Energy + Intake − Basal − Activity − Specialized
- **BehaviorUtility** = Need × Relevance × Opportunity × Preference × Context − Cost − Risk (with hysteresis; instincts override on threat)

## Benchmarks (10)

Pikachu · Bulbasaur · Charmander · Squirtle · Pidgeotto · Caterpie · Gyarados · Machop · Oddish · Abra — each with canonical record, analogues, physiology, behavior tree, habitat, and validation report in `backend/data/seed_benchmarks.json`.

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

## Deployment

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md). GitHub Pages alone is **not** sufficient for the full platform (it needs the backend); the frontend can be served statically, but persistence, ingestion, and simulation require the backend.

## Licensing & IP

- POKÉBIO software: **MIT** (see [LICENSE](LICENSE)).
- Canonical data: PokéAPI (software BSD-3-Clause; Pokémon IP/artwork rights remain with their owners). Sprites are referenced by URL only — **no Pokémon artwork is redistributed** in this repo.
- Biological data sources and their licenses: [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md).
