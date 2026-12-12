// AnimationController — UCAS semantic animation layer.
//
// The behaviour engine speaks a shared semantic vocabulary (Stephen's
// brief: REST / MOVEMENT / SOCIAL / SURVIVAL / ENVIRONMENTAL); species
// models declare whatever clips they happen to ship — inconsistently:
// many Gen 1 GLBs have zero clips, some have game clips (idle/run/jump/
// ko). This controller maps clip names onto semantic states by pattern,
// crossfades between them, scales locomotion clip speed by actual
// velocity, and reports which states have real clips so the procedural
// layer (procedural.ts) can cover the rest. No species-specific logic.
import * as THREE from 'three'

export type SemanticState =
  // REST
  | 'idle' | 'sleep' | 'recover'
  // MOVEMENT
  | 'walk' | 'run' | 'turn' | 'jump' | 'escape'
  // SOCIAL
  | 'greet' | 'approach' | 'display' | 'play' | 'groom'
  // SURVIVAL
  | 'feed' | 'drink' | 'defend' | 'attack' | 'react' | 'ko'
  // ENVIRONMENTAL
  | 'swim' | 'fly' | 'land' | 'climb' | 'investigate'

export type SemanticCategory = 'REST' | 'MOVEMENT' | 'SOCIAL' | 'SURVIVAL' | 'ENVIRONMENTAL'

export const STATE_CATEGORY: Record<SemanticState, SemanticCategory> = {
  idle: 'REST', sleep: 'REST', recover: 'REST',
  walk: 'MOVEMENT', run: 'MOVEMENT', turn: 'MOVEMENT', jump: 'MOVEMENT', escape: 'MOVEMENT',
  greet: 'SOCIAL', approach: 'SOCIAL', display: 'SOCIAL', play: 'SOCIAL', groom: 'SOCIAL',
  feed: 'SURVIVAL', drink: 'SURVIVAL', defend: 'SURVIVAL', attack: 'SURVIVAL',
  react: 'SURVIVAL', ko: 'SURVIVAL',
  swim: 'ENVIRONMENTAL', fly: 'ENVIRONMENTAL', land: 'ENVIRONMENTAL',
  climb: 'ENVIRONMENTAL', investigate: 'ENVIRONMENTAL',
}

/** States that play once and hold/return rather than loop. */
const ONE_SHOT: ReadonlySet<SemanticState> = new Set([
  'jump', 'attack', 'react', 'greet', 'land', 'ko',
])

// Ordered: specific patterns before generic ones (e.g. "battlewait" is an
// idle, "run" must not swallow "runningjump" before jump is checked).
const CLIP_PATTERNS: [SemanticState, RegExp][] = [
  ['ko', /(^|[^a-z])(ko|faint|dead|death|down|defeat)([^a-z]|$)/],
  ['sleep', /sleep|nap|doze/],
  ['jump', /jump|leap|hop/],
  ['land', /land(ing)?($|[^a-z])/],
  ['swim', /swim|dive|underwater/],
  ['fly', /fly|flight|soar|glide/],
  ['climb', /climb/],
  ['attack', /attack|strike|slash|bite|tackle|shoot|blast|punch|kick/],
  ['react', /react|hurt|damage|flinch|hit(_|[^a-z]|$)|sad|cry/],
  ['defend', /defend|guard|block|protect/],
  ['escape', /escape|flee|retreat/],
  ['run', /run|dash|sprint|charge/],
  ['walk', /walk|stroll|step/],
  ['turn', /turn|rotate/],
  ['feed', /feed|eat|bite(_|[^a-z]|$)|graze|munch/],
  ['drink', /drink|lap/],
  ['display', /display|roar|appeal|pose|angry|threat|show/],
  ['play', /play|happy|joy|dance|bounce/],
  ['greet', /greet|hello|wave|welcome/],
  ['groom', /groom|preen|clean/],
  ['investigate', /investigat|look|search|sniff|scan|alert/],
  ['approach', /approach|come/],
  ['recover', /recover|heal|rest/],
  ['idle', /idle|battlewait|wait|stand|default|normal|loop|breath/],
]

/** Map a raw clip name to a semantic state, or null if unrecognized. */
export function mapClipName(name: string): SemanticState | null {
  const n = name.toLowerCase()
  for (const [state, pattern] of CLIP_PATTERNS) {
    if (pattern.test(n)) return state
  }
  return null
}

/**
 * Map a simulation behaviour string onto the semantic vocabulary.
 * The sim is authoritative for behaviour; this only chooses how it is
 * expressed. Unknown behaviours rest at idle.
 */
