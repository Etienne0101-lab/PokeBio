// expressive — UPAAS habitat integration layer (organic expression).
//
// Translates live OSIA emotional state + directional relationship
// context + physiology into bounded, smoothly-varying body-language
// parameters for the living-world habitat: posture (crouch / puff /
// head height), gait modifiers (a fearful walk differs from a
// confident walk), gaze, ear/tail carriage proxies, facial morph
// drives where the model supports them, and timed social displays
// (greeting / threat / affection / play-bow / startle).
//
// Presentation layer only: the simulation (backend OSIA + behaviour
// selection) remains authoritative for *why*; this module only
// decides *how it looks* between sim ticks. Every mapping is a
// deterministic pure function of its inputs — no RNG — so identical
// state always produces identical expression.
//
// UPAAS core contract (concurrent agent, organism3d/upaas/): anatomy
// profile, expression params, secondary motion, IK helpers. When the
// core module is present its expression derivation refines these
// parameters; when absent (or its shape differs) this layer runs
// standalone over the existing UCAS procedural animator. The active
// source is reported honestly to the habitat label — never silently
// claimed.
import type { GoalKind, LocomotionFamily, Vec3 } from './contracts'
import type { RelVector } from '../../lib/social'

export type FidelityLevel = 0 | 1 | 2 | 3

export type DisplayKind =
  | 'none' | 'greeting' | 'threat' | 'affection' | 'play-bow' | 'startle'

export interface EmotionInput {
  /** -1..1 experienced outcome (OSIA valence). */
  valence: number
  /** 0..1 activation. */
  arousal: number
  /** 0..1 felt control. */
  dominance: number
  /** Discrete OSIA dimensions 0..1, keyed by name (fear, affection…). */
  dimensions: Record<string, number>
  dominant?: string
  /** Where this came from — surfaced in the habitat label. */
  source: 'osia-detail' | 'osia-network' | 'physiology'
}

export type RelationshipKind =
  | 'friend' | 'rival' | 'parent' | 'offspring' | 'sibling' | 'mate'
  | 'neutral' | 'none'

export interface RelationshipContext {
  kind: RelationshipKind
  otherId: string | null
  otherSpecies?: string
  distanceM: number
  vector: RelVector
}

/** Bounded body-language parameters consumed by OrganismModel's
 *  posture wrapper + facial morph drive. All ranges documented;
 *  producers clamp, consumers may trust. */
export interface ExpressionParams {
  /** 0 upright .. 1 deep crouch (fear / submission / fatigue). */
  crouch: number
  /** 0 sleek .. 1 puffed-up threat/confidence display. */
  puff: number
  /** -1 head low .. 1 head high (dominance / alertness). */
  headHeight: number
  /** Radians, + pitch down (play-bow / grazing attention). */
  headPitch: number
  /** Radians, gaze/head yaw offset toward the gaze target. */
  gazeYaw: number
  /** -1 tucked .. 1 raised/wagging carriage proxy. */
  tailCarriage: number
  /** -1 pinned back .. 1 pricked forward. */
  earPosition: number
  /** 0 relaxed .. 1 tense brow/facial tension (morph drive). */
  browTension: number
  /** 0 closed .. 1 wide (morph drive; blink handled by consumer). */
  eyeOpen: number
  /** 0 closed .. 1 open (morph drive; calls / threat / play). */
  jawOpen: number
  /** Cheek puff 0..1 (morph drive, e.g. Pikachu cheek sacs). */
  cheekPuff: number
  /** Multiplier on desired velocity 0.7..1.3. */
  gaitSpeed: number
  /** Multiplier on animation gait rate 0.7..1.4. */
  stride: number
  /** Vertical bounce amplitude multiplier 0.4..1.8. */
  bounce: number
  /** Head-bob amplitude 0..1. */
  headBob: number
  /** Balance lean radians (analytic physics, signed roll). */
  leanRoll: number
  /** Landing/bump squash impulse -0.35..0.2 (decays). */
  squash: number
  display: DisplayKind
  /** 0..1 display strength (envelope applied by caller). */
  displayIntensity: number
  /** Short honest label of the dominant driver, for UI/debug. */
  label: string
}

