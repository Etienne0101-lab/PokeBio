# POKÉBIO Evolutionary Intelligence — Milestone 3: Evolution and Speciation
## DESIGN ONLY — prepared 2026-12-11, no code written, nothing pushed

**Status:** DESIGN. Milestone 2 is built locally (commit `62bbb4c`,
pytest 130 passed, all six gates PASS after the fix pass) and its
GitHub push is blocked only on the user answering the per-file
approval cards — see the 2026-12-11 push-blocked note. This document
prepares the next step the way the M2 design was prepared before
the M2 build: it is a design to approve, not a build report.
**No M3 code has been written. No Speciation Lab, no population
panel, no population engine exists yet.**

**One-line summary:** M1 proved reproduction works and inherited
physiology changes performance. M2 proved inheritance is
traceable — 8 diploid loci, Mendelian segregation (χ²=2.04,
p=0.36), controlled heritabilities 0.46–0.61. M3 asks the
population question M2 deliberately deferred: given that
inheritance, how do allele frequencies move across generations
under selection, drift, migration and bottlenecks — and when
does a diverging population stop being the same population?

## What M3 is (and is not)

| In M3 | NOT in M3 |
|---|---|
| Population-genetics statistics from recorded pedigrees: allele-frequency trajectories, FST, drift, gene flow, bottlenecks | Any claim about real Pokémon genetics — founder frequencies stay seed values with provenance, as in M2 |
| Measured selection response: breeder's equation predicted vs realised, per locus, per deme | Artificial culling or scripted breeding for traits — selection emerges from the existing survival / reproduction guards, never from a cull list |
| Divergence and speciation thresholds, stated in advance and falsifiable | Canonical evolution (Pikachu → Raichu) — that stays in the canonical layer, as in M1; M3 speciation is population divergence, not a game transformation |
| Linkage as a named, optional extension (recombination map between loci) | Linkage silently assumed — M2's independent assortment stays the default until a linkage gate passes |
| Emergent-variant generation: novel allele effects introduced only through the gated, bounded mutation path below | New physiology variables — every M3 effect still maps onto an existing `PhysiologyParams` / `Personality` field, as in M2 |
| Spatial, WorldForge-native population genetics: demes by habitat zone, migration matrix | A second simulation loop — population statistics are computed from the same runs M1/M2 already produce |

## Starting point: what M2 measured, carried forward exactly

M3 builds on measured numbers, not on the M2 design's hopes:

- **Segregation is real:** G-M2-1, Tt×Tt, 400 births, TT 91 / Tt 198 / tt 111, χ²=2.04, p=0.36.
- **Heritability is measured:** controlled crosses, h² 0.46–0.61 across all eight loci (THERM 0.503, SIZE 0.478, METAB 0.457, SPEED 0.502, HYDRO 0.487, RECOV 0.608, BOLD 0.546, SOC 0.506; SEs 0.087–0.109). Forest, species-demeaned: additive loci 0.43–0.50.
- **The documented deviation is M3's first job, not a footnote:**
  in the forest, METAB h² 0.167 and RECOV h² 0.231 fall below the
  0.3–0.7 band, systematically across seeds, specific to the two
  loci that gate reproductive drive — drive builds only under
  energy surplus, so the forest selects its parents on energy
  economics (parents' mean basal cost shifts −0.38 SD toward
  efficiency). Controlled crosses pass for both loci, so the
  inheritance math is right; the exact variance pathway is not
  fully resolved. M3 must model selection on energy traits
  starting from that −0.38 SD parent shift and those attenuated
  slopes — and the parent's open ruling (whether the deviation
  needs a dedicated forest-selection measurement before M3's
  selection-response work begins) is carried as **Gate G-M3-0**
  below, not assumed away.
- **Behaviour parity baseline:** Living Forest, 200 steps, seed 42,
  genetics on: 11 pairings / 8 hatchings / 106 feedings (M1
  reference, same 8 seeds: 10.9 / 9.2 / 121.9). M3's population
  runs must not silently move those numbers — any change is a
  measured consequence of selection/drift, reported as such.
- **Pedigree store:** tskit tree sequence, 59 organisms / 176 edges
  in the M2 smoke run; IBD is coancestry (full sibs 0.5);
  pairings with IBD > 0.25 are blocked.

## Architecture: a sibling that depends on genetics, never the reverse

