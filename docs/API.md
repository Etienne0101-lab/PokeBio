# POKÉBIO v1.0 — API Reference

Base path: `/api/v1/` · OpenAPI docs at `/docs` · Health at `/health`.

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
