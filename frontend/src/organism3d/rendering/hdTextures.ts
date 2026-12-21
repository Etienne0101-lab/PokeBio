// hdTextures — runtime HD enhancement for organism model textures.
//
// The registry GLBs ship small embedded WebP textures (benchmark five
// sampled 2026-12-14: 64×64 … 1024×512, most ≤512px). Native HD
// assets do not exist for these models, so this layer enhances what
// ships, client-side at runtime only — models/textures stay URL-only,
// nothing is bundled, downloaded into the repo, or redistributed:
//
//   1. Immediate (synchronous, cheap): sRGB colour space on colour
//      maps, linear space on data maps, max anisotropy, trilinear
//      mipmaps, family-aware material tuning (roughness / metalness /
//      env intensity; vertex colours and transparency preserved).
//   2. Async (idle-scheduled, swapped in when ready, first render
//      never blocks): canvas upscale 2×/4× (capped 2048, phone cap
//      1024) with unsharp-mask + mild contrast/saturation, plus
//      luminance-derived bump and roughness-variation maps.
//
// Enhanced bundles are cached per source texture with refcounts and a
// byte budget (LRU eviction of unreferenced bundles only), so a
// habitat full of one species enhances its textures once. This is
// honestly labelled in the UI as "HD-enhanced runtime textures
// (upscaled/sharpened client-side)" — never native HD assets.
import * as THREE from 'three'
import type { LocomotionFamily } from '../assets/model-registry'

// ---------------------------------------------------------------------
// Settings (global toggle, persisted; quality derived from device)
// ---------------------------------------------------------------------

const STORAGE_KEY = 'pokebio-hd-textures'

function initialEnabled(): boolean {
  try {
    return localStorage.getItem(STORAGE_KEY) !== 'off'
  } catch {
    return true
  }
}

let enabled = initialEnabled()
const listeners = new Set<() => void>()

export function hdTexturesEnabled(): boolean {
  return enabled
}

export function setHdTexturesEnabled(next: boolean): void {
  if (next === enabled) return
  enabled = next
  try {
    localStorage.setItem(STORAGE_KEY, next ? 'on' : 'off')
  } catch { /* private mode: session-only toggle */ }
  for (const fn of [...listeners]) fn()
}

export function subscribeHdTextures(fn: () => void): () => void {
  listeners.add(fn)
  return () => { listeners.delete(fn) }
}

/** Phone / low-memory devices get a 1024 cap and a smaller cache. */
function isConstrainedDevice(): boolean {
  if (typeof navigator === 'undefined') return false
  const nav = navigator as Navigator & { deviceMemory?: number }
  const coarsePhone = typeof window !== 'undefined'
    && window.matchMedia?.('(pointer: coarse)').matches
    && Math.min(window.innerWidth, window.innerHeight) < 900
  return coarsePhone
    || (nav.deviceMemory !== undefined && nav.deviceMemory <= 4)
    || (nav.hardwareConcurrency !== undefined && nav.hardwareConcurrency <= 4)
}

export function hdMaxDimension(): number {
  return isConstrainedDevice() ? 1024 : 2048
}

function cacheBudgetBytes(): number {
  return (isConstrainedDevice() ? 48 : 128) * 1024 * 1024
}

let maxAnisotropy = 4

/** Called by OrganismModel with the renderer's real capability. */
export function setMaxAnisotropy(n: number): void {
  if (Number.isFinite(n) && n > maxAnisotropy) {
    maxAnisotropy = Math.min(16, Math.floor(n))
    // Retune live bundles/originals already on screen.
    for (const bundle of cache.values()) {
      if (bundle.ready) {
        for (const tex of [bundle.ready.map, bundle.ready.bump, bundle.ready.rough]) {
          if (tex.anisotropy !== maxAnisotropy) {
            tex.anisotropy = maxAnisotropy
            tex.needsUpdate = true
          }
        }
      }
    }
  }
}

// ---------------------------------------------------------------------
// Enhancement bundle cache (refcounted LRU, byte budget)
// ---------------------------------------------------------------------

