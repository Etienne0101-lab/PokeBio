// GLB world viewer for WorldForge-generated (HunyuanWorld) worlds.
//
// The worker API serves world metadata at GET {endpoint}/worlds/{id}
// with RELATIVE asset paths ({assets: {panorama, mesh}}); asset URLs
// are joined against the endpoint base here. Generated GLB scenes are
// large (the first world, hw-24dbc464315e, is ~310 MB), so the 3D
// scene is NEVER auto-downloaded: the panorama and metadata load
// first, and the GLB loads only on an explicit button press, with
// byte progress, an error/retry state, and full disposal on unmount.
import { useEffect, useRef, useState } from 'react'
import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'

const DEFAULT_ENDPOINT =
  'https://ecosparkinnovationsllc--pokebio-worldforge-api.us-east.modal.run'
const DEFAULT_WORLD_ID = 'hw-24dbc464315e'

type AnyObj = Record<string, any>
type GlbState = 'idle' | 'loading' | 'ready' | 'error'

function joinUrl(base: string, path: string): string {
  if (/^https?:\/\//i.test(path)) return path
  return `${base.replace(/\/+$/, '')}/${path.replace(/^\/+/, '')}`
}

function formatBytes(n: number): string {
  if (!Number.isFinite(n) || n <= 0) return '0 MB'
  return `${(n / (1024 * 1024)).toFixed(1)} MB`
}

export function GlbWorldViewer() {
  const [endpoint, setEndpoint] = useState(DEFAULT_ENDPOINT)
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

  const mountRef = useRef<HTMLDivElement | null>(null)
  const cleanupRef = useRef<(() => void) | null>(null)
  const loadSeqRef = useRef(0)

  const panoramaPath: string | undefined =
    world?.assets?.panorama || world?.panorama?.image_url
  const meshPath: string | undefined =
    world?.assets?.mesh || world?.scene?.mesh_url
  const panoramaUrl = panoramaPath ? joinUrl(endpoint, panoramaPath) : ''
  const meshUrl = directUrl.trim() || (meshPath ? joinUrl(endpoint, meshPath) : '')

  // Dispose the three.js scene when the component unmounts.
  useEffect(() => () => {
    loadSeqRef.current += 1
    cleanupRef.current?.()
    cleanupRef.current = null
  }, [])

  async function fetchWorld() {
    setWorldBusy(true)
    setWorldError('')
    try {
      const base = endpoint.trim().replace(/\/+$/, '')
      const r = await fetch(`${base}/worlds/${encodeURIComponent(worldId.trim())}`)
      if (!r.ok) throw new Error(`${r.status} ${await r.text()}`)
      setWorld(await r.json())
    } catch (e) {
      setWorld(null)
      setWorldError(`Could not fetch world metadata: ${String(e)}`)
    } finally {
      setWorldBusy(false)
    }
  }

  function disposeScene() {
    cleanupRef.current?.()
    cleanupRef.current = null
  }

  function loadGlb() {
    if (!meshUrl || !mountRef.current) return
    disposeScene()
    const seq = ++loadSeqRef.current
    setGlbState('loading')
    setGlbError('')
    setProgress({ loaded: 0, total: 0 })
    setLoadedUrl(meshUrl)

    const mount = mountRef.current
    const width = Math.max(mount.clientWidth, 280)
    const height = 420
    const renderer = new THREE.WebGLRenderer({ antialias: true })
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
    renderer.setSize(width, height)
    renderer.domElement.style.maxWidth = '100%'
    renderer.domElement.style.display = 'block'
    mount.replaceChildren(renderer.domElement)

    const scene = new THREE.Scene()
    scene.background = new THREE.Color(0x0d1117)
    const camera = new THREE.PerspectiveCamera(55, width / height, 0.1, 5000)
    camera.position.set(8, 6, 8)

    scene.add(new THREE.HemisphereLight(0xffffff, 0x334433, 1.6))
    const sun = new THREE.DirectionalLight(0xffffff, 2.2)
    sun.position.set(20, 30, 10)
    scene.add(sun)

    const controls = new OrbitControls(camera, renderer.domElement)
    controls.enableDamping = true

    let raf = 0
    const resize = () => {
      const w = Math.max(mount.clientWidth, 280)
      renderer.setSize(w, height)
      camera.aspect = w / height
      camera.updateProjectionMatrix()
    }
    const observer = new ResizeObserver(resize)
    observer.observe(mount)
    const animate = () => {
      raf = requestAnimationFrame(animate)
      controls.update()
      renderer.render(scene, camera)
    }
    animate()

    cleanupRef.current = () => {
      cancelAnimationFrame(raf)
      observer.disconnect()
      controls.dispose()
      scene.traverse((obj) => {
        const mesh = obj as THREE.Mesh
        mesh.geometry?.dispose?.()
        const materials = Array.isArray(mesh.material)
          ? mesh.material : mesh.material ? [mesh.material] : []
        for (const mat of materials) {
          for (const value of Object.values(mat as unknown as Record<string, unknown>)) {
            if (value instanceof THREE.Texture) value.dispose()
          }
          mat.dispose()
        }
      })
      renderer.dispose()
      renderer.domElement.remove()
    }

    new GLTFLoader().load(
      meshUrl,
      (gltf) => {
        if (seq !== loadSeqRef.current) return
        scene.add(gltf.scene)
        // Frame the model: center it and pull the camera back to fit.
        const box = new THREE.Box3().setFromObject(gltf.scene)
        const center = box.getCenter(new THREE.Vector3())
        const size = box.getSize(new THREE.Vector3())
        const radius = Math.max(size.x, size.y, size.z, 1)
        gltf.scene.position.sub(center)
        camera.position.set(radius * 0.9, radius * 0.65, radius * 0.9)
        camera.near = Math.max(radius / 1000, 0.01)
        camera.far = radius * 20
        camera.updateProjectionMatrix()
        controls.target.set(0, 0, 0)
        controls.update()
        setGlbState('ready')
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

  return (
    <section className="rounded border border-graphite-700 bg-graphite-800 p-4">
      <h2 className="mb-1 text-lg font-semibold text-forest-300">
        Generated world viewer (GLB)
      </h2>
      <p className="mb-3 text-sm text-gray-400">
        HunyuanWorld-generated worlds served by the WorldForge worker API.
        Metadata and the panorama load first; the 3D scene is large
        (the first world is ~310 MB) and downloads only when you ask for it.
      </p>

      <div className="flex flex-wrap items-end gap-3">
        <label className="min-w-0 flex-1 text-xs text-gray-400">
          Worker endpoint
          <input
            value={endpoint}
            onChange={(e) => setEndpoint(e.target.value)}
            className="mt-1 w-full min-w-0 rounded bg-graphite-700 px-2 py-1.5 text-sm text-gray-200"
            inputMode="url"
          />
        </label>
        <label className="text-xs text-gray-400">
          World ID
          <input
            value={worldId}
            onChange={(e) => setWorldId(e.target.value)}
            className="mt-1 block w-44 max-w-full rounded bg-graphite-700 px-2 py-1.5 text-sm text-gray-200"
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

      <label className="mt-3 block text-xs text-gray-400">
        …or a direct GLB URL (overrides the world mesh)
        <input
          value={directUrl}
          onChange={(e) => setDirectUrl(e.target.value)}
          placeholder="https://…/scene.glb"
          className="mt-1 w-full min-w-0 rounded bg-graphite-700 px-2 py-1.5 text-sm text-gray-200"
          inputMode="url"
        />
      </label>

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
          disabled={!meshUrl || glbState === 'loading'}
          className="rounded bg-electric-500 px-4 py-1.5 text-sm font-semibold text-white disabled:opacity-50"
        >
          {glbState === 'loading'
            ? 'Loading 3D scene…'
            : glbState === 'ready'
              ? 'Reload 3D scene'
              : glbState === 'error'
                ? 'Retry loading 3D scene'
                : 'Load 3D scene (~310 MB for the first world)'}
        </button>
        {!meshUrl && (
          <span className="text-xs text-gray-500">
            Fetch a world (or paste a direct GLB URL) to enable the 3D scene.
          </span>
        )}
        {meshUrl && glbState === 'idle' && (
          <span className="min-w-0 break-all text-xs text-gray-500">{meshUrl}</span>
        )}
      </div>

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

      <div
        ref={mountRef}
        className="mt-3 w-full max-w-full overflow-hidden rounded border border-graphite-700 bg-graphite-900"
        style={{ minHeight: glbState === 'idle' ? 0 : 420 }}
      />
    </section>
  )
}
