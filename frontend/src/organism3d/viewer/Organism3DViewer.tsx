// Organism3DViewer — reusable interactive 3D organism viewer.
//
// One selected Pokémon (species or live individual) as its real UORIE
// GLB model (URL-only from the registry CDN, never bundled), reusing
// OrganismModel + UCAS animation (shipped clips where present,
// procedural otherwise; artwork billboard fallback labelled).
// Orbit rotate/zoom/pan (touch + mouse), tap-to-react, action bar,
// day/night lighting, auto-rotate, fullscreen expand. Single model,
// pixel-ratio capped, render paused offscreen/hidden, disposed on
// unmount/species change via OrganismModel's own lifecycle.
import {
  useEffect, useMemo, useRef, useState, useSyncExternalStore,
} from 'react'
import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { OrganismModel, type OrganismDrive } from '../rendering/OrganismModel'
import {
  hdMaxDimension, hdTexturesEnabled, setHdTexturesEnabled,
  subscribeHdTextures,
} from '../rendering/hdTextures'
import {
  displayHeightM, fetchManifest, type ModelManifest,
} from '../assets/model-registry'
import {
  mapClipName, type SemanticState,
} from '../animation/AnimationController'
import {
  BENCHMARK_FIVE, BENCHMARK_FOCUS, EXPRESSION_LIBRARY, EXPRESSION_NAMES,
  DEFAULT_FACE_MODE, anatomyProfile, blendExpressions, emotionLabel,
  faceOverlaySuppressed,
  facialControlStrength,
  type ExpressionName, type FaceMode, type RigMap, type UpaasDrive,
} from '../upaas'
import {
  intentToAnimState, STATE_BLEND_S,
} from '../upaas/universal'
import { generateSpeciesManifest } from '../assets/species-manifest'
import { recordMotionSample } from '../telemetry/motionTelemetry'
import { api } from '../../lib/api'
import { GEN1_SPECIES, dexOf } from '../../lib/species'
import {
  normalizeOrganismSocial, normalizeRepertoire, pretty,
  type OrganismSocial, type RepertoireSignal,
} from '../../lib/social'
import {
  biomeForSpecies, fetchCompartments, formatCost, prettyBiome,
  requestCompartment, GENERATION_MINUTES,
  type CompartmentEntry,
} from '../../lib/environmentAssets'
import {
  AmbientParticles, ContactShadow, MeshedGround, PanoramaSky,
  biomeEnv, groundHeightAt, groundNormalAt,
} from './viewerEnvironment'
import { framingFor, locomotionRadius } from './framing'

export interface Organism3DViewerProps {
  species: string
  /** Live individual id — shows emotion/personality/relationship chips. */
  individualId?: string
  /** Page-driven behaviour context (e.g. Behavior Studio rule click). */
  contextState?: SemanticState | null
  /** Built-in 151 search/select (pages without their own picker). */
  showSpeciesPicker?: boolean
  onSpeciesChange?: (species: string) => void
  compact?: boolean
  title?: string
}

type ActionId = 'idle' | 'walk' | 'run' | 'feed' | 'sleep' | 'play' | 'call'
const ACTIONS: { id: ActionId; label: string; state: SemanticState }[] = [
  { id: 'idle', label: 'Idle', state: 'idle' },
  { id: 'walk', label: 'Walk', state: 'walk' },
  { id: 'run', label: 'Run', state: 'run' },
  { id: 'feed', label: 'Eat', state: 'feed' },
  { id: 'sleep', label: 'Sleep', state: 'sleep' },
  { id: 'play', label: 'Play', state: 'play' },
  { id: 'call', label: 'Call', state: 'greet' },
]
const REACTIONS = [
  'curious — investigates you', 'happy — greets you',
  'playful — bounces', 'startled, then settles',
]

