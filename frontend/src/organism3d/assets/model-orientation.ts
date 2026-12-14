// model-orientation — native-axis normalization for organism GLBs.
//
// Most Gen-1 models in the registry are authored Y-up / +Z-forward,
// but not all: Pikachu's skeleton is authored Z-up / -Y-forward
// (feet z≈0.16, head z≈1.42, ears z≈2.26, hands y≈-2.03, tail
// y≈-0.51 in template space), so rendering it uncorrected lays the
// body face-down with the tail pointing at the sky (Stephen's
// 2026-12-14 screenshot). This module detects the native up/forward
// axes from skeleton landmarks (head/ears, hips, feet, tail),
// conservatively: a correction is applied only when an axis is
// clearly dominant, otherwise identity. Verified species overrides
// live in the registry table (SPECIES_ORIENTATION_CORRECTIONS) and
// win over the heuristic. Models stay URL-only; this only rotates
// the loaded instance.
import * as THREE from 'three'
import type { LocomotionFamily } from './model-registry'
import { auditOrientation } from './model-audit'

/**
 * Verified native-orientation corrections (re-exported by the model
 * registry). Only species whose GLB skeleton was inspected and found
 * NOT to be Y-up/+Z-forward belong here; everything else goes through
 * the conservative skeleton-landmark heuristic, then identity.
 */
export const SPECIES_ORIENTATION_CORRECTIONS: Record<string, {
  nativeUp: [number, number, number]
  nativeForward: [number, number, number]
  label: string
}> = {
  // Inspected 2026-12-14: feet z≈0.16, head z≈1.42, ears z≈2.26,
  // hands y≈-2.03, tail base y≈-0.98 — authored Z-up / -Y-forward.
  // Uncorrected it renders face-planted with the tail skyward.
  pikachu: {
    nativeUp: [0, 0, 1],
    nativeForward: [0, -1, 0],
    label: 'verified GLB skeleton: native Z-up / -Y-forward -> Y-up/+Z-forward',
  },
}

export type Vec3Tuple = [number, number, number]

export interface OrientationLandmarks {
  head?: Vec3Tuple
  ears?: Vec3Tuple
  hips?: Vec3Tuple
  feet?: Vec3Tuple
  toes?: Vec3Tuple
  tail?: Vec3Tuple
}

export interface OrientationCorrection {
  /** Quaternion [x,y,z,w] rotating native model space to Y-up/+Z-fwd. */
  quaternion: [number, number, number, number]
  source: 'species-table' | 'skeleton-heuristic' | 'identity'
  /** Human-readable provenance for inspector/docs. */
  label: string
  nativeUp: Vec3Tuple
  nativeForward: Vec3Tuple
}

const IDENTITY: OrientationCorrection = {
  quaternion: [0, 0, 0, 1],
  source: 'identity',
  label: 'native Y-up / +Z-forward (no correction)',
  nativeUp: [0, 1, 0],
  nativeForward: [0, 0, 1],
}