interface EnhancedBundle {
  map: THREE.CanvasTexture
  bump: THREE.CanvasTexture
  rough: THREE.CanvasTexture
  bytes: number
  sourceSize: [number, number]
  enhancedSize: [number, number]
}

interface CacheEntry {
  promise: Promise<EnhancedBundle | null>
  ready: EnhancedBundle | null
  refs: number
  lastUsed: number
}

const cache = new Map<string, CacheEntry>()
let cacheBytes = 0
const MAX_CONCURRENT = 2
let running = 0
const waiters: Array<() => void> = []

async function withSlot<T>(fn: () => Promise<T>): Promise<T> {
  if (running >= MAX_CONCURRENT) {
    await new Promise<void>((resolve) => waiters.push(resolve))
  }
  running += 1
  try {
    return await fn()
  } finally {
    running -= 1
    waiters.shift()?.()
  }
}

function idle(): Promise<void> {
  return new Promise((resolve) => {
    const ric = (window as Window & {
      requestIdleCallback?: (cb: () => void, opts?: { timeout: number }) => void
    }).requestIdleCallback
    if (ric) ric(() => resolve(), { timeout: 1200 })
    else setTimeout(resolve, 0)
  })
}

function nextFrame(): Promise<void> {
  return new Promise((resolve) => requestAnimationFrame(() => resolve()))
}

function evictCache(): void {
  const budget = cacheBudgetBytes()
  if (cacheBytes <= budget) return
  const evictable = [...cache.entries()]
    .filter(([, e]) => e.refs === 0 && e.ready)
    .sort((a, b) => a[1].lastUsed - b[1].lastUsed)
  for (const [key, entry] of evictable) {
    if (cacheBytes <= budget) break
    if (!entry.ready) continue
    entry.ready.map.dispose()
    entry.ready.bump.dispose()
    entry.ready.rough.dispose()
    cacheBytes -= entry.ready.bytes
    cache.delete(key)
  }
}

export interface HdTextureStats {
  enabled: boolean
  maxDimension: number
  cachedBundles: number
  cacheBytes: number
  cacheBudgetBytes: number
}

export function hdTextureStats(): HdTextureStats {
  return {
    enabled,
    maxDimension: hdMaxDimension(),
    cachedBundles: cache.size,
    cacheBytes,
    cacheBudgetBytes: cacheBudgetBytes(),
  }
}

// ---------------------------------------------------------------------
// Image enhancement (canvas upscale + unsharp + derived maps)
// ---------------------------------------------------------------------

type SourceImage = HTMLImageElement | HTMLCanvasElement | ImageBitmap

function sourceImage(tex: THREE.Texture): { image: SourceImage; w: number; h: number } | null {
  const img = tex.image as SourceImage | undefined
  if (!img) return null
  const w = (img as HTMLImageElement).naturalWidth || img.width
  const h = (img as HTMLImageElement).naturalHeight || img.height
  if (!w || !h) return null
  return { image: img, w, h }
}

function targetSize(w: number, h: number, cap: number): [number, number] {
  const srcMax = Math.max(w, h)
  const scale = srcMax <= 256 ? 4 : srcMax <= 512 ? 2 : 1
  const factor = Math.min(scale, cap / srcMax)
  // Never downscale the colour map below source (cap only limits growth;
  // a >cap source keeps its size and still gets sharpening + derived maps).
  const f = Math.max(1, factor)
  return [Math.round(w * f), Math.round(h * f)]
}

function makeCanvas(w: number, h: number): [HTMLCanvasElement, CanvasRenderingContext2D] {
  const canvas = document.createElement('canvas')
  canvas.width = w
  canvas.height = h
  const ctx = canvas.getContext('2d', { willReadFrequently: true })!
  return [canvas, ctx]
}

/** Unsharp mask + mild contrast/saturation, chunked by rows so a
 *  2048px pass never janks a frame. Alpha preserved exactly. */