```
backend/app/population/            (new, M3)
  models.py          Deme, MigrationMatrix, AlleleFrequencySeries,
                     SelectionResponse, DivergenceReport
  frequencies.py     allele counts from the tskit pedigree, per deme
                     per generation (no second pedigree table)
  selection.py       selection differential S, breeder's-equation
                     prediction R = h²·S, realised response, per locus
  drift.py           Wright–Fisher expectation, effective size Ne
                     from pedigree variance, drift vs selection test
  geneflow.py        migration matrix, FST (Weir–Cockerham style,
                     computed from recorded genotypes, never assumed)
  divergence.py      reproductive-isolation index, hybrid-compatibility
                     decay, speciation-threshold evaluation
  linkage.py         OPTIONAL extension: recombination map, LD (r²)
                     between loci; off by default, gated separately
  variants.py        emergent-variant path (bounded, see below)
  population_api.py  router under /api/v1/population/
        │ depends on (imports, never duplicates)
        ▼
backend/app/genetics/              (M2, unchanged)
backend/app/evolution/             (M1, unchanged)
backend/app/autopoiesis/           (v1.1, unchanged — lifecycle guards
                                    remain the ONLY trigger for breeding)
```

**GPL engines stay outside the core**, exactly as with HunyuanWorld
and M2: **SLiM** (GPL-3.0), **fwdpy11 / msprime** (GPL) and
**simuPOP** remain optional external services behind the provider
interface, never imported by `backend/app/population/` (a test
scans the module for those names, as in M2). **tskit** (MIT) stays
the in-core ancestry store; **tstrait** (MIT) stays test-only.
**AlphaSimR** (MIT, R) stays a design reference for breeding
architecture, not a runtime dependency.

## The six components

### 1. Selection response — the breeder's equation, measured both sides

For each locus, each deme, each generation: the selection
differential **S** = (mean trait of actual parents) − (mean trait
of the population they were drawn from), measured from recorded
births — M2 already gives the parent shift for METAB (−0.38 SD).
The prediction is **R = h²·S**, using the *measured* h² for that
locus (controlled-cross value where the forest value is attenuated,
with both shown). The realised response is the offspring mean minus
the parent-population mean, measured in the next generation.
Agreement is judged by Gate G-M3-1, not asserted: if realised R
tracks predicted R within the pre-registered band, the population
layer is calibrated; if it does not, the discrepancy is a finding
about selection on correlated traits (METAB/RECOV are the prime
suspects, via reproductive drive), not a parameter to tune away.

No artificial selection is introduced. The only selection in the
system is the selection already present: the autopoiesis reproduce
guard (mature, energy > 0.7, drive > 0.5), survival in the
physiology engine, and mate selection's utility function. M3
*measures* what those do to allele frequencies; it does not add a
cull, a fitness-proportional sampler, or a breeder's pick list.

### 2. Drift, effective size, and bottlenecks

Allele-frequency change with no selection is Wright–Fisher drift:
variance per generation ≈ p(1−p) / 2Ne. **Ne is measured from the
pedigree**, not set: from the variance in reproductive success
(number of offspring per parent) recorded in the tskit store.
A bottleneck is a recorded event (population cap hit, deme
founded from ≤ 5 parents, or a habitat shock in the run config),
after which allele frequencies, heterozygosity and the drift
variance are reported before/after — Gate G-M3-2. Founder
effects use the M2 founder-frequency table as the starting point,
so a bottleneck's loss of rare alleles is traceable to named
founder genotypes.

### 3. Gene flow and FST

Demes are habitat zones (Living Forest sub-areas / WorldForge
shelter zones), not abstract labels: an organism belongs to the
deme it lives in, and migration is a recorded movement between
zones, with a migration matrix **m** measured from actual
movements, never imposed. FST is computed per locus from recorded
genotypes across demes. Gate G-M3-3 tests the textbook
relationship in the measured data: FST falls as measured migration
rises, and a deme pair with zero recorded migration diverges
faster than a pair with migration — with the numbers shown, not
the relationship assumed.

### 4. Divergence and speciation thresholds

Speciation is a threshold on measured quantities, stated before
the runs, not a label applied after the fact. The proposed
pre-registration (to be confirmed at approval): a deme pair is
**diverging** when FST > 0.15 at ≥ 4 of 8 loci for 3 consecutive
generations, and **reproductively isolated** when the
hybrid-compatibility score — the M1 compatibility engine run on
cross-deme pairs, with the IBD/genome-distance term now computed
from real genotypes — falls below the M1 inbreeding/compatibility
floor for ≥ 50% of sampled cross-deme pairs. Neither threshold
creates a new species by itself: crossing it raises a
**speciation candidate** report (divergence numbers, hybrid
scores, generations since split, migration rate), and the
candidate is recorded, not auto-applied. Canonical evolution
chains are untouched.

### 5. Linkage — optional, off by default, gated separately

