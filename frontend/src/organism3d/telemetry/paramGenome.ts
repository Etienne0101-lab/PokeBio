// Animation parameter genome — RSI Lane 3 (Stephen, 2026-12-14).
// Mirror of backend/app/telemetry/param_evolution.py GENES: bounded
// per-family animation parameters, defaults = shipped constants.
// Evolved sets reach the runtime ONLY as Stephen-approved overlay
// entries fetched from /api/v1/telemetry/evolution/overlay;
// everything else runs defaults. Shadow evolution never applies
// itself.
import type { LocomotionFamily } from '../assets/model-registry'

export interface ParamGenome {
  gait_frequency_scale: number
  gait_amplitude_scale: number
  spring_omega_scale: number
  spring_zeta: number
  ear_spring_scale: number
  tail_spring_scale: number
  wing_spring_scale: number
  antenna_spring_scale: number
  secondary_gain: number
  expression_intensity: number
  wing_fold_gain: number
  blend_time_scale: number
}

/** gene -> [default, min, max]; keep in sync with backend GENES. */
export const GENOME_BOUNDS: Record<keyof ParamGenome,
  [number, number, number]> = {
  gait_frequency_scale: [1.0, 0.70, 1.40],
  gait_amplitude_scale: [1.0, 0.60, 1.40],
  spring_omega_scale: [1.0, 0.60, 1.60],
  spring_zeta: [0.35, 0.15, 0.80],
  ear_spring_scale: [1.0, 0.50, 1.60],
  tail_spring_scale: [1.0, 0.50, 1.60],
  wing_spring_scale: [1.0, 0.50, 1.60],
  antenna_spring_scale: [1.0, 0.50, 1.60],
  secondary_gain: [1.0, 0.50, 1.50],
  expression_intensity: [1.0, 0.60, 1.40],
  wing_fold_gain: [1.0, 0.70, 1.30],
  blend_time_scale: [1.0, 0.60, 1.80],
}

export const DEFAULT_GENOME: ParamGenome = Object.fromEntries(
  Object.entries(GENOME_BOUNDS).map(([g, [d]]) => [g, d]),
) as unknown as ParamGenome

export function clampGenome(
  genome: Partial<Record<keyof ParamGenome, unknown>> | null | undefined,
): ParamGenome {
  const out = { ...DEFAULT_GENOME }
  if (!genome) return out
  for (const gene of Object.keys(GENOME_BOUNDS) as
    (keyof ParamGenome)[]) {
    const [dflt, lo, hi] = GENOME_BOUNDS[gene]
    const v = genome[gene]
    out[gene] = typeof v === 'number' && Number.isFinite(v)
      ? Math.max(lo, Math.min(hi, v))
      : dflt
  }
  return out
}

/** Backend family spelling differs for multi-limbed. */
export function backendFamily(family: LocomotionFamily): string {
  return family === 'multi-limbed' ? 'multilimbed' : family
}

let overlayCache: Record<string, { genome: Partial<ParamGenome> }> = {}
let overlayPromise: Promise<void> | null = null

/** Fetch the Stephen-approved overlay once (best-effort; defaults
 * on any failure — animation never blocks on telemetry). */
export function ensureOverlayLoaded(): Promise<void> {
  if (!overlayPromise) {
    overlayPromise = fetch('/api/v1/telemetry/evolution/overlay')
      .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
      .then((d) => { overlayCache = d.overlay ?? {} })
      .catch(() => { overlayCache = {} })
  }
  return overlayPromise
}

export function genomeForFamily(family: LocomotionFamily): ParamGenome {
  const entry = overlayCache[backendFamily(family)]
  return clampGenome(entry?.genome)
}

// Validated auto-applied species corrections (Stephen 2026-12-20):
// bounded overlay entries (e.g. grounding_offset metres) applied only
// after rigorous validation gates; reversible via backend API.
let correctionCache: Record<string, Record<string, { delta: number }>> = {}
let correctionPromise: Promise<void> | null = null

export function ensureCorrectionsLoaded(): Promise<void> {
  if (!correctionPromise) {
    correctionPromise = fetch('/api/v1/telemetry/rsi/corrections')
      .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
      .then((d) => { correctionCache = d.overlay ?? {} })
      .catch(() => { correctionCache = {} })
  }
  return correctionPromise
}

export function correctionFor(species: string, kind: string): number {
  const v = correctionCache[species.toLowerCase()]?.[kind]?.delta
  return typeof v === 'number' && Number.isFinite(v)
    ? Math.max(-0.2, Math.min(0.2, v)) : 0
}
