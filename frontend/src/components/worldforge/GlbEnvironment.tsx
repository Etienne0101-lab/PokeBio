// GlbEnvironment — shared generated-environment GLB loading.
//
// One code path for every HD compartment scene: the live habitat
// (WorldRenderer, where the GLB *is* the environment organisms roam
// in) and the direct world viewer (GlbWorldViewer inspection). The
// mesh is normalized into simulation coordinates and a ground
// heightfield is sampled from its geometry once (generatedWorld.ts),
// so organisms walk on the generated terrain, not a separate plane.
//
// Cache: parsed scenes + heightfields are kept in a tiny LRU (2 —
// current compartment + previous) so biome switches back are instant
// and phone memory stays bounded. Consumers render a clone (shared
// geometry/materials); templates are disposed only on eviction when
// no consumer holds them. Decimated scene-web.glb requires
// EXT_meshopt_compression — decoder registered here, once.
import { useEffect, useRef, useState } from 'react'
import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js'
import { normalizeScene, sampleNavMesh } from './generatedWorld'
import type { NavMeshData } from '../../organism3d/navigation/navMesh'

export interface LoadedEnvironment {
  url: string
  /** Normalized template scene; render `scene` clones, not this. */
  template: THREE.Object3D
  heightfield: number[][]
  /** Navmesh derived from the GLB geometry in the same pass. */
  navMesh: NavMeshData | null
  heightM: number
  sizeM: number
}

export type GlbEnvStatus = 'idle' | 'loading' | 'indexing' | 'ready' | 'error'

export interface GlbEnvState {
  status: GlbEnvStatus
  /** Clone safe to mount in this consumer's canvas. */
  scene: THREE.Object3D | null
  heightfield: number[][] | null
  navMesh: NavMeshData | null
  heightM: number
  progress: { loaded: number; total: number }
  error: string
  retry: () => void
}

interface CacheEntry {
  promise: Promise<LoadedEnvironment>
  value: LoadedEnvironment | null
  refs: number
  lastUsed: number
  progressCbs: Set<(loaded: number, total: number) => void>
}

const MAX_CACHED = 2
const cache = new Map<string, CacheEntry>()

function disposeObject(root: THREE.Object3D) {
  root.traverse((obj) => {
    const mesh = obj as THREE.Mesh
    mesh.geometry?.dispose?.()
    const materials = Array.isArray(mesh.material)
      ? mesh.material : mesh.material ? [mesh.material] : []
    for (const mat of materials) {
      for (const value of Object.values(
        mat as unknown as Record<string, unknown>)) {
        if (value instanceof THREE.Texture) value.dispose()
      }
      mat.dispose()
    }
  })
}

function evict() {
  if (cache.size <= MAX_CACHED) return
  const evictable = [...cache.entries()]
    .filter(([, e]) => e.refs === 0 && e.value)
    .sort((a, b) => a[1].lastUsed - b[1].lastUsed)
  for (const [key, entry] of evictable) {
    if (cache.size <= MAX_CACHED) break
    cache.delete(key)
    if (entry.value) disposeObject(entry.value.template)
  }
}

async function loadTemplate(
  url: string, sizeM: number,
  onProgress: (loaded: number, total: number) => void,
): Promise<LoadedEnvironment> {
  await MeshoptDecoder.ready
  const loader = new GLTFLoader()
  loader.setMeshoptDecoder(MeshoptDecoder)
  const gltf = await new Promise<{ scene: THREE.Object3D }>(
    (resolve, reject) => {
      loader.load(url, resolve, (e) => onProgress(e.loaded, e.total), reject)
    })
  const { heightM } = normalizeScene(gltf.scene, sizeM)
  // Heightfield sampling is a stride-capped CPU pass; defer a tick
  // so the mesh can paint before organisms settle onto it.
  const sampled = await new Promise<{ heightfield: number[][]; navMesh: NavMeshData | null }>((resolve) => {
    setTimeout(() => {
      try {
        resolve(sampleNavMesh(gltf.scene, sizeM))
      } catch {
        resolve({ heightfield: [[0, 0], [0, 0]], navMesh: null })
      }
    }, 30)
  })
  return {
    url, template: gltf.scene, heightfield: sampled.heightfield,
    navMesh: sampled.navMesh, heightM, sizeM,
  }
}