function Controls({ autoRotate, species, displayH, family }: {
  autoRotate: boolean; species: string; displayH: number; family: string
}) {
  const camera = useThree((s) => s.camera)
  const gl = useThree((s) => s.gl)
  const size = useThree((s) => s.size)
  const controls = useMemo(() => {
    const c = new OrbitControls(camera, gl.domElement)
    c.enableDamping = true
    c.dampingFactor = 0.08
    c.maxPolarAngle = Math.PI * 0.55
    return c
  }, [camera, gl])
  useEffect(() => () => controls.dispose(), [controls])
  useEffect(() => {
    controls.autoRotate = autoRotate
    controls.autoRotateSpeed = 1.6
  }, [controls, autoRotate])
  // Refit per species: fit rendered bounds (h+w+d) + margin into the
  // viewport aspect; orbit target at bounds centre. Direction is the
  // canonical 3/4 view; user orbit afterwards is untouched until the
  // next species change.
  const fittedFor = useRef('')
  useEffect(() => {
    const key = `${species}:${displayH.toFixed(2)}:${family}`
    if (fittedFor.current === key) return
    fittedFor.current = key
    const aspect = size.height > 0 ? size.width / size.height : 1.6
    const f = framingFor(species, displayH, family, aspect)
    controls.minDistance = f.minDistance
    controls.maxDistance = f.maxDistance
    controls.target.set(0, f.targetY, 0)
    const dir = { x: 0.55, y: 0.24, z: 0.76 } // lower elevation: wide T-pose models read top-down at 0.34
    const len = Math.hypot(dir.x, dir.y, dir.z)
    camera.position.set(
      (dir.x / len) * f.distance,
      f.targetY + (dir.y / len) * f.distance,
      (dir.z / len) * f.distance)
    camera.lookAt(0, f.targetY, 0)
    controls.update()
  }, [controls, camera, species, displayH, family, size])
  useFrame(() => controls.update())
  return null
}

/** In-place locomotion demo: walk/run/swim/fly circle the disc,
 *  heading tangent; flyers hover, swimmers bob, climbers rise. */
function Rig({ drive, action, family, speed, biome, species, displayH }: {
  drive: OrganismDrive
  action: SemanticState
  family: string
  speed: number
  biome: string
  species: string
  displayH: number
}) {
  const angle = useRef(0)
  const telemetryTimer = useRef(0)
  useFrame((_, dt) => {
    const step = Math.min(dt, 0.05) * speed
    const moving = action === 'walk' || action === 'run'
      || action === 'swim' || action === 'fly' || action === 'escape'
    const radius = moving ? locomotionRadius(displayH) : 0
    const omega = action === 'run' ? 0.9 : action === 'fly' ? 0.7 : 0.45
    if (moving) angle.current += omega * step
    const a = angle.current
    const t = performance.now() / 1000
    const px = Math.cos(a) * radius, pz = Math.sin(a) * radius
    // Feet rest on the meshed ground; same sampler feeds foot IK.
    drive.position = [px, groundHeightAt(biome, px, pz) + 0.02, pz]
    drive.surfaceNormal = groundNormalAt(biome, px, pz)
    drive.terrainHeightAt = (x, z) => groundHeightAt(biome, x, z)
    drive.heading = moving ? -a : Math.sin(t * 0.3) * 0.4
    drive.velocity = action === 'run' ? 4.5 : moving ? 1.8 : 0
    drive.semanticState = action
    drive.flightHeight =
      family === 'floating'
        ? 0.42 + Math.sin(t * 1.4) * 0.07 // small labelled hover only
        : family === 'avian' || action === 'fly'
        ? 1.6 + Math.sin(t * 1.4) * 0.25
        : family === 'aquatic' || action === 'swim'
          ? 0.35 + Math.sin(t * 1.8) * 0.12
          : action === 'climb'
            ? 0.8 + Math.abs(Math.sin(t * 0.7)) * 1.2
            : 0
    // RSI Lane 1 motion telemetry: 4Hz proxy sample, aggregate-only.
    telemetryTimer.current += dt
    if (telemetryTimer.current >= 0.25) {
      telemetryTimer.current = 0
      recordMotionSample({
        species, state: action, family,
        velocity: drive.velocity, flightHeight: drive.flightHeight,
        frameMs: Math.min(250, dt * 1000),
      }, 'viewer')
    }
  }, -1)
  return null
}

/** Reach-demo target orb, following the UPAAS drive channel. */
function ReachOrb({ drive }: { drive: UpaasDrive }) {
  const ref = useRef<{ position: { set: (x: number, y: number, z: number) => void } }>(null)
  useFrame(() => {
    const target = drive.reachTargetLocal
    if (ref.current && target) ref.current.position.set(...target)
  })
  return (
    <mesh ref={ref as never}>
      <sphereGeometry args={[0.14, 16, 16]} />
      <meshStandardMaterial color="#ffb020" emissive="#7a4d00" />
    </mesh>
  )
}

