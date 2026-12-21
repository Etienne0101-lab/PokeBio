// procedural — UCAS procedural animation layer.
//
// Many Gen 1 GLBs ship a skeleton with zero animation clips, and some
// anatomies (wings, serpentine bodies, amorphous forms) are poorly served
// by generic clips anyway. This layer synthesizes believable motion from
// the semantic state + locomotion family:
//
//   - whole-body transforms (bob, tilt, squash-stretch, hover, undulation
//     roll) that work on ANY model, rigged or static — never a frozen pose;
//   - bone-level motion where bones are discoverable by name heuristics
//     (wing fold/flap/glide, leg/arm gait swing, fin paddle, spine/tail
//     chain sine, ear/antenna/tail secondary, head bob/droop) with
//     amplitudes large enough to read at phone size;
//   - structural wing detection for avians whose wing bones carry
//     non-semantic names (symmetric lateral bone pairs), labelled via
//     `wingSource` so callers can report bone vs whole-body coverage.
//
// Wing state machine (avian/floating-with-wings): idle/sleep/feed fold
// the wings down against the body with breathing-scale motion; walk is a
// hop-flap strut; run/escape/fly is a full flap cycle whose amplitude and
// frequency scale with velocity; slow fly glides with wings spread.
//
// When a real clip covers the state, the component lowers `intensity`
// so procedural motion becomes a breathing/aliveness layer under the
// clip instead of fighting it. Personality/physiology arrive as plain
// params (energy, playfulness) — no hard coupling to PPIL/sim types.
import * as THREE from 'three'
import type { LocomotionFamily } from '../assets/model-registry'
import type { SemanticState } from './AnimationController'
import { clampGenome, type ParamGenome } from '../telemetry/paramGenome'
import { groundClampY } from '../upaas/math'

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
  /** RSI Lane 3 approved parameter genome; defaults when absent. */
  genome?: Partial<ParamGenome>
}

interface BoneRef {
  bone: THREE.Bone
  rest: THREE.Euler
  /** Bind scale/position: hard invariant, restored on every write
   *  so no layer (clip included) can grow/translate appendages. */
  restScale: THREE.Vector3
  restPosition: THREE.Vector3
  side: number // -1 left, +1 right, 0 centre
  /** Front (+1) / back (-1) by rest world z, for quadruped gait phase. */
  fore: number
  depth: number
  /** Leg-chain role; toes never receive gait swing (see legGaitRotation). */
  legRole?: LegRole
  armRole?: ArmRole
  restQuat: THREE.Quaternion
  /** Local rotation axes that move the child tip sagittally (forward)
   *  / laterally. Game rigs author limbs along +X, so euler-X "swing"
   *  was pure twist and Squirtle barely walked (2026-12-20). */
  sagAxis: THREE.Vector3
  latAxis: THREE.Vector3
  /** Axis rotating the tip downward (T-pose arm droop). */
  droopAxis: THREE.Vector3
  tPoseArm?: boolean
}

export type ArmRole = 'upper' | 'forearm' | 'hand' | 'finger'

export function armRoleFor(name: string, ancestorNames: string[] = []): ArmRole {
  if (/finger|thumb/i.test(name)
    || ancestorNames.some((a) => /hand|wrist/i.test(a))) return 'finger'
  if (/hand|wrist|paw/i.test(name)) return 'hand'
  if (/forearm|elbow/i.test(name)) return 'forearm'
  return 'upper'
}

/** Bounded arm-chain swing: upper arm swings, forearm follows at
 *  reduced amplitude with a slight elbow bend, hand trails, fingers
 *  hold rest. Cumulative rotation stays bounded (no compounding). */
export function armSwingRotation(
  role: ArmRole, phase: number, vigor: number, amp: number,
): number {
  const swing = Math.sin(phase) * 0.55 * vigor * amp
  switch (role) {
    case 'upper': return swing
    case 'forearm': return swing * 0.4
      - Math.max(0, Math.sin(phase + 0.6)) * 0.18 * amp
    case 'hand': return swing * 0.15
    case 'finger': return 0
  }
}

/** Grounding drop from the audit feetAboveFloor RATIO (foot-bone
 *  height above lowest bone, in body-height units — not native
 *  units). Ratios > 0.12 are unreliable landmarks (Bulbasaur 1.0:
 *  leg-bone average at the top of the span) and must not drop the
 *  model at all; bbox-min grounding already puts the lowest mesh
 *  vertex on the floor. Plausible small ratios drop by that share
 *  of rendered height, capped at 5%. */
export function groundingDropM(
  feetAboveRatio: number | null | undefined, actualHeightM: number,
): number {
  if (typeof feetAboveRatio !== 'number' || !Number.isFinite(feetAboveRatio)
    || feetAboveRatio <= 0 || feetAboveRatio > 0.12
    || !(actualHeightM > 0)) return 0
  return Math.min(feetAboveRatio, 0.05) * actualHeightM
}

/** Unified serpentine undulation: spine and tail segments share one
 *  wave (same frequency, continuous phase lag per segment) so the
 *  spine→tail junction cannot disjoint. Per-segment angle bounded;
 *  adjacent-segment difference bounded by construction. */
export function serpentineWave(
  t: number, segmentIndex: number, totalSegments: number,
  moving: boolean, amp: number, vigor = 1,
): number {
  const hz = (moving ? 1.35 : 0.5) * vigor
  const perSeg = Math.min(0.14, 1.1 / Math.max(4, totalSegments)) * amp
  // Travelling wave, head leads (phase lag grows toward tail);
  // envelope tapers head/tail tips so the coil flows instead of
  // kinking rigidly at the ends (Onix, 2026-12-20).
  const frac = totalSegments > 1 ? segmentIndex / (totalSegments - 1) : 0
  const envelope = 0.55 + 0.45 * Math.sin(Math.PI * Math.min(1, Math.max(0, frac)))
  return Math.sin(t * Math.PI * 2 * hz - segmentIndex * 0.55) * perSeg * envelope
}

