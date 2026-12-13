# PUCP — Pokémon Universal Communication Protocol

OSIA blueprint §8–11 (Stephen's directive, 2026-12-13). A shared
**semantic** protocol expressed through species-specific signals and
interpreted receiver-side. Not a dictionary of Pokémon words, and not
an LLM generating dialogue: a deterministic local core in which
conventions are *learned* through interaction.

## Three-layer architecture

1. **Semantic concepts** (`app/communication/protocol.py`) — shared
   meaning vocabulary across identity, social, emotion, intention,
   environmental, spatial, temporal, coordination, reproductive and
   conflict categories. A `SemanticIntent` is
   `{primary, secondary, target, urgency}`.
2. **Species-specific signals** (`app/communication/repertoire.py`) —
   modality repertoires derived for all 151 Gen-1 species from
   locomotion family, types and sensory profile, with curated demo
   species (Pikachu vocal/posture/electric, Bulbasaur
   vocal/posture/visual, Pidgeotto vocal/wing/flight, Squirtle
   vocal/aquatic, Gyarados acoustic/aquatic movement). Provenance +
   confidence on every entry; labelled
   `simulation_mechanism_not_canon`.
3. **Interpretation** (`app/communication/engine.py`) — the receiver
   interprets through sensory capability (an electrical signal is
   simply not perceived without electroreception), familiarity,
   relationship/emotional context (defensive optional inputs from the
   OSIA core: `familiarity`, `trust`, `fear`, …) and learned
   conventions. Meaning does not live in the signal alone.

## Emergence, misunderstanding, culture

- Unfamiliar signals are unrecognized or **misunderstood** (a greeting
  received in fear reads as a warning). Context cues (a visible food
  source) allow a first, low-confidence guess.
- **Referential learning**: successful joint outcomes reinforce the
  receiver's association between signal form and meaning; repeated
  success crosses the recognition threshold and the convention becomes
  established (strength ≥ 0.75). Acceptance test: Pikachu +
  Bulbasaur learn a shared food signal over repeated interactions.
- **Observational acquisition**: third parties watching an exchange
  learn interpretation at a weaker rate — cross-species spread
  without copying knowledge directly into records.
- **Convention registry** per population/compartment tracks strength,
  exposures, successes, participants, variants and provenance.
  Established conventions can drift variants (dialect formation).
  Cultural conventions are stored separately from genetic
  inheritance and individual experience; provenance records how each
  was acquired. An optional `ledger_hook` fires once when a
  convention is established — the trait-ledger design hook; the
  engine never forces ledger writes.

## Scientific caution

Statistical/sequential structure in signals is not evidence of shared
meaning. PUCP therefore exposes **receiver-side recognition
confidence** on every event, distinguishes direct semantic
interpretation from inferred emotional context, and labels
natural-language rendering as an explanatory interpretation — never a
claim that an organism literally spoke English.

## Simulation integration

`EcosystemModel(communication=True)` (or
`{interval, max_events}`) generates bounded semantic events from
behaviour/social context every `interval` ticks (default 10, max 5
events) into a model-owned engine. It is an observational layer: it
never alters behaviour, physiology or RNG streams. **OFF is
bit-identical** (Living Forest parity 11/8/106). State persists
additively via `dynamics.communication` in world persistence;
automation does not enable it unless explicitly configured.
Events carry the OSIA social-event contract fields
(`id`, `participants`, `tick`, `context`, `type`, `result`,
`provenance`) alongside the full PUCP record.

## API / Communication Observatory contract

- `GET /api/v1/communication/vocabulary`
- `GET /api/v1/communication/events?organism=&limit=` — recent events
  with sender/receivers, intent, signal, emotional context,
  interpretation, response, confidence, understood/misunderstood.
- `GET /api/v1/communication/conventions?population=`
- `GET /api/v1/communication/repertoire/{species}`
- `POST /api/v1/communication/interpret` — structured event or
  sender/receiver/intent → observer | semantic | natural rendering,
  always with confidence + disclaimer. `record: false` runs on a
  throwaway engine.

Frontend observatory (next phase): live feed from `/events`,
convention spread from `/conventions`, three display modes from
`/interpret` renderings, per-organism filtering. Signal
visualization can use `signal.parameters` (urgency, intensity,
repetitions, form token) and modalities.

## Honest limits

- Signal forms are abstract tokens, not synthesized audio/animation;
  modality parameters are simulation values.
- Learning is associative reinforcement, not a model of animal
  cognition; repertoire derivation confidence is modest outside the
  curated demo species.
- Communication does not yet feed back into behaviour selection
  (deliberate: dynamics unchanged until OSIA integration is measured).
- The API engine is process-global and in-memory; persistent-world
  conventions live in world dynamics when the sim flag is enabled.
