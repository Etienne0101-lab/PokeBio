# UPAAS — Universal Pokémon Animation and Articulation System

Additive articulation/expression layer over UCAS (clips + procedural),
in `frontend/src/organism3d/upaas/`. Concepts informed by open research
(procedural creature animation, IK, blendshape mapping, spring
secondary motion); original implementation — no GPL code copied.
Models remain URL-only runtime loads, never bundled; tool licences do
not change Pokémon asset rights.

## Engines (this core)

- **Anatomy** (`anatomy.ts`): component vocabulary (torso/spine/neck/
  head/jaw/eyes/ears/arm/hand/leg/foot/tail/wing/fin/antenna/whisker/
  appendage), rig families aligned with UORIE locomotion families,
  hybrid component sets, per-component joint ROM with family
  adjustments, per-species capability profile from the registry
  manifest, L0–L3 fidelity levels, benchmark five
  (pikachu/bulbasaur/pidgeotto/squirtle/gyarados).
- **Rig mapping** (`rigMap.ts`): runtime skeleton inspection; bones
  mapped to components by name patterns with confidence, structural
  heuristic fallback at low confidence, blendshape discovery with
  semantic guesses, ordered chains. Unmapped/static models degrade to
  labelled whole-body procedural expression.
- **IK** (`math.ts`, pure/node-tested): analytic two-bone IK with pole
  hint and reach clamping, FABRIK chains, ROM clamping, spring-damper
  secondary motion. Applied: reach-for target (arm chain), foot
  placement to terrain height (two-bone legs), FABRIK tail/spine sway,
  head/eye look-at split across neck/head/eyes.
- **Facial** (`expression.ts`): `OrganismExpression` interface
  (eye direction, blink L/R, jaw, mouth, tension, alertness, droop,
  posture, puff, head tilt); 12-expression library as blendable
  parameter sets (curious+apprehensive is a mix, not a clip);
  `expressionFromEmotion` bridges OSIA valence/arousal/discrete affects;
  `expressionFromHabitatParams` adapts the habitat expressive layer.
  Mapped only to controls the model supports: blendshapes, jaw/eye/ear
  bones, head tilt, body squash/puff.
- **Secondary + additive layers** (`UpaasAnimator.ts`): spring ears/
  antennae/fins/wings, breathing, tension tremor, posture. Runs after
  clips + UCAS each frame; per-bone offset tracking composes with
  other writers instead of accumulating. Fidelity gates: L0 all,
  L1 no FABRIK/IK, L2 whole-body+head, L3 suspended.

## Integration

- `OrganismModel` accepts an opt-in `upaas` drive channel
  (expression, look/reach targets in organism-local space, secondary,
  fidelity, terrain sampler, rig-mapped callback). Absent = unchanged
  UCAS behaviour (habitat posture/expression drive is separate and
  composes; see `bridge/expressive.ts`).
- `Organism3DViewer` (8 pages): expression picker + two-expression
  blend slider, emotion label, look-at-pointer, reach demo with target
  orb, ROM/joint inspector (mapped bones + confidence + blendshapes),
  benchmark-5 quick select.

## Verification

Pure-math selftest (IK reach/length preservation, FABRIK, ROM clamp,
spring overshoot/stability, expression blending, emotion bridge,
blink): bundle `upaas/selftest.ts` with esbuild and run in node.
Frontend build passes.

## Honest limits

- Bone-name mapping quality varies by model; confidence is reported,
  and whole-body fallback is labelled — articulation is never faked.
- Most Gen-1 models ship no facial blendshapes; expression then rides
  jaw/eye/ear bones where mapped, else posture/squash/breathing.
- IK orientation assumes child-bone direction; exotic rigs may read as
  organic sway rather than precise placement (ROM-clamped, bounded).
- Physics-driven articulation (balance/ragdoll recovery) and offline
  rig generation (Blender pipeline) are future phases, not this core.
