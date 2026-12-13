# PokeBio Backend Automation on Modal

Deployed 2026-12-12 as Modal app `pokebio-backend` in workspace
`ecosparkinnovationsllc`.

- API: https://ecosparkinnovationsllc--pokebio-backend-api.us-east.modal.run
- Health: https://ecosparkinnovationsllc--pokebio-backend-api.us-east.modal.run/health
- Dashboard: https://modal.com/apps/ecosparkinnovationsllc/main/deployed/pokebio-backend
- Automation: `advance_persistent_world`, cron `*/15 * * * *` UTC
- State Volume: `pokebio-state`, mounted at `/state`

## Architecture: automation plus generative edge input

The design is deliberately not an always-on server and not an LLM in
the simulation loop.

1. **Deterministic automation is the heartbeat.** Every 15 minutes a
   CPU-only Modal function wakes, reloads the `pokebio-state` Volume,
   restores the persistent Living Forest agents, advances a bounded
   batch (12 steps by default, hard-capped at 60), applies day/night
   waking routines, writes state and an event log back to the Volume,
   commits the Volume, and exits.
2. **Personalities persist.** Agent identity, position, physiology,
   routine/sleep state, and the full PPIL `IndividualPersonality`
   object are stored in the automation state. The PPIL trait registry
   and personality memory separately persist under `/state/ppil` via
   `PPIL_DATA_DIR`, and the automation writes both files explicitly
   every run (not only on first mutation).
2b. **Genetics, pedigree, learned behaviour, and evolutionary
   dynamics persist** (2026-12-12, `app/simulation/
   world_persistence.py`). Each agent record carries its synthetic
   diploid genome (8 loci with allele provenance), policy genome,
   lifecycle state, learned weights, social relationships, memory,
   deme, and canonical-evolution history. The world state also
   carries full pedigree BirthRecords (restored into the tskit
   store so kinship/IBD work and new births extend the same tree
   sequence; a `pedigree.trees` dump is written beside the state),
   allele frequencies and heterozygosity, migration/population
   events, bottleneck records, emergent-trait frequencies,
   selection-history snapshots, cumulative evolution/genetics/
   personality counters, parental-care records, M3 population-run
   and canonical-evolution registries, and RNG/step continuity.
   Pedigree records are pruned to living agents plus ancestors
   (exactly what IBD among the living reads), capped at 5,000.
   Schema-1 state files still load; missing dynamics start fresh
   for that subsystem and persist from that run on. Each run logs
   continuity evidence (genome hashes, pedigree size,
   heterozygosity, disposition sample).
3. **Native simulation features are feature-detected.** When present,
   the automation enables personalities, tick-by-tick personality
   learning for a deterministic subset
   (`POKEBIO_AUTOMATION_LEARNING_FRACTION=0.5` by default), social
   learning, offspring personality inheritance, and the native fluid
   day/night cycle. The cycle is aligned to local time
   (`America/New_York` by default) at 96 ticks/day, so the default
   12-step batch advances three simulated hours per automation run.
4. **Waking routines are fluid.** Light, phase, chronotype activity,
   sleep pressure, and wakefulness vary continuously through dawn and
   dusk. Diurnal, nocturnal, crepuscular, cathemeral, and
   sleep-dominant routines are supported. Physiology and instinct
   remain hard constraints; a routine biases rest and activity, it
   does not force exertion.
5. **Generative input is event-triggered edge AI.** Cloudflare Workers
   AI is called only when the day/night phase changes or a significant
   event occurs (birth, hatching, canonical evolution), and only when
   the Cloudflare token is present in the backend environment. The
   default cap is 3 interpretations per run; the code hard-caps at 5.
   It is never called per tick or per agent decision.
6. **WorldForge stays separate.** The backend environment points at
   the already-deployed Modal WorldForge endpoint. Wiring that URL
   does not start a GPU; generation remains an explicit request.