/** Local axis whose positive rotation moves the child tip toward the
 *  desired world direction, given the bone's rest world orientation. */
export function swingAxisFor(
  childDirLocal: THREE.Vector3, desiredWorldDir: THREE.Vector3,
  restWorldQuat: THREE.Quaternion,
): THREE.Vector3 {
  const d = childDirLocal.clone().normalize()
  const w = desiredWorldDir.clone()
    .applyQuaternion(restWorldQuat.clone().invert()).normalize()
  const axis = new THREE.Vector3().crossVectors(d, w)
  if (axis.length() < 0.2) {
    const upLocal = new THREE.Vector3(0, 1, 0)
      .applyQuaternion(restWorldQuat.clone().invert())
    axis.crossVectors(d, upLocal)
  }
  if (axis.length() < 1e-6) axis.set(1, 0, 0)
  return axis.normalize()
}

export type LegRole = 'thigh' | 'shin' | 'foot' | 'toe'

const WING_RE = /wing|feather|pinion|alula|patagium|primary_?feather/i
const LEG_RE = /leg|thigh|knee|shin|calf|femur|tibia|fibula|hind|foreleg|rear_?leg|foot|ankle|talon|hoof|toe|claw/i
const TOE_RE = /toe|claw|talon|digit/i
const FOOT_RE = /foot|ankle|hoof/i
const SHIN_RE = /knee|shin|calf|tibia|fibula|lower_?leg/i

/** Classify a leg-chain bone. Ancestor names matter: toe chains hang
 * under a foot bone and often carry only index names. Pidgeotto has
 * 14 foot/toe bones; giving every one the full gait swing compounded
 * down the toe chains into wild foot rotation (2026-12-20 screenshots). */
export function legRoleFor(name: string, ancestorNames: string[] = []): LegRole {
  if (TOE_RE.test(name) || ancestorNames.some((a) => FOOT_RE.test(a) || TOE_RE.test(a))) return 'toe'
  if (FOOT_RE.test(name)) return 'foot'
  if (SHIN_RE.test(name)) return 'shin'
  return 'thigh'
}

/** Bounded per-role gait rotation (radians, local X).
 * Thigh swings, shin bends one way, foot counter-rotates so its world
 * orientation stays near rest, toes hold rest exactly. Cumulative
 * chain rotation is therefore bounded by the thigh swing alone. */
export function legGaitRotation(
  role: LegRole, phase: number, stride: number, vigor: number, amp: number,
): number {
  const swing = Math.sin(phase) * stride * vigor * amp
  const bend = Math.max(0, Math.sin(phase + 0.9)) * 0.35 * amp
  switch (role) {
    case 'thigh': return swing
    case 'shin': return -bend
    case 'foot': return Math.max(-0.45, Math.min(0.45, -(swing - bend) * 0.85))
    case 'toe': return 0
  }
}
const ARM_RE = /arm|shoulder|elbow|forearm|upper_?arm|humerus|wrist|hand|paw/i
const FIN_RE = /(^|[^a-z])fin([^a-z]|$)|flipper|dorsal|pectoral|caudal/i
const EAR_RE = /ear(?!th)|pinna/i
const ANTENNA_RE = /antenna|feeler|tentacle|tendril|vine|stalk/i
const TAIL_RE = /tail/i
const CHAIN_RE = /spine|neck|body|segment|vertebra|torso|chest/i
const HEAD_RE = /head|skull|cranium|beak/i
const LEFT_RE = /(^|[^a-z])(l|left)([^a-z]|$)|_l$|\.l$|[a-z]L$|left/i
const RIGHT_RE = /(^|[^a-z])(r|right)([^a-z]|$)|_r$|\.r$|[a-z]R$|right/i

const SIDE_PREFIX_RE = /(?:^|[\s_\d])([LR])(?=[A-Z])/

export function wingBoneSide(name: string): number {
  // Game skeletons prefix sides with no separator: "038 LArm",
  // "056 RArm". Without this every paired bone reported side 0 and
  // both wings rotated the same way (one folding, one raising).
  const prefix = SIDE_PREFIX_RE.exec(name)
  if (prefix) return prefix[1] === 'L' ? -1 : 1
  if (LEFT_RE.test(name)) return -1
  if (RIGHT_RE.test(name)) return 1
  return 0
}

function sideOf(name: string): number {
  return wingBoneSide(name)
}

/**
 * Wing root rotation offsets (local euler z = lift/fold, y = sweep).
 * Mirrored rigs: left wing child dir +X with local Y up-ish, right
 * wing child dir -X with local Y down-ish, so fold-down is +side on
 * z and flap-up is -side; sweep-back is +y on BOTH sides. The old
 * signs (z = side*(flap-fold), y = -side*fold) raised the wings
 * into a spread instead of folding them (2026-12-14 screenshot).
 */
export function wingRotation(
  side: number, fold: number, flap: number, amp: number, depthFade: number,
): { z: number; y: number } {
  const sd = side === 0 ? 1 : side
  return {
    z: sd * (fold * 1.05 * amp - flap * depthFade),
    y: fold * 0.55 * amp,
  }
}

function boneDepth(bone: THREE.Object3D): number {
  let depth = 0
  let node: THREE.Object3D | null = bone
  while (node?.parent) {
    depth += 1
    node = node.parent
  }
  return depth
}

// ---------------------------------------------------------------------------
// Pure movement logic (selftested): wing cycle + altitude gating + coverage
// ---------------------------------------------------------------------------