export const NEUTRAL_EXPRESSION: ExpressionParams = {
  crouch: 0.08, puff: 0.1, headHeight: 0, headPitch: 0, gazeYaw: 0,
  tailCarriage: 0.1, earPosition: 0.1, browTension: 0.15,
  eyeOpen: 0.85, jawOpen: 0.03, cheekPuff: 0.05,
  gaitSpeed: 1, stride: 1, bounce: 1, headBob: 0.3,
  leanRoll: 0, squash: 0, display: 'none', displayIntensity: 0,
  label: 'neutral',
}

const clamp = (v: number, lo: number, hi: number) =>
  Math.max(lo, Math.min(hi, Number.isFinite(v) ? v : lo))
const clamp01 = (v: number) => clamp(v, 0, 1)
const lerp = (a: number, b: number, t: number) => a + (b - a) * t

function dim(e: EmotionInput, name: string, fallback = 0): number {
  const v = e.dimensions[name]
  return v === undefined ? fallback : clamp01(v)
}

/** Emotion from physiology + traits alone, when OSIA state for this
 *  organism is unavailable (network not loaded / organism absent).
 *  Labelled 'physiology' — an honest proxy, never presented as OSIA. */
export function emotionFromPhysiology(input: {
  energy: number; stress: number; hunger: number; hydration: number
  traits: Record<string, number>; sleepState: string | null
}): EmotionInput {
  const fatigue = clamp01(1 - input.energy)
  const fear = clamp01(input.stress * 0.8)
  const contentment = clamp01(
    0.55 * input.energy + 0.25 * input.hydration
    - 0.35 * input.hunger - 0.3 * input.stress)
  const curiosity = clamp01(input.traits.curiosity ?? 0.45)
  const courage = clamp01(input.traits.courage ?? 0.5)
  return {
    valence: clamp(contentment - fear - fatigue * 0.3, -1, 1),
    arousal: clamp01(0.25 + input.stress * 0.5 + curiosity * 0.2
      - fatigue * 0.25),
    dominance: clamp01(0.3 + courage * 0.45 - fear * 0.3),
    dimensions: {
      fear, anxiety: clamp01(input.stress * 0.6), contentment,
      curiosity, confidence: courage,
      happiness: clamp01(contentment * 0.8),
      affection: clamp01((input.traits.sociability ?? 0.5) * 0.4),
      sadness: clamp01(fatigue * 0.35),
    },
    dominant: input.sleepState === 'asleep' ? 'sleep' : undefined,
    source: 'physiology',
  }
}

/** Classify a directional relationship edge + proximity. Kinship
 *  (parent/offspring/sibling/mate) outranks affinity classification. */
export function classifyRelationship(
  vector: RelVector, kinship: string | undefined, types: string[],
): RelationshipKind {
  const kin = (kinship ?? '').toLowerCase()
  if (kin === 'parent') return 'parent'
  if (kin === 'offspring') return 'offspring'
  if (kin === 'sibling') return 'sibling'
  if (kin === 'mate') return 'mate'
  const t = types.join(' ').toLowerCase()
  if (/parent/.test(t)) return 'parent'
  if (/offspring/.test(t)) return 'offspring'
  const warm = Math.max(vector.affection ?? 0, vector.trust ?? 0,
    vector.cooperation ?? 0)
  const cold = Math.max(vector.hostility ?? 0, vector.competition ?? 0)
  if (warm >= 0.32 && warm >= cold) return 'friend'
  if (cold >= 0.32 && cold > warm) return 'rival'
  if ((vector.fear ?? 0) >= 0.4) return 'rival'
  return 'neutral'
}

export interface ExpressionContext {
  emotion: EmotionInput
  energy: number
  stress: number
  sleepState: string | null
  traits: Record<string, number>
  goalKind: GoalKind | null
  /** Currently dwelling at an interaction point (eat/drink/rest/play). */
  dwelling: boolean
  moving: boolean
  relationship: RelationshipContext
  /** Timed display from a communication event / startle, if active. */
  activeDisplay: { kind: DisplayKind; intensity: number } | null
  family: LocomotionFamily
}

