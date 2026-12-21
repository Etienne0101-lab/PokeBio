// MoveForge effect specification + pure particle math (node-testable).
// The backend interpreter emits {kind,color,intensity,duration_s,
// particle_count}; this module turns that into deterministic particle
// trajectories per effect class: beam/stream/projectile travel from the
// organism toward frame-right, aura/healing orbit, wave expands,
// ground_shock ripples along the floor, status_cloud drifts,
// melee_lunge bursts at contact point.
export interface MoveEffect {
  kind: string
  color: string
  type: string
  intensity: number
  duration_s: number
  particle_count: number
}

export interface Particle { x: number; y: number; r: number; alpha: number }

function rand(seed: number, i: number): number {
  const x = Math.sin(seed * 127.1 + i * 311.7) * 43758.5453
  return x - Math.floor(x)
}

/** Particles at normalized time t (0..1), coordinates in 0..1 frame
 *  space with the organism anchored near (0.38, 0.55). */
export function particlesAt(effect: MoveEffect, t: number,
                            seed = 1): Particle[] {
  const n = Math.max(4, Math.min(160, effect.particle_count))
  const out: Particle[] = []
  const ox = 0.38, oy = 0.55
  for (let i = 0; i < n; i++) {
    const a = rand(seed, i) * Math.PI * 2
    const b = rand(seed + 7, i)
    const c = rand(seed + 13, i)
    let x = ox, y = oy
    switch (effect.kind) {
      case 'beam': {
        const p = Math.min(1, t * 1.6 + b * 0.15)
        x = ox + p * 0.55
        y = oy - 0.08 + (b - 0.5) * 0.05 * (1 + effect.intensity)
        break
      }
      case 'stream': {
        const p = (t * 1.4 + b) % 1
        x = ox + p * 0.52
        y = oy - 0.06 + Math.sin(p * 9 + a) * 0.03 + (c - 0.5) * 0.1 * p
        break
      }
      case 'projectile': {
        const p = Math.min(1, t * 1.25)
        x = ox + p * 0.5
        y = oy - 0.1 - Math.sin(p * Math.PI) * 0.12 + (b - 0.5) * 0.04
        break
      }
      case 'aura': case 'healing_glow': {
        const ang = a + t * (effect.kind === 'aura' ? 2.4 : -1.6)
        const rad = 0.13 + b * 0.07
        x = ox + Math.cos(ang) * rad
        y = oy - 0.05 + Math.sin(ang) * rad * 1.25
          - (effect.kind === 'healing_glow' ? t * 0.08 : 0)
        break
      }
      case 'wave': {
        const rad = 0.05 + t * 0.42
        x = ox + Math.cos(a) * rad
        y = oy - 0.08 + Math.sin(a) * rad * 0.7
        break
      }
      case 'ground_shock': {
        const rad = 0.04 + t * 0.45
        x = ox + Math.cos(a) * rad
        y = 0.82 + Math.sin(a) * rad * 0.16 - b * 0.03 * (1 - t)
        break
      }
      case 'status_cloud': {
        x = ox + (b - 0.3) * 0.45 + t * 0.08
        y = oy - 0.15 + (c - 0.5) * 0.3 - t * 0.05
        break
      }
      default: { // melee_lunge burst at contact point
        const p = Math.max(0, t - 0.35) / 0.65
        x = ox + 0.18 + Math.cos(a) * p * 0.16
        y = oy - 0.05 + Math.sin(a) * p * 0.16
      }
    }
    out.push({
      x, y,
      r: (1.5 + c * 3.5) * (0.6 + effect.intensity),
      alpha: Math.max(0, Math.sin(Math.min(1, t) * Math.PI)) *
        (0.45 + b * 0.55),
    })
  }
  return out
}

export const EFFECT_KINDS = ['beam', 'stream', 'projectile', 'aura',
  'healing_glow', 'wave', 'ground_shock', 'status_cloud', 'melee_lunge']
