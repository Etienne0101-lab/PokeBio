// Environment compartment assets — frontend client + normalization.
//
// The backend registry (GET /api/v1/environment-assets[/{biome}])
// describes one generated HD scene per biome compartment: grassland
// is live today (hw-24dbc464315e, decimated scene-web.glb via the
// same-origin proxy), the rest are spec_only until someone requests
// generation from the frontend (POST .../{biome}/request — explicit
// tap only, never automatic; generation takes ~17 min measured and
// costs real GPU credit, so the UI shows the estimate first).
//
// Shapes are normalized defensively: the request/status endpoints
// are being built concurrently, so wrappers, alternate field names
// and status synonyms all fold into one entry type here.
import { api } from './api'
import type { WorldAgentState } from '../visualization/worldTypes'

export type CompartmentStatus =
  | 'live' | 'queued' | 'generating' | 'decimating'
  | 'spec_only' | 'budget_blocked' | 'failed' | 'unknown'

export interface CompartmentEntry {
  biome: string
  name: string
  status: CompartmentStatus
  /** Decimated phone scene (preferred); null until generated. */
  sceneWebUrl: string | null
  /** Full-resolution scene; large — only used with a warning. */
  sceneUrl: string | null
  panoramaUrl: string | null
  sourceWorldId: string | null
  estimatedCostUsd: number | null
  jobId: string | null
  message: string | null
}

export const GENERATION_MINUTES = 17

const STATUS_MAP: Record<string, CompartmentStatus> = {
  live: 'live', ready: 'live', complete: 'live', completed: 'live',
  available: 'live', decimated: 'live',
  queued: 'queued', pending: 'queued', requested: 'queued',
  generating: 'generating', running: 'generating', in_progress: 'generating',
  decimating: 'decimating', processing: 'decimating', optimizing: 'decimating',
  spec_only: 'spec_only', spec: 'spec_only', not_generated: 'spec_only',
  missing: 'spec_only', none: 'spec_only',
  budget_blocked: 'budget_blocked', blocked: 'budget_blocked',
  budget_exceeded: 'budget_blocked',
  failed: 'failed', error: 'failed',
}

export function normalizeStatus(raw: unknown): CompartmentStatus {
  if (typeof raw !== 'string') return 'unknown'
  return STATUS_MAP[raw.trim().toLowerCase()] ?? 'unknown'
}

export const IN_PROGRESS: CompartmentStatus[] = [
  'queued', 'generating', 'decimating',
]

type AnyObj = Record<string, any>

function asObj(v: unknown): AnyObj {
  return v && typeof v === 'object' ? (v as AnyObj) : {}
}

function firstString(...vals: unknown[]): string | null {
  for (const v of vals) {
    if (typeof v === 'string' && v.trim()) return v.trim()
  }
  return null
}

function firstNumber(...vals: unknown[]): number | null {
  for (const v of vals) {
    if (typeof v === 'number' && Number.isFinite(v)) return v
    if (typeof v === 'string' && v.trim() && Number.isFinite(Number(v))) {
      return Number(v)
    }
    const o = asObj(v)
    const n = firstNumber(
      o.usd, o.estimated_cost_usd, o.cost_usd, o.estimate_usd,
      o.mid, o.median, o.expected, o.amount)
    if (n !== null) return n
  }
  return null
}