/**
 * Deterministic emotion → body-language mapping. Bounded modifiers:
 * fear crouches/pins/slows-or-darts, confidence raises the head and
 * lengthens stride, affection softens toward friends, fatigue drops
 * everything, curiosity pricks ears and bobs the head. Relationship
 * context modulates only in proximity (friend softens, rival tenses).
 */
export function expressionFromState(ctx: ExpressionContext): ExpressionParams {
  const e = ctx.emotion
  const fear = dim(e, 'fear')
  const anxiety = dim(e, 'anxiety')
  const anger = dim(e, 'anger')
  const defensiveness = dim(e, 'defensiveness')
  const happiness = dim(e, 'happiness', clamp01(e.valence))
  const contentment = dim(e, 'contentment', 0.3)
  const excitement = dim(e, 'excitement')
  const affection = dim(e, 'affection')
  const curiosity = dim(e, 'curiosity', ctx.traits.curiosity ?? 0.45)
  const confidence = dim(e, 'confidence', e.dominance)
  const sadness = dim(e, 'sadness')
  const fatigue = clamp01(1 - ctx.energy)
  const asleep = ctx.sleepState === 'asleep'
  const drowsy = ctx.sleepState === 'drowsy'

  const rel = ctx.relationship
  const near = rel.otherId !== null && rel.distanceM < 14
  const friendNear = near && (rel.kind === 'friend' || rel.kind === 'mate'
    || rel.kind === 'sibling')
  const rivalNear = near && rel.kind === 'rival'
  const kinNear = near && (rel.kind === 'parent' || rel.kind === 'offspring')

  let crouch = 0.06 + fear * 0.55 + anxiety * 0.3 + sadness * 0.25
    + fatigue * 0.22 - confidence * 0.12
  let puff = 0.08 + defensiveness * 0.45 + anger * 0.4
    + (rivalNear ? 0.3 : 0) + excitement * 0.15 - fear * 0.25
  let headHeight = clamp(
    (e.dominance - 0.5) * 1.1 + confidence * 0.45 + curiosity * 0.25
    - fear * 0.7 - fatigue * 0.5 - sadness * 0.4, -1, 1)
  let earPosition = clamp(
    curiosity * 0.7 + excitement * 0.4 + confidence * 0.3
    - fear * 0.9 - anxiety * 0.5 - fatigue * 0.3, -1, 1)
  let tailCarriage = clamp(
    happiness * 0.6 + affection * 0.5 + excitement * 0.4
    + confidence * 0.3 - fear * 0.95 - sadness * 0.4, -1, 1)
  let browTension = clamp01(
    anger * 0.7 + defensiveness * 0.55 + fear * 0.45 + anxiety * 0.4
    - contentment * 0.3)
  let eyeOpen = clamp01(
    0.82 + excitement * 0.18 + fear * 0.15 + curiosity * 0.1
    - fatigue * 0.45 - contentment * 0.12)
  let jawOpen = clamp01(anger * 0.35 + excitement * 0.18 + fear * 0.12)
  let cheekPuff = clamp01(excitement * 0.35 + defensiveness * 0.3
    + happiness * 0.2)

  // Gait: fearful = low, short, quick-or-frozen; confident = long
  // stride, upright bounce; fatigued = slow drag; excited = springy.
  let gaitSpeed = clamp(
    1 + excitement * 0.18 + confidence * 0.08 - fatigue * 0.28
    - sadness * 0.15 + (ctx.goalKind === 'flee' ? fear * 0.25 : -fear * 0.12),
    0.7, 1.3)
  let stride = clamp(
    1 + confidence * 0.25 + excitement * 0.15 - fear * 0.3
    - fatigue * 0.25, 0.7, 1.4)
  let bounce = clamp(
    1 + happiness * 0.45 + excitement * 0.5
    + (ctx.traits.playfulness ?? 0.5) * 0.25
    - fear * 0.45 - fatigue * 0.5 - sadness * 0.3, 0.4, 1.8)
  let headBob = clamp01(0.25 + curiosity * 0.55 + excitement * 0.3
    - fatigue * 0.2)

  if (friendNear) {
    crouch -= 0.12; puff -= 0.15; tailCarriage += 0.3
    earPosition += 0.15; browTension -= 0.2; bounce += 0.2
    jawOpen += affection * 0.12
  }
  if (kinNear) {
    crouch -= 0.08; tailCarriage += 0.2; browTension -= 0.15
  }
  if (rivalNear) {
    crouch += defensiveness * 0.2; headHeight += confidence * 0.3
    browTension += 0.25; jawOpen += anger * 0.2 + 0.08
    earPosition -= 0.3; gaitSpeed -= 0.06
  }
  if (ctx.goalKind === 'food' || ctx.goalKind === 'water') {
    headBob += 0.25
    if (ctx.dwelling) jawOpen = Math.max(jawOpen, 0.3)
  }
  if (asleep) {
    crouch = 0.55; puff = 0.05; headHeight = -0.7; earPosition = -0.3
    tailCarriage = -0.2; eyeOpen = 0.02; jawOpen = 0.02
    gaitSpeed = 0.7; bounce = 0.4; headBob = 0; browTension = 0.02
  } else if (drowsy) {
    crouch += 0.2; headHeight -= 0.35; eyeOpen *= 0.45; bounce *= 0.6
  }

  // Display resolution: explicit timed display (communication event /
  // startle) wins; otherwise social context can raise a soft display.
  let display: DisplayKind = 'none'
  let displayIntensity = 0
  if (ctx.activeDisplay && ctx.activeDisplay.intensity > 0.02) {
    display = ctx.activeDisplay.kind
    displayIntensity = clamp01(ctx.activeDisplay.intensity)
  } else if (!asleep && friendNear && rel.distanceM < 7
    && (ctx.goalKind === 'social' || ctx.dwelling)) {
    const playful = (ctx.traits.playfulness ?? 0.5) > 0.55
    display = playful && !ctx.moving ? 'play-bow' : 'affection'
    displayIntensity = clamp01(0.35 + affection * 0.5)
  } else if (!asleep && rivalNear && rel.distanceM < 6
    && (defensiveness > 0.35 || anger > 0.3)) {
    display = 'threat'
    displayIntensity = clamp01(0.3 + defensiveness * 0.5 + anger * 0.4)
  }

  // Display envelopes reshape posture (bounded, on top of emotion).
  const di = displayIntensity
  if (display === 'greeting') {
    headHeight += 0.35 * di; earPosition += 0.4 * di
    tailCarriage += 0.45 * di; bounce += 0.35 * di; jawOpen += 0.15 * di
  } else if (display === 'threat') {
    puff += 0.45 * di; crouch += 0.18 * di; browTension += 0.4 * di
    jawOpen += 0.35 * di; earPosition -= 0.5 * di; headHeight += 0.2 * di
  } else if (display === 'affection') {
    crouch -= 0.1 * di; tailCarriage += 0.4 * di; earPosition += 0.25 * di
    browTension -= 0.25 * di; eyeOpen -= 0.15 * di; cheekPuff += 0.2 * di
  } else if (display === 'play-bow') {
    crouch += 0.35 * di; tailCarriage += 0.55 * di; bounce += 0.3 * di
    jawOpen += 0.2 * di; earPosition += 0.3 * di
  } else if (display === 'startle') {
    crouch += 0.3 * di; earPosition += 0.6 * di; eyeOpen += 0.2 * di
    puff += 0.3 * di; jawOpen += 0.2 * di
  }

  const drivers: [string, number][] = [
    ['fear', fear], ['anger', anger], ['excitement', excitement],
    ['affection', affection], ['curiosity', curiosity],
    ['contentment', contentment], ['fatigue', fatigue],
    ['sadness', sadness], ['confidence', confidence],
  ]
  drivers.sort((a, b) => b[1] - a[1])
  const label = asleep ? 'asleep'
    : display !== 'none' ? `${display} · ${drivers[0][0]}`
    : friendNear ? `with friend · ${drivers[0][0]}`
    : rivalNear ? `rival near · ${drivers[0][0]}`
    : drivers[0][0]

  return {
    crouch: clamp01(crouch), puff: clamp01(puff),
    headHeight: clamp(headHeight, -1, 1),
    headPitch: display === 'play-bow' ? 0.45 * di
      : clamp(-headHeight * 0.18 + crouch * 0.12, -0.3, 0.5),
    gazeYaw: 0, // filled by caller (needs geometry)
    tailCarriage: clamp(tailCarriage, -1, 1),
    earPosition: clamp(earPosition, -1, 1),
    browTension: clamp01(browTension), eyeOpen: clamp01(eyeOpen),
    jawOpen: clamp01(jawOpen), cheekPuff: clamp01(cheekPuff),
    gaitSpeed, stride, bounce, headBob: clamp01(headBob),
    leanRoll: 0, squash: 0,
    display, displayIntensity: di, label,
  }
}

