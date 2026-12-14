// Motion telemetry + quality scoring, client side (RSI Lane 1).
//
// Samples real-time motion signals per species/state at a throttled
// rate, aggregates in memory (means only), and batch-reports to
// POST /api/v1/telemetry/motion every ~30s while the tab is visible.
// Aggregate-only: no organism ids, no user data. Metrics are honest
// proxies estimated from drive signals (velocity/state coherence,
// physics-body ground offset, wing-cycle expectation, overlay layout
// extent, transition discontinuity, frame time) — telemetry-derived
// estimates, not visual proof. Backend scores them and turns
// threshold breaches into governed correction candidates that are
// never auto-applied (see docs/MOTION_TELEMETRY.md).
import { effectiveAltitude, wingCycleFor } from '../animation/procedural'
import {
  faceCorrection, faceLayout, faceOverlaySuppressed, speciesFaceStyle,
} from '../upaas/facialOverlay'

export type MotionMetric =
  | 'foot_slide' | 'ground_error' | 'ground_bias' | 'rom_violations'
  | 'wing_error' | 'overlay_error' | 'snap' | 'frame_ms'

export interface MotionSampleInput {
  species: string
  state: string
  family: string
  velocity: number
  flightHeight: number
  /** Signed physics-body offset above terrain (m); + = floating. */
  groundBias?: number
  /** |velocity change| since previous sample (snap proxy input). */
  velocityDelta?: number
  stateChanged?: boolean
  frameMs?: number
  romViolations?: number
}

export interface MotionEntry {
  species: string
  state: string
  samples: number
  means: Partial<Record<MotionMetric, number>>
}

const EXPECTED_SPEED: Record<string, number> = {
  walk: 1.8, run: 4.5, escape: 5.0, swim: 1.8, fly: 3.0, climb: 1.0,
}
const GROUND_MOVING = new Set(['walk', 'run', 'escape', 'climb'])
const AIRBORNE = new Set(['fly', 'escape', 'jump', 'land'])

/** Estimate one sample's metrics from drive signals. Pure. */
export function estimateMotionSample(
  input: MotionSampleInput,
): Partial<Record<MotionMetric, number>> {
  const { species, state, family, velocity } = input
  const out: Partial<Record<MotionMetric, number>> = {}

  // Foot-slide: ground locomotion speed vs gait expectation. A body
  // translating much faster/slower than its gait reads as skating.
  if (GROUND_MOVING.has(state)) {
    const expected = EXPECTED_SPEED[state] ?? 1.8
    out.foot_slide = Math.abs(velocity - expected) * 0.12
      + velocity * 0.015
  } else if (velocity > 0.4 && !AIRBORNE.has(state)
    && state !== 'swim') {
    // Translating while supposedly stationary = slide.
    out.foot_slide = velocity * 0.2
  }

  // Ground error/bias: caller-supplied physics offset when available;
  // otherwise latent float risk = requested altitude the gate had to
  // suppress in a grounded state, scaled down because the gate works.
  if (input.groundBias !== undefined) {
    out.ground_bias = input.groundBias
    out.ground_error = Math.abs(input.groundBias)
  } else {
    const eff = effectiveAltitude(
      family as never, state as never, input.flightHeight)
    const suppressed = Math.max(0, input.flightHeight - eff)
    out.ground_bias = AIRBORNE.has(state) ? 0 : suppressed * 0.05
    out.ground_error = Math.abs(out.ground_bias)
  }

  // Wing error: state/velocity/altitude coherence vs wing-cycle
  // expectation (stall, flap-while-perched intent, glide too low).
  if (family === 'avian' || family === 'floating') {
    const cycle = wingCycleFor(state as never, velocity)
    let err = 0
    if (state === 'fly' && velocity < 0.3) err += 0.35 // stall
    if (state === 'fly' && cycle.mode === 'glide'
      && input.flightHeight < 0.4) err += 0.2 // gliding into ground
    if ((state === 'idle' || state === 'sleep' || state === 'feed')
      && velocity > 1.0) err += 0.25 // moving with folded wings
    out.wing_error = err
  }

  // Overlay registration estimate: drawn eye extent vs head-core
  // allowance (0.30 plane widths) + correction magnitude (species
  // needing large corrections are likelier misregistered).
  if (!faceOverlaySuppressed(species)) {
    const layout = faceLayout(speciesFaceStyle(species))
    const corr = faceCorrection(species)
    out.overlay_error = Math.max(0, layout.eyeOuter - 0.30) * 2
      + Math.abs(corr?.eyeLineShift ?? 0) * 0.5
      + Math.abs(1 - (corr?.planeScale ?? 1)) * 0.3
  }

  // Transition snap: velocity discontinuity, weighted when the
  // semantic state just changed (blend should absorb it).
  const dv = input.velocityDelta ?? 0
  out.snap = Math.min(2, dv * (input.stateChanged ? 0.25 : 0.08))

  if (input.frameMs !== undefined) out.frame_ms = input.frameMs
  if (input.romViolations !== undefined) {
    out.rom_violations = input.romViolations
  }
  return out
}