/** Fold one registry/request payload (possibly wrapped) into an entry. */
export function normalizeEntry(raw: unknown): CompartmentEntry | null {
  let o = asObj(raw)
  // Unwrap {entry|asset|biome_entry|result: {...}} envelopes, keeping
  // outer fields (status/message/job_id) as fallbacks.
  const inner = asObj(o.entry ?? o.asset ?? o.biome_entry ?? o.result)
  if (Object.keys(inner).length) o = { ...o, ...inner }
  const biome = firstString(o.biome, o.biome_id, o.id, o.slug)
  if (!biome) return null
  const assets = asObj(o.assets ?? o.asset_urls ?? o.urls)
  const status = normalizeStatus(o.status ?? o.state)
  return {
    biome,
    name: firstString(o.name, o.label, o.title) ?? prettyBiome(biome),
    status,
    sceneWebUrl: firstString(
      assets.scene_web_glb, assets.scene_web, assets.web_glb,
      o.scene_web_glb, o.scene_web_url, o.web_glb_url),
    sceneUrl: firstString(
      assets.scene_glb, assets.scene, assets.glb,
      o.scene_glb, o.scene_url, o.glb_url, o.mesh_url),
    panoramaUrl: firstString(
      assets.panorama, o.panorama_url, o.panorama),
    sourceWorldId: firstString(o.source_world_id, o.world_id),
    estimatedCostUsd: firstNumber(
      o.estimated_cost_usd, o.cost_estimate, o.estimate,
      asObj(o.generation).cost_estimate),
    jobId: firstString(o.job_id, o.jobId),
    message: firstString(o.message, o.detail, o.note),
  }
}

export function prettyBiome(biome: string): string {
  return biome.split(/[_\s-]+/)
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join(' ')
}

/** Map a simulation world biome string onto a compartment biome id. */
export function compartmentForWorldBiome(
  worldBiome: string | undefined, entries: CompartmentEntry[],
): string | null {
  if (!worldBiome) return null
  const key = worldBiome.trim().toLowerCase().replace(/[\s-]+/g, '_')
  const ids = new Set(entries.map((e) => e.biome))
  if (ids.has(key)) return key
  const aliases: Record<string, string> = {
    forest: 'temperate_forest', living_forest: 'temperate_forest',
    meadow: 'grassland', plains: 'grassland', savanna: 'grassland',
    lake: 'pond', ocean: 'coastal', sea: 'coastal',
    mountain: 'rocky_highland', highland: 'rocky_highland',
    jungle: 'tropical_rainforest', rainforest: 'tropical_rainforest',
    swamp: 'wetland', marsh: 'wetland', arctic: 'tundra',
    snow: 'tundra', volcano: 'volcanic', underground: 'cave',
  }
  const alias = aliases[key]
  return alias && ids.has(alias) ? alias : null
}

export interface RegistrySnapshot {
  entries: CompartmentEntry[]
  /** Registry-level generation cost estimate, when reported. */
  estimatedCostUsd: number | null
}

export async function fetchCompartments(): Promise<RegistrySnapshot> {
  const raw = asObj(await api.environmentAssets())
  const list = Array.isArray(raw.biomes) ? raw.biomes
    : Array.isArray(raw.entries) ? raw.entries
      : Array.isArray(raw.compartments) ? raw.compartments : []
  const entries = list
    .map(normalizeEntry)
    .filter((e): e is CompartmentEntry => e !== null)
    .sort((a, b) => a.name.localeCompare(b.name))
  return {
    entries,
    estimatedCostUsd: firstNumber(
      asObj(raw.generation).cost_estimate, raw.cost_estimate,
      raw.estimated_cost_usd),
  }
}

export async function fetchCompartment(
  biome: string,
): Promise<CompartmentEntry | null> {
  return normalizeEntry(await api.environmentAsset(biome))
}

/**
 * Explicit on-demand generation request. Only ever called from a
 * user tap — generation spends GPU credit (~17 min). Throws with
 * the backend's message on HTTP errors (404/405 = endpoint not on
 * this deployment yet; callers label that honestly).
 */
export async function requestCompartment(
  biome: string,
): Promise<CompartmentEntry | null> {
  const raw = await api.requestEnvironmentAsset(biome)
  const entry = normalizeEntry(raw)
  if (entry && !entry.biome) entry.biome = biome
  return entry ?? {
    biome, name: prettyBiome(biome), status: 'queued',
    sceneWebUrl: null, sceneUrl: null, panoramaUrl: null,
    sourceWorldId: null, estimatedCostUsd: null, jobId: null,
    message: null,
  }
}

