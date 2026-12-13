// UPAAS anatomy engine — universal anatomical vocabulary, rig families,
// joint ROM, and per-species capability profiles (pure, node-testable).
//
// Rig families align with the existing UORIE locomotion families so the
// anatomy layer composes with UCAS/navmesh instead of duplicating them.
// Hybrid bodies are component sets, not a single template: a quadruped
// with wings and a flexible tail is quadrupedal + wing + tail chain.
import type { LocomotionFamily, ModelManifest } from '../assets/model-registry'
import type { RomLimits } from './math'

export type AnatomicalComponent =
  | 'torso' | 'spine' | 'neck' | 'head' | 'jaw' | 'eyes' | 'ears'
  | 'arm' | 'hand' | 'leg' | 'foot' | 'tail' | 'wing' | 'fin'
  | 'antenna' | 'whisker' | 'appendage'

export const ALL_COMPONENTS: AnatomicalComponent[] = [
  'torso', 'spine', 'neck', 'head', 'jaw', 'eyes', 'ears', 'arm',
  'hand', 'leg', 'foot', 'tail', 'wing', 'fin', 'antenna', 'whisker',
  'appendage',
]

export type RigFamily = LocomotionFamily

/** Expected components per rig family (what to look for in a skeleton). */
export const FAMILY_COMPONENTS: Record<RigFamily, AnatomicalComponent[]> = {
  bipedal: ['torso', 'spine', 'neck', 'head', 'jaw', 'eyes', 'ears', 'arm', 'hand', 'leg', 'foot', 'tail'],
  quadrupedal: ['torso', 'spine', 'neck', 'head', 'jaw', 'eyes', 'ears', 'leg', 'foot', 'tail'],
  avian: ['torso', 'spine', 'neck', 'head', 'jaw', 'eyes', 'leg', 'foot', 'tail', 'wing'],
  serpentine: ['torso', 'spine', 'neck', 'head', 'jaw', 'eyes', 'tail'],
  aquatic: ['torso', 'spine', 'neck', 'head', 'jaw', 'eyes', 'fin', 'tail', 'whisker'],
  insectoid: ['torso', 'spine', 'head', 'jaw', 'eyes', 'leg', 'antenna', 'wing', 'appendage'],
  plant: ['torso', 'spine', 'head', 'eyes', 'appendage'],
  floating: ['torso', 'head', 'eyes', 'appendage'],
  'multi-limbed': ['torso', 'spine', 'head', 'jaw', 'eyes', 'leg', 'appendage', 'antenna'],
  amorphous: ['torso', 'head', 'eyes'],
}

const D = Math.PI / 180
/** Default joint ROM per component (radians). Conservative: additive
 *  UPAAS offsets stay inside these so unknown axis conventions read as
 *  organic motion, never breakage. */
export const COMPONENT_ROM: Record<AnatomicalComponent, RomLimits> = {
  torso: { pitch: [-35 * D, 35 * D], yaw: [-40 * D, 40 * D], roll: [-30 * D, 30 * D] },
  spine: { pitch: [-30 * D, 30 * D], yaw: [-35 * D, 35 * D], roll: [-25 * D, 25 * D] },
  neck: { pitch: [-45 * D, 55 * D], yaw: [-70 * D, 70 * D], roll: [-35 * D, 35 * D] },
  head: { pitch: [-40 * D, 50 * D], yaw: [-75 * D, 75 * D], roll: [-40 * D, 40 * D] },
  jaw: { pitch: [-5 * D, 55 * D], yaw: [-8 * D, 8 * D], roll: [-5 * D, 5 * D] },
  eyes: { pitch: [-30 * D, 30 * D], yaw: [-40 * D, 40 * D], roll: [0, 0] },
  ears: { pitch: [-50 * D, 40 * D], yaw: [-30 * D, 30 * D], roll: [-45 * D, 45 * D] },
  arm: { pitch: [-150 * D, 150 * D], yaw: [-90 * D, 90 * D], roll: [-90 * D, 90 * D] },
  hand: { pitch: [-70 * D, 70 * D], yaw: [-40 * D, 40 * D], roll: [-40 * D, 40 * D] },
  leg: { pitch: [-110 * D, 110 * D], yaw: [-45 * D, 45 * D], roll: [-50 * D, 50 * D] },
  foot: { pitch: [-50 * D, 50 * D], yaw: [-30 * D, 30 * D], roll: [-30 * D, 30 * D] },
  tail: { pitch: [-60 * D, 60 * D], yaw: [-70 * D, 70 * D], roll: [-45 * D, 45 * D] },
  wing: { pitch: [-80 * D, 80 * D], yaw: [-50 * D, 50 * D], roll: [-110 * D, 60 * D] },
  fin: { pitch: [-60 * D, 60 * D], yaw: [-50 * D, 50 * D], roll: [-70 * D, 70 * D] },
  antenna: { pitch: [-60 * D, 60 * D], yaw: [-60 * D, 60 * D], roll: [-60 * D, 60 * D] },
  whisker: { pitch: [-40 * D, 40 * D], yaw: [-50 * D, 50 * D], roll: [-30 * D, 30 * D] },
  appendage: { pitch: [-90 * D, 90 * D], yaw: [-90 * D, 90 * D], roll: [-90 * D, 90 * D] },
}

