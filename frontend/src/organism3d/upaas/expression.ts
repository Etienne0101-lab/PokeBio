// UPAAS facial / organic expression engine (pure, node-testable).
//
// A standardized internal expression interface, mapped per species to
// whatever controls the actual model supports (blendshapes, jaw/eye/ear
// bones, head tilt, body squash). Expressions are blendable parameter
// sets, not mutually exclusive clips: curious+apprehensive is a mix,
// exactly like OSIA emotional states. Concepts informed by blendshape
// mapping research; original implementation, no external code copied.
import { clamp, clamp01, lerp, type Vec3 } from './math'

export interface OrganismExpression {
  /** Gaze direction, organism-local (+Z forward). */
  eyeDirection: Vec3
  blinkLeft: number   // 0 open .. 1 closed
  blinkRight: number
  jawOpen: number     // 0..1
  /** -1 frown/flattened .. +1 smile/raised mouth corners (abstract). */
  mouth: number
  /** Muscle tension: posture stiffness, tremor, ear pinning. 0..1 */
  tension: number
  /** Alertness: head height, ear perk, gaze intensity. 0..1 */
  alertness: number
  /** Ear/appendage droop 0 perked .. 1 fully drooped. */
  droop: number
  /** Posture: -1 crouched/defensive .. +1 tall/display. */
  posture: number
  /** Cheek/body puff (display, affection, storing food). 0..1 */
  puff: number
  /** Head tilt (curiosity) radians, signed. */
  headTilt: number
}

export const NEUTRAL_EXPRESSION: OrganismExpression = {
  eyeDirection: [0, 0, 1], blinkLeft: 0, blinkRight: 0, jawOpen: 0,
  mouth: 0, tension: 0.25, alertness: 0.5, droop: 0.25, posture: 0,
  puff: 0, headTilt: 0,
}

export type ExpressionName =
  | 'neutral' | 'happy' | 'curious' | 'excited' | 'sad' | 'fearful'
  | 'angry' | 'relaxed' | 'sleepy' | 'surprised' | 'suspicious'
  | 'affectionate'
  // 2026-12-14 overhaul: directive Part V library completed to 19.
  | 'content' | 'playful' | 'frustrated' | 'confident' | 'defensive'
  | 'alert' | 'confused'

type ExprPatch = Partial<Omit<OrganismExpression, 'eyeDirection'>>

function expr(patch: ExprPatch): OrganismExpression {
  return { ...NEUTRAL_EXPRESSION, eyeDirection: [0, 0, 1], ...patch }
}

