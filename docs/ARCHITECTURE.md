# POKÉBIO v1.0 — Architecture

## Principles (non-negotiable, spec §18)

1. **Physiology-first**: behavior emerges from physiological state, not scripts.
2. **Independent simulation engine**: organisms behave with the AI provider offline.
3. **Scientific traceability**: every interpretation carries source + confidence.
4. **Species-independent core**: no Pokémon-specific logic in the simulation engine.
5. **Modular physiology**: specialized organs are composable modules.
6. **Reproducible simulation**: seed + config + model version ⇒ identical results.

## Module map

```
frontend/                  Vite + React 18 + TypeScript + Tailwind
  src/lib/api.ts           Backend client + direct PokéAPI fallback
  src/pages/*              14 studio pages (Dashboard … Settings)
  src/components/          Layout, HabitatScene (R3F/Three.js), PhysiologyChart (ECharts)
backend/
  app/main.py              FastAPI app, /api/v1 routers, CORS
  app/models.py            Pydantic models; canonical vs interpretation split
  app/services/
    pokeapi_client.py      Live PokéAPI, SQLite cache (24 h TTL), incremental sync,
                           seed-file fallback when offline
    analogue_engine.py     AnalogueScore (weighted, configurable) + seeded library
    physiology_engine.py   0..1 state updates, energy conservation, thermal stress
    behavior_engine.py     Behavior trees, utility selection, hysteresis, instincts
    validation.py          5-category plausibility score + contradiction checks
    organism_store.py      Seed benchmarks + user profiles (JSON persistence)
    export_service.py      §20.2 ZIP organism package
    ai_assistant.py        Structured local reasoning + provider interface
  app/simulation/
    ecosystem.py           Agent-based model; Mesa 3 if installed, else a
                           deterministic pure-Python scheduler (same semantics)
  app/routers/             pokemon, biology, analogues, organisms, physiology,
                           behavior, habitats, simulations, exports, ai
  data/seed_benchmarks.json  10 benchmarks, fully populated
  db/init.sql              Postgres schema (migration target)
```

## Data model

PostgreSQL is the authoritative store in production; **SQLite is the v1.0
default** so the platform runs with zero external services. Biological
relationships use relational tables with graph-compatible structure
(`analogue_mappings`, `biological_organisms`); a dedicated **Neo4j service
is deferred** until graph traversal complexity justifies it (spec §4).

## Key algorithms

- **AnalogueScore** = 0.25·Functional + 0.20·Physiological + 0.15·Morphological
  + 0.15·Behavioral + 0.15·Ecological + 0.10·EvidenceQuality (weights configurable).
- **Physiology tick**: Energy(t+1) = Energy + Intake − Basal − Activity − Specialized;
  Hydration and Fatigue follow the spec §8.3 equations; all values clamped 0..1.
- **Behavior selection**: instinct override (threat ⇒ escape) → utility max
  with a +0.08 hysteresis bonus for the current behavior.
- **Simulation tick** (§13.3): environment → resources → senses → physiology →
  instincts → utility decision → movement → competition/predation → social →
  memory → population changes → metrics. Fixed agent order + seeded RNG.

## AI layer

The assistant generates **structured, schema-validated hypotheses** and never
drives simulation ticks. Default provider is `local` (seeded knowledge +
rule-based reasoning). Ollama / llama.cpp / OpenAI-compatible / OpenRouter
endpoints are supported via `AI_PROVIDER`/`AI_MODEL`/`ENABLE_AI`; live LLM
calls are opt-in only.

## What is real vs stubbed (v1.0)

- Real: PokéAPI ingestion + cache, analogue ranking, physiology, behavior
  trees/utility, deterministic multi-species simulation, validation, ZIP export,
  10 benchmarks, 14 frontend pages calling the API, production frontend build.
- Stubbed / foundational: social learning (relationship strengths tracked;
  full imitation pipeline is future work), evolutionary simulation (extension
  point only), Neo4j (deferred), live LLM (opt-in interface), background
  worker job queue (minimal loop; API runs jobs synchronously in v1.0),
  Postgres (schema provided; SQLite default).
