# POKÉBIO — API Reference (reconciled 2026-12-21)

Base path: `/api/v1/` · OpenAPI docs at `/docs` · Health at `/health`.
Live: https://ecosparkinnovationsllc--pokebio-backend-api.us-east.modal.run
**Unauthenticated** — authentication is required before public production;
several POST endpoints are rate-limited and bounded, and AI proposal
endpoints never mutate authoritative state. Per-subsystem design docs carry
detailed contracts (registry in [ARCHITECTURE.md](ARCHITECTURE.md#subsystem-registry)).

## Pokémon — canonical data only (§19.1)

| Method | Path | Description |
|---|---|---|
| GET | `/pokemon?limit=151&offset=0` | List species (PokéAPI, cached) |
| GET | `/pokemon/{id}` | Normalised canonical record + provenance |
| GET | `/pokemon/{id}/forms` | Forms |
| GET | `/pokemon/{id}/abilities` | Abilities + hidden abilities |
| GET | `/pokemon/{id}/evolution` | Evolution chain (from profile ecology) |
| POST | `/pokemon/sync` | Incremental sync: `{"names": [...]}` |

## Biological knowledge (§19.2)

`GET /biology/organisms`, `GET /biology/organisms/{id}`,
`GET /biology/characteristics`, `GET /biology/evidence/{trait_id}`,
`POST /biology/import`, `POST /biology/organisms`.

## Analogues (§19.3)

`POST /analogues/discover` (`{"pokemon", "characteristics"? , "min_score"?}`),
`GET /analogues/{pokemon_id}`, `POST /analogues`, `PATCH /analogues/{id}`,
`DELETE /analogues/{id}`.

## Organisms (§19.4)

`POST /organisms/generate` (`{"pokemon"}`), `GET /organisms`,
`GET /organisms/{id}`, `PATCH /organisms/{id}`,
`POST /organisms/{id}/validate`, `POST /organisms/{id}/clone`,
`GET /organisms/{id}/versions`.

## Physiology (§19.5)

`POST /physiology/generate`, `GET /physiology/{organism_id}`,
`PATCH /physiology/{organism_id}`, `POST /physiology/{organism_id}/simulate`
(`{"steps", "habitat"?}` → trajectory + energy-balance audit).

## Behavior (§19.6)

`POST /behavior/generate`, `GET /behavior/{organism_id}`,
`PATCH /behavior/{organism_id}`, `POST /behavior/{organism_id}/validate`,
`POST /behavior/{organism_id}/test` (`{"current_behavior"?, "threat"?}`).

## Habitats (§19.7)

`GET/POST /habitats`, `GET/PATCH/DELETE /habitats/{id}`. Ten presets:
tropical_rainforest, temperate_forest, grassland, desert, mountain, wetland,
freshwater_lake, river, coastal, snow.

## Simulations (§19.8)

`POST /simulations` (`{"population": {"pikachu": 10, ...}, "steps", "seed"}`),
`GET /simulations`, `GET /simulations/{id}`,
`POST /simulations/{id}/start|pause|stop|step`,
`GET /simulations/{id}/metrics`, `GET /simulations/{id}/events`.
Runs are deterministic for a given seed. v1.0 runs synchronously on creation;
start/pause/stop record state transitions.

## Exports (§19.9)

`POST /exports/organism` → `{job_id, download_url}`; `GET /exports/{id}`
returns the ZIP. Also `/exports/behavior`, `/exports/physiology`,
`/exports/simulation`. ZIP contents: see spec §20.2 (15 files).

## AI (§12)

`GET /ai/status`, `POST /ai/interpret` (`{"pokemon"}`),
`POST /ai/explain/{pokemon_id}`. Live LLM is off by default.

## Personality (PPIL)

`GET /personality`, `GET /personality/{species}[/kernel]`, `GET /personality/traits`,
`POST /personality/traits/accept|merge|conflicts/resolve`,
`GET /personality/chronotypes[/{species}]`, `POST /personality/generate|encounter|interpret`.

## Models (UORIE) & environments

`GET /models`, `GET /models/{species}` (151 manifest entries, URL-only assets);
`GET /environments`, `/environments/compartments/{id}`, `/environments/niche/{species}`;
`GET /environment-assets[/{biome}]`, `POST /environment-assets/{biome}/request`
(budget-guarded generation request).

## Persistent world & coverage

`GET /persistent-world` (read-only automation population, tick, phase times),
`GET /pokemon/species-coverage` (151/151 coverage audit, gaps object).

## Social intelligence (OSIA) & communication (PUCP)

`GET /social/organisms/{id}`, `/social/network`, `/social/groups`, `/social/events`;
`GET /communication/vocabulary|events|conventions|repertoire/{species}`,
`POST /communication/interpret` (confidence + interpretation disclaimer).

## Navigation

`GET /navigation`, `/navigation/mesh`, `/navigation/path?from=x,z&to=x,z&locomotion=`,
`POST /navigation/height` (batch ≤1000).

## WorldForge generated proxy

`GET /worldforge/generated/health|worlds|worlds/{id}|worlds/{id}/assets/{name}`
(same-origin streaming + Range; worker has no CORS).

## HLEE Living Forest

`GET /hlee/status|terrain|vegetation|weather|affinity|context`,
`POST /hlee/advance|disturb|narrate`. Weather is real Open-Meteo data
(`source` + `observed_at` on every payload; labelled simulated fallback).
`GET /hlee/context?species=` embeds type/ability affinity in EIL context.

## MoveForge

`GET /moveforge/status|species|species/{species}/moves|moves|moves/{name}|validate`,
`POST /moveforge/plan|execute`. Filters: scope (gen1/gen1-moves/later/all),
generation, method, type, category, max level. Execution refuses when
exhausted (409) or the species cannot learn the move (422).

## LWEE Living World

`GET /living-world/status|roster|journal|initiative`,
`GET /living-world/companions/{organism_id}` (alias `/companions/{id}`),
`GET /discoveries`, `POST /living-world/session|interact|habitat|ai-propose`.
Interactions return accept/decline/ignore/delay/modify/misinterpret/
independent_response with bond deltas and memory references. `ai-propose`
is schema-validated proposal material only (`mutates_state: false`).

## Telemetry / RSI

`POST /telemetry/motion` (bounded, aggregate-only),
`GET /telemetry/motion/summary|species/{species}`,
`GET /telemetry/evolution|evolution/overlay`,
`POST /telemetry/evolution/run`,
`POST /telemetry/evolution/candidates/{id}/approve|reject`,
`POST /telemetry/evolution/overlay/{family}/revert`,
`GET /telemetry/rsi/proposals|corrections`,
`POST /telemetry/rsi/auto-apply` (gated: evidence + bounds + validation;
refuses and audits when unmet),
`POST /telemetry/rsi/corrections/{species}/revert`.

## P3DES studio

`GET /studio/status|agents|pqi|species/{id}|candidates[/{job_id}]`,
`POST /studio/diagnose|plan|candidate-job` (rate-limited; candidate assets
require owner approval for production use).

## PAI

`GET /pai/status|agents|memory|proposals|evidence-queue|cycles|rsi-proposals`,
`POST /pai/proposals`, `POST /pai/proposals/{id}/decide`,
`POST /pai/research/ingest` (proposed-evidence only),
`POST /pai/experiments/run`, `POST /pai/cycle/advance`.
PAI adopts nothing itself; decisions route to existing gates.