// --- Species-tailored suggestion (simple labelled heuristic) ---

/** Dominant-niche guess per well-known species; fallback by capability. */
const SPECIES_BIOME: Record<string, string> = {
  pikachu: 'grassland', bulbasaur: 'temperate_forest',
  ivysaur: 'temperate_forest', venusaur: 'tropical_rainforest',
  charmander: 'volcanic', charmeleon: 'volcanic', charizard: 'volcanic',
  squirtle: 'pond', wartortle: 'pond', blastoise: 'coastal',
  caterpie: 'temperate_forest', metapod: 'temperate_forest',
  butterfree: 'canopy', pidgey: 'canopy', pidgeotto: 'canopy',
  pidgeot: 'canopy', rattata: 'grassland', ekans: 'grassland',
  sandshrew: 'desert', vulpix: 'grassland', jigglypuff: 'grassland',
  zubat: 'cave', golbat: 'cave', oddish: 'wetland', gloom: 'wetland',
  diglett: 'desert', meowth: 'grassland', psyduck: 'pond',
  machop: 'rocky_highland', tentacool: 'coastal', geodude: 'rocky_highland',
  ponyta: 'grassland', magnemite: 'rocky_highland', gastly: 'cave',
  haunter: 'cave', onix: 'cave', krabby: 'coastal', exeggcute: 'canopy',
  tangela: 'tropical_rainforest', horsea: 'coastal', goldeen: 'river',
  staryu: 'coastal', magikarp: 'pond', gyarados: 'deep_water',
  lapras: 'coastal', eevee: 'grassland', vaporeon: 'pond',
  jolteon: 'grassland', flareon: 'volcanic', snorlax: 'temperate_forest',
  articuno: 'tundra', zapdos: 'rocky_highland', moltres: 'volcanic',
  dratini: 'river', dragonair: 'river', dragonite: 'coastal',
  mewtwo: 'cave', mew: 'tropical_rainforest', abra: 'temperate_forest',
  kadabra: 'temperate_forest', alakazam: 'temperate_forest',
}

/** Species' heuristic home biome (labelled heuristic in UI). */
export function biomeForSpecies(species: string): string {
  return SPECIES_BIOME[species.toLowerCase()] ?? 'grassland'
}

export interface BiomeSuggestion {
  biome: string
  /** Share of alive population whose heuristic niche matches. */
  share: number
}

/**
 * Suggest the compartment matching the current population's dominant
 * niche. Simple species/capability heuristic — labelled as such in
 * the UI; never auto-switches the user's selection.
 */
export function suggestBiome(
  agents: WorldAgentState[], entries: CompartmentEntry[],
): BiomeSuggestion | null {
  const alive = agents.filter((a) => a.alive)
  if (!alive.length || !entries.length) return null
  const ids = new Set(entries.map((e) => e.biome))
  const counts = new Map<string, number>()
  for (const a of alive) {
    let biome = SPECIES_BIOME[a.species.toLowerCase()]
    if (!biome) {
      const caps = (a.capabilities ?? []).join(' ').toLowerCase()
      if (/swim|aquatic|water/.test(caps)) biome = 'pond'
      else if (/flight|fly|wing/.test(caps)) biome = 'canopy'
      else if (/burrow|dig/.test(caps)) biome = 'desert'
    }
    if (biome && ids.has(biome)) {
      counts.set(biome, (counts.get(biome) ?? 0) + 1)
    }
  }
  let best: BiomeSuggestion | null = null
  for (const [biome, n] of counts) {
    const share = n / alive.length
    if (!best || share > best.share) best = { biome, share }
  }
  return best
}

export function formatCost(usd: number | null): string {
  if (usd === null) return 'cost estimate unavailable'
  return `~$${usd.toFixed(2)} GPU credit`
}
