// WorldRenderer — Three.js / React Three Fiber habitat renderer.
// Displays the world's RENDER geometry and the simulation-
// authoritative agent state. The renderer never decides behaviour:
// positions come from the sim's render-state DTO.
//
// Environment compartments: the habitat's environment IS the
// generated HD GLB for the selected biome compartment (registry:
// GET /api/v1/environment-assets) — organisms roam on its sampled
// heightfield under the same day/night sky. The procedural terrain
// is only a labelled placeholder while the GLB loads, when the
// compartment has not been generated yet, on load failure, or when
// forced via the toggle. Spec-only compartments are generated
// on demand from here (explicit tap, cost/time shown first; never
// auto-requested) and swap in automatically when they go live.
import {
  useEffect, useMemo, useRef, useState, useSyncExternalStore,
} from 'react'
import { Canvas, useFrame } from '@react-three/fiber'
import * as THREE from 'three'
import { HabitatObjects } from './HabitatObjects'
import { OrganismRenderer } from './OrganismRenderer'
import { NavigationOverlay } from './NavigationOverlay'
import { EnvironmentalEffects } from './EnvironmentalEffects'
import { DayNightSky } from './DayNightSky'
import { livePalette, useDayNight } from '../lib/daynight'
import {
  AutonomousOrganisms, type ExpressiveStats,
} from '../organism3d/bridge/AutonomousOrganisms'
import {
  fetchBackendNavMesh, NAV_SOURCE_LABEL, type NavMeshData,
} from '../organism3d/navigation/navMesh'
import {
  hdTexturesEnabled, setHdTexturesEnabled, subscribeHdTextures,
} from '../organism3d/rendering/hdTextures'
import { CompartmentOverlay, type FlashState } from './CompartmentOverlay'
import { api } from '../lib/api'
import {
  agentEnvironments, biomeColor, comfortColor, diffSnapshots,
  fetchEnvironments, withAgentComfort,
  type AgentEnvironment, type EnvironmentEvent,
  type EnvironmentSnapshot,
} from '../lib/compartments'
import {
  useGlbEnvironment, heightfieldSampler,
} from '../components/worldforge/GlbEnvironment'
import {
  compartmentForWorldBiome, fetchCompartment, fetchCompartments,
  formatCost, IN_PROGRESS, prettyBiome, requestCompartment,
  suggestBiome, GENERATION_MINUTES,
  type CompartmentEntry,
} from '../lib/environmentAssets'
import type { WorldAgentState, WorldData } from './worldTypes'

function Terrain({ world }: { world: WorldData }) {
  const material = useRef<THREE.MeshStandardMaterial>(null)
  // Ground tint follows the fluid day/night palette (moonlit at night,
  // warm at dawn/dusk) without React re-renders.
  useFrame(() => {
    material.current?.color.set(livePalette.groundTint)
  })
  const geometry = useMemo(() => {
    const hf = world.sim_geometry.heightfield
    const n = hf.length || 2
    const size = world.sim_geometry.terrain_size_m || 240
    const geo = new THREE.PlaneGeometry(size, size, n - 1, n - 1)
    const pos = geo.attributes.position as THREE.BufferAttribute
    for (let i = 0; i < pos.count; i++) {
      const x = pos.getX(i)
      const y = pos.getY(i)
      const ix = Math.max(0, Math.min(n - 1, Math.round(((x + size / 2) / size) * (n - 1))))
      const iz = Math.max(0, Math.min(n - 1, Math.round(((y + size / 2) / size) * (n - 1))))
      pos.setZ(i, hf[iz][ix])
    }
    geo.computeVertexNormals()
    return geo
  }, [world])
  return (
    <mesh geometry={geometry} rotation={[-Math.PI / 2, 0, 0]}>
      <meshStandardMaterial ref={material} color="#2e5d33" flatShading />
    </mesh>
  )
}