/** Family ROM adjustments: serpentine/aquatic spines bend further;
 *  plant/floating heads barely articulate. */
export function romFor(family: RigFamily, component: AnatomicalComponent): RomLimits {
  const base = COMPONENT_ROM[component]
  const scale = (r: RomLimits, s: number): RomLimits => ({
    pitch: [r.pitch[0] * s, r.pitch[1] * s],
    yaw: [r.yaw[0] * s, r.yaw[1] * s],
    roll: [r.roll[0] * s, r.roll[1] * s],
  })
  if ((family === 'serpentine' || family === 'aquatic')
    && (component === 'spine' || component === 'tail' || component === 'neck')) {
    return scale(base, 1.5)
  }
  if ((family === 'plant' || family === 'floating' || family === 'amorphous')
    && (component === 'head' || component === 'neck')) {
    return scale(base, 0.55)
  }
  if (family === 'avian' && component === 'neck') return scale(base, 1.35)
  return base
}

export interface AnatomyProfile {
  species: string
  family: RigFamily
  secondaryFamily?: RigFamily
  /** Components this body plan is expected to have. */
  expectedComponents: AnatomicalComponent[]
  /** Model support known before load (from registry manifest). */
  modelSupport: {
    animationStatus: string
    skeletonJoints: number | null
    shippedClips: number
    rigged: boolean
    /** 'full' rigged+clips, 'procedural' rigged no clips, 'whole-body' static. */
    articulation: 'full' | 'procedural' | 'whole-body'
  }
  /** Animation fidelity ceiling by model support (L0 best .. L3 state only). */
  maxFidelity: 0 | 1 | 2
}

/** Anatomy profile from a registry manifest (pre-load capability). */
export function anatomyProfile(manifest: ModelManifest): AnatomyProfile {
  const family = manifest.locomotion_family
  const expected = new Set<AnatomicalComponent>(FAMILY_COMPONENTS[family])
  if (manifest.secondary_family) {
    for (const c of FAMILY_COMPONENTS[manifest.secondary_family]) expected.add(c)
  }
  const status = manifest.animation_status
  const rigged = status !== 'static'
    && (manifest.skeleton_joints === null || manifest.skeleton_joints > 0)
  const articulation = status === 'clips' ? 'full'
    : rigged ? 'procedural' : 'whole-body'
  return {
    species: manifest.name,
    family,
    secondaryFamily: manifest.secondary_family,
    expectedComponents: [...expected],
    modelSupport: {
      animationStatus: status,
      skeletonJoints: manifest.skeleton_joints,
      shippedClips: manifest.animation_clips.length,
      rigged,
      articulation,
    },
    maxFidelity: articulation === 'full' ? 0 : articulation === 'procedural' ? 1 : 2,
  }
}

/** Stephen's UPAAS benchmark five: hardest anatomy classes first. */
export const BENCHMARK_FIVE = [
  'pikachu', 'bulbasaur', 'pidgeotto', 'squirtle', 'gyarados',
] as const

export const BENCHMARK_FOCUS: Record<string, string> = {
  pikachu: 'facial expression, bipedal limbs, ear + tail articulation',
  bulbasaur: 'quadrupedal four-leg IK, spine, head/bulb movement',
  pidgeotto: 'wing articulation, flight, landing/perching',
  squirtle: 'bipedal + swimming, arm/leg coordination, shell body',
  gyarados: 'long-chain spine FABRIK, serpentine swimming, jaw/fins',
}

/** Animation fidelity levels (performance architecture). */
export type FidelityLevel = 0 | 1 | 2 | 3
export const FIDELITY_LABELS: Record<FidelityLevel, string> = {
  0: 'L0 full articulation + facial + IK',
  1: 'L1 skeletal + expression, limited IK',
  2: 'L2 simplified locomotion, reduced updates',
  3: 'L3 simulation state only, animation suspended',
}
