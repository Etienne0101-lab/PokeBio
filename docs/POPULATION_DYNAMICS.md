# Population dynamics: stall diagnosis, mortality, disease, species cap

Stephen directive 2026-12-21: world persistent/living/evolving,
population cap 500 per species built into native dynamics through
aging, death from natural causes, and disease.

## Stall diagnosis (verified live + Modal logs + state download)

- World frozen tick 3544, population 7,031 (Oddish 6,496 = 92.4%),
  last persisted run 2026-12-18 11:07 UTC.
- Automation hit its 900s Modal timeout every 15 min (~96 doomed
  runs/day, 0.5 CPU: ~12 CPU-hours/day billed for zero progress).
- Root causes, compounding:
  1. One sim step at 7,031 agents took **222s locally** (profiled):
     OSIA post_interaction 108s + ecosystem _interact 71s. Unbounded
     radius queries returned ~286 social partners/agent/tick
     (2.0M pair interactions); _interact and mate search were O(n^2).
  2. State file **280MB**: agents 115MB (avg 16KB: unbounded
     relationships, lifecycle history, personality attachments),
     dynamics.social 71MB (memories cap 32/state), pedigree 19MB.
     Load/serialize/write/commit of 280MB each run.
  3. Prior-overlay restore was O(n^2) queue scan/remove at 6,496
     conspecifics.
  4. No mortality in automation: senescence existed but was never
     enabled; biodiversity drive/access pressure (floors 0.35/0.55)
     could not offset reproduction at 23x carrying reference.

## Fixes

Performance (bounded attention is biological and computational):
- OSIA `_nearby(limit=...)`: nearest 12-16 neighbours via fine-grid
  ring search, deterministic (distance, agent order).
- Ecosystem per-tick spatial grid; _interact nearest 16; mate
  search ring-bounded. Step at 7,031: **222s -> 34s local**.
- State compaction: relationships top-32, lifecycle history last 12,
  attachments top-24, social memories top-8, development history
  last 5, care records living-only, pedigree cap 2,500, selection
  history 120. Overlay restore O(n) via id dict.
- Automation: population-adaptive steps (4/6/8/12), 1 CPU / 2GiB
  (completing beats timing out), run budget 600s inside 900s
  timeout with persistence reserve.

Native mortality (`mortality` opt-in, default off = parity;
automation ON, reversible `POKEBIO_AUTOMATION_MORTALITY=0`,
cap `POKEBIO_AUTOMATION_SPECIES_CAP=500`):
- Aging/natural death: low adult background hazard, higher juvenile,
  Gompertz senescence past species lifespan (seed-data lifespans),
  condition multiplier (energy/hydration/injury/stress).
- Disease (SIR, labelled modelled parameters): density-dependent
  transmission (prevalence x crowding vs cap) + environmental
  reservoir, recovery with waning immunity (960 ticks), disease
  mortality higher for old/young/poor-condition. Health state
  persists per agent.
- Per-species soft cap 500, emergent: above cap, density mortality
  `0.012 * (1 - cap/count)` per tick (deaths scale with excess,
  convergence exponential toward cap) + reproductive-drive pressure
  `sqrt(cap/count)` floor 0.05. **No hard cull; births never gated.**
- Phase-in ramp 192 ticks scales density/disease/senescence
  pressure: enabling on the over-cap world is a managed decline,
  not a cliff. Elapsed ticks + death stats persist in dynamics.
- Metrics: `mortality` block (cap, infected, over_cap, deaths by
  cause) in sim metrics and automation event. Seed-bank rescue
  remains for crashed founder species.

## Expected trajectory

Oddish excess (~6,000) halves roughly every 60-140 ticks once
ramped (density + disease + senescence of the old cohort);
automation steps adapt up as census falls. Biodiversity should
recover as dominance erodes; Shannon index in metrics tracks it.

## Honest limits

- Disease/mortality parameters are modelled, not measured canon.
- Bounded social attention changes OSIA dynamics at high density
  (nearest neighbours only) — deliberate, labelled.
- Compaction forgets weakest bonds/memories beyond caps.
- State remains tens of MB until census falls toward cap scale.

## Round 2 root causes (real-state profile)

Synthetic step was 34s but restored-state step was 88s+: pedigree
IBD kinship path enumeration (167 calls, 149s under profiler),
mate-candidate full scans with per-candidate IBD, social-learning
O(n^2), communication neighbour sorts, 59 shadow-sim mutation
evaluations/tick. Fixes: tabular memoised kinship (Wright-equivalent,
verified sib/parent/half-sib values), grid-bounded candidates/
neighbours, mutation-eval budget 8/tick at scale. Small populations
(<=300) keep legacy exact semantics/order — Living Forest parity
anchor 11/8/106 intact. Restored-state step: **17-19s local**;
state 280MB -> ~106MB after compaction. Pedigree tskit stats error
no longer breaks dynamics persistence.

## All 151 first-class (Stephen addendum 2026-12-21)

Coverage audit `GET /api/v1/pokemon/species-coverage`
(`backend/app/simulation/coverage.py`): **151/151** organism
profile, PPIL profile (141 generated + 10 hand-curated), chronotype,
niche profile, PUCP repertoire, HLEE affinity, analogue or explicit
no-analogue (Porygon/Mewtwo), canonical chain, seed lifespan,
model registry. Gap closed: life-history rows derived for the 141
non-benchmark species (type priors + allometric size scaling +
growth-rate maturation, labelled derived). Automation founders/
seed-bank rescue now cover all 151 species with rotating rescue
order (per-run introduction cap retained for performance);
per-species cap 500 applies to every species. Genetics, OSIA,
social learning, PUCP conventions, PPIL heredity are species-generic
engines applying to any agent.
