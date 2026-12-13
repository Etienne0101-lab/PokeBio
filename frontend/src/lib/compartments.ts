// Live environment compartments — frontend client + normalization.
//
// Environments flipped ON in the persistent automation (2026-12-12):
// 20 compartments / 14 biomes over the 100x100 sim grid, organisms
// roaming toward niche comfort on the 15-minute cron. This module
// normalizes GET /api/v1/environments (+ per-agent compartment /
// comfort fields from GET /api/v1/persistent-world, being exposed
// concurrently — everything here is defensive) and diffs successive
// snapshots into honest, labelled change events so Stephen can watch
// the change land. Events are derived from snapshot diffs, never
// invented: occupancy deltas per biome, migration-stat deltas and
// tick advances between polls.
import { api } from './api'
import { prettyBiome } from './environmentAssets'

export interface CompartmentCell {
  id: string
  biome: string
  biomeName: string
  /** Grid bounds on the 100x100 sim grid (x east, y north). */
  bounds: { xMin: number; xMax: number; yMin: number; yMax: number }
  occupancy: number
  capacity: number | null
  crowding: number | null
  /** Mean comfort of occupants when any source reports it. */
  comfort: number | null
  temperatureC: number | null
  humidity: number | null
}

export interface EnvironmentSnapshot {
  source: string | null
  worldTick: number | null
  envTick: number | null
  cells: CompartmentCell[]
  occupiedCells: number
  totalOccupancy: number
  meanComfort: number | null
  migrations: number | null
  roamDecisions: number | null
  fetchedAt: number
}

export interface AgentEnvironment {
  compartmentId: string | null
  comfort: number | null
}

/** Biome colours — consistent with the compartment registry names. */
export const BIOME_COLORS: Record<string, string> = {
  tundra: '#b3e5fc',
  rocky_highland: '#a1887f',
  cave: '#5e35b1',
  volcanic: '#e64a19',
  temperate_forest: '#2e7d32',
  canopy: '#66bb6a',
  grassland: '#9ccc65',
  urban_edge: '#90a4ae',
  wetland: '#26a69a',
  river: '#29b6f6',
  coastal: '#4fc3f7',
  desert: '#ffca28',
  pond_lake: '#42a5f5',
  pond: '#42a5f5',
  deep_water: '#1565c0',
  tropical_rainforest: '#00897b',
}

export function biomeColor(biome: string): string {
  return BIOME_COLORS[biome] ?? '#bdbdbd'
}

/** Comfort 0..1 → red / amber / green. */
export function comfortColor(comfort: number): string {
  const c = Math.max(0, Math.min(1, comfort))
  return c >= 0.65 ? '#66bb6a' : c >= 0.45 ? '#ffb300' : '#ef5350'
}

type AnyObj = Record<string, any>

function asObj(v: unknown): AnyObj {
  return v && typeof v === 'object' ? (v as AnyObj) : {}
}

function num(...vals: unknown[]): number | null {
  for (const v of vals) {
    if (typeof v === 'number' && Number.isFinite(v)) return v
    if (typeof v === 'string' && v.trim() && Number.isFinite(Number(v))) {
      return Number(v)
    }
  }
  return null
}

function str(...vals: unknown[]): string | null {
  for (const v of vals) {
    if (typeof v === 'string' && v.trim()) return v.trim()
  }
  return null
}

function normalizeCell(raw: unknown): CompartmentCell | null {
  const o = asObj(raw)
  const id = str(o.id, o.compartment_id)
  const biome = str(o.biome, o.biome_id)
  if (!id || !biome) return null
  const b = asObj(o.bounds)
  const xMin = num(b.x_min, b.xMin)
  const xMax = num(b.x_max, b.xMax)
  const yMin = num(b.y_min, b.yMin)
  const yMax = num(b.y_max, b.yMax)
  if (xMin === null || xMax === null || yMin === null || yMax === null) {
    return null
  }
  const micro = asObj(o.microclimate)
  return {
    id,
    biome,
    biomeName: str(o.biome_name, o.name) ?? prettyBiome(biome),
    bounds: { xMin, xMax, yMin, yMax },
    occupancy: num(o.occupancy, o.occupants, o.population) ?? 0,
    capacity: num(o.capacity),
    crowding: num(o.crowding_pressure, o.crowding),
    comfort: num(o.mean_comfort, o.comfort, o.avg_comfort),
    temperatureC: num(micro.temperature_c, o.temperature_c),
    humidity: num(micro.humidity, o.humidity),
  }
}

export function normalizeEnvironments(raw: unknown): EnvironmentSnapshot | null {
  const o = asObj(raw)
  const list = Array.isArray(o.compartments) ? o.compartments
    : Array.isArray(o.cells) ? o.cells : []
  const cells = list
    .map(normalizeCell)
    .filter((c): c is CompartmentCell => c !== null)
  if (!cells.length) return null
  const summary = asObj(o.summary)
  const stats = asObj(summary.stats ?? o.stats)
  return {
    source: str(o.source),
    worldTick: num(o.world_tick, o.tick),
    envTick: num(summary.tick, o.env_tick, o.environment_tick),
    cells,
    occupiedCells: cells.filter((c) => c.occupancy > 0).length,
    totalOccupancy: cells.reduce((s, c) => s + c.occupancy, 0),
    meanComfort: num(summary.mean_comfort, o.mean_comfort),
    migrations: num(stats.migrations, summary.migrations, o.migrations),
    roamDecisions: num(
      stats.roam_decisions, summary.roam_decisions, o.roam_decisions),
    fetchedAt: Date.now(),
  }
}

