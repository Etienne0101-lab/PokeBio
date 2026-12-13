// Viewer environment — HD panorama sky + meshed, textured ground
// for the interactive 3D organism viewer.
//
// Panorama: the one generated HD equirectangular panorama that
// exists today (grassland, hw-24dbc464315e) served same-origin via
// the backend proxy; other biomes use it labelled as a stand-in
// until their own generation is requested (two-tap, budget guard)
// — never presented as that biome's own panorama.
//
// Ground: a displaced grid mesh (flattened centre stage, gentle
// biome relief beyond) with a client-generated procedural canvas
// texture per biome family — no external assets. The SAME height
// function displaces the mesh, grounds the organism and feeds
// UPAAS foot-placement IK, so feet rest on the textured surface.
import { useEffect, useMemo, useRef, useState } from 'react'
import { useFrame } from '@react-three/fiber'
import * as THREE from 'three'

export type GroundFamily =
  | 'grass' | 'forest' | 'sand' | 'rock' | 'snow' | 'volcanic'
  | 'shore' | 'cave'

export interface BiomeEnv {
  family: GroundFamily
  /** Ground texture palette [base, speckle, accent]. */
  palette: [string, string, string]
  fog: string
  lightTint: string
  relief: number
  particle: 'pollen' | 'fireflies' | 'snow' | 'embers' | 'spray' | 'none'
  particleColor: string
}

const ENV: Record<string, BiomeEnv> = {
  grassland: { family: 'grass', palette: ['#3f7a3a', '#5da34c', '#c9d66b'], fog: '#bcd9c8', lightTint: '#fff4e0', relief: 0.55, particle: 'pollen', particleColor: '#e8f2b0' },
  temperate_forest: { family: 'forest', palette: ['#2e5230', '#47703c', '#8a6b45'], fog: '#a8c4ae', lightTint: '#eef5d8', relief: 0.7, particle: 'pollen', particleColor: '#d8edb8' },
  tropical_rainforest: { family: 'forest', palette: ['#24512e', '#3d7a3e', '#a8c256'], fog: '#9fc9a8', lightTint: '#e8f7d0', relief: 0.8, particle: 'fireflies', particleColor: '#d8f79a' },
  canopy: { family: 'forest', palette: ['#356b35', '#57934a', '#c2d97a'], fog: '#b8dcbc', lightTint: '#fff8dc', relief: 0.5, particle: 'pollen', particleColor: '#eef2b0' },
  wetland: { family: 'shore', palette: ['#4a6b42', '#6b8a52', '#9db8a0'], fog: '#b4cabd', lightTint: '#eef2e0', relief: 0.35, particle: 'fireflies', particleColor: '#e2f2a0' },
  pond: { family: 'shore', palette: ['#7a8a5c', '#9aa873', '#c2cf9a'], fog: '#bcd4cc', lightTint: '#fff4e0', relief: 0.3, particle: 'pollen', particleColor: '#eef2c0' },
  river: { family: 'shore', palette: ['#6b7f5e', '#8fa377', '#b8c49a'], fog: '#b8d2cc', lightTint: '#fff4e0', relief: 0.45, particle: 'spray', particleColor: '#d8ecf2' },
  coastal: { family: 'sand', palette: ['#cbb98a', '#e0d0a2', '#a8c8c0'], fog: '#c4dde2', lightTint: '#fff6e0', relief: 0.4, particle: 'spray', particleColor: '#eaf6f8' },
  deep_water: { family: 'shore', palette: ['#5c7a7d', '#7d9a9c', '#a8c4c2'], fog: '#a8c8d2', lightTint: '#e8f4f8', relief: 0.3, particle: 'spray', particleColor: '#dcf0f4' },
  desert: { family: 'sand', palette: ['#c9a86b', '#dfc08a', '#a87f4e'], fog: '#e6d3ac', lightTint: '#ffeecf', relief: 0.9, particle: 'pollen', particleColor: '#f2e2b8' },
  rocky_highland: { family: 'rock', palette: ['#6e6a63', '#8a857c', '#a89f8e'], fog: '#c2c8c4', lightTint: '#f4f0e4', relief: 1.1, particle: 'none', particleColor: '#ffffff' },
  tundra: { family: 'snow', palette: ['#dfe8ec', '#f2f6f8', '#b8ccd4'], fog: '#d8e6ec', lightTint: '#eef6fc', relief: 0.5, particle: 'snow', particleColor: '#ffffff' },
  volcanic: { family: 'volcanic', palette: ['#3a3230', '#54423c', '#c25e2e'], fog: '#8a6f63', lightTint: '#ffd9b8', relief: 1.0, particle: 'embers', particleColor: '#ffb060' },
  cave: { family: 'cave', palette: ['#3d3a44', '#575263', '#7a7390'], fog: '#2e2b38', lightTint: '#cfd4f2', relief: 0.8, particle: 'fireflies', particleColor: '#b8c8f2' },
}

