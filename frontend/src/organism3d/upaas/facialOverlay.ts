// UPAAS real-time facial overlay — pure mapping + canvas drawing.
//
// Why this exists (diagnosis, 2026-12-14): inspected GLB skeletons for
// the benchmark five + sample (charmander/oddish/eevee) contain ZERO
// morph targets/blendshapes and ZERO eye/brow/lid bones. Eyes are
// painted into the body texture. Jaw bones exist on some species
// (bulbasaur/pidgeotto/squirtle/charmander; gyarados LowerBeak), ears
// on pikachu/bulbasaur/gyarados/eevee, pikachu/eevee have no jaw,
// oddish has no head bone at all. So mouth/blink/brow/cheek
// expression parameters had literally no actuator — expressions were
// computed correctly and rendered invisibly, riding only posture,
// ear droop and head tilt.
//
// The overlay is a real-time 2D expressive face (eyes/pupils/lids/
// brows/mouth/blush) drawn on canvas and composited as a textured
// plane anchored to the head in the 3D scene. It is an expressive
// animation layer, honestly stylized — not a claim of sculpted
// realism. Hybrid mode (default where bone controls are weak) runs
// overlay + bone articulation together: jaw/ears/head from the rig,
// eyes/brows/mouth from the overlay.
import { clamp, clamp01 } from './math'
import { auditFaceCorrection, auditMultiHead } from '../assets/model-audit'
import {
  NEUTRAL_EXPRESSION, type OrganismExpression,
} from './expression'

export type FaceMode = 'hybrid' | 'overlay' | 'bones'

/** Catalog default (Stephen, 2026-12-21): the model's own
 *  painted/modelled eyes are the tried-and-true standard
 *  (Tentacruel reference — they read correctly); the drawn overlay
 *  repeatedly misregistered (Alakazam black blob, Gastly tiny
 *  duplicate eyes, Arcanine). Overlay is OFF by default for all
 *  151 species and only runs when an expression mode explicitly
 *  selects 'hybrid' or 'overlay' in the viewer. */
export const DEFAULT_FACE_MODE: FaceMode = 'bones'

export interface FaceStyle {
  iris: string
  /** Cheek mark colour (pikachu red) or null for blush-only. */
  cheekMark: string | null
  /** Mouth rendered as beak (avian) instead of lips. */
  beak: boolean
  beakColor: string
  /** Resting brow slant: + fierce (gyarados), - gentle. */
  browBase: number
  /** Eye size relative to face plane. */
  eyeScale: number
  /** Eye-centre offset from face centre, fraction of plane width. */
  eyeSpacing: number
  /** Eye width, fraction of plane width (before eyeScale). */
  eyeSize: number
  /** Fang hints in open mouth (gyarados). */
  fangs: boolean
  /** 'dark' = dark oval eye matching painted style; 'lid' = lids/brows/
   *  pupil-shift only, for species whose painted eyes are large/dark
   *  enough that a second drawn eye reads as a duplicate. */
  eyeMode: 'dark' | 'lid'
  /** Mouth size multiplier (small line, not a blob). */
  mouthScale: number
  /** Brow thickness/opacity multiplier (subtle by default). */
  browScale: number
}

// v2 (2026-12-14 cross-model screenshots): painted Gen-1 eyes are
// dark ovals set wide and LOW on the face. The v1 white-sclera googly
// eye at +/-0.175 read as a second pair of eyes above the painted
// pair (sandshrew/nidoqueen/alakazam). Default is now a smaller dark
// oval, wider spacing, subtle brow, small mouth line.
const DEFAULT_STYLE: FaceStyle = {
  iris: '#3a2a1a', cheekMark: null, beak: false, beakColor: '#e8a33d',
  browBase: 0, eyeScale: 1, fangs: false,
  eyeSpacing: 0.20, eyeSize: 0.115,
  eyeMode: 'dark', mouthScale: 0.72, browScale: 0.65,
}

const BEAK_SPECIES = new Set([
  'pidgey', 'pidgeotto', 'pidgeot', 'spearow', 'fearow', 'farfetchd',
  'doduo', 'dodrio', 'hoothoot', 'noctowl', 'murkrow', 'delibird',
  'skarmory', 'torchic', 'combusken', 'blaziken', 'taillow', 'swellow',
  'wingull', 'pelipper', 'starly', 'staravia', 'staraptor',
])