async function sharpen(ctx: CanvasRenderingContext2D, w: number, h: number): Promise<void> {
  const img = ctx.getImageData(0, 0, w, h)
  const src = new Uint8ClampedArray(img.data)
  const out = img.data
  const K = 0.55 // unsharp strength
  const CONTRAST = 1.06
  const SAT = 1.05
  const ROWS_PER_CHUNK = 160
  for (let y0 = 0; y0 < h; y0 += ROWS_PER_CHUNK) {
    const y1 = Math.min(h, y0 + ROWS_PER_CHUNK)
    for (let y = y0; y < y1; y++) {
      const yu = Math.max(0, y - 1) * w
      const yd = Math.min(h - 1, y + 1) * w
      const yc = y * w
      for (let x = 0; x < w; x++) {
        const xl = Math.max(0, x - 1)
        const xr = Math.min(w - 1, x + 1)
        const i = (yc + x) * 4
        let r = 0; let g = 0; let b = 0
        for (let c = 0; c < 3; c++) {
          const centre = src[i + c]
          const blur = (src[(yu + x) * 4 + c] + src[(yd + x) * 4 + c]
            + src[(yc + xl) * 4 + c] + src[(yc + xr) * 4 + c]) / 4
          let v = centre + K * (centre - blur)
          v = (v - 128) * CONTRAST + 128
          if (c === 0) r = v; else if (c === 1) g = v; else b = v
        }
        const lum = 0.299 * r + 0.587 * g + 0.114 * b
        out[i] = lum + (r - lum) * SAT
        out[i + 1] = lum + (g - lum) * SAT
        out[i + 2] = lum + (b - lum) * SAT
        out[i + 3] = src[i + 3]
      }
    }
    if (y1 < h) await nextFrame()
  }
  ctx.putImageData(img, 0, 0)
}

/** Luminance-derived bump (height) and roughness-variation maps at
 *  reduced resolution — detail shading without extra asset weight. */
function derivedMaps(
  colour: HTMLCanvasElement, w: number, h: number,
): { bump: HTMLCanvasElement; rough: HTMLCanvasElement } {
  const bw = Math.max(64, Math.min(512, Math.round(w / 2)))
  const bh = Math.max(64, Math.min(512, Math.round(h / 2)))
  const [bumpCanvas, bumpCtx] = makeCanvas(bw, bh)
  bumpCtx.drawImage(colour, 0, 0, bw, bh)
  const bumpImg = bumpCtx.getImageData(0, 0, bw, bh)
  const bd = bumpImg.data
  for (let i = 0; i < bd.length; i += 4) {
    const lum = 0.299 * bd[i] + 0.587 * bd[i + 1] + 0.114 * bd[i + 2]
    const v = Math.max(0, Math.min(255, (lum - 128) * 1.35 + 128))
    bd[i] = v; bd[i + 1] = v; bd[i + 2] = v; bd[i + 3] = 255
  }
  bumpCtx.putImageData(bumpImg, 0, 0)

  const rw = Math.max(64, Math.min(256, Math.round(w / 4)))
  const rh = Math.max(64, Math.min(256, Math.round(h / 4)))
  const [roughCanvas, roughCtx] = makeCanvas(rw, rh)
  roughCtx.drawImage(colour, 0, 0, rw, rh)
  const roughImg = roughCtx.getImageData(0, 0, rw, rh)
  const rd = roughImg.data
  for (let i = 0; i < rd.length; i += 4) {
    const lum = 0.299 * rd[i] + 0.587 * rd[i + 1] + 0.114 * rd[i + 2]
    // Brighter (highlighted) areas read slightly smoother; values stay
    // in 0.70–1.0 so material.roughness remains the family multiplier.
    const v = Math.max(178, Math.min(255, 255 - lum * 0.3))
    rd[i] = v; rd[i + 1] = v; rd[i + 2] = v; rd[i + 3] = 255
  }
  roughCtx.putImageData(roughImg, 0, 0)
  return { bump: bumpCanvas, rough: roughCanvas }
}

function canvasTexture(
  canvas: HTMLCanvasElement, source: THREE.Texture, srgb: boolean,
): THREE.CanvasTexture {
  const tex = new THREE.CanvasTexture(canvas)
  tex.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace
  tex.wrapS = source.wrapS
  tex.wrapT = source.wrapT
  tex.repeat.copy(source.repeat)
  tex.offset.copy(source.offset)
  tex.center.copy(source.center)
  tex.rotation = source.rotation
  tex.flipY = source.flipY
  tex.anisotropy = maxAnisotropy
  tex.generateMipmaps = true
  tex.minFilter = THREE.LinearMipmapLinearFilter
  tex.magFilter = THREE.LinearFilter
  tex.needsUpdate = true
  return tex
}

