# POKÉBIO v1.1 — Autopoiesis: Native Autonomous Behavioral Manifestation

**The organism maintains, modifies, and reproduces itself.**
Physiology drives behavior; behavior drives interactions; interactions
drive ecological outcomes — and now the behavioral architecture itself
is alive: it mutates, is selected for, and is inherited.

## What it is (and what it is not)

Autopoiesis adopts the *concept* of the supplied v0
`autopoietic-organism` demo — a 7-phase lifecycle (initialize, grow,
mature, mutate, reproduce, dormancy, recycle) — and re-implements it as
real, measured machinery. It does **not** adopt the demo's
implementation:

| v0 demo | v1.1 Autopoiesis |
|---|---|
| Phases cycle on a 3-second timer | Phases are **guards on physiology state** — a phase is a reading of the organism's condition |
| `exec()` of LLM-generated code in a folder called "sandbox" | **No code generation, no exec/eval anywhere.** Mutations are JSON patches to a policy genome |
| Base64-obfuscated copies as "reproduction" | Recombination + seeded mutation, versioned lineage with provenance |
| Random-walk stats, 80% fake success rate | Every count is **measured**: shadow-sim fitness, real adoption/rejection |
| Hardcoded OpenAI key, deprecated SDK | No keys in code; AI via the existing provider interface, structured output only, opt-in |

## The seven phases

Phases are evaluated every tick by `backend/app/autopoiesis/lifecycle.py`
(`evaluate_transition`, a pure function — no RNG, no I/O). Priority is
fixed: recycle > dormancy > reproduce > mutate > grow > mature.

| Phase | Guard | Effect |
|---|---|---|
| `initialize` | age 0 | Organism instantiated with a baseline policy genome and a lineage |
| `grow` | age < 40 ticks | Development; capabilities expand with age |
| `mature` | age ≥ 40, no other guard | Stable adult operation (the v1.0 behavior system) |
| `mutate` | age ≥ 40, age % 25 == 0, mutation budget left | One mutation proposed + evaluated in a shadow sim (see below) |
| `reproduce` | age ≥ 40, energy > 0.7, reproductive drive > 0.5, cooldown 50 ticks | One offspring with a recombined genome; drive resets |
| `dormancy` | energy < 0.25 **and** fatigue > 0.6 (exit: energy > 0.55, fatigue < 0.4) | Activity 0, resting recovery, no movement/interaction — energy is conserved, not created |
| `recycle` | energy ≤ 0 or injury ≥ 1 | Biomass (`weight_kg × 0.6 × (0.3 + 0.7·energy)`) returns to the nutrient pool and boosts food intake |

Reproductive drive builds 6× faster while energy > 0.7, so
reproduction is surplus-gated, not clock-gated.

## Policy genome

`PolicyGenome` is the mutable behavioral policy (data, never code):

- `utility_weights`: per-behavior multiplier on the behavior rule's
  preference (0.5–2.0; 1.0 = species baseline)
- `behavior_costs`: per-behavior additive cost delta (−0.05…+0.05)
- `personality`: overrides for Personality traits (0–1)

When genome effects are on, behavior selection uses **state-driven
needs** (`mutation_engine.state_driven_rules`): a rule's need comes from
live physiology (hunger drives `seek_food`, fatigue drives
`recover_energy`, …) instead of the v1.0 static values, and intake is
gated on actually performing the behavior — so a genome change can
change what the organism does, and selection can measure it.

## Selection: the shadow simulation

`selection.evaluate_mutation` runs two identical, seeded, small
ecosystems (4 agents, 60 steps) — control genome vs mutated genome —
and compares measured fitness:

```
fitness = 0.40·survival + 0.30·energy_balance
        + 0.20·foraging_efficiency + 0.10·reproductive_drive
```

Adoption requires `fitness(mutant) > fitness(control) + 0.01`. A tie or
regression is a **rejection, logged with the measured numbers**.
Verdicts are cached on (species, genome, patch, steps, seed) — the
verdict is a pure function of those inputs. Deterministic: same seed,
same verdict.

Measured on the reference run (Pikachu, seed 42, 60 steps): a
`seek_food +0.25` mutation improves fitness **+0.0227** (adopted);
a `seek_food −0.50` mutation collapses it **−0.6779** (rejected,
all four shadow agents starve).

## Lineage

Every organism carries `lineage_id`, a parent pointer, and a mutation
log. Offspring inherit `recombine(parent, parent)` plus 1–2 seeded
mutations. Every adopted mutation stores the genome snapshot it came
from, so a lineage can be **rolled back** to any adopted mutation
(history is never rewritten — the live genome moves, the audit stays),
and **forked** to explore a different branch. API: `GET .../lineage`,
`POST .../lineage/rollback`, `POST .../lineage/fork`.

## Safety rules (non-negotiable)

1. **No exec/eval of generated code.** Mutations are JSON patches.
2. **No API keys or credentials in code.** The AI provider is the
   existing opt-in interface; with AI disabled the rule-based proposer
   runs the same pipeline.
