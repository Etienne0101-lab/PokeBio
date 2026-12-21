# Project MoveForge — Move Intelligence, Biological Action & 3D Animation Engine

Built 2026-12-21 on Stephen's directive. Not a battle simulator: organisms
autonomously execute canonical abilities as biologically modelled actions.
Physiology drives behavior; behavior drives interactions; interactions
drive ecological outcomes.

## Phase 1 audit — integration points (no duplicates)

| Existing system | MoveForge reuse |
|---|---|
| `backend/data/pokeapi_cache.db` + `services/pokeapi_client.py` | Learnsets for all 151 already cached; ingestion reads it |
| `simulation/ecosystem.py` physiology state (energy/hydration/fatigue 0..1) | Cost model writes the same variables — no competing energy system |
| UPAAS procedural animation + `AnimationController` SemanticState | Move animation maps onto existing states/phases; shipped clips play where present |
| `Organism3DViewer` (contextState) + model registry | Execution renders in the existing viewer; models URL-only |
| HLEE weather/affinity vocabulary | Planner weather affinity + cost environment modifiers |
| PPIL personality traits | Planner personality inputs (curiosity/aggression/caution) |
| Behaviour utility selection | Planner mirrors its shape: physiology gate → intent/context ranking |
| P3DES / RSI / PAI | Untouched; MoveForge proposals can feed PAI later |

Preserved untouched: canonical data, physiology, behaviour trees, utility
selection, WorldForge, autopoiesis, breeding/genetics, evolution/
speciation, deterministic simulation (planner is seed-deterministic).

## Phase 2 — move pools (all 151 queryable)

`backend/scripts/build_moveforge_data.py` builds `backend/data/moveforge.json`
(1.79 MB): 151 species, **594 distinct moves** (164 Gen I-introduced),
generation-specific learnsets preserved per version-group with method +
level. Filters: scope `gen1` / `gen1-moves` / `later` / `all`, generation,
method, type, category, max level. Re-running refreshes keyed by id —
no duplicates. Provenance: PokéAPI (software BSD-3-Clause); Pokémon IP is
Nintendo/Creatures/GAME FREAK — factual reference data only, no assets.

## Phase 3 — move intelligence

`interpreter.py`: mechanics classification (physical/projectile/discharge/
emission/defensive/evasive/grappling/restraining/environmental/locomotion/
sensory/healing/status/signaling/transformation), biological mechanism
with labelled evidence class (`evidence_supported_analogy` 441 moves,
`speculative` 153 — e.g. Hyper Beam, Psychic/Ghost/Dragon emissions;
never presented as fact), curated readings for Thunderbolt, Vine Whip,
Water Gun, Hyper Beam, Dig, Sleep Powder, etc.

`effects.py`: physiological cost in existing state units — energy,
fatigue, hydration, thermal load, oxygen demand, muscular strain,
specialized-organ expenditure (electric organ, fuel gland, fluid
reservoir…), recovery time. STAB discount (specialized anatomy cheaper),
environment modifiers (rain eases water/electric, fights fire; sun
subsidizes fire/grass…). Exhaustion refuses execution (409) unless forced.

`planner.py`: autonomous context-sensitive selection — affordability gate,
intent→mechanics match, weather/type affinity, fatigue/dehydration
penalties, low-energy recovery priority, personality tilts, deterministic
seed jitter, human-readable reasons + ranked alternatives.

## Phase 4 — 3D models & animation (IP-safe)

Models stay **URL-only runtime loads** from the existing registry; nothing
downloaded, bundled or redistributed. No fan/ripped assets integrated.
External asset-provider interface = the existing model registry manifest
(asset id, species, format, animation availability, creator, source URL,
licence fields already carried there); users may point it at legally
obtained assets without touching the MIT repo.

Animation: every move maps to a SemanticState with anticipation →
execution → follow-through → recovery phases (recharge moves hold
recovering posture), expression, and a visual effect spec
(beam/stream/projectile/aura/healing_glow/wave/ground_shock/status_cloud/
melee_lunge, type colour, intensity, particle count) rendered by
`frontend/src/moveforge/MoveEffectOverlay.tsx` over the viewer.

## API — `/api/v1/moveforge/*`

- `GET status` · `GET species` · `GET species/{s}/moves` (filters,
  `interpreted=true`) · `GET moves` · `GET moves/{name}` (+ learners)
- `POST plan` — autonomous choice from context
- `POST execute` — validated execution vs supplied physiology state
  (422 cannot learn, 409 exhausted); persistent world untouched
- `GET validate` — coverage/interpretation checks

Frontend: `/moveforge` — species picker, pool filters, execute in 3D
viewer with effect overlay + physiology bars/cost readout, autonomous
demo (intent + weather), interpretation panel with evidence class.

## Honest limits

- Costs/affinities are modelled parameters, not canon or measured biology.
- Effect overlay is 2D canvas over the 3D viewer, not in-scene 3D
  projectiles/particles yet; organism motion is UPAAS procedural + shipped
  clips, not per-move authored clips.
- Execution is against supplied state, not yet wired into the persistent
  world's behaviour loop or OSIA social consequences.
- Move data is PokéAPI's current view (incl. later-gen learnsets);
  Gen I scope is a filter, not a separate historical dataset.
