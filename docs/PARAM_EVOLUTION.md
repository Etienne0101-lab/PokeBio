# Parameter Evolution (RSI Lane 3)

Stephen approved 2026-12-14. Lane 1 measures motion quality, Lane 2
regression-checks it visually, Lane 3 evolves the animation
**parameters** against those measurements — in shadow only. Evolved
sets are governed candidates; promotion requires Stephen's explicit
approval, mirroring the PPIL trait-ledger discipline. Nothing is
auto-applied, and presentation parameters never touch organism state
or the simulation (compute boundary honoured by design).

## Genome (per locomotion family, versioned)

12 bounded genes; defaults are the shipped constants (procedural
gait 1.7/2.6 Hz, `SpringDamper` omega 10 / zeta 0.35, wing fold
gain 1, authored blend times, expression scale 1):

`gait_frequency_scale` 0.70–1.40 · `gait_amplitude_scale` 0.60–1.40 ·
`spring_omega_scale` 0.60–1.60 · `spring_zeta` 0.15–0.80 ·
`ear/tail/wing/antenna_spring_scale` 0.50–1.60 ·
`secondary_gain` 0.50–1.50 · `expression_intensity` 0.60–1.40 ·
`wing_fold_gain` 0.70–1.30 · `blend_time_scale` 0.60–1.80.

Backend spec: `backend/app/telemetry/param_evolution.py` `GENES`;
frontend mirror: `frontend/src/organism3d/telemetry/paramGenome.ts`
(bounds selftested on both sides). One genome per family (10
families); species inherit their family's set.

## Evolution engine (shadow)

Seeded deterministic GA (elitism 4, tournament 3, uniform crossover,
bounded gaussian mutation; population ≤64, generations ≤60,
CPU-cheap arithmetic). Fitness per variant:

```
fitness = Lane-1 quality score of predicted metric means
        − smoothness penalty (underdamped/stiff springs,
          expression caricature, deviation from defaults)
        + 5 × (visual-QA pass rate − 0.9)   [bounded, if supplied]
```

Predicted means come from a documented proxy response model
(`predict_means`): foot-slide eases with gait amplitude, snap falls
as blend time grows, wing error minimises near fold gain 1.06
(labelled assumption), ROM violations fall with secondary gain,
frame time rises slightly with spring stiffness. Baselines are
sample-weighted Lane 1 telemetry aggregates per family; families
without telemetry use labelled prior baselines near Lane 1
thresholds. **Fitness is a proxy, not visual truth** — it encodes
assumed response directions until real before/after telemetry and
Stephen's screenshots confirm them.

## Governance

A variant beating the incumbent by ≥0.5 fitness points becomes a
candidate in Lane 1 format (`kind: parameter_set`,
`approved/applied: false`). Status is `collecting_evidence` until
≥200 real telemetry samples back the family baseline, then
`ready_for_approval`. Approval (Stephen's action via API; optional
`POKEBIO_ADMIN_TOKEN` / `X-Admin-Token` gate) writes the genome into
the versioned registry overlay the frontend reads
(`GET /telemetry/evolution/overlay`); revert restores shipped
defaults. No internal code path approves or applies.

API: `GET /api/v1/telemetry/evolution` (status: families, best
fitness, candidates, overlay), `POST .../evolution/run`
(bounded seed/population/generations/families/QA rate, rate-limited),
`POST .../evolution/candidates/{id}/approve|reject`,
`POST .../evolution/overlay/{family}/revert`,
`GET .../evolution/overlay`. State persists on the Volume at
`telemetry/param_evolution.json`. Observatory shows the
"Parameter evolution (RSI Lane 3)" panel.

Runtime application: `OrganismModel` fetches the approved overlay
once and passes the family genome into both animation layers —
procedural (gait frequency/amplitude, wing fold gain,
ear/antenna/tail/fin secondary gains, blend-time smoothing) and
UPAAS (spring omega scale, damping ratio, secondary gain,
expression intensity). Every gene moves pixels once approved;
with no overlay, all values are shipped defaults.

## Limits

- Proxy response directions are assumptions; a candidate that wins
  in shadow may not read better on Stephen's phone. Approval +
  visual QA + screenshot loop remain the gate.
- Prior-baseline candidates (no telemetry yet) can never become
  ready for approval on priors alone.
- Family-level genomes cannot fix per-species registration issues;
  Lane 1 per-species candidates cover those.
- API remains unauthenticated unless `POKEBIO_ADMIN_TOKEN` is set;
  worst case is a reversible visual-parameter overlay change.
- Next: schedule evolution runs against accumulating telemetry,
  per-species genomes for worst offenders, before/after fitness
  measurement for approved sets (closing the proxy loop).