This is a persistent, adaptive simulation architecture. “Sentient” is
used here only as Stephen's product/architecture shorthand for
continuity, memory, adaptation, and generative interpretation; the
system does not claim literal sentience or consciousness.

## Why secrets are not embedded or encrypted in the repo

Encrypting an API token into the repository would not make it safe.
The running backend would also need the decryption key. If that key is
in the repo, image, or deployment definition, anyone who obtains the
repo/image can decrypt the token. If the key is stored somewhere else,
that somewhere else is the real secret store and the encrypted repo
copy adds risk without adding security.

Instead:

- The token lives in Modal's secret store, encrypted at rest by
  Modal and injected into the function environment at runtime.
- The code references only the secret name:
  `pokebio-backend-secrets`.
- The Cloudflare account ID is an identifier, not a credential, so it
  is a plain environment variable in the Modal app definition.
- No token value is in code, docs, `.env.example`, the image, or the
  Volume state.
- Rotating the token means updating the Modal secret and redeploying;
  no code or repository change is needed.

## Stephen's one-time secret step

The secret did not exist at first deployment, so the backend is live
without it. PPIL interpretation therefore reports
`cloudflare_configured: false` in automation and the API uses its
clearly labelled local fallback.

Stephen creates the secret himself because he holds the Cloudflare
token. From the repository root:

```bash
PATH="$HOME/workspace/tools/modal-venv/bin:$PATH" \
  modal secret create pokebio-backend-secrets \
  CLOUDFLARE_ACCOUNT_ID=6ec95b51713b938adbebf62b504c1a95 \
  CLOUDFLARE_API_TOKEN=<his token>
```

The placeholder above must be replaced by Stephen in his own terminal;
never paste the real token into chat, code, docs, or `.env.example`.
Because command-line values can land in shell history, the safer
variant is a private dotenv file outside the repository, created with
restricted permissions, then deleted after use:

```bash
PATH="$HOME/workspace/tools/modal-venv/bin:$PATH" \
  modal secret create pokebio-backend-secrets \
  --from-dotenv /path/outside/repo/pokebio-backend.env
```

Then redeploy with exactly the normal command. The app detects the
named secret at deploy time and attaches it automatically:

```bash
cd ~/workspace/pokebio
PATH="$HOME/workspace/tools/modal-venv/bin:$PATH" \
  modal deploy backend/modal_backend_app.py
```

After redeploy, verify `GET /api/v1/personality` reports the
Cloudflare provider as configured. Do not print or log the token.

## Deploy and operate

The frontend is served same-origin from this backend when a fresh
build exists at deploy time: build first, then deploy.

```bash
cd ~/workspace/pokebio/frontend && npm run build
cd ~/workspace/pokebio
PATH="$HOME/workspace/tools/modal-venv/bin:$PATH" \
  modal deploy backend/modal_backend_app.py
```

`frontend/dist` (~1.3 MB) is baked into the image and served by the
FastAPI app (`POKEBIO_FRONTEND_DIST`, see `backend/app/main.py`):
hashed `/assets/*` immutable-cached, `index.html` no-cache for `/`
and every client-side route (e.g. `/worldforge`), API routes always
take precedence, unmatched `/api/*` returns JSON 404. Without a
build at deploy time the deployment is API-only. One link opens the
habitat:
https://ecosparkinnovationsllc--pokebio-backend-api.us-east.modal.run/worldforge
— first load after idle pays the ~60 s scaledown cold start (a few
seconds); warm loads are sub-second.

Useful checks:

```bash
PATH="$HOME/workspace/tools/modal-venv/bin:$PATH" modal app info pokebio-backend
curl https://ecosparkinnovationsllc--pokebio-backend-api.us-east.modal.run/health
curl https://ecosparkinnovationsllc--pokebio-backend-api.us-east.modal.run/api/v1/personality
curl https://ecosparkinnovationsllc--pokebio-backend-api.us-east.modal.run/api/v1/personality/traits
```

