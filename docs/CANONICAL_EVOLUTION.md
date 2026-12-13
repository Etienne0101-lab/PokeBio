# POKÉBIO — Canonical Evolution (individual, game-canonical)

**Status:** BUILT (M3 Part B), 2026-12-11; **pushed** in `aa03b6d3` and
scaled to all 151 Gen-1 dex in `2768a591` (78 chains). Status reconciled
2026-12-13 — see [ARCHITECTURE.md](ARCHITECTURE.md#evolution-m3--status-reconciliation-2026-12-13).

**One-line summary:** canonical individual evolution — Pikachu → Raichu,
Caterpie → Metapod → Butterfree, Eevee's eight branches — is a
lifecycle event in the canonical layer. It is **not** Darwinian
speciation (M3 Part A) and the two never interact except through
shared organism identity: a canonical evolution changes an
organism's species label, never its genotype, so population
frequencies are identical before and after the event (tested).

## What canonical evolution is (and is not)

| In canonical evolution | NOT in canonical evolution |
|---|---|
| Evolution chains from the PokéAPI `evolution-chain` endpoint, fetched live and cached, with provenance | A claim that a chain is biological — every chain is classified `canonical_fictional_data`, distinct from biological interpretation (`direct` / `functional analogue` / `speculative`) |
| Triggers as DATA: level-up, item, friendship/happiness, trade, time-of-day, location, move-known, gender, held item, etc., each with canonical classification and game-generation versioning | Trigger logic hard-coded per species — the catalog is data, the evaluator is generic |
| Pre-evolutions and baby Pokémon (`is_baby`), stage ordering, evolution-stage metadata | A baby breeding — babies may evolve forward, they may not breed |
| Individual evolution as a lifecycle event: eligibility from maturity + physiology thresholds + trigger conditions; transformation preserves organism identity and lineage | A scheduler or timer — evolution is evaluated only when the organism is in the lifecycle MATURE phase, with a pending trigger context, consumed one-shot either way |
| Re-derivation of the canonical record, physiology baseline, and behavior tree for the new stage | A new Darwinian species — a canonical evolution never creates one, and an emergent variant never enters a canonical chain |

## Coverage

Seed file `backend/app/canonical_evolution/data/canonical_evolution_chains.json`
: **78 chains** covering all 151 Gen-1 dex (37 later-generation members
flagged `generation_1: false`, no invented benchmarks/kernels), synced
from PokéAPI; originally seeded at 11 chains / 39 species on 2026-12-11. The
PokéAPI index total is **1351 species**, and chains for the rest are
fetched incrementally via `POST /chains/sync` (limit ≤ 50 per call),
seed-first, with provenance recorded per chain.

Chain IDs: pikachu 10, bulbasaur 1, charmander 2, squirtle 3,
pidgeotto 6, caterpie 4, gyarados 64, machop 28, oddish 18, abra 27,
eevee 67. `pichu is_baby=True` confirmed.

Spot-checked chains (all verified against the fetched payloads):

- **Eevee → 8 branches**: vaporeon / jolteon / flareon (stones),
  espeon / umbreon (friendship + day / night), leafeon / glaceon
  (location / stone), sylveon (fairy move + affection).
- **Magikarp → Gyarados** at level 20.
- **Caterpie → Metapod** (level 7) → **Butterfree** (level 10).
- **Pidgey → Pidgeotto** (level 18) → **Pidgeot** (level 36).
- **Abra → Kadabra** (level 16) → **Alakazam** (trade).
- **Machop → Machoke → Machamp** (trade; linking-cord in
  Legends: Arceus).
- **Gloom → Vileplume** (leaf stone) / **Bellossom** (sun stone).

## Module layout

```
backend/app/canonical_evolution/
  chains.py            evolution-chain graph: seed-first loading,
                       live fetch via the cached PokéAPI client,
                       coverage(), sync_chains(limit, offset)
  triggers.py          TRIGGER_CATALOG as data (trigger kind,
                       introduced generation, fields, classification);
                       parse_detail(); trigger_satisfied()
  stages.py            stage_for(): stage_index, stage_label
                       (baby/base/stage_N), is_baby, is_final,
                       pre_evolution, evolves_to, restrictions
  evolution.py         organism_facts_from_agent(),
                       evaluate_eligibility(), apply_to_agent(),
                       evolve_organism_record(), evolution_events()
  canonical_evolution_api.py   router under /api/v1/canonical-evolution/
  data/canonical_evolution_chains.json   11-chain seed file
```

## Eligibility guards (cannot be bypassed by the API)

`evaluate_eligibility` requires, all at once:

- adult development stage (`dev_stage == "adult"`) and age ≥ the M1
  `maturation_ticks` when `age_ticks` is supplied;
- energy ≥ 0.5 (`MIN_ENERGY_TO_BREED`) and injury ≤ 0.5
  (`MAX_INJURY_TO_BREED`) — the same physiology thresholds as M1
  breeding, so an exhausted or injured organism cannot evolve;
- a known chain for the species, and the species is not the final
  stage;
- at least one outgoing trigger detail satisfied by the supplied
  context (level, happiness, item, trade, time of day, location,
  known move, gender, held item, …).

`POST /evolve` on an ineligible organism returns **422** (the
guarded-override pattern from M1 breeding). Unknown trigger kinds
never satisfy. A trigger context that does not match any outgoing
edge blocks the evolution.

Verified examples (live, 2026-12-11):

- pikachu + thunder-stone → **eligible → raichu**; pikachu level-up
  16 → ineligible (no outgoing level-up trigger); pikachu +
  water-stone → ineligible.
- eevee + water-stone → vaporeon; eevee level-up + happiness 200 +
  day → espeon; same + night → umbreon; happiness 50 → ineligible.
- caterpie level-up 7 → metapod; level 6 → ineligible.
- kadabra + trade → alakazam; kadabra level-up 40 → ineligible.
- pichu (baby) + friendship 220 → pikachu (babies evolve forward;
  the baby restriction is on breeding, recorded in stage metadata).

## Transformation

`apply_to_agent` (live Agent) and `evolve_organism_record` (API-level):

- preserve organism identity and lineage — same organism id, same
  lineage id, same synthetic genome;
- re-derive the canonical record for the new stage
  (`PokeApiClient().get_species`, `STORE.generate`), the physiology
  baseline, and the behavior tree for the new stage;
- when a synthetic genome exists, re-derive parameters via
  `map_genome_to_params`, so inherited traits carry across the
  transformation;
- record the evolution event with provenance (from/to species,
  trigger, chain id, step, `identity_preserved: true`,
  classification `canonical_fictional_data`);
- raise `RuntimeError` when the canonical record cannot be fetched
  (never invent a stage).

In the simulation, `_maybe_canonical_evolve` evaluates a pending
trigger context only when the organism is in the lifecycle MATURE
phase; the context is consumed one-shot either way, so a run cannot
loop on the same trigger. `canonical_evolution` is an opt-in
constructor parameter (default `None` → byte-identical earlier runs).

## API (`/api/v1/canonical-evolution/`)

| Endpoint | What it does |
|---|---|
| `GET /canonical-evolution` | Module info, coverage (seeded chains/species, PokéAPI index total), rules |
| `GET /canonical-evolution/chains` | All known chains (seed + synced) |
| `GET /canonical-evolution/chains/{species}` | Full chain with stages, pre-evolutions, triggers |
| `GET /canonical-evolution/stages/{species}` | Stage metadata for one species |
| `GET /canonical-evolution/triggers` | The trigger catalog (data, with generation versioning) |
| `POST /canonical-evolution/eligibility` | Organism + trigger context → eligible + reasons |
| `POST /canonical-evolution/evolve` | Guarded transformation (422 on ineligible) |
| `GET /canonical-evolution/events` | Evolution event history (optionally per organism) |
| `POST /canonical-evolution/chains/sync` | Incremental fetch of chains for all species (limit ≤ 50) |

## Studio

`frontend/src/pages/EvolutionLab.tsx` — **Evolution Chains** workspace
(added to the existing Evolutionary Biology Lab):

- chain viewer with stages and pre-evolutions (ChainTree component);
- trigger details per edge;
- eligibility checker (organism id / trigger / level / happiness /
  time-of-day / item inputs);
- guarded Evolve button (422 surfaced, never bypassed);
- evolution event history per organism.

Every number comes from the API; no mock data.

## Tests

`backend/tests/test_canonical_evolution.py` (9 tests, all passing):

- chains cover all 10 benchmarks; spot checks across generations
  (Eevee 8 branches, Magikarp→Gyarados, Caterpie→Metapod→Butterfree,
  Pidgey→Pidgeotto→Pidgeot, Abra→Kadabra→Alakazam, baby Pichu root);
- trigger details are canonical data (bulbasaur → ivysaur, level 16);
- stages and pre-evolutions (pichu baby/is_baby, raichu final/stage 2,
  unknown species → None, never invented);
- trigger gating: level / item / friendship / trade each correctly
  allow and block; unknown trigger kinds never satisfy;
- eligibility guards cannot be bypassed (juvenile, low energy,
  severe injury, final stage, empty context; `ValueError` → 422);
- pre-evolution restrictions (baby evolves forward, cannot breed);
- transformation preserves identity + lineage and records provenance;
- **no interference with Part A**: population allele frequencies
  computed from the pedigree are identical before and after a
  canonical evolution event.

## Honest limits

- In-memory `_EVOLUTION_EVENTS` / `_ORGANISMS` registries reset on
  restart, like the autopoiesis registries.
- The seed file covers 78 chains / all 151 Gen-1 dex; species beyond
  Gen 1 are fetched incrementally on demand, not pre-loaded.
- No live LLM is involved; everything works with AI disabled.
- Canonical chains are fictional game data, classified as such —
  never presented as biological fact.