const STYLE_OVERRIDES: Record<string, Partial<FaceStyle>> = {
  pikachu: { iris: '#2b1c10', cheekMark: '#e3352b', eyeScale: 1.1 },
  raichu: { iris: '#2b1c10', cheekMark: '#e8b93d' },
  bulbasaur: { iris: '#c0272d' },
  ivysaur: { iris: '#c0272d' },
  venusaur: { iris: '#c0272d', browBase: 0.3 },
  squirtle: { iris: '#7a2e35', eyeScale: 1.1 },
  wartortle: { iris: '#7a2e35' },
  blastoise: { iris: '#7a2e35', browBase: 0.35 },
  charmander: { iris: '#1f7a6d', eyeScale: 1.1 },
  charmeleon: { iris: '#1f7a6d', browBase: 0.3 },
  charizard: { iris: '#1f7a6d', browBase: 0.45, fangs: true },
  pidgeotto: { iris: '#1c1c22', browBase: 0.55 },
  pidgeot: { iris: '#1c1c22', browBase: 0.6 },
  gyarados: { iris: '#c0272d', browBase: 0.9, fangs: true, eyeScale: 0.9 },
  oddish: { iris: '#c0272d', eyeScale: 1.15 },
  eevee: { iris: '#4a2c14', eyeScale: 1.15 },
  jigglypuff: { iris: '#1f7a6d', eyeScale: 1.3 },
  meowth: { iris: '#1c1c22', eyeScale: 1.05 },
  psyduck: { iris: '#1c1c22', eyeScale: 0.9 },
  gastly: { iris: '#f2f2f2', browBase: 0.4 },
  gengar: { iris: '#c0272d', browBase: 0.5, fangs: true },
  snorlax: { iris: '#1c1c22', eyeScale: 0.8 },
  dragonite: { iris: '#2b1c10', eyeScale: 1.05 },
  mewtwo: { iris: '#6d3bbf', browBase: 0.5 },
  mew: { iris: '#1f7a8c', eyeScale: 1.2 },
  // Verified problem species (Stephen screenshots 2026-12-14):
  // sandshrew painted eyes are large dark-blue ovals low on the
  // cheeks — lid/brow/pupil-shift only, wider and lower.
  sandshrew: { iris: '#1d3f8f', eyeMode: 'lid', eyeSpacing: 0.24, eyeSize: 0.13, browScale: 0.5, mouthScale: 0.6 },
  sandslash: { iris: '#1d3f8f', eyeMode: 'lid', eyeSpacing: 0.23, eyeSize: 0.12, mouthScale: 0.6 },
  nidoqueen: { iris: '#5a3220', eyeSpacing: 0.22, eyeSize: 0.105, mouthScale: 0.65 },
  nidoking: { iris: '#5a3220', eyeSpacing: 0.22, eyeSize: 0.105, mouthScale: 0.65 },
  // Alakazam: small dark eyes under brow ridge + modelled moustache;
  // a drawn mouth over the moustache read as a black blob.
  alakazam: { iris: '#2b1c10', eyeSpacing: 0.20, eyeSize: 0.09, browBase: 0.25, browScale: 0.5, mouthScale: 0 },
  kadabra: { iris: '#2b1c10', eyeSpacing: 0.20, eyeSize: 0.095, mouthScale: 0.35 },
  abra: { eyeMode: 'lid', eyeSpacing: 0.21, eyeSize: 0.11, mouthScale: 0.5 },
}

export function speciesFaceStyle(species: string): FaceStyle {
  const s = species.toLowerCase()
  const beak = BEAK_SPECIES.has(s)
  return {
    ...DEFAULT_STYLE,
    beak,
    // Avian heads are narrow with eyes high beside the beak base:
    // tighter, smaller eyes so they stay inside the head silhouette.
    ...(beak ? { eyeSpacing: 0.20, eyeSize: 0.10 } : {}),
    ...(STYLE_OVERRIDES[s] ?? {}),
  }
}

/**
 * Per-species registration corrections, derived from Stephen's
 * screenshots + GLB skeleton inspection (2026-12-14). eyeLineShift is
 * in plane-heights (negative = lower, toward the painted eyes);
 * planeScale shrinks the overlay inside the head core. Species not
 * listed use the systematic v2 registration alone.
 */
export interface FaceCorrection {
  planeScale: number
  eyeLineShift: number
  suppress?: boolean
  reason: string
}

