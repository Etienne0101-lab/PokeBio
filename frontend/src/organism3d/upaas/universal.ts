// UPAAS universal layer (2026-12-14 overhaul, gap closure) — pure,
// node-testable. Formalizes what the directive asked for on top of the
// existing foundation (procedural all-family, IK/FABRIK, expression,
// facial overlay v2, 151 model audit, HD textures, navmesh, OSIA
// expressive bridge): movement-capability taxonomy, animation state
// machine, environment-responsive secondary motion, physics modes,
// surface-aware gait, individual animation personality, adaptive LOD
// tiers. Data-driven: species behaviour comes from profiles, never
// per-species hardcoded components. Models stay URL-only.
import { clamp, clamp01 } from './math'
import type { RigFamily } from './anatomy'

// ---------------------------------------------------------------------------
// Anatomy categories (multi-label; a body plan is a set, not a template)

export type AnatomyCategory =
  | 'bipedal' | 'quadrupedal' | 'avian' | 'serpentine' | 'aquatic'
  | 'insectoid' | 'amphibious' | 'plant-like' | 'floating'
  | 'multi-limbed' | 'winged' | 'hybrid' | 'amorphous'

export function anatomyCategories(
  family: RigFamily, secondary: RigFamily | null | undefined,
  components: Record<string, number> = {},
): AnatomyCategory[] {
  const cats = new Set<AnatomyCategory>()
  const add = (f: RigFamily | null | undefined) => {
    if (!f) return
    if (f === 'plant') cats.add('plant-like')
    else cats.add(f as AnatomyCategory)
  }
  add(family); add(secondary)
  if ((components.wing ?? 0) > 0 || family === 'avian' || secondary === 'avian') {
    cats.add('winged')
  }
  if ((family === 'aquatic' || secondary === 'aquatic')
    && family !== 'aquatic') cats.add('amphibious')
  if (secondary && secondary !== family) cats.add('hybrid')
  return [...cats]
}

// ---------------------------------------------------------------------------
// Movement capability taxonomy (directive Part IV). Only movements the
// anatomy supports are assigned; profile derives from family+secondary
// + measured components, so all 151 get an explicit profile.

export interface MovementProfile {
  ground: string[]
  aerial: string[]
  aquatic: string[]
  serpentine: string[]
  specialized: string[]
}

const GROUND_BASE = ['idle', 'stand', 'walk', 'run', 'turn', 'pivot',
  'start', 'stop', 'accelerate', 'decelerate', 'crouch', 'recover-balance']
const AERIAL = ['takeoff', 'fly', 'glide', 'dive', 'bank', 'turn',
  'ascend', 'descend', 'stall-recovery', 'landing', 'perching',
  'wing-folding', 'wing-stretching']
const AQUATIC = ['enter-water', 'swim', 'dive', 'surface', 'float',
  'turn', 'accelerate', 'decelerate', 'paddle', 'water-exit']
const SERPENTINE = ['slither', 'coil', 'uncoil', 'sidewind',
  'sinuous-progression', 'body-compression', 'body-extension',
  'vertical-elevation', 'strike-preparation', 'recovery']