Manual automation advance (bypasses the 15-minute slot idempotency
guard; use sparingly):

```bash
~/workspace/tools/modal-venv/bin/python - <<'PY'
import modal
fn = modal.Function.from_name("pokebio-backend", "advance_persistent_world")
print(fn.remote(force=True))
PY
```

### Pause automation only

Redeploy with the schedule disabled. The API stays up and manual
automation calls still work:

```bash
cd ~/workspace/pokebio
POKEBIO_AUTOMATION_ENABLED=0 \
PATH="$HOME/workspace/tools/modal-venv/bin:$PATH" \
  modal deploy backend/modal_backend_app.py
```

Re-enable by redeploying without that variable (or with
`POKEBIO_AUTOMATION_ENABLED=1`).

### Stop everything

```bash
PATH="$HOME/workspace/tools/modal-venv/bin:$PATH" \
  modal app stop pokebio-backend
```

That stops both the API and automation. The `pokebio-state` Volume is
separate and is not deleted by stopping the app.

## Cost and efficiency profile

- **API:** CPU-only, 0.5 CPU / 1 GiB, `scaledown_window=60s`,
  max 4 containers. Idle cost is zero after scale-down; a cold request
  pays container startup plus the request itself.
- **Automation:** CPU-only, 0.5 CPU / 1 GiB, timeout 300s,
  `scaledown_window=10s`, max 1 container, 96 scheduled wakes/day.
  See the compute-budget audit below for measured run durations and
  projected credit usage (the earlier ~3s figure predates
  personalities/environments/OSIA/communication and state growth).
- **Workers AI:** a PPIL interpretation was previously measured at
  roughly 4 neurons. At the default cap, phase-transition runs use at
  most 3 calls; the absolute code ceiling is 5 calls/run, or 480
  calls/day if every run triggered, roughly 1,920 neurons/day at the
  measured size, inside the 10,000-neuron daily free allowance.
  Normal operation should be far lower because calls are
  event-triggered.
- **GPU:** none in this app. WorldForge GPU spend only occurs on an
  explicit generation request to the separate WorldForge app.
- **Image:** Python 3.11 plus `backend/requirements.txt`; the 129 MB
  PokéAPI cache, tests, scripts, and bytecode are excluded from the
  uploaded backend directory. Runtime seed/profile JSON is included.

## Persistent state layout

Modal Volume `pokebio-state`, mounted at `/state`:

```text
/state/
  automation/
    world_state.json      # schema 2: slot, tick, agents (incl. genomes,
                          # personalities, learned state), dynamics
                          # (pedigree records, allele frequencies,
                          # selection history, counters, RNG state)
    pedigree.trees        # tskit dump of the persistent pedigree
    events.jsonl          # append-only automation event log (rotated)
    advance.lock          # transient single-writer guard
  ppil/
    trait_ledger.jsonl    # canonical append-only trait event ledger
                          # (PPIL 1.4 governed merge source of truth)
    trait_registry.json   # merged canonical projection, written
                          # every automation run
    personality_memory.json
                          # written every automation run
  cache/
    pokeapi_cache.db      # created on first cached PokéAPI fetch
  worldforge-jobs/        # backend-side WorldForge job files if used
```

Idempotency: each scheduled run is keyed to a 15-minute UTC slot.
`world_state.json` stores `last_slot`; a duplicate or overlapping
non-forced run returns `skipped_already_advanced`. The function also
has `max_containers=1` and a transient lock file. State writes are
atomic (temporary file plus replace), the event log is capped by
rotation, and the Volume is committed after each advance.

## Honest limits

- The deployed API is currently unauthenticated, like the existing
  backend. Anyone with the URL can call read and mutation endpoints.
  Add authentication before treating it as a public production API.
- CORS is set to `*` for frontend/tool access. That does not create
  authentication; it only controls browser cross-origin reads.
