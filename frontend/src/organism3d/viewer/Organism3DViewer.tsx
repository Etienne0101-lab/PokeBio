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
  useEffect, useMemo, useRef, useState,
} from 'react'
import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { OrganismModel, type OrganismDrive } from '../rendering/OrganismModel'
import {
  displayHeightM, fetchManifest, type ModelManifest,
} from '../assets/model-registry'
import {
  mapClipName, type SemanticState,
} from '../animation/AnimationController'
import { api } from '../../lib/api'
import { GEN1_SPECIES, dexOf } from '../../lib/species'
import {
  normalizeOrganismSocial, normalizeRepertoire, pretty,
  type OrganismSocial, type RepertoireSignal,
} from '../../lib/social'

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

function Controls({ autoRotate, targetY }: { autoRotate: boolean; targetY: number }) {
  const camera = useThree((s) => s.camera)
  const gl = useThree((s) => s.gl)
  const controls = useMemo(() => {
    const c = new OrbitControls(camera, gl.domElement)
    c.enableDamping = true
    c.dampingFactor = 0.08
    c.minDistance = 2.5
    c.maxDistance = 30
    c.maxPolarAngle = Math.PI * 0.55
    return c
  }, [camera, gl])
  useEffect(() => () => controls.dispose(), [controls])
  useEffect(() => {
    controls.autoRotate = autoRotate
    controls.autoRotateSpeed = 1.6
    controls.target.set(0, targetY, 0)
  }, [controls, autoRotate, targetY])
  useFrame(() => controls.update())
  return null
}

/** In-place locomotion demo: walk/run/swim/fly circle the disc,
 *  heading tangent; flyers hover, swimmers bob, climbers rise. */
function Rig({ drive, action, family, speed }: {
  drive: OrganismDrive
  action: SemanticState
  family: string
  speed: number
}) {
  const angle = useRef(0)
  useFrame((_, dt) => {
    const step = Math.min(dt, 0.05) * speed
    const moving = action === 'walk' || action === 'run'
      || action === 'swim' || action === 'fly' || action === 'escape'
    const radius = moving ? 2.6 : 0
    const omega = action === 'run' ? 0.9 : action === 'fly' ? 0.7 : 0.45
    if (moving) angle.current += omega * step
    const a = angle.current
    const t = performance.now() / 1000
    drive.position = [Math.cos(a) * radius, 0, Math.sin(a) * radius]
    drive.heading = moving ? -a : Math.sin(t * 0.3) * 0.4
    drive.velocity = action === 'run' ? 4.5 : moving ? 1.8 : 0
    drive.semanticState = action
    drive.flightHeight =
      family === 'avian' || family === 'floating' || action === 'fly'
        ? 1.6 + Math.sin(t * 1.4) * 0.25
        : family === 'aquatic' || action === 'swim'
          ? 0.35 + Math.sin(t * 1.8) * 0.12
          : action === 'climb'
            ? 0.8 + Math.abs(Math.sin(t * 0.7)) * 1.2
            : 0
  }, -1)
  return null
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

  const family = manifest?.locomotion_family ?? 'bipedal'
  const displayH = manifest ? displayHeightM(manifest) : 2.2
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
        <span className="ml-auto flex gap-1.5">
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
        style={{ touchAction: 'none' }}>
        <Canvas
          dpr={[1, 1.75]}
          frameloop={visible ? 'always' : 'never'}
          camera={{ position: [displayH * 2.4, displayH * 1.3, displayH * 2.8], fov: 42 }}
          gl={{ antialias: true, powerPreference: 'low-power' }}
        >
          <ambientLight intensity={night ? 0.35 : 0.85} />
          <directionalLight
            position={[6, 10, 4]}
            intensity={night ? 0.5 : 1.6}
            color={night ? '#9fb4dd' : '#fff4e0'} />
          <pointLight position={[-6, 4, -4]}
            intensity={night ? 0.7 : 0.35} color={night ? '#7aa2ff' : '#cfe8ff'} />
          {/* Ground disc + soft shadow catcher */}
          <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.02, 0]}>
            <circleGeometry args={[4.6, 40]} />
            <meshStandardMaterial color={night ? '#1c2b3a' : '#2e4a38'} />
          </mesh>
          <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.0, 0]}>
            <ringGeometry args={[4.55, 4.65, 40]} />
            <meshBasicMaterial color={night ? '#3d5a80' : '#57a773'} />
          </mesh>
          <Rig drive={drive} action={semanticState} family={family} speed={speed} />
          <OrganismModel
            key={species}
            species={species}
            drive={drive}
            position={[0, 0, 0]}
            semanticState={semanticState}
            sleepState={semanticState === 'sleep' ? 'asleep' : null}
            playfulness={0.7}
            onSelect={react}
          />
          <Controls autoRotate={autoRotate} targetY={displayH * 0.55} />
        </Canvas>
        {reaction && (
          <div className="pointer-events-none absolute left-1/2 top-3 -translate-x-1/2 rounded-full bg-black/70 px-3 py-1 text-xs font-medium capitalize text-white">
            {species.replace(/-/g, ' ')} {reaction}
          </div>
        )}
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
          : 'Loading 3D model by URL — official-artwork billboard shows until it arrives (and if the CDN is unreachable).'}
      </p>
    </section>
  )
}