export async function fetchEnvironments(): Promise<EnvironmentSnapshot | null> {
  return normalizeEnvironments(await api.environments())
}

/**
 * Per-agent compartment/comfort from a persistent-world payload.
 * Fields are being exposed concurrently; absent → empty map and the
 * UI simply shows no per-agent badges.
 */
export function agentEnvironments(
  raw: unknown,
): Map<string, AgentEnvironment> {
  const out = new Map<string, AgentEnvironment>()
  const agents = asObj(raw).agents
  if (!Array.isArray(agents)) return out
  for (const a of agents) {
    const o = asObj(a)
    const id = str(o.id, o.agent_id)
    if (!id) continue
    const compartmentId = str(o.compartment_id, o.compartment)
    const comfort = num(o.env_comfort, o.comfort)
    if (compartmentId || comfort !== null) {
      out.set(id, { compartmentId, comfort })
    }
  }
  return out
}

/**
 * Fold per-agent comfort into cells (mean per compartment) and the
 * snapshot mean when the backend summary does not report them yet.
 * Returns a new snapshot; never mutates the input.
 */
export function withAgentComfort(
  snap: EnvironmentSnapshot,
  agents: Map<string, AgentEnvironment>,
): EnvironmentSnapshot {
  if (!agents.size) return snap
  const byCell = new Map<string, number[]>()
  const all: number[] = []
  for (const a of agents.values()) {
    if (a.comfort === null) continue
    all.push(a.comfort)
    if (a.compartmentId) {
      const list = byCell.get(a.compartmentId) ?? []
      list.push(a.comfort)
      byCell.set(a.compartmentId, list)
    }
  }
  if (!all.length) return snap
  const mean = (xs: number[]) => xs.reduce((s, x) => s + x, 0) / xs.length
  return {
    ...snap,
    meanComfort: snap.meanComfort ?? mean(all),
    cells: snap.cells.map((c) => {
      if (c.comfort !== null) return c
      const xs = byCell.get(c.id)
      return xs?.length ? { ...c, comfort: mean(xs) } : c
    }),
  }
}

export interface EnvironmentEvent {
  id: number
  at: number
  text: string
}

export interface SnapshotDiff {
  events: string[]
  /** Cell ids whose occupancy rose (flash in) / fell (flash out). */
  flashIn: string[]
  flashOut: string[]
}

/**
 * Diff two snapshots into change events. Occupancy deltas are
 * aggregated per biome (net), migration-stat and tick deltas are
 * reported when they advance. Identical snapshots → no events, so
 * the feed only speaks when the world actually changed.
 */
export function diffSnapshots(
  prev: EnvironmentSnapshot,
  next: EnvironmentSnapshot,
): SnapshotDiff {
  const events: string[] = []
  const flashIn: string[] = []
  const flashOut: string[] = []
  const prevById = new Map(prev.cells.map((c) => [c.id, c]))
  const biomeDelta = new Map<string, number>()
  for (const cell of next.cells) {
    const before = prevById.get(cell.id)
    if (!before) continue
    const delta = cell.occupancy - before.occupancy
    if (delta > 0) flashIn.push(cell.id)
    if (delta < 0) flashOut.push(cell.id)
    if (delta !== 0) {
      biomeDelta.set(cell.biome, (biomeDelta.get(cell.biome) ?? 0) + delta)
    }
  }
  const tickNote = next.worldTick !== null ? ` · tick ${next.worldTick}` : ''
  for (const [biome, delta] of [...biomeDelta.entries()]
    .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]))) {
    const n = Math.abs(delta)
    const noun = n === 1 ? 'organism' : 'organisms'
    events.push(delta > 0
      ? `${n} ${noun} moved into ${prettyBiome(biome).toLowerCase()}${tickNote}`
      : `${n} ${noun} left ${prettyBiome(biome).toLowerCase()}${tickNote}`)
  }
  if (prev.migrations !== null && next.migrations !== null
    && next.migrations > prev.migrations && !events.length) {
    const n = next.migrations - prev.migrations
    events.push(
      `${n} compartment migration${n === 1 ? '' : 's'} recorded${tickNote}`)
  }
  if (prev.totalOccupancy !== next.totalOccupancy && !events.length) {
    events.push(
      `Population ${prev.totalOccupancy} → ${next.totalOccupancy}${tickNote}`)
  }
  if (prev.meanComfort !== null && next.meanComfort !== null
    && Math.abs(next.meanComfort - prev.meanComfort) >= 0.03) {
    events.push(
      `Mean comfort ${prev.meanComfort.toFixed(2)} → ` +
      `${next.meanComfort.toFixed(2)}${tickNote}`)
  }
  return { events, flashIn, flashOut }
}
