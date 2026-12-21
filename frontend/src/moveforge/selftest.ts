// MoveForge frontend selftest (pure, node): esbuild bundle + node.
import { EFFECT_KINDS, particlesAt, type MoveEffect } from './effects'

let failures = 0
const check = (name: string, ok: boolean) => {
  if (!ok) { failures++; console.error('FAIL', name) }
}
for (const kind of EFFECT_KINDS) {
  const fx: MoveEffect = { kind, color: '#fff', type: 'normal',
    intensity: 0.7, duration_s: 1.2, particle_count: 60 }
  for (const t of [0, 0.25, 0.5, 0.9]) {
    const ps = particlesAt(fx, t, 3)
    check(`${kind}@${t} count`, ps.length === 60)
    check(`${kind}@${t} finite`, ps.every(p =>
      Number.isFinite(p.x) && Number.isFinite(p.y) && p.alpha >= 0))
  }
  const a = particlesAt(fx, 0.5, 3), b = particlesAt(fx, 0.5, 3)
  check(`${kind} deterministic`,
    JSON.stringify(a) === JSON.stringify(b))
}
const beam: MoveEffect = { kind: 'beam', color: '#f8d030', type: 'electric',
  intensity: 0.8, duration_s: 1.4, particle_count: 40 }
const early = Math.max(...particlesAt(beam, 0.05).map(p => p.x))
const late = Math.max(...particlesAt(beam, 0.8).map(p => p.x))
check('beam travels outward', late > early + 0.2)
if (failures) throw new Error(`moveforge selftest: ${failures} failure(s)`)
console.log('moveforge selftest: all pass')