const SMOOTH_KEYS = [
  'crouch', 'puff', 'headHeight', 'headPitch', 'gazeYaw',
  'tailCarriage', 'earPosition', 'browTension', 'eyeOpen', 'jawOpen',
  'cheekPuff', 'gaitSpeed', 'stride', 'bounce', 'headBob',
  'leanRoll', 'squash', 'displayIntensity',
] as const

/** Exponential smoothing toward target (~0.45s posture, faster for
 *  startle/squash impulses) so emotion changes never pop. */
export function smoothExpression(
  prev: ExpressionParams, target: ExpressionParams, dt: number,
): ExpressionParams {
  const out: ExpressionParams = { ...target }
  for (const k of SMOOTH_KEYS) {
    const tau = k === 'squash' || k === 'gazeYaw' ? 0.14
      : target.display === 'startle' ? 0.1 : 0.45
    const a = 1 - Math.exp(-Math.max(0, dt) / tau)
    out[k] = lerp(prev[k], target[k], a)
  }
  return out
}

/** Communication intent → sender display. Receiver gets gaze +
 *  (threat/danger) startle-lean. Deterministic keyword mapping over
 *  the PUCP semantic intent vocabulary. */
export function displayForIntent(
  intent: string | undefined, urgency = 0,
): { sender: DisplayKind; receiver: DisplayKind } {
  const k = (intent ?? '').toLowerCase()
  if (/greet|hello|acknowledg|welcome/.test(k)) {
    return { sender: 'greeting', receiver: 'greeting' }
  }
  if (/threat|territor|warning_display|defend|anger|frustrat/.test(k)) {
    return { sender: 'threat', receiver: urgency >= 0.6 ? 'startle' : 'none' }
  }
  if (/danger|alarm|predator|warning/.test(k)) {
    return { sender: 'threat', receiver: 'startle' }
  }
  if (/affection|bond|happy|content|court|mate|care|protect|share|cooperat/.test(k)) {
    return { sender: 'affection', receiver: 'affection' }
  }
  if (/play|invit|social|join/.test(k)) {
    return { sender: 'play-bow', receiver: 'greeting' }
  }
  if (/curios|investigat|discover|resource|food|water|follow|come/.test(k)) {
    return { sender: 'greeting', receiver: 'none' }
  }
  return { sender: 'none', receiver: 'none' }
}

