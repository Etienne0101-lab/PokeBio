// GLB world viewer for WorldForge-generated (HunyuanWorld) worlds,
// with tandem mode: live simulation organisms inside the generated
// scene.
//
// The worker API sends no CORS headers, so metadata/assets are
// fetched through the backend's same-origin proxy by default
// (/api/v1/worldforge/generated/...); an explicit worker endpoint
// can still be set under "Advanced". Generated GLB scenes are large
// (the first world, hw-24dbc464315e, is ~310 MB), so the 3D scene is
// NEVER auto-downloaded: metadata + panorama load first, and the GLB
// loads only on an explicit button press, with byte progress and
// error/retry. A decimated scene-web.glb is preferred when the
// worker has one (probed with a 1-byte Range GET — upstream HEAD
// returns 405).
//
// Tandem mode overlays autonomous UORIE organisms (the same
// AutonomousOrganisms layer as the Living Forest habitat) inside the
// generated mesh: the mesh is scaled to simulation terrain metres,
// a ground heightfield is sampled from its geometry once on load,
// and organism state comes from the page's simulation run. The
// simulation stays authoritative; the viewer never writes back to
// persistence.
import { useEffect, useMemo, useRef, useState } from 'react'
import { Canvas, useThree } from '@react-three/fiber'
import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { DayNightSky } from '../../visualization/DayNightSky'
import { AutonomousOrganisms } from '../../organism3d/bridge/AutonomousOrganisms'
import type { WorldAgentState, WorldData } from '../../visualization/worldTypes'
import {
  buildTandemWorld, normalizeScene, sampleHeightfield,
} from './generatedWorld'

const API_BASE = import.meta.env.VITE_API_BASE || '/api/v1'
const PROXY_BASE = `${API_BASE}/worldforge/generated`
const DEFAULT_WORLD_ID = 'hw-24dbc464315e'

type AnyObj = Record<string, any>
type GlbState = 'idle' | 'loading' | 'indexing' | 'ready' | 'error'

