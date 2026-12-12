# PPIL — POKÉBIO Personality Intelligence Layer (1.2: 151 species)

Each Pokémon is an individual organism with a personality, temperament,
disposition, preferences, emotional responses, and social tendencies —
not an LLM chatbot. Hosted AI inference, when configured, is an
occasional interpreter/consultant for complex situations. It is never
called per simulation tick and never decides behavior directly.

## Two intelligence layers

- **Biological Intelligence** (existing physiology/behavior engines):
  what the organism physically *can* do. Hard constraints live here.
- **Personality Intelligence** (this package, `backend/app/personality/`):
  how the individual *tends* to choose. It only modulates utility:

  ```
  PERSONALITY_ADJUSTED_UTILITY = BASE_UTILITY × PERSONALITY_AFFINITY
      × MOOD_MODIFIER × RELATIONSHIP_MODIFIER × LEARNED_PREFERENCE_MODIFIER
  ```

  The modifier is exactly ×1.0 when no personality is attached (existing
  simulations are unchanged), ×1.0 for instinct behaviors, and capped at
  ×1.0 for exertion behaviors when the organism is exhausted or injured.
  A playful Pokémon that is exhausted still rests.

## Model

- **Nine trait dimensions** (0–1): sociability, curiosity, courage,
  aggression, playfulness, independence, empathy, adaptability,
  persistence.
- Modelled separately: **temperament** (persistent, generated),
  **disposition** (current tendency, drifts with experience), **mood**
  (12 emotional states, decaying: `Mood(t+1) = baseline +
  (Mood(t) − baseline) × persistence`, persistence from recovery),
  **learned preferences**, **attachment/relationships**, **behavioral
  inhibition**, **emotional reactivity/recovery**. A courageous
  individual can be temporarily fearful without its courage changing.
- **Personality Kernel** per species: baseline traits, trait spread,
  behavioral tendencies, social preferences, emotional characteristics,
  confidence, evidence coverage, and the evidence record IDs behind it.
- **Individual generation**: kernel baseline + species-dependent
  Gaussian variation, seeded deterministically — the same
  species+seed+index always reproduces the same individual. Experience
  then develops disposition/preferences/attachment; generated traits
  and temperament are never rewritten by experience (acquired vs.
  inherited stays distinct for later breeding/evolution work).
- **Encounter responses** emerge from nearest trait-prototype scoring
  shifted by familiarity, threat, fear, inhibition, and learned
  preference: retreat, observe_from_distance, cautious_assess,
  playful_approach, approach, enthusiastic_investigate,
  defensive_display. Nothing is hard-coded per individual.

## Evidence integrity

Kernels cover **all 151 Gen 1 species** (PPIL 1.2 scale-up): the 10
benchmark species (pikachu, bulbasaur, charmander, squirtle,
pidgeotto, caterpie, gyarados, machop, oddish, abra) are hand-curated
and unchanged; the other 141 are machine-synthesised by
`backend/scripts/generate_ppil_profiles.py` using the same method,
into `backend/data/ppil_species_profiles.json` (deterministic,
repeatable; PokéAPI responses cached). All values are
**evidence-derived model parameters, not established canon**.
Generated-kernel confidence runs 0.37–0.58 and coverage 0.21–0.50 —
deliberately below the hand-curated 10 (0.45–0.65 / 0.40–0.55),
because a theme lexicon reading flavor text is thinner evidence than
a human reading it. The benchmark social-model/personality fields are
engine placeholders for the 141 and are recorded as such, never used
as evidence.

Sources actually used (accessed 2026-12-11):

- Live PokéAPI `pokemon-species/{species}`: English Pokédex flavor-text
  entries across game versions, genus, habitat, capture_rate,
  base_happiness, egg groups.
- Repo `backend/data/seed_benchmarks.json`: types, base stats, habitat,
  social-model grouping, archetype.

