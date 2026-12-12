// procedural — UCAS procedural animation layer.
//
// Many Gen 1 GLBs ship a skeleton with zero animation clips, and some
// anatomies (wings, serpentine bodies, amorphous forms) are poorly served
// by generic clips anyway. This layer synthesizes believable motion from
// the semantic state + locomotion family:
//
//   - whole-body transforms (bob, tilt, squash-stretch, hover, undulation
//     roll) that work on ANY model, rigged or static;
//   - bone-level motion where bones are discoverable by name heuristics
//     (wing flap, spine/tail chain sine for serpentine & aquatic bodies,
//     head bob/droop) with small amplitudes so axis-convention surprises
//     read as organic sway, never breakage.
//
// When a real clip covers the state, the component lowers `intensity`
// so procedural motion becomes a breathing/aliveness layer under the
// clip instead of fighting it. Personality/physiology arrive as plain
// params (energy, playfulness) — no hard coupling to PPIL/sim types.
import * as THREE from 'three'
import type { LocomotionFamily } from '../assets/model-registry'
import type { SemanticState } from './AnimationController'

export interface ProceduralParams {
  state: SemanticState
  /** 0 = silent (clip fully covers), 1 = procedural carries the state. */
  intensity: number
  /** Scene units per second; drives gait frequency/amplitude. */
  velocity: number
  /** 0..1 physiology: low energy = slower, lower, heavier motion. */
  energy: number
  /** 0..1 personality: playfulness adds bounce/hops to social states. */
  playfulness: number
}

interface BoneRef {
  bone: THREE.Bone
  rest: THREE.Euler
  side: number // -1 left, +1 right, 0 centre
}

const WING_RE = /wing|feather|pinion/i
const CHAIN_RE = /spine|tail|neck|body|segment|vertebra/i
const HEAD_RE = /head|skull/i
const LEFT_RE = /(^|[^a-z])(l|left)([^a-z]|$)|_l$|left/i
const RIGHT_RE = /(^|[^a-z])(r|right)([^a-z]|$)|_r$|right/i

function boneDepth(bone: THREE.Object3D): number {
  let depth = 0
  let node: THREE.Object3D | null = bone
  while (node?.parent) {
    depth += 1
    node = node.parent
  }
  return depth
}

export class ProceduralAnimator {
  private body: THREE.Group
  private family: LocomotionFamily
  private secondary?: LocomotionFamily
  private wings: BoneRef[] = []
  private chain: BoneRef[] = []
  private head: BoneRef | null = null
  private phase: number
  /** Smoothed intensity so clip<->procedural handoffs never pop. */
  private blend = 0

  constructor(body: THREE.Group, modelRoot: THREE.Object3D,
              family: LocomotionFamily, secondary?: LocomotionFamily,
              phaseSeed = 0) {
    this.body = body
    this.family = family
    this.secondary = secondary
    this.phase = phaseSeed * Math.PI * 2
    const chain: { ref: BoneRef; depth: number }[] = []
    modelRoot.traverse((obj) => {
      const bone = obj as THREE.Bone
      if (!bone.isBone) return
      const name = bone.name || ''
      const ref: BoneRef = {
        bone,
        rest: bone.rotation.clone(),
        side: LEFT_RE.test(name) ? -1 : RIGHT_RE.test(name) ? 1 : 0,
      }
      if (WING_RE.test(name)) this.wings.push(ref)
      else if (HEAD_RE.test(name) && !this.head) this.head = ref
      else if (CHAIN_RE.test(name)) chain.push({ ref, depth: boneDepth(bone) })
    })
    this.chain = chain.sort((a, b) => a.depth - b.depth).map((c) => c.ref)
  }

  get hasWings(): boolean { return this.wings.length > 0 }
  get chainLength(): number { return this.chain.length }

  private setBone(ref: BoneRef, x: number, z: number): void {
    ref.bone.rotation.set(ref.rest.x + x, ref.rest.y, ref.rest.z + z)
  }

