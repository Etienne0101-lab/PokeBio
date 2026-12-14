// model-registry — UORIE asset manifest client.
//
// The model registry is deliberately independent of the species database:
// species data (backend) -> organism model manifest -> universal renderer.
// The backend serves GET /api/v1/models/{species}; this client caches and
// dedupes manifest fetches and ALWAYS produces a usable manifest: if the
// backend is unreachable or the endpoint is not deployed yet, a local
// fallback manifest is derived from the species' Pokédex number (existing
// SPECIES_DEX) plus locomotion-family defaults, so the 3D layer works
// standalone and degrades to artwork billboards if the model CDN is also
// unreachable.
//
// LICENCE: Pokémon models remain the property of Nintendo / Creatures /
// GAME FREAK. Models are loaded by URL at runtime only — never bundled,
// downloaded into the repo, or redistributed. Provenance (source +
// licence_class) is retained on every manifest.
import { SPECIES_DEX } from '../../visualization/pokemonArtwork'

export type LocomotionFamily =
  | 'bipedal' | 'quadrupedal' | 'avian' | 'serpentine' | 'aquatic'
  | 'insectoid' | 'plant' | 'floating' | 'multi-limbed' | 'amorphous'

export interface ModelManifest {
  species_id: number
  name: string
  model_url: string
  format: 'glb'
  source: string
  licence_class: string
  animation_status: string
  animation_clips: string[]
  skeleton_joints: number | null
  size_bytes: number | null
  locomotion_family: LocomotionFamily
  secondary_family?: LocomotionFamily
  /** True body length/height in metres (canonical species size). */
  scale_m: number
  collider: { radius_m: number; height_m: number }
  sensory: { vision_m: number; hearing_m: number; smell_m: number }
  capabilities: string[]
  /** Where this manifest came from: backend registry or local fallback. */
  manifest_origin: 'backend' | 'local-fallback'
}

const API_BASE = import.meta.env.VITE_API_BASE || '/api/v1'

/** Verified GLB CDN pattern (Draco geometry + WebP textures, URL-only). */
export const MODEL_CDN_BASE =
  'https://cdn.jsdelivr.net/gh/Pokemon-3D-api/assets@main/models/opt/regular'

export function modelUrlForDex(dex: number): string {
  return `${MODEL_CDN_BASE}/${dex}.glb`
}

// Demo-five ground truth (Stephen's milestone species): family, secondary
// family and canonical size. Everything else gets family defaults below
// until the backend registry supplies the full 151.
const DEMO_SPECIES: Record<string, Partial<ModelManifest>> = {
  pikachu: {
    locomotion_family: 'bipedal', scale_m: 0.4,
    capabilities: ['walk', 'run', 'jump', 'climb', 'investigate'],
  },
  bulbasaur: {
    locomotion_family: 'quadrupedal', scale_m: 0.7,
    capabilities: ['walk', 'run', 'feed', 'investigate'],
  },
  pidgeotto: {
    locomotion_family: 'avian', scale_m: 1.1,
    capabilities: ['walk', 'fly', 'land', 'perch', 'investigate'],
  },
  squirtle: {
    locomotion_family: 'bipedal', secondary_family: 'aquatic', scale_m: 0.5,
    capabilities: ['walk', 'run', 'swim', 'dive'],
  },
  gyarados: {
    locomotion_family: 'aquatic', secondary_family: 'serpentine', scale_m: 6.5,
    capabilities: ['swim', 'dive', 'surface', 'display'],
  },
}

// Verified native-orientation corrections live in model-orientation.ts
// (kept import.meta-free for node selftests) and are re-exported here
// as part of the registry surface.
export { SPECIES_ORIENTATION_CORRECTIONS } from './model-orientation'

const FAMILY_DEFAULTS: Record<LocomotionFamily, {
  scale_m: number
  sensory: ModelManifest['sensory']
  capabilities: string[]
}> = {
  bipedal: { scale_m: 1.0, sensory: { vision_m: 40, hearing_m: 30, smell_m: 15 }, capabilities: ['walk', 'run', 'jump'] },
  quadrupedal: { scale_m: 1.0, sensory: { vision_m: 40, hearing_m: 35, smell_m: 30 }, capabilities: ['walk', 'run'] },
  avian: { scale_m: 1.0, sensory: { vision_m: 90, hearing_m: 30, smell_m: 10 }, capabilities: ['walk', 'fly', 'land', 'perch'] },
  serpentine: { scale_m: 2.5, sensory: { vision_m: 25, hearing_m: 20, smell_m: 35 }, capabilities: ['slither', 'climb'] },
  aquatic: { scale_m: 1.5, sensory: { vision_m: 30, hearing_m: 25, smell_m: 20 }, capabilities: ['swim', 'dive'] },
  insectoid: { scale_m: 0.6, sensory: { vision_m: 30, hearing_m: 20, smell_m: 40 }, capabilities: ['crawl', 'climb'] },
  plant: { scale_m: 0.8, sensory: { vision_m: 15, hearing_m: 10, smell_m: 25 }, capabilities: ['sway', 'root'] },
  floating: { scale_m: 0.8, sensory: { vision_m: 35, hearing_m: 25, smell_m: 15 }, capabilities: ['hover', 'drift'] },
  'multi-limbed': { scale_m: 1.2, sensory: { vision_m: 30, hearing_m: 20, smell_m: 20 }, capabilities: ['crawl', 'climb', 'swim'] },
  amorphous: { scale_m: 1.0, sensory: { vision_m: 15, hearing_m: 15, smell_m: 30 }, capabilities: ['ooze', 'deform'] },
}