Every observation is a structured Evidence Registry record
(`research/evidence.py`): species, trait, independently written factual
paraphrase, source type/source, evidence type, confidence, scope,
species-generalization flag, provenance, license status. **No copied
dialogue, scripts, or manga text.** Conflicting portrayals are
preserved as separate records (e.g. Pikachu gathering socially *and*
discharging when angered; repo-vs-live habitat disagreements for
gyarados/abra) — never averaged into fake canon. Model inferences from
evidence or its absence are flagged `inference` with low confidence.
Anime/manga/movies/spin-offs/community sources are registered in
`research/source_registry.py` for future licence-reviewed ingestion;
nothing is ingested from them. See "Evidence-source honesty" below.

## Inference providers (optional, env-configured)

All providers are OpenAI-compatible chat-completions clients, configured
purely by environment variables. No accounts are created by PokeBio and
no keys live in code. Defaults are model-policy compliant and every
model is env-overridable:

| Provider | Role | Env vars | Default model |
|---|---|---|---|
| Cloudflare Workers AI | primary | `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_MODEL` | `@cf/meta/llama-3.1-8b-instruct-fp8-fast` |
| Groq | fallback | `GROQ_API_KEY`, `GROQ_MODEL` | `openai/gpt-oss-120b` |
| OpenRouter | fallback | `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` | `meta-llama/llama-3.3-70b-instruct:free` |

Free allowances (Cloudflare Neurons/day, Groq rate limits, OpenRouter
free-model request caps) change over time — check current provider
pricing/limits before relying on them, and check the model catalog
before deployment. The architecture is provider-replaceable: the
personality engine does not depend on any single free service.

The model receives the compact kernel + individual summary + context
and must return structured JSON; the response validator rejects
malformed output. **With no keys configured, `/interpret` returns a
rule-based local interpretation clearly labelled
`LOCAL FALLBACK — not an AI model response`** (source `local_fallback`,
confidence 0.35). It never fabricates an AI response. Validated
interpretations are recorded in the in-memory store so the same
situation is not re-asked repeatedly.

## API (`/api/v1`)

| Endpoint | Function |
|---|---|
| `GET /personality` | Module info, species, provider configured-status (no key material), source rules |
| `GET /personality/traits` | Governed trait registry: 9 core + emergent candidates/accepted, status, evidence counts |
| `POST /personality/traits/accept` | Explicitly promote an emergent candidate: `{name}` |
| `GET /personality/{species}` | Species profile: kernel + full evidence records |
| `GET /personality/{species}/kernel` | Personality Kernel |
| `POST /personality/generate` | Seeded individual(s): `{species, seed, count}` |
| `POST /personality/encounter` | Present an encounter (by species+seed+index or a full individual); returns emergent response, updated mood, and — with `outcome_valence` — learned disposition/relationship changes |
| `POST /personality/interpret` | Hosted-inference interpretation, or labelled local fallback |

## Demo

```
cd backend && python scripts/ppil_demo.py
```

Generates five Pikachu (seed 11), presents the identical
unfamiliar-organism encounter, shows five different personality-driven
responses, records a positive experience (dispositions update, traits
unchanged), and verifies same-seed regeneration reproduces the initial
personalities exactly.

## Adaptive and hereditary behavior (PPIL 1.1)

Stephen's directive (2026-12-11): behaviour must support adaptive
modification and evolutionary adaptation over time and through
lineage, fully integrated and hereditary with evolutionary, social,
and behavioural intelligence — leverage to add to the accepted traits
in certain cases. PPIL 1.1 implements that as an **open but governed
trait vocabulary**:

- **Trait registry** (`models/trait_registry.py`). The 9 core traits
  are accepted and immutable. New behavioural labels are recorded as
  **candidates** with provenance (source + first-seen context), an
  evidence count, optional species scope, and an optional M2 locus
  link (`BOLD`/`SOC`, keyword-inferred at registration). A candidate
  auto-promotes to **accepted** at evidence count ≥ 3 (configurable)
  or by explicit acceptance (`POST /personality/traits/accept`).
  Garbage labels are rejected by normalization, never crash callers.
  Core traits can never be demoted or removed.