  update(elapsed: number, dt: number, p: ProceduralParams): void {
    // Smooth intensity handoff (~0.3s time constant).
    const k = 1 - Math.exp(-dt / 0.3)
    this.blend += (THREE.MathUtils.clamp(p.intensity, 0, 1) - this.blend) * k
    const amp = this.blend
    const t = elapsed + this.phase
    const energy = THREE.MathUtils.clamp(p.energy, 0, 1)
    const vigor = 0.45 + energy * 0.75
    const moving = p.state === 'walk' || p.state === 'run' || p.state === 'escape'
      || p.state === 'approach' || p.state === 'swim' || p.state === 'fly'
    const gaitHz = (p.state === 'run' || p.state === 'escape' ? 2.6 : 1.7)
      * vigor * (0.7 + Math.min(1.6, p.velocity / 2.2) * 0.5)
    const gait = t * Math.PI * 2 * gaitHz

    // -- whole-body defaults: breathing + idle sway -------------------
    let bobY = Math.sin(t * 1.6 * vigor) * 0.02
    let pitch = Math.sin(t * 0.9) * 0.02
    let roll = Math.sin(t * 0.7 + 1.3) * 0.02
    let squash = 1 + Math.sin(t * 1.6 * vigor) * 0.015
    let yawSway = 0

    const family = (p.state === 'swim' && this.secondary === 'aquatic')
      ? 'aquatic' : this.family

    switch (family) {
      case 'bipedal':
      case 'quadrupedal':
        if (moving) {
          bobY += Math.abs(Math.sin(gait)) * 0.09 * vigor
          roll += Math.sin(gait) * (family === 'quadrupedal' ? 0.05 : 0.09)
          pitch += Math.sin(gait * 2) * 0.03 - (p.state === 'run' ? 0.1 : 0.03)
        }
        break
      case 'avian':
        if (p.state === 'fly' || p.state === 'escape') {
          bobY += Math.sin(gait * 0.9) * 0.12
          pitch -= 0.18
        } else if (moving) {
          bobY += Math.abs(Math.sin(gait)) * 0.06
          pitch += Math.sin(gait) * 0.08 // head-bob strut
        }
        break
      case 'serpentine':
        yawSway = Math.sin(t * (moving ? 3.2 : 1.1) * vigor) * (moving ? 0.22 : 0.08)
        roll += Math.sin(t * 1.4) * 0.05
        if (p.state === 'display') { bobY += 0.22; pitch -= 0.35 } // rearing up
        break
      case 'aquatic':
        yawSway = Math.sin(t * (moving ? 2.6 : 1.0) * vigor) * (moving ? 0.18 : 0.07)
        bobY += Math.sin(t * 1.3) * 0.06
        pitch += Math.sin(t * 1.7 + 0.6) * 0.05
        if (p.state === 'display') { bobY += 0.3; pitch -= 0.3 } // breaching threat
        break
      case 'insectoid':
        if (moving) {
          bobY += Math.abs(Math.sin(gait * 1.8)) * 0.035
          roll += Math.sin(gait * 1.8) * 0.06
          yawSway = Math.sin(gait * 0.9) * 0.06
        }
        break
      case 'plant':
        roll += Math.sin(t * 0.8) * 0.06
        pitch += Math.sin(t * 0.63 + 2) * 0.04
        squash = 1 + Math.sin(t * 1.1) * 0.02
        break
      case 'floating':
        bobY += Math.sin(t * 1.25 * vigor) * 0.14
        roll += Math.sin(t * 0.9) * 0.07
        pitch += Math.sin(t * 0.77 + 1) * 0.06
        yawSway = Math.sin(t * 0.5) * 0.1
        break
      case 'multi-limbed':
        if (moving) {
          bobY += Math.abs(Math.sin(gait * 1.4)) * 0.05
          roll += Math.sin(gait * 1.4) * 0.07
        }
        break
      case 'amorphous':
        squash = 1 + Math.sin(t * (moving ? 3.4 : 1.8) * vigor) * (moving ? 0.14 : 0.07)
        if (moving) bobY += Math.abs(Math.sin(gait)) * 0.05
        break
    }

    // -- semantic-state overlays ---------------------------------------
    switch (p.state) {
      case 'sleep':
        bobY = Math.sin(t * 0.9) * 0.015 - 0.06
        pitch = 0.14
        roll *= 0.3
        squash = 1 + Math.sin(t * 0.9) * 0.025
        break
      case 'recover':
        bobY *= 0.5
        pitch += 0.06
        break
      case 'feed':
      case 'drink': {
        // Periodic dip toward the ground/water.
        const dip = Math.max(0, Math.sin(t * 1.9 * vigor))
        pitch += dip * dip * 0.38
        bobY -= dip * 0.05
        break
      }
      case 'display':
        bobY += Math.abs(Math.sin(t * 3.2 * vigor)) * 0.1
        squash = 1 + Math.sin(t * 6.4) * 0.03
        break
      case 'play':
        bobY += Math.abs(Math.sin(t * (2.4 + p.playfulness * 2) * vigor))
          * (0.08 + p.playfulness * 0.16)
        roll += Math.sin(t * 3.1) * 0.08 * p.playfulness
        break
      case 'greet':
        bobY += Math.abs(Math.sin(t * 2.8)) * 0.07
        pitch -= 0.08
        break
      case 'groom':
        roll += Math.sin(t * 2.2) * 0.1
        pitch += 0.12 + Math.sin(t * 4.4) * 0.05
        break
      case 'investigate':
        yawSway += Math.sin(t * 1.8) * 0.16
        pitch += Math.sin(t * 2.6) * 0.06
        break
      case 'jump':
        bobY += Math.abs(Math.sin(t * 3.6)) * 0.3
        squash = 1 + Math.sin(t * 7.2) * 0.06
        break
      case 'attack':
        pitch -= Math.max(0, Math.sin(t * 4.2)) * 0.28
        bobY += Math.abs(Math.sin(t * 4.2)) * 0.06
        break
      case 'react':
        roll += Math.sin(t * 9) * 0.05
        pitch += 0.1
        break
      case 'defend':
        pitch += 0.12
        squash = 1.04
        break
      case 'ko':
        pitch = 0.5
        bobY = -0.08
        squash = 0.94
        break
      default:
        break
    }

    // -- apply whole-body transform (scaled by blend) ------------------
    this.body.position.y = bobY * amp
    this.body.rotation.set(pitch * amp, yawSway * amp, roll * amp)
    const sy = 1 + (squash - 1) * amp
    const sxz = 1 - (squash - 1) * 0.6 * amp
    this.body.scale.set(sxz, sy, sxz)

    // -- bone-level motion ---------------------------------------------
    if (this.wings.length) {
      const flying = p.state === 'fly' || p.state === 'escape'
        || (family === 'avian' && p.state === 'display')
      const flapHz = flying ? 3.4 * vigor : 0.5
      const flapAmp = flying ? 0.85 : p.state === 'display' ? 0.5 : 0.06
      const flap = Math.sin(t * Math.PI * 2 * flapHz) * flapAmp * amp
      for (const w of this.wings) {
        // Mirror by side; centre/unknown bones flap symmetrically.
        this.setBone(w, 0, flap * (w.side === 0 ? 1 : w.side))
      }
    }
    if (this.chain.length) {
      const undulate = family === 'serpentine' || family === 'aquatic'
        || this.secondary === 'serpentine'
      const waveHz = moving ? 2.4 : 0.9
      const waveAmp = (undulate ? 0.32 : 0.07) * amp * vigor
      this.chain.forEach((ref, i) => {
        const wave = Math.sin(t * Math.PI * 2 * waveHz * 0.5 - i * 0.85) * waveAmp
        this.setBone(ref, undulate ? wave * 0.35 : wave * 0.4, wave)
      })
    }
    if (this.head) {
      let headPitch = Math.sin(t * 1.3) * 0.05
      if (p.state === 'sleep') headPitch = 0.42
      else if (p.state === 'feed' || p.state === 'drink') {
        headPitch = Math.max(0, Math.sin(t * 1.9 * vigor)) * 0.4
      } else if (p.state === 'investigate') headPitch = Math.sin(t * 2.6) * 0.14
      else if (moving && family === 'avian') headPitch = Math.sin(gait) * 0.18
      this.setBone(this.head, headPitch * amp, Math.sin(t * 0.8) * 0.04 * amp)
    }
  }

  /** Restore rest pose (call before disposal / when fully clip-driven). */
  reset(): void {
    this.body.position.y = 0
    this.body.rotation.set(0, 0, 0)
    this.body.scale.set(1, 1, 1)
    for (const w of this.wings) this.setBone(w, 0, 0)
    for (const c of this.chain) this.setBone(c, 0, 0)
    if (this.head) this.setBone(this.head, 0, 0)
    this.blend = 0
  }
}