M2 assumed independent assortment (no linkage, no recombination
between loci) and said so explicitly. M3 adds linkage only as a
named extension: a recombination map over the 8-unit sequence
(the tskit intervals already exist, [i, i+1) per locus), with LD
measured as r² between locus pairs from recorded genotypes.
Default is **off** (independent assortment, M2 behaviour
unchanged); turning it on requires its own gate (measured LD
matches the map's prediction within band, and G-M2-1 segregation
still passes with linkage on). Linkage never changes allele
effects — only which allele combinations are transmitted together.

### 6. Emergent variants — bounded, gated, never a new variable

M2's locus mutation flips one allele to the other symbol at
1e-3 per allele per birth, and creates no new symbols. M3's
emergent-variant path is the only place a *new* allele effect
may appear, and it is bounded in advance: a variant is a named,
seeded perturbation of an existing locus effect (e.g. a THERM
allele at +3.0 °C instead of +2.5 °C), drawn from a fixed,
documented range, recorded as a mutation event with before/after
values, and adopted into the population only through the normal
birth pipeline — never injected into living organisms. A variant
that never reproduces is a recorded dead end, not a failure to
hide. The variant budget is counted separately from M2's 1e-3
locus-mutation budget and M1's 5-mutation policy budget.

## API (`/api/v1/population`)

| Endpoint | What it does |
|---|---|
| `GET /population` | Module info, demes, caps, safety statement |
| `GET /population/frequencies` | Allele frequencies per locus, per deme, per generation, with n |
| `GET /population/selection` | S, h² used, predicted R, realised R, per locus — both sides shown |
| `GET /population/drift` | Ne from pedigree, drift variance, bottleneck before/after |
| `GET /population/fst` | FST per locus across demes, with measured migration rates |
| `GET /population/divergence/{deme_a}/{deme_b}` | Divergence report + speciation-candidate status |
| `POST /population/simulations/living-forest` | Multi-generation forest run, population layer on |
| `POST /population/simulations/worldforge` | WorldForge-native run, demes by habitat zone (when the spatial layer lands) |

## Studio — 19th module, Speciation Lab + Population Genetics

`frontend/src/pages/PopulationLab.tsx` (`/population`):
**Population Genetics** — allele-frequency trajectories per locus
per deme (with n and generation), FST heatmap across demes,
selection-response panel (predicted vs realised R, both sides,
never a bare R), drift/Ne panel with bottleneck markers.
**Speciation Lab** — deme-pair divergence report, hybrid
compatibility scores from the M1 engine, speciation-candidate
status with the threshold values shown beside the measured
values, and the generation history since the split. Every number
comes from the API — no random walks, no mock generator.
No population panel is built anywhere else; the M2 Genetic Lab
and Pedigree Explorer are untouched.

## Pre-registered gates

| Gate | What must pass | Bar (pre-registered) |
|---|---|---|
| **G-M3-0** — energy-trait selection, first | The M2 METAB/RECOV forest deviation is resolved by measurement before selection-response work leans on it | Dedicated forest-selection measurement: parent mean shift and attenuated slopes reproduced, and the variance pathway named (drive-gated parent sampling vs correlated-trait selection); OR the parent rules the controlled-cross h² is sufficient and the forest deviation stays a documented caveat. Either outcome is recorded; the gate is the *measurement*, not a preferred answer |
| **G-M3-1** — selection response | Breeder's equation, per locus | Realised R within ±1 SE of predicted R = h²·S for ≥ 6 of 8 loci over ≥ 3 generations, using measured h² and measured S; METAB/RECOV reported separately against the G-M3-0 finding |
| **G-M3-2** — drift and Ne | Wright–Fisher drift | In a no-selection control (drive-gated breeding off in a shadow run, or a neutral locus), allele-frequency variance across replicate demes matches p(1−p)/2Ne within ±25% using pedigree-measured Ne; a recorded bottleneck shows heterozygosity loss in the predicted direction |
| **G-M3-3** — gene flow and FST | Migration vs divergence | FST falls as measured migration rises across deme pairs (Spearman ρ < −0.5, n ≥ 6 pairs); zero-migration pairs diverge faster than migrating pairs |
| **G-M3-4** — speciation threshold | Divergence + isolation | A split deme pair crosses the pre-registered diverging threshold (FST > 0.15 at ≥ 4/8 loci, 3 generations) in a long run, and the hybrid-compatibility score moves in the predicted direction; a control pair with migration does not cross it. No auto-speciation: the candidate report is the deliverable |
| **G-M3-5** — no behaviour regression | Behaviour parity vs M2 | Living Forest, 200 steps, seed 42, population layer on: pairings / hatchings / feedings inside the M2 re-baselined bands (pairings 6–12, hatchings 6–9, feedings 73–117); G-M2-1 segregation still passes (χ² p > 0.05) with the population layer on |
| **G-M3-6** — performance | Population layer cost | 200-step Living Forest with population layer on runs at < 1.5× the M2 runtime; 100 FST / IBD queries in < 100 ms |

