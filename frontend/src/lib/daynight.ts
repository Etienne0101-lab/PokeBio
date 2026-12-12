// daynight.ts — fluid day/night cycle engine for PokeBio visualizations.
//
// One shared source of truth for sky/light state across CSS surfaces
// (dashboard, clock, page backdrops) and three.js scenes (habitat,
// WorldForge). Ultra-efficient by design:
//   * a single module-level requestAnimationFrame loop, running only
//     while something subscribes and the tab is visible;
//   * per-frame values live in a mutable object (`liveDayNight`) read
//     directly by three.js useFrame callbacks and written to CSS
//     custom properties — no React re-render per frame;
//   * the zustand store (React-facing) updates only when the phase,
//     displayed minute, or light level meaningfully changes;
//   * prefers-reduced-motion snaps instead of lerping.
//
// Backend contract (additive, may be absent): simulation state may
// carry `daynight { phase, light_level, solar_elevation,
// cycle_progress, sim_time_hours }`, agents may carry `sleep_state`
// and `chronotype`. When backend state arrives it becomes the target
// and the display lerps fluidly toward it. Until then a local preview
// cycle runs from wall-clock time, always labelled as a preview —
// the frontend never presents preview state as simulation truth.
import { create } from 'zustand'

export type DayPhase = 'dawn' | 'day' | 'dusk' | 'night'
export type Chronotype = 'diurnal' | 'nocturnal' | 'crepuscular' | 'cathemeral'
export type SleepState = 'asleep' | 'waking' | 'active' | 'drowsy'
export type DayNightSource = 'backend' | 'local-preview'

export interface DayNightState {
  phase: DayPhase
  /** 0 (full night) .. 1 (full daylight) */
  lightLevel: number
  /** -1 (midnight) .. 1 (solar noon) */
  solarElevation: number
  /** 0..1 through the 24h cycle */
  cycleProgress: number
  /** 0..24 */
  simTimeHours: number
}

export interface DayNightPalette {
  skyTop: string
  skyHorizon: string
  fog: string
  ambientColor: string
  ambientIntensity: number
  sunColor: string
  sunIntensity: number
  groundTint: string
}

const clamp01 = (v: number) => Math.max(0, Math.min(1, v))
const smoothstep = (a: number, b: number, v: number) => {
  const t = clamp01((v - a) / (b - a))
  return t * t * (3 - 2 * t)
}

/** Solar elevation for a sim hour: sunrise 06:00, noon peak, sunset 18:00. */
export function solarElevationAt(simTimeHours: number): number {
  return Math.sin(((simTimeHours - 6) / 12) * Math.PI)
}

export function phaseFor(solarElevation: number, rising: boolean): DayPhase {
  if (solarElevation > 0.22) return 'day'
  if (solarElevation < -0.18) return 'night'
  return rising ? 'dawn' : 'dusk'
}

/** Full fluid state for a sim hour. Pure and deterministic. */
export function computeDayNight(simTimeHours: number): DayNightState {
  const h = ((simTimeHours % 24) + 24) % 24
  const elevation = solarElevationAt(h)
  const rising = Math.cos(((h - 6) / 12) * Math.PI) > 0
  return {
    phase: phaseFor(elevation, rising),
    // Moonlight floor keeps night scenes readable, never pitch black.
    lightLevel: 0.04 + 0.96 * smoothstep(-0.18, 0.45, elevation),
    solarElevation: elevation,
    cycleProgress: h / 24,
    simTimeHours: h,
  }
}

// --- Palette: keyframes by solar elevation, RGB-lerped between them ---
type Rgb = [number, number, number]
const hex = (s: string): Rgb => [
  parseInt(s.slice(1, 3), 16), parseInt(s.slice(3, 5), 16), parseInt(s.slice(5, 7), 16),
]
const css = (c: Rgb) => `rgb(${c.map((v) => Math.round(v)).join(',')})`
const lerpRgb = (a: Rgb, b: Rgb, t: number): Rgb => [
  a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t,
]