export const EXPRESSION_LIBRARY: Record<ExpressionName, OrganismExpression> = {
  neutral: expr({}),
  happy: expr({ mouth: 0.8, tension: 0.1, alertness: 0.6, droop: 0.1, posture: 0.35, puff: 0.25 }),
  curious: expr({ mouth: 0.15, tension: 0.2, alertness: 0.9, droop: 0, posture: 0.3, headTilt: 0.28, jawOpen: 0.08 }),
  excited: expr({ mouth: 0.9, jawOpen: 0.45, tension: 0.35, alertness: 1, droop: 0, posture: 0.7, puff: 0.4 }),
  sad: expr({ mouth: -0.7, tension: 0.3, alertness: 0.2, droop: 0.9, posture: -0.55, blinkLeft: 0.35, blinkRight: 0.35 }),
  fearful: expr({ mouth: -0.4, jawOpen: 0.25, tension: 0.95, alertness: 1, droop: 0.75, posture: -0.8 }),
  angry: expr({ mouth: -0.85, jawOpen: 0.35, tension: 1, alertness: 0.9, droop: 0.55, posture: 0.55, puff: 0.35 }),
  relaxed: expr({ mouth: 0.35, tension: 0.05, alertness: 0.3, droop: 0.45, posture: -0.1, blinkLeft: 0.25, blinkRight: 0.25 }),
  sleepy: expr({ mouth: 0.05, jawOpen: 0.3, tension: 0.05, alertness: 0.05, droop: 0.8, posture: -0.45, blinkLeft: 0.8, blinkRight: 0.8, headTilt: 0.12 }),
  surprised: expr({ mouth: 0.1, jawOpen: 0.8, tension: 0.6, alertness: 1, droop: 0, posture: 0.6 }),
  suspicious: expr({ mouth: -0.3, tension: 0.7, alertness: 0.85, droop: 0.35, posture: -0.25, blinkLeft: 0.45, blinkRight: 0.15, headTilt: -0.18 }),
  affectionate: expr({ mouth: 0.65, tension: 0.08, alertness: 0.55, droop: 0.3, posture: 0.1, puff: 0.3, blinkLeft: 0.3, blinkRight: 0.3, headTilt: 0.15 }),
  content: expr({ mouth: 0.45, tension: 0.08, alertness: 0.45, droop: 0.35, posture: 0.05, puff: 0.15, blinkLeft: 0.2, blinkRight: 0.2 }),
  playful: expr({ mouth: 0.75, jawOpen: 0.3, tension: 0.15, alertness: 0.85, droop: 0.05, posture: 0.45, puff: 0.3, headTilt: 0.22 }),
  frustrated: expr({ mouth: -0.55, jawOpen: 0.15, tension: 0.85, alertness: 0.7, droop: 0.45, posture: -0.2, puff: 0.2, blinkLeft: 0.3, blinkRight: 0.1 }),
  confident: expr({ mouth: 0.35, tension: 0.3, alertness: 0.8, droop: 0.05, posture: 0.75, puff: 0.25 }),
  defensive: expr({ mouth: -0.45, jawOpen: 0.2, tension: 0.9, alertness: 0.95, droop: 0.6, posture: -0.65, puff: 0.45 }),
  alert: expr({ mouth: 0, tension: 0.55, alertness: 1, droop: 0, posture: 0.5 }),
  confused: expr({ mouth: -0.15, jawOpen: 0.12, tension: 0.45, alertness: 0.75, droop: 0.3, posture: -0.05, blinkLeft: 0.4, blinkRight: 0.05, headTilt: -0.32 }),
}

export const EXPRESSION_NAMES = Object.keys(EXPRESSION_LIBRARY) as ExpressionName[]

/** Linear blend of two expressions (t=0 -> a, t=1 -> b). */
export function blendExpressions(
  a: OrganismExpression, b: OrganismExpression, t: number,
): OrganismExpression {
  const k = clamp01(t)
  const num = (x: number, y: number) => lerp(x, y, k)
  const dir: Vec3 = [
    num(a.eyeDirection[0], b.eyeDirection[0]),
    num(a.eyeDirection[1], b.eyeDirection[1]),
    num(a.eyeDirection[2], b.eyeDirection[2]),
  ]
  const len = Math.hypot(dir[0], dir[1], dir[2]) || 1
  return {
    eyeDirection: [dir[0] / len, dir[1] / len, dir[2] / len],
    blinkLeft: num(a.blinkLeft, b.blinkLeft),
    blinkRight: num(a.blinkRight, b.blinkRight),
    jawOpen: num(a.jawOpen, b.jawOpen),
    mouth: num(a.mouth, b.mouth),
    tension: num(a.tension, b.tension),
    alertness: num(a.alertness, b.alertness),
    droop: num(a.droop, b.droop),
    posture: num(a.posture, b.posture),
    puff: num(a.puff, b.puff),
    headTilt: num(a.headTilt, b.headTilt),
  }
}

