# Environment Assets — compartmentalized, miniaturized biome scenes

Backend infrastructure for per-Pokémon virtual environments (Stephen's
directive, 2026-12-12): each biome **compartment** gets a generative
3D scene, **miniaturized** by the proven decimation pipeline so it
streams to a phone. Compartments generate **on demand, upon a
frontend request** — not all 13 at once. The frontend tap is the
per-job approval; a credit-budget guard caps total spend.

## Architecture

```
biome conditions ──► prompt spec (deterministic) ──► registry entry (spec_only)
                                                          │ frontend tap (approval)
POST /environment-assets/{biome}/request ──► budget guard ──► WorldForge worker
                                                          │ scene.glb (~310MB)
decimate_compartment (Modal CPU fn) ──► scene-web.glb (~7MB) on worker Volume
                                                          │
Modal Volume ──► same-origin proxy ──► frontend live environment (GLB populates
                                       the browser simulation directly)
```

- **Registry**: `backend/data/environment_assets.json`, served by
  `GET /api/v1/environment-assets[/{biome}]`
  (`app/services/environment_assets.py`, `app/routers/environment_assets.py`).
  14 biome compartments; conditions align with `routers/habitats.py`
  presets. Entries carry prompt spec, status, source world id, proxy
  asset URLs, decimation profile, measured stats, provenance.
  Binaries are never bundled in the repo.
- **Prompt specs** are derived deterministically from biome conditions
  (terrain/vegetation/water/light/palette) — same biome, byte-identical
  spec, reviewable before any GPU spend.
- **Orchestration** (`app/services/environment_generation.py`): job
  payload builder, lifecycle state machine
  (spec_only → queued → generating → decimating → live; failure →
  failed with reason, retry re-queues), cost estimator,
  credit-budget guard. Pure code.
- **On-demand executor**
  (`app/services/environment_orchestration.py`): the frontend-tap
  request path, idempotency, budget enforcement + audit log,
  request-driven status refresh, decimation triggering. Runtime
  state overlays the shipped registry from
  `$POKEBIO_STATE_DIR/environment_assets_state.json` on the
  persistent Volume (atomic writes, lockfile around submission).

## On-demand flow

`POST /api/v1/environment-assets/{biome}/request` →
`{biome, status, job_id, source_world_id, assets,
estimated_cost_usd, message, entry}`:

| Status | Meaning |
|---|---|
| `live` | Already generated + miniaturized; assets returned, no job |
| `queued` / `generating` / `decimating` | In flight; idempotent — repeat taps return the same job |
| `budget_blocked` | Monthly cap / credit reserve would breach; nothing submitted |
| `failed` | Submission/worker/decimation failure with reason; tap again to retry |

Unknown biome → 404. Submission is a single async POST to the
worker `/generate` (job id back in seconds, never blocks on the
~17-minute generation); the frontend polls
`GET /api/v1/environment-assets/{biome}` (or the list), which
refreshes in-flight entries from worker job state. On worker
`ready`, the entry moves to `decimating` and miniaturization is
triggered exactly once; a `scene-web.glb` existence probe also
promotes manually decimated uploads to `live`. Refresh is purely
request-driven — the 15-minute automation cron carries no
generation bookkeeping.

**Decimation site** (decided 2026-12-12): dedicated Modal CPU
function `decimate_compartment` in `backend/modal_backend_app.py`
(node 20 + gltf-transform 4.5.1, 2 CPU / 8 GiB, scales to zero).
It mounts the worker Volume `hunyuanworld-cache` directly (no
310 MB HTTP transfer), writes `jobs/{world_id}/scene-web.glb`
beside `scene.glb`, and promotes the state entry to `live` with
measured stats. The API container (0.5 CPU / 1 GiB) never
decimates in the request path; the GPU worker app is untouched.
Idempotent if `scene-web.glb` already exists.

**Budget + audit**: guard defaults 12 worlds/month, 50% of the
$30 credit reserved (env overrides
`POKEBIO_ENV_MAX_WORLDS_PER_MONTH`,
`POKEBIO_ENV_CREDIT_RESERVE_FRACTION`). Every request, submission,
block, failure, decimation trigger and promotion is audit-logged
in the state file (when, biome, job id, cost estimate, source).
`POKEBIO_ENV_GENERATION_DRY_RUN=1` returns synthetic job ids
without touching the worker or consuming budget (tests/dev).