export interface WingCycle {
  /** 0 = fully spread, 1 = folded against the body. */
  fold: number
  /** Flap amplitude, radians at the wing root. */
  amplitude: number
  /** Flap frequency, Hz. */
  hz: number
  mode: 'folded' | 'hop-flap' | 'flap' | 'glide' | 'display'
}

/** Wing behaviour per semantic state. Idle birds perch with folded wings;
 *  only locomotion/display states spread them. */
export function wingCycleFor(
  state: SemanticState, velocity: number, energy = 0.8,
): WingCycle {
  const vigor = 0.55 + Math.max(0, Math.min(1, energy)) * 0.65
  switch (state) {
    case 'fly':
      // Slow flight glides; powered flight flaps hard.
      return velocity < 0.9
        ? { fold: 0.05, amplitude: 0.14, hz: 0.9, mode: 'glide' }
        : {
            fold: 0, mode: 'flap',
            amplitude: Math.min(1.05, 0.62 + velocity * 0.09),
            hz: (2.6 + Math.min(2.2, velocity * 0.35)) * vigor,
          }
    case 'escape':
    case 'run':
      return { fold: 0, amplitude: 1.0, hz: 4.4 * vigor, mode: 'flap' }
    case 'jump':
    case 'land':
      return { fold: 0.1, amplitude: 0.8, hz: 3.6 * vigor, mode: 'flap' }
    case 'walk':
    case 'approach':
      return { fold: 0.45, amplitude: 0.38, hz: 2.2 * vigor, mode: 'hop-flap' }
    case 'display':
    case 'greet':
    case 'play':
    case 'attack':
    case 'defend':
      return { fold: 0.08, amplitude: 0.55, hz: 2.8 * vigor, mode: 'display' }
    case 'sleep':
      return { fold: 1, amplitude: 0.03, hz: 0.35, mode: 'folded' }
    case 'feed':
    case 'drink':
      // Fully tucked while pecking/drinking: at fold 0.88 the long
      // primary tips draped to the ground plane and the feed body
      // pitch buried them (Pidgeotto Eat screenshot 2026-12-21).
      return { fold: 1, amplitude: 0.04, hz: 0.5, mode: 'folded' }
    default: // idle, groom, investigate, recover, react, ko, turn, swim
      return { fold: 0.88, amplitude: 0.07, hz: 0.55, mode: 'folded' }
  }
}

export interface FeedPosture {
  /** Whole-body pitch toward food/water (radians, capped). */
  bodyPitch: number
  /** Whole-body vertical offset; never negative while feeding. */
  bobY: number
  /** Head/neck dip carrying the reach instead of the body. */
  headPitch: number
  /** 0..1 dip phase (0 upright, 1 fully dipped). */
  dip: number
}

/** Feed/drink posture per family. Pecking/grazing reach comes from
 *  the head/neck, NOT whole-body pitch: the old uniform 0.38 rad
 *  body pitch about the feet origin rotated low body parts (folded
 *  wing tips, chest, forelegs) through the ground mesh while the
 *  ground clamp only compensated ~0.04 m (Pidgeotto Eat screenshot
 *  2026-12-21, wing tips buried). Body pitch is capped per family,
 *  bob lifts slightly with the dip instead of sinking, and the
 *  head dip deepens to keep the feeding read. */
export function feedPostureFor(
  family: LocomotionFamily, t: number, vigor = 1,
): FeedPosture {
  const raw = Math.max(0, Math.sin(t * 1.9 * vigor))
  const dip = raw * raw
  const bodyCap = family === 'avian' ? 0.1
    : family === 'quadrupedal' || family === 'insectoid'
      || family === 'multi-limbed' ? 0.12
    : family === 'serpentine' || family === 'aquatic'
      || family === 'floating' ? 0.14
    : 0.18 // bipedal/plant/amorphous bend at the waist/body
  return {
    bodyPitch: dip * bodyCap,
    bobY: dip * 0.03,
    headPitch: raw * 0.55,
    dip,
  }
}

const AIRBORNE_STATES: ReadonlySet<SemanticState> = new Set([
  'fly', 'escape', 'run', 'jump', 'land',
])
const SWIM_STATES: ReadonlySet<SemanticState> = new Set([
  'swim', 'run', 'escape', 'display', 'jump',
])

/**
 * Grounding gate: a requested altitude is honoured only when the state
 * actually leaves the ground. Avians perch (0) at idle/feed/sleep/play;
 * floating families keep a small labelled hover; aquatics ride the
 * surface only while swimming. Prevents the "hovering statue" spawn.
 */
export function effectiveAltitude(
  family: LocomotionFamily, state: SemanticState, requested: number,
): number {
  const req = Math.max(0, requested)
  // True floaters (gastly/haunter/magnemite class) keep a SMALL
  // labelled hover only — never the 1.6m flight height the viewer
  // requests, which read as hovering statues (2026-12-20 Gengar/
  // Haunter screenshots). Legged species are not floating family.
  if (family === 'floating') {
    if (state === 'sleep' || state === 'feed' || state === 'drink'
      || state === 'groom' || state === 'recover') return 0.28
    if (state === 'play' || state === 'display' || state === 'greet') return 0.5
    return 0.38
  }
  if (family === 'avian') return AIRBORNE_STATES.has(state) ? req : 0
  if (family === 'aquatic') return SWIM_STATES.has(state) ? Math.min(req, 0.6) : 0
  return state === 'jump' || state === 'escape' ? Math.min(req, 1.2) : 0
}

/** Scripted movement components per family (bone-level where the rig
 *  exposes them, whole-body otherwise — never frozen). */