export const FACE_CORRECTIONS: Record<string, FaceCorrection> = {
  sandshrew: { planeScale: 0.92, eyeLineShift: -0.16, reason: 'painted eyes low/wide on cheeks; ears inflate head top' },
  sandslash: { planeScale: 0.92, eyeLineShift: -0.14, reason: 'spines/ears inflate head bounds' },
  nidoqueen: { planeScale: 0.90, eyeLineShift: -0.14, reason: 'large ears inflate top; painted eyes lateral/low' },
  nidoking: { planeScale: 0.90, eyeLineShift: -0.14, reason: 'horn/ears inflate head bounds' },
  alakazam: { planeScale: 0.88, eyeLineShift: -0.12, reason: 'pointed ears/crest inflate top; eyes under brow ridge' },
  kadabra: { planeScale: 0.90, eyeLineShift: -0.10, reason: 'ears inflate head bounds' },
  pidgeotto: { planeScale: 0.94, eyeLineShift: -0.06, reason: 'crest inflates top; eyes beside beak base' },
  pikachu: { planeScale: 0.94, eyeLineShift: -0.08, reason: 'long ears inflate head bounds' },
  bulbasaur: { planeScale: 0.94, eyeLineShift: -0.08, reason: 'ears/bulb inflate bounds; eyes lateral' },
  squirtle: { planeScale: 0.96, eyeLineShift: -0.06, reason: 'painted eyes below head centre' },
  gyarados: { planeScale: 0.94, eyeLineShift: -0.05, reason: 'crest/fins inflate bounds; jaw carries mouth' },
  eevee: { planeScale: 0.92, eyeLineShift: -0.10, reason: 'long ears inflate head bounds' },
  charmander: { planeScale: 0.96, eyeLineShift: -0.06, reason: 'painted eyes below head centre' },
  oddish: { planeScale: 0.94, eyeLineShift: -0.08, reason: 'leaves inflate bounds; no head bone' },
  // Gas/ghost species carry a modelled/painted face on the core
  // (gastly white eyes + fanged grin inside the gas cloud, haunter
  // modelled eyes/tongue, koffing painted skull face). The
  // family-fallback overlay plane duplicated it small and high
  // (2026-12-20 Gastly screenshot: tiny misplaced eyes). Suppress
  // the overlay; whole-body/posture expression continues.
  gastly: { planeScale: 1, eyeLineShift: 0, suppress: true, reason: 'modelled face inside gas cloud; overlay duplicates it' },
  haunter: { planeScale: 1, eyeLineShift: 0, suppress: true, reason: 'modelled eyes/tongue; overlay duplicates them' },
  koffing: { planeScale: 1, eyeLineShift: 0, suppress: true, reason: 'painted skull face; overlay duplicates it' },
}

/** Multi-head / multi-body species: one overlay plane cannot register
 *  on several heads (dugtrio screenshot: rotated face on one head).
 *  Overlay suppressed; bone/posture expression continues, labelled. */
export const MULTI_HEAD_SPECIES = new Set([
  'dugtrio', 'doduo', 'dodrio', 'exeggcute', 'magneton', 'weezing',
  'combee', 'vespiquen', 'klink', 'klang', 'klinklang', 'doublade',
  'binacle', 'barbaracle', 'falinks', 'eiscue',
])

export function faceOverlaySuppressed(
  species: string, headBoneNames: string[] = [],
): boolean {
  const s = species.toLowerCase()
  if (MULTI_HEAD_SPECIES.has(s) || auditMultiHead(s)) return true
  if (FACE_CORRECTIONS[s]?.suppress) return true
  // Generic detection: 3+ head bones, or paired L/R heads, or
  // HeadA/HeadB/HeadC-style suffixed heads (dugtrio/dodrio rigs).
  const heads = headBoneNames.filter((n) => /head/i.test(n))
  if (heads.length >= 3) return true
  if (heads.some((n) => /head[abc](\b|_|$)/i.test(n))) return true
  const sided = heads.filter((n) => /(^|[\s_\d])[LR](?=[A-Z])|left|right/i.test(n))
  return sided.length >= 2
}

export function faceCorrection(species: string): FaceCorrection | null {
  // Hand-verified (screenshot-derived) wins; audit-generated
  // appendage-excess correction systematizes the rest of the dex.
  return FACE_CORRECTIONS[species.toLowerCase()]
    ?? auditFaceCorrection(species)
}