const FAMILIES = Object.keys(FAMILY_DEFAULTS) as LocomotionFamily[]

function asFamily(raw: unknown): LocomotionFamily | null {
  if (typeof raw !== 'string') return null
  // Backend registry spells it "multilimbed"; frontend uses "multi-limbed".
  const v = raw.toLowerCase().replace(/_/g, '-').replace('multilimbed', 'multi-limbed')
  return (FAMILIES as string[]).includes(v) ? (v as LocomotionFamily) : null
}

function num(raw: unknown, fallback: number): number {
  return typeof raw === 'number' && Number.isFinite(raw) && raw > 0 ? raw : fallback
}

function strArr(raw: unknown): string[] {
  return Array.isArray(raw) ? raw.filter((v): v is string => typeof v === 'string') : []
}

/** Local fallback manifest: dex-derived URL + family defaults. */
export function localFallbackManifest(species: string): ModelManifest | null {
  const dex = SPECIES_DEX[species]
  if (dex === undefined) return null
  const demo = DEMO_SPECIES[species] ?? {}
  const family = demo.locomotion_family ?? 'bipedal'
  const defaults = FAMILY_DEFAULTS[family]
  const scale = demo.scale_m ?? defaults.scale_m
  return {
    species_id: dex,
    name: species,
    model_url: modelUrlForDex(dex),
    format: 'glb',
    source: 'Pokemon-3D-api (jsDelivr CDN, URL-only)',
    licence_class: 'development-only',
    animation_status: 'pending_validation',
    animation_clips: [],
    skeleton_joints: null,
    size_bytes: null,
    locomotion_family: family,
    secondary_family: demo.secondary_family,
    scale_m: scale,
    collider: { radius_m: Math.max(0.15, scale * 0.35), height_m: scale },
    sensory: { ...defaults.sensory },
    capabilities: demo.capabilities ?? [...defaults.capabilities],
    manifest_origin: 'local-fallback',
  }
}

/** Defensive normalization of a backend manifest payload. */
export function normalizeManifest(species: string, raw: unknown): ModelManifest | null {
  if (!raw || typeof raw !== 'object') return null
  const r = raw as Record<string, unknown>
  const fallback = localFallbackManifest(species)
  const dex = typeof r.species_id === 'number' ? r.species_id : fallback?.species_id
  if (dex === undefined) return null
  // Backend registry shape (M1): locomotion {family, secondary_family},
  // interaction_capabilities, animation_clips [{name, semantic}].
  const loco = (r.locomotion ?? {}) as Record<string, unknown>
  const family = asFamily(r.locomotion_family) ?? asFamily(loco.family)
    ?? fallback?.locomotion_family ?? 'bipedal'
  const defaults = FAMILY_DEFAULTS[family]
  const scale = num(r.scale_m, fallback?.scale_m ?? defaults.scale_m)
  const collider = (r.collider ?? {}) as Record<string, unknown>
  const sensory = (r.sensory ?? {}) as Record<string, unknown>
  return {
    species_id: dex,
    name: typeof r.name === 'string' ? r.name : species,
    model_url: typeof r.model_url === 'string' && r.model_url
      ? r.model_url
      : modelUrlForDex(dex),
    format: 'glb',
    source: typeof r.source === 'string' ? r.source : 'backend-registry',
    licence_class: typeof r.licence_class === 'string' ? r.licence_class : 'development-only',
    animation_status: typeof r.animation_status === 'string'
      ? r.animation_status : 'pending_validation',
    animation_clips: Array.isArray(r.animation_clips)
      ? r.animation_clips.flatMap((c) =>
          typeof c === 'string' ? [c]
            : c && typeof c === 'object' && typeof (c as Record<string, unknown>).name === 'string'
              ? [(c as Record<string, unknown>).name as string] : [])
      : [],
    skeleton_joints: typeof r.skeleton_joints === 'number' ? r.skeleton_joints : null,
    size_bytes: typeof r.size_bytes === 'number' ? r.size_bytes : null,
    locomotion_family: family,
    secondary_family: asFamily(r.secondary_family) ?? asFamily(loco.secondary_family)
      ?? fallback?.secondary_family,
    scale_m: scale,
    collider: {
      radius_m: num(collider.radius_m, Math.max(0.15, scale * 0.35)),
      height_m: num(collider.height_m, scale),
    },
    sensory: {
      vision_m: num(sensory.vision_m, defaults.sensory.vision_m),
      hearing_m: num(sensory.hearing_m, defaults.sensory.hearing_m),
      smell_m: num(sensory.smell_m, defaults.sensory.smell_m),
    },
    capabilities: [...strArr(r.capabilities), ...strArr(r.interaction_capabilities)].length
      ? [...new Set([...strArr(r.capabilities), ...strArr(r.interaction_capabilities)])]
      : fallback?.capabilities ?? [...defaults.capabilities],
    manifest_origin: 'backend',
  }
}

