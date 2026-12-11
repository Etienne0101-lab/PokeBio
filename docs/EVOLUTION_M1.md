# POKÉBIO Evolutionary Intelligence — Milestone 1: Reproduction and Breeding

**Breeding is not scripted.** Milestone 1 is the first of three
Evolutionary Intelligence milestones, and it is deliberately the
smallest: it adds reproduction, development, and parental care on
top of the v1.1 autopoietic infrastructure — not beside it.

## What Milestone 1 is (and is not)

| In M1 | NOT in M1 (Milestones 2/3) |
|---|---|
| Reproductive compatibility engine | Synthetic genome / loci |
| Utility-driven autonomous mate selection | Allele-frequency tracking |
| Reproductive cycles / fertility windows | FST / divergence metrics |
| Fertilization → embryonic → incubation → hatching | Speciation |
| Juvenile → subadult → adult → senescent development | Emergent-variant generation |
| Nesting, feeding, protection, social learning | Pedigree explorer (beyond lineage) |
| Canonical breeding data (PokéAPI) + versioned rules registry | Population-genetics engines (SLiM etc.) |

## Architecture: a sibling that depends on Autopoiesis

```
backend/app/evolution/            (new, M1)
  models.py          descriptors, compatibility / mate / development / care records
  seed_data.py       curated reference rows for the 10 benchmark species
  canonical.py       PokéAPI breeding endpoints + versioned rules registry
  data/canonical_breeding_rules.json
  reproduction.py    compatibility engine, mate selection, inherit_params
  development.py     stage machine + stage-scaled physiology
  parental_care.py   nesting, feeding, protection, social learning
  evolution_api.py   router under /api/v1/evolution/
        │ depends on (imports, never duplicates)
        ▼
backend/app/autopoiesis/          (v1.1, unchanged)
  lifecycle.py       reproduce guard (the ONLY trigger for breeding)
  lineage.py         recombination + provenance (rollback / fork)
  selection.py       shadow-sim evaluation (reused by nothing in M1,
                     but the same "measured, never asserted" rule applies)
```

## The breeding pipeline

Breeding runs only from the autopoiesis reproduce phase guard
(mature, energy > 0.7, reproductive drive > 0.5, 50-tick cooldown).
Inside the simulation it is:

```
reproduce guard fires
  → autonomous mate-seeking: ready adults move toward the nearest
    mature conspecific (same speed budget as wandering; only the
    direction is purposeful)
  → mate selection: highest utility wins
        U = Need × Relevance × Opportunity × Preference × Context
            − Cost − Risk        (spec §9.2, same formula as behavior)
  → compatibility check (species / egg group / Ditto / genderless /
    maturity / health / thermal environment / lineage)
  → fertilization: recombined policy genome (v1.1 lineage) +
    recombined physiology parameters + 1–2 seeded mutations
  → embryo at a nest site (incubation ticks from the seed row)
  → hatching → juvenile (stage-scaled physiology)
  → parental care (feeding / protection / social learning)
  → subadult → adult (reproductive maturity)
```

No pairing is ever forced: no viable mate, or a failed
compatibility check, means no offspring and a recorded
`pairing_failed` event. A failed courtship still spends the
reproduction cooldown, so runs do not drown in retry events.

The user-initiated `POST /evolution/breed` endpoint is an override
that passes through the *same* guards — it returns 422 for an
incompatible or immature pairing. It can never force one.

## Compatibility rules

Hard blocks (any one makes a pairing incompatible, with the reason
named in the response):