/** Drawable face parameters, all derived from OrganismExpression. */
export interface FaceParams {
  eyeOpenLeft: number    // 0 closed .. 1 wide
  eyeOpenRight: number
  pupilX: number         // -1..1 gaze
  pupilY: number         // -1 up .. 1 down
  browAngle: number      // -1 raised/gentle .. +1 angled-in/fierce
  browRaise: number      // 0..1
  mouthCurve: number     // -1 frown .. +1 smile
  mouthOpen: number      // 0..1
  blush: number          // 0..1
  tension: number        // 0..1 (forehead lines, tight mouth)
  puff: number           // 0..1 cheek puff
}

/** Scale an expression's deviation from neutral (viewer intensity). */
export function scaleExpressionIntensity(
  e: OrganismExpression, intensity: number,
): OrganismExpression {
  const k = clamp(intensity, 0, 1.6)
  const n = NEUTRAL_EXPRESSION
  const s = (v: number, base: number) => base + (v - base) * k
  return {
    eyeDirection: e.eyeDirection,
    blinkLeft: clamp01(s(e.blinkLeft, n.blinkLeft)),
    blinkRight: clamp01(s(e.blinkRight, n.blinkRight)),
    jawOpen: clamp01(s(e.jawOpen, n.jawOpen)),
    mouth: clamp(s(e.mouth, n.mouth), -1, 1),
    tension: clamp01(s(e.tension, n.tension)),
    alertness: clamp01(s(e.alertness, n.alertness)),
    droop: clamp01(s(e.droop, n.droop)),
    posture: clamp(s(e.posture, n.posture), -1, 1),
    puff: clamp01(s(e.puff, n.puff)),
    headTilt: s(e.headTilt, n.headTilt),
  }
}

export function faceParamsFromExpression(
  e: OrganismExpression,
  blinkLeft: number,
  blinkRight: number,
  style: FaceStyle,
): FaceParams {
  const gaze = e.eyeDirection
  // Happy/affectionate closed-eye arcs: positive mouth + puff narrows
  // eyes into the classic contented curve even without full blink.
  const contented = clamp01(Math.max(0, e.mouth) * e.puff * 1.4
    + Math.max(0, e.mouth) * (1 - e.alertness) * 0.35)
  const wide = clamp01((e.alertness - 0.55) * 1.2 + e.jawOpen * 0.35)
  const open = (blink: number) => clamp01(
    0.92 + wide * 0.35 - blink * 1.05 - contented * 0.55
    - e.droop * 0.18 - Math.max(0, e.tension - 0.7) * 0.5)
  return {
    eyeOpenLeft: open(blinkLeft),
    eyeOpenRight: open(blinkRight),
    pupilX: clamp(gaze[0] * 1.6, -1, 1),
    pupilY: clamp(-gaze[1] * 1.6, -1, 1),
    browAngle: clamp(style.browBase
      + e.tension * 1.15
      - Math.max(0, e.mouth) * 0.55
      + Math.max(0, -e.mouth) * 0.25
      - e.alertness * 0.15, -1, 1.4),
    browRaise: clamp01(e.alertness * 0.55 + e.jawOpen * 0.45
      + Math.max(0, e.mouth) * 0.2 - e.droop * 0.35),
    mouthCurve: clamp(e.mouth * 1.15 - e.tension * 0.25, -1, 1),
    mouthOpen: clamp01(e.jawOpen * 1.15
      + Math.max(0, e.mouth) * e.alertness * 0.18),
    blush: clamp01(e.puff * 0.85
      + Math.max(0, e.mouth) * (1 - e.tension) * 0.35),
    tension: e.tension,
    puff: e.puff,
  }
}

/**
 * How much facial expression the model's own rig can actually show,
 * 0..1. Blendshapes are the only full actuator; jaw/eye/ear bones are
 * partial. Sampled Gen-1 models score 0–0.35 — hence the overlay.
 */
