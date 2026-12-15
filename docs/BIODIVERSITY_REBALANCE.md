# Biodiversity / Resource Rebalance (2026-12-15)

Stephen directive: provide enough resources for all Pokémon,
minimize resource competition, mitigate Oddish dominance, maintain
biodiversity. Reversible: deploy with
`POKEBIO_AUTOMATION_BIODIVERSITY=0` to resume prior dynamics.

## Diagnosis (live tick 2111, pop 563, Oddish 473 = 84%)

- Compartment soft capacities total ~260 for 563 organisms;
  crowding comfort penalty capped at 25% — density barely bit.
- Resource stock drain (0.006/feeding) vastly exceeded
  regeneration (1% of gap/tick): food/water pinned at floors
  (0.12/0.10), experienced availability ~0.33/0.46, mean
  hydration 0.178, hunger 0.609.
- Comfort is broad for everyone (mean ~0.71 across compartments
  for Oddish; 14/20 compartments ≥0.6) — niche differentiation
  was too soft to partition species.
- Oddish has the lowest basal metabolic cost of the founders
  (0.007 vs Pikachu 0.012, Pidgeotto 0.014), is nocturnal, and
  senescence is off — nothing checked its growth; Pikachu and
  Pidgeotto went extinct in-world.

## Mechanisms (all labelled, reproduction never gated/culled)

1. **Resource abundance** — compartment food/water stock is a
   per-capita availability index: regeneration scales with
   occupancy demand (`rate × (1 + occupancy/6)`, capped),
   equilibrium raised +0.30, floors raised (food 0.35, water
   0.30). Experienced availability 0.7 + 0.3×stock. Intake
   raised (food 0.12, water 0.06) with opportunistic
   drinking/foraging across the single-behaviour gate.
2. **Niche differentiation** — comfort sharpened around the
   midpoint (×1.5); conspecific crowding is the strong density
   cost (up to −45% comfort), total occupancy only −10%.
3. **Frequency-dependent access/drive** — resource access
   factor `clamp(1.25 − 1.1·share, 0.55, 1.25)` and
   reproductive-drive build-up `clamp(1.3 − 1.2·share, 0.35, 1.3)`:
   rare species get unused-niche advantage, the dominant species
   bears the density cost. Drive floor 0.35 — pressured, never
   sterile, never culled.
4. **Seed-bank rescue** — every 48 ticks, founder species below
   4 living (including extinct Pikachu/Pidgeotto) receive 2
   healthy adult reintroductions in their best-comfort
   compartment, logged as `reintroduction` events with mechanism
   `seed_bank_rescue`. Visible in metrics, never silent.

Metrics: `biodiversity` block per tick (Shannon index, species
present, dominant share, shares, reintroductions).

## Honest limits

The existing 473 Oddish will not vanish; dominance erodes via
slower drive build-up, conspecific crowding and rare-species
advantage over sim-days/weeks. Extinct species return only via
the labelled rescue mechanism. Parameters are analytical model
choices, not canon.

## Automation stall fix (same deploy)

Automation was timeout-stalled from 09:45 UTC (tick frozen 2111):
build+persist at pop 563 exceeded the 300s function timeout.
Fixes: function timeout 300→900s, minimum steps 4→1,
deadline-aware stepping guard reserving 60s for persistence,
steps capped at 3 when pop ≥500, per-phase timings
(`phase_times_s`) in the automation log line/event.