A failed gate is reported as a failure, not tuned away — the M2
rule, kept. The three passing M2 gates that M3 touches (G-M2-1
segregation, G-M2-5 tskit round-trip, G-M2-6 performance) are
re-run after the M3 build.

## Architectural mitigations (M1 + M2 carry over, plus M3)

1. **Genotype affects physiology only; population statistics affect
   nothing in the sim.** FST, Ne, R and divergence scores are
   *measurements* computed from recorded runs. They never feed
   back into behaviour, compatibility or physiology inside a run —
   the only feedback is the existing one (genotype → physiology →
   survival/reproduction → next generation's genotypes).
2. **No selection inside M3's code.** Same rule as M2: M3 records
   and measures. The selecting forces are the v1.1/M1 guards and
   the physiology engine, unchanged.
3. **Social learning stays non-genetic; learned weights stay out
   of allele frequencies.** The care record and the genetics record
   stay separate types in separate modules, as in M2.
4. **Determinism preserved.** Seeded RNG for founder draws,
   segregation, mutation, variant draws and deme founding; same
   seed + config ⇒ identical allele trajectories, identical FST,
   identical gate verdicts. Multi-generation runs are byte-identical
   on re-run (verified by test, as in M2).
5. **Caps preserved.** M1's population cap (2×), reproduction
   cooldown (50 ticks) and mutation budgets are unchanged; the
   variant budget is additional and separately counted.
6. **Canonical / biological / speculative labels on every new
   datum**, as in M1/M2. Founder frequencies are seed values with
   provenance, not measured Pokémon genetics; the speciation
   thresholds are modelling choices, stated as such.

## Decisive experiments (to be measured in the build)

- **Energy-trait selection (G-M3-0):** the forest parent shift
  (−0.38 SD basal cost) reproduced in a dedicated run, with the
  variance pathway named.
- **Selection response (G-M3-1):** a locus under sustained
  directional pressure (cold habitat, THERM) shows realised R
  tracking h²·S across generations; a neutral locus does not.
- **Drift control (G-M3-2):** replicate small demes (Ne ≈ 10)
  diverge by drift alone; replicate large demes (Ne ≈ 100) do not,
  at the predicted variance ratio.
- **Speciation candidate (G-M3-4):** a long multi-generation run
  (≥ 20 generations, seeded) with a hard habitat split produces
  one speciation candidate under the pre-registered thresholds,
  and the migration control does not.

## Honest limits (carried forward, plus M3's own)

- Shadow sims still 2D, not WorldForge-native; the WorldForge-native
  spatial layer is a named M3 component, not a claim that it already
  exists — the 2D demes land first, the spatial layer only when its
  own gate passes.
- In-memory registries reset on restart (same as v1.0/v1.1/M1/M2).
- No linkage in the default build; founder allele frequencies are
  seed values with provenance, not measured Pokémon genetics; the
  1e-3 locus mutation rate and the variant-effect range are modelling
  choices, not biological claims.
- SLiM / fwdpy11 / msprime remain external-service-only; Docker
  Compose unvalidated (no Docker in this environment).
- Multi-generation runs are long: a 20-generation forest run is
  the decisive experiment, and its wall time is a G-M3-6 concern,
  not an assumption.

## Sequencing

M3 design is **unblocked** — G-M2-2 passes on its pre-registered
terms (M2 doc, Sequencing section), with the METAB/RECOV forest
deviation carried forward as M3's first job (G-M3-0). Build order
inside M3: (1) G-M3-0 measurement, (2) frequencies + selection
response, (3) drift/Ne + bottlenecks, (4) gene flow/FST,
(5) divergence/speciation thresholds, (6) linkage extension
(optional, off by default), (7) emergent variants (bounded),
(8) Speciation Lab + Population Genetics studio module,
(9) WorldForge-native spatial layer last, gated separately.
GitHub push follows local verification, as in M1/M2 — and, as the
M2 push showed, only with the user present to answer the approval
cards.

## Open decisions for the user (at approval)

1. **G-M3-0 first, or in parallel?** Run the dedicated
   forest-selection measurement before the selection-response
   build, or build selection response on the controlled-cross h²
   and keep the forest deviation as a documented caveat?
2. **Speciation thresholds:** adopt the pre-registered values
   above (FST > 0.15 at ≥ 4/8 loci, 3 generations; hybrid
   compatibility below the M1 floor for ≥ 50% of cross-deme
   pairs), or set different numbers before the build?
3. **Linkage:** build the linkage extension in the same pass
   (off by default), or defer it to a later M3.x?
4. **WorldForge-native spatial layer:** in the same M3 build,
   or a separate follow-on once the 2D population layer passes
   its gates?