export function facialControlStrength(rig: {
  blendshapes: { semantic: string }[]
  byComponent: Partial<Record<string, unknown[]>>
}): number {
  let score = 0
  const semantics = new Set(rig.blendshapes.map((b) => b.semantic))
  if (semantics.has('blink')) score += 0.3
  if (semantics.has('mouth')) score += 0.3
  if (semantics.has('jaw')) score += 0.15
  if (semantics.has('brow')) score += 0.15
  if (semantics.has('cheek')) score += 0.1
  if ((rig.byComponent.jaw?.length ?? 0) > 0) score += 0.2
  if ((rig.byComponent.eyes?.length ?? 0) > 0) score += 0.2
  if ((rig.byComponent.ears?.length ?? 0) > 0) score += 0.08
  if ((rig.byComponent.head?.length ?? 0) > 0) score += 0.07
  return clamp01(score)
}

export interface ResolvedFaceMode {
  overlay: boolean
  /** Overlay opacity: hybrid fades as bone controls get stronger. */
  overlayOpacity: number
  bones: boolean
}

export function resolveFaceMode(
  mode: FaceMode, strength: number,
): ResolvedFaceMode {
  if (mode === 'bones') return { overlay: false, overlayOpacity: 0, bones: true }
  if (mode === 'overlay') {
    return { overlay: true, overlayOpacity: 1, bones: false }
  }
  // Hybrid: overlay carries what bones cannot; strong rigs need less.
  return {
    overlay: true,
    overlayOpacity: clamp(1.05 - strength * 0.75, 0.35, 1),
    bones: true,
  }
}

// ---------------------------------------------------------------------
// Face registration: where the overlay plane sits on the head.
//
// 2026-12-14 screenshot bug: plane width came from a family heuristic
// (0.30 x display height for avians) while Pidgeotto's real head is
// ~0.19 x display height, eyes were drawn at +/-0.20 plane widths
// with 0.20-width eyes, and the plane floated 0.40 widths in front
// of the head bone — googly eyes outside the head silhouette.
// Registration now prefers MEASURED head geometry (skinned vertices
// weighted to the head subtree, see UpaasAnimator.measureHeadMetrics)
// and clamps the plane to the measured head width; the family
// heuristic is only a fallback for headless/static rigs, with
// narrower factors. Pure functions here are selftested.
// ---------------------------------------------------------------------

/** Eye line as a fraction of plane height from the top. */
export const FACE_EYE_Y = 0.46

export interface FaceLayout {
  eyeCenter: number   // fraction of plane width from centre
  eyeWidth: number    // fraction of plane width
  eyeOuter: number    // outermost eye/lash extent, fraction of width
}

export function faceLayout(style: FaceStyle): FaceLayout {
  const eyeWidth = style.eyeSize * style.eyeScale
  return {
    eyeCenter: style.eyeSpacing,
    eyeWidth,
    // Lash flick extends to 0.62 eye-widths from eye centre.
    eyeOuter: style.eyeSpacing + eyeWidth * 0.62,
  }
}

/** Measured head geometry in body-local rest units, relative to the
 *  head bone origin. Null when unmeasurable (no head bone / static). */
export interface HeadMetrics {
  width: number
  height: number
  /** Median head centre x relative to head bone. */
  centerX: number
  /** Eye-line y relative to head bone. */
  eyeLineY: number
  /** Face surface z (forward) relative to head bone. */
  frontOffset: number
  samples: number
}

export interface FaceRegistration {
  planeWidth: number
  planeHeight: number
  /** Anchor offsets from head bone: right / up / forward. */
  anchorRight: number
  anchorUp: number
  anchorForward: number
  source: 'measured' | 'family-fallback'
}

const FALLBACK_HEAD_FACTOR: Record<string, number> = {
  avian: 0.23, bipedal: 0.30, quadrupedal: 0.28, aquatic: 0.30,
  serpentine: 0.24, insectoid: 0.28, plant: 0.34, floating: 0.44,
  'multi-limbed': 0.30, amorphous: 0.40,
}