export const FAMILY_MOVEMENT: Record<LocomotionFamily, string[]> = {
  bipedal: ['leg-gait', 'arm-counter-swing', 'head', 'tail/ear-secondary', 'breathing'],
  quadrupedal: ['leg-gait-4', 'head', 'tail-secondary', 'ear-secondary', 'breathing'],
  avian: ['wing-fold/flap/glide', 'leg-strut', 'head-bob', 'tail-fan', 'breathing'],
  serpentine: ['spine-undulation', 'head', 'rear-up-display', 'breathing'],
  aquatic: ['spine-undulation', 'fin-paddle', 'tail-sweep', 'breathing'],
  insectoid: ['leg-gait-6', 'antenna-secondary', 'head', 'breathing'],
  plant: ['sway', 'leaf/appendage-secondary', 'head', 'breathing-squash'],
  floating: ['hover-bob', 'drift-yaw', 'appendage-secondary', 'breathing'],
  'multi-limbed': ['limb-gait', 'tentacle-secondary', 'head', 'breathing'],
  amorphous: ['squash-ooze', 'hop', 'breathing'],
}

// ---------------------------------------------------------------------------

/** T-pose detection: upper-arm rest direction lateral + horizontal
 *  (arms authored spread). Rigged T-poses get a droop toward the
 *  body; static T-pose meshes (Electabuzz: no skeleton at all) get
 *  amplified whole-body organic motion instead. */
export function isTPoseArmDir(dir: [number, number, number]): boolean {
  const len = Math.hypot(dir[0], dir[1], dir[2]) || 1
  return Math.abs(dir[0] / len) > 0.68 && Math.abs(dir[1] / len) < 0.5
}

export interface WholeBodyOrganic {
  bobY: number; pitch: number; roll: number; yaw: number; squash: number
}

/** Organic whole-body motion for static / boneless models: weight
 *  shift, breathing, stride bounce with alternating roll+yaw so a
 *  T-posed mesh still walks organically instead of gliding rigid.
 *  Pure + selftested for non-trivial variance in every state. */
export function wholeBodyOrganic(
  state: SemanticState, t: number, moving: boolean, vigor = 1,
  playfulness = 0.5,
): WholeBodyOrganic {
  const gaitHz = (state === 'run' || state === 'escape' ? 2.6 : 1.7) * vigor
  const gait = t * Math.PI * 2 * gaitHz
  if (moving) {
    return {
      bobY: Math.abs(Math.sin(gait)) * 0.11 * vigor,
      pitch: Math.sin(gait * 2) * 0.045 - (state === 'run' ? 0.12 : 0.04),
      roll: Math.sin(gait) * 0.11,
      yaw: Math.sin(gait) * 0.09,
      squash: 1 + Math.sin(gait * 2) * 0.03,
    }
  }
  if (state === 'sleep') {
    return { bobY: Math.sin(t * 0.9) * 0.015, pitch: 0.14, roll: 0.01,
      yaw: 0, squash: 1 + Math.sin(t * 0.9) * 0.03 }
  }
  // Idle/feed/play: breathing + slow weight shift + scanning yaw.
  const play = state === 'play' ? 0.5 + playfulness : 1
  return {
    bobY: Math.sin(t * 1.6 * vigor) * 0.035 * play
      + (state === 'play' ? Math.abs(Math.sin(t * 3)) * 0.08 : 0),
    pitch: Math.sin(t * 0.9) * 0.045,
    roll: Math.sin(t * 0.62 + 1.3) * 0.055 * play,
    yaw: Math.sin(t * 0.45) * 0.09,
    squash: 1 + Math.sin(t * 1.6 * vigor) * 0.03,
  }
}

export class ProceduralAnimator {
  private body: THREE.Group
  private family: LocomotionFamily
  private secondary?: LocomotionFamily
  private wings: BoneRef[] = []
  private legs: BoneRef[] = []
  private arms: BoneRef[] = []
  private fins: BoneRef[] = []
  private ears: BoneRef[] = []
  private antennae: BoneRef[] = []
  private tails: BoneRef[] = []
  private chain: BoneRef[] = []
  private head: BoneRef | null = null
  private phase: number
  /** Smoothed intensity so clip<->procedural handoffs never pop. */
  private blend = 0
  /** Smoothed wing fold so perch<->flight transitions melt. */
  private fold = 0.88
  /** How wings were found: named bones, structural pair, or none. */
  readonly wingSource: 'named' | 'structural' | 'none'
  /** No skeleton at all (Electabuzz class): whole-body organic only. */
  readonly staticModel: boolean
  /** Upper arms authored spread (T-pose), rigged or static. */
  readonly tPose: boolean