/** Weighted mix of named expressions; weights need not sum to 1. */
export function mixExpressions(
  parts: { name: ExpressionName; weight: number }[],
): OrganismExpression {
  const total = parts.reduce((s, p) => s + Math.max(0, p.weight), 0)
  if (total <= 0 || parts.length === 0) return { ...NEUTRAL_EXPRESSION }
  let acc: OrganismExpression | null = null
  let accW = 0
  for (const p of parts) {
    const w = Math.max(0, p.weight)
    if (w === 0) continue
    const e = EXPRESSION_LIBRARY[p.name]
    acc = acc === null ? { ...e } : blendExpressions(acc, e, w / (accW + w))
    accW += w
  }
  return acc ?? { ...NEUTRAL_EXPRESSION }
}

/**
 * Map an OSIA emotional state (valence/arousal/dominance + discrete
 * affects, all optional) to an expression. This is the organic
 * expression bridge: internal state -> physical expression modifiers.
 */
export function expressionFromEmotion(state: {
  valence?: number      // -1..1
  arousal?: number      // 0..1
  dominance?: number    // -1..1
  happiness?: number; fear?: number; anger?: number; curiosity?: number
  affection?: number; anxiety?: number; frustration?: number
  fatigue?: number
}): OrganismExpression {
  const v = clamp(state.valence ?? 0, -1, 1)
  const arousal = clamp01(state.arousal ?? 0.5)
  const parts: { name: ExpressionName; weight: number }[] = [
    { name: 'neutral', weight: 0.6 },
  ]
  const add = (name: ExpressionName, w: number | undefined) => {
    if (w !== undefined && w > 0.03) parts.push({ name, weight: w * 2 })
  }
  add('happy', state.happiness ?? (v > 0.25 ? v : undefined))
  add('sad', v < -0.35 && arousal < 0.45 ? -v : undefined)
  add('fearful', state.fear)
  add('angry', state.anger ?? state.frustration)
  add('curious', state.curiosity)
  add('affectionate', state.affection)
  add('suspicious', state.anxiety)
  add('frustrated', state.frustration)
  add('defensive', state.fear !== undefined && (state.dominance ?? 0) > 0.2
    ? state.fear * 0.7 : undefined)
  add('confident', (state.dominance ?? 0) > 0.45 && v > 0
    ? state.dominance : undefined)
  add('content', v > 0.15 && arousal < 0.4 ? v : undefined)
  add('sleepy', state.fatigue)
  add('excited', v > 0.4 && arousal > 0.7 ? arousal : undefined)
  const e = mixExpressions(parts)
  e.tension = clamp01(e.tension * 0.7 + arousal * 0.3
    + Math.max(0, -(state.dominance ?? 0)) * 0.15)
  e.alertness = clamp01(e.alertness * 0.6 + arousal * 0.4)
  return e
}

/** Nearest library label for a blended expression (for UI chips). */
export function emotionLabel(e: OrganismExpression): ExpressionName {
  let best: ExpressionName = 'neutral'
  let bestDist = Infinity
  const keys = [
    'blinkLeft', 'jawOpen', 'mouth', 'tension', 'alertness',
    'droop', 'posture', 'puff', 'headTilt',
  ] as const
  for (const name of EXPRESSION_NAMES) {
    const lib = EXPRESSION_LIBRARY[name]
    let d = 0
    for (const k of keys) d += (e[k] - lib[k]) ** 2
    if (d < bestDist) { bestDist = d; best = name }
  }
  return best
}

/**
 * Blink envelope: mostly open, brief closures. Deterministic given
 * elapsed + seed; alertness raises blink rate slightly, sleepiness
 * lengthens closures. Returns 0..1 closure amount.
 */
export function blinkAmount(
  elapsed: number, seed = 0, alertness = 0.5, sleepiness = 0,
): number {
  const period = 3.4 - alertness * 1.1 + sleepiness * 1.6
  const phase = ((elapsed + seed * 7.31) % period) / period
  const closeDur = 0.035 + sleepiness * 0.09
  if (phase > closeDur * 2) return 0
  const x = phase / (closeDur * 2)
  return Math.sin(x * Math.PI) ** 1.5
}

