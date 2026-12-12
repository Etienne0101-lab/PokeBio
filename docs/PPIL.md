# PPIL 1.0 — POKÉBIO Personality Intelligence Layer (local core)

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

Kernels cover the 10 benchmark species (pikachu, bulbasaur, charmander,
squirtle, pidgeotto, caterpie, gyarados, machop, oddish, abra) and are
**evidence-derived model parameters, not established canon**.

Sources actually used for 1.0 (accessed 2026-12-11):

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
nothing is ingested from them in 1.0. Kernel confidence runs
0.45–0.65 and evidence coverage 0.40–0.55 — honest, thin evidence.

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

## Honest limits / follow-ups

- **10 species only.** The process (evidence → kernel → individuals) is
  repeatable; expanding across the Pokédex is future work, as is
  licence-reviewed anime/manga/movie evidence (PPIL 1.2/2.0).
- **Kernel numbers are model parameters** with stated confidence —
  not canon, and several traits rest on flagged low-confidence
  inference where sources are silent.
- **No live inference without Stephen's own accounts/keys.** Provider
  clients are implemented and unit-tested for fallback/validation, but
  no live provider call has been made.
- **Memory is in-memory** (experiences/relationships/interpretations
  reset on restart, like other PokeBio registries). Persistent storage
  is PPIL 1.2. Seeded individuals are reproducible regardless.
- **Frontend untouched in 1.0** (backend + demo only). A Personality
  Lab Studio module is the natural follow-up.
- Personality is **opt-in per individual**: nothing in the existing
  simulation attaches personalities automatically, so Living Forest
  behavior is unchanged until a caller wires individuals in.