  constructor(body: THREE.Group, modelRoot: THREE.Object3D,
              family: LocomotionFamily, secondary?: LocomotionFamily,
              phaseSeed = 0) {
    this.body = body
    this.family = family
    this.secondary = secondary
    this.phase = phaseSeed * Math.PI * 2
    const chain: BoneRef[] = []
    const all: BoneRef[] = []
    modelRoot.updateMatrixWorld(true)
    const wp = new THREE.Vector3()
    modelRoot.traverse((obj) => {
      const bone = obj as THREE.Bone
      if (!bone.isBone) return
      const name = bone.name || ''
      bone.getWorldPosition(wp)
      const ref: BoneRef = {
        bone,
        rest: bone.rotation.clone(),
        restScale: bone.scale.clone(),
        restPosition: bone.position.clone(),
        side: sideOf(name),
        fore: wp.z >= 0 ? 1 : -1,
        depth: boneDepth(bone),
        restQuat: bone.quaternion.clone(),
        sagAxis: new THREE.Vector3(1, 0, 0),
        latAxis: new THREE.Vector3(0, 0, 1),
        droopAxis: new THREE.Vector3(0, 0, 1),
      }
      {
        const childBone = bone.children.find(
          (c) => (c as THREE.Bone).isBone) as THREE.Bone | undefined
        const childDir = childBone && childBone.position.length() > 1e-9
          ? childBone.position.clone() : new THREE.Vector3(1, 0, 0)
        const restWorld = bone.getWorldQuaternion(new THREE.Quaternion())
        ref.sagAxis = swingAxisFor(childDir, new THREE.Vector3(0, 0, 1), restWorld)
        ref.latAxis = swingAxisFor(childDir, new THREE.Vector3(1, 0, 0), restWorld)
        ref.droopAxis = swingAxisFor(childDir, new THREE.Vector3(0, -1, 0), restWorld)
        if (childBone) {
          const cw = childBone.getWorldPosition(new THREE.Vector3())
          const dir = cw.sub(wp)
          ref.tPoseArm = isTPoseArmDir([dir.x, dir.y, dir.z])
        }
      }
      const ancestors: string[] = []
      for (let n = bone.parent; n; n = n.parent) ancestors.push(n.name || '')
      ref.legRole = legRoleFor(name, ancestors)
      ref.armRole = armRoleFor(name, ancestors)
      all.push(ref)
      // Avian wings ARE the arm chain on these rigs (Pidgeotto:
      // LArm/LForeArm/LHand, no wing-named bones at all). Classify
      // arm/hand bones as wings for avian family/secondary, or the
      // fold/flap layer never touches the actual wing.
      const winged = family === 'avian' || secondary === 'avian'
      if (WING_RE.test(name) || (winged && ARM_RE.test(name))) {
        this.wings.push(ref)
      }
      else if (HEAD_RE.test(name) && !this.head) this.head = ref
      else if (FIN_RE.test(name)) this.fins.push(ref)
      else if (EAR_RE.test(name)) this.ears.push(ref)
      else if (ANTENNA_RE.test(name)) this.antennae.push(ref)
      else if (TAIL_RE.test(name)) this.tails.push(ref)
      else if (LEG_RE.test(name)) this.legs.push(ref)
      else if (ARM_RE.test(name)) {
        // Quadruped forelegs are authored as arm/shoulder/hand chains
        // (Bulbasaur); they must gait as front legs, not counter-swing.
        if (family === 'quadrupedal') {
          ref.legRole = /hand|wrist|paw/i.test(name) ? 'foot'
            : /forearm|elbow/i.test(name) ? 'shin' : 'thigh'
          ref.fore = 1
          this.legs.push(ref)
        } else this.arms.push(ref)
      }
      else if (CHAIN_RE.test(name)) chain.push(ref)
    })
    this.chain = chain.sort((a, b) => a.depth - b.depth)
    // Unnamed leg chains: only the shallowest bone per side/fore group
    // is the thigh; deeper unnamed bones become shin/foot/toe by order
    // so swing can never compound down an unlabelled chain.
    {
      const groups = new Map<string, BoneRef[]>()
      for (const leg of this.legs) {
        const key = `${leg.side}:${leg.fore}`
        groups.set(key, [...(groups.get(key) ?? []), leg])
      }
      for (const group of groups.values()) {
        const unnamed = group.filter((l) => l.legRole === 'thigh')
          .sort((a, b) => a.depth - b.depth)
        unnamed.forEach((leg, i) => {
          if (i === 1) leg.legRole = 'shin'
          else if (i === 2) leg.legRole = 'foot'
          else if (i > 2) leg.legRole = 'toe'
        })
      }
    }
    {
      const groups = new Map<number, BoneRef[]>()
      for (const arm of this.arms) {
        groups.set(arm.side, [...(groups.get(arm.side) ?? []), arm])
      }
      for (const group of groups.values()) {
        const unnamed = group.filter((a) => a.armRole === 'upper')
          .sort((a, b) => a.depth - b.depth)
        unnamed.forEach((arm, i) => {
          if (i === 1) arm.armRole = 'forearm'
          else if (i === 2) arm.armRole = 'hand'
          else if (i > 2) arm.armRole = 'finger'
        })
      }
    }
    // Structural wing fallback: avians (or winged secondaries) whose wing
    // bones carry non-semantic names. Pick the most lateral symmetric
    // bone pair in the upper half of the body; children of those roots
    // flap with them. Labelled 'structural', never silently assumed.
    if (!this.wings.length
      && (family === 'avian' || secondary === 'avian')) {
      const placed = all.map((ref) => {
        ref.bone.getWorldPosition(wp)
        return { ref, x: wp.x, y: wp.y }
      })
      const maxY = Math.max(...placed.map((p) => p.y), 0.001)
      // Pick the SHALLOWEST lateral bone per side (the wing root),
      // not the most lateral (the tip): rotating only the tip left
      // the wing spread. Descendants join below.
      const maxAbsX = Math.max(...placed.map((p) => Math.abs(p.x)), 0.001)
      const lateral = placed
        .filter((p) => Math.abs(p.x) > Math.max(0.08, maxAbsX * 0.18)
          && p.y > maxY * 0.3 && p.ref !== this.head)
        .sort((a, b) => a.ref.depth - b.ref.depth
          || Math.abs(b.x) - Math.abs(a.x))
      const left = lateral.find((p) => p.x < 0)
      const right = lateral.find((p) => p.x > 0)
      if (left && right) {
        for (const hit of [left, right]) {
          hit.ref.side = hit.x < 0 ? -1 : 1
          this.wings.push(hit.ref)
          // Descendant bones join the flap at reduced amplitude via depth.
          hit.ref.bone.traverse((obj) => {
            const b = obj as THREE.Bone
            if (!b.isBone || b === hit.ref.bone) return
            const child = all.find((r) => r.bone === b)
            if (child && !this.wings.includes(child)) {
              child.side = hit.ref.side
              this.wings.push(child)
            }
          })
        }
        // Wing bones must not also drive gait/chain layers.
        const wingSet = new Set(this.wings.map((w) => w.bone))
        this.legs = this.legs.filter((r) => !wingSet.has(r.bone))
        this.arms = this.arms.filter((r) => !wingSet.has(r.bone))
        this.chain = this.chain.filter((r) => !wingSet.has(r.bone))
      }
    }
    // Structural spine chain: serpentine/aquatic rigs with unnamed
    // segment bones (Onix: Bone001..Bone017, zero name matches, so
    // the coil was rigid). Longest parent->child bone path is the
    // segment chain; head-led travelling wave drives it.
    if ((family === 'serpentine' || family === 'aquatic'
      || secondary === 'serpentine' || secondary === 'aquatic')
      && this.chain.length < 4 && all.length >= 4) {
      const byBone = new Map(all.map((r) => [r.bone, r]))
      const longestFrom = (ref: BoneRef): BoneRef[] => {
        let best: BoneRef[] = [ref]
        for (const c of ref.bone.children) {
          const child = byBone.get(c as THREE.Bone)
          if (!child) continue
          const path = [ref, ...longestFrom(child)]
          if (path.length > best.length) best = path
        }
        return best
      }
      let best: BoneRef[] = []
      for (const ref of all) {
        const path = longestFrom(ref)
        if (path.length > best.length) best = path
      }
      if (best.length >= 4) {
        this.chain = best
        const chainSet = new Set(best.map((r) => r.bone))
        this.tails = this.tails.filter((r) => !chainSet.has(r.bone))
      }
    }
    this.staticModel = all.length === 0
    this.tPose = this.staticModel
      ? family === 'bipedal'
      : this.arms.some((a) => a.armRole === 'upper' && a.tPoseArm)
    this.wingSource = this.wings.length
      ? (all.some((r) => WING_RE.test(r.bone.name || '')
          || ((family === 'avian' || secondary === 'avian')
            && ARM_RE.test(r.bone.name || '')))
        ? 'named' : 'structural')
      : 'none'
  }