// ---------------------------------------------------------------------
// Fidelity LOD (UPAAS L0–L3)
// ---------------------------------------------------------------------

export interface FidelityInput {
  /** Camera distance, metres. */
  distanceM: number
  /** Rank among full-model organisms by distance (0 = nearest). */
  fullRank: number
  isFullModel: boolean
  selected: boolean
  /** Inside camera frustum (caller computes; true when unknown). */
  inFrustum: boolean
  prev: FidelityLevel
}

/**
 * L0 selected / nearest full models: full expression + facial + IK
 *   proxies, every frame.
 * L1 other full models: skeletal + secondary expression, every frame
 *   (posture only, facial morphs skipped by consumer).
 * L2 billboards / distant: simplified locomotion, reduced update
 *   rate (caller throttles sense/goal/movement).
 * L3 far / off-frustum: suspended; caller resyncs on return.
 * Rank-based L0 guarantees expressive detail is visible even in the
 * 240 m overview where absolute distances are large; distance
 * hysteresis (enter/exit bands) prevents level flapping.
 */
export function assignFidelity(input: FidelityInput): FidelityLevel {
  const { distanceM: d, fullRank, isFullModel, selected, inFrustum, prev } = input
  if (selected) return 0
  if (!inFrustum && d > 60) return 3
  if (isFullModel) {
    const l0Rank = prev === 0 ? 7 : 5 // hysteresis on the L0 budget
    if (fullRank <= l0Rank && d < (prev === 0 ? 150 : 125)) return 0
    return 1
  }
  if (d > (prev === 3 ? 175 : 195)) return 3
  return 2
}