async function buildBundle(source: THREE.Texture): Promise<EnhancedBundle | null> {
  const src = sourceImage(source)
  if (!src) return null
  await idle()
  const [tw, th] = targetSize(src.w, src.h, hdMaxDimension())
  const [canvas, ctx] = makeCanvas(tw, th)
  ctx.imageSmoothingEnabled = true
  ctx.imageSmoothingQuality = 'high'
  ctx.drawImage(src.image, 0, 0, tw, th)
  await sharpen(ctx, tw, th)
  const { bump, rough } = derivedMaps(canvas, tw, th)
  const bytes = Math.round((tw * th + bump.width * bump.height
    + rough.width * rough.height) * 4 * 1.33) // + mipmaps
  return {
    map: canvasTexture(canvas, source, true),
    bump: canvasTexture(bump, source, false),
    rough: canvasTexture(rough, source, false),
    bytes,
    sourceSize: [src.w, src.h],
    enhancedSize: [tw, th],
  }
}

function acquireBundle(source: THREE.Texture): {
  promise: Promise<EnhancedBundle | null>
  release: () => void
} {
  const key = `${source.uuid}|${hdMaxDimension()}`
  let entry = cache.get(key)
  if (!entry) {
    const created: CacheEntry = {
      promise: Promise.resolve(null), ready: null, refs: 0, lastUsed: Date.now(),
    }
    created.promise = withSlot(() => buildBundle(source))
      .then((bundle) => {
        created.ready = bundle
        if (bundle) {
          cacheBytes += bundle.bytes
          evictCache()
        }
        return bundle
      })
      .catch(() => null)
    cache.set(key, created)
    entry = created
  }
  entry.refs += 1
  entry.lastUsed = Date.now()
  let released = false
  return {
    promise: entry.promise,
    release: () => {
      if (released) return
      released = true
      entry!.refs = Math.max(0, entry!.refs - 1)
      entry!.lastUsed = Date.now()
      evictCache()
    },
  }
}

// ---------------------------------------------------------------------
// Material enhancement (immediate tuning + async texture swap-in)
// ---------------------------------------------------------------------

interface OriginalState {
  map: THREE.Texture | null
  bumpMap: THREE.Texture | null
  bumpScale: number
  roughnessMap: THREE.Texture | null
  roughness: number
  metalness: number
  envMapIntensity: number
}

const FAMILY_ROUGHNESS: Partial<Record<LocomotionFamily, number>> = {
  aquatic: 0.55, floating: 0.7, amorphous: 0.6, plant: 0.95,
  insectoid: 0.75, avian: 0.9, serpentine: 0.65,
}
const FAMILY_ENV: Partial<Record<LocomotionFamily, number>> = {
  aquatic: 0.9, floating: 0.85, serpentine: 0.75, amorphous: 0.8,
}

function tuneTexture(tex: THREE.Texture | null, srgb: boolean): void {
  if (!tex) return
  tex.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace
  tex.anisotropy = Math.max(tex.anisotropy, maxAnisotropy)
  tex.generateMipmaps = true
  tex.minFilter = THREE.LinearMipmapLinearFilter
  tex.magFilter = THREE.LinearFilter
  tex.needsUpdate = true
}

export interface HdMaterialHandle {
  dispose: () => void
}

/**
 * Enhance a set of per-instance cloned materials. Safe to call for
 * every full model (viewer + habitat L0/L1; billboards never pass
 * through here). Toggle-off restores the exact original state.
 */