  get hasWings(): boolean { return this.wings.length > 0 }
  get chainLength(): number { return this.chain.length }
  /** Bone-level components actually driven on this model instance. */
  get drivenComponents(): string[] {
    const out: string[] = []
    if (this.wings.length) out.push(`wings:${this.wingSource}`)
    if (this.legs.length) out.push('legs')
    if (this.arms.length) out.push('arms')
    if (this.fins.length) out.push('fins')
    if (this.ears.length) out.push('ears')
    if (this.antennae.length) out.push('antennae')
    if (this.tails.length) out.push('tail')
    if (this.chain.length) out.push('spine-chain')
    if (this.head) out.push('head')
    if (!out.length) out.push('whole-body')
    return out
  }

  /** Axis-correct swing: sagittal (forward/back) + lateral angles
   *  about the bone's own computed axes, composed on the rest pose. */
  private setBoneAxis(ref: BoneRef, sagittal: number, lateral = 0,
                      droop = 0): void {
    const q = ref.restQuat.clone()
    if (droop) q.multiply(new THREE.Quaternion()
      .setFromAxisAngle(ref.droopAxis, droop))
    if (sagittal) q.multiply(new THREE.Quaternion()
      .setFromAxisAngle(ref.sagAxis, sagittal))
    if (lateral) q.multiply(new THREE.Quaternion()
      .setFromAxisAngle(ref.latAxis, lateral))
    ref.bone.quaternion.copy(q)
    ref.bone.scale.copy(ref.restScale)
    ref.bone.position.copy(ref.restPosition)
  }

  private setBone(ref: BoneRef, x: number, z: number, y = 0): void {
    ref.bone.rotation.set(ref.rest.x + x, ref.rest.y + y, ref.rest.z + z)
    ref.bone.scale.copy(ref.restScale)
    ref.bone.position.copy(ref.restPosition)
  }

  update(elapsed: number, dt: number, p: ProceduralParams): void {
    const genome = clampGenome(p.genome)
    // Smooth intensity handoff (~0.3s, genome blend-time scaled).
    const k = 1 - Math.exp(-dt / (0.3 * genome.blend_time_scale))
    this.blend += (THREE.MathUtils.clamp(p.intensity, 0, 1) - this.blend) * k
    const amp = this.blend
    const t = elapsed + this.phase
    const energy = THREE.MathUtils.clamp(p.energy, 0, 1)
    const vigor = 0.45 + energy * 0.75
    const moving = p.state === 'walk' || p.state === 'run' || p.state === 'escape'
      || p.state === 'approach' || p.state === 'swim' || p.state === 'fly'
    const gaitHz = (p.state === 'run' || p.state === 'escape' ? 2.6 : 1.7)
      * vigor * (0.7 + Math.min(1.6, p.velocity / 2.2) * 0.5)
      * genome.gait_frequency_scale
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
        if (p.state === 'fly' || p.state === 'escape' || p.state === 'run') {
          bobY += Math.sin(gait * 0.9) * 0.12
          pitch -= 0.18
        } else if (moving) {
          bobY += Math.abs(Math.sin(gait)) * 0.06
          pitch += Math.sin(gait) * 0.08 // head-bob strut
        } else {
          // Perched: upright, alert micro-sway, occasional weight shift.
          pitch -= 0.05
          roll += Math.sin(t * 0.55) * 0.035
          yawSway = Math.sin(t * 0.42) * 0.05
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
        } else {
          yawSway = Math.sin(t * 1.9) * 0.04 // antenna-led scanning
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
        } else {
          roll += Math.sin(t * 1.1) * 0.04
        }
        break
      case 'amorphous':
        squash = 1 + Math.sin(t * (moving ? 3.4 : 1.8) * vigor) * (moving ? 0.14 : 0.07)
        if (moving) bobY += Math.abs(Math.sin(gait)) * 0.05
        break
    }