export function resolveFaceRegistration(
  metrics: HeadMetrics | null,
  displayHeight: number,
  family: string,
  species = '',
): FaceRegistration {
  const dh = Math.max(0.1, displayHeight)
  const corr = faceCorrection(species)
  const planeScale = corr?.planeScale ?? 1
  const eyeShift = corr?.eyeLineShift ?? 0
  if (metrics
    && metrics.width > dh * 0.05 && metrics.width < dh * 0.72
    && metrics.height > dh * 0.04 && metrics.height < dh * 0.85) {
    // Plane never wider than the measured head: eyes (outer extent
    // <=0.30 plane widths) stay well inside the silhouette.
    const planeWidth = metrics.width * 0.98 * planeScale
    const planeHeight = clamp(metrics.height,
      planeWidth * 0.7, planeWidth * 1.3)
    const front = metrics.frontOffset > planeWidth * 0.08
      ? Math.min(metrics.frontOffset, planeWidth * 0.85)
      : planeWidth * 0.34
    return {
      planeWidth,
      planeHeight,
      anchorRight: clamp(metrics.centerX,
        -planeWidth * 0.25, planeWidth * 0.25),
      // Plane centre such that canvas eye line lands on measured
      // eye line.
      anchorUp: metrics.eyeLineY - (0.5 - FACE_EYE_Y) * planeHeight
        + eyeShift * planeHeight,
      anchorForward: front + planeWidth * 0.015,
      source: 'measured',
    }
  }
  const planeWidth = dh * (FALLBACK_HEAD_FACTOR[family] ?? 0.30) * planeScale
  return {
    planeWidth,
    planeHeight: planeWidth,
    anchorRight: 0,
    anchorUp: planeWidth * (0.02 + eyeShift),
    anchorForward: planeWidth * 0.34,
    source: 'family-fallback',
  }
}

// ---------------------------------------------------------------------
// Canvas drawing. Coordinate space: unit square, face centred.
// Drawn features only (transparent elsewhere) so the model's own
// texture/cheeks show through around them.
// ---------------------------------------------------------------------

type Ctx = CanvasRenderingContext2D

function drawEye(
  ctx: Ctx, cx: number, cy: number, w: number, open: number,
  pupilX: number, pupilY: number, style: FaceStyle, side: -1 | 1,
): void {
  // v2: dark oval eye matching the texture-painted style. The v1
  // white-sclera googly eye clashed with painted dark eyes and read
  // as a duplicate pair (sandshrew/alakazam screenshots). In 'lid'
  // mode (large painted eyes) only lids/brow/pupil-shift draw, so
  // expression rides the painted eye instead of duplicating it.
  const h = w * 1.35
  const openH = Math.max(0.02, open) * h
  if (style.eyeMode === 'dark') {
    ctx.save()
    ctx.beginPath()
    ctx.ellipse(cx, cy, w / 2, Math.max(openH / 2, w * 0.04), 0, 0, Math.PI * 2)
    ctx.clip()
    ctx.fillStyle = '#171216'
    ctx.fillRect(cx - w / 2, cy - h / 2, w, h)
    if (open > 0.12) {
      // Iris tint low in the oval (painted-eye style), pupil shift
      // carries gaze; highlight moves with it.
      const ix = cx + pupilX * w * 0.16
      const iy = cy + openH * 0.16 + pupilY * h * 0.10
      ctx.beginPath()
      ctx.ellipse(ix, iy, w * 0.30, openH * 0.34, 0, 0, Math.PI * 2)
      ctx.fillStyle = style.iris
      ctx.fill()
      ctx.beginPath()
      ctx.arc(ix - w * 0.13, cy - openH * 0.20, w * 0.11, 0, Math.PI * 2)
      ctx.fillStyle = 'rgba(255,255,255,0.95)'
      ctx.fill()
      ctx.beginPath()
      ctx.arc(ix + w * 0.15, cy + openH * 0.16, w * 0.055, 0, Math.PI * 2)
      ctx.fillStyle = 'rgba(255,255,255,0.65)'
      ctx.fill()
    }
    ctx.restore()
  } else if (open > 0.12) {
    // Lid mode: shifting highlight only — gaze without a second eye.
    ctx.save()
    ctx.beginPath()
    ctx.arc(cx + pupilX * w * 0.18 - w * 0.10,
      cy - openH * 0.18 + pupilY * h * 0.08, w * 0.09, 0, Math.PI * 2)
    ctx.fillStyle = 'rgba(255,255,255,0.9)'
    ctx.fill()
    ctx.restore()
  }
  // Upper lid line: thickness/angle carries expression + blink.
  ctx.save()
  ctx.beginPath()
  const lidY = cy - openH / 2
  ctx.moveTo(cx - w / 2, cy - openH * 0.10)
  ctx.quadraticCurveTo(cx, lidY - w * 0.08, cx + w / 2, cy - openH * 0.10)
  ctx.strokeStyle = 'rgba(24,20,18,0.88)'
  ctx.lineWidth = w * (open < 0.25 ? 0.09 : 0.06)
  ctx.lineCap = 'round'
  ctx.stroke()
  if (open < 0.25) {
    // Closed-eye arc (blink/contented/sleepy).
    ctx.beginPath()
    ctx.moveTo(cx - w * 0.42, cy)
    ctx.quadraticCurveTo(cx, cy + w * 0.16, cx + w * 0.42, cy)
    ctx.lineWidth = w * 0.07
    ctx.stroke()
  }
  ctx.restore()
  void side
}