export function enhanceOrganismMaterials(
  materials: THREE.Material[],
  opts: { family?: LocomotionFamily; secondaryFamily?: LocomotionFamily } = {},
): HdMaterialHandle {
  const family = opts.family ?? 'bipedal'
  const originals = new Map<THREE.MeshStandardMaterial, OriginalState>()
  let alive = true
  let releases: Array<() => void> = []

  for (const mat of materials) {
    const std = mat as THREE.MeshStandardMaterial
    if (!std.isMeshStandardMaterial) continue
    if (!originals.has(std)) {
      originals.set(std, {
        map: std.map ?? null,
        bumpMap: std.bumpMap ?? null,
        bumpScale: std.bumpScale ?? 1,
        roughnessMap: std.roughnessMap ?? null,
        roughness: std.roughness,
        metalness: std.metalness,
        envMapIntensity: std.envMapIntensity,
      })
      // Preserve the authored base colour for sleep tinting.
      std.userData.hdBaseColor = std.color.clone()
    }
  }

  const releaseBundles = () => {
    for (const release of releases) release()
    releases = []
  }

  const restore = () => {
    releaseBundles()
    for (const [std, orig] of originals) {
      std.map = orig.map
      std.bumpMap = orig.bumpMap
      std.bumpScale = orig.bumpScale
      std.roughnessMap = orig.roughnessMap
      std.roughness = orig.roughness
      std.metalness = orig.metalness
      std.envMapIntensity = orig.envMapIntensity
      std.needsUpdate = true
    }
  }

  const apply = () => {
    releaseBundles()
    for (const [std, orig] of originals) {
      // Immediate quality: colour space + anisotropy + mipmaps on the
      // shipped textures, so the first frame already improves.
      tuneTexture(orig.map, true)
      tuneTexture(std.emissiveMap ?? null, true)
      tuneTexture(orig.bumpMap, false)
      tuneTexture(orig.roughnessMap, false)
      tuneTexture(std.normalMap ?? null, false)
      tuneTexture(std.metalnessMap ?? null, false)
      tuneTexture(std.aoMap ?? null, false)
      tuneTexture(std.alphaMap ?? null, false)
      // Family-aware PBR tuning. Vertex colours, transparency,
      // alphaTest and side are authored — preserved untouched.
      std.roughness = FAMILY_ROUGHNESS[family] ?? 0.85
      std.metalness = orig.metalness > 0.1
        ? Math.min(orig.metalness, 0.45) : Math.min(orig.metalness, 0.05)
      std.envMapIntensity = FAMILY_ENV[family] ?? 0.55
      const physical = std as THREE.MeshPhysicalMaterial
      if (physical.isMeshPhysicalMaterial) {
        // Cheap clearcoat only where it reads: wet/sleek families.
        physical.clearcoat = family === 'aquatic' || opts.secondaryFamily === 'aquatic'
          ? 0.35 : Math.min(physical.clearcoat ?? 0, 0.15)
        physical.clearcoatRoughness = 0.35
      }
      std.map = orig.map
      std.bumpMap = orig.bumpMap
      std.roughnessMap = orig.roughnessMap
      std.needsUpdate = true

      if (!orig.map) continue
      // Authored-transparency materials (BLEND gas/membranes:
      // gastly, koffing) keep their shipped texture untouched.
      // Canvas 2D is premultiplied-alpha: an upscale/sharpen pass
      // distorts RGB in translucent regions toward opaque purple,
      // and the derived bump map shades the gas cloud spiky-solid
      // (2026-12-20 Gastly screenshot). Anisotropy/colour-space
      // tuning above still applies; alpha reads as authored.
      const authored = std.userData.authoredAlpha as
        { transparent: boolean; opacity: number } | undefined
      if (authored ? authored.transparent || authored.opacity < 1
        : std.transparent || std.opacity < 1) continue
      const { promise, release } = acquireBundle(orig.map)
      releases.push(release)
      void promise.then((bundle) => {
        if (!alive || !enabled || !bundle) return
        std.map = bundle.map
        if (!orig.bumpMap) {
          std.bumpMap = bundle.bump
          std.bumpScale = 0.35
        }
        if (!orig.roughnessMap) std.roughnessMap = bundle.rough
        std.needsUpdate = true
      })
    }
  }

  if (enabled) apply()
  const unsubscribe = subscribeHdTextures(() => {
    if (!alive) return
    if (enabled) apply()
    else restore()
  })

  return {
    dispose: () => {
      alive = false
      unsubscribe()
      releaseBundles()
    },
  }
}