export function biomeEnv(biome: string): BiomeEnv {
  return ENV[biome] ?? ENV.grassland
}

/** Deterministic gentle relief; flat stage inside r≈3.4 (the
 *  locomotion circle), rising/falling beyond toward the horizon. */
export function groundHeightAt(biome: string, x: number, z: number): number {
  const { relief } = biomeEnv(biome)
  const r = Math.hypot(x, z)
  const t = THREE.MathUtils.smoothstep(r, 3.4, 16)
  const h =
    Math.sin(x * 0.32 + 1.7) * Math.cos(z * 0.27 - 0.6) * 0.55
    + Math.sin(x * 0.11 - z * 0.14) * 0.8
    + Math.sin((x + z) * 0.55) * 0.18
  // Far rim rises to meet the panorama horizon.
  const rim = THREE.MathUtils.smoothstep(r, 22, 44) * 3.2
  return h * relief * t + rim
}

export function groundNormalAt(
  biome: string, x: number, z: number,
): [number, number, number] {
  const e = 0.35
  const dx = groundHeightAt(biome, x + e, z) - groundHeightAt(biome, x - e, z)
  const dz = groundHeightAt(biome, x, z + e) - groundHeightAt(biome, x, z - e)
  const n = new THREE.Vector3(-dx / (2 * e), 1, -dz / (2 * e)).normalize()
  return [n.x, n.y, n.z]
}

// --- Procedural ground texture (canvas, cached per family) ---

const textureCache = new Map<string, THREE.CanvasTexture>()

function groundTexture(env: BiomeEnv): THREE.CanvasTexture {
  const key = env.family + env.palette.join()
  const hit = textureCache.get(key)
  if (hit) return hit
  const S = 512
  const canvas = document.createElement('canvas')
  canvas.width = S; canvas.height = S
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = env.palette[0]
  ctx.fillRect(0, 0, S, S)
  // Deterministic pseudo-random speckle (seeded, stable per family).
  let seed = [...key].reduce((a, c) => a * 31 + c.charCodeAt(0), 7) >>> 0
  const rand = () => {
    seed = (seed * 1664525 + 1013904223) >>> 0
    return seed / 4294967296
  }
  for (let i = 0; i < 9000; i++) {
    const x = rand() * S, y = rand() * S
    ctx.fillStyle = rand() < 0.72 ? env.palette[1] : env.palette[2]
    ctx.globalAlpha = 0.25 + rand() * 0.55
    if (env.family === 'grass' || env.family === 'forest') {
      // Blade strokes.
      ctx.fillRect(x, y, 1.4, 3 + rand() * 6)
    } else if (env.family === 'rock' || env.family === 'cave'
      || env.family === 'volcanic') {
      ctx.beginPath()
      ctx.ellipse(x, y, 2 + rand() * 7, 1.5 + rand() * 4, rand() * 3, 0, 7)
      ctx.fill()
    } else {
      ctx.beginPath()
      ctx.arc(x, y, 0.8 + rand() * 2.6, 0, 7)
      ctx.fill()
    }
  }
  // Soft large patches for variation at distance.
  for (let i = 0; i < 46; i++) {
    const x = rand() * S, y = rand() * S, r = 24 + rand() * 70
    const g = ctx.createRadialGradient(x, y, 0, x, y, r)
    g.addColorStop(0, env.palette[1] + '55')
    g.addColorStop(1, env.palette[1] + '00')
    ctx.globalAlpha = 1
    ctx.fillStyle = g
    ctx.fillRect(x - r, y - r, r * 2, r * 2)
  }
  ctx.globalAlpha = 1
  const tex = new THREE.CanvasTexture(canvas)
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping
  tex.repeat.set(14, 14)
  tex.anisotropy = 4
  tex.colorSpace = THREE.SRGBColorSpace
  textureCache.set(key, tex)
  return tex
}