/** In-memory mean aggregator keyed by species|state. Pure/testable. */
export class MotionAggregator {
  private buckets = new Map<string, {
    species: string; state: string; samples: number
    sums: Partial<Record<MotionMetric, number>>
    counts: Partial<Record<MotionMetric, number>>
  }>()

  add(species: string, state: string,
    metrics: Partial<Record<MotionMetric, number>>): void {
    const key = `${species}|${state}`
    let b = this.buckets.get(key)
    if (!b) {
      if (this.buckets.size >= 512) return // hard memory bound
      b = { species, state, samples: 0, sums: {}, counts: {} }
      this.buckets.set(key, b)
    }
    b.samples += 1
    for (const [m, v] of Object.entries(metrics)) {
      if (v === undefined || !Number.isFinite(v)) continue
      const metric = m as MotionMetric
      b.sums[metric] = (b.sums[metric] ?? 0) + v
      b.counts[metric] = (b.counts[metric] ?? 0) + 1
    }
  }

  get size(): number { return this.buckets.size }

  /** Drain up to `cap` entries (largest first), clearing them. */
  drain(cap = 64): MotionEntry[] {
    const all = [...this.buckets.values()]
      .sort((a, b) => b.samples - a.samples)
    const take = all.slice(0, cap)
    for (const b of take) this.buckets.delete(`${b.species}|${b.state}`)
    return take.map((b) => {
      const means: Partial<Record<MotionMetric, number>> = {}
      for (const [m, sum] of Object.entries(b.sums)) {
        const metric = m as MotionMetric
        const n = b.counts[metric] ?? 0
        if (n > 0) means[metric] = Math.round((sum / n) * 10000) / 10000
      }
      return { species: b.species, state: b.state,
        samples: b.samples, means }
    }).filter((e) => Object.keys(e.means).length > 0)
  }
}

// --- Reporter singleton -------------------------------------------------
const aggregator = new MotionAggregator()
let reporterStarted = false
const lastByKey = new Map<string, { velocity: number; state: string }>()

/** Record one throttled sample (callers sample at <=4Hz per organism
 *  subset; aggregation itself is O(1) arithmetic). */
export function recordMotionSample(
  input: MotionSampleInput, source: 'viewer' | 'habitat',
): void {
  const key = `${source}:${input.species}`
  const prev = lastByKey.get(key)
  const metrics = estimateMotionSample({
    ...input,
    velocityDelta: input.velocityDelta
      ?? (prev ? Math.abs(input.velocity - prev.velocity) : 0),
    stateChanged: input.stateChanged
      ?? (prev ? prev.state !== input.state : false),
  })
  if (lastByKey.size > 256) lastByKey.clear()
  lastByKey.set(key, { velocity: input.velocity, state: input.state })
  aggregator.add(input.species.toLowerCase(), input.state, metrics)
  ensureReporter(source)
}

function ensureReporter(source: 'viewer' | 'habitat'): void {
  if (reporterStarted || typeof window === 'undefined') return
  reporterStarted = true
  window.setInterval(() => {
    if (document.visibilityState !== 'visible') return
    const entries = aggregator.drain(64)
    if (!entries.length) return
    // Fire-and-forget; telemetry must never disturb the organisms.
    fetch('/api/v1/telemetry/motion', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ source, entries }),
      keepalive: true,
    }).catch(() => { /* offline/rate-limited: drop batch */ })
  }, 30_000)
}
