# OSIA — Organic Social Intelligence Architecture

Stephen's directive (2026-12-13): emotions, relationships and social
learning as one integrated system emerging from simulated experience —
not decorative AI descriptions, and not an LLM per tick. Deterministic
local core; hosted inference remains an optional interpreter.

Status: **OSIA-0..4 implemented** (foundation, emotions, personality
development, relationships, social learning/cultural transmission).
OSIA-5 communication (PUCP) is a sibling workstream; OSIA-6
Communication Observatory and OSIA-7 emergent social ecosystems are
later phases. Automation flag **default OFF**
(`POKEBIO_AUTOMATION_OSIA=0`) until Stephen flips it alongside the
Observatory, so the living world is untouched by this build.

## Architecture

`backend/app/social_intelligence/` (models + engine), integrated with
PPIL and the ecosystem sim — not a replacement for either:

- **Temperament** = PPIL kernel traits + genetic predisposition
  (never rewritten by experience).
- **Disposition** = PPIL learned tendencies; drifts slowly under
  OSIA social experience with an explainable development history.
- **Mood** = OSIA emotional state; changes rapidly, decays to a
  personality-shaped baseline, syncs back to PPIL `mood`.

Tick pipeline (extends, never replaces): environment → physiology →
**emotion → memory recall → social context → relationships** →
communication placeholder → behaviour selection (bounded OSIA utility
tilt 0.8–1.25, instincts unscaled) → interaction → **social
learning** → consolidation (groups/traditions).

Opt-in: `EcosystemModel(osia=True)` (implies `personalities=True`).
Off = bit-identical (Living Forest parity 11/8/106). The engine has
its own seeded RNG; enabling OSIA never perturbs sim draws.

## OSIA-0 Foundation

Unified `SocialEvent`: id, participants, tick, context (compartment,
distance, behaviour), type, result, provenance, seed, valence,
intensity. Capped event log (500) is the common substrate emotional
learning, relationships and communication build on.

## OSIA-1 Emotions

Valence/arousal/dominance + 17 discrete dimensions (happiness,
contentment, excitement, affection, fear, sadness, anger, anxiety,
frustration, trust, loneliness, curiosity, anticipation, surprise,
suspicion, defensiveness, confidence) + stability/recovery/
reactivity from PPIL. Causes: physiology (hunger, injury, stress,
social need), environment comfort, threat, memory recall of
recognized individuals, relationship hostility/fear, isolation.
Emotional memory carries importance/intensity/recency/repetition/
confidence; significant memories (importance ≥ 0.6) decay ~10× slower
than ordinary ones. Acceptance (tested): identical Pikachu with
different experiences develop measurably different emotional states.

## OSIA-2 Personality development

Disposition (`social_openness`, `approach_tendency`) drifts ±0.004 ×
valence per significant interaction, logged in
`development_history` (tick, cause, before/after). Temperament and
core traits are asserted unchanged in tests. Acceptance: different
profiles show different social utility tendencies under identical
conditions.

## OSIA-3 Relationships

Directional vectors (familiarity, trust, affection, respect, fear,
hostility, dependency, cooperation, competition) — reciprocity never
assumed. Non-exclusive derived types: acquaintance, friendship,
best friendship, rivalry, hostility, fear-based, mentor–student,
parent–offspring, sibling, mate bond, dependent, symbiotic.
Formation from actual proximity/social/competition/care/threat
interactions; kinship seeded from parentage. Groups form by mutual
affinity connected components (dynamic membership, highly independent
individuals stay solitary, mixed-species communities labelled).
Network export via API. Acceptance: 10 organisms develop
distinguishable asymmetric relationships; recognition is
individual-specific (remembered valence per participant).

## OSIA-4 Social learning & cultural transmission

Five mechanisms, separately modelled:

- **Facilitation** — nearby behaviour raises its likelihood
  (decaying), no new knowledge.
- **Observation** — cross-species knowledge acquisition from a
  proficient demonstrator, scaled by attention (curiosity,
  familiarity), receptivity (sociability/empathy), trust, capability.
- **Imitation** — same-species motor reproduction, higher capability.
- **Teaching** — parent/mentor instructing a juvenile/naive learner:
  double gain, energy cost to the teacher, mentor–student type.
- **Cultural transmission** — when ≥3 adopters and ≥25% prevalence, a
  tradition registers with originator/adopters/prevalence.

Knowledge is never copied: proficiency gain is bounded per exposure
and capped below the demonstrator's. Storage is separate by class —
`experience_skills` (own practice), `social_skills` (acquired, with
mechanism + demonstrator provenance), `traditions` (population
level) — and none of it writes the genome. Cultural inheritance is
not genetic inheritance. Acceptance: behaviour spreads
demonstrator → observers; teaching costs and helps; tradition forms.

## Persistence & automation

Additive `dynamics.social` in world persistence (emotions,
relationships, groups, traditions, events, stats); legacy states
load; OSIA-off states carry `null`. Automation feature-detects
`osia` and gates it behind `POKEBIO_AUTOMATION_OSIA` (default `0`).
Restore re-attaches states to agents and never breaks automation.

## API (read-only)

- `GET /api/v1/social/organisms/{id}` — emotion, relationships,
  skills, memories, development history.
- `GET /api/v1/social/network` — nodes, directional edges, groups,
  traditions, stats.
- `GET /api/v1/social/groups` — groups + traditions.
- `GET /api/v1/social/events?limit=` — recent social events + stats.

Served from the persistent world's persisted `dynamics.social`.
When absent (flag off / no state), endpoints return
`{"enabled": false, "reason": ...}` — never invented data.

## Benchmarks & demo

`backend/tests/test_osia.py` (15 tests): parity OFF, emotional
differentiation/persistence, personality consistency/development,
relationship formation/asymmetry/recognition, groups, observational
learning without copying, teaching, cultural transmission,
facilitation, persistence round-trip + legacy, seeded
reproducibility, sim integration (environments + day/night), API
honest-absent + persisted-state serving.

Demo: `backend/scripts/osia_demo.py` — Pikachu/Bulbasaur/Pidgeotto,
autonomous phase + controlled observation phase, deterministic.

## Honest limits

- Social behaviour selection is still governed by the existing
  utility economy (recover/forage dominate); OSIA tilts bounded
  preferences and builds affiliation from peaceful proximity, it
  does not script social acts.
- Group formation is affinity components, not negotiated membership;
  hierarchy/territory/coalitions are OSIA-7 territory.
- Traditions track prevalence, not convention mutation or
  inter-deme spread yet (M3 demes are the future substrate).
- Emotion/relationship values are model parameters, not canon and
  not measurements of real animals.
- Communication (PUCP) integrates at the event/context layer; this
  core does not generate or interpret signals.