// -- fetch + cache (memory, in-flight dedupe; failures fall back local) --

const manifestCache = new Map<string, ModelManifest>()
const inFlight = new Map<string, Promise<ModelManifest | null>>()

export function cachedManifest(species: string): ModelManifest | null {
  return manifestCache.get(species) ?? null
}

/**
 * Resolve a species manifest. Backend first; any failure (offline, 404,
 * endpoint not deployed yet) resolves to the local fallback manifest.
 * Returns null only for species with no known Pokédex number.
 */
export function fetchManifest(species: string): Promise<ModelManifest | null> {
  const cached = manifestCache.get(species)
  if (cached) return Promise.resolve(cached)
  const pending = inFlight.get(species)
  if (pending) return pending
  const request = (async (): Promise<ModelManifest | null> => {
    try {
      const ctrl = new AbortController()
      const timer = setTimeout(() => ctrl.abort(), 4000)
      const res = await fetch(`${API_BASE}/models/${encodeURIComponent(species)}`, {
        signal: ctrl.signal,
      })
      clearTimeout(timer)
      if (!res.ok) throw new Error(`${res.status}`)
      const manifest = normalizeManifest(species, await res.json())
      if (!manifest) throw new Error('bad manifest')
      manifestCache.set(species, manifest)
      return manifest
    } catch {
      const fallback = localFallbackManifest(species)
      // Cache the fallback too: one failed probe per species per session
      // is enough; the model CDN path still gets its chance per organism.
      if (fallback) manifestCache.set(species, fallback)
      return fallback
    } finally {
      inFlight.delete(species)
    }
  })()
  inFlight.set(species, request)
  return request
}

let indexCache: Record<string, unknown> | null = null
let indexInFlight: Promise<Record<string, unknown> | null> | null = null

/**
 * Bulk registry index: one GET /api/v1/models returns coverage + a
 * species summary list (species_id, name, animation_status,
 * locomotion_family, model_url). Enough to drive movement manifests
 * for every organism; full per-species manifests still resolve lazily
 * via fetchManifest. Returns species → summary entry, or null when the
 * backend is unreachable (callers keep local fallback manifests).
 */
export function fetchManifestIndex(): Promise<Record<string, unknown> | null> {
  if (indexCache) return Promise.resolve(indexCache)
  if (indexInFlight) return indexInFlight
  indexInFlight = (async () => {
    try {
      const ctrl = new AbortController()
      const timer = setTimeout(() => ctrl.abort(), 4000)
      const res = await fetch(`${API_BASE}/models`, { signal: ctrl.signal })
      clearTimeout(timer)
      if (!res.ok) throw new Error(`${res.status}`)
      const body = (await res.json()) as Record<string, unknown>
      const list = Array.isArray(body.species) ? body.species : []
      const map: Record<string, unknown> = {}
      for (const entry of list) {
        const name = (entry as Record<string, unknown>)?.name
        if (typeof name === 'string') map[name] = entry
      }
      indexCache = Object.keys(map).length ? map : null
      return indexCache
    } catch {
      return null
    } finally {
      indexInFlight = null
    }
  })()
  return indexInFlight
}

/**
 * Display height in scene units. The habitat scene exaggerates organism
 * size for legibility (billboards are ~2.4 units on a 240-unit terrain),
 * so true metres are compressed with a power curve: relative size order
 * is preserved (Gyarados towers over Pikachu) without either vanishing
 * or swallowing the habitat.
 */
export function displayHeightM(manifest: ModelManifest): number {
  return Math.min(7.5, Math.max(1.4, Math.pow(manifest.scale_m, 0.6) * 2.6))
}