export function behaviorToSemantic(behavior: string, opts: {
  alive?: boolean
  sleepState?: string | null
  flying?: boolean
  swimming?: boolean
} = {}): SemanticState {
  if (opts.alive === false) return 'ko'
  if (opts.sleepState === 'asleep') return 'sleep'
  const b = (behavior || '').toLowerCase()
  if (/sleep|rest|recover/.test(b)) return opts.sleepState === 'drowsy' ? 'sleep' : 'recover'
  if (/flee|escape|retreat/.test(b)) return 'escape'
  if (/attack|hunt|strike|fight|battle/.test(b)) return 'attack'
  if (/defend|guard|threat|display|territorial/.test(b)) return 'display'
  if (/feed|forag|graz|eat/.test(b)) return 'feed'
  if (/drink/.test(b)) return 'drink'
  if (/play/.test(b)) return 'play'
  if (/social|greet|bond|mate|care|nurse/.test(b)) return 'greet'
  if (/groom/.test(b)) return 'groom'
  if (/investigat|explore|search|scout/.test(b)) return 'investigate'
  if (/approach|seek|follow/.test(b)) return 'approach'
  if (/swim|dive/.test(b) || opts.swimming) return 'swim'
  if (/fly|soar/.test(b) || opts.flying) return 'fly'
  if (/run|chase|dash/.test(b)) return 'run'
  if (/walk|wander|move|roam|migrat/.test(b)) return 'walk'
  if (/jump|leap/.test(b)) return 'jump'
  if (/climb|perch/.test(b)) return 'climb'
  return 'idle'
}

export interface AnimationControllerOptions {
  crossfadeS?: number
  /** Reference speed (scene units/s) at which walk/run clips play at 1x. */
  referenceSpeed?: number
}

export class AnimationController {
  private mixer: THREE.AnimationMixer
  private actions = new Map<SemanticState, THREE.AnimationAction>()
  private current: SemanticState | null = null
  private crossfadeS: number
  private referenceSpeed: number
  /** Semantic states backed by a real clip on this model. */
  readonly availableStates: ReadonlySet<SemanticState>
  /** Raw clip names, for manifest/provenance display. */
  readonly clipNames: string[]

  constructor(root: THREE.Object3D, clips: THREE.AnimationClip[],
              opts: AnimationControllerOptions = {}) {
    this.mixer = new THREE.AnimationMixer(root)
    this.crossfadeS = opts.crossfadeS ?? 0.35
    this.referenceSpeed = opts.referenceSpeed ?? 2.2
    this.clipNames = clips.map((c) => c.name)
    for (const clip of clips) {
      const state = mapClipName(clip.name)
      if (!state || this.actions.has(state)) continue
      const action = this.mixer.clipAction(clip)
      if (ONE_SHOT.has(state)) {
        action.setLoop(THREE.LoopOnce, 1)
        action.clampWhenFinished = true
      } else {
        action.setLoop(THREE.LoopRepeat, Infinity)
      }
      this.actions.set(state, action)
    }
    this.availableStates = new Set(this.actions.keys())
  }

  hasClip(state: SemanticState): boolean {
    return this.actions.has(state)
  }

  get state(): SemanticState | null {
    return this.current
  }

  /**
   * Transition to a semantic state. Returns true when a real clip is
   * playing it; false when the procedural layer must cover the state
   * (any previous clip fades out so procedural motion is unobstructed).
   */
  setState(state: SemanticState): boolean {
    if (state === this.current) return this.actions.has(state)
    const next = this.actions.get(state)
    const prev = this.current ? this.actions.get(this.current) : undefined
    this.current = state
    if (!next) {
      prev?.fadeOut(this.crossfadeS)
      return false
    }
    next.reset().setEffectiveWeight(1).fadeIn(this.crossfadeS).play()
    if (prev && prev !== next) prev.fadeOut(this.crossfadeS)
    return true
  }

  /** Advance the mixer; locomotion clips track actual velocity. */
  update(dt: number, velocity = 0): void {
    if (this.current === 'walk' || this.current === 'run' || this.current === 'escape') {
      const action = this.actions.get(this.current)
      if (action) {
        const base = this.current === 'walk' ? this.referenceSpeed : this.referenceSpeed * 2.2
        action.timeScale = THREE.MathUtils.clamp(velocity / base, 0.4, 2.4)
      }
    }
    this.mixer.update(dt)
  }

  dispose(): void {
    this.mixer.stopAllAction()
    this.actions.clear()
  }
}