/** Displaced, textured ground mesh; vertex colours darken dips and
 *  lighten rises so relief reads without a normal map. */
export function MeshedGround({ biome, night }: {
  biome: string; night: boolean
}) {
  const env = biomeEnv(biome)
  const geometry = useMemo(() => {
    const SIZE = 92, SEG = 80
    const geo = new THREE.PlaneGeometry(SIZE, SIZE, SEG, SEG)
    geo.rotateX(-Math.PI / 2)
    const pos = geo.attributes.position as THREE.BufferAttribute
    const colors = new Float32Array(pos.count * 3)
    const base = new THREE.Color('#ffffff')
    const dip = new THREE.Color('#9aa88f')
    const rise = new THREE.Color('#ffffff')
    const tmp = new THREE.Color()
    for (let i = 0; i < pos.count; i++) {
      const x = pos.getX(i), z = pos.getZ(i)
      const h = groundHeightAt(biome, x, z)
      pos.setY(i, h)
      const t = THREE.MathUtils.clamp(0.5 + h * 0.55, 0, 1)
      tmp.copy(dip).lerp(rise, t).lerp(base, 0.35)
      colors[i * 3] = tmp.r; colors[i * 3 + 1] = tmp.g
      colors[i * 3 + 2] = tmp.b
    }
    geo.setAttribute('color', new THREE.BufferAttribute(colors, 3))
    geo.computeVertexNormals()
    return geo
  }, [biome])
  useEffect(() => () => geometry.dispose(), [geometry])
  const texture = useMemo(() => groundTexture(env), [env])
  return (
    <mesh geometry={geometry} receiveShadow>
      <meshStandardMaterial
        map={texture}
        vertexColors
        roughness={0.96}
        metalness={0}
        color={night ? '#5a6d84' : '#ffffff'}
      />
    </mesh>
  )
}

// --- Panorama sky sphere ---

const panoCache = new Map<string, THREE.Texture>()

function loadPanorama(url: string, soft: boolean): Promise<THREE.Texture> {
  const key = url + (soft ? '|soft' : '')
  const hit = panoCache.get(key)
  if (hit) return Promise.resolve(hit)
  return new Promise((resolve, reject) => {
    const img = new Image()
    img.crossOrigin = 'anonymous'
    img.onload = () => {
      let source: HTMLImageElement | HTMLCanvasElement = img
      if (soft) {
        // Downscale-then-upscale = cheap depth-of-field softness.
        const c = document.createElement('canvas')
        c.width = 480; c.height = 240
        c.getContext('2d')!.drawImage(img, 0, 0, 480, 240)
        source = c
      }
      const tex = new THREE.Texture(source)
      tex.mapping = THREE.EquirectangularReflectionMapping
      tex.colorSpace = THREE.SRGBColorSpace
      tex.needsUpdate = true
      panoCache.set(key, tex)
      resolve(tex)
    }
    img.onerror = reject
    img.src = url
  })
}