/** Resource zones mapped onto the HD terrain as ground markers. */
function ResourceZoneMarkers({ world, groundAt }: {
  world: WorldData
  groundAt: (x: number, z: number) => number
}) {
  const zones = (world.sim_geometry.resource_zones ?? []).slice(0, 24)
  return (
    <group>
      {zones.map((zone) => {
        const [x, , z] = zone.center
        const color = /water|pond|lake|river/i.test(zone.resource)
          ? '#42a5f5'
          : /shelter|nest|burrow/i.test(zone.resource) ? '#bcaaa4' : '#8bc34a'
        return (
          <mesh
            key={zone.id}
            position={[x, groundAt(x, z) + 0.15, z]}
            rotation={[-Math.PI / 2, 0, 0]}
          >
            <circleGeometry args={[Math.max(2, zone.radius_m), 24]} />
            <meshBasicMaterial color={color} transparent opacity={0.28} depthWrite={false} />
          </mesh>
        )
      })}
    </group>
  )
}

// Resilience fallback if the registry endpoint is unreachable on an
// older deployment: the one compartment known live today, via the
// same-origin proxy. Labelled in the UI when in use.
const FALLBACK_ENTRIES: CompartmentEntry[] = [{
  biome: 'grassland', name: 'Grassland', status: 'live',
  sceneWebUrl: '/api/v1/worldforge/generated/worlds/hw-24dbc464315e/assets/scene-web.glb',
  sceneUrl: '/api/v1/worldforge/generated/worlds/hw-24dbc464315e/assets/scene.glb',
  panoramaUrl: null, sourceWorldId: 'hw-24dbc464315e',
  estimatedCostUsd: null, jobId: null, message: null,
}]

const POLL_CAP_MS = 20 * 60 * 1000