function acquire(
  url: string, sizeM: number,
  onProgress: (loaded: number, total: number) => void,
): CacheEntry {
  const key = `${url}|${sizeM}`
  let entry = cache.get(key)
  if (!entry) {
    const progressCbs = new Set<(l: number, t: number) => void>()
    const promise = loadTemplate(url, sizeM, (l, t) => {
      for (const cb of progressCbs) cb(l, t)
    })
    entry = {
      promise, value: null, refs: 0, lastUsed: Date.now(), progressCbs,
    }
    cache.set(key, entry)
    promise.then(
      (v) => { if (entry) { entry.value = v; evict() } },
      () => { cache.delete(key) }, // failures are retryable, not cached
    )
  }
  entry.refs += 1
  entry.lastUsed = Date.now()
  entry.progressCbs.add(onProgress)
  return entry
}

function release(url: string, sizeM: number, entry: CacheEntry,
  onProgress: (loaded: number, total: number) => void) {
  entry.refs = Math.max(0, entry.refs - 1)
  entry.progressCbs.delete(onProgress)
  entry.lastUsed = Date.now()
  void url; void sizeM
  evict()
}

/**
 * Load (or reuse) a generated environment GLB normalized to
 * `sizeM` simulation metres. `url === null` or `enabled === false`
 * stays idle — the caller renders its procedural fallback meanwhile.
 */
export function useGlbEnvironment(
  url: string | null, sizeM: number, enabled = true,
): GlbEnvState {
  const [status, setStatus] = useState<GlbEnvStatus>('idle')
  const [scene, setScene] = useState<THREE.Object3D | null>(null)
  const [heightfield, setHeightfield] = useState<number[][] | null>(null)
  const [navMesh, setNavMesh] = useState<NavMeshData | null>(null)
  const [heightM, setHeightM] = useState(0)
  const [progress, setProgress] = useState({ loaded: 0, total: 0 })
  const [error, setError] = useState('')
  const [nonce, setNonce] = useState(0)
  const seqRef = useRef(0)

  useEffect(() => {
    const seq = ++seqRef.current
    if (!enabled || !url) {
      setStatus('idle')
      setScene(null)
      setHeightfield(null)
      setNavMesh(null)
      return
    }
    setStatus('loading')
    setError('')
    setProgress({ loaded: 0, total: 0 })
    // Keep the previous scene mounted until the new one is ready, so
    // biome switches never flash an empty habitat.
    const onProgress = (loaded: number, total: number) => {
      if (seq !== seqRef.current) return
      setProgress({ loaded, total })
      if (total > 0 && loaded >= total) setStatus('indexing')
    }
    const entry = acquire(url, sizeM, onProgress)
    entry.promise.then(
      (loaded) => {
        if (seq !== seqRef.current) return
        setScene(loaded.template.clone(true))
        setHeightfield(loaded.heightfield)
        setNavMesh(loaded.navMesh)
        setHeightM(loaded.heightM)
        setStatus('ready')
      },
      (err) => {
        if (seq !== seqRef.current) return
        setStatus('error')
        // GLTFLoader rejects with an ErrorEvent, not an Error —
        // String(err) would read "[object Event]".
        const msg = err instanceof Error ? err.message
          : (err as { message?: string })?.message
            ?? 'network or parse failure'
        setError(msg)
        setScene(null)
        setHeightfield(null)
        setNavMesh(null)
      },
    )
    return () => release(url, sizeM, entry, onProgress)
  }, [url, sizeM, enabled, nonce])

  return {
    status, scene, heightfield, navMesh, heightM, progress, error,
    retry: () => setNonce((n) => n + 1),
  }
}

/** Ground height (metres) from a sampled heightfield, bilinear. */
export function heightfieldSampler(
  heightfield: number[][] | null, sizeM: number,
): (x: number, z: number) => number {
  if (!heightfield?.length) return () => 0
  const n = heightfield.length
  return (x, z) => {
    const fx = Math.max(0, Math.min(n - 1, ((x + sizeM / 2) / sizeM) * (n - 1)))
    const fz = Math.max(0, Math.min(n - 1, ((z + sizeM / 2) / sizeM) * (n - 1)))
    const ix = Math.floor(fx)
    const iz = Math.floor(fz)
    const jx = Math.min(n - 1, ix + 1)
    const jz = Math.min(n - 1, iz + 1)
    const tx = fx - ix
    const tz = fz - iz
    const top = (heightfield[iz]?.[ix] ?? 0) * (1 - tx)
      + (heightfield[iz]?.[jx] ?? 0) * tx
    const bottom = (heightfield[jz]?.[ix] ?? 0) * (1 - tx)
      + (heightfield[jz]?.[jx] ?? 0) * tx
    return top * (1 - tz) + bottom * tz
  }
}
