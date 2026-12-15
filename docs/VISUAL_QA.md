# Visual QA regression loop (RSI Lane 2)

Headless render harness that screenshots the interactive 3D viewer for
the benchmark five plus a rotating slice of audit-uncertain species,
runs geometric pixel checks and golden-frame diffing, and turns
failures into governed candidate work items. It automates regression
detection; Stephen's phone screenshots remain the novelty detector
and the visual proof.

## What it does

- Renders `/pokemon` (species picker + benchmark buttons) in
  chrome-headless-shell with SwiftShader WebGL, studio backdrop for a
  stable background.
- Captures: benchmark five (Pikachu, Bulbasaur, Pidgeotto, Squirtle,
  Gyarados) at idle + walk; 5 rotating audit-uncertain species at
  idle (rotation seeded by ISO week, so the 78 uncertain species are
  covered over ~16 weeks; `--rotate-seed` overrides).
- Per-capture checks (hard unless noted): canvas present, viewer
  title matches species, non-blank (colour diversity + luminance
  spread), foreground fraction in range, silhouette bounds inside
  frame, ground-contact proxy (foreground reaches lower frame, not
  clipped), centred, no console/page errors. Dark-markings-in-upper
  frame (eyes/markings) is a weak heuristic, warning only.
- Golden-frame diff for idle captures: pixel-diff fraction vs the
  stored golden; >0.18 raises a regression *flag*, not a failure —
  idle sway/breathing and HD texture swap-in make exact frames
  non-deterministic.
- Failures and golden flags accumulate as candidate work items in
  the Lane 1 candidate format (`species:state:visual_qa_<check>`,
  `breach_batches`, `status: collecting_evidence →
  ready_for_approval` at ≥3 batches, `approved/applied: false`).
  **Nothing auto-applies; promotion is Stephen's approval**, same
  governance as motion-telemetry candidates and the trait ledger.

## Artefacts (outside the repo)

Screenshots, goldens, reports, and candidates live in
`~/workspace/pokebio-visual-qa/` (`runs/`, `goldens/`,
`report-<timestamp>.json`, `latest.json`, `candidates.json`) — QA
artefacts only. Model assets remain URL-only; nothing rendered is
bundled into the repo or redistributed.

## Running

One-time browser setup (outside the repo, no repo dependency):

```sh
mkdir -p ~/workspace/tools/visual-qa && cd ~/workspace/tools/visual-qa
npm init -y && npm install puppeteer-core @puppeteer/browsers
npx @puppeteer/browsers install chrome-headless-shell@stable --path ./browsers
```

Run (defaults: live site, benchmark five + 5 rotating uncertain):

```sh
cd ~/workspace/pokebio/frontend
node scripts/visual-qa.mjs                  # check vs goldens
node scripts/visual-qa.mjs --update-golden  # re-baseline goldens
node scripts/visual-qa.mjs --species pikachu,eevee --uncertain 0
node scripts/visual-qa.mjs --base http://localhost:5173
```

Exit code: 0 = no hard failures, 1 = hard failures, 2 = harness
error. In this VM, Chrome cannot authenticate to the egress proxy,
so when `https_proxy` is set the harness relays requests through
Node fetch (credentials never logged or written to reports).

Re-baseline goldens (`--update-golden`) only after a deliberate
visual change has been verified — otherwise the loop learns to
accept regressions.

## Schedule option (not created — Stephen's decision)

A weekly cron would rotate through uncertain species and catch
regressions between manual checks, e.g. Mondays ~09:00 ET:
`node scripts/visual-qa.mjs` in `~/workspace/pokebio/frontend`,
reporting summary + new candidates. **No cron exists yet**; creating
one needs Stephen's explicit approval naming the schedule.

## Limits

- Headless SwiftShader ≠ Stephen's phone GPU/browser; phone
  screenshots remain proof for layout/registration.
- Foreground/ground/eye checks are pixel heuristics against the
  studio backdrop, not rendered-truth geometry. Overlay-eye
  registration inside the head silhouette is not directly measured;
  the dark-markings check is a weak proxy.
- Golden diff flags change, not correctness; a flag needs a human
  look at `runs/<species>-idle.png` vs `goldens/<species>-idle.png`.
- Walk captures are check-only (circling locomotion is not
  frame-deterministic).