export function movementProfile(
  family: RigFamily, secondary: RigFamily | null | undefined,
  components: Record<string, number> = {},
): MovementProfile {
  const fams = new Set([family, secondary].filter(Boolean) as RigFamily[])
  const p: MovementProfile = {
    ground: [], aerial: [], aquatic: [], serpentine: [], specialized: [],
  }
  const winged = fams.has('avian') || (components.wing ?? 0) > 0
  if (fams.has('bipedal') || fams.has('quadrupedal')) {
    p.ground.push(...GROUND_BASE, 'strafe', 'backward', 'jump', 'leap',
      'hop', 'land')
    if (fams.has('bipedal')) p.ground.push('climb')
  }
  if (fams.has('avian')) {
    p.ground.push('idle', 'stand', 'walk', 'hop', 'turn', 'pivot',
      'start', 'stop', 'land', 'recover-balance')
    p.aerial.push(...AERIAL)
  } else if (winged) {
    p.aerial.push('takeoff', 'hover', 'fly', 'glide', 'bank', 'turn',
      'ascend', 'descend', 'landing', 'wing-folding')
  }
  if (fams.has('insectoid')) {
    p.ground.push('idle', 'stand', 'walk', 'run', 'turn', 'crawl',
      'climb', 'start', 'stop', 'accelerate', 'decelerate')
    p.specialized.push('multi-limb-crawling', 'wall-climbing', 'clinging')
  }
  if (fams.has('multi-limbed')) {
    p.ground.push('idle', 'stand', 'walk', 'turn', 'crawl', 'climb',
      'start', 'stop')
    p.specialized.push('multi-limb-crawling', 'clinging')
    if (fams.has('aquatic')) p.aquatic.push(...AQUATIC)
  }
  if (fams.has('aquatic')) p.aquatic.push(...AQUATIC)
  if (fams.has('serpentine')) {
    p.serpentine.push(...SERPENTINE)
    p.ground.push('idle', 'turn', 'climb')
    if (fams.has('aquatic')) p.specialized.push('swim-undulation')
  }
  if (fams.has('plant')) {
    p.ground.push('idle', 'stand')
    p.specialized.push('rooted-sway', 'hopping', 'rooting', 'leaf-display', 'vine-reach')
  }
  if (fams.has('floating')) {
    p.specialized.push('floating', 'hover', 'drift',
      'telekinetic-movement')
    p.aerial.push('hover', 'ascend', 'descend', 'turn')
  }
  if (fams.has('amorphous')) {
    p.ground.push('idle', 'stand', 'hop', 'land')
    p.specialized.push('ooze', 'deform', 'rolling')
  }
  for (const k of Object.keys(p) as (keyof MovementProfile)[]) {
    p[k] = [...new Set(p[k])]
  }
  return p
}

export function movementCount(p: MovementProfile): number {
  return p.ground.length + p.aerial.length + p.aquatic.length
    + p.serpentine.length + p.specialized.length
}

// ---------------------------------------------------------------------------
// Animation state machine (directive 4.3). Universal states, context
// transitions, blend times (no snapping), species availability from the
// movement profile. Intent comes from sim/viewer; the machine only
// chooses expression, never overwrites authoritative behaviour.

export type AnimState =
  | 'idle' | 'alert' | 'curious' | 'investigating' | 'walking'
  | 'running' | 'turning' | 'jumping' | 'landing' | 'resting'
  | 'sleeping' | 'eating' | 'drinking' | 'grooming' | 'playing'
  | 'communicating' | 'approaching' | 'retreating' | 'socializing'
  | 'reacting' | 'recovering'

export const ALL_ANIM_STATES: AnimState[] = [
  'idle', 'alert', 'curious', 'investigating', 'walking', 'running',
  'turning', 'jumping', 'landing', 'resting', 'sleeping', 'eating',
  'drinking', 'grooming', 'playing', 'communicating', 'approaching',
  'retreating', 'socializing', 'reacting', 'recovering',
]

/** Blend-in seconds per state (transitions melt, never snap). */
export const STATE_BLEND_S: Record<AnimState, number> = {
  idle: 0.35, alert: 0.18, curious: 0.3, investigating: 0.3,
  walking: 0.25, running: 0.2, turning: 0.2, jumping: 0.12,
  landing: 0.15, resting: 0.6, sleeping: 0.9, eating: 0.3,
  drinking: 0.3, grooming: 0.35, playing: 0.25, communicating: 0.25,
  approaching: 0.3, retreating: 0.2, socializing: 0.4, reacting: 0.1,
  recovering: 0.5,
}

/** States a species can enter, from its movement profile. Rooted /
 *  floating / amorphous bodies substitute their locomotion for walk. */
export function availableStates(p: MovementProfile): AnimState[] {
  const all = new Set<string>([...p.ground, ...p.aerial, ...p.aquatic,
    ...p.serpentine, ...p.specialized])
  const canMove = all.has('walk') || all.has('fly') || all.has('swim')
    || all.has('slither') || all.has('crawl') || all.has('floating')
    || all.has('hop') || all.has('hopping')
  const states: AnimState[] = ['idle', 'alert', 'curious', 'investigating',
    'resting', 'sleeping', 'eating', 'drinking', 'grooming', 'playing',
    'communicating', 'socializing', 'reacting', 'recovering']
  if (canMove) states.push('walking', 'approaching', 'retreating', 'turning')
  if (all.has('run') || all.has('fly') || all.has('swim')) states.push('running')
  if (all.has('jump') || all.has('hop') || all.has('takeoff')) {
    states.push('jumping', 'landing')
  }
  return states
}