export function PanoramaSky({ url, night, soft, onError }: {
  url: string; night: boolean; soft: boolean; onError?: () => void
}) {
  const [tex, setTex] = useState<THREE.Texture | null>(null)
  useEffect(() => {
    let cancelled = false
    loadPanorama(url, soft)
      .then((t) => { if (!cancelled) setTex(t) })
      .catch(() => { if (!cancelled) onError?.() })
    return () => { cancelled = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [url, soft])
  if (!tex) return null
  return (
    <mesh renderOrder={-10} rotation={[0, Math.PI * 0.75, 0]}>
      <sphereGeometry args={[58, 40, 24]} />
      <meshBasicMaterial
        map={tex}
        side={THREE.BackSide}
        fog={false}
        depthWrite={false}
        color={night ? '#44557a' : '#ffffff'}
      />
    </mesh>
  )
}

// --- Ambient particles (pollen / fireflies / snow / embers) ---

export function AmbientParticles({ biome, night }: {
  biome: string; night: boolean
}) {
  const env = biomeEnv(biome)
  const kind = night && env.particle === 'pollen'
    ? 'fireflies' : env.particle
  const COUNT = 200
  const ref = useRef<THREE.Points>(null)
  const { geometry, seeds } = useMemo(() => {
    const positions = new Float32Array(COUNT * 3)
    const seeds = new Float32Array(COUNT * 2)
    for (let i = 0; i < COUNT; i++) {
      positions[i * 3] = (Math.random() - 0.5) * 26
      positions[i * 3 + 1] = Math.random() * 6 + 0.3
      positions[i * 3 + 2] = (Math.random() - 0.5) * 26
      seeds[i * 2] = Math.random() * Math.PI * 2
      seeds[i * 2 + 1] = 0.4 + Math.random() * 0.9
    }
    const geometry = new THREE.BufferGeometry()
    geometry.setAttribute('position',
      new THREE.BufferAttribute(positions, 3))
    return { geometry, seeds }
  }, [])
  useEffect(() => () => geometry.dispose(), [geometry])
  useFrame((state, dt) => {
    const pts = ref.current
    if (!pts || kind === 'none') return
    const t = state.clock.elapsedTime
    const pos = geometry.attributes.position as THREE.BufferAttribute
    const fall = kind === 'snow' ? -0.55 : kind === 'embers' ? 0.5 : 0.06
    for (let i = 0; i < COUNT; i++) {
      let y = pos.getY(i) + fall * seeds[i * 2 + 1] * Math.min(dt, 0.05)
      if (y < 0.15) y = 6.2
      if (y > 6.6) y = 0.3
      pos.setY(i, y)
      pos.setX(i, pos.getX(i)
        + Math.sin(t * 0.7 + seeds[i * 2]) * 0.0035)
    }
    pos.needsUpdate = true
    const mat = pts.material as THREE.PointsMaterial
    mat.opacity = kind === 'fireflies'
      ? 0.55 + Math.sin(t * 2.2) * 0.35 : 0.65
  })
  if (kind === 'none') return null
  return (
    <points ref={ref} geometry={geometry}>
      <pointsMaterial
        size={kind === 'snow' ? 0.09 : 0.07}
        color={kind === 'fireflies' ? '#e6f79a' : env.particleColor}
        transparent
        opacity={0.65}
        depthWrite={false}
        sizeAttenuation
      />
    </points>
  )
}

/** Soft blob contact shadow that follows the organism over the
 *  meshed ground (models don't cast real shadows). */
export function ContactShadow({ biome, getPosition }: {
  biome: string
  getPosition: () => [number, number, number]
}) {
  const ref = useRef<THREE.Mesh>(null)
  const texture = useMemo(() => {
    const c = document.createElement('canvas')
    c.width = c.height = 128
    const ctx = c.getContext('2d')!
    const g = ctx.createRadialGradient(64, 64, 4, 64, 64, 62)
    g.addColorStop(0, 'rgba(0,0,0,0.5)')
    g.addColorStop(0.65, 'rgba(0,0,0,0.28)')
    g.addColorStop(1, 'rgba(0,0,0,0)')
    ctx.fillStyle = g
    ctx.fillRect(0, 0, 128, 128)
    return new THREE.CanvasTexture(c)
  }, [])
  useFrame(() => {
    const m = ref.current
    if (!m) return
    const [x, y, z] = getPosition()
    m.position.set(x, groundHeightAt(biome, x, z) + 0.03, z)
    const lift = THREE.MathUtils.clamp(y, 0, 3)
    const s = 1.5 + lift * 0.35
    m.scale.set(s, s, 1)
    ;(m.material as THREE.MeshBasicMaterial).opacity =
      0.85 - lift * 0.16
  })
  return (
    <mesh ref={ref} rotation={[-Math.PI / 2, 0, 0]} renderOrder={1}>
      <planeGeometry args={[1.6, 1.6]} />
      <meshBasicMaterial
        map={texture} transparent depthWrite={false} opacity={0.85} />
    </mesh>
  )
}