    // Static / boneless (or limbless) models: amplified organic
    // whole-body motion so a T-posed mesh breathes, shifts weight
    // and stride-bounces instead of gliding rigid (Electabuzz).
    if (this.staticModel || (!this.legs.length && !this.arms.length
      && !this.chain.length && !this.wings.length)) {
      const org = wholeBodyOrganic(p.state, t, moving, vigor, p.playfulness)
      bobY = org.bobY; pitch = org.pitch; roll = org.roll
      yawSway = org.yaw; squash = org.squash
    }

    // -- semantic-state overlays ---------------------------------------
    let feedDip = 0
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
        // Head/neck-led dip; body pitch capped per family and bob
        // lifts with the dip so folded wings/chest/forelegs never
        // rotate through the ground (see feedPostureFor).
        const fp = feedPostureFor(family, t, vigor)
        feedDip = fp.dip
        pitch += fp.bodyPitch
        bobY += fp.bobY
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
    // Ground clamp: negative bob (sleep settle, feed dip, breathing
    // trough) and pitch/roll about the feet origin clipped models
    // through the ground mesh (2026-12-15 screenshots).
    this.body.position.y = groundClampY(bobY, pitch, roll, amp)
    this.body.rotation.set(pitch * amp, yawSway * amp, roll * amp)
    const sy = 1 + (squash - 1) * amp
    const sxz = 1 - (squash - 1) * 0.6 * amp
    this.body.scale.set(sxz, sy, sxz)

    // -- wings: fold / hop-flap / flap / glide / display ----------------
    if (this.wings.length) {
      const cycle = wingCycleFor(p.state, p.velocity, energy)
      const fk = 1 - Math.exp(-dt / 0.35)
      const foldTarget = Math.min(1, cycle.fold * genome.wing_fold_gain)
      this.fold += (foldTarget - this.fold) * fk
      const flap = Math.sin(t * Math.PI * 2 * cycle.hz)
        * cycle.amplitude * amp
      const wingMinDepth = Math.min(...this.wings.map((w) => w.depth))
      for (const w of this.wings) {
        // Relative depth: wing root folds fully, tip segments less.
        const depthFade = Math.max(0.5,
          1 - (w.depth - wingMinDepth) * 0.18)
        const rot = wingRotation(w.side, this.fold, flap, amp, depthFade)
        this.setBone(
          w,
          Math.sin(t * Math.PI * 2 * cycle.hz - 0.7) * cycle.amplitude
            * 0.22 * amp * depthFade, // feather pitch lag
          rot.z,
          rot.y,
        )
      }
    }

    // -- leg gait: alternating swing, quadruped diagonal pairs ----------
    if (this.legs.length) {
      // Avians strut/hop: smaller stride than bipeds; run is airborne
      // flap, legs trail rather than sprint-cycle.
      const baseStride = family === 'avian'
        ? (p.state === 'run' || p.state === 'escape' ? 0.3 : 0.42)
        : (p.state === 'run' || p.state === 'escape' ? 0.7 : 0.5)
      const stride = (moving ? baseStride : 0) * genome.gait_amplitude_scale
      for (const leg of this.legs) {
        const pairPhase = family === 'quadrupedal' || family === 'insectoid'
          || family === 'multi-limbed'
          ? (leg.side * leg.fore > 0 ? 0 : Math.PI)
          : (leg.side >= 0 ? 0 : Math.PI)
        const role = leg.legRole ?? 'thigh'
        const rot = moving
          ? legGaitRotation(role, gait + pairPhase, stride, vigor, amp)
          : (role === 'thigh'
            ? Math.sin(t * 0.8 + pairPhase) * 0.03 * amp : 0)
        this.setBoneAxis(leg, rot)
      }
    }

    // -- arm counter-swing / reach gestures ------------------------------
    if (this.arms.length) {
      for (const arm of this.arms) {
        const sidePhase = arm.side >= 0 ? Math.PI : 0 // counter to same-side leg
        let swing = moving
          ? armSwingRotation(arm.armRole ?? 'upper', gait + sidePhase, vigor, amp)
          : Math.sin(t * 1.25 + sidePhase) * 0.09 * amp
            * (arm.armRole === 'upper' ? 1 : arm.armRole === 'forearm' ? 0.4 : 0.1)
        if (p.state === 'feed' || p.state === 'groom') {
          swing += Math.max(0, Math.sin(t * 2.6 + sidePhase)) * 0.5 * amp
        } else if (p.state === 'greet' || p.state === 'play') {
          swing += Math.sin(t * 4.6 + sidePhase) * 0.45 * amp // wave/beckon
        } else if (p.state === 'attack') {
          swing -= Math.max(0, Math.sin(t * 4.2)) * 0.7 * amp
        } else if (p.state === 'sleep') {
          swing = 0.18 * amp
        }
        // T-pose droop: spread upper arms lower toward the body
        // (less in display/play where spread reads as expression).
        const droop = arm.tPoseArm && arm.armRole === 'upper'
          ? (p.state === 'display' || p.state === 'play' ? 0.18 : 0.55) * amp
          : 0
        this.setBoneAxis(arm, swing, (arm.side || 1) * 0.04 * amp, droop)
      }
    }