/** Map viewer/sim intent vocabulary onto universal states. */
export function intentToAnimState(intent: string): AnimState {
  const s = intent.toLowerCase()
  const map: Record<string, AnimState> = {
    idle: 'idle', walk: 'walking', run: 'running', escape: 'retreating',
    feed: 'eating', eat: 'eating', drink: 'drinking', sleep: 'sleeping',
    rest: 'resting', recover: 'recovering', play: 'playing',
    call: 'communicating', greet: 'communicating', display: 'alert',
    investigate: 'investigating', approach: 'approaching',
    greet_social: 'socializing', socialize: 'socializing',
    groom: 'grooming', react: 'reacting', attack: 'reacting',
    defend: 'alert', jump: 'jumping', land: 'landing', turn: 'turning',
    swim: 'walking', fly: 'walking', climb: 'walking', ko: 'recovering',
  }
  return map[s] ?? 'idle'
}

export interface StateTransition {
  from: AnimState
  to: AnimState
  blendS: number
  /** True when the requested state is unavailable and idle substituted. */
  substituted: boolean
}

/** Context-aware transition: reacting interrupts anything; sleeping
 *  only exits via alert/idle/recovering (wake-up melt); unavailable
 *  states substitute idle rather than snapping to an impossible pose. */
export class AnimationStateMachine {
  state: AnimState = 'idle'
  private available: Set<AnimState>
  private enteredAt = 0

  constructor(profile: MovementProfile) {
    this.available = new Set(availableStates(profile))
  }

  request(next: AnimState, nowS: number): StateTransition {
    let to = next
    let substituted = false
    if (!this.available.has(to)) { to = 'idle'; substituted = true }
    if (this.state === 'sleeping' && to !== 'sleeping'
      && to !== 'reacting' && nowS - this.enteredAt < 1.2) {
      // Still settling into sleep; hold unless startled.
      to = 'sleeping'
    }
    const from = this.state
    if (to !== from) { this.state = to; this.enteredAt = nowS }
    return { from, to, blendS: STATE_BLEND_S[to], substituted }
  }

  /** 0..1 blend progress into the current state. */
  blendProgress(nowS: number): number {
    return clamp01((nowS - this.enteredAt) / STATE_BLEND_S[this.state])
  }
}

// ---------------------------------------------------------------------------
// Environment-responsive secondary motion (directive Part VI).
// Bounded drive terms fed into the existing spring layer: locomotion
// acceleration lag, turn sway, wind flutter, water drag. All clamped
// so appendages never read mechanically unstable.

export interface SecondaryEnv {
  /** Forward acceleration, scene units/s^2 (signed). */
  accel?: number
  /** Yaw rate rad/s (signed). */
  turnRate?: number
  /** Wind strength 0..1 (biome/weather driven). */
  wind?: number
  /** In water: drag slows + buoys appendages. */
  inWater?: boolean
  /** Ground speed scene units/s. */
  speed?: number
}

export interface SecondaryDrive {
  /** Pitch lag from acceleration (ears/tail trail behind). */
  accelLag: number
  /** Roll sway from turning. */
  turnSway: number
  /** Flutter amplitude multiplier from wind. */
  flutter: number
  /** Frequency multiplier (water drag slows oscillation). */
  freqScale: number
  /** Overall amplitude multiplier, bounded. */
  ampScale: number
}

export function secondaryDrive(env: SecondaryEnv): SecondaryDrive {
  const accelLag = clamp(-(env.accel ?? 0) * 0.06, -0.35, 0.35)
  const turnSway = clamp((env.turnRate ?? 0) * 0.18, -0.4, 0.4)
  const wind = clamp01(env.wind ?? 0)
  const speed = Math.max(0, env.speed ?? 0)
  return {
    accelLag,
    turnSway,
    flutter: 1 + wind * 0.8,
    freqScale: env.inWater ? 0.55 : 1 + Math.min(speed, 6) * 0.05,
    ampScale: clamp(1 + wind * 0.5 + (env.inWater ? 0.25 : 0), 0.6, 1.8),
  }
}