interface PaletteKey {
  elevation: number
  skyTop: Rgb; skyHorizon: Rgb; fog: Rgb
  ambientColor: Rgb; ambientIntensity: number
  sunColor: Rgb; sunIntensity: number; groundTint: Rgb
}
const PALETTE_KEYS: PaletteKey[] = [
  { elevation: -1, skyTop: hex('#050914'), skyHorizon: hex('#0b1226'), fog: hex('#0a0f1e'),
    ambientColor: hex('#8093c4'), ambientIntensity: 0.22, sunColor: hex('#aebfff'),
    sunIntensity: 0.12, groundTint: hex('#12241a') },
  { elevation: -0.12, skyTop: hex('#1b2340'), skyHorizon: hex('#4a3a5e'), fog: hex('#2a2440'),
    ambientColor: hex('#93a3cc'), ambientIntensity: 0.34, sunColor: hex('#ffb37a'),
    sunIntensity: 0.3, groundTint: hex('#17301f') },
  { elevation: 0.02, skyTop: hex('#35507e'), skyHorizon: hex('#ff9a5c'), fog: hex('#6b5878'),
    ambientColor: hex('#b8c4dd'), ambientIntensity: 0.46, sunColor: hex('#ffb37a'),
    sunIntensity: 0.75, groundTint: hex('#1d3a24') },
  { elevation: 0.3, skyTop: hex('#4a90c4'), skyHorizon: hex('#cfe8f5'), fog: hex('#a8c8dc'),
    ambientColor: hex('#dbe9f5'), ambientIntensity: 0.58, sunColor: hex('#fff2d9'),
    sunIntensity: 1.05, groundTint: hex('#26502f') },
  { elevation: 1, skyTop: hex('#3d8fd1'), skyHorizon: hex('#dff3fb'), fog: hex('#bcd9e8'),
    ambientColor: hex('#ffffff'), ambientIntensity: 0.68, sunColor: hex('#ffffff'),
    sunIntensity: 1.3, groundTint: hex('#2e5d33') },
]

export function paletteFor(solarElevation: number): DayNightPalette {
  const keys = PALETTE_KEYS
  let lo = keys[0]
  let hi = keys[keys.length - 1]
  for (let i = 0; i < keys.length - 1; i++) {
    if (solarElevation >= keys[i].elevation && solarElevation <= keys[i + 1].elevation) {
      lo = keys[i]; hi = keys[i + 1]; break
    }
  }
  if (solarElevation <= keys[0].elevation) { lo = hi = keys[0] }
  if (solarElevation >= keys[keys.length - 1].elevation) { lo = hi = keys[keys.length - 1] }
  const span = hi.elevation - lo.elevation
  const t = span > 0 ? clamp01((solarElevation - lo.elevation) / span) : 0
  const num = (a: number, b: number) => a + (b - a) * t
  return {
    skyTop: css(lerpRgb(lo.skyTop, hi.skyTop, t)),
    skyHorizon: css(lerpRgb(lo.skyHorizon, hi.skyHorizon, t)),
    fog: css(lerpRgb(lo.fog, hi.fog, t)),
    ambientColor: css(lerpRgb(lo.ambientColor, hi.ambientColor, t)),
    ambientIntensity: num(lo.ambientIntensity, hi.ambientIntensity),
    sunColor: css(lerpRgb(lo.sunColor, hi.sunColor, t)),
    sunIntensity: num(lo.sunIntensity, hi.sunIntensity),
    groundTint: css(lerpRgb(lo.groundTint, hi.groundTint, t)),
  }
}

// --- Defensive parsing of backend shapes (fields may be absent) ---
type AnyObj = Record<string, unknown>
const num = (v: unknown): number | null =>
  typeof v === 'number' && Number.isFinite(v) ? v : null

const PHASES: DayPhase[] = ['dawn', 'day', 'dusk', 'night']
const CHRONOTYPES: Chronotype[] = ['diurnal', 'nocturnal', 'crepuscular', 'cathemeral']
const SLEEP_STATES: SleepState[] = ['asleep', 'waking', 'active', 'drowsy']

export function parseChronotype(raw: unknown): Chronotype | null {
  return typeof raw === 'string' && (CHRONOTYPES as string[]).includes(raw)
    ? (raw as Chronotype) : null
}

export function parseSleepState(raw: unknown): SleepState | null {
  return typeof raw === 'string' && (SLEEP_STATES as string[]).includes(raw)
    ? (raw as SleepState) : null
}