const sub = (a: Vec3Tuple, b: Vec3Tuple): Vec3Tuple =>
  [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
const len = (a: Vec3Tuple) => Math.hypot(a[0], a[1], a[2])

/** Snap a vector to its dominant signed axis when clearly dominant. */
export function snapAxis(
  v: Vec3Tuple, dominance = 1.45,
): Vec3Tuple | null {
  const abs = [Math.abs(v[0]), Math.abs(v[1]), Math.abs(v[2])]
  const order = [0, 1, 2].sort((a, b) => abs[b] - abs[a])
  const [top, second] = order
  if (abs[top] < 1e-6) return null
  if (abs[second] > 0 && abs[top] / abs[second] < dominance) return null
  const out: Vec3Tuple = [0, 0, 0]
  out[top] = Math.sign(v[top])
  return out
}

function cross(a: Vec3Tuple, b: Vec3Tuple): Vec3Tuple {
  return [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ]
}

/**
 * Quaternion rotating the native (right, up, forward) basis onto
 * world (+X, +Y, +Z). R = transpose of the basis-column matrix.
 */
export function quaternionFromNativeBasis(
  up: Vec3Tuple, forward: Vec3Tuple,
): [number, number, number, number] {
  const right = cross(up, forward)
  // Row-major R where R·right=X, R·up=Y, R·forward=Z.
  const m = [
    [right[0], right[1], right[2]],
    [up[0], up[1], up[2]],
    [forward[0], forward[1], forward[2]],
  ]
  const trace = m[0][0] + m[1][1] + m[2][2]
  let x: number, y: number, z: number, w: number
  if (trace > 0) {
    const s = Math.sqrt(trace + 1) * 2
    w = s / 4
    x = (m[2][1] - m[1][2]) / s
    y = (m[0][2] - m[2][0]) / s
    z = (m[1][0] - m[0][1]) / s
  } else if (m[0][0] > m[1][1] && m[0][0] > m[2][2]) {
    const s = Math.sqrt(1 + m[0][0] - m[1][1] - m[2][2]) * 2
    w = (m[2][1] - m[1][2]) / s
    x = s / 4
    y = (m[0][1] + m[1][0]) / s
    z = (m[0][2] + m[2][0]) / s
  } else if (m[1][1] > m[2][2]) {
    const s = Math.sqrt(1 + m[1][1] - m[0][0] - m[2][2]) * 2
    w = (m[0][2] - m[2][0]) / s
    x = (m[0][1] + m[1][0]) / s
    y = s / 4
    z = (m[1][2] + m[2][1]) / s
  } else {
    const s = Math.sqrt(1 + m[2][2] - m[0][0] - m[1][1]) * 2
    w = (m[1][0] - m[0][1]) / s
    x = (m[0][2] + m[2][0]) / s
    y = (m[1][2] + m[2][1]) / s
    z = s / 4
  }
  const n = Math.hypot(x, y, z, w) || 1
  return [x / n, y / n, z / n, w / n]
}

const UPRIGHT: ReadonlySet<LocomotionFamily> = new Set([
  'bipedal', 'avian', 'plant', 'floating', 'amorphous',
])

/**
 * Detect native orientation from skeleton landmarks. Pure and
 * conservative: ambiguous landmarks yield identity rather than a
 * guessed rotation that could tip a correct model over.
 */
export function orientationFromLandmarks(
  family: LocomotionFamily, lm: OrientationLandmarks,
): OrientationCorrection {
  // Head first: ear/leaf/crest bones can sit offset enough to skew
  // the axis evidence (vileplume/venonat false positives in audit).
  const top = lm.head ?? lm.ears
  if (!top || !lm.hips) return IDENTITY
  let upVec: Vec3Tuple
  let forwardVec: Vec3Tuple
  if (UPRIGHT.has(family)) {
    // Standing body plan: feet->head is up. Forward evidence, in
    // order: toes point forward; a long tail->head horizontal span;
    // otherwise no evidence (identity forward below). Head-hips alone
    // is NOT forward evidence — its small z offset flipped machoke,
    // poliwrath, mr-mime and mewtwo to backward in the 151 audit.
    upVec = sub(top, lm.feet ?? lm.hips)
    if (lm.toes && lm.feet) {
      forwardVec = sub(lm.toes, lm.feet)
    } else if (lm.tail && lm.head) {
      forwardVec = sub(lm.head, lm.tail)
    } else {
      forwardVec = [0, 0, 0]
    }
  } else {
    // Horizontal body plan: hips->head is forward, feet->hips is up.
    // Without feet (serpentine/aquatic), assume authored Y-up unless
    // the forward axis itself proves otherwise below.
    forwardVec = lm.head ? sub(lm.head, lm.hips) : [0, 0, 1]
    upVec = lm.feet ? sub(lm.hips, lm.feet) : [0, 1, 0]
    // Segment-chain posture (weedle): head straight above hips with
    // feet averaged along the chain reads as upside-down; it is not.
    if (snapAxis(forwardVec, 1.3)?.[1] === 1
      && snapAxis(upVec)?.[1] === -1) return IDENTITY
    // Rearing serpentine/aquatic (gyarados): head far above hips is
    // posture, not the forward axis — do not snap forward to +Y.
    if (Math.abs(forwardVec[1]) > Math.abs(forwardVec[2])
      && Math.abs(forwardVec[1]) > Math.abs(forwardVec[0])) {
      forwardVec = [forwardVec[0], 0, forwardVec[2]]
      if (len(forwardVec) < 1e-6) forwardVec = [0, 0, 1]
    }
  }
  const up = snapAxis(upVec)
  if (!up) return IDENTITY
  // Ambiguous body axis: an upside-down up reading whose forward
  // evidence points straight up (weedle's segment chain: head above
  // hips, feet averaged along the chain) is posture, not orientation.
  const forwardAxis = snapAxis(forwardVec, 1.3)
  if (up[1] === -1 && forwardAxis?.[1] === 1) return IDENTITY
  // Forward: project out the up axis, then snap what remains. Weak
  // horizontal evidence (< 18% of the up span) is ignored: tail-base
  // z-offsets of a few centimetres are not a facing direction.
  const dot = forwardVec[0] * up[0] + forwardVec[1] * up[1]
    + forwardVec[2] * up[2]
  const flat: Vec3Tuple = [
    forwardVec[0] - dot * up[0],
    forwardVec[1] - dot * up[1],
    forwardVec[2] - dot * up[2],
  ]
  let forward = len(flat) >= 0.18 * len(upVec)
    ? snapAxis(flat, 1.3)
    : null
  if (!forward) {
    // Weak forward evidence: only trust the up correction when the
    // model is clearly not Y-up, completing the basis with the
    // conventional forward for that up axis.
    if (up[1] === 1) return IDENTITY
    forward = Math.abs(up[2]) === 1 ? [0, -up[2], 0] : [0, 0, 1]
  }
  if (up[1] === 1 && forward[2] === 1) return IDENTITY
  return {
    quaternion: quaternionFromNativeBasis(up, forward),
    source: 'skeleton-heuristic',
    label: `skeleton landmarks: native up [${up.join(',')}] `
      + `forward [${forward.join(',')}] -> Y-up/+Z-forward`,
    nativeUp: up,
    nativeForward: forward,
  }
}

const HEAD_RE = /head|skull|cranium/i
const EAR_RE = /ear(?!th)|pinna/i
const HIPS_RE = /hips?|waist|pelvis/i
const FOOT_RE = /foot|talon|hoof/i
const TOE_RE = /toe/i
const LEG_RE = /leg|thigh|shin|calf/i
const TAIL_RE = /tail/i
const NON_ANATOMICAL_RE = /camera|stereo|aim|target|ik_|pole/i

function average(points: THREE.Vector3[]): Vec3Tuple | undefined {
  if (!points.length) return undefined
  const sum = points.reduce(
    (acc, p) => acc.add(p), new THREE.Vector3())
  sum.divideScalar(points.length)
  return [sum.x, sum.y, sum.z]
}

/** Extract anatomical landmark positions (template space) from bones. */
export function landmarksFromInstance(
  instance: THREE.Object3D,
): OrientationLandmarks {
  instance.updateMatrixWorld(true)
  const buckets: Record<keyof OrientationLandmarks, THREE.Vector3[]> = {
    head: [], ears: [], hips: [], feet: [], toes: [], tail: [],
  }
  const tailDepths: { p: THREE.Vector3; depth: number }[] = []
  instance.traverse((obj) => {
    const bone = obj as THREE.Bone
    if (!bone.isBone) return
    const name = bone.name || ''
    if (NON_ANATOMICAL_RE.test(name)) return
    const p = bone.getWorldPosition(new THREE.Vector3())
    if (EAR_RE.test(name)) buckets.ears.push(p)
    else if (HEAD_RE.test(name)) buckets.head.push(p)
    else if (HIPS_RE.test(name)) buckets.hips.push(p)
    else if (TOE_RE.test(name)) buckets.toes.push(p)
    else if (FOOT_RE.test(name)) buckets.feet.push(p)
    else if (TAIL_RE.test(name)) {
      let depth = 0
      let node: THREE.Object3D | null = bone
      while (node?.parent) { depth += 1; node = node.parent }
      tailDepths.push({ p, depth })
    }
  })
  if (!buckets.feet.length) {
    // No foot/toe bones: leg bones are the lowest landmark available.
    instance.traverse((obj) => {
      const bone = obj as THREE.Bone
      if (bone.isBone && LEG_RE.test(bone.name || '')
        && !NON_ANATOMICAL_RE.test(bone.name || '')) {
        buckets.feet.push(bone.getWorldPosition(new THREE.Vector3()))
      }
    })
  }
  // Tail base = shallowest tail bone (forward reference), not the tip.
  tailDepths.sort((a, b) => a.depth - b.depth)
  return {
    head: average(buckets.head),
    ears: average(buckets.ears),
    hips: average(buckets.hips),
    feet: average(buckets.feet),
    toes: average(buckets.toes),
    tail: tailDepths.length
      ? [tailDepths[0].p.x, tailDepths[0].p.y, tailDepths[0].p.z]
      : undefined,
  }
}

/**
 * Resolve the orientation correction for a loaded instance: verified
 * species table first, skeleton heuristic second, identity last.
 */
export function resolveOrientation(
  species: string, family: LocomotionFamily, instance: THREE.Object3D,
): OrientationCorrection {
  const table = SPECIES_ORIENTATION_CORRECTIONS[species.toLowerCase()]
    ?? auditOrientation(species)
  if (table) {
    return {
      quaternion: quaternionFromNativeBasis(table.nativeUp, table.nativeForward),
      source: SPECIES_ORIENTATION_CORRECTIONS[species.toLowerCase()] ? 'species-table' : 'skeleton-heuristic',
      label: table.label,
      nativeUp: table.nativeUp,
      nativeForward: table.nativeForward,
    }
  }
  try {
    return orientationFromLandmarks(family, landmarksFromInstance(instance))
  } catch {
    return IDENTITY
  }
}

/** AABB of `bounds` after applying a correction quaternion. */
export function rotatedBounds(
  bounds: THREE.Box3, quaternion: [number, number, number, number],
): THREE.Box3 {
  const q = new THREE.Quaternion(...quaternion)
  const out = new THREE.Box3()
  const corner = new THREE.Vector3()
  for (const x of [bounds.min.x, bounds.max.x]) {
    for (const y of [bounds.min.y, bounds.max.y]) {
      for (const z of [bounds.min.z, bounds.max.z]) {
        corner.set(x, y, z).applyQuaternion(q)
        out.expandByPoint(corner)
      }
    }
  }
  return out
}