- The simulation model object is not itself a durable serialized
  object; automation restores it field by field (identity, position,
  physiology, routine/sleep, personality, genomes, pedigree,
  learned state, evolutionary dynamics, RNG/step). Anything not in
  that list — e.g. transient per-tick social proximity — restarts
  each run by design.
- Pedigree persistence keeps living agents plus their ancestors,
  capped at 5,000 records; deep dead branches with no living
  descendants are pruned, so historical queries over pruned
  branches are not available from automation state.
- Warm API containers cache PPIL singletons in memory. New containers
  load the Volume state; concurrent mutation consistency is
  last-writer-wins at the JSON-file level.
- The fixed approximate solar window is a routine signal aligned to
  local clock time, not precise astronomy for a geographic location.
- Cloudflare generative interpretation is inactive until Stephen
  creates `pokebio-backend-secrets` and redeploys.

## Governed trait-ledger merge (PPIL 1.4, 2026-12-12)

The API trait registry and the persistent world's trait registry are
no longer separate vocabularies. An append-only canonical ledger
(`ppil/trait_ledger.jsonl` on the Volume) is the source of truth;
both registries are projections of it.

Each automation run is a snapshot-isolated boundary merge:

1. **Start**: load the ledger, replay the API-side projection, and
   govern-merge it with the prior world registry against the stored
   common base (`trait_ledger.base_registry` in world state). The
   merged snapshot is pinned as the model's registry for the run —
   merges never apply mid-run, so a run is reproducible from
   seed + pinned ledger version.
2. **During**: tick learning crystallizes into the pinned world
   registry only. Event-triggered interpretations record inference
   provenance and candidate diffs into the ledger (API side) without
   touching the running model.
3. **End**: world-side registry changes diff into ledger events;
   a governed three-way merge (pinned base vs API-side projection vs
   world registry) combines both sides — evidence without
   double-counting, acceptance monotonic, conflicts recorded as
   `merge_conflict` events awaiting explicit resolution via
   `POST /api/v1/personality/traits/conflicts/resolve`, never
   auto-resolved. Ledger version, merge base, and conflicts persist
   in world state; `trait_registry.json` reflects the merged
   canonical registry.

`GET /api/v1/personality/traits` reports `ledger_version` and
`pending_conflicts`; `POST /api/v1/personality/traits/merge` triggers
a governed merge on demand. Warm containers reload the ledger when
another container appended. Determinism contract: seed + ledger
version (seq + content hash) + inference event log replay the same
generative inputs and trait vocabulary.

## Persistent world read endpoint (2026-12-12)

`GET /api/v1/persistent-world?terrain_size_m=240` serves a strictly
read-only snapshot of `automation/world_state.json`: world tick, run
count, `last_tick_at`, phase/solar, population, metrics, trimmed
recent events, and agents mapped into the frontend render contract
(grid 0..100 scaled to centred metres on the given terrain size;
sleep state, chronotype, physiology carried through). It never
advances or writes state — the 15-minute cron remains authoritative.
No state file (local dev without the Volume) returns an honest 404
and the frontend falls back to a fresh Live Simulation run. The
WorldForge Studio loads the persistent population by default, so the
habitat and the generated-world tandem viewer show the actual
persistent individuals; a Live Simulation run replaces them and is
labelled as not the persistent world. Freshness caveat: the API
container reloads the Volume at start and scales to zero after 60
idle seconds, so `last_tick_at` — displayed in the UI — is the
authoritative timestamp, not request time.


## Compute budget audit + efficiency guardrails (2026-12-13)

Stephen's directives: keep backend compute well inside the $30/month
Modal credit (50% reserved for WorldForge GPU worlds), **without
inhibiting organism growth, dynamic change or communication** — all
features (OSIA, communication, environments, learning, ledger) stay
on; efficiency lowers cost per organism instead.

### Measured baseline (2026-12-13, population ~158)