- **Inference proposes.** The interpretation prompt lists the core
  traits and permits the model to propose ONE new snake_case label
  when none capture the behaviour. The validator registers unknown
  labels as candidates (`source="inference"`) and returns them as
  `emergent_candidates` — the live-observed `defensively_reactive`
  case is now leverage, not noise. Interpretation text, response, and
  confidence remain strictly validated; an otherwise valid
  interpretation is never rejected for an unknown label.
- **Expression.** Individuals carry `emergent_traits` (0..1)
  alongside untouched core traits. Generated individuals express
  accepted emergent traits registered for their species (baseline 0.5,
  species spread, seeded, separate RNG stream so core draws are
  bit-identical to 1.0). Candidates are not auto-expressed —
  governance before expression — but an individual who acquired one
  keeps expressing it.
- **Adaptive modification.** Repeated experience pushing the same
  disposition accumulates adaptation pressure; crossing the
  crystallization threshold (0.5) converts pressure into expressed
  emergent-trait value and registers the label as a candidate
  (`source="experience"`). Sustained defensiveness →
  `defensively_reactive`; sustained social openness →
  `affiliative_openness`; sustained novelty exploration →
  `novelty_seeking`. Core traits and temperament are never rewritten
  by experience.
- **Social learning** (`engines/social_learning.py`). An observer's
  emergent traits and disposition move toward a companion model's,
  scaled by observer sociability + empathy and attachment to the
  model. Traits spread culturally, without breeding; first
  acquisition registers candidate evidence (`source="social_learning"`).
- **Heredity** (`engines/heredity.py`). Offspring core traits are
  mid-parent + seeded segregation noise. Emergent traits expressed by
  either parent are inherited with expression probability scaled by
  parental values; a 2% seeded mutation chance introduces a new
  candidate at low value. Offspring record `parent_ids`. When M2
  parental genomes are supplied (read-only, duck-typed), expected
  offspring BOLD dosage modulates courage and boldness-linked emergent
  expression, SOC dosage sociability and social emergent expression,
  at M2's per-allele effect magnitude. Genetics code is not imported
  or modified.
- **Selection visibility** (`engines/population_traits.py`).
  `emergent_trait_report` (frequency/mean/variance) and
  `selection_differential` (selected vs population mean, emergent and
  core) are **report-only**: no population state is modified, no
  speciation is applied, M3 is untouched.

Framing: acquired adaptation first (experience, social learning),
hereditary assimilation later if selection favours carriers and
offspring inherit — the Baldwin effect, modelled explicitly rather
than asserted. Emergent labels and values remain **model parameters,
not canon**; candidate status is the honest label until governance
promotes them.

Demo: `cd backend && python scripts/ppil_adaptive_demo.py` — parent
acquires `defensively_reactive` through repeated bad encounters,
offspring inherit it, social learning spreads it to a companion,
repeated evidence promotes it to accepted, and the population report
shows it selection-visible.

## PPIL 1.2 — scale-up and honest-limits closure

Stephen's directive (2026-12-11): address all PPIL honest limits and
scale PPIL to the original 151.

- **151 species.** Kernels + evidence for every Gen 1 species (775
  evidence records: 44 hand-curated + 731 generated). API species list
  returns all 151; unknown species still 404. Original 10 kernels and
  evidence verified semantically unchanged.
- **Persistence.** Trait registry + personality memory persist to
  disk when `PPIL_DATA_DIR` is set (`personality/persistence.py`):
  atomic tmp+replace writes on every mutation, load on startup,
  corrupt file → logged warning + fresh start, never a crash. Unset
  (default/tests) = process-local, nothing written anywhere.
- **Emergent traits modulate behaviour.** Encounter scoring and the
  utility modifier now take expressed emergent traits into account:
  documented weights for known labels (`defensively_reactive` raises
  defensive_display/cautious_assess, `affiliative_openness` raises
  approach/social, `novelty_seeking` raises investigation), generic
  fallback by M2 locus link (BOLD → defensive/cautious, SOC →
  social/approach). Bounded (±0.15 score shift, ×0.85–1.15 utility);
  physiology/instinct still hard-override; individuals without
  emergent traits score bit-identically to 1.1.
