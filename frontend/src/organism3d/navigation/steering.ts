// Steering behaviours (Reynolds) on the XZ plane — seek / arrive /
// wander / separation / obstacle avoidance. Pure functions returning
// desired velocity; the MovementController applies family limits.
// Ultra-efficient: no allocation beyond the returned tuple, neighbour
// lists come from the spatial hash.
import type { Vec3 } from '../bridge/contracts'

export type Vel2 = [number, number] // vx, vz (m/s)

export interface CircleObstacle { x: number; z: number; radius: number }

const len = (x: number, z: number) => Math.hypot(x, z)

export function seek(pos: Vec3, target: Vec3, maxSpeed: number): Vel2 {
  const dx = target[0] - pos[0]; const dz = target[2] - pos[2]
  const d = len(dx, dz)
  if (d < 1e-4) return [0, 0]
  return [(dx / d) * maxSpeed, (dz / d) * maxSpeed]
}

/** Seek with deceleration inside slowRadius; zero inside stopRadius. */
export function arrive(
  pos: Vec3, target: Vec3, maxSpeed: number,
  slowRadius = 6, stopRadius = 1.2,
): Vel2 {
  const dx = target[0] - pos[0]; const dz = target[2] - pos[2]
  const d = len(dx, dz)
  if (d <= stopRadius) return [0, 0]
  const speed = maxSpeed * Math.min(1, d / Math.max(slowRadius, 0.001))
  return [(dx / d) * speed, (dz / d) * speed]
}

export function flee(pos: Vec3, threat: Vec3, maxSpeed: number): Vel2 {
  const dx = pos[0] - threat[0]; const dz = pos[2] - threat[2]
  const d = len(dx, dz) || 1
  return [(dx / d) * maxSpeed, (dz / d) * maxSpeed]
}

/** Deterministic wander: heading jitter from a per-agent phase so
 *  replays with the same seed/time match. */
export function wander(
  heading: number, timeS: number, phase: number, maxSpeed: number,
): { vel: Vel2; heading: number } {
  const jitter = Math.sin(timeS * 0.7 + phase) * 0.6 + Math.sin(timeS * 1.7 + phase * 2.3) * 0.3
  const h = heading + jitter * 0.35
  return { vel: [Math.sin(h) * maxSpeed * 0.55, Math.cos(h) * maxSpeed * 0.55], heading: h }
}

export function separation(
  pos: Vec3, neighbours: { x: number; z: number }[],
  selfRadius: number, maxSpeed: number,
): Vel2 {
  let fx = 0; let fz = 0
  for (const n of neighbours) {
    const dx = pos[0] - n.x; const dz = pos[2] - n.z
    const d = len(dx, dz)
    const minD = selfRadius * 2.4
    if (d > 1e-4 && d < minD) {
      const w = (minD - d) / minD
      fx += (dx / d) * w; fz += (dz / d) * w
    }
  }
  const m = len(fx, fz)
  if (m < 1e-4) return [0, 0]
  const s = Math.min(1, m) * maxSpeed
  return [(fx / m) * s, (fz / m) * s]
}

/** Push away from circle obstacles ahead of the agent; tangential bias
 *  picks the shorter way around (sign of cross product). */
export function obstacleAvoidance(
  pos: Vec3, vel: Vel2, obstacles: CircleObstacle[],
  selfRadius: number, maxSpeed: number,
): Vel2 {
  let fx = 0; let fz = 0
  const speed = len(vel[0], vel[1])
  const lookAhead = 2 + speed * 0.8
  for (const o of obstacles) {
    const dx = o.x - pos[0]; const dz = o.z - pos[2]
    const d = len(dx, dz)
    const clearance = o.radius + selfRadius
    if (d > clearance + lookAhead || d < 1e-4) continue
    // Only react to obstacles roughly ahead (or already overlapping).
    const ahead = speed < 0.1 ? 1 : (dx * vel[0] + dz * vel[1]) / (d * speed)
    if (ahead < 0.15 && d > clearance) continue
    const urgency = Math.max(0, 1 - (d - clearance) / lookAhead)
    const nx = dx / d; const nz = dz / d
    // Radial push + tangential slide around the obstacle.
    const side = vel[0] * nz - vel[1] * nx >= 0 ? 1 : -1
    fx += (-nx + -nz * side * 0.9) * urgency
    fz += (-nz + nx * side * 0.9) * urgency
  }
  const m = len(fx, fz)
  if (m < 1e-4) return [0, 0]
  const s = Math.min(1.4, m) * maxSpeed
  return [(fx / m) * s, (fz / m) * s]
}

export function blend(parts: { vel: Vel2; weight: number }[], maxSpeed: number): Vel2 {
  let x = 0; let z = 0
  for (const p of parts) { x += p.vel[0] * p.weight; z += p.vel[1] * p.weight }
  const m = len(x, z)
  if (m > maxSpeed) { x = (x / m) * maxSpeed; z = (z / m) * maxSpeed }
  return [x, z]
}