/** Extract a DayNightState from any backend payload shape, or null. */
export function normalizeDayNight(raw: unknown): DayNightState | null {
  if (!raw || typeof raw !== 'object') return null
  const root = raw as AnyObj
  const dn = (root.daynight ?? root.day_night ?? root.dayNight ?? root) as AnyObj
  if (!dn || typeof dn !== 'object') return null
  const simHours = num(dn.sim_time_hours) ?? num(dn.simTimeHours) ?? num(dn.hour)
  const progress = num(dn.cycle_progress) ?? num(dn.cycleProgress)
  const elevation = num(dn.solar_elevation) ?? num(dn.solarElevation)
  const light = num(dn.light_level) ?? num(dn.lightLevel)
  const phase = typeof dn.phase === 'string' && (PHASES as string[]).includes(dn.phase)
    ? (dn.phase as DayPhase) : null
  if (simHours === null && progress === null && elevation === null && light === null && !phase) {
    return null
  }
  // Anchor on whichever field the backend gave us; derive the rest with
  // the same fluid model so partial payloads still render smoothly.
  const hours = simHours ?? (progress !== null ? progress * 24 : null)
  const base = hours !== null
    ? computeDayNight(hours)
    : elevation !== null
      ? computeDayNight(12 - (Math.acos(Math.max(-1, Math.min(1, elevation))) / Math.PI) * 12)
      : computeDayNight(phase === 'night' ? 0 : phase === 'dawn' ? 6 : phase === 'dusk' ? 18 : 12)
  return {
    phase: phase ?? base.phase,
    lightLevel: light !== null ? clamp01(light) : base.lightLevel,
    solarElevation: elevation !== null ? Math.max(-1, Math.min(1, elevation)) : base.solarElevation,
    cycleProgress: progress !== null ? clamp01(progress) : base.cycleProgress,
    simTimeHours: hours !== null ? ((hours % 24) + 24) % 24 : base.simTimeHours,
  }
}

/**
 * Local-preview sleep derivation from chronotype + cycle state. Used
 * only when the backend has not supplied a sleep_state, and always
 * labelled as preview by callers. Deterministic in solar elevation.
 */
export function previewSleepState(chronotype: Chronotype, dn: DayNightState): SleepState {
  const e = dn.solarElevation
  const rising = dn.phase === 'dawn' || dn.phase === 'day'
  switch (chronotype) {
    case 'diurnal':
      if (e > 0.12) return 'active'
      if (e < -0.12) return 'asleep'
      return rising ? 'waking' : 'drowsy'
    case 'nocturnal':
      if (e < -0.12) return 'active'
      if (e > 0.12) return 'asleep'
      return rising ? 'drowsy' : 'waking'
    case 'crepuscular':
      if (Math.abs(e) <= 0.22) return 'active'
      if (e > 0.45 || e < -0.45) return 'asleep'
      return (rising && e < 0) || (!rising && e > 0) ? 'waking' : 'drowsy'
    case 'cathemeral':
      if (e < -0.75 || e > 0.85) return 'drowsy'
      return 'active'
  }
}

export const PHASE_LABEL: Record<DayPhase, string> = {
  dawn: 'Dawn', day: 'Day', dusk: 'Dusk', night: 'Night',
}
export const CHRONOTYPE_LABEL: Record<Chronotype, string> = {
  diurnal: 'Diurnal', nocturnal: 'Nocturnal',
  crepuscular: 'Crepuscular', cathemeral: 'Cathemeral',
}
export const SLEEP_LABEL: Record<SleepState, string> = {
  asleep: 'Asleep', waking: 'Waking', active: 'Active', drowsy: 'Drowsy',
}

