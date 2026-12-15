# Step-cost optimization (2026-12-15)

## Root cause of the ~270s/step cliff

Local synthetic reproduction at the living mix (572 agents, full
automation flags) stepped in **0.57s**. The Modal cost was
state-dependent, not algorithmic: every significant tick-learning
event called `memory.record()`, whose `on_change` hook rewrote the
**entire** `personality_memory.json` synchronously inside the sim
step (`indent=1, sort_keys=True`, fsync, on the Volume). The file
grows with every significant event ever recorded. One write of a
28 MB file took **15.4s locally** (cProfile: `atomic_write_json`
15.39s of a 21.8s profiled run); on the 0.5-CPU container with a
larger live file, a single significant event cost minutes —
hence spiky steps and the earlier timeout stall.

## Fixes

1. **Coalesced saves** (`app/personality/persistence.py`):
   mutations mark dirty; at most one write per
   `PPIL_SAVE_MIN_INTERVAL_S` (default 30s) with trailing timer;
   first mutation writes immediately (API durability).
2. **Deferred saves during stepping** (`defer_saves` in
   automation): no whole-file write can land inside a sim step;
   the persist phase force-saves once per run, as before.
3. **Compact JSON** (`separators`, no indent/sort): 28.0 MB →
   17.6 MB on the reproduction file; load path unchanged.
4. **Bounded retention** (`app/personality/memory/store.py`):
   last 200 significant experiences per individual, last 1000
   interpretations, trimmed on record and on load. *The one
   behaviour-visible approximation*: ancient significant events
   beyond the cap are forgotten. Recall surfaces use recent
   history.
5. **Exact secondary optimizations**: threat scan short-circuits
   for species with no predators (Oddish/Bulbasaur previously
   scanned all ~572 agents every tick); OSIA nearby queries cache
   per tick (grid snapshot, repeat queries identical).
6. **Batch size** adapts to observed duration only again (the
   pop≥500 cap of 3 was stall mitigation); deadline guard with
   60s persistence reserve remains the hard bound.

## Durability windows

API mutations: ≤30s. Sim mutations: one automation run — the same
boundary world state persists at. No organism capacity or
functionality change; parity OFF anchor 11/8/106 verified.

## Expected cost

Stepping returns to ~0.6s/step local scale (Modal 0.5 CPU:
seconds, not minutes); one compact capped memory write per run
in the persist phase. Automation cost drops from the ~$7/mo
stall class back toward the ~$1.5–2.5/mo class measured
2026-12-13, with a faster sim clock (up to 12 steps/run).
