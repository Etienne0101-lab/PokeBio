# LWEE — Living World Experience Engine

Player-participation layer over the authoritative PokeBio simulation.
The player requests; the organism decides. LWEE maintains **no**
competing physiology/behaviour model and never writes simulation
state.

## Audit / reuse (Phase 0)

| Need | Existing system reused |
|---|---|
| Social cognition, relationships, learning | OSIA (`social_intelligence/`) — LWEE bond is player-specific, directional, event-traceable |
| Personality kernels | PPIL species profiles (`ppil_species_profiles.json`, evidence-derived, not canon) + deterministic individual variation |
| Communication | PUCP repertoires (`communication/repertoire.py`) — UPCP adds contextual multi-interpretation signals |
| Persistent population | Automation world state via roster sample (diverse species first); labelled benchmark fallback locally |
| Environment/weather | HLEE Living Forest + affinity (habitat validation), compartments remain authoritative |
| Physical expression | UPAAS/`Organism3DViewer` semantic states mapped from outcomes |
| Moves | MoveForge unchanged; LWEE interactions are social, not battles |
| AI | Dedicated Gemini `GAME_ENGINE_API` (separate key), same OpenAI-compatible pattern as HLEE/P3DES |

Missing capabilities built here: player session/presence, interaction
request engine, companion bonding, LWEE memory/journal, autonomous
initiative proposals, habitat-modification validation, control UI.

## Interaction engine

13 actions (greet…offer_enrichment). Deterministic score from
physiology (sleep protected, hunger→feed, energy demand), PPIL
personality, affect model, bond trust/comfort, distance, weather, and
recent memory valence; seeded jitter. Outcomes: accept / decline /
ignore / delay / modify (counter-offer) / misinterpret (low-familiarity
communication) / independent_response. Boundary respect: a gentle
follow-up after refusal measurably builds trust/respect.

Bonding: 8 dimensions, 7 milestones, quality/context/personality
weighted — never raw interaction counts; every change traces to an
event id in history. Memories are salience-gated with exponential
decay (effective salience on read) and influence later scores.
Journal discoveries require an evidence event id; nothing fabricated.
Habitat modifications pass ecological (affinity) validation and are
recorded as proposals — HLEE/compartments stay authoritative.

Affect (valence/arousal/fear/curiosity/…) is a behavioural model,
**not** evidence of subjective consciousness. Canonical vs
interpreted vs speculative distinctions from PPIL/HLEE/MoveForge are
preserved; learned LWEE state is separate from genetics.

## GAME_ENGINE_API assistant

Gemini via OpenAI-compatible endpoint, routine
`gemini-3-flash-preview`, complex `gemini-3-pro-preview`, 404-only
fallback chain, `GAME_ENGINE_API_BASE/MODEL(_COMPLEX)` overrides.
Event-triggered only (`POST /living-world/ai-propose`), daily budget
50, response cache, schema-validated `{tone, suggested_action,
rationale}` proposals, **never direct state mutation**. Status reports
configured + env name only. Fully functional deterministic fallback
with AI disabled/absent.

Secret: Modal secret object `GAME_ENGINE_API` containing variable
`GAME_ENGINE_API` = Gemini key, attached deploy-safely via per-secret
flag `POKEBIO_GAME_ENGINE_SECRET_PRESENT` (absent = labelled fallback,
no crash-loop). GitHub project secrets do not reach Modal.

## API

`/api/v1/living-world/status|roster|session|interact|companions/{id}|journal|initiative|habitat|ai-propose`
plus `/api/v1/companions/{id}` and `/api/v1/discoveries` aliases.
Persistence: `$POKEBIO_STATE_DIR/living_world/state.json` (Volume),
capped collections. Frontend: `/living-world`.

## Honest partials

Roster is a diverse sample of the persistent population, not a
first-person world; player presence is session/biome-level (no avatar
locomotion yet); initiative is proposal generation with cooldown, not
yet driving persistent-world behaviour; habitat mods are validated
proposals, not yet applied to HLEE terrain; memory is LWEE-local
(social/episodic) alongside PPIL/OSIA memory, not merged into it;
animation is UPAAS semantic states, not per-interaction authored clips.
