# Motion Telemetry + Quality Scoring (RSI Lane 1)

Stephen approved 2026-12-14. First loop of autonomous recursive
self-improvement for real-time motion: the platform measures its own
motion quality per species/state, scores it, and converts threshold
breaches into **governed correction candidates**. Candidates are
**never auto-applied** — promotion requires repeated evidence plus
Stephen's explicit approval, mirroring the PPIL trait-ledger
discipline. Scores are telemetry-derived proxies, **not visual
proof**; Stephen's screenshot loop remains visual ground truth.

## Architecture

```
viewer Rig (4Hz) ─┐
                  ├─ estimateMotionSample (proxy metrics)
habitat (2Hz,     │        │
 <=12 full models)┘   MotionAggregator (in-memory means)
                           │ batch every 30s, tab visible only
                           ▼
              POST /api/v1/telemetry/motion
              (<=64KB, <=64 entries, 6/min/client,
               strict vocabularies + value bounds)
                           ▼
        MotionQualityStore — rolling per-species/state
        aggregates on the Volume
        ($POKEBIO_STATE_DIR/telemetry/motion_quality.json)
                           ▼
   GET /api/v1/telemetry/motion/summary        (scores, worst
   GET /api/v1/telemetry/motion/species/{id}    offenders, candidates)
                           ▼
        Observatory "Motion quality (telemetry)" panel
```

Aggregate-only: no organism ids, no user data. Sampling is O(1)
arithmetic, throttled, full-models-only in habitat, and reporting
pauses on hidden tabs — compute controls never inhibit organisms.

## Metrics (proxies, honestly labelled)

| metric | estimate | unit |
|---|---|---|
| `foot_slide` | ground-locomotion velocity vs gait expectation | m/s equiv |
| `ground_error` / `ground_bias` | physics-body offset above terrain (habitat); latent suppressed-altitude risk (viewer) | m |
| `rom_violations` | accepted when a caller can observe clamps; not yet sampled | /sample |
| `wing_error` | state/velocity/altitude coherence vs wing-cycle expectation (stall, glide-into-ground, moving folded) | rad equiv |
| `overlay_error` | drawn eye extent vs head-core allowance + correction magnitude; omitted for multi-head suppressed species | ratio |
| `snap` | velocity discontinuity, weighted on state change | magnitude |
| `frame_ms` | frame time | ms |

## Quality score (0–100)

`penalty_i = weight_i × clamp(value_i / scale_i, 0, 1)`
(frame_ms scored on excess over 16.7 ms);
`score = 100 − 100 × Σpenalty / Σweights present`
(weights renormalise over present metrics).

Weights/scales: foot_slide 20/0.50, ground_error 20/0.30,
rom_violations 15/2.0, wing_error 15/0.50, overlay_error 15/0.50,
snap 10/1.0, frame_ms 5/33.3. Species score is the
sample-weighted mean across states; worst-state score also reported.

## Correction candidates + governance

Threshold on batch mean → evidence recorded per
species/state/kind: `grounding_offset` (ground_error > 0.08),
`eye_line_shift` (overlay_error > 0.15), `gait_amplitude`
(foot_slide > 0.25), `wing_fold_gain` (wing_error > 0.20),
`rom_gain` (rom_violations > 0.50), `blend_time` (snap > 0.40).
Each candidate carries a bounded conservative `suggested_delta`,
evidence counts, and status `collecting_evidence` →
`ready_for_approval` at ≥3 breaching batches **and** ≥200 breaching
samples. `approved`/`applied` stay false until Stephen flips them;
no code path applies a candidate.

## Security note

The platform API is unauthenticated (known; authentication required
before public production). Ingestion is defensively bounded as
above; worst-case abuse pollutes labelled proxy scores and candidate
evidence, which is exactly why promotion stays human-gated.

## Limits

- Proxy metrics estimate coherence, not rendered truth: e.g. viewer
  ground error is latent-risk-scaled because the altitude gate
  already corrects it; ROM violations are not yet observed.
- Scores need real browsing/habitat time to accumulate; a synthetic
  seed batch (source `synthetic-seed`, labelled) only proves the pipe.
- Next RSI lanes: visual QA regression (Lane 2), parameter
  evolution against these scores (Lane 3).