function joinUrl(base: string, path: string): string {
  if (/^https?:\/\//i.test(path)) return path
  if (path.startsWith('/')) {
    // Absolute path: same-origin (proxy-rewritten) unless the user
    // overrode the endpoint with an absolute worker URL.
    return /^https?:\/\//i.test(base)
      ? `${base.replace(/\/+$/, '')}${path}` : path
  }
  return `${base.replace(/\/+$/, '')}/${path}`
}

function formatBytes(n: number): string {
  if (!Number.isFinite(n) || n <= 0) return '0 MB'
  return `${(n / (1024 * 1024)).toFixed(1)} MB`
}

function Controls({ targetY }: { targetY: number }) {
  const camera = useThree((s) => s.camera)
  const gl = useThree((s) => s.gl)
  useEffect(() => {
    const controls = new OrbitControls(camera, gl.domElement)
    controls.enableDamping = true
    controls.target.set(0, targetY, 0)
    controls.update()
    let raf = 0
    const tick = () => {
      raf = requestAnimationFrame(tick)
      controls.update()
    }
    tick()
    return () => {
      cancelAnimationFrame(raf)
      controls.dispose()
    }
  }, [camera, gl, targetY])
  return null
}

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

export function GlbWorldViewer({ agents = [], simWorld = null,
  selectedId = null, onSelectAgent }: {
  /** Live simulation agents from the page's simulation run. */
  agents?: WorldAgentState[]
  /** Simulation world (terrain size / resource zones for tandem). */
  simWorld?: WorldData | null
  selectedId?: string | null
  onSelectAgent?: (id: string) => void
}) {
  // Blank endpoint = same-origin backend proxy (the fix for the
  // worker's missing CORS headers).
  const [endpoint, setEndpoint] = useState('')
  const [worldId, setWorldId] = useState(DEFAULT_WORLD_ID)
  const [directUrl, setDirectUrl] = useState('')
  const [world, setWorld] = useState<AnyObj | null>(null)
  const [worldBusy, setWorldBusy] = useState(false)
  const [worldError, setWorldError] = useState('')
  const [glbState, setGlbState] = useState<GlbState>('idle')
  const [glbError, setGlbError] = useState('')
  const [progress, setProgress] = useState<{ loaded: number; total: number }>(
    { loaded: 0, total: 0 })
  const [loadedUrl, setLoadedUrl] = useState('')
  const [decimated, setDecimated] = useState<boolean | null>(null)
  const [tandem, setTandem] = useState(true)
  const [sceneObj, setSceneObj] = useState<THREE.Object3D | null>(null)
  const [heightfield, setHeightfield] = useState<number[][] | null>(null)
  const [sceneHeightM, setSceneHeightM] = useState(0)

  const loadSeqRef = useRef(0)
  const sceneRef = useRef<THREE.Object3D | null>(null)

  const base = endpoint.trim().replace(/\/+$/, '') || PROXY_BASE
  const terrainSizeM = simWorld?.sim_geometry.terrain_size_m || 240

  const panoramaPath: string | undefined =
    world?.assets?.panorama || world?.panorama?.image_url
  const meshPath: string | undefined =
    world?.assets?.mesh || world?.scene?.mesh_url
  const panoramaUrl = panoramaPath ? joinUrl(base, panoramaPath) : ''
  const meshUrl = directUrl.trim() || (meshPath ? joinUrl(base, meshPath) : '')

  const tandemWorld = useMemo(
    () => (heightfield
      ? buildTandemWorld(simWorld, heightfield, terrainSizeM) : null),
    [simWorld, heightfield, terrainSizeM])

  useEffect(() => () => {
    loadSeqRef.current += 1
    if (sceneRef.current) disposeObject(sceneRef.current)
    sceneRef.current = null
  }, [])

  async function fetchWorld() {
    setWorldBusy(true)
    setWorldError('')
    try {
      const r = await fetch(
        `${base}/worlds/${encodeURIComponent(worldId.trim())}`)
      if (!r.ok) throw new Error(`${r.status} ${await r.text()}`)
      setWorld(await r.json())
    } catch (e) {
      setWorld(null)
      setWorldError(`Could not fetch world metadata: ${String(e)}`)
    } finally {
      setWorldBusy(false)
    }
  }

  /** Prefer scene-web.glb (decimated) when the worker has one. */
  async function resolveMeshUrl(): Promise<string> {
    if (directUrl.trim() || !meshUrl.includes('/assets/')) {
      setDecimated(null)
      return meshUrl
    }
    const webUrl = meshUrl.replace(/\/assets\/[^/]+$/, '/assets/scene-web.glb')
    if (webUrl === meshUrl) { setDecimated(true); return meshUrl }
    try {
      const r = await fetch(webUrl, { headers: { Range: 'bytes=0-0' } })
      if (r.ok) { setDecimated(true); return webUrl }
    } catch { /* fall through to full scene */ }
    setDecimated(false)
    return meshUrl
  }

  async function loadGlb() {
    if (!meshUrl) return
    const seq = ++loadSeqRef.current
    setGlbState('loading')
    setGlbError('')
    setProgress({ loaded: 0, total: 0 })
    const url = await resolveMeshUrl()
    if (seq !== loadSeqRef.current) return
    setLoadedUrl(url)

    // scene-web.glb requires EXT_meshopt_compression; await decoder WASM.
    await MeshoptDecoder.ready
    if (seq !== loadSeqRef.current) return
    const loader = new GLTFLoader()
    loader.setMeshoptDecoder(MeshoptDecoder)
    loader.load(
      url,
      (gltf) => {
        if (seq !== loadSeqRef.current) {
          disposeObject(gltf.scene)
          return
        }
        if (sceneRef.current) disposeObject(sceneRef.current)
        const { heightM } = normalizeScene(gltf.scene, terrainSizeM)
        sceneRef.current = gltf.scene
        setSceneObj(gltf.scene)
        setSceneHeightM(heightM)
        setHeightfield(null)
        setGlbState('indexing')
        // Sample ground heightfield once (stride-capped CPU pass);
        // defer so the scene paints first.
        setTimeout(() => {
          if (seq !== loadSeqRef.current) return
          try {
            setHeightfield(sampleHeightfield(gltf.scene, terrainSizeM))
          } catch {
            setHeightfield(null)
          }
          setGlbState('ready')
        }, 30)
      },
      (event) => {
        if (seq !== loadSeqRef.current) return
        setProgress({ loaded: event.loaded, total: event.total })
      },
      (err) => {
        if (seq !== loadSeqRef.current) return
        setGlbState('error')
        setGlbError(
          `3D scene failed to load (${String(err)}). The file is very ` +
          'large — check the connection and retry, or open the GLB URL directly.')
      },
    )
  }

  const pct = progress.total > 0
    ? Math.min(100, Math.round((progress.loaded / progress.total) * 100))
    : null
  const aliveAgents = agents.filter((a) => a.alive)

  return (
    <section className="rounded border border-graphite-700 bg-graphite-800 p-4">
      <h2 className="mb-1 text-lg font-semibold text-forest-300">
        Generated world viewer (GLB)
      </h2>
      <p className="mb-3 text-sm text-gray-400">
        HunyuanWorld-generated worlds, fetched through the backend
        proxy. Metadata and the panorama load first; the 3D scene is
        large (the first world is ~310 MB unless a decimated web
        scene exists) and downloads only when you ask for it.
      </p>

      <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
        <label className="block min-w-0 flex-1 text-xs text-gray-400">
          World ID
          <input
            value={worldId}
            onChange={(e) => setWorldId(e.target.value)}
            className="mt-1 block w-full min-w-0 rounded bg-graphite-700 px-2 py-1.5 text-sm text-gray-200"
          />
        </label>
        <button
          onClick={fetchWorld}
          disabled={worldBusy}
          className="rounded bg-forest-500 px-4 py-1.5 text-sm font-semibold text-white disabled:opacity-50"
        >
          {worldBusy ? 'Fetching…' : 'Fetch world'}
        </button>
      </div>

      <details className="mt-3">
        <summary className="cursor-pointer text-xs text-gray-500">
          Advanced: worker endpoint override
        </summary>
        <label className="mt-2 block text-xs text-gray-400">
          Worker endpoint (blank = same-origin backend proxy)
          <input
            value={endpoint}
            onChange={(e) => setEndpoint(e.target.value)}
            placeholder={PROXY_BASE}
            className="mt-1 block w-full min-w-0 rounded bg-graphite-700 px-2 py-1.5 text-sm text-gray-200"
            inputMode="url"
          />
        </label>
        <label className="mt-3 block text-xs text-gray-400">
          …or a direct GLB URL (overrides the world mesh)
          <input
            value={directUrl}
            onChange={(e) => setDirectUrl(e.target.value)}
            placeholder="https://…/scene.glb"
            className="mt-1 block w-full min-w-0 rounded bg-graphite-700 px-2 py-1.5 text-sm text-gray-200"
            inputMode="url"
          />
        </label>
      </details>

      {worldError && <p className="mt-3 break-words text-sm text-red-400">{worldError}</p>}

      {world && (
        <div className="mt-4 space-y-3">
          <p className="break-words text-sm text-gray-300">
            <span className="font-semibold">{String(world.world_id ?? worldId)}</span>
            {world.prompt ? <> — “{String(world.prompt)}”</> : null}
            {world.provider ? (
              <span className="text-gray-500"> · provider: {String(world.provider)}</span>
            ) : null}
          </p>
          {panoramaUrl && (
            <img
              src={panoramaUrl}
              alt={`Panorama for ${String(world.world_id ?? worldId)}`}
              className="max-w-full rounded border border-graphite-700"
              loading="lazy"
            />
          )}
        </div>
      )}

      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button
          onClick={loadGlb}
          disabled={!meshUrl || glbState === 'loading' || glbState === 'indexing'}
          className="rounded bg-electric-500 px-4 py-1.5 text-sm font-semibold text-white disabled:opacity-50"
        >
          {glbState === 'loading'
            ? 'Loading 3D scene…'
            : glbState === 'indexing'
              ? 'Indexing terrain…'
              : glbState === 'ready'
                ? 'Reload 3D scene'
                : glbState === 'error'
                  ? 'Retry loading 3D scene'
                  : 'Load 3D scene (large download)'}
        </button>
        <label className="flex items-center gap-2 text-sm text-gray-300">
          <input
            type="checkbox"
            checked={tandem}
            onChange={(e) => setTandem(e.target.checked)}
          />
          Live simulation in generated world
        </label>
        {!meshUrl && (
          <span className="text-xs text-gray-500">
            Fetch a world (or paste a direct GLB URL) to enable the 3D scene.
          </span>
        )}
      </div>
      {decimated === false && glbState !== 'idle' && (
        <p className="mt-2 text-xs text-amber-400">
          No decimated web scene on the worker yet — loading the full
          ~310 MB scene. Prefer Wi-Fi.
        </p>
      )}
      {decimated === true && glbState !== 'idle' && (
        <p className="mt-2 text-xs text-gray-400">
          Using the decimated web scene (scene-web.glb).
        </p>
      )}
      {tandem && glbState === 'ready' && aliveAgents.length === 0 && (
        <p className="mt-2 text-xs text-gray-400">
          Tandem is on, but no simulation organisms yet — run the Live
          Simulation above and they will appear inside this world.
        </p>
      )}
      {tandem && glbState === 'ready' && aliveAgents.length > 0 && (
        <p className="mt-2 text-xs text-gray-400">
          {aliveAgents.length} simulation organisms living in the
          generated world (nearest 24 as full 3D models, rest
          billboards; simulation remains authoritative).
        </p>
      )}

      {glbState === 'loading' && (
        <div className="mt-3">
          <div className="h-2 w-full overflow-hidden rounded bg-graphite-700">
            <div
              className="h-full bg-electric-400 transition-all"
              style={{ width: pct !== null ? `${pct}%` : '15%' }}
            />
          </div>
          <p className="mt-1 text-xs text-gray-400">
            Downloaded {formatBytes(progress.loaded)}
            {progress.total > 0 ? ` of ${formatBytes(progress.total)} (${pct}%)` : ''}
            {' '}— large worlds take time, especially on mobile data.
          </p>
        </div>
      )}
      {glbState === 'error' && (
        <p className="mt-3 break-words text-sm text-red-400">{glbError}</p>
      )}
      {glbState === 'ready' && (
        <p className="mt-3 break-all text-xs text-gray-500">
          Loaded {loadedUrl} — drag to orbit, scroll/pinch to zoom.
        </p>
      )}

      {sceneObj && (
        <div className="mt-3 w-full max-w-full overflow-hidden rounded border border-graphite-700 bg-graphite-900">
          <Canvas
            camera={{
              position: [terrainSizeM * 0.45, terrainSizeM * 0.35,
                terrainSizeM * 0.45],
              fov: 50, near: 0.5, far: terrainSizeM * 8,
            }}
            style={{ height: 420 }}
            dpr={[1, 2]}
          >
            <DayNightSky radius={terrainSizeM * 0.8} />
            <primitive object={sceneObj} />
            {tandem && tandemWorld && aliveAgents.length > 0 && (
              <AutonomousOrganisms
                world={tandemWorld}
                agents={agents}
                maxAgents={40}
                selectedId={selectedId}
                onSelect={onSelectAgent}
                modelsEnabled
              />
            )}
            <Controls targetY={Math.min(sceneHeightM * 0.25, 20)} />
          </Canvas>
        </div>
      )}
    </section>
  )
}