export default function Organism3DViewer(props: Organism3DViewerProps) {
  const {
    individualId, contextState, showSpeciesPicker = false,
    onSpeciesChange, compact = false, title,
  } = props
  const [picked, setPicked] = useState<string | null>(null)
  const species = (picked ?? props.species).toLowerCase()
  const [query, setQuery] = useState('')
  const [action, setAction] = useState<ActionId>('idle')
  const [clipState, setClipState] = useState<SemanticState | null>(null)
  const [reaction, setReaction] = useState<string | null>(null)
  const [speed, setSpeed] = useState(1)
  const [autoRotate, setAutoRotate] = useState(false)
  const [night, setNight] = useState(false)
  const [expanded, setExpanded] = useState(false)
  const [visible, setVisible] = useState(true)
  const [exprA, setExprA] = useState<ExpressionName>('curious')
  const [exprB, setExprB] = useState<ExpressionName>('affectionate')
  const [exprMix, setExprMix] = useState(0.35)
  const [lookAtPointer, setLookAtPointer] = useState(true)
  const [reachDemo, setReachDemo] = useState(false)
  const [showJoints, setShowJoints] = useState(false)
  // Default: the model's own painted/modelled eyes (Tentacruel
  // standard, Stephen 2026-12-21). Overlay modes are explicit
  // expression opt-ins only.
  const [faceMode, setFaceMode] = useState<FaceMode>(DEFAULT_FACE_MODE)
  const [faceIntensity, setFaceIntensity] = useState(0.9)
  const [rig, setRig] = useState<RigMap | null>(null)
  const upaasDrive = useRef<UpaasDrive>({
    expression: EXPRESSION_LIBRARY.curious,
    lookTargetLocal: null, reachTargetLocal: null,
    secondary: 0.85, fidelity: 0,
    onRigMapped: (r) => setRig(r),
  }).current
  const [envMode, setEnvMode] = useState<'panorama' | 'studio'>('panorama')
  const [softPano, setSoftPano] = useState(false)
  const [particles, setParticles] = useState(true)
  const hdTextures = useSyncExternalStore(
    subscribeHdTextures, hdTexturesEnabled, hdTexturesEnabled)
  const [biomePick, setBiomePick] = useState<string | null>(null)
  const [entries, setEntries] = useState<CompartmentEntry[]>([])
  const [panoFailed, setPanoFailed] = useState(false)
  const [genArm, setGenArm] = useState(false)
  const [genMsg, setGenMsg] = useState<string | null>(null)
  const [manifest, setManifest] = useState<ModelManifest | null>(null)
  const [signal, setSignal] = useState<RepertoireSignal | null>(null)
  const [social, setSocial] = useState<OrganismSocial | null>(null)
  const wrapRef = useRef<HTMLDivElement>(null)
  const reactionTimer = useRef<number | undefined>(undefined)
  const drive = useRef<OrganismDrive>({
    position: [0, 0, 0], heading: 0, velocity: 0,
    semanticState: 'idle', flightHeight: 0, energy: 0.85,
  }).current

  // Page context drives the viewer until the user picks an action.
  useEffect(() => {
    if (contextState) { setClipState(contextState); setReaction(null) }
  }, [contextState])
  useEffect(() => { setPicked(null) }, [props.species])
  useEffect(() => { setRig(null) }, [species])
  // UPAAS expression drive: blended library expressions, live.
  const blendedExpression = useMemo(
    () => blendExpressions(
      EXPRESSION_LIBRARY[exprA], EXPRESSION_LIBRARY[exprB], exprMix),
    [exprA, exprB, exprMix])
  useEffect(() => {
    upaasDrive.expression = blendedExpression
  }, [blendedExpression, upaasDrive])
  useEffect(() => {
    upaasDrive.faceMode = faceMode
    upaasDrive.faceIntensity = faceIntensity
  }, [faceMode, faceIntensity, upaasDrive])
  useEffect(() => {
    if (!lookAtPointer) upaasDrive.lookTargetLocal = null
  }, [lookAtPointer, upaasDrive])
  // Reach demo target orbits in front of the organism (local space).
  useEffect(() => {
    if (!reachDemo) { upaasDrive.reachTargetLocal = null; return }
    let raf = 0
    const tick = () => {
      const t = performance.now() / 1000
      upaasDrive.reachTargetLocal = [
        Math.sin(t * 0.9) * 1.2,
        1.2 + Math.sin(t * 1.7) * 0.5,
        1.1,
      ]
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [reachDemo, upaasDrive])
  useEffect(() => {
    let cancelled = false
    setManifest(null); setSignal(null)
    fetchManifest(species).then((m) => { if (!cancelled) setManifest(m) })
      .catch(() => { /* billboard fallback labelled below */ })
    return () => { cancelled = true }
  }, [species])
  useEffect(() => {
    if (!individualId) { setSocial(null); return }
    let cancelled = false
    api.socialOrganism(individualId)
      .then((d: unknown) => {
        if (!cancelled) setSocial(normalizeOrganismSocial(d, individualId))
      })
      .catch(() => { if (!cancelled) setSocial(null) })
    return () => { cancelled = true }
  }, [individualId])

  // Pause rendering offscreen / tab hidden (phone battery + budget).
  useEffect(() => {
    const el = wrapRef.current
    if (!el) return
    const io = new IntersectionObserver(
      ([e]) => setVisible(e.isIntersecting && !document.hidden),
      { threshold: 0.05 })
    io.observe(el)
    const onVis = () => setVisible(!document.hidden)
    document.addEventListener('visibilitychange', onVis)
    return () => { io.disconnect(); document.removeEventListener('visibilitychange', onVis) }
  }, [])
  useEffect(() => () => window.clearTimeout(reactionTimer.current), [])

  const biome = biomePick ?? biomeForSpecies(species)
  const biomeEntry = entries.find((e) => e.biome === biome)
  const grasslandEntry = entries.find((e) => e.biome === 'grassland')
  const ownPano = biomeEntry?.status === 'live'
    ? biomeEntry.panoramaUrl : null
  const panoUrl = ownPano ?? grasslandEntry?.panoramaUrl
    ?? '/api/v1/worldforge/generated/worlds/hw-24dbc464315e/assets/panorama.png'
  const panoIsStandIn = !ownPano
  const env = biomeEnv(biome)
  useEffect(() => {
    let cancelled = false
    fetchCompartments()
      .then((snap) => { if (!cancelled) setEntries(snap.entries) })
      .catch(() => { /* labelled fallback panorama URL above */ })
    return () => { cancelled = true }
  }, [])
  useEffect(() => { setGenArm(false); setGenMsg(null) }, [biome])
  const family = manifest?.locomotion_family ?? 'bipedal'
  const displayH = manifest ? displayHeightM(manifest) : 2.2
  const camFactor = family === 'avian' || family === 'aquatic' ? 1.35 : 1
  const baseState: SemanticState = clipState
    ?? ACTIONS.find((a) => a.id === action)!.state
  // Locomotion-family flavour: walk becomes swim/fly/climb in place.
  const semanticState: SemanticState =
    action === 'walk' && !clipState
      ? family === 'aquatic' ? 'swim'
        : family === 'avian' || family === 'floating' ? 'fly'
          : family === 'insectoid' || family === 'multi-limbed' ? 'climb'
            : 'walk'
      : baseState

  const react = () => {
    const r = REACTIONS[Math.floor(Math.random() * REACTIONS.length)]
    setReaction(r)
    setClipState(r.startsWith('playful') ? 'play'
      : r.startsWith('startled') ? 'react' : 'greet')
    window.clearTimeout(reactionTimer.current)
    reactionTimer.current = window.setTimeout(() => {
      setReaction(null); setClipState(null)
    }, 2600)
  }
  const call = () => {
    setAction('call'); setClipState(null)
    api.communicationRepertoire(species)
      .then((d: unknown) => {
        const list = normalizeRepertoire(d)
        // Live repertoire shape: top-level modalities, no signals list.
        const root = (d ?? {}) as Record<string, unknown>
        const modalities = Array.isArray(root.modalities)
          ? root.modalities.filter((m): m is string => typeof m === 'string')
          : []
        setSignal(list[0] ?? (modalities.length
          ? { signalId: `${species} call`, modalities, raw: root }
          : null))
        if (!list.length && !modalities.length) {
          setReaction('calls — no repertoire recorded yet')
        }
      })
      .catch(() => setReaction('calls — repertoire unavailable offline'))
  }
  const chooseSpecies = (s: string) => {
    setPicked(s); setQuery(''); onSpeciesChange?.(s)
  }
  const filtered = GEN1_SPECIES.filter((s) =>
    !query || s.includes(query.toLowerCase())
    || String(dexOf(s) ?? '').padStart(3, '0') === query.replace(/^#/, '').padStart(3, '0'))
    .slice(0, 24)
  const topEmotion = social
    ? Object.entries(social.emotions).sort((a, b) => b[1] - a[1])[0]
    : undefined
  const topTrait = social
    ? Object.entries(social.disposition).sort((a, b) => b[1] - a[1])[0]
    : undefined

  const btn = (active: boolean) =>
    `rounded px-2.5 py-1.5 text-xs font-medium ${active
      ? 'bg-forest-600 text-white'
      : 'bg-graphite-700 text-gray-200 hover:bg-graphite-600'}`

  return (
    <section ref={wrapRef}
      className="min-w-0 rounded border border-graphite-700 bg-graphite-800 p-3"
      aria-label={title ?? `Interactive 3D viewer: ${species}`}>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold capitalize text-forest-300">
          {title ?? `${species.replace(/-/g, ' ')} — interactive 3D`}
        </h3>
        <span className="text-xs text-gray-500">
          drag to orbit · pinch/scroll to zoom · tap the Pokémon
        </span>
        <span className="ml-auto flex flex-wrap gap-1.5">
          <button type="button" className={btn(envMode === 'panorama')}
            onClick={() => setEnvMode(
              envMode === 'panorama' ? 'studio' : 'panorama')}>
            {envMode === 'panorama' ? 'Panorama' : 'Studio'}
          </button>
          <button type="button" className={btn(autoRotate)}
            onClick={() => setAutoRotate((v) => !v)}>Auto-rotate</button>
          <button type="button" className={btn(night)}
            onClick={() => setNight((v) => !v)}>{night ? 'Day' : 'Night'}</button>
          <button type="button" className={btn(expanded)}
            onClick={() => {
              const el = wrapRef.current
              if (!expanded && el?.requestFullscreen) {
                el.requestFullscreen().catch(() => setExpanded(true))
              } else if (document.fullscreenElement) {
                document.exitFullscreen().catch(() => {})
              }
              setExpanded((v) => !v)
            }}>{expanded ? 'Shrink' : 'Expand'}</button>
        </span>
      </div>

      {showSpeciesPicker && (
        <div className="mb-2">
          <input type="search" value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Select Pokémon (151) — search name or dex #…"
            aria-label="Select Pokémon for 3D viewer"
            className="block w-full min-w-0 rounded bg-graphite-700 px-2 py-1.5 text-sm text-gray-200" />
          {query && (
            <div className="mt-1.5 flex max-h-28 flex-wrap gap-1 overflow-y-auto">
              {filtered.map((s) => (
                <button key={s} type="button" onClick={() => chooseSpecies(s)}
                  className={btn(s === species)}>
                  #{String(dexOf(s) ?? 0).padStart(3, '0')} {s}
                </button>
              ))}
              {filtered.length === 0 && (
                <span className="text-xs text-gray-500">No species match.</span>)}
            </div>
          )}
        </div>
      )}

      <div className={`relative w-full overflow-hidden rounded ${
        expanded ? 'h-[70vh]' : compact ? 'h-64' : 'h-80'} ${
        night ? 'bg-[#0b1026]' : 'bg-[#16241c]'}`}
        style={{ touchAction: 'none' }}
        onPointerMove={(ev) => {
          if (!lookAtPointer) return
          const rect = ev.currentTarget.getBoundingClientRect()
          const nx = ((ev.clientX - rect.left) / rect.width) * 2 - 1
          const ny = ((ev.clientY - rect.top) / rect.height) * 2 - 1
          // Organism-local look target in front of the face.
          upaasDrive.lookTargetLocal = [nx * 3.2, displayH * 0.72 - ny * 1.8, 3.2]
        }}
        onPointerLeave={() => { upaasDrive.lookTargetLocal = null }}>
        <Canvas
          dpr={[1, 1.75]}
          frameloop={visible ? 'always' : 'never'}
          camera={{
            // Wide-span families (avian wingspan ~2x height) frame
            // further out so wings aren't clipped at spawn.
            position: [displayH * 2.4 * camFactor, displayH * 1.3,
              displayH * 2.8 * camFactor],
            fov: 42, near: 0.05, far: 140,
          }}
          gl={{ antialias: true, powerPreference: 'low-power' }}
        >
          {envMode === 'panorama' && !panoFailed && (
            <PanoramaSky url={panoUrl} night={night} soft={softPano}
              onError={() => setPanoFailed(true)} />
          )}
          {envMode === 'panorama' && (
            <fog attach="fog"
              args={[night ? '#1c2a44' : env.fog, 18, 52]} />
          )}
          <ambientLight intensity={night ? 0.35 : 0.85} />
          <directionalLight
            position={[6, 10, 4]}
            intensity={night ? 0.5 : 1.6}
            color={night ? '#9fb4dd' : env.lightTint} />
          <pointLight position={[-6, 4, -4]}
            intensity={night ? 0.7 : 0.35} color={night ? '#7aa2ff' : '#cfe8ff'} />
          {/* Meshed, textured ground (flat stage, biome relief) */}
          <MeshedGround biome={biome} night={night} />
          <mesh rotation={[-Math.PI / 2, 0, 0]}
            position={[0, groundHeightAt(biome, 0, 4.6) + 0.04, 0]}>
            <ringGeometry args={[4.55, 4.65, 48]} />
            <meshBasicMaterial color={night ? '#3d5a80' : '#57a773'}
              transparent opacity={0.55} />
          </mesh>
          {particles && envMode === 'panorama' && (
            <AmbientParticles biome={biome} night={night} />
          )}
          <ContactShadow biome={biome}
            getPosition={() => drive.position} />
          <Rig drive={drive} action={semanticState} family={family}
            speed={speed} biome={biome} species={species} displayH={displayH} />
          {reachDemo && <ReachOrb drive={upaasDrive} />}
          <OrganismModel
            key={species}
            species={species}
            drive={drive}
            upaas={upaasDrive}
            position={[0, 0, 0]}
            semanticState={semanticState}
            sleepState={semanticState === 'sleep' ? 'asleep' : null}
            playfulness={0.7}
            onSelect={react}
          />
          <Controls autoRotate={autoRotate} species={species} displayH={displayH} family={family} />
        </Canvas>
        {envMode === 'panorama' && (
          <div className="pointer-events-none absolute inset-0"
            style={{ background: 'radial-gradient(ellipse at center, transparent 62%, rgba(0,0,0,0.38) 100%)' }} />
        )}
        {reaction && (
          <div className="pointer-events-none absolute left-1/2 top-3 -translate-x-1/2 rounded-full bg-black/70 px-3 py-1 text-xs font-medium capitalize text-white">
            {species.replace(/-/g, ' ')} {reaction}
          </div>
        )}
      </div>

      <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs text-gray-400">
        <span className="font-semibold text-forest-300">Environment</span>
        <select value={biome} aria-label="Viewer biome"
          onChange={(e) => setBiomePick(e.target.value)}
          className="rounded bg-graphite-700 px-1.5 py-1 text-gray-200">
          {(entries.length
            ? entries.map((e) => e.biome)
            : [biome]).map((b) => (
            <option key={b} value={b}>{prettyBiome(b)}</option>
          ))}
        </select>
        {biomePick && (
          <button type="button" className={btn(false)}
            onClick={() => setBiomePick(null)}>
            Species biome
          </button>
        )}
        <button type="button" className={btn(softPano)}
          onClick={() => setSoftPano((v) => !v)}>Soft focus</button>
        <button type="button" className={btn(particles)}
          onClick={() => setParticles((v) => !v)}>Particles</button>
        <button type="button" className={btn(hdTextures)}
          title={`Runtime texture enhancement: shipped low-res model textures upscaled (max ${hdMaxDimension()}px on this device), sharpened, with derived bump/roughness detail — client-side only, not native HD assets`}
          onClick={() => setHdTexturesEnabled(!hdTextures)}>HD textures</button>
        <span className="break-words">
          {envMode === 'studio'
            ? 'Studio backdrop · meshed textured ground'
            : panoFailed
              ? 'Panorama failed to load — gradient backdrop, meshed ground'
              : panoIsStandIn
                ? `HD panorama: grassland stand-in (${prettyBiome(biome)} not generated yet) · meshed ${env.family} ground`
                : `HD panorama: ${prettyBiome(biome)} (generated) · meshed ${env.family} ground`}
        </span>
        {biomeEntry && biomeEntry.status === 'spec_only' && (
          genArm ? (
            <>
              <span className="text-amber-300">
                Generate {prettyBiome(biome)} HD world?
                {' '}{formatCost(biomeEntry.estimatedCostUsd ?? 0.59)},
                ~{GENERATION_MINUTES} min, budget-guarded.
              </span>
              <button type="button" className={btn(true)}
                onClick={() => {
                  setGenArm(false)
                  requestCompartment(biome)
                    .then((e) => setGenMsg(
                      `Generation requested — status ${e?.status ?? 'queued'}. It will appear here when live.`))
                    .catch((err) => setGenMsg(
                      `Request failed: ${String(err).slice(0, 140)}`))
                }}>
                Confirm generate
              </button>
              <button type="button" className={btn(false)}
                onClick={() => setGenArm(false)}>Cancel</button>
            </>
          ) : (
            <button type="button" className={btn(false)}
              onClick={() => setGenArm(true)}>
              Generate panorama for this biome
            </button>
          )
        )}
        {genMsg && <span className="break-words text-electric-300">{genMsg}</span>}
      </div>

      <div className="mt-2 flex flex-wrap items-center gap-1.5">
        {ACTIONS.map((a) => (
          <button key={a.id} type="button"
            className={btn(action === a.id && !clipState)}
            onClick={() => {
              setClipState(null); setReaction(null)
              if (a.id === 'call') call(); else setAction(a.id)
            }}>
            {a.label}
          </button>
        ))}
        <label className="ml-1 flex items-center gap-1 text-xs text-gray-400">
          Speed
          <input type="range" min={0.3} max={2.2} step={0.1} value={speed}
            onChange={(e) => setSpeed(Number(e.target.value))}
            aria-label="Animation speed" className="w-20" />
          {speed.toFixed(1)}×
        </label>
      </div>

      {/* UPAAS expression + articulation controls */}
      <div className="mt-2 rounded bg-graphite-900/60 p-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-xs font-semibold text-forest-300">
            Expression
          </span>
          <span className="rounded-full bg-graphite-700 px-2 py-0.5 text-xs capitalize text-gray-200"
            title={`Universal animation state (blend ${STATE_BLEND_S[intentToAnimState(semanticState)]}s, no snapping)`}>
            {intentToAnimState(semanticState)}
          </span>
          <span className="rounded-full bg-amber-900 px-2 py-0.5 text-xs capitalize text-amber-200">
            {emotionLabel(blendedExpression)}
            {exprMix > 0.05 && exprMix < 0.95
              ? ` (${exprA} + ${exprB})` : ''}
          </span>
          <button type="button" className={btn(lookAtPointer)}
            onClick={() => setLookAtPointer((v) => !v)}>
            Look at pointer
          </button>
          <button type="button" className={btn(reachDemo)}
            onClick={() => setReachDemo((v) => !v)}>
            Reach demo (IK)
          </button>
          <button type="button" className={btn(showJoints)}
            onClick={() => setShowJoints((v) => !v)}>
            Joint inspector
          </button>
        </div>
        <div className="mt-1.5 flex flex-wrap gap-1">
          {EXPRESSION_NAMES.map((name) => (
            <button key={name} type="button"
              className={`${btn(exprA === name)} capitalize`}
              onClick={() => setExprA(name)}>
              {name}
            </button>
          ))}
        </div>
        <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs text-gray-400">
          <span>Blend with</span>
          <select value={exprB} aria-label="Second expression to blend"
            onChange={(e) => setExprB(e.target.value as ExpressionName)}
            className="rounded bg-graphite-700 px-1.5 py-1 capitalize text-gray-200">
            {EXPRESSION_NAMES.map((name) => (
              <option key={name} value={name}>{name}</option>
            ))}
          </select>
          <input type="range" min={0} max={1} step={0.05} value={exprMix}
            onChange={(e) => setExprMix(Number(e.target.value))}
            aria-label="Expression blend amount" className="w-24" />
          <span>{Math.round(exprMix * 100)}%</span>
          <span className="ml-2">Benchmark 5:</span>
          {BENCHMARK_FIVE.map((s) => (
            <button key={s} type="button" title={BENCHMARK_FOCUS[s]}
              className={`${btn(s === species)} capitalize`}
              onClick={() => chooseSpecies(s)}>
              {s}
            </button>
          ))}
        </div>
        <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs text-gray-400">
          <span>Face:</span>
          {(['bones', 'hybrid', 'overlay'] as FaceMode[]).map((m) => (
            <button key={m} type="button" className={`${btn(faceMode === m)} capitalize`}
              title={m === 'bones'
                ? "Model's own painted/modelled eyes + rig jaw/ears/head (default — the tried-and-true standard)"
                : m === 'hybrid'
                  ? 'Expression mode: real-time overlay face + rig jaw/ears/head (opt-in; can misregister on some species)'
                  : 'Expression mode: real-time overlay face only (opt-in)'}
              onClick={() => setFaceMode(m)}>
              {m === 'bones' ? 'Model eyes' : m}
            </button>
          ))}
          <label className="ml-1 flex items-center gap-1">
            Intensity
            <input type="range" min={0} max={1.6} step={0.05}
              value={faceIntensity}
              onChange={(e) => setFaceIntensity(Number(e.target.value))}
              aria-label="Facial expression intensity" className="w-20" />
            <span>{Math.round(faceIntensity * 100)}%</span>
          </label>
          {rig && (
            <span className="text-gray-500">
              rig facial control {Math.round(facialControlStrength(rig) * 100)}%
              {rig.blendshapes.length === 0 ? ' · no blendshapes' : ''}
              {faceOverlaySuppressed(species,
                (rig.byComponent.head ?? []).map((b) => b.name))
                ? ' · overlay suppressed (multi-head species; bone/posture expression only)'
                : ''}
            </span>
          )}
        </div>
        {showJoints && (
          <div className="mt-2 text-xs text-gray-300">
            {manifest && (
              <p className="break-words">
                Anatomy: {pretty(anatomyProfile(manifest).family)} rig ·{' '}
                {anatomyProfile(manifest).modelSupport.articulation} articulation
                {' '}· expects {anatomyProfile(manifest).expectedComponents.join(', ')}
              </p>
            )}
            {(() => {
              const sm = generateSpeciesManifest(species)
              return sm ? (
                <p className="mt-1 break-words text-gray-400">
                  Universal manifest: {sm.anatomy.categories.join(' + ')} ·{' '}
                  {sm.movement.capabilityCount} movement capabilities ·{' '}
                  {sm.movement.states.length} animation states · face{' '}
                  {sm.facial.mode} · physics {sm.physics.groundContact} ·{' '}
                  validation {sm.validation.status}
                  {sm.validation.uncertain.length
                    ? ` (${sm.validation.uncertain.length} uncertainties flagged)`
                    : ''}
                </p>
              ) : null
            })()}
            {rig ? (
              <>
                <p className="mt-1 break-words text-gray-400">{rig.summary}</p>
                {rig.wholeBodyFallback ? (
                  <p className="mt-1 text-amber-300">
                    No anatomical bones mapped — expression is whole-body
                    procedural (posture, squash, breathing), labelled as such.
                  </p>
                ) : (
                  <ul className="mt-1 grid max-h-40 grid-cols-1 gap-x-3 overflow-y-auto sm:grid-cols-2">
                    {rig.bones.map((b, i) => (
                      <li key={`${b.name}-${i}`} className="break-all">
                        <span className="text-forest-300">{b.component}</span>
                        {b.side !== 0 && (b.side < 0 ? ' L' : ' R')}
                        {' · '}{b.name}
                        <span className="text-gray-500">
                          {' '}({b.confidence.toFixed(2)})
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
                {rig.blendshapes.length > 0 && (
                  <p className="mt-1 break-words text-gray-400">
                    Blendshapes: {rig.blendshapes
                      .map((b) => `${b.name} (${b.semantic})`).join(', ')}
                  </p>
                )}
              </>
            ) : (
              <p className="mt-1 text-gray-500">
                Rig mapping runs when the model loads…
              </p>
            )}
          </div>
        )}
      </div>

      {signal && action === 'call' && (
        <p className="mt-2 break-words text-xs text-electric-300">
          Signal: {signal.signalId}
          {signal.modalities.length > 0
            && ` · ${signal.modalities.map(pretty).join(' + ')}`}
          {signal.meaning && ` · “${pretty(signal.meaning)}”`}
          <span className="text-gray-500"> (PUCP repertoire — interpretation, not literal speech)</span>
        </p>
      )}

      {manifest && manifest.animation_clips.length > 0 && (
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          <span className="text-xs text-gray-500">Model clips:</span>
          {manifest.animation_clips.slice(0, 14).map((clip) => {
            const mapped = mapClipName(clip)
            return (
              <button key={clip} type="button" disabled={!mapped}
                title={mapped ? `Play as ${mapped}` : 'No semantic mapping — procedural layer covers it'}
                className={`${btn(clipState !== null && mapped === clipState)} disabled:opacity-40`}
                onClick={() => mapped && setClipState(mapped)}>
                {clip}
              </button>
            )
          })}
        </div>
      )}

      {(social || individualId) && (
        <div className="mt-2 flex flex-wrap gap-1.5 text-xs">
          {individualId && (
            <span className="rounded bg-graphite-700 px-2 py-1 text-gray-300">
              Individual: {individualId}
            </span>)}
          {topEmotion && (
            <span className="rounded bg-amber-900 px-2 py-1 text-amber-200">
              Feeling {pretty(topEmotion[0])} {topEmotion[1].toFixed(2)}
            </span>)}
          {social?.vad.valence !== undefined && (
            <span className="rounded bg-graphite-700 px-2 py-1 text-gray-300">
              Valence {social.vad.valence.toFixed(2)}
            </span>)}
          {topTrait && (
            <span className="rounded bg-electric-900 px-2 py-1 text-electric-200">
              Disposition: {pretty(topTrait[0])} {topTrait[1].toFixed(2)}
            </span>)}
          {social && social.relationships.length > 0 && (
            <span className="rounded bg-graphite-700 px-2 py-1 text-gray-300">
              {social.relationships.length} relationships
            </span>)}
          {social && social.groups.length > 0 && (
            <span className="rounded bg-graphite-700 px-2 py-1 text-gray-300">
              Groups: {social.groups.join(', ')}
            </span>)}
        </div>
      )}

      <p className="mt-2 break-words text-xs text-gray-500">
        {manifest
          ? `${pretty(family)} locomotion · ${manifest.animation_status.replace(/_/g, ' ')}`
            + (manifest.animation_clips.length
              ? ` · ${manifest.animation_clips.length} shipped clips`
              : ' · no shipped clips — UCAS procedural animation')
            + ` · model loaded by URL (${manifest.manifest_origin}), never bundled`
            + (hdTextures
              ? ' · HD-enhanced runtime textures (upscaled/sharpened client-side, not native HD assets)'
              : ' · shipped model textures (HD enhancement off)')
          : 'Loading 3D model by URL — official-artwork billboard shows until it arrives (and if the CDN is unreachable).'}
      </p>
    </section>
  )
}