/** Update interval (seconds) per fidelity for sense/goal/movement
 *  work in the habitat loop. L0/L1 every frame (0), L2 throttled,
 *  L3 suspended with periodic resync. */
export function fidelityIntervalS(level: FidelityLevel): number {
  return level === 2 ? 0.12 : level === 3 ? 2 : 0
}

// ---------------------------------------------------------------------
// Analytic physical responsiveness (Mode C selective, no rigid bodies)
// ---------------------------------------------------------------------

/** Balance lean: organisms counter-lean against slope roll relative
 *  to heading, bounded ±0.22 rad. Analytic — labelled as such. */
export function slopeLeanRoll(
  normal: Vec3, heading: number,
): number {
  // Right vector for heading convention atan2(vx, vz).
  const rx = Math.cos(heading)
  const rz = -Math.sin(heading)
  const sideSlope = normal[0] * rx + normal[2] * rz
  return clamp(-sideSlope * 0.55, -0.22, 0.22)
}

/** Landing squash impulse from descent speed at touchdown. */
export function landingSquash(descentMps: number): number {
  return -clamp(descentMps * 0.045, 0, 0.32)
}

/** Bump impulse when traversal deflection / hard guard stops a body. */
export function bumpSquash(speedMps: number): number {
  return -clamp(0.05 + speedMps * 0.03, 0, 0.22)
}

/** Decay an impulse toward 0 (spring-ish, frame-rate independent). */
export function decayImpulse(value: number, dt: number, tau = 0.28): number {
  return value * Math.exp(-Math.max(0, dt) / tau)
}

// ---------------------------------------------------------------------
// UPAAS core adapter (defensive, optional)
// ---------------------------------------------------------------------

export interface UpaasCore {
  /** Refine expression params from emotion, if the core provides it. */
  refineExpression?: (
    params: ExpressionParams, emotion: EmotionInput,
    family: LocomotionFamily,
  ) => Partial<ExpressionParams> | null
  source: string
}

let corePromise: Promise<UpaasCore | null> | null = null

/**
 * Load the UPAAS core expression bridge. The core landed in
 * organism3d/upaas/ during this integration, so it is imported
 * statically; any throw inside refinement resolves to the UCAS
 * fallback params unchanged. Refinement blends the core's
 * emotion→expression mapping into facial/posture channels at L0 —
 * habitat params (relationship/display/gait) remain authoritative.
 */
export function loadUpaasCore(): Promise<UpaasCore | null> {
  if (corePromise) return corePromise
  corePromise = (async () => {
    try {
      const { expressionFromEmotion } = await import('../upaas/expression')
      if (typeof expressionFromEmotion !== 'function') return null
      return {
        source: 'UPAAS core',
        refineExpression: (params, emotion) => {
          try {
            const core = expressionFromEmotion({
              valence: emotion.valence,
              arousal: emotion.arousal,
              // Core dominance is -1..1; OSIA dominance is 0..1.
              dominance: emotion.dominance * 2 - 1,
              happiness: emotion.dimensions.happiness,
              fear: emotion.dimensions.fear,
              anger: emotion.dimensions.anger,
              curiosity: emotion.dimensions.curiosity,
              affection: emotion.dimensions.affection,
              anxiety: emotion.dimensions.anxiety,
              frustration: emotion.dimensions.frustration,
            })
            const blend = (a: number, b: number) => a * 0.6 + b * 0.4
            return {
              browTension: clamp01(blend(params.browTension, core.tension)),
              jawOpen: clamp01(blend(params.jawOpen, core.jawOpen)),
              cheekPuff: clamp01(blend(params.cheekPuff, core.puff)),
              eyeOpen: clamp01(blend(params.eyeOpen,
                1 - Math.max(core.blinkLeft, core.blinkRight))),
              earPosition: clamp(blend(params.earPosition,
                1 - core.droop * 2), -1, 1),
              headHeight: clamp(blend(params.headHeight,
                core.alertness * 2 - 1), -1, 1),
            }
          } catch {
            return null
          }
        },
      }
    } catch {
      return null
    }
  })()
  return corePromise
}