/**
 * Adapter from the habitat expressive layer's ExpressionParams
 * (bridge/expressive.ts, concurrent UPAAS habitat work) into the core
 * OrganismExpression, so habitat organisms can drive UpaasAnimator
 * (facial/IK/secondary) from the same OSIA-derived parameters that
 * drive posture. Structural typing: no import coupling either way.
 */
export function expressionFromHabitatParams(p: {
  crouch: number; puff: number; headHeight: number; headPitch: number
  gazeYaw: number; earPosition: number; browTension: number
  eyeOpen: number; jawOpen: number; cheekPuff: number
}): OrganismExpression {
  const blink = clamp01(1 - p.eyeOpen)
  return {
    eyeDirection: [
      Math.sin(p.gazeYaw), clamp(-p.headPitch, -0.7, 0.7),
      Math.cos(p.gazeYaw),
    ],
    blinkLeft: blink, blinkRight: blink,
    jawOpen: clamp01(p.jawOpen),
    mouth: clamp(p.cheekPuff * 0.6 - p.browTension * 0.7, -1, 1),
    tension: clamp01(p.browTension),
    alertness: clamp01(0.5 + p.headHeight * 0.5),
    droop: clamp01(0.5 - p.earPosition * 0.5),
    posture: clamp(p.headHeight - p.crouch, -1, 1),
    puff: clamp01(Math.max(p.puff, p.cheekPuff)),
    headTilt: 0,
  }
}

/**
 * Organic facial behaviour layer (directive 5.3): microexpressions,
 * asymmetry, gaze micro-shifts and gaze avoidance on top of a base
 * expression. Deterministic given elapsed+seed; amplitudes small and
 * bounded so the face stays alive without caricature. `avoidance`
 * 0..1 (fear/submission/social discomfort) turns gaze away/down;
 * `engagement` 0..1 steadies gaze toward the target (eye contact).
 */
export function microExpression(
  base: OrganismExpression,
  elapsed: number,
  seed = 0,
  opts: { avoidance?: number; engagement?: number } = {},
): OrganismExpression {
  const avoidance = clamp01(opts.avoidance ?? 0)
  const engagement = clamp01(opts.engagement ?? 0.5)
  const s = seed * 13.73
  // Slow asymmetric drift: independent left/right lid + mouth corner
  // tension read via blink asymmetry and head tilt wobble.
  const asym = Math.sin(elapsed * 0.37 + s) * 0.06
  // Microexpression pulses: brief tension/mouth flickers, ~every 7s.
  const pulsePhase = ((elapsed + seed * 5.1) % 7.3) / 7.3
  const pulse = pulsePhase < 0.06
    ? Math.sin((pulsePhase / 0.06) * Math.PI) : 0
  const gazeWander = (1 - engagement * 0.7) * 0.12
  const yaw = Math.sin(elapsed * 0.53 + s * 2) * gazeWander
    + avoidance * 0.55 // gaze aversion turns away
  const pitch = Math.sin(elapsed * 0.41 + s) * gazeWander * 0.6
    - avoidance * 0.3 // and down
  const dir: Vec3 = [
    base.eyeDirection[0] + Math.sin(yaw),
    clamp(base.eyeDirection[1] + pitch, -0.8, 0.8),
    Math.max(0.15, base.eyeDirection[2] * Math.cos(yaw)),
  ]
  const len = Math.hypot(dir[0], dir[1], dir[2]) || 1
  return {
    ...base,
    eyeDirection: [dir[0] / len, dir[1] / len, dir[2] / len],
    blinkLeft: clamp01(base.blinkLeft + Math.max(0, asym)),
    blinkRight: clamp01(base.blinkRight + Math.max(0, -asym)),
    mouth: clamp(base.mouth + pulse * 0.12 * (base.mouth >= 0 ? 1 : -1), -1, 1),
    tension: clamp01(base.tension + pulse * 0.1),
    headTilt: base.headTilt + Math.sin(elapsed * 0.29 + s) * 0.03,
    droop: clamp01(base.droop + avoidance * 0.25),
  }
}