// ---------------------------------------------------------------------------
// Physics modes (directive 7.1). Analytic capsule physics already
// exists (PhysicsWorld); no Rapier dependency — modes formalize when
// each layer drives. Full physics never runs on every organism.

export type PhysicsMode = 'A-animation' | 'B-ik-terrain' | 'C-impact'

export function physicsModeFor(input: {
  impactSpeed?: number
  falling?: boolean
  onSlope?: boolean
  interacting?: boolean
}): PhysicsMode {
  if (input.falling || (input.impactSpeed ?? 0) > 2.2) return 'C-impact'
  if (input.onSlope || input.interacting) return 'B-ik-terrain'
  return 'A-animation'
}

/** Analytic impact recovery: squash + settle time from impact speed. */
export function impactRecovery(impactSpeed: number): {
  squash: number; settleS: number
} {
  const v = clamp(Math.abs(impactSpeed), 0, 8)
  return { squash: clamp(v * 0.06, 0, 0.45), settleS: 0.25 + v * 0.09 }
}

// ---------------------------------------------------------------------------
// Environment-aware gait (directive 7.2): surface type from biome /
// compartment modulates stride, speed, posture. Presentation only —
// sim speed authority unchanged.

export type SurfaceType =
  | 'grass' | 'forest-floor' | 'sand' | 'shore' | 'rock' | 'snow'
  | 'volcanic' | 'cave' | 'water' | 'generic'

export function surfaceForBiome(biome: string | null | undefined): SurfaceType {
  const b = (biome ?? '').toLowerCase()
  if (/grass|meadow|plain|savanna/.test(b)) return 'grass'
  if (/forest|jungle|wood/.test(b)) return 'forest-floor'
  if (/desert|sand|dune/.test(b)) return 'sand'
  if (/beach|shore|coast/.test(b)) return 'shore'
  if (/mountain|rock|cliff|alpine/.test(b)) return 'rock'
  if (/snow|ice|tundra|arctic/.test(b)) return 'snow'
  if (/volcan|lava|magma/.test(b)) return 'volcanic'
  if (/cave|underground/.test(b)) return 'cave'
  if (/ocean|sea|lake|river|pond|water|aquatic/.test(b)) return 'water'
  return 'generic'
}

export interface SurfaceGait {
  strideScale: number
  speedScale: number
  /** Posture offset -1 crouch .. +1 tall (careful on rock/snow). */
  posture: number
  /** Foot-lift emphasis (snow/sand high-stepping). */
  lift: number
}

export const SURFACE_GAIT: Record<SurfaceType, SurfaceGait> = {
  grass: { strideScale: 1, speedScale: 1, posture: 0, lift: 0.2 },
  'forest-floor': { strideScale: 0.9, speedScale: 0.92, posture: -0.08, lift: 0.45 },
  sand: { strideScale: 0.82, speedScale: 0.85, posture: -0.12, lift: 0.6 },
  shore: { strideScale: 0.92, speedScale: 0.94, posture: -0.05, lift: 0.4 },
  rock: { strideScale: 0.78, speedScale: 0.82, posture: -0.22, lift: 0.55 },
  snow: { strideScale: 0.8, speedScale: 0.8, posture: -0.15, lift: 0.85 },
  volcanic: { strideScale: 0.85, speedScale: 0.9, posture: -0.1, lift: 0.7 },
  cave: { strideScale: 0.88, speedScale: 0.9, posture: -0.18, lift: 0.35 },
  water: { strideScale: 0.7, speedScale: 0.75, posture: 0.05, lift: 0.1 },
  generic: { strideScale: 1, speedScale: 1, posture: 0, lift: 0.25 },
}

// ---------------------------------------------------------------------------
// Individual animation personality (directive 8.2): two Pikachu do not
// move identically. Deterministic per organism id; PPIL traits tilt
// the parameters where available. Parameters, not presets.