function drawBrow(
  ctx: Ctx, cx: number, cy: number, w: number,
  angle: number, raise: number, side: -1 | 1, scale = 1,
): void {
  // angle + : inner end drops (fierce); - : inner end rises (sad/soft)
  const innerDrop = angle * w * 0.34
  const y = cy - raise * w * 0.30
  ctx.save()
  ctx.beginPath()
  ctx.moveTo(cx - side * w * 0.52, y + innerDrop)
  ctx.quadraticCurveTo(
    cx, y - w * 0.10 + innerDrop * 0.35,
    cx + side * w * 0.52, y - innerDrop * 0.45)
  ctx.strokeStyle = `rgba(30,24,20,${0.55 * scale + 0.2})`
  ctx.lineWidth = w * 0.075 * scale
  ctx.lineCap = 'round'
  ctx.stroke()
  ctx.restore()
}

function drawMouth(
  ctx: Ctx, cx: number, cy: number, w: number,
  p: FaceParams, style: FaceStyle,
): void {
  ctx.save()
  if (style.beak) {
    // Beak species already HAVE a modelled beak (and usually a jaw
    // bone that animates it). Drawing a second filled beak over it
    // was the misplaced-duplicate bug in Stephen's 2026-12-14
    // screenshot. Overlay only hints the lower mandible dropping
    // when the mouth opens, plus a subtle expression line.
    const bw = w * 1.15
    const drop = p.mouthOpen * w * 0.55
    ctx.strokeStyle = 'rgba(70,42,14,0.75)'
    ctx.lineWidth = w * 0.055
    ctx.lineCap = 'round'
    if (p.mouthOpen > 0.08) {
      ctx.beginPath()
      ctx.moveTo(-bw / 2, drop * 0.2)
      ctx.quadraticCurveTo(0, w * 0.34 + drop, bw / 2, drop * 0.2)
      ctx.stroke()
    } else if (Math.abs(p.mouthCurve) > 0.25) {
      ctx.beginPath()
      ctx.moveTo(-bw * 0.32, -p.mouthCurve * w * 0.05)
      ctx.quadraticCurveTo(0, p.mouthCurve * w * 0.16,
        bw * 0.32, -p.mouthCurve * w * 0.05)
      ctx.stroke()
    }
    ctx.restore()
    return
  }
  const mw = w * (0.92 + Math.abs(p.mouthCurve) * 0.3 + p.puff * 0.12)
  const curve = p.mouthCurve * w * 0.42
  if (p.mouthOpen > 0.14) {
    const oh = w * (0.16 + p.mouthOpen * 0.62)
    ctx.beginPath()
    ctx.moveTo(cx - mw / 2, cy - curve * 0.35)
    ctx.quadraticCurveTo(cx, cy + oh, cx + mw / 2, cy - curve * 0.35)
    ctx.quadraticCurveTo(cx, cy + oh * 0.28 - curve * 0.5,
      cx - mw / 2, cy - curve * 0.35)
    ctx.fillStyle = 'rgba(74,32,40,0.92)'
    ctx.fill()
    // Tongue hint when open wide and happy.
    if (p.mouthOpen > 0.45 && p.mouthCurve > -0.2) {
      ctx.beginPath()
      ctx.ellipse(cx, cy + oh * 0.62, mw * 0.26, oh * 0.22, 0, 0, Math.PI * 2)
      ctx.fillStyle = '#d97b8c'
      ctx.fill()
    }
    if (style.fangs) {
      ctx.fillStyle = '#fdfdf8'
      for (const s of [-1, 1] as const) {
        ctx.beginPath()
        ctx.moveTo(cx + s * mw * 0.34, cy - curve * 0.3)
        ctx.lineTo(cx + s * mw * 0.22, cy - curve * 0.3)
        ctx.lineTo(cx + s * mw * 0.28, cy + oh * 0.42)
        ctx.closePath()
        ctx.fill()
      }
    }
    ctx.strokeStyle = 'rgba(40,22,24,0.85)'
    ctx.lineWidth = w * 0.05
    ctx.stroke()
  } else {
    ctx.beginPath()
    ctx.moveTo(cx - mw / 2, cy - curve * 0.4)
    ctx.quadraticCurveTo(cx, cy + curve, cx + mw / 2, cy - curve * 0.4)
    ctx.strokeStyle = 'rgba(40,26,24,0.92)'
    ctx.lineWidth = w * (0.05 + p.tension * 0.028)
    ctx.lineCap = 'round'
    ctx.stroke()
    // Tight/angry mouth corner ticks.
    if (p.tension > 0.65) {
      ctx.lineWidth = w * 0.045
      for (const s of [-1, 1] as const) {
        ctx.beginPath()
        ctx.moveTo(cx + s * mw / 2, cy - curve * 0.4)
        ctx.lineTo(cx + s * mw * 0.60, cy - curve * 0.4 + w * 0.10)
        ctx.stroke()
      }
    }
  }
  ctx.restore()
}