- Egg-group mismatch (canonical game fact; same species always shares).
- Ditto with Ditto (canonical); Ditto with a baby Pokémon (canonical).
- Genderless organism without a Ditto partner (canonical).
- Same sex under sexual reproduction.
- Immaturity (age below the species' maturation threshold).
- Energy below 0.5 or injury above 0.5 (physiology guards).
- Reproductive drive below 0.5 (not in a fertility window).
- Same lineage (direct parent/offspring pairing).
- Thermal environments too far apart for a shared breeding site.

Score reductions (not blocks): very low genome distance (inbreeding
risk flagged), unknown sex, low shelter (nesting risk).

Mating systems are distinct models, not labels: monogamy (1 partner,
pair bond), polygyny / polyandry (up to 5), promiscuity (up to 10),
asexual, hermaphroditic, sequential hermaphroditism, parthenogenesis
(no partner; offspring = parent genome + mutations). The seed row
per species names its system.

## Development stages

`fertilization → embryonic (10 ticks) → incubation (species
incubation_ticks) → hatching → juvenile → subadult (10 ticks) →
adult → senescent (last 10% of lifespan)`.

Stage scaling is a **multiplier on the physiology engine's
parameters and state** — never a special-case code path in behavior
or simulation:

| Stage | max speed | basal cost | temp tolerance | recovery |
|---|---|---|---|---|
| embryonic / incubation | 0 | 0.5× | 0.4× | 0.5× |
| hatching | 0.1× | 1.2× | 0.5× | 0.6× |
| juvenile | 0.35× | 1.4× | 0.6× | 0.7× |
| subadult | 0.7× | 1.15× | 0.85× | 0.9× |
| adult | 1.0× | 1.0× | 1.0× | 1.0× |
| senescent | 0.6× | 1.2× | 0.8× | 0.5× |

Eggs and embryos do not move, interact, or forage; they rest at the
nest on minimal physiology. A juvenile starts at energy 0.6, hunger
0.5, social need 0.7, reproductive drive 0.0 — and its drive does
not build until adulthood, so juveniles can never enter the
reproduce guard. This fixes the v1.1 honest limit (juveniles spawned
at adult physiology).

## Parental care

- **Nesting:** site selected from WorldForge shelter zones when
  available, else the habitat's shelter level.
- **Feeding:** energy transferred parent → juvenile (the parent pays
  the same amount; energy is conserved, never created), only when
  the parent is near, has energy to spare, and the juvenile is hungry.
- **Protection:** a nearby parent lowers juvenile stress.
- **Social learning:** the juvenile observes the parent's behavior
  and gains a *learned* preference weight for it. Learned weights
  live in the care record, decay every tick, are never inherited,
  and only ever adjust a behavior preference by up to 0.2 — they are
  not the genome, and the two are never conflated.

## Inheritance (M1 scope)

Offspring inherit two things, both recombined from the parents with
seeded jitter:

1. **Policy genome** (v1.1 `lineage.recombine` + 1–2 seeded mutations)
   — behavioral policy, versioned with provenance.
2. **Physiology parameters** (`reproduction.inherit_params`) — each
   parameter is the parental average ±5%, clamped. This is what makes
   inherited traits load-bearing: a high-thermal-tolerance pairing
   produces offspring that measurably thermoregulate better.

This is *not* a synthetic genome — there are no loci, no alleles, no
Mendelian machinery. That is Milestone 2.

## Canonical vs biological separation

- **Canonical (`canonical_fictional_data`):** PokéAPI
  `pokemon-species` (gender ratio, egg groups, hatch counter, baby
  status, growth rate), `egg-group`, `gender`, `evolution-chain`,
  plus the versioned rules registry
  (`data/canonical_breeding_rules.json`, generation-tagged, with
  source citations) for Ditto, egg moves, ability / nature
  inheritance, IV-like variation, incubation, and baby restrictions.
  Individual evolution (Pikachu → Raichu) stays in this layer: it is
  a canonical game transformation, not Darwinian evolution.
- **Biological interpretation (`direct` / `functional` /
  `speculative`):** compatibility scoring, mating systems,
  development stages, parental care, and all seed-data rows.
- **Seed data provenance:** maturation / lifespan magnitudes reference
  AnAge lifespan scaling; clutch / nesting / care for the flying
  benchmark reference BIRDBASE; foraging context references
  EltonTraits / AVONET. Every row carries its sources. NestWatch
  (CC BY-NC) is **not used**. These are reference values for the
  analytical model, not measured Pokémon biology.

## Architectural mitigations (how M1 protects native behavior)

1. **No scripted breeding.** Mate selection runs inside the sim
   (utility + personality + physiology); the API/UI override passes
   the same guards and cannot force a pairing.
2. **Reproduction stays inside the lifecycle.** Breeding triggers
   only through the autopoiesis reproduce guard — no external
   scheduler, cron, or UI timer; no new parallel simulation loop.
3. **Offspring behavior emerges.** Juveniles get inherited physiology
   + personality from lineage recombination and learn tendencies via
   parental care; no parent behavior tree is ever cloned, and no
   juvenile behavior is hard-coded.
4. **Development acts through the physiology engine.** Stage scaling
   is a multiplier on physiology state/params, not special-case code
   in behavior or simulation.
5. **AI never decides pairings or per-tick behavior.** Compatibility
   and inheritance are deterministic rules + seeded RNG; an AI
   proposer, if used, only suggests through the existing validation
   pipeline.
6. **Provenance and caps preserved.** Canonical / biological /
   speculative labels on every new datum; population cap (2×),
   reproduction cooldown (50 ticks), and mutation budget (5) are
   unchanged; every birth keeps lineage provenance and records its seed.
7. **Determinism.** Seeded RNG throughout; same seed + config ⇒
   identical results (verified by test).

## API (`/api/v1/evolution`)

| Endpoint | What it does |
|---|---|
| `GET /evolution` | Module info, workspaces, caps, safety statement |
| `GET /evolution/breeding-rules` | Versioned canonical rules registry |
| `GET /evolution/seed-data` | Curated reference rows (10 species) |
| `GET /evolution/canonical/{species}` | PokéAPI breeding record (seed fallback offline) |
| `GET /evolution/canonical/{species}/evolution-chain` | Canonical evolution chain |
| `POST /evolution/compatibility` | Two descriptors → compatible + reasons |
| `POST /evolution/mate-selection` | Autonomous selection for one seeker |
| `POST /evolution/breed` | Full pipeline via the guards (422 if blocked) |
| `GET /evolution/offspring/{id}/development` | Stage + stage-scaled physiology |
| `POST /evolution/offspring/{id}/advance` | Advance development N ticks |
| `GET /evolution/parental-care/{id}` | Care record + learned weights |
| `POST /evolution/simulations/living-forest` | Forest run, evolution on |

## Frontend

`frontend/src/pages/EvolutionLab.tsx` (`/evolution`, 17th module):
**Breeding Laboratory** (pick two organisms, compatibility + reasons,
predicted offspring trait ranges, breed via the guards) and
**Offspring Development** (incubation / hatching / juvenile /
maturation timeline with live stage-scaled physiology), plus a
Living Forest autonomous-breeding run. Every number comes from the
API — no random walks, no mock generator.

## Measured reference runs

Living Forest population (48 agents, 6 species), 200 steps, seed 42,
evolution on (2D model): **10 autonomous pairings, 9 hatchings,
5 maturations, 143 care feedings**, deterministic on re-run.
WorldForge Living Forest (200 steps, seed 42, evolution on):
**17 pairings, 17 juveniles** in the render state (with
`development_stage` and `sex` per agent).

Decisive experiment (`test_decisive_thermal_tolerance_inheritance`,
measured live): offspring of high-tolerance parents
(temp_tolerance 20) vs low-tolerance parents (8), 20 ticks at 0 °C,
no intake, activity 0.3 — high-tolerance energy **0.297 vs 0.269**,
thermal stress **0.241 vs 0.611**. Inherited traits measurably
change performance.

## Honest limits

- Shadow sims still use the 2D ecosystem model, not the nav-aware
  WorldForge sim (same caveat as v1.1).
- No live LLM was called; the module works with AI fully disabled.
- The in-memory registries (development, care, breeding events)
  reset on server restart (same pattern as v1.0/v1.1).
- Mate convergence is density-dependent: sparse populations pair
  rarely (12 agents, 200 steps: 0 pairings before mate-seeking was
  added; mate-seeking movement fixed this at 300 steps). Pairing
  failures are recorded, not hidden.
- Sex ratios in the seed rows are reference values (PokéAPI
  `gender_rate` is null in the current seed file); the assignment is
  seeded and deterministic, but the ratios themselves are
  speculative.
- Docker Compose not validated (no Docker in this environment).
