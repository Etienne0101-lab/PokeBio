// PhysicsWorld — capsule character physics behind a swap-in interface.
//
// Decision (M3, measured 2026-12-12 via npm registry):
//   @dimforge/rapier3d-compat 0.21.0 — 15.0 MB unpacked (WASM inlined
//     as base64; multi-MB bundle + init cost on phones).
//   @dimforge/rapier3d 0.21.0 — 5.0 MB unpacked, separate .wasm fetch.
// Both are disproportionate for capsule-vs-prop character movement in
// a habitat viewer that must stay phone-light. This analytic solver
// (capsule vs circle/AABB colliders, ground clamp, agent separation,
// raycast + sensor queries) is ~zero bundle cost and O(agents ×
// nearby) via the spatial hash. The interface mirrors what a Rapier
// character-controller wrapper would expose, so Rapier can slot in
// later (lazy-loaded) if rigid-body dynamics become a requirement.
import type { Vec3 } from '../bridge/contracts'
import { SpatialHash } from '../navigation/spatialHash'
import type { CircleObstacle } from '../navigation/steering'

export interface CapsuleCollider { radiusM: number; heightM: number }
export interface AabbObstacle { minX: number; minZ: number; maxX: number; maxZ: number; heightM: number }

export interface PhysicsBody {
  id: string
  position: Vec3
  velocity: Vec3
  collider: CapsuleCollider
  /** Flying/swimming bodies skip ground clamp + prop collision below
   *  their altitude band. */
  airborne: boolean
}

export interface RayHit { id: string; distanceM: number; point: Vec3 }

export class PhysicsWorld {
  private bodies = new Map<string, PhysicsBody>()
  private hash = new SpatialHash<PhysicsBody>(8)
  private circles: CircleObstacle[] = []
  private aabbs: AabbObstacle[] = []
  /** Terrain height sampler (world x,z → ground y). Flat by default. */
  groundHeight: (x: number, z: number) => number = () => 0
  waterLevelM = -Infinity
  boundsM = 120 // half-extent of the playable square

  setObstacles(circles: CircleObstacle[], aabbs: AabbObstacle[] = []): void {
    this.circles = circles
    this.aabbs = aabbs
  }

  get obstacles(): CircleObstacle[] { return this.circles }

  addOrganism(id: string, position: Vec3, collider: CapsuleCollider, airborne = false): PhysicsBody {
    const body: PhysicsBody = {
      id, position: [...position] as Vec3, velocity: [0, 0, 0], collider, airborne,
    }
    this.bodies.set(id, body)
    return body
  }

  removeOrganism(id: string): void { this.bodies.delete(id) }
  getBody(id: string): PhysicsBody | undefined { return this.bodies.get(id) }
  get size(): number { return this.bodies.size }

  /** Integrate velocities, resolve collisions, clamp to ground/bounds.
   *  Desired velocity is set by the movement layer before step(). */
  step(dt: number): void {
    const stepDt = Math.min(dt, 0.05) // tab-switch guard
    this.hash.clear()
    for (const b of this.bodies.values()) this.hash.insert(b.id, b.position, b)

    for (const b of this.bodies.values()) {
      b.position[0] += b.velocity[0] * stepDt
      b.position[1] += b.velocity[1] * stepDt
      b.position[2] += b.velocity[2] * stepDt

      // Bounds.
      b.position[0] = Math.max(-this.boundsM, Math.min(this.boundsM, b.position[0]))
      b.position[2] = Math.max(-this.boundsM, Math.min(this.boundsM, b.position[2]))

      if (!b.airborne) {
        // Circle prop collision (push-out along XZ).
        for (const o of this.circles) {
          const dx = b.position[0] - o.x; const dz = b.position[2] - o.z
          const minD = o.radius + b.collider.radiusM
          const d2 = dx * dx + dz * dz
          if (d2 < minD * minD && d2 > 1e-6) {
            const d = Math.sqrt(d2)
            b.position[0] = o.x + (dx / d) * minD
            b.position[2] = o.z + (dz / d) * minD
          }
        }
        // AABB prop collision (closest-point push-out).
        for (const a of this.aabbs) {
          if (b.position[1] > a.heightM) continue
          const cx = Math.max(a.minX, Math.min(a.maxX, b.position[0]))
          const cz = Math.max(a.minZ, Math.min(a.maxZ, b.position[2]))
          const dx = b.position[0] - cx; const dz = b.position[2] - cz
          const d2 = dx * dx + dz * dz
          const r = b.collider.radiusM
          if (d2 < r * r) {
            if (d2 > 1e-6) {
              const d = Math.sqrt(d2)
              b.position[0] = cx + (dx / d) * r
              b.position[2] = cz + (dz / d) * r
            } else {
              b.position[0] = a.maxX + r // centre inside box: eject +x
            }
          }
        }
        // Agent separation (positional, symmetric-ish).
        for (const e of this.hash.query(b.position, b.collider.radiusM * 3)) {
          if (e.id === b.id) continue
          const other = e.value
          if (other.airborne) continue
          const dx = b.position[0] - other.position[0]
          const dz = b.position[2] - other.position[2]
          const minD = b.collider.radiusM + other.collider.radiusM
          const d2 = dx * dx + dz * dz
          if (d2 < minD * minD && d2 > 1e-6) {
            const d = Math.sqrt(d2)
            const push = ((minD - d) / d) * 0.5
            b.position[0] += dx * push
            b.position[2] += dz * push
          }
        }
        // Ground clamp (terrain following).
        const ground = this.groundHeight(b.position[0], b.position[2])
        if (b.position[1] < ground) b.position[1] = ground
      }
    }
  }

  /** XZ raycast against circle obstacles + bodies. For vision LOS and
   *  obstacle sensing. Returns nearest hit within maxDistM. */
  raycast(origin: Vec3, dirX: number, dirZ: number, maxDistM: number): RayHit | null {
    const m = Math.hypot(dirX, dirZ)
    if (m < 1e-6) return null
    const dx = dirX / m; const dz = dirZ / m
    let best: RayHit | null = null
    const test = (id: string, cx: number, cz: number, r: number) => {
      const ox = cx - origin[0]; const oz = cz - origin[2]
      const t = ox * dx + oz * dz
      if (t < 0 || t > maxDistM) return
      const perp2 = ox * ox + oz * oz - t * t
      if (perp2 > r * r) return
      const dist = t - Math.sqrt(Math.max(0, r * r - perp2))
      if (!best || dist < best.distanceM) {
        best = { id, distanceM: dist, point: [origin[0] + dx * dist, origin[1], origin[2] + dz * dist] }
      }
    }
    for (const o of this.circles) test(`obstacle:${o.x},${o.z}`, o.x, o.z, o.radius)
    for (const b of this.bodies.values()) {
      if (Math.abs(b.position[0] - origin[0]) < 0.01 && Math.abs(b.position[2] - origin[2]) < 0.01) continue
      test(b.id, b.position[0], b.position[2], b.collider.radiusM)
    }
    return best
  }

  /** Bodies within radius (sensor query), via spatial hash rebuild. */
  queryRadius(pos: Vec3, radiusM: number): PhysicsBody[] {
    this.hash.clear()
    for (const b of this.bodies.values()) this.hash.insert(b.id, b.position, b)
    return this.hash.query(pos, radiusM).map((e) => e.value)
  }
}