- Automation run `duration_s` (state `recent_events`): mean 18.4s
  over 106 runs, **mean ~44.6s over the latest 10** (13–83s range)
  as population grew 48 → 158. Simulation stepping itself is only
  ~1.1s per 12 steps locally at pop ~155; the rest is state
  load/serialize (world_state.json had grown to **11.2 MB**, of
  which social state 5.2 MB across 263 historical organisms /
  3,438 relationships), ledger merge, event-triggered Cloudflare
  interpretation latency (billed while waiting), and Volume commit.
- Modal list rates (Dec 2026): CPU $0.0000131/core-s, memory
  $0.00000222/GiB-s → this container ≈ **$8.8e-6/s**. At ~60 billed
  seconds/run (duration + startup + 10s scaledown): ≈ $0.00053/run,
  **≈ $1.5/month ≈ 5% of the $30 credit** (≈10% of the
  non-WorldForge half). Cost per organism ≈ $0.0000034/run.
- Scaling (local, all features on, 12 steps): pop 155 → 1.15s,
  pop 310 → 2.46s, pop 599 → 6.76s — near-linear to 2x population
  after the optimizations below. Projected automation at 2x
  population ≈ $2–2.5/month (~7–8% of credit).
- What would actually threaten the limit: not organism count at
  plausible scales — even a 300s timeout on every run caps
  automation at ≈ $7.8/month (26%). The real risks are (a) runs
  failing by timeout at population ≳1000 / state ≳25 MB, and
  (b) the unauthenticated API (max 4 containers held warm
  continuously ≈ $91/month). API auth remains the top budget item.

### Efficiency optimizations (2026-12-13, parity OFF unchanged)

- Social neighbour queries use a per-tick spatial grid (3x3 cells)
  instead of O(n^2) population scans; group consolidation uses dict
  lookups. Comfort scoring is exact-key cached. BehaviorRule copies
  are shallow (all-scalar fields) and preference tilts mutate the
  fresh per-tick copies in place. Net: 12-step sim at pop ~155
  1.61s → 1.08s local (-33%).
- State compaction: persisted social state prunes dead organisms
  (genetics/pedigree persist separately; living relationships kept
  in full), relationship count capped at 6,000 strongest, persisted
  per-relationship history trimmed to 5, `recent_events` 200 → 50.
  Existing caps audited: pedigree 5,000 records, social events
  500/200 persisted, communication history capped, event log
  rotated at 1 MB, interpretations ≤3/run (hard cap 5).
- Social API caches parsed state/engine keyed by file mtime+size
  (Observatory polls no longer re-parse multi-MB state per request)
  and the network export is pruned to living organisms, capped at
  1,000 strongest edges (history stripped from export) (`edges_total`/`edges_truncated` reported).

### Guardrails that do not touch organism capacity

- `POKEBIO_AUTOMATION_MAX_RUN_SECONDS=90`: in-run wall-time guard
  stops stepping (minimum 4 steps) past the budget; persistence
  always completes. Batch adapts down only at high observed cost
  (prior duration >60s or pop ≥350 → 8 steps; >90s or ≥500 → 6).
- `POKEBIO_AUTOMATION_CARRYING_CAPACITY=300` is a **generous
  environmental resource reference, not a cap**: reproduction is
  never gated, paused or culled. Above 80% of the reference (pop
  240), experienced food and reproductive-drive build-up ease
  toward floors (0.65x / 0.35x), alongside existing per-compartment
  crowding pressure, so population finds its own equilibrium
  through resources/comfort/mortality. At the current population
  (~158) it has no effect at all. 0 disables.
- Monitoring/alert thresholds: investigate if mean run duration
  exceeds 90s, population exceeds 500, world_state.json exceeds
  25 MB, or projected automation exceeds 15% of credit ($4.50/mo).
  WorldForge reserve (50% of credit) stays protected by the
  existing generation budget guard.
