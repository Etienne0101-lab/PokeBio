// SensoryInterface — species-dependent perception. Vision cone+range
// (with obstacle occlusion via physics raycast when available),
// hearing radius, smell gradient toward food, and labelled special
// senses from the manifest (e.g. electroreception stub for electric
// types: short-range radius detection, data-driven). Produces a
// stimulus list the behaviour layer reasons over. Queries go through
// the spatial hash; callers should sense at ~5 Hz, not per frame.
import type { ModelManifest, SimOrganism, Stimulus, Vec3 } from '../bridge/contracts'
import { SpatialHash } from '../navigation/spatialHash'
import type { PhysicsWorld } from '../physics/PhysicsWorld'

export interface SensedEntity {
  id: string
  kind: Stimulus['kind']
  species?: string
  position: Vec3
  /** Sound emission strength 0..1 (movement, calls, splashing). */
  noise?: number
  /** Scent strength 0..1 (food, water, burrows). */
  scent?: number
}

const VISION_HALF_ANGLE = (100 * Math.PI) / 180 / 2 // 100° cone

export class SensoryInterface {
  constructor(private manifest: ModelManifest) {}

  sense(
    self: SimOrganism, heading: number,
    entities: SensedEntity[], hash: SpatialHash<SensedEntity>,
    physics?: PhysicsWorld,
  ): Stimulus[] {
    const profile = this.manifest.sensory
    const maxRange = Math.max(profile.visionM, profile.hearingM, profile.smellM)
    const out: Stimulus[] = []
    const fx = Math.sin(heading); const fz = Math.cos(heading)
    const nearby = hash.query(self.position, maxRange)
    void entities
    for (const entry of nearby) {
      const e = entry.value
      if (e.id === self.id) continue
      const dx = e.position[0] - self.position[0]
      const dz = e.position[2] - self.position[2]
      const dist = Math.hypot(dx, dz)
      if (dist < 1e-4) continue

      // Vision: cone + range + optional occlusion.
      if (dist <= profile.visionM) {
        const dot = (dx * fx + dz * fz) / dist
        const inCone = dot >= Math.cos(VISION_HALF_ANGLE) || dist < 3 // peripheral close sense
        if (inCone) {
          let occluded = false
          if (physics && dist > 4) {
            const hit = physics.raycast(self.position, dx, dz, dist - 0.5)
            occluded = !!hit && hit.id.startsWith('obstacle:')
          }
          if (!occluded) {
            out.push({
              kind: e.kind, id: e.id, species: e.species,
              position: e.position, distanceM: dist, sense: 'vision',
              strength: 1 - dist / profile.visionM,
            })
            continue
          }
        }
      }
      // Hearing: omnidirectional, scaled by emitter noise.
      const noise = e.noise ?? (e.kind === 'organism' ? 0.4 : 0.1)
      if (dist <= profile.hearingM * (0.4 + noise)) {
        out.push({
          kind: 'sound', id: e.id, species: e.species,
          position: e.position, distanceM: dist, sense: 'hearing',
          strength: noise * (1 - dist / Math.max(1, profile.hearingM)),
        })
        continue
      }
      // Smell: gradient sources (food/water/shelter), wind-agnostic.
      const scent = e.scent ?? (e.kind === 'food' ? 0.9 : e.kind === 'water' ? 0.5 : 0)
      if (scent > 0 && dist <= profile.smellM * scent) {
        out.push({
          kind: 'scent', id: e.id, species: e.species,
          position: e.position, distanceM: dist, sense: 'smell',
          strength: scent * (1 - dist / Math.max(1, profile.smellM)),
        })
        continue
      }
      // Special senses (labelled stubs, manifest-driven): short-range
      // radius detection regardless of cone/occlusion.
      if (profile.special.length > 0 && dist <= 12) {
        out.push({
          kind: e.kind, id: e.id, species: e.species,
          position: e.position, distanceM: dist, sense: 'special',
          strength: 0.7 * (1 - dist / 12),
        })
      }
    }
    out.sort((a, b) => b.strength - a.strength)
    return out
  }

  /** Smell gradient direction toward strongest scent (unit XZ), for
   *  steering when food is smelled but not seen. */
  static scentGradient(self: Vec3, stimuli: Stimulus[]): [number, number] | null {
    let gx = 0; let gz = 0; let total = 0
    for (const s of stimuli) {
      if (s.sense !== 'smell') continue
      const dx = s.position[0] - self[0]; const dz = s.position[2] - self[2]
      const d = Math.hypot(dx, dz) || 1
      gx += (dx / d) * s.strength; gz += (dz / d) * s.strength; total += s.strength
    }
    if (total <= 0) return null
    const m = Math.hypot(gx, gz) || 1
    return [gx / m, gz / m]
  }
}
