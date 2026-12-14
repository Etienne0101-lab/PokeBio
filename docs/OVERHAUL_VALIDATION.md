# Ultra-HD Universal Model / Rigging / Animation Overhaul — Validation

2026-12-14. Gap closure on the existing foundation (UPAAS, procedural
all-family animation, facial overlay v2, 151 model audit, HD runtime
textures, navmesh, OSIA expressive bridge, L0–L3 fidelity), per
Stephen's master directive. Honest status per phase:
**completed / partial / experimental / future** — nothing below is
claimed beyond what was measured.

**Licence constraint (overrides directive Part X asset folders):**
Pokémon models/textures are URL-only runtime loads, never bundled,
downloaded into the repo, or redistributed. Per-species manifests are
data only. Geometry/texture "reconstruction" therefore means runtime
enhancement (HD upscale/sharpen/PBR, orientation/registration
correction), not re-authored assets.

## Phase status

| Phase | Status | Evidence |
|---|---|---|
| 1 Repository & asset audit | **Completed** | 151/151 GLBs audited (skeleton, clips, components, orientation, face mode); `docs/MODEL_AUDIT.md`, `model-audit.json`. 19 clips / 100 rigged-no-clips / 32 static (34 whole-body articulation incl. 2 jointless-with-clips). |
| 2 UPAAS foundation | **Completed** | Anatomy vocabulary + ROM, rig mapping with confidence, two-bone/FABRIK/CCD-style IK, springs, expression engine; now + universal layer (`upaas/universal.ts`): movement taxonomy, state machine, secondary env drive, physics modes, surface gait, personality, LOD tiers. |
| 3 Five-species benchmark | **Partial** | Benchmark five carry full profiles (below) and Stephen verified Bulbasaur movement live; Pikachu/Pidgeotto fixes deployed. Per-species visual proof still Stephen's screenshot loop — geometry audit ≠ visual proof. |
| 4 Automated conversion pipeline | **Completed (data pipeline)** | `scripts/audit-models.mjs` (audit) → `scripts/generate-manifests.mjs` (151 manifests + validation report). No asset conversion: URL-only licence. |
| 5 Pokédex-wide optimization | **Completed (runtime)** | All 151: manifest, movement profile (7–32 capabilities, mean 18.1), 13–21 animation states, facial profile, physics/LOD/material profiles, HD textures, orientation/face corrections. |
| 6 OSIA integration | **Completed (existing) + extended** | Emotion/relationship/physiology → expression/posture/gait (expressive bridge); now + microexpressions, gaze avoidance, individual animation personality (deterministic per organism, PPIL-tilted), surface-aware gait. Memory-driven animation: **partial** — recognition/caution ride existing relationship context, no dedicated memory→animation channel yet. |
| 7 Performance / LOD | **Partial** | Named tiers ultra/high/standard/performance (DPR, texture cap, anim interval, overlay/secondary gating) formalizing L0–L3 + billboards; caps ≤60 agents / ≤24 full models; texture budgets 48 MB phone / 128 MB desktop. 60/30 FPS targets documented, **not device-benchmarked** — no benchmark harness in repo. |
| 8 Comprehensive validation | **Completed (automated)** | 20 checks × 151 species = 3020/3020 pass (`validation-report.json`); 162 UPAAS selftests pass. Visual validation remains Stephen's loop (78 audit-uncertain species flagged). |

## Universal systems added this overhaul

- **Species manifest generator** (`assets/species-manifest.ts`):
  anatomy categories (multi-label; hybrid 46, amphibious 21, winged
  18…), skeleton descriptor, joint map with per-component ROM + IK
  assignment, movement capability profile (ground/aerial/aquatic/
  serpentine/specialized taxonomy; only anatomy-supported movements),
  facial profile, physics capsule + ground-contact class, LOD and
  material profiles, validation status. Runtime interface
  `PokemonAssetDefinition`; generated record
  `assets/species-manifests.json` (not imported — no bundle growth).
- **Animation state machine**: 21 universal states, per-state blend
  times (no snapping), species availability from movement profile,
  unavailable states substitute idle, sleep-settle guard, reacting
  interrupts. Viewer shows live universal state; habitat intent maps
  through the same vocabulary.
- **Expression library 12 → 19**: + content, playful, frustrated,
  confident, defensive, alert, confused. Microexpression layer:
  asymmetry drift, brief tension/mouth pulses, gaze wander, gaze
  avoidance (fear-tension turns gaze away/down), engagement-steadied
  eye contact — wired into the animator for viewer + habitat.
- **Environment-responsive secondary motion**: acceleration lag, turn
  sway, wind flutter, water drag (frequency/amp scaling) fed into
  ear/antenna/fin/wing/tail springs, all bounded.
- **Physics modes formalized**: A animation / B IK-terrain /
  C analytic impact-recovery over the existing capsule physics.
  No Rapier dependency (analytic layer sufficient; adding a physics
  engine for presentation-only impacts was not justified).
- **Surface-aware gait**: biome → surface (grass/forest/sand/shore/
  rock/snow/volcanic/cave/water) stride/speed/posture/lift table;
  habitat applies speed scale (compartment ids rarely name a biome,
  so generic fallback is common — honest partial).
- **Individual animation personality**: gait/gesture/head-motion/
  social-distance/playfulness/expressiveness/phase seeded per
  organism id, tilted by PPIL traits where present.
- **Adaptive LOD tiers** + documented perf budget.

## Benchmark five reference

| Species | Anatomy | Capabilities | States | Face | Articulation | Validation |
|---|---|---|---|---|---|---|
| Pikachu | bipedal | 19 | 21 | overlay | full | validated-with-uncertainties |
| Bulbasaur | quadrupedal+plant-like hybrid | 20 | 21 | overlay | full | validated |
| Pidgeotto | avian+winged | 23 | 21 | overlay | procedural | validated |
| Squirtle | bipedal+aquatic amphibious hybrid | 29 | 21 | overlay | procedural | validated |
| Gyarados | aquatic+serpentine hybrid | 24 | 19 | overlay | procedural | validated |

## Validation summary (automated, 2026-12-14)

- 151 species, 3020/3020 checks pass (geometry, skeleton, ROM,
  movement, facial, physics, UPAAS, LOD, material, licence).
- Status: 73 validated, 44 validated-with-uncertainties,
  34 partial (whole-body articulation — static/jointless models
  animate procedurally whole-body + facial overlay, labelled).
- Face modes: 98 overlay, 45 overlay-fallback (no head bone),
  8 multi-head suppressed.
- 162 UPAAS selftests pass (IK, FABRIK, ROM, springs, expression,
  registration, orientation, audit, universal layer).

## Honest partials / experimental / future

- **Partial**: benchmark visual proof (Stephen's screenshots);
  memory-driven animation channel; surface gait biome naming in
  habitat; FPS targets unbenchmarked; painted-eye positions not
  texture-detected (registration heuristic + corrections);
  78 audit-uncertain species conservative fallback.
- **Experimental**: microexpression/gaze-avoidance tuning;
  personality parameter ranges (seeded, not yet A/B'd visually).
- **Future**: true geometry reconstruction / re-rigging pipeline
  (Blender/Rigger-style) — blocked by URL-only licence for bundled
  assets and not attempted; physics ragdoll; per-head multi-head
  overlays; device benchmark harness; authored clip synthesis.
- HD textures are runtime upscale/sharpen of low-res sources
  (64–1024 px), labelled not native HD. Upscaling cannot invent
  detail the source never had.