- **Canonical-evolution personality carry**
  (`engines/evolution_carry.py` + a minimal additive hook in
  `canonical_evolution/evolution.py`). When an organism with an
  attached personality evolves, identity, emergent traits,
  disposition, preferences, attachments and experience count carry
  over exactly; core traits shift 35% of the gap toward the evolved
  species' kernel baseline. No personality attached = evolution
  byte-identical to before.
- **Ecosystem wiring (opt-in).** `EcosystemModel(personalities=True)`
  attaches seeded personalities to agents and routes behaviour choice
  through the PPIL utility modifier. Default OFF is bit-identical:
  Living Forest parity 11 pairings / 8 hatchings / 106 care feedings
  (200 steps, seed 42) verified. ON, the same run diverges honestly
  (13 / 10 / 95). Demo: `backend/scripts/ppil_ecosystem_demo.py`.

## Evidence-source honesty

Pokédex/game-data/repo evidence now covers all 151 species.
Anime, manga, movies/specials, spin-off games, mainline-game
dialogue, and community references remain **registered, not
ingested**, each behind a licence gate recorded in
`research/source_registry.py` (`status: registered_not_ingested`).
The ingestion pipeline is ready — EvidenceRecord already carries
scope (species vs individual character), species-generalization flag,
provenance, license_status, and confidence caps, and conflicting
portrayals are preserved as separate records — but no category is
ingested until a licence review for it is recorded. No copyrighted
text (dialogue, scripts, manga, transcripts) is ever stored; future
ingestion means independently written factual observations with
source references, under the same paraphrase rule as Pokédex
evidence. An individual character's portrayal is evidence such
traits are plausible in the species, never proof every member
behaves that way.

## Honest limits / follow-ups

- **Kernel numbers are model parameters** with stated confidence —
  not canon. The 141 generated kernels rest on a flavor-text theme
  lexicon plus weak game/type/stat signals; several traits per
  species rest on flagged low-confidence inference where sources are
  silent. Hand-curation would raise confidence; the generator is the
  repeatable floor, not the ceiling.
- **Anime/manga/movie/spin-off/community evidence** remains
  licence-gated and un-ingested (above).
- **Persistence is opt-in** via `PPIL_DATA_DIR`; without it, registry
  and memory reset on restart as before.
- **Ecosystem personalities are opt-in.** With `personalities=True`
  they now learn tick-by-tick from sim outcomes, learn socially from
  companions periodically, and offspring inherit personality from
  their sim parents (PPIL 1.3, below).
- **Live inference** requires Stephen's own provider keys in the
  backend environment; without them `/interpret` serves the labelled
  local fallback. (Verified live 2026-12-11 via Cloudflare Workers
  AI through the vault connector; backend-env wiring is Stephen's
  step.)

## PPIL 1.3 — tick learning, sim inheritance, day/night (2026-12-12)

