# POKÉBIO v1.0 — Build Report

**Date:** 2026-12-10 · **Location:** `~/workspace/pokebio/` · **Status:** complete,
ready to push (push blocked — see PUSH_INSTRUCTIONS.md).

## What was built

| Area | Contents |
|---|---|
| Backend | FastAPI app (`backend/app/main.py`), 10 routers covering every §8 API group (pokemon, biology, analogues, organisms, physiology, behavior, habitats, simulations, exports, ai), Pydantic models with canonical/interpretation separation |
| Services | `pokeapi_client.py` (live PokéAPI, SQLite cache, incremental sync, seed fallback), `analogue_engine.py` (spec §7.3 weighted score + 15 seeded real analogues), `physiology_engine.py` (0..1 state, energy-conserving updates, thermoregulation), `behavior_engine.py` (behavior trees, utility + hysteresis, instinct override), `validation.py` (5-category plausibility score + contradiction checks), `export_service.py` (§20.2 ZIP package), `ai_assistant.py` (structured local reasoning + Ollama/OpenAI-compatible provider interface), `organism_store.py` (seed + user profiles) |
| Simulation | `backend/app/simulation/ecosystem.py` — agent-based model; Mesa 3 if installed, otherwise a deterministic pure-Python scheduler with identical semantics. Seeded RNG; same seed + config ⇒ identical metrics/states/events |
| Seeds | `backend/data/seed_benchmarks.json` — all 10 benchmarks fully populated (canonical types/height/weight/abilities/stats, analogues with classification + confidence, physiology params, specialized organs, behavior tree, personality, habitat, ecology, social model) |
| Frontend | Vite + React 18 + TypeScript + Tailwind, 14 pages, API client with direct PokéAPI fallback, Layout + HabitatScene (R3F) + PhysiologyChart (ECharts) components. **Production build passes** (see `frontend/BUILD_NOTES.md`) |
| Root/docs | README (quickstart, architecture, API table, acceptance-test mapping), `docker-compose.yml` (frontend/backend/worker/postgres/redis + optional ollama profile), Dockerfiles, `.env.example`, `.gitignore`, MIT LICENSE, CONTRIBUTING.md, `docs/ARCHITECTURE.md`, `docs/API.md`, `docs/DEPLOYMENT.md`, `docs/DATA_SOURCES.md`, `.github/workflows/ci.yml` |

## Verification (all run 2026-12-10)

- **pytest: 33 passed, 0 failed** (`backend/tests/`, see `backend/tests/TEST_RESULTS.md`).
- **Live PokéAPI verified:** `GET /api/v1/pokemon/pikachu` → 200, types `["electric"]`, height 0.4 m (via sandbox egress proxy; client passes proxy explicitly + system CA bundle).
- **Live server smoke test:** uvicorn on :8001 — health, organisms list, spec §13.4 simulation (10 Pikachu / 10 Bulbasaur / 5 Pidgeotto / 3 Gyarados), ZIP export job, AI status all returned 200.
- **Frontend:** `npm run build` passes (64 modules, ~186 kB JS).
- **py_compile:** all backend modules compile.
- **Docker:** `docker compose config` could **not** be validated — Docker is not installed in this environment. The compose file and Dockerfiles are written per spec but unvalidated here; validate with `docker compose config` on a Docker host before deploying.

## Bugs found and fixed during verification

1. Organism store pointed at `backend/app/data/` instead of `backend/data/` → seeds loaded empty. Fixed.
2. PokéAPI cache path had the same parent-count bug → fixed; cache now in `backend/data/` (gitignored).
3. httpx env-proxy parsing choked on bracketed IPv6 in `NO_PROXY`, and certifi lacked the egress-proxy CA → client now passes the proxy explicitly with `trust_env=False` and prefers the system CA bundle.
4. `escape_threat` utility dominated every decision even with no threat → instinct-gated to threat-present only.
5. `recover_energy` negative energy cost (rest recovers energy) was flagged invalid → validator allows small negative costs.
6. **Predation was inverted** (prey gained energy, predator took injury) → fixed; predators now gain, prey take injury.
7. Hunger rose slower than energy fell (organisms starved before foraging) and stress had no recovery path → hunger now mirrors total metabolic cost with a tuned satiation factor; thermoregulation spends energy to hold preferred temperature; stress has baseline recovery.
8. After fixes, spec §13.4 population: **30 steps → 27/28 alive; 100 steps → 26/28; 200 steps → 26/28**, avg energy ~0.99, avg stress 0.0, losses only from predation. Deterministic across runs.

## What is real vs stubbed

- **Real:** PokéAPI ingestion + cache + incremental sync; analogue ranking; physiology; behavior trees/utility; deterministic multi-species simulation; validation; ZIP export; 10 benchmarks; 14 frontend pages calling the API; production frontend build.
- **Stubbed / foundational:** social learning (relationship strengths tracked; full imitation pipeline is future work); evolutionary simulation (extension point only); Neo4j deferred to Postgres graph-compatible tables per spec §4; live LLM opt-in interface only (default is local structured reasoning, `live_llm: false`); background worker is a minimal loop (API runs jobs synchronously in v1.0); Postgres schema provided, SQLite is the default.
- **Tuning note:** in resource-rich habitats average energy sits near the 1.0 cap (~0.99) — food availability is generous; a scarcer-habitat calibration pass is a sensible follow-up, not a defect.

## GitHub push — blocked

- `gh auth status`: **not logged in**. No remote created, no URL invented.
- Local repo: `git init`, initial commit on `main`, ready to push.
- Exact commands: see [PUSH_INSTRUCTIONS.md](PUSH_INSTRUCTIONS.md) (`gh auth login`, then `gh repo create PokeBio --public --source=. --push`).
