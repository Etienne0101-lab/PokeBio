// UPAAS math — pure, dependency-free solvers (node-testable).
//
// Concepts borrowed (not code) from procedural-animation references:
// two-bone IK, FABRIK chains, spring-damper secondary motion, ROM
// clamping. Original implementation for PokeBio; no GPL code copied.

export type Vec3 = [number, number, number]

export const v3 = {
  add: (a: Vec3, b: Vec3): Vec3 => [a[0] + b[0], a[1] + b[1], a[2] + b[2]],
  sub: (a: Vec3, b: Vec3): Vec3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]],
  scale: (a: Vec3, s: number): Vec3 => [a[0] * s, a[1] * s, a[2] * s],
  dot: (a: Vec3, b: Vec3): number => a[0] * b[0] + a[1] * b[1] + a[2] * b[2],
  cross: (a: Vec3, b: Vec3): Vec3 => [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ],
  length: (a: Vec3): number => Math.hypot(a[0], a[1], a[2]),
  normalize: (a: Vec3): Vec3 => {
    const l = v3.length(a)
    return l < 1e-9 ? [0, 1, 0] : v3.scale(a, 1 / l)
  },
  lerp: (a: Vec3, b: Vec3, t: number): Vec3 => [
    a[0] + (b[0] - a[0]) * t,
    a[1] + (b[1] - a[1]) * t,
    a[2] + (b[2] - a[2]) * t,
  ],
  distance: (a: Vec3, b: Vec3): number => v3.length(v3.sub(a, b)),
}

export const clamp = (x: number, lo: number, hi: number): number =>
  Math.min(hi, Math.max(lo, x))
export const clamp01 = (x: number): number => clamp(x, 0, 1)
export const lerp = (a: number, b: number, t: number): number =>
  t <= 0 ? a : t >= 1 ? b : a + (b - a) * t

/** Joint range-of-motion limits in radians, per axis. */
export interface RomLimits {
  pitch: [number, number]
  yaw: [number, number]
  roll: [number, number]
}

export const ROM_WIDE: RomLimits = {
  pitch: [-Math.PI, Math.PI], yaw: [-Math.PI, Math.PI], roll: [-Math.PI, Math.PI],
}

/** Clamp an euler-ish joint offset to its ROM. Returns clamped copy. */
export function clampRom(
  offset: { pitch: number; yaw: number; roll: number },
  rom: RomLimits,
): { pitch: number; yaw: number; roll: number } {
  return {
    pitch: clamp(offset.pitch, rom.pitch[0], rom.pitch[1]),
    yaw: clamp(offset.yaw, rom.yaw[0], rom.yaw[1]),
    roll: clamp(offset.roll, rom.roll[0], rom.roll[1]),
  }
}

export interface TwoBoneResult {
  /** Solved middle-joint (elbow/knee) position. */
  mid: Vec3
  /** Solved end position (clamped to reachable sphere). */
  end: Vec3
  /** Interior bend angle at the middle joint, radians (pi = straight). */
  bendAngle: number
  /** True when the target was beyond reach and end was pulled in. */
  clamped: boolean
}

/**
 * Analytic two-bone IK. `pole` hints which way the middle joint bends.
 * Segment lengths are preserved exactly; unreachable targets clamp.
 */
export function solveTwoBone(
  root: Vec3, lenA: number, lenB: number, target: Vec3, pole: Vec3,
): TwoBoneResult {
  const toTarget = v3.sub(target, root)
  const distRaw = v3.length(toTarget)
  const maxReach = lenA + lenB - 1e-6
  const minReach = Math.abs(lenA - lenB) + 1e-6
  const dist = clamp(distRaw, minReach, maxReach)
  const dir = distRaw < 1e-9 ? ([0, -1, 0] as Vec3) : v3.scale(toTarget, 1 / distRaw)
  const end = v3.add(root, v3.scale(dir, dist))
  // Law of cosines: projection of segment A onto root->end axis.
  const proj = (lenA * lenA - lenB * lenB + dist * dist) / (2 * dist)
  const height = Math.sqrt(Math.max(0, lenA * lenA - proj * proj))
  // Bend direction: pole component perpendicular to dir.
  let bend = v3.sub(pole, v3.scale(dir, v3.dot(pole, dir)))
  if (v3.length(bend) < 1e-6) {
    bend = v3.cross(dir, Math.abs(dir[1]) < 0.9 ? [0, 1, 0] : [1, 0, 0])
  }
  bend = v3.normalize(bend)
  const mid = v3.add(
    v3.add(root, v3.scale(dir, proj)),
    v3.scale(bend, height),
  )
  const cosBend = clamp(
    (lenA * lenA + lenB * lenB - dist * dist) / (2 * lenA * lenB), -1, 1)
  return { mid, end, bendAngle: Math.acos(cosBend), clamped: distRaw > maxReach }
}

/**
 * FABRIK chain solver. `points` are current joint positions (root first);
 * segment lengths are taken from them and preserved. Root stays fixed.
 * Returns new joint positions reaching toward `target`.
 */
