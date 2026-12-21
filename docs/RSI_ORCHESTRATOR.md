# RSI Lane 4 — Orchestrator (design + skeleton)

Stephen approved the design 2026-12-14. Lanes 1–3 gave PokeBio
senses and a shadow optimizer:

- **Lane 1** (`MOTION_TELEMETRY.md`) measures real-time motion
  quality per species/state and records governed correction
  candidates.
- **Lane 2** (`VISUAL_QA.md`) regression-renders benchmark +
  rotating uncertain species headlessly and records visual
  candidates.
- **Lane 3** (`PARAM_EVOLUTION.md`) evolves animation parameter
  genomes in shadow against Lane 1 scores; promotion is Stephen's.

Lane 4 is the loop that turns those registries into improvement
without ever taking the decision away from Stephen:

```
measure -> diagnose -> propose -> validate
        -> Stephen one-line decision -> apply -> remeasure
```

This document is the design. The skeleton shipped with it
(`backend/app/telemetry/rsi_orchestrator.py`, read-only
`GET /api/v1/telemetry/rsi/proposals`, Observatory panel) implements
diagnose/propose as pure deterministic functions. It applies,
deploys and pushes **nothing**, and no schedule exists — scheduling
is a separate proposal requiring Stephen's explicit approval naming
the schedule.

## Inputs

| Input | Source | Confidence |
|---|---|---|
| Stephen screenshot report | chat, visual ground truth | 1.0 |
| Validation failures | `validation-report.json` / audit (3020 checks) | 0.9 |
| Visual QA candidates | Lane 2 harness `candidates.json` | 0.8 |
| Motion telemetry candidates | Lane 1 `motion_quality.json` | 0.7 |
| Evolution candidates | Lane 3 `param_evolution.json` | 0.5 |

Proxy inputs stay labelled proxies in every proposal. The visual QA
registry normally lives in the workspace, not on the serving Volume;
the endpoint reads it only if `POKEBIO_VISUAL_QA_CANDIDATES` points
at a bounded (≤512 KB) copy, and reports honest empty otherwise.
Screenshot reports enter as structured records
`{species, state?, kind?, note}` — in the manual loop Stephen's
screenshot plus Muse's diagnosis is that record; automating its
capture is Phase 3 below, not assumed.

## Triage

Every candidate becomes a proposal scored for Stephen's attention:

```
score = 100 * severity * evidence_factor * confidence
```

- **Severity** ∈ [0,1]: distance beyond the lane threshold,
  saturating (telemetry rolling mean at 3× threshold = 1; visual QA
  failure = 0.8; screenshot defect = 1; evolution gain +3 proxy
  points = 1). A bare threshold breach floors at 0.2 — it still
  surfaces, ranked low.
- **Evidence factor** ∈ [0.25,1]: log-scaled repeated evidence,
  full weight at the lanes' promotion bar (≥3 breaching batches and
  ≥200 samples). One sighting never ranks at full weight — the
  trait-ledger discipline applied to attention.
- **Confidence** ∈ [0,1]: source reliability from the table above.
  The same species+kind corroborated by a second source gains
  +0.15 (capped 1.0) and records `corroborated_by`.

Triage ranks attention; it never proves a change correct. A
high-score proxy proposal can still be a false positive (Lane 2's
shadow-merge silhouette fails are the standing example) — which is
why validation and Stephen's eye remain gates, not formalities.

## Proposal format

Each proposal is a bounded, reviewable unit:

```json
{
  "id": "rsi-<deterministic hash>",
  "source": "telemetry | visual_qa | evolution | screenshot",
  "species": "...", "family": "...", "state": "...", "kind": "...",
  "title": "one-line human summary with the measured numbers",
  "status": "awaiting_stephen | collecting_evidence",
  "triage": {"score": 0, "severity": 0, "evidence_factor": 0,
             "confidence": 0, "corroborated": false},
  "evidence": {"...": "lane numbers + honest proxy label"},
  "bounded_change": {"description": "...", "suggested_delta": 0},
  "likely_files": ["..."],
  "expected_metric_movement": "originating metric returns inside threshold",
  "validation_gates": ["..."],
  "rollback": "exact reversal step",
  "decision_options": ["approve", "reject", "defer"],
  "governance": {"auto_apply": false, "auto_deploy": false,
                 "auto_push": false}
}
```

Bounded means: one species/family, one parameter or one scoped code
change, numeric limits stated up front (the playbook in
`rsi_orchestrator.py` carries per-kind bounds, likely files,
expected movement and rollback). Proposals still collecting
evidence are listed but clearly not decision-ready; Stephen may
still act on one — that is his call, recorded as such.

## Validation gates

Before an approved proposal is called done:

1. Frontend selftests pass (UPAAS suite).
2. Backend targeted tests pass (lane neighbours, not just new code).
3. Visual QA rerun: benchmark five + affected species pass; golden
   frames re-baselined only with Stephen's visual confirmation.
4. Telemetry before/after: the originating metric moves as
   predicted within an agreed window, or the change is reverted
   and the proposal annotated — this closes the proxy loop and
   calibrates Lane 3's assumed response directions with real data.
5. Stephen screenshot confirmation for visual changes. His phone
   remains the visual ground truth; headless ≠ phone.

A proposal that fails validation returns to the registry with the
failure as evidence; it does not silently retry with bigger deltas.

## Governance

