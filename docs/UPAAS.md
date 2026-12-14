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

## Facial expressions: diagnosis + real-time overlay (2026-12-14)

Stephen reported expressions not appearing (Pidgeotto neutral in the
viewer). Diagnosis by inspecting the actual GLB skeletons (JSON chunk;
models still URL-only, nothing bundled) for the benchmark five plus
charmander/oddish/eevee:

| Species | Blendshapes | Eye/brow bones | Jaw | Ears | Head |
|---|---|---|---|---|---|
| Pikachu (45 joints) | 0 | none | **none** | yes | yes |
| Bulbasaur (56) | 0 | none | yes | yes | yes |
| Pidgeotto (41) | 0 | none | yes | no | yes |
| Squirtle (26) | 0 | none | yes | no | yes |
| Gyarados (40) | 0 | none | LowerBeak | yes | yes |
| Charmander (45) | 0 | none | yes | no | yes |
| Oddish (23) | 0 | none | none | no | **none** |
| Eevee (69) | 0 | none | none | yes | yes |

Eyes are painted into the body texture (e.g. Bulbasaur's `IrisSkin`
mesh). So `mouth`/`blink`/`brow`/`cheek` parameters had **no
actuator at all**; only jaw-open (where present), ear droop, head
tilt and posture could show. Expressions were computed correctly and
rendered invisibly. A second bug compounded it: side detection never
matched `LEar1_5`/`RArm`-style prefixed bone names, so paired bones
all reported side 0 (fixed in `rigMap.ts`).

### Approaches compared

| Approach | Visibility | Realism | Perf | Coverage |
|---|---|---|---|---|
| Bones/blendshapes only | Near-invisible on sampled rigs (facial control 0–35%) | Highest where rigs support it | Free | Only species with jaw/ears show anything |
| Real-time 2D overlay only | Always visible, full 12-expression range + blends | Stylized, honestly not sculpted | One 256² canvas, redraw ≤30 Hz on change, L0 only in habitat | All 151 incl. static/headless rigs |
| **Hybrid (default)** | Overlay carries eyes/brows/mouth; rig carries jaw/ears/head/posture | Best available per model | Same as overlay | All 151; overlay opacity fades as rig facial control strengthens |

Recommendation implemented: **hybrid by default**, viewer toggle
Hybrid / Overlay / Bones only + expression intensity slider
(0–160%). Overlay (`upaas/facialOverlay.ts` pure mapping/drawing,
`upaas/facialOverlayMesh.ts` THREE plane): canvas face — eyes with
pupils/lids/lashes, brows, mouth or beak, blush/cheek marks,
species styling (iris colour, Pikachu cheeks, Gyarados fangs) —
anchored to the head bone, billboarded toward camera within ~22°,
depth-tested, faded out when the head turns away. Habitat: L0 only,
respects the UPAAS toggle (no expression drive = overlay hidden).
Beak species get no drawn beak (the modelled beak + jaw bone carry
it; overlay only hints the lower mandible dropping).

Registration fix (2026-12-14, Stephen's Pidgeotto screenshot: googly
eyes outside the head, duplicate beak, wings spread at idle). Root
causes: plane width from a family heuristic (0.30 x display height)
vs Pidgeotto's real head (~0.19x), oversized eyes at wide spacing,
plane floated 0.40 widths in front of the head bone; wing fold
rotation signs raised instead of folding, side detection missed
`LArm`/`RArm`, and avian arm-chain wings weren't classified as
wings. Now: head geometry is MEASURED per instance from skinned
vertices weighted to the head subtree (jaw in, crest/ears out),
plane clamped to measured head width on a gently cylindrical wrap,
anchor at the measured face surface/eye line, tighter eye layout
(selftested: eye outer extent inside head silhouette for benchmark
proportions); family heuristic only for headless/static rigs, with
narrower factors. Wing fold/flap/sweep signs corrected for mirrored
rigs, avian arm chains drive fold/flap/glide.

Honest limits: measured registration is percentile geometry, not
painted-eye detection — texture eyes sit underneath the drawn eyes,
so exact registration still varies by model, especially long-snout
and flat-face species. It reads as an
expressive animation layer, not photoreal facial rigging. If future
models ship blendshapes/eye bones, hybrid automatically leans on
them (opacity scales down with measured facial control strength,
shown in the viewer).

### Registration v2 (2026-12-14, cross-model screenshots)

Stephen's Sandshrew/Nidoqueen/Dugtrio/Alakazam screenshots showed a
consistent pattern, not per-species accidents: overlay eyes above the
painted eyes (double eyes), white-sclera googly style clashing with
painted dark ovals, oversized dark mouth, and a rotated single face
on multi-head Dugtrio. Causes: ears/crests/horns skinned to the head
bone inflated measured head bounds and pushed the eye line up; eye
style/spacing did not match the painted style; one plane cannot
register on several heads.

V2: head-CORE percentile bounds (appendage outliers trimmed), eye
line at core middle, front offset measured in the eye band; dark
oval eyes (lid/brow/pupil-shift only where painted eyes are large,
e.g. Sandshrew), subtle brows, small mouth line (suppressed over
Alakazam's moustache); per-species correction table
(`FACE_CORRECTIONS`: plane scale + eye-line shift for verified
problem species); multi-head species (Dugtrio/Doduo/Dodrio/
Exeggcute/Magneton/Weezing + generic HeadA/B/C or paired-head rig
detection) suppress the overlay, labelled in the viewer, with
bone/posture expression continuing. Alignment remains heuristic —
painted-eye positions are not detected from textures — so exact
registration still varies by model; Stephen's screenshot loop is
the proof.