export function formatSimTime(simTimeHours: number): string {
  const h = Math.floor(simTimeHours) % 24
  const m = Math.floor((simTimeHours - Math.floor(simTimeHours)) * 60)
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`
}

// --- Shared live state + single rAF loop ---
const wallClockHours = () => {
  const now = new Date()
  return now.getHours() + now.getMinutes() / 60 + now.getSeconds() / 3600
}

/** Mutable per-frame state. three.js reads this directly; do not render from it. */
export const liveDayNight: DayNightState = computeDayNight(wallClockHours())
export const livePalette: DayNightPalette = paletteFor(liveDayNight.solarElevation)

interface DayNightStore {
  displayed: DayNightState
  source: DayNightSource
  /** Preview cycle speed: sim-seconds per real second. */
  speed: number
  paused: boolean
  setBackendDayNight: (raw: unknown) => boolean
  useLocalPreview: () => void
  setSpeed: (speed: number) => void
  setPaused: (paused: boolean) => void
}

let target: DayNightState = { ...liveDayNight }
let rafId: number | null = null
let lastTs = 0
let subscribers = 0
const reducedMotion = () =>
  typeof window !== 'undefined' &&
  window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

function publishCssVars() {
  if (typeof document === 'undefined') return
  const style = document.documentElement.style
  style.setProperty('--dn-sky-top', livePalette.skyTop)
  style.setProperty('--dn-sky-horizon', livePalette.skyHorizon)
  style.setProperty('--dn-fog', livePalette.fog)
  style.setProperty('--dn-light', liveDayNight.lightLevel.toFixed(3))
}

function tick(ts: number) {
  rafId = requestAnimationFrame(tick)
  if (typeof document !== 'undefined' && document.hidden) { lastTs = ts; return }
  const dt = Math.min(0.1, Math.max(0, (ts - lastTs) / 1000))
  lastTs = ts
  const store = useDayNight.getState()
  if (store.source === 'local-preview' && !store.paused) {
    target = computeDayNight(target.simTimeHours + (dt * store.speed) / 3600)
  }
  // Fluid lerp toward target; shortest path around the 24h wrap.
  const k = reducedMotion() ? 1 : 1 - Math.exp(-dt * 2.4)
  let dh = target.simTimeHours - liveDayNight.simTimeHours
  if (dh > 12) dh -= 24
  if (dh < -12) dh += 24
  const next = computeDayNight(liveDayNight.simTimeHours + dh * k)
  // Backend light/elevation may differ from the local model; blend those too.
  next.lightLevel = liveDayNight.lightLevel + (target.lightLevel - liveDayNight.lightLevel) * k
  next.solarElevation =
    liveDayNight.solarElevation + (target.solarElevation - liveDayNight.solarElevation) * k
  next.phase = target.phase === next.phase || k > 0.5 ? next.phase : liveDayNight.phase
  Object.assign(liveDayNight, next)
  Object.assign(livePalette, paletteFor(liveDayNight.solarElevation))
  publishCssVars()
  // Throttled React-facing update: phase, minute, or light change only.
  const prev = store.displayed
  if (
    prev.phase !== next.phase ||
    Math.floor(prev.simTimeHours * 60) !== Math.floor(next.simTimeHours * 60) ||
    Math.abs(prev.lightLevel - next.lightLevel) > 0.01
  ) {
    useDayNight.setState({ displayed: { ...next } })
  }
}

function ensureLoop() {
  if (rafId === null && typeof requestAnimationFrame !== 'undefined') {
    lastTs = performance.now()
    rafId = requestAnimationFrame(tick)
  }
}
function maybeStopLoop() {
  if (subscribers <= 0 && rafId !== null) {
    cancelAnimationFrame(rafId)
    rafId = null
  }
}

/** Ref-counted loop subscription for components that need live frames. */
export function useDayNightLoop() {
  subscribers += 1
  ensureLoop()
  return () => { subscribers -= 1; maybeStopLoop() }
}

export const useDayNight = create<DayNightStore>((set) => ({
  displayed: { ...liveDayNight },
  source: 'local-preview',
  speed: 60,
  paused: false,
  setBackendDayNight: (raw) => {
    const parsed = normalizeDayNight(raw)
    if (!parsed) return false
    target = parsed
    set({ source: 'backend' })
    ensureLoop()
    return true
  },
  useLocalPreview: () => {
    target = { ...liveDayNight }
    set({ source: 'local-preview' })
    ensureLoop()
  },
  setSpeed: (speed) => set({ speed }),
  setPaused: (paused) => set({ paused }),
}))

// Keep the loop alive while any React component subscribes to the store.
useDayNight.subscribe(() => ensureLoop())
publishCssVars()