export function WorldRenderer({ world, agents, showNav = false, selectedId, onSelectAgent, autonomous = false, maxAgents = 40 }: {
  world: WorldData
  agents: WorldAgentState[]
  showNav?: boolean
  selectedId?: string | null
  onSelectAgent?: (id: string) => void
  /** Autonomous client-side movement between sim ticks (organism3d).
   *  Off = previous static billboard behaviour, unchanged. */
  autonomous?: boolean
  /** Autonomous render cap (selected subset size, phone budget). */
  maxAgents?: number
}) {
  const waterLevel = world.sim_geometry.water_level_m
  const precip = Number(world.weather?.precipitation ?? 0.2)
  const terrainSizeM = world.sim_geometry.terrain_size_m || 240
  const [modelsEnabled, setModelsEnabled] = useState(true)
  // UPAAS expressive animation (emotion → body language + LOD).
  const [expressive, setExpressive] = useState(true)
  const [expressiveStats, setExpressiveStats] =
    useState<ExpressiveStats | null>(null)
  const hdTextures = useSyncExternalStore(
    subscribeHdTextures, hdTexturesEnabled, hdTexturesEnabled)
  const setBackendDayNight = useDayNight((s) => s.setBackendDayNight)
  // Backend day/night state, when supplied, drives the shared engine;
  // otherwise the labelled local preview cycle runs.
  useEffect(() => {
    if (world.daynight) setBackendDayNight(world)
  }, [world, setBackendDayNight])

  // --- Environment compartment state ---
  const [entries, setEntries] = useState<CompartmentEntry[]>([])
  const [registryCost, setRegistryCost] = useState<number | null>(null)
  const [registryNote, setRegistryNote] = useState('')
  const [biome, setBiome] = useState<string | null>(null)
  const userPicked = useRef(false)
  const [forceProcedural, setForceProcedural] = useState(false)
  const [requestBusy, setRequestBusy] = useState(false)
  const [requestNote, setRequestNote] = useState('')
  const [armed, setArmed] = useState(false)
  const armTimer = useRef<number | undefined>(undefined)

  const mergeEntry = (next: CompartmentEntry) => {
    setEntries((prev) => {
      const rest = prev.filter((e) => e.biome !== next.biome)
      return [...rest, next].sort((a, b) => a.name.localeCompare(b.name))
    })
  }

  const loadRegistry = async () => {
    try {
      const snap = await fetchCompartments()
      if (!snap.entries.length) throw new Error('empty registry')
      setEntries(snap.entries)
      setRegistryCost(snap.estimatedCostUsd)
      setRegistryNote('')
    } catch {
      setEntries((prev) => (prev.length ? prev : FALLBACK_ENTRIES))
      setRegistryNote(
        'Environment registry unreachable — showing the known live ' +
        'grassland compartment only.')
    }
  }
  useEffect(() => { void loadRegistry() }, [])

  // Default compartment: the world's own biome when its HD scene is
  // live; otherwise the first live compartment, so the habitat opens
  // in the HD environment rather than the procedural placeholder.
  useEffect(() => {
    if (!entries.length || userPicked.current) return
    const mapped = compartmentForWorldBiome(world.biome, entries)
    const mappedEntry = entries.find((e) => e.biome === mapped)
    const firstLive = entries.find((e) => e.status === 'live')
    const next = mappedEntry?.status === 'live'
      ? mappedEntry.biome
      : firstLive?.biome ?? mapped ?? entries[0].biome
    setBiome((prev) => prev ?? next)
  }, [entries, world.biome])

  const entry = entries.find((e) => e.biome === biome) ?? null
  const hdUrl = entry?.sceneWebUrl ?? entry?.sceneUrl ?? null
  const hdEnabled = !forceProcedural && entry?.status === 'live' && !!hdUrl
  const env = useGlbEnvironment(hdUrl, terrainSizeM, hdEnabled)
  // Previous compartment stays mounted while the next loads, so
  // biome switches never flash the placeholder unnecessarily.
  const hdActive = hdEnabled && env.status !== 'error' && !!env.scene
    && !!env.heightfield
  const groundAt = useMemo(
    () => heightfieldSampler(env.heightfield, terrainSizeM),
    [env.heightfield, terrainSizeM])

  // Meshed navigation: backend navmesh when available and sized for
  // this terrain; otherwise the GLB-derived mesh; otherwise the
  // autonomous layer derives one from the heightfield. Source is
  // labelled below the canvas — never silently assumed.
  const [backendMesh, setBackendMesh] = useState<NavMeshData | null>(null)
  const [backendMeshChecked, setBackendMeshChecked] = useState(false)
  useEffect(() => {
    let live = true
    fetchBackendNavMesh().then((mesh) => {
      if (!live) return
      setBackendMeshChecked(true)
      if (mesh) {
        const extent = mesh.cols * mesh.cellSize
        if (extent > terrainSizeM * 0.5 && extent < terrainSizeM * 2) {
          setBackendMesh(mesh)
        }
      }
    })
    return () => { live = false }
  }, [terrainSizeM])
  const navMesh = backendMesh ?? (hdActive ? env.navMesh : null)
  const navSourceLabel = backendMesh
    ? NAV_SOURCE_LABEL.backend
    : hdActive && env.navMesh
      ? NAV_SOURCE_LABEL['client-glb']
        + (backendMeshChecked ? ' (backend navmesh unavailable)' : '')
      : NAV_SOURCE_LABEL['client-heightfield']

  // Effective world: same simulation, ground/resource/entity heights
  // mapped onto the HD mesh. Identity changes only when the HD
  // heightfield does, so autonomous runtimes carry over.
  const effectiveWorld = useMemo<WorldData>(() => {
    if (!hdActive || !env.heightfield) return world
    const lift = (p: [number, number, number]): [number, number, number] =>
      [p[0], groundAt(p[0], p[2]), p[2]]
    return {
      ...world,
      sim_geometry: {
        ...world.sim_geometry,
        heightfield: env.heightfield,
        terrain_resolution: env.heightfield.length,
        resource_zones: (world.sim_geometry.resource_zones ?? []).map(
          (z) => ({ ...z, center: lift(z.center) })),
        collision_volumes: (world.sim_geometry.collision_volumes ?? []).map(
          (c) => ({ ...c, center: lift(c.center) })),
      },
      entities: world.entities.map((e) => ({ ...e, position: lift(e.position) })),
    }
  }, [world, hdActive, env.heightfield, groundAt])

  // Static (non-autonomous) agents sit on the HD ground too.
  const displayAgents = useMemo(() => {
    if (!hdActive || autonomous) return agents
    return agents.map((a) => ({
      ...a,
      position: [a.position[0], groundAt(a.position[0], a.position[2]),
        a.position[2]] as [number, number, number],
    }))
  }, [agents, hdActive, autonomous, groundAt])

  const suggestion = useMemo(
    () => suggestBiome(agents, entries), [agents, entries])

  // --- Live environment compartments (overlay + change feed) ---
  // Environments run in the persistent automation; poll the
  // compartment snapshot + persistent world every 30s while visible
  // and diff successive snapshots so migrations/comfort change are
  // visible as they land (automation advances in 15-min batches).
  const [showCompartments, setShowCompartments] = useState(true)
  const [envSnap, setEnvSnap] = useState<EnvironmentSnapshot | null>(null)
  const [envNote, setEnvNote] = useState('')
  const [envEvents, setEnvEvents] = useState<EnvironmentEvent[]>([])
  const [agentEnv, setAgentEnv] = useState<Map<string, AgentEnvironment>>(
    new Map())
  const prevSnap = useRef<EnvironmentSnapshot | null>(null)
  const flashState = useRef<FlashState>({ flashes: new Map() })
  const eventSeq = useRef(0)

  useEffect(() => {
    if (!showCompartments) return
    let cancelled = false
    const poll = async () => {
      if (cancelled || document.visibilityState === 'hidden') return
      const [envRes, worldRes] = await Promise.allSettled([
        fetchEnvironments(),
        api.getPersistentWorld(terrainSizeM),
      ])
      if (cancelled) return
      const perAgent = worldRes.status === 'fulfilled'
        ? agentEnvironments(worldRes.value)
        : new Map<string, AgentEnvironment>()
      if (perAgent.size) setAgentEnv(perAgent)
      if (envRes.status !== 'fulfilled' || !envRes.value) {
        setEnvNote(
          'Environment compartments unavailable on this backend — ' +
          'overlay hidden, habitat unaffected.')
        return
      }
      setEnvNote('')
      const snap = withAgentComfort(envRes.value, perAgent)
      const prev = prevSnap.current
      if (prev) {
        const diff = diffSnapshots(prev, snap)
        const now = Date.now()
        for (const id of diff.flashIn) {
          flashState.current.flashes.set(id, { at: now, dir: 'in' })
        }
        for (const id of diff.flashOut) {
          flashState.current.flashes.set(id, { at: now, dir: 'out' })
        }
        if (diff.events.length) {
          setEnvEvents((old) => [
            ...diff.events.map((text) => ({
              id: ++eventSeq.current, at: now, text,
            })),
            ...old,
          ].slice(0, 5))
        }
      }
      prevSnap.current = snap
      setEnvSnap(snap)
    }
    void poll()
    const timer = window.setInterval(poll, 30000)
    const onVisible = () => {
      if (document.visibilityState === 'visible') void poll()
    }
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      cancelled = true
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [showCompartments, terrainSizeM])

  const selectedAgent = selectedId
    ? agents.find((a) => a.id === selectedId) ?? null
    : null
  const selectedEnv = selectedAgent
    ? agentEnv.get(selectedAgent.id) ?? {
        compartmentId: selectedAgent.compartment_id ?? null,
        comfort: selectedAgent.env_comfort ?? null,
      }
    : null
  const selectedCell = selectedEnv?.compartmentId
    ? envSnap?.cells.find((c) => c.id === selectedEnv.compartmentId) ?? null
    : null
  const legendBiomes = useMemo(() => {
    if (!envSnap) return []
    const seen = new Map<string, string>()
    for (const c of envSnap.cells) {
      if (!seen.has(c.biome)) seen.set(c.biome, c.biomeName)
    }
    return [...seen.entries()].sort((a, b) => a[1].localeCompare(b[1]))
  }, [envSnap])

  // Poll while the selected compartment generates (requested here or
  // elsewhere): backoff 5s → 60s, capped at ~20 min, then honest
  // "still generating" note. Auto-swaps to HD when it goes live.
  const entryStatus = entry?.status
  useEffect(() => {
    if (!biome || !entryStatus || !IN_PROGRESS.includes(entryStatus)) return
    let cancelled = false
    let delay = 5000
    const started = Date.now()
    let timer: number | undefined
    const poll = async () => {
      if (cancelled) return
      if (Date.now() - started > POLL_CAP_MS) {
        setRequestNote(
          `${prettyBiome(biome)} is still generating after 20 minutes — ` +
          'it will appear here once live; refresh the registry later.')
        return
      }
      try {
        const next = await fetchCompartment(biome)
        if (!cancelled && next) mergeEntry(next)
      } catch { /* transient; keep polling within the cap */ }
      delay = Math.min(60000, delay * 1.6)
      if (!cancelled) timer = window.setTimeout(poll, delay)
    }
    timer = window.setTimeout(poll, delay)
    return () => { cancelled = true; window.clearTimeout(timer) }
  }, [biome, entryStatus])

  async function requestGeneration() {
    if (!entry || requestBusy) return
    if (!armed) {
      // Two-tap confirm: generation spends real GPU credit.
      setArmed(true)
      window.clearTimeout(armTimer.current)
      armTimer.current = window.setTimeout(() => setArmed(false), 10000)
      return
    }
    setArmed(false)
    setRequestBusy(true)
    setRequestNote('')
    try {
      const next = await requestCompartment(entry.biome)
      if (next) {
        mergeEntry({ ...entry, ...next, name: entry.name })
        if (next.status === 'budget_blocked') {
          setRequestNote(next.message
            ?? 'Generation budget blocked — no job was started.')
        } else if (next.status === 'live') {
          setRequestNote(`${entry.name} HD environment is live — loading it now.`)
        } else {
          setRequestNote(
            `${entry.name} generation ${next.status} — about ` +
            `${GENERATION_MINUTES} minutes; it will swap in here ` +
            'automatically when ready. The procedural placeholder ' +
            'stays meanwhile.')
        }
      }
    } catch (e) {
      const msg = String(e)
      setRequestNote(/^(Error: )?(404|405|501)\b/.test(msg)
        ? 'On-demand generation endpoint is not available on this ' +
          'backend deployment yet — no job was started.'
        : `Generation request failed: ${msg.slice(0, 220)}`)
    } finally {
      setRequestBusy(false)
    }
  }

  const cost = entry?.estimatedCostUsd ?? registryCost
  const hdPct = env.progress.total > 0
    ? Math.min(100, Math.round((env.progress.loaded / env.progress.total) * 100))
    : null
  const envLabel = forceProcedural
    ? 'Procedural placeholder (forced)'
    : hdActive
      ? env.status === 'ready'
        ? `HD environment: ${entry?.name} (generated GLB)`
        : `HD environment loading (${entry?.name}${hdPct !== null ? ` ${hdPct}%` : ''}) — previous compartment shown`
      : entry?.status === 'live'
        ? env.status === 'error'
          ? `Procedural placeholder — HD environment unavailable (${entry.name} failed to load)`
          : `Procedural placeholder — HD environment loading (${entry.name}${hdPct !== null ? ` ${hdPct}%` : ''})`
        : entry && IN_PROGRESS.includes(entry.status)
          ? `Procedural placeholder — ${entry.name} HD environment ${entry.status}`
          : entry
            ? `Procedural placeholder — ${entry.name} HD environment not generated yet`
            : 'Procedural placeholder — environment registry loading'

  return (
    <div>
      {/* Compartment selector + on-demand generation */}
      <div className="mb-2 flex flex-wrap items-center gap-2 text-xs">
        <label className="flex items-center gap-1 text-gray-400">
          Environment
          <select
            value={biome ?? ''}
            onChange={(e) => {
              userPicked.current = true
              setBiome(e.target.value)
              setArmed(false)
              setRequestNote('')
            }}
            className="max-w-[180px] rounded bg-graphite-700 px-2 py-1 text-xs text-gray-200"
            aria-label="Environment compartment biome"
          >
            {!entries.length && <option value="">Loading…</option>}
            {entries.map((e) => (
              <option key={e.biome} value={e.biome}>
                {e.name} · {e.status === 'live' ? 'HD live'
                  : e.status === 'spec_only' ? 'not generated'
                    : e.status.replace('_', ' ')}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-1 text-gray-300">
          <input
            type="checkbox"
            checked={!forceProcedural}
            onChange={(e) => setForceProcedural(!e.target.checked)}
          />
          HD environment
        </label>
        <label className="flex items-center gap-1 text-gray-300">
          <input
            type="checkbox"
            checked={showCompartments}
            onChange={(e) => setShowCompartments(e.target.checked)}
          />
          Compartments
        </label>
        {autonomous && (
          <label
            className="flex items-center gap-1 text-gray-300"
            title="UPAAS: OSIA emotion drives posture, gait, gaze and social displays; fidelity L0–L3 by distance/selection. Analytic balance/bump/landing reactions (no per-organism rigid bodies)."
          >
            <input
              type="checkbox"
              checked={expressive}
              onChange={(e) => setExpressive(e.target.checked)}
            />
            Expressive animation (UPAAS)
          </label>
        )}
        <label
          className="flex items-center gap-1 text-gray-300"
          title="HD-enhanced runtime textures: shipped low-res model textures upscaled/sharpened client-side with derived bump/roughness detail (full models L0/L1; billboards unchanged). Not native HD assets."
        >
          <input
            type="checkbox"
            checked={hdTextures}
            onChange={(e) => setHdTexturesEnabled(e.target.checked)}
          />
          HD textures
        </label>
        {entry && (entry.status === 'spec_only' || entry.status === 'failed'
          || entry.status === 'budget_blocked') && (
          <button
            type="button"
            onClick={requestGeneration}
            disabled={requestBusy}
            className={`rounded px-3 py-1 font-semibold text-white disabled:opacity-50 ${armed ? 'bg-amber-600' : 'bg-forest-500'}`}
          >
            {requestBusy
              ? 'Requesting…'
              : armed
                ? `Tap again to confirm — generate ${entry.name} (${formatCost(cost)}, ~${GENERATION_MINUTES} min)`
                : `Generate HD environment (${formatCost(cost)}, ~${GENERATION_MINUTES} min)`}
          </button>
        )}
        {entry && IN_PROGRESS.includes(entry.status) && (
          <span className="text-amber-300">
            {entry.name} HD environment {entry.status}… (~{GENERATION_MINUTES} min total; swaps in automatically)
          </span>
        )}
        {entry?.status === 'live' && env.status === 'error' && !forceProcedural && (
          <button
            type="button"
            onClick={env.retry}
            className="rounded bg-graphite-700 px-3 py-1 font-semibold text-gray-200"
          >
            Retry HD load
          </button>
        )}
        <button
          type="button"
          onClick={() => void loadRegistry()}
          className="rounded bg-graphite-700 px-2 py-1 text-gray-300"
          title="Refresh environment compartment registry"
        >
          Refresh
        </button>
      </div>
      {suggestion && biome && suggestion.biome !== biome && (
        <p className="mb-2 text-xs text-gray-400">
          Suggested for the current population (simple species-niche
          heuristic, {Math.round(suggestion.share * 100)}% match):{' '}
          <button
            type="button"
            className="text-emerald-300 underline"
            onClick={() => {
              userPicked.current = true
              setBiome(suggestion.biome)
              setArmed(false)
              setRequestNote('')
            }}
          >
            {prettyBiome(suggestion.biome)}
          </button>
          {entries.find((e) => e.biome === suggestion.biome)?.status !== 'live'
            ? ' (not generated yet — generation is on request)'
            : ''}
        </p>
      )}
      {registryNote && <p className="mb-2 text-xs text-amber-400">{registryNote}</p>}
      {requestNote && <p className="mb-2 break-words text-xs text-gray-300">{requestNote}</p>}

      <div style={{ position: 'relative' }}>
        <span
          style={{
            position: 'absolute', top: 8, left: 8, zIndex: 2,
            padding: '4px 10px', borderRadius: 999, fontSize: 12,
            border: '1px solid rgba(255,255,255,0.35)',
            background: hdActive ? 'rgba(46,93,51,0.85)' : 'rgba(20,24,32,0.75)',
            color: '#fff', maxWidth: '70%',
          }}
        >
          {envLabel}
        </span>
        <button
          type="button"
          onClick={() => setModelsEnabled((v) => !v)}
          aria-pressed={modelsEnabled}
          title="Toggle 3D organism models (artwork billboards when off or unreachable)"
          style={{
            position: 'absolute', top: 8, right: 8, zIndex: 2,
            padding: '4px 10px', borderRadius: 999, fontSize: 12,
            border: '1px solid rgba(255,255,255,0.35)',
            background: modelsEnabled ? 'rgba(46,93,51,0.85)' : 'rgba(20,24,32,0.75)',
            color: '#fff', cursor: 'pointer',
          }}
        >
          3D models {modelsEnabled ? 'on' : 'off'}
        </button>
        <Canvas camera={{ position: [90, 70, 110], fov: 50 }} style={{ height: 480 }}>
          <DayNightSky radius={170} />
          {hdActive && env.scene ? (
            <>
              <primitive object={env.scene} />
              <ResourceZoneMarkers world={effectiveWorld} groundAt={groundAt} />
            </>
          ) : (
            <>
              <Terrain world={world} />
              <mesh position={[0, waterLevel, 0]} rotation={[-Math.PI / 2, 0, 0]}>
                <planeGeometry args={[240, 240]} />
                <meshStandardMaterial color="#1e88e5" transparent opacity={0.55} />
              </mesh>
              <HabitatObjects entities={world.entities} />
            </>
          )}
          {autonomous
            ? <AutonomousOrganisms world={effectiveWorld} agents={agents} selectedId={selectedId} onSelect={onSelectAgent} modelsEnabled={modelsEnabled} maxAgents={maxAgents} navMesh={navMesh} showNavMesh={showNav} expressive={expressive} onExpressiveStats={setExpressiveStats} />
            : (
              <OrganismRenderer
                agents={displayAgents} selectedId={selectedId} onSelect={onSelectAgent}
                modelsEnabled={modelsEnabled}
              />
            )}
          <NavigationOverlay world={effectiveWorld} visible={showNav} />
          {showCompartments && envSnap && (
            <CompartmentOverlay
              cells={envSnap.cells}
              terrainSizeM={terrainSizeM}
              groundAt={groundAt}
              flashState={flashState}
            />
          )}
          <EnvironmentalEffects precipitation={precip} drought={world.drought_factor} />
        </Canvas>
      </div>

      <p className="mt-2 text-xs text-gray-500">
        Meshed navigation: organisms traverse the 3D environment mesh
        (walk/climb/swim/fly by locomotion, slope-aligned) via{' '}
        {navSourceLabel}
        {navMesh
          ? ` · ${navMesh.cols}×${navMesh.rows} grid · ${navMesh.interactionPoints.length} interaction points`
          : ''}
        {showNav
          ? ' · overlay: green walkable / blue water / red obstacle, markers = interaction points, white line = selected path'
          : ' · enable “Show nav / resource overlay” for the navmesh layer'}
      </p>
      {autonomous && expressiveStats && (
        <p className="mt-1 text-xs text-gray-500">
          Expressive animation (UPAAS): {expressiveStats.source}
          {' · '}fidelity L0 {expressiveStats.counts[0]}
          {' / '}L1 {expressiveStats.counts[1]}
          {' / '}L2 {expressiveStats.counts[2]}
          {' / '}L3 {expressiveStats.counts[3]}
          {' · '}{expressiveStats.osiaOrganisms} with live OSIA emotion
          {' · '}posture/gait/gaze/displays are presentation of sim
          state; balance/bump/landing reactions analytic
        </p>
      )}

      {/* Live compartment legend + change feed */}
      {showCompartments && envNote && (
        <p className="mt-2 text-xs text-amber-400">{envNote}</p>
      )}
      {showCompartments && envSnap && (
        <div className="mt-2 rounded bg-graphite-900 p-2 text-xs text-gray-300">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span className="font-semibold text-emerald-300">
              Environment compartments · live
            </span>
            <span>{envSnap.occupiedCells}/{envSnap.cells.length} occupied</span>
            <span>{envSnap.totalOccupancy} organisms</span>
            {envSnap.meanComfort !== null && (
              <span>
                mean comfort{' '}
                <span style={{ color: comfortColor(envSnap.meanComfort) }}>
                  {envSnap.meanComfort.toFixed(2)}
                </span>
              </span>
            )}
            {envSnap.migrations !== null && (
              <span>{envSnap.migrations} migrations</span>
            )}
            {envSnap.envTick !== null && <span>env tick {envSnap.envTick}</span>}
            {envSnap.worldTick !== null && (
              <span>world tick {envSnap.worldTick}</span>
            )}
            <span className="text-gray-500">
              updates every 30s; automation advances in 15-min batches
            </span>
          </div>
          <div className="mt-1.5 flex flex-wrap gap-x-2.5 gap-y-1">
            {legendBiomes.map(([biome, name]) => (
              <span key={biome} className="flex items-center gap-1">
                <span
                  className="inline-block h-2.5 w-2.5 rounded-sm"
                  style={{ background: biomeColor(biome) }}
                />
                {name}
              </span>
            ))}
          </div>
          <p className="mt-1 text-gray-500">
            Cell labels show biome · occupancy (comfort when reported);
            cell tint blends toward green/amber/red by comfort. Cells
            are flat at sampled centre height over the HD terrain.
          </p>
          {selectedAgent && (selectedCell || selectedEnv?.comfort !== null) && (
            <p className="mt-1.5">
              <span className="font-semibold">{selectedAgent.species}</span>
              {selectedCell && (
                <>
                  {' '}in{' '}
                  <span style={{ color: biomeColor(selectedCell.biome) }}>
                    {selectedCell.biomeName}
                  </span>
                  {' '}({selectedCell.occupancy} there
                  {selectedCell.temperatureC !== null
                    ? `, ${selectedCell.temperatureC.toFixed(0)}°C` : ''})
                </>
              )}
              {selectedEnv?.comfort !== null
                && selectedEnv?.comfort !== undefined && (
                <>
                  {' '}· comfort{' '}
                  <span style={{ color: comfortColor(selectedEnv.comfort) }}>
                    ● {selectedEnv.comfort.toFixed(2)}
                  </span>
                </>
              )}
            </p>
          )}
          {envEvents.length > 0 && (
            <ul className="mt-1.5 space-y-0.5">
              {envEvents.map((e) => (
                <li key={e.id} className="text-emerald-200">
                  {new Date(e.at).toLocaleTimeString()} — {e.text}
                </li>
              ))}
            </ul>
          )}
          <p className="mt-1 text-gray-500">
            Change feed derived from snapshot diffs between polls.
          </p>
        </div>
      )}
    </div>
  )
}