export function solveFabrik(
  points: Vec3[], target: Vec3, iterations = 12, tolerance = 1e-4,
): Vec3[] {
  if (points.length < 2) return points.map((p) => [...p] as Vec3)
  const lengths: number[] = []
  for (let i = 0; i < points.length - 1; i++) {
    lengths.push(Math.max(1e-6, v3.distance(points[i], points[i + 1])))
  }
  const total = lengths.reduce((s, l) => s + l, 0)
  const root = points[0]
  const pts = points.map((p) => [...p] as Vec3)
  if (v3.distance(root, target) >= total) {
    // Unreachable: straighten toward target.
    const dir = v3.normalize(v3.sub(target, root))
    let acc = 0
    for (let i = 1; i < pts.length; i++) {
      acc += lengths[i - 1]
      pts[i] = v3.add(root, v3.scale(dir, acc))
    }
    return pts
  }
  for (let iter = 0; iter < iterations; iter++) {
    // Backward: end effector to target.
    pts[pts.length - 1] = [...target] as Vec3
    for (let i = pts.length - 2; i >= 0; i--) {
      const dir = v3.normalize(v3.sub(pts[i], pts[i + 1]))
      pts[i] = v3.add(pts[i + 1], v3.scale(dir, lengths[i]))
    }
    // Forward: root back to anchor.
    pts[0] = [...root] as Vec3
    for (let i = 1; i < pts.length; i++) {
      const dir = v3.normalize(v3.sub(pts[i], pts[i - 1]))
      pts[i] = v3.add(pts[i - 1], v3.scale(dir, lengths[i - 1]))
    }
    if (v3.distance(pts[pts.length - 1], target) < tolerance) break
  }
  return pts
}

/** Critically-damped-ish spring for secondary motion (tails, ears...). */
export class SpringDamper {
  value: number
  velocity = 0
  constructor(
    initial = 0,
    /** Angular frequency rad/s — higher = stiffer/faster. */
    public omega = 10,
    /** Damping ratio: <1 underdamped (overshoot), 1 critical. */
    public zeta = 0.35,
  ) { this.value = initial }

  step(target: number, dt: number): number {
    if (dt <= 0) return this.value
    // Semi-implicit Euler, substepped for stability at low frame rates.
    const steps = Math.max(1, Math.ceil(dt / (1 / 120)))
    const h = dt / steps
    for (let i = 0; i < steps; i++) {
      const accel = this.omega * this.omega * (target - this.value)
        - 2 * this.zeta * this.omega * this.velocity
      this.velocity += accel * h
      this.value += this.velocity * h
    }
    return this.value
  }

  reset(value = 0): void { this.value = value; this.velocity = 0 }
}

export class SpringVec3 {
  private springs: [SpringDamper, SpringDamper, SpringDamper]
  constructor(initial: Vec3 = [0, 0, 0], omega = 10, zeta = 0.35) {
    this.springs = [
      new SpringDamper(initial[0], omega, zeta),
      new SpringDamper(initial[1], omega, zeta),
      new SpringDamper(initial[2], omega, zeta),
    ]
  }
  step(target: Vec3, dt: number): Vec3 {
    return [
      this.springs[0].step(target[0], dt),
      this.springs[1].step(target[1], dt),
      this.springs[2].step(target[2], dt),
    ]
  }
  get value(): Vec3 {
    return [this.springs[0].value, this.springs[1].value, this.springs[2].value]
  }
}

/** Angle between two vectors, radians 0..pi. */
export function angleBetween(a: Vec3, b: Vec3): number {
  const d = clamp(v3.dot(v3.normalize(a), v3.normalize(b)), -1, 1)
  return Math.acos(d)
}

/** Yaw/pitch of a direction in organism-local space (+Z forward, +Y up). */
export function yawPitchOf(dirLocal: Vec3): { yaw: number; pitch: number } {
  const d = v3.normalize(dirLocal)
  return {
    yaw: Math.atan2(d[0], d[2]),
    pitch: Math.asin(clamp(d[1], -1, 1)),
  }
}

/**
 * Bounded FABRIK chain-sway target, anchored to the REST tip.
 * Root cause of Pikachu's giant tail slab (2026-12-15 screenshots):
 * the target was displaced from the CURRENT tip every frame, so a
 * persistent sway sign walked the tip sideways frame after frame
 * until FABRIK straightened the whole chain toward the camera.
 * Anchoring to rest + capping displacement + keeping the target
 * inside 92% of chain length preserves the authored bend forever.
 */
export function boundedChainTarget(
  restRoot: Vec3, restTip: Vec3, chainLength: number,
  swayX: number, lift: number,
): Vec3 {
  const len = Math.max(1e-6, chainLength)
  const target: Vec3 = [
    restTip[0] + clamp(swayX, -0.3, 0.3) * len * 0.16,
    restTip[1] + clamp(lift, -0.15, 0.15) * len * 0.07,
    restTip[2],
  ]
  const fromRoot = v3.sub(target, restRoot)
  const dist = v3.length(fromRoot)
  const maxDist = len * 0.92
  if (dist > maxDist) {
    return v3.add(restRoot, v3.scale(fromRoot, maxDist / dist))
  }
  return target
}

/** Ground-contact lift: body bob/tilt may never push feet below the
 *  ground plane (rotation is about the feet origin, so pitch/roll
 *  swing low body parts under the mesh without compensation). */
export function groundClampY(
  bobY: number, pitch: number, roll: number, amp: number,
): number {
  // 0.18 m per radian: low parts (folded wing tips, chest) sit
  // ~0.5-0.9 m from the feet origin, so 0.1 under-compensated and
  // feed/sleep pitch still buried them (2026-12-21 Pidgeotto).
  const tiltLift = (Math.abs(pitch) + Math.abs(roll)) * 0.18 * amp
  return Math.max(0, bobY * amp + tiltLift)
}