- **Never auto-apply, auto-deploy or auto-push.** No code path in
  the orchestrator writes state. Applying happens only through the
  existing lane mechanisms Stephen already gates: Lane 3 overlay
  approve/revert, or a code change he approves for push (explicit
  manifest, sync record, live verification — the established
  snapshot-push discipline).
- **Approval scope is one proposal.** Approving a wing-fold fix
  does not approve the next one, a schedule, or a batch. Batch
  approval, if Stephen ever wants it, must be its own explicit
  decision naming the batch.
- **Audit log:** every decision is recorded where it takes effect —
  overlay version + candidate status (Lane 3), commit SHA + sync
  entry (code), candidate status transitions (Lanes 1–2). The
  orchestrator proposal id is deterministic, so a decision can
  always be traced back to the exact evidence Stephen saw.
- **Rejection is data.** A rejected proposal suppresses re-proposal
  of the same candidate until its evidence materially changes
  (new source, severity step, or Stephen reopens it) — the loop
  must not nag.
- **Compute budget:** triage is pure arithmetic over registries
  already persisted; the endpoint is read-only and cache-friendly.
  Any future scheduled run inherits the standing caps: CPU-only,
  bounded population/generations for evolution, visual QA captures
  capped per run, no GPU, no organism-state writes, and the compute
  boundary (never inhibit organism growth/change/communication).
  Efficiency directive applies: single well-briefed runs, no
  redundant verification rounds.
- **Unauthenticated API:** proposals are read-only aggregates of
  already-public proxy data. Decision endpoints remain the lanes'
  existing ones (optional `POKEBIO_ADMIN_TOKEN`); the orchestrator
  adds no new write surface. API authentication before public
  production remains the standing open item.

## Failure modes

- **Proxy false positive** (telemetry/QA heuristic): mitigated by
  evidence factor, corroboration, validation gates, Stephen's eye.
- **Proxy gaming:** evolution optimising the score instead of the
  motion — mitigated by smoothness penalty, deviation-from-default
  penalty, before/after remeasure, screenshot gate.
- **Candidate flood:** capped proposal list (50), ranked; collecting
  evidence stays visible but below decision-ready items in practice
  via score.
- **Stale evidence:** candidates carry first/last seen; a proposal
  whose originating metric has returned inside threshold on fresh
  telemetry should expire rather than be decided (Phase 2).
- **Registry absence:** any lane missing (e.g. visual QA file not
  on the Volume) degrades to honest empty for that source, never
  fabricated candidates.
- **Approval fatigue:** the loop's job is fewer, better proposals —
  if Stephen is rejecting most of them, triage thresholds are wrong
  and that itself becomes a proposal to recalibrate.

## Phased rollout

- **Phase 1 (shipped skeleton):** pure triage/proposal generation,
  read-only API, Observatory panel, tests. Manual loop: Stephen
  reads proposals, decides in one line, existing lane mechanisms
  apply.
- **Phase 2:** decision recording + rejection suppression + stale
  expiry; visual QA candidates synced to the Volume so the live
  panel sees Lane 2; before/after telemetry annotation on applied
  proposals.
- **Phase 3:** screenshot-report intake structuring (species/kind
  extracted at diagnosis time); per-species evolution genomes for
  worst offenders feeding proposals.
- **Phase 4 (only on Stephen's explicit schedule approval):**
  scheduled orchestrator run — e.g. weekly visual QA + evolution
  run + proposal digest presented for one-line decisions. The
  schedule, cadence and budget would be named in that approval;
  nothing in Phases 1–3 creates one.

## Skeleton

- `backend/app/telemetry/rsi_orchestrator.py` — pure functions:
  `triage_score`, `evidence_factor`, per-source proposal builders,
  `build_proposals` (merge, corroborate, rank, deterministic),
  bounded visual-QA registry loader. No external calls, no writes.
- `GET /api/v1/telemetry/rsi/proposals` — read-only merge of Lane 1
  summary + Lane 3 status (+ optional Lane 2 registry).
- Observatory "RSI orchestrator proposals (Lane 4)" panel.
- `backend/tests/test_rsi_orchestrator.py` — formula, ranking,
  corroboration, determinism, governance flags, honest empty.

## Validated auto-implementation (Stephen, 2026-12-20)

Stephen authorized automating implementation of proposals demonstrated
through rigorous validation, rather than per-item approval. Scope:
bounded parameter corrections only (`grounding_offset` ±0.2 m,
`eye_line_shift` ±0.1, `gait_amplitude`/`wing_fold_gain`/`rom_gain`
±0.3, `blend_time` ±1.0), applied as a reversible per-species overlay
(`GET /api/v1/telemetry/rsi/corrections`, frontend-read) with audit
log + digest entries and an admin revert endpoint.

All gates must pass (`backend/app/telemetry/auto_apply.py`):
evidence (telemetry ≥3 breaching batches + ≥200 samples, OR
screenshot-corroborated), delta within playbook bounds, selftests
pass, visual QA pass, and before/after metric improvement — supplied
by the validating run, never assumed. Missing evidence refuses and
is audited. Code changes, new species geometry, unknown kinds, and
out-of-bounds deltas remain Stephen-approval proposals.

First screenshot-corroborated case: Pidgeotto feet rotating wildly
(2026-12-20) — root cause was every foot/toe bone (14) receiving the
full leg-gait swing cumulatively; fixed by role-bounded gait
(thigh swing / shin bend / foot counter-rotation / toes rest) plus
audit feetAboveFloor grounding drop aligning the grounding proposals.