3. **AI never controls per-tick behavior.** Mutations are proposed,
   evaluated, and adopted only at lifecycle boundaries.
4. **Deterministic.** Seeded RNG for mutations and shadow sims; same
   seed + config ⇒ identical results (verified by test).
5. **Hard caps.** 5 mutations per organism, reproduction cooldown 50
   ticks, population capped at 2× initial.
6. **Provenance.** Every adopted mutation keeps its source, patch,
   fitness numbers, and `speculative` classification until validated;
   the 5-category plausibility scorer (§16) is re-run on the patched
   profile and recorded.
7. **Works with AI disabled.** Rule-based proposer + local shadow
   evaluation need no provider at all.

## Wiring

- `backend/app/simulation/ecosystem.py` — `EcosystemModel(..., autopoiesis=False)`:
  opt-in lifecycle (default off; v1.0 runs are byte-identical).
  `genome_effects=True` enables only the genome/state-driven behavior
  coupling (used by shadow sims).
- `backend/app/simulation/world_sync.py` — `run_world_simulation(..., autopoiesis=False)`:
  lifecycle in the Living Forest; dormant agents rest in place,
  `lifecycle_phase` surfaces in the render state (the renderer displays
  it; it never decides behavior).
- `backend/app/worldforge/world_api.py` — `POST /worlds/{id}/simulate`
  accepts `"autopoiesis": true`. The drought experiment is unchanged
  (published numbers still reproduce exactly).
- `backend/app/autopoiesis/autopoiesis_api.py` — router under
  `/api/v1/autopoiesis/` (see API below).
- `frontend/src/pages/AutopoiesisStudio.tsx` — 16th module, route
  `/autopoiesis`: Lifecycle, Mutation Lab, Lineage, Analytics panels.
  Every number comes from the API.

## API (`/api/v1/autopoiesis`)

| Endpoint | What it does |
|---|---|
| `GET /autopoiesis` | Module info, caps, safety statement, stats |
| `GET /autopoiesis/stats` | Real measured counts |
| `POST /autopoiesis/organisms` | Create a tracked organism (`{species, seed}`) |
| `GET /autopoiesis/organisms/{id}` | Organism + lifecycle + genome |
| `GET /autopoiesis/organisms/{id}/lifecycle` | Same as above (alias) |
| `POST /autopoiesis/organisms/{id}/tick` | Advance N ticks (`{steps, physiology?}`) |
| `POST /autopoiesis/organisms/{id}/mutations/propose` | Propose (`{source: rule_based\|ai}`) |
| `POST /autopoiesis/organisms/{id}/mutations/{mid}/evaluate` | Shadow-sim verdict; adopts or rejects |
| `GET /autopoiesis/organisms/{id}/lineage` | Lineage graph (founder → this lineage) |
| `POST /autopoiesis/organisms/{id}/lineage/rollback` | Restore pre-mutation genome |
| `POST /autopoiesis/organisms/{id}/lineage/fork` | Fork the lineage |
| `POST /autopoiesis/organisms/{id}/reproduce` | Offspring with inherited genome |
| `POST /autopoiesis/organisms/{id}/dormancy` | `{action: enter\|exit}` |
| `POST /autopoiesis/organisms/{id}/recycle` | Biomass return |
| `POST /autopoiesis/simulations/living-forest` | Living Forest population, autopoiesis on |

## Measured reference run

Living Forest population (48 agents, 6 species), temperate forest,
120 steps, seed 42, autopoiesis on — measured live:

| Metric | Value |
|---|---|
| Phase transitions | 410 |
| Mutations proposed / adopted / rejected | 100 / 5 / 95 |
| Offspring produced | 35 (population 48 → 69, under the 2× cap) |
| Recycled biomass / nutrient pool | 10.835 kg |
| Final phases | 62 mature, 7 grow, 14 recycle |
| Determinism | identical stats on re-run, same seed |

Dormancy did not fire in this benign run (energy stays high, fatigue
stays ~0) — it is covered by guard tests with crafted exhausted
states, and fires naturally in harsher habitats. Pikachu remains the
most fragile species (same finding as WorldForge).

## Honest limits

- Shadow sims use the 2D ecosystem model, not the nav-aware WorldForge
  sim — fitness is measured in a simpler world than the Living Forest.
  The world-level runs use the same selection code, so the verdict
  mechanism is identical, but the fitness numbers are not
  WorldForge-native.
- The AI proposer falls back to the rule-based proposer when no live
  LLM is configured (same as v1.0's AI assistant: structured local
  reasoning by default). No live LLM call was made or tested here.
- Reproduction in the 2D model spawns juveniles at adult physiology
  (no juvenile growth stage yet) — growth staging is a follow-up.
- The in-memory organism/lineage registry resets on server restart
  (same pattern as v1.0 simulation runs); persistence is a follow-up.