- **Tick-by-tick learning** (`engines/tick_learning.py`): with
  `personalities=True`, attached agents learn every tick from feeding,
  threat/injury, social proximity, rest quality and circadian
  alignment — small bounded in-place deltas, adaptation pressure
  crystallizing through the governed registry, significant events
  recorded to memory (persisted when `PPIL_DATA_DIR` is set).
  `learning_fraction` selects a deterministic slice ("some
  personalities"); social-learning ticks run every
  `social_learning_interval` ticks toward the nearest conspecific.
- **Parent inheritance in sim**: offspring born in the simulation
  inherit personality from their actual sim parents via the heredity
  engine (core mid-parent + segregation, emergent inheritance,
  mutation, BOLD/SOC genome modulation read-only, `parent_ids`
  recorded). Seeded lazy-attach remains the fallback.
- **Day/night engine** (`simulation/daynight.py`, opt-in
  `day_night=True` or `{cycle_ticks, start_hour}`): fluid circadian
  phase (solar elevation sine, light smoothstep, smooth phase
  weights — no step changes), precomputed 1440-entry lookup tables
  with interpolation (O(1) per agent per tick, no trig in the hot
  loop), per-species chronotypes for all 151 (curated overrides +
  lexicon over repo flavor/habitat/type data, provenance +
  confidence), fluid sleep/waking state machine with automated
  waking routines (stretch/forage/socialize by personality), sleep
  metabolic suppression, and need-gated sleep utility (hunger/thirst
  override sleepiness; threat arouses — instinct/physiology remain
  hard constraints).
- **Parity**: all of the above default off / follow `personalities`;
  Living Forest OFF remains bit-identical (11/8/106, 200 steps
  seed 42). API: `GET /personality/chronotypes[/{species}]`;
  `POST /simulations` accepts `personalities`, `day_night`, etc.
- Demo: `backend/scripts/ppil_daynight_demo.py` (48h mixed
  chronotypes). Limits: chronotypes are model parameters, not
  canon; lifecycle/reproduce phase evaluation still precedes the
  sleep update within a tick; cathemeral species doze in bouts
  rather than deep-sleeping.

## PPIL 1.4 — canonical trait ledger + governed merge (2026-12-12)

Stephen's directive: a governed merge between the API trait registry
and the sim-world trait registry — mitigating the determinism
isolation while encouraging full-stack generative determinism.

- **Canonical ledger** (`models/trait_ledger.py`): when
  `PPIL_DATA_DIR` is set, an append-only event log
  (`trait_ledger.jsonl`) is the source of truth for the governed
  trait vocabulary. Events: `candidate_registered`, `evidence_added`,
  `trait_accepted`, `trait_crystallized`, `merge_applied`,
  `merge_conflict`, `conflict_resolved`, `inference_recorded`, each
  with sequence number (logical clock), source
  (`api_inference|api_manual|world_experience|world_social|
  world_heredity|merge`), payload and provenance. Both registries
  are materialized projections: `ledger.replay()` projects a
  `TraitRegistry`, and the ledger version is `(seq, content_hash)`.
  Same event log → same registry and hash, bit for bit. A pre-ledger
  registry file seeds the ledger as an adoption snapshot on first
  startup; corrupt ledger lines are skipped with a warning.
- **Generative inputs are auditable**: every interpretation appends
  an `inference_recorded` event (prompt hash, provider, model,
  validator outcome, candidates proposed) plus diff events for any
  candidate registration/evidence/promotion it caused. Encounter
  experience crystallization and explicit trait acceptance append
  events too. With persistence off, all hooks are no-ops and
  behaviour is exactly as before.
- **Governed three-way merge** (`merge_registries(base, a, b)`):
  CRDT-like and deterministic. Evidence combines three-way without
  double-counting shared base evidence; acceptance is monotonic
  (accepted never demotes; threshold promotion applies to merged
  evidence); provenance and species scope union (empty scope =
  general coverage); description variants are preserved. Genuine
  conflicts — both sides changed the same field (e.g. `locus_link`)
  away from base to different values — keep the base value and are
  recorded as `merge_conflict` events awaiting explicit resolution,
  never auto-resolved silently. Tested properties: commutativity,
  idempotence, monotonicity.
- **Snapshot isolation (determinism contract)**: a simulation or
  automation run pins a ledger version at start and works on that
  snapshot registry; merges apply only at run boundaries, never
  mid-run. Automation boundary protocol: governed merge of API
  projection + prior world registry against the stored common base →
  pinned snapshot → run → world diff events append → end-of-run merge
  combining API-side events accrued during the run → persist ledger,
  merged registry, and the new merge base in world state.
  Reproducibility: seed + ledger version + inference event log
  replay the same generative inputs and registry.
- **API**: `GET /personality/traits` gains `ledger_version` and
  `pending_conflicts`; `POST /personality/traits/merge` govern-merges
  a submitted registry projection (or the current API registry) into
  the ledger; `POST /personality/traits/conflicts/resolve` records an
  explicit conflict resolution. Merge/resolve return 409 when the
  ledger is not enabled. Warm containers reload the ledger when
  another container appended (file-size check) and re-project.
- **Limits**: evidence deltas from two sides are assumed independent
  beyond the shared base (three-way merge cannot distinguish the same
  evidence recorded twice on both sides from two independent pieces);
  conflict resolution is explicit and manual by design; the ledger
  grows append-only (merge snapshots included) with no compaction yet.
