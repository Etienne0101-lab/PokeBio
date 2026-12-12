// asset-loader — GLB loading for UORIE.
//
// Models are Draco-compressed GLB with WebP textures, loaded by URL only
// (never bundled — see model-registry.ts licence note). The loader is a
// lazy singleton: GLTFLoader + DRACOLoader (decoder fetched from CDN on
// first use) are only constructed when the first organism actually needs
// a model, so artwork-only sessions pay nothing.
//
// Templates are cached per URL with reference counting: many organisms of
// one species clone from a single downloaded template (SkeletonUtils
// clone per instance). When the last instance releases, the template is
// kept in a small LRU for reuse and disposed beyond it. Any failure —
// offline, blocked CDN, timeout, oversize — resolves to null and the
// caller renders the artwork billboard / sphere fallback. The scene
// must never break because a model host is unreachable.
import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { DRACOLoader } from 'three/examples/jsm/loaders/DRACOLoader.js'
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js'

const DRACO_DECODER_PATH =
  'https://www.gstatic.com/draco/versioned/decoders/1.5.7/'

/** Refuse to auto-load models larger than this without explicit force. */
export const MAX_AUTO_LOAD_BYTES = 8 * 1024 * 1024
const LOAD_TIMEOUT_MS = 20000
/** Templates retained after last release, for cheap respawn. */
const TEMPLATE_LRU_LIMIT = 12

export interface LoadedModel {
  /** Template scene. Never add directly — clone per instance. */
  scene: THREE.Group
  animations: THREE.AnimationClip[]
  /** Bone count across skinned meshes (0 = static model). */
  skeletonJoints: number
  /** Template bounding box in model units (before display scaling). */
  bounds: THREE.Box3
  size: THREE.Vector3
}

interface CacheEntry {
  promise: Promise<LoadedModel | null>
  model: LoadedModel | null
  refs: number
  lastUsed: number
  failed: boolean
}

const cache = new Map<string, CacheEntry>()
let loader: GLTFLoader | null = null

function getLoader(): GLTFLoader {
  if (loader) return loader
  const draco = new DRACOLoader()
  draco.setDecoderPath(DRACO_DECODER_PATH)
  loader = new GLTFLoader()
  loader.setDRACOLoader(draco)
  // Meshopt (EXT_meshopt_compression) — e.g. decimated generated worlds.
  // GLTFLoader awaits decoder.ready internally; touch it to start WASM
  // init early. No-op for non-meshopt assets.
  void MeshoptDecoder.ready
  loader.setMeshoptDecoder(MeshoptDecoder)
  return loader
}

function inspect(scene: THREE.Group): { skeletonJoints: number; bounds: THREE.Box3; size: THREE.Vector3 } {
  let joints = 0
  scene.traverse((obj) => {
    const mesh = obj as THREE.SkinnedMesh
    if (mesh.isSkinnedMesh && mesh.skeleton) {
      joints = Math.max(joints, mesh.skeleton.bones.length)
    }
    // Models receive the day/night lighting; they do not cast real
    // shadows (blob shadows in the component are far cheaper on phones).
    if ((obj as THREE.Mesh).isMesh) {
      obj.castShadow = false
      obj.receiveShadow = false
      obj.frustumCulled = true
    }
  })
  const bounds = new THREE.Box3().setFromObject(scene)
  const size = bounds.getSize(new THREE.Vector3())
  return { skeletonJoints: joints, bounds, size }
}

function disposeModel(model: LoadedModel): void {
  model.scene.traverse((obj) => {
    const mesh = obj as THREE.Mesh
    if (mesh.isMesh) {
      mesh.geometry?.dispose()
      const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material]
      for (const mat of mats) {
        if (!mat) continue
        for (const value of Object.values(mat)) {
          if (value instanceof THREE.Texture) value.dispose()
        }
        mat.dispose()
      }
    }
  })
}

function evictIdleTemplates(): void {
  const idle = [...cache.entries()]
    .filter(([, e]) => e.refs === 0 && e.model)
    .sort((a, b) => a[1].lastUsed - b[1].lastUsed)
  while (idle.length > TEMPLATE_LRU_LIMIT) {
    const [url, entry] = idle.shift()!
    if (entry.model) disposeModel(entry.model)
    cache.delete(url)
  }
}

function startLoad(url: string): Promise<LoadedModel | null> {
  return new Promise((resolve) => {
    let settled = false
    const finish = (model: LoadedModel | null) => {
      if (settled) {
        // Timed out earlier; dispose the late arrival.
        if (model) disposeModel(model)
        return
      }
      settled = true
      resolve(model)
    }
    const timer = setTimeout(() => finish(null), LOAD_TIMEOUT_MS)
    try {
      getLoader().load(
        url,
        (gltf) => {
          clearTimeout(timer)
          try {
            const { skeletonJoints, bounds, size } = inspect(gltf.scene)
            if (!Number.isFinite(size.y) || size.y <= 0) return finish(null)
            finish({
              scene: gltf.scene,
              animations: gltf.animations ?? [],
              skeletonJoints,
              bounds,
              size,
            })
          } catch {
            finish(null)
          }
        },
        undefined,
        () => {
          clearTimeout(timer)
          finish(null)
        },
      )
    } catch {
      clearTimeout(timer)
      finish(null)
    }
  })
}

export interface ModelHandle {
  model: LoadedModel
  release: () => void
}

/**
 * Acquire a model template by URL. Resolves null on any failure or when
 * the manifest-declared size exceeds the auto-load guard (unless force).
 * Callers MUST call release() on unmount.
 */
export async function acquireModel(
  url: string,
  opts: { sizeBytes?: number | null; force?: boolean } = {},
): Promise<ModelHandle | null> {
  if (!opts.force && opts.sizeBytes != null && opts.sizeBytes > MAX_AUTO_LOAD_BYTES) {
    return null
  }
  let entry = cache.get(url)
  if (entry?.failed) return null
  if (!entry) {
    entry = {
      promise: startLoad(url),
      model: null,
      refs: 0,
      lastUsed: Date.now(),
      failed: false,
    }
    cache.set(url, entry)
  }
  entry.refs += 1
  entry.lastUsed = Date.now()
  const model = await entry.promise
  if (!model) {
    entry.failed = true
    entry.refs = Math.max(0, entry.refs - 1)
    return null
  }
  entry.model = model
  let released = false
  return {
    model,
    release: () => {
      if (released) return
      released = true
      entry!.refs = Math.max(0, entry!.refs - 1)
      entry!.lastUsed = Date.now()
      evictIdleTemplates()
    },
  }
}

/** Diagnostics for tests/dev: cached template count + failures. */
export function modelCacheStats(): { templates: number; failed: number; refs: number } {
  let failed = 0
  let refs = 0
  for (const e of cache.values()) {
    if (e.failed) failed += 1
    refs += e.refs
  }
  return { templates: cache.size, failed, refs }
}