export interface AnimationPersonality {
  gaitScale: number        // stride/frequency variation
  gestureRate: number      // idle gesture frequency multiplier
  headMotion: number       // head scan amplitude
  socialDistance: number   // preferred spacing multiplier
  playfulness: number      // 0..1
  expressiveness: number   // expression intensity multiplier
  phaseSeed: number        // 0..1 gait/blink phase offset
}

function hash01(s: string, salt: number): number {
  let h = 2166136261 ^ salt
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i)
    h = Math.imul(h, 16777619)
  }
  return ((h >>> 0) % 10000) / 10000
}

export function animationPersonality(
  organismId: string,
  traits?: { playfulness?: number; sociability?: number;
    boldness?: number; curiosity?: number } | null,
): AnimationPersonality {
  const r = (salt: number) => hash01(organismId, salt)
  const play = clamp01(traits?.playfulness ?? (0.25 + r(5) * 0.55))
  return {
    gaitScale: clamp(0.88 + r(1) * 0.26
      + (traits?.boldness ?? 0.5) * 0.06 - 0.03, 0.8, 1.25),
    gestureRate: clamp(0.6 + r(2) * 0.9 + play * 0.4, 0.5, 2),
    headMotion: clamp(0.6 + r(3) * 0.8
      + (traits?.curiosity ?? 0.5) * 0.3 - 0.15, 0.4, 1.7),
    socialDistance: clamp(1.25 - (traits?.sociability ?? 0.5) * 0.5
      + (r(4) - 0.5) * 0.3, 0.6, 1.6),
    playfulness: play,
    expressiveness: clamp(0.7 + r(6) * 0.6, 0.6, 1.4),
    phaseSeed: r(7),
  }
}

// ---------------------------------------------------------------------------
// Adaptive LOD / geometry tiers (directive 2.2 + Part XI). Formalizes
// existing L0-L3 fidelity + billboard distance behaviour into named
// quality tiers with DPR/texture/animation-rate budgets. Transitions
// use existing fade/scale paths; tier selection is hysteresis-friendly
// via distance bands.

export type QualityTier = 'ultra' | 'high' | 'standard' | 'performance'

export interface LodProfile {
  tier: QualityTier
  maxDpr: number
  textureMaxPx: number
  /** Animation update interval seconds (0 = every frame). */
  animIntervalS: number
  fullModel: boolean
  facialOverlay: boolean
  secondaryMotion: boolean
}

export const LOD_TIERS: Record<QualityTier, LodProfile> = {
  ultra: { tier: 'ultra', maxDpr: 2, textureMaxPx: 2048, animIntervalS: 0, fullModel: true, facialOverlay: true, secondaryMotion: true },
  high: { tier: 'high', maxDpr: 1.75, textureMaxPx: 1024, animIntervalS: 0, fullModel: true, facialOverlay: true, secondaryMotion: true },
  standard: { tier: 'standard', maxDpr: 1.5, textureMaxPx: 512, animIntervalS: 1 / 30, fullModel: true, facialOverlay: false, secondaryMotion: true },
  performance: { tier: 'performance', maxDpr: 1.25, textureMaxPx: 256, animIntervalS: 0.5, fullModel: false, facialOverlay: false, secondaryMotion: false },
}

export function lodTierFor(input: {
  distanceM: number
  selected?: boolean
  deviceMemoryGb?: number | null
  mobile?: boolean
}): LodProfile {
  const lowMem = (input.deviceMemoryGb ?? 8) <= 4
  if (input.selected || input.distanceM < 14) {
    return LOD_TIERS[input.mobile || lowMem ? 'high' : 'ultra']
  }
  if (input.distanceM < 42) return LOD_TIERS.high
  if (input.distanceM < 95) return LOD_TIERS.standard
  return LOD_TIERS.performance
}

/** Documented performance budget (measured targets, directive XI). */
export const PERF_BUDGET = {
  desktopFpsTarget: 60,
  lowEndFpsFloor: 30,
  maxFullModels: 24,
  maxAgents: 60,
  habitatTextureBudgetMb: { phone: 48, desktop: 128 },
  note: 'Targets from directive; phone proof is Stephen screenshot loop, '
    + 'no device benchmark harness in repo yet (partial).',
} as const