    // -- fin paddle --------------------------------------------------------
    if (this.fins.length) {
      for (const fin of this.fins) {
        const paddle = Math.sin(
          t * Math.PI * 2 * (moving ? 1.9 : 0.8) * vigor
          + (fin.side >= 0 ? 0 : Math.PI) + fin.depth * 0.5,
        ) * (moving ? 0.5 : 0.18) * amp * genome.secondary_gain
        this.setBone(fin, paddle * 0.5, (fin.side || 1) * paddle)
      }
    }

    // -- ears / antennae / tentacles secondary -----------------------------
    for (const ear of this.ears) {
      const twitch = Math.sin(t * 2.3 + ear.side) * 0.1
        + (Math.sin(t * 0.37 + ear.side * 2) > 0.92 ? Math.sin(t * 26) * 0.16 : 0)
      const droop = p.state === 'sleep' ? 0.55 : p.state === 'defend' ? -0.3 : 0
      const earGain = amp * genome.secondary_gain * genome.ear_spring_scale
      this.setBone(ear, (twitch + droop) * earGain, (ear.side || 1) * droop * 0.5 * earGain)
    }
    for (const ant of this.antennae) {
      const wave = Math.sin(t * 2.9 * vigor + ant.depth * 0.9 + ant.side)
        * (moving ? 0.3 : 0.18) * amp * genome.secondary_gain
        * genome.antenna_spring_scale
        / Math.sqrt(Math.max(1, this.antennae.length / 2))
      this.setBone(ant, wave, wave * 0.6 * (ant.side || 1))
    }

    // -- tail secondary (wag / sweep / curl) --------------------------------
    const undulate = family === 'serpentine' || family === 'aquatic'
      || this.secondary === 'serpentine' || this.secondary === 'aquatic'
    if (this.tails.length && undulate) {
      // Same wave as the spine chain, segment index continuing past
      // the spine so phase is continuous across the junction.
      const total = this.chain.length + this.tails.length
      this.tails.forEach((tail, i) => {
        const wave = serpentineWave(
          t, this.chain.length + i, total, moving, amp, vigor)
        this.setBoneAxis(tail, wave * 0.25, wave)
      })
    } else if (this.tails.length) {
      const wagHz = p.state === 'play' || p.state === 'greet' ? 3.4
        : moving ? 1.8 : 0.9
      // Per-bone amplitude divided by sqrt(chain length): applying
      // the full wag to every tail segment cumulatively over-rotates
      // the tip (Pikachu's 3-bone tail read detached/oversized).
      const wagAmp = (p.state === 'play' || p.state === 'greet' ? 0.5
        : family === 'avian' ? 0.22 : 0.34) * amp
        / Math.sqrt(this.tails.length) * genome.secondary_gain
        * genome.tail_spring_scale
      this.tails.forEach((tail, i) => {
        const wave = Math.sin(t * Math.PI * 2 * wagHz * 0.5 - i * 0.8) * wagAmp
        const fan = family === 'avian'
          ? (p.state === 'display' ? -0.45 : this.fold * 0.18) * amp : 0
        this.setBoneAxis(tail, fan + wave * 0.3, wave)
      })
    }

    // -- spine/neck chain undulation -----------------------------------------
    if (this.chain.length) {
      if (undulate) {
        const total = this.chain.length + this.tails.length
        this.chain.forEach((ref, i) => {
          const wave = serpentineWave(t, i, total, moving, amp, vigor)
          this.setBoneAxis(ref, wave * 0.25, wave)
        })
      } else {
        const waveAmp = 0.07 * amp * vigor
          / Math.sqrt(Math.max(1, this.chain.length - 1))
        // Neck/spine share of the feed reach, divided across the
        // chain so it cannot compound into a body fold.
        const neckDip = feedDip * 0.3 * amp
          / Math.max(1, this.chain.length)
        this.chain.forEach((ref, i) => {
          const wave = Math.sin(t * Math.PI * 2 * 0.45 - i * 0.85) * waveAmp
          this.setBoneAxis(ref, wave * 0.4 + neckDip, wave)
        })
      }
    }

    // -- head ------------------------------------------------------------------
    if (this.head) {
      let headPitch = Math.sin(t * 1.3) * 0.05
      let headYaw = Math.sin(t * 0.8) * 0.06
      if (p.state === 'sleep') headPitch = 0.42
      else if (p.state === 'feed' || p.state === 'drink') {
        headPitch = feedPostureFor(family, t, vigor).headPitch
      } else if (p.state === 'investigate') {
        headPitch = Math.sin(t * 2.6) * 0.14
        headYaw = Math.sin(t * 1.8) * 0.3
      } else if (moving && family === 'avian') headPitch = Math.sin(gait) * 0.18
      else if (family === 'avian') {
        // Perched birds scan with quick head turns.
        headYaw = Math.sin(t * 0.9) * 0.35 + Math.sin(t * 2.7) * 0.08
        headPitch = Math.sin(t * 1.7) * 0.07
      } else if (p.state === 'greet' || p.state === 'play') {
        headPitch = Math.sin(t * 3.4) * 0.12 - 0.06
      }
      this.setBone(this.head, headPitch * amp, Math.sin(t * 0.8) * 0.04 * amp,
        headYaw * amp)
    }
  }

  /** Restore rest pose (call before disposal / when fully clip-driven). */
  reset(): void {
    this.body.position.y = 0
    this.body.rotation.set(0, 0, 0)
    this.body.scale.set(1, 1, 1)
    for (const list of [this.wings, this.legs, this.arms, this.fins,
      this.ears, this.antennae, this.tails, this.chain]) {
      for (const ref of list) this.setBone(ref, 0, 0)
    }
    if (this.head) this.setBone(this.head, 0, 0)
    this.blend = 0
    this.fold = 0.88
  }
}