function shade(hex: string, amt: number): string {
  const n = parseInt(hex.slice(1), 16)
  const r = clamp((n >> 16) + amt, 0, 255)
  const g = clamp(((n >> 8) & 0xff) + amt, 0, 255)
  const b = clamp((n & 0xff) + amt, 0, 255)
  return `rgb(${r},${g},${b})`
}

/** Draw the full expressive face into a square canvas context. */
export function drawFace(
  ctx: Ctx, size: number, p: FaceParams, style: FaceStyle,
): void {
  ctx.clearRect(0, 0, size, size)
  const u = size / 256
  const eyeW = size * style.eyeSize * style.eyeScale
  const eyeY = size * FACE_EYE_Y
  const eyeDX = size * style.eyeSpacing
  const cx = size / 2

  // Blush / cheek marks under the eyes.
  for (const s of [-1, 1] as const) {
    const bx = cx + s * size * 0.27
    const by = size * 0.60
    if (style.cheekMark) {
      ctx.save()
      ctx.globalAlpha = 0.55
      ctx.beginPath()
      ctx.arc(bx, by, size * 0.058 * (1 + p.puff * 0.15), 0, Math.PI * 2)
      ctx.fillStyle = style.cheekMark
      ctx.fill()
      ctx.restore()
    } else if (p.blush > 0.06) {
      ctx.save()
      ctx.globalAlpha = p.blush * 0.32
      const grad = ctx.createRadialGradient(bx, by, 2 * u, bx, by, size * 0.105)
      grad.addColorStop(0, 'rgba(244,130,150,0.9)')
      grad.addColorStop(1, 'rgba(244,130,150,0)')
      ctx.fillStyle = grad
      ctx.beginPath()
      ctx.arc(bx, by, size * 0.105, 0, Math.PI * 2)
      ctx.fill()
      ctx.restore()
    }
  }

  drawEye(ctx, cx - eyeDX, eyeY, eyeW, p.eyeOpenLeft,
    p.pupilX, p.pupilY, style, -1)
  drawEye(ctx, cx + eyeDX, eyeY, eyeW, p.eyeOpenRight,
    p.pupilX, p.pupilY, style, 1)
  drawBrow(ctx, cx - eyeDX, eyeY - eyeW * 0.82, eyeW,
    p.browAngle, p.browRaise, -1, style.browScale)
  drawBrow(ctx, cx + eyeDX, eyeY - eyeW * 0.82, eyeW,
    p.browAngle, p.browRaise, 1, style.browScale)

  // Forehead tension lines when straining/angry.
  if (p.tension > 0.72) {
    ctx.save()
    ctx.strokeStyle = `rgba(40,30,26,${(p.tension - 0.72) * 1.4})`
    ctx.lineWidth = 2.2 * u
    ctx.lineCap = 'round'
    for (const s of [-1, 1] as const) {
      ctx.beginPath()
      ctx.moveTo(cx + s * size * 0.04, size * 0.20)
      ctx.lineTo(cx + s * size * 0.062, size * 0.28)
      ctx.stroke()
    }
    ctx.restore()
  }

  if (style.mouthScale > 0) {
    drawMouth(ctx, cx, size * 0.69, size * 0.15 * style.mouthScale, p, style)
  }
}