## Lifecycle

| Status | Meaning |
|---|---|
| `spec_only` | Prompt spec derived; no generation requested yet |
| `queued` | Frontend tap accepted; job submitted to WorldForge worker |
| `generating` | Worker running panorama/scene stages |
| `decimating` | scene.glb on Volume; miniaturization running/pending |
| `live` | scene-web.glb served via proxy; frontend loads it into the live environment |
| `failed` | Failure with recorded reason; retry allowed |

Current state: **grassland live** (`hw-24dbc464315e`, the meadow/pond
world); 13 compartments `spec_only`.

## Miniaturization (measured, hw-24dbc464315e)

`backend/scripts/decimate_world.py` wraps gltf-transform
weld → simplify (meshoptimizer) → meshopt. The source scene is pure
vertex colour (no textures): 325,588,728 B, 16,365,768 tris.

| Profile | Ratio | Error | Result | Use |
|---|---|---|---|---|
| lite | 0.06 | 0.0025 | 3,835,712 B / 1.03M tris (measured) | slow connections, distant compartments |
| **phone** | **0.12** | **0.0015** | **7,373,272 B / 1.96M tris (measured, live)** | default compartment |
| balanced | 0.20 | 0.0010 | ~12 MB (projected) | hero compartment, desktop |

Frontend loaders must register `MeshoptDecoder`
(`EXT_meshopt_compression` is a required extension). Upload target:
Modal Volume `hunyuanworld-cache` at `jobs/{world_id}/scene-web.glb`;
the worker asset route serves it with Range support, no code change.

## Cost model (estimates, labelled)

- Measured anchor: 1014 s end-to-end on A100-40GB ≈ **$0.59** at
  ~$2.10/hr; bracketed estimate **$0.42–$0.70/world**.
- Modal free credit $30/mo; budget guard defaults cap generation at
  **12 worlds/month** with **50% credit reserve** — filling all 13
  remaining compartments ≈ $5.50–$9.10, inside one month's spendable
  credit, but still one Stephen approval per job.
- A10G ($1.10/hr) OOMs on panorama (proven); A100-40GB is the path.

## Rendering contract (next phase)

- Load `scene_web_glb` per compartment via proxy URL from the registry;
  panorama first as backdrop/loading state; explicit size-aware load.
- LOD by profile: lite for adjacent/distant compartments, phone for the
  inhabited one, balanced only on capable devices.
- Adjacency streaming: preload neighbouring compartments at lite while
  the current one runs at phone; heightfield ground sampling per
  compartment (as in tandem mode) for organism placement.
- Compartment ↔ niche mapping comes from the compartments/niche
  profiles surface; this registry is keyed by biome id to join on.

## Async generate (fixed for compartments)

The compartment path is truly async: `POST .../request` submits
one worker job and returns `queued` + job id in seconds; status
converges via frontend polling of the entry endpoint. (The older
backend WorldForge generate path elsewhere still polls internally;
it is untouched.)

## Honest limits

- **Licence**: HunyuanWorld-1.0 community licence (EU/UK/South Korea
  exclusion, >1M MAU commercial terms) and the FLUX.1-dev panorama
  stage is **non-commercial**. Generated compartments are development
  assets; public/commercial distribution needs licence review or
  replacement panorama stage. See docs/WORLDFORGE_HOSTING.md §7.
- Vertex-colour detail softens under simplification; silhouette is
  error-bounded, fine features blur. No visual A/B performed per biome.
- 1.96M tris (phone) is still substantial for low-end phone GPUs.
- Prompt specs are unvalidated for the 13 ungenerated biomes — cave,
  deep_water and volcanic lighting/water behaviour in HunyuanWorld is
  unproven until a job runs.
- Registry/state are JSON files, not a database; writes are atomic
  with a lockfile around submission, but cross-container races are
  best-effort (same posture as the rest of the platform today).
- First real on-demand generation is Stephen's frontend tap; the
  full submit → generate → decimate → live loop is verified with a
  mocked worker + the live grassland entry, not yet end-to-end
  with a fresh GPU job.
