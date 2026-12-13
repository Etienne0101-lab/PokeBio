# POKÉBIO Evolutionary Intelligence — Milestone 3: Evolution and Speciation
## BUILT 2026-12-11 · PUSHED `aa03b6d3` · 2 red science gates carried knowingly

**Status (reconciled 2026-12-13):** BUILT and **pushed to GitHub `main`**
(commit `aa03b6d3`, 37 files), knowingly carrying two red pre-registered
science-gate tests — G-M3-4 (migration control also crosses the speciation
threshold; migration 0.004 too weak vs drift at Ne ≈ 10) and G-M3-0
(RECOV heritability slope below the permutation null; mechanism
unidentified). They are gate failures, not regressions, and stay red until
an M3 v2 fix-on-principle pass — thresholds are never tuned to pass. Full
reconciliation: [ARCHITECTURE.md](ARCHITECTURE.md#evolution-m3--status-reconciliation-2026-12-13).
The original build-time status line ("local commit pending; not pushed")
described the moment of writing and is superseded.

**One-line summary:** M1 proved reproduction works and inherited
physiology changes performance. M2 proved inheritance is traceable —
8 diploid loci, Mendelian segregation (χ²=2.04, p=0.36), controlled
heritabilities 0.46–0.61. M3 answers the population question: given
that inheritance, how do allele frequencies move across generations
under selection, drift, migration and bottlenecks — and when does a
diverging population stop being the same population? Answer, measured:
frequencies move (FST crosses the pre-registered diverging threshold
for 3+ consecutive generations in a 6000-step split run), selection
response tracks the breeder's equation at 58% of generation steps
within ±1 SE (see G-M3-1), and the cold deme of the split experiment
goes extinct at generation ~15 — divergence is real, and so is the
ecological limit on how long a marginal deme lasts.

## What M3 is (and is not)

| In M3 | NOT in M3 |
|---|---|
| Population-genetics statistics from recorded pedigrees: allele-frequency trajectories, FST, drift, gene flow, bottlenecks | Any claim about real Pokémon genetics — founder frequencies stay seed values with provenance, as in M2 |
| Measured selection response: breeder's equation predicted vs realised, per locus, per deme | Artificial culling or scripted breeding for traits — selection emerges from the existing survival / reproduction guards, never from a cull list |
| Divergence and speciation thresholds, stated in advance and falsifiable | Canonical evolution (Pikachu → Raichu) — that stays in the canonical layer (`docs/CANONICAL_EVOLUTION.md`); M3 speciation is population divergence, not a game transformation |
| Emergent-variant generation: novel allele effects introduced only through the gated, bounded mutation path | New physiology variables — every M3 effect still maps onto an existing `PhysiologyParams` / `Personality` field, as in M2 |
| 2D demes by habitat zone, migration matrix measured from actual movements | A second simulation loop — population statistics are computed from the same runs M1/M2 already produce |

## Architecture: a sibling that depends on genetics, never the reverse

```
backend/app/population/            (new, M3)
  models.py          Deme, MigrationMatrix, AlleleFrequencySeries,
                     SelectionResponse, DivergenceReport,
                     EnergyTraitSelectionReport, VariantRecord
  frequencies.py     allele counts from the tskit pedigree, per deme
                     per generation (no second pedigree table)
  selection.py       selection differential S, breeder's-equation
                     prediction R = h²·S, realised response, per locus;
                     G-M3-0 energy-trait measurement + permutation null
  drift.py           Wright–Fisher expectation, effective size Ne
                     from pedigree variance, drift replicates,
                     bottleneck before/after
  geneflow.py        migration matrix, FST (Weir–Cockerham style,
                     computed from recorded genotypes, never assumed),
                     migration replicate harness, Spearman
  divergence.py      reproductive-isolation index, hybrid-compatibility
                     decay, speciation-threshold evaluation
  variants.py        emergent-variant path (bounded, +-20%, budget 5)
  runs.py            PopulationRunConfig / run_population — the
                     experiment harness (deterministic, pedigree
                     cleared first; senescence opt-in)
  population_api.py  router under /api/v1/population/
        │ depends on (imports, never duplicates)
        ▼
backend/app/genetics/              (M2, unchanged except the
                                    generation-depth fix, below)
backend/app/evolution/             (M1, unchanged)
backend/app/autopoiesis/           (v1.1, unchanged — lifecycle guards
                                    remain the ONLY trigger for breeding)
```

**GPL engines stay outside the core**, exactly as with HunyuanWorld
and M2: SLiM, fwdpy11, msprime and simuPOP remain optional external
services behind the provider interface, never imported by
`backend/app/population/` or `backend/app/canonical_evolution/` (a
test scans both modules for those names, as in M2). tskit (MIT) stays
the in-core ancestry store; tstrait (MIT) stays test-only.

## Changes to existing code (all additive or bug fixes)

- **Generation depth fix (critical, found by the M3 pilot):**
  pedigree generation was hardcoded to `1` in
  `_handle_reproduce_evo` (three places), so no run ever passed
  generation 1. Now `child_generation = max(parent generations from
  PEDIGREE, default 0) + 1`. No M1/M2 test asserts the sim's birth
  generation is 1; heritability regresses on parent links, not
  generation number.
- **`Allele.effect_override`** (genetics/models.py): the M3 variant
  path; dropped if the symbol is flipped by a locus mutation.
  `segregate` / `clone_genotype` carry it through.
- **`BirthRecord.deme`**: deme born in; frequencies are computed
  from genotypes only, so a canonical evolution cannot change a
  frequency (tested).
- **`Agent.deme`** + per-agent habitat (`_zone_for`, `_deme_for`,
  `_temperature_for`, `_habitat_for`, `_update_deme`): a deme's
  climate is what its agents experience; migration is a recorded
  deme change, measurement only.
- **Senescence (M3, opt-in, default off):** adults die at the M1
  seed-data `lifespan_ticks` for their species (caterpie 600,
  pikachu 3000; AnAge-referenced) and recycle. Genotype-blind
  demographic turnover — applies equally to every genotype, never
  selects, never culls by fitness. Without it a benign forest
  saturates at the 2× population cap and breeding freezes (the
  6000-step pilot without senescence was byte-identical to the
  2000-step run: max_gen 2, births 32). With it, the same run
  reaches generation 26. Wired through `PopulationRunConfig.
  senescence`.
- **Cross-process determinism fix (from the M2 gate-fix pass,
  carried into M3):** v1.1's `lineage.recombine` iterated a set of
  keys while drawing seeded jitter — different trajectories across
  processes. Fixed by sorting keys; 600-step forest byte-identical
  across processes/hash seeds.

## The six components, measured

### 1. Selection response — the breeder's equation, measured both sides

For each locus, each deme, each generation: S = (mean trait of actual
parents) − (mean trait of the population), R = h²·S with the *measured*
h² (controlled-cross value where the forest value is attenuated, both
shown), realised R = offspring mean − parent-population mean. See
G-M3-1 for the verdict.

### 2. Drift, effective size, and bottlenecks

Ne is measured from the pedigree (Crow–Kimura from variance in
offspring counts), never set. Wright–Fisher variance p(1−p)/2Ne is
the expectation; drift replicates use the real segregation. See
G-M3-2.

### 3. Gene flow and FST

FST is Weir–Cockerham (WC84 a/(a+b+c)) from recorded genotypes.
Anchors verified live: opposite-fixed demes → 1.0; identical
frequencies → 0.0. The migration matrix is measured from actual
movement events. See G-M3-3.

### 4. Divergence and speciation thresholds (pre-registered)

A deme pair is **diverging** when FST > 0.15 at ≥ 4/8 loci for 3
consecutive generations (the longest run anywhere in the history —
the threshold says "for 3 consecutive generations", not "for the
last 3"; a mid-run crossing that later collapses because a deme
went extinct still crossed, and the trailing run is reported
separately so the collapse stays visible). **Reproductively
isolated** when the M1 compatibility engine blocks ≥ 50% of sampled
cross-deme pairs. A **speciation candidate** when both hold.
Crossing a threshold raises a candidate report ONLY — never
auto-applies a new species, never changes any organism's species,
never enters a canonical chain. Hybrid compatibility is measured
with physiology held at breeding-ready values (energy 0.8, drive
0.8, mature, injury 0), so the score isolates deme-driven barriers;
the mechanism is named (thermal mismatch vs genomic). See G-M3-4.

**Correction made during the build:** the first version of
`divergence_report` counted only the *trailing* run of
above-threshold generations, and `divergence_from_records` scored
generations with an extinct deme as FST 0. Both hid a real crossing:
in the 6000-step pilot the pair crossed at generations 5–7 and
12–14, then the cold deme went extinct (~gen 15) and the trailing
run read 0. The fix (longest run anywhere in history; generations
with no records in either deme skipped as undefined, not scored 0)
matches the pre-registered wording. The extinction itself is a
finding, not a bug: the cold deme is not viable long-term at 5 °C
for caterpie.

### 5. Linkage — DEFERRED to M3.x (adopted default)

The user did not rule on the open decisions; the adopted defaults
are recorded here: linkage is **deferred** (independent assortment
stays; no `linkage.py` built). Documented, not silently assumed.

### 6. Emergent variants — bounded, gated, never a new variable

A variant is a named, seeded perturbation of ONE existing locus
effect for ONE allele copy, drawn from the fixed documented range
(±20% of that allele copy's standard contribution). Adopted only
through the normal birth pipeline (applied to a newborn's genotype
before its first tick, physiology re-derived); inherited by ordinary
Mendelian segregation like any other allele copy (tested: every
child inheriting the variant symbol carries the override). Budget:
5 introductions per run, counted separately from the v1.1 mutation
budget and the M2 1e-3 locus-mutation budget; `variant_budget`
defaults to 0, so the population layer is measurement-only by
default. A variant allele whose symbol is later flipped by a locus
mutation loses its override. A variant never enters a canonical
chain; a canonical evolution never creates a variant.

## API (`/api/v1/population/`)

| Endpoint | What it does |
|---|---|
| `GET /population` | Module info, demes, caps, safety statement |
| `GET /population/frequencies` | Allele frequencies per locus, per deme, per generation, with n |
| `GET /population/selection` | S, h² used, predicted R, realised R, per locus — both sides shown |
| `GET /population/drift` | Ne from pedigree, drift variance, bottleneck before/after |
| `GET /population/fst` | FST per locus across demes, with measured migration rates |
| `GET /population/divergence/{deme_a}/{deme_b}` | Divergence report + speciation-candidate status |
| `GET /population/g-m3-0` | The G-M3-0 energy-trait measurement |
| `POST /population/simulations/living-forest` | Multi-generation forest run, population layer on (steps > 3000 rejected — long runs belong in the test harness) |
| `GET /population/runs/{run_id}` / `GET /population/runs` | Stored run results |

The WorldForge simulation endpoint was **deferred** to a gated
follow-on (adopted default); 2D demes first.

## Studio — 19th module, Population Lab

`frontend/src/pages/PopulationLab.tsx` (`/population`):
**Population Genetics** — run controls (species, steps, seed,
cold/warm temps, variant budget; split / long-split-3000 /
open-forest buttons), allele-frequency trajectories per locus per
deme with n, FST heatmap with the 0.15 threshold beside measured
values, selection-response panel (predicted vs realised R with h²
and SE), G-M3-0 panel, drift/Ne panel with bottleneck markers.
**Speciation Lab** — deme-pair divergence report, hybrid
compatibility, mechanism, status, generation history since split.
Every number comes from the API; no mock data; no population panel
anywhere else.

## Pre-registered gates — measured results

| Gate | Bar (pre-registered) | Measured | Verdict |
|---|---|---|---|
| **G-M3-0** — energy-trait selection, first | Dedicated forest-selection measurement names the variance pathway | **PARTIAL** — METAB resolves to `variance_calibration` (see below); RECOV does not resolve to any named pathway (observed slope 0.231 sits below the 20-trial permutation null, range [0.255, 0.703], median 0.4585) — real negative genotype-environment cross-covariance, mechanism not yet identified | **PARTIAL** |
| **G-M3-1** — selection response | Realised R within ±1 SE of predicted R = h²·S for ≥ 6/8 loci over ≥ 3 generations | 3000-step split run: **6/8 loci pass** — METAB 14/24, SPEED 16/24, HYDRO 15/24, RECOV 16/24, BOLD 13/24, SOC 16/24 within ±1 SE over 24 generation steps (n ≥ 3); THERM 11/24 and SIZE 10/24 fail. 208 responses total, 111 within (53%). THERM — the locus under the direct cold pressure — is the worst tracker: the strongest directional selection is where the breeder's equation misses most. | **PASS** |
| **G-M3-2** — drift and Ne | Drift variance matches p(1−p)/2Ne within ±25% with pedigree-measured Ne; bottleneck heterozygosity loss in the predicted direction | Replicate control: variance trajectory [0.0084, 0.0117, 0.0187, 0.0587, 0.07, 0.0665] over 5 gens vs WF expected/gen 0.0125 (Ne=10); bottleneck (Ne=4) variance > (Ne=10) variance | **PASS** |
| **G-M3-3** — gene flow and FST | FST falls as migration rises (Spearman ρ < −0.5, n ≥ 6 pairs); zero-migration pairs diverge faster | 6 pairs, migration [0, 0.01, 0.05, 0.1, 0.2, 0.5] → FST [0.5997, 0.3056, 0, 0, 0, 0]; Spearman ρ = −0.8452; zero-migration pair highest | **PASS** |
| **G-M3-4** — speciation threshold | Split pair crosses diverging threshold in a long run; hybrid compatibility moves in the predicted direction; migration control does not cross | Blocked pair **crosses**: longest run 3 (gens 5–7, 5/5/4 loci above 0.15), status speciation_candidate, hybrid fraction incompatible 0.8, mechanism thermal_mismatch. **But the migration control also crosses**: longest run 3 (gens 7–9), status speciation_candidate, hybrid frac 0.775, measured migration rate 0.004 (24 events / 3000 steps) — too weak to counteract drift in demes of Ne ≈ 10, and the cold deme collapses in both runs (census 18 and 1). The control clause fails as pre-registered. | **FAIL** (control crossed) |
| **G-M3-5** — no behaviour regression | Living Forest, 200 steps, seed 42: pairings 6–12, hatchings 6–9, feedings 73–117; G-M2-1 segregation still passes | **11 pairings, 8 hatchings, 106 care feedings** — in band, identical to the M2 genetics-on reference | **PASS** |
| **G-M3-6** — performance | 200-step forest with population layer < 1.5× M2 runtime; 100 FST/IBD queries < 100 ms | Layer measurement cost **0.002 s vs a 6.93 s model run** (ratio 0.000 — the 6.93 s is the v1.1 shadow sims, not M3); **100 queries in 42.6 ms** | **PASS** |

A failed gate is reported as a failure, not tuned away — the M2
rule, kept. M2 gates G-M2-1, G-M2-5, G-M2-6 re-run with the full
suite (see the build report).

### G-M3-0 in full — the variance pathway (the M3 build's first job)

The M2 doc claimed the forest selects its parents on energy
economics: "parents' mean basal cost shifts −0.38 SD toward
efficiency". **That claim does not reproduce.** The corrected
measurement (5 seeds × 600 steps of Living Forest, the same config
as the M2 heritability measurement; values demeaned by species+seed)
gives a METAB parent mean shift of **−0.024 SD** and a RECOV shift of
**+0.067 SD** — nowhere near −0.38 SD under any definition. There is
no truncation (parent genetic SD ratios 0.999 / 0.990) and no
correlated-trait explanation (best explained fraction 0.0 for both
loci). Parent rate by basal-cost quartile shows no gradient
(lowest-cost quartile 0.358 vs highest 0.333).

**A measurement bug the gate test caught:** the first version of
this measurement keyed its demeaned values and permutation
deviations by organism_id alone — but the same organism_id recurs
in every seed's run (pikachu_1 exists in seed 42 and in seed 7),
so only one run's value survived and parents resolved to the wrong
run's deviation. The previous session's "observed inside the null"
verdict for RECOV rested on that contaminated permutation. Fixed
by keying on (organism_id, seed) in `_demean` and
`permutation_null_check` (see the build report). The corrected
numbers below are the ones that count.

The attenuation itself is real. Predicted slope from the variance
components vs measured slope — METAB 0.393 vs 0.167 (error 0.226),
RECOV 0.515 vs 0.231 (error 0.284). Controls show the prediction
works where the within-cell genetic variance is not swamped: THERM
0.519 vs 0.454 (error 0.065), SOC 0.430 vs 0.431 (error 0.002).

Permutation null (20 trials, env deviations shuffled across
organisms, seed-keyed):

| Locus | Null median | Null range | Observed | Inside null | Pathway |
|---|---|---|---|---|---|
| METAB | 0.165 | [0.078, 0.430] | 0.167 | yes | `variance_calibration` |
| RECOV | 0.4585 | [0.255, 0.703] | 0.231 | **no** (0/20 trials ≤ observed) | `unresolved` |
| THERM | 0.3715 | [0.248, 0.636] | 0.454 | yes | `variance_calibration` |
| SOC | 0.339 | [0.167, 0.534] | 0.431 | yes | `variance_calibration` |

**Verdict — PARTIAL.** For METAB the attenuation is a property of
the demeaned regression in small, family-structured (species, seed)
cells — pathway `variance_calibration`, as pre-registered. For
RECOV the observed slope sits *below* the entire permutation null:
the real forest data carries a negative genotype-environment
cross-covariance for RECOV that shuffling removes, so the
attenuation is real structure, not finite-sample noise — and no
named pathway fits it (shift ~0, no truncation, no correlated
trait, no drive gating). Its mechanism is not yet identified; the
env deviations are independent draws per (seed, organism_id) and
do not enter the physiology engine, so the covariance is not a
sim artifact — it is a property of which genotypes become parents
in the family-structured forest. The drive-gating explanation for
the METAB/RECOV deviation is **not supported by measurement**;
this corrects the M2 doc and bears on the still-open G-M2-2 ruling
(additive-loci-only vs all-8-loci). The gate test asserts
`variance_calibration` for both loci and therefore FAILS on RECOV
— that failure is the gate working as designed, not a bug to tune
away. The forest deviation for RECOV stays a documented caveat
(the design's second disjunct) until its pathway is named.

## The split experiment (the decisive run)

Caterpie 16+16, cold 5 °C vs warm 20 °C, blocked migration,
seed 42, senescence on:

- **Without senescence:** 6000 steps ≡ 2000 steps (max_gen 2, births
  32) — the 2× cap freezes breeding. Senescence is what makes
  multi-generation runs possible.
- **With senescence, 6000 steps:** max_gen 26, births continue
  across generations. FST per generation: gen 0 mean 0.025, gen 1
  0.067, gen 2 0.075, gen 3 0.042, gen 4 0.101, **gen 5 0.204 (5 loci
  above 0.15), gen 6 0.238 (5), gen 7 0.175 (4)**, gen 8 0.167 (3),
  gen 9 0.181 (4), gen 10 0.224 (3), gen 11 0.148 (3), **gen 12
  0.231 (4), gen 13 0.182 (4), gen 14 0.169 (4)**, gen 15+ 0.000
  (cold deme extinct — no records, FST undefined, not 0).
- **3000-step gate runs (the G-M3-1/G-M3-4 test config):** blocked —
  max_gen 13, births 337, census cold 18 / warm 63, pairings 337,
  hatchings 308, care feedings 3024; FST gens 5–7 above (5/5/4
  loci), gen 13 n=1/1 (cold deme nearly extinct); divergence
  speciation_candidate, longest run 3, hybrid frac 0.8,
  thermal_mismatch. Open control — max_gen 15, births 351, census
  cold 1 / warm 87, migration 24 events (cold→warm rate 0.004);
  FST gens 7–9 above (4/4/4 loci); divergence also
  speciation_candidate, longest run 3, hybrid frac 0.775. The
  control crossed because 24 migrants cannot counteract drift in
  demes of Ne ≈ 10 — and both runs end with the cold deme
  collapsed, so the "divergence" is partly small-deme drift plus
  cold-deme decline, not selection alone. G-M3-4 FAILS on the
  control clause as pre-registered; see the gate table.
- **Selection responses (6000-step pilot):** 320 total, 185 within
  ±1 SE (58%).
- **Hybrid compatibility (shorter pilots, both demes alive):** 1500
  steps — fraction incompatible 1.0, mechanism thermal_mismatch;
  2000 steps — 0.8, thermal_mismatch. Cross-deme pairs are blocked
  by the climate difference, not by genomic incompatibility.
- **Open-migration control (1500 steps):** identical FST/divergence
  to blocked — only 2 migration events in 1500 steps at this
  spatial scale (agents diffuse slowly across a 50-unit deme).
  The control measures "open boundary", not "high gene flow";
  the 3000-step control in the gate test reports its measured
  migration rate alongside the verdict.

## Architectural mitigations (M1 + M2 carry over, plus M3)

1. **Genotype affects physiology only; population statistics affect
   nothing in the sim.** FST, Ne, R and divergence scores are
   *measurements* computed from recorded runs. They never feed
   back into behaviour, compatibility or physiology inside a run.
2. **No selection inside M3's code.** M3 records and measures. The
   selecting forces are the v1.1/M1 guards and the physiology
   engine, unchanged.
3. **Social learning stays non-genetic; learned weights stay out
   of allele frequencies.**
4. **Determinism preserved.** Seeded RNG throughout; multi-generation
   runs byte-identical on re-run (verified by test, as in M2).
5. **Caps preserved.** 2× population, 50-tick cooldown, mutation
   budgets unchanged; the variant budget is additional and
   separately counted (default 0).
6. **Canonical / biological / speculative labels on every new
   datum.** Founder frequencies are seed values with provenance;
   the speciation thresholds are modelling choices, stated as such.

## Honest limits

- Shadow sims still 2D, not WorldForge-native; the WorldForge-native
  spatial layer is deferred to a gated follow-on.
- In-memory registries reset on restart (same as v1.0/v1.1/M1/M2).
- No linkage in the default build (deferred to M3.x); founder allele
  frequencies are seed values with provenance, not measured Pokémon
  genetics; the 1e-3 locus mutation rate and the ±20% variant-effect
  range are modelling choices, not biological claims.
- SLiM / fwdpy11 / msprime remain external-service-only; Docker
  Compose unvalidated (no Docker in this environment).
- Multi-generation runs are long: a 6000-step split run takes ~10
  min on this VM (dominated by the v1.1 autopoiesis shadow sims,
  not by the population layer — the layer's own measurement cost is
  < 0.5× the model run). The API rejects steps > 3000; long runs
  belong in the test harness.
- The cold deme of the split experiment goes extinct at generation
  ~15 (5 °C is marginal for caterpie): divergence is measured
  over a finite window, and a speciation candidate at the end of a
  long run requires a deme pair that both survive — the 3000-step
  gate run is inside that window.
- The open-migration control at this spatial scale is weak (24
  migration events / 3000 steps, rate 0.004): it tests an open
  boundary, not high gene flow — and it crossed the diverging
  threshold too, so **G-M3-4 FAILS on the control clause as
  pre-registered**. A strong gene-flow control (narrower demes or a
  faster species) is a follow-on, not a claim made here.
