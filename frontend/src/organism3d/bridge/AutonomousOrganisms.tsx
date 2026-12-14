// AutonomousOrganisms — client-side execution layer between sim ticks.
// Backend state is authoritative on each tick (positions/behaviour/
// physiology re-anchor the runtime); between ticks organisms pursue
// goals autonomously: senses → behaviour adapter → navigation/steering
// → movement controller → analytic physics → OrganismModel (nearest-24
// full 3D models via per-frame drive channel; billboards beyond cap).
// Toggleable from WorldRenderer; when off, the previous static
// OrganismRenderer path is used unchanged. Agent cap protects phones.
import { useEffect, useMemo, useRef, useState } from 'react'
import { useFrame, useThree } from '@react-three/fiber'
import * as THREE from 'three'
import type { WorldAgentState, WorldData } from '../../visualization/worldTypes'
import { speciesColor } from '../../visualization/worldTypes'
import { speciesDisplayHeight, useArtworkTexture } from '../../visualization/pokemonArtwork'
import { MAX_FULL_MODELS } from '../../visualization/OrganismRenderer'
import { liveDayNight } from '../../lib/daynight'
import {
  normalizeManifest, normalizeOrganism,
  type ExperienceEvent, type Goal, type ModelManifest, type SemanticAnimState,
  type SimOrganism, type Vec3,
} from './contracts'
import { OrganismModel, type OrganismDrive } from '../rendering/OrganismModel'
import type { SemanticState } from '../animation/AnimationController'
import { fetchManifestIndex } from '../assets/model-registry'
import { BehaviorActionAdapter, type WorldAffordances } from './BehaviorActionAdapter'
import { MovementController } from '../movement/MovementController'
import { PhysicsWorld } from '../physics/PhysicsWorld'
import {
  isTraversable, lineTraversable, navMeshFromHeightfield,
  sampleHeight, sampleNormal, slopeSpeedFactor, traversalProfile,
  NavPathCache, type NavMeshData,
} from '../navigation/navMesh'
import { NavMeshOverlay } from '../navigation/NavMeshOverlay'
import { SpatialHash } from '../navigation/spatialHash'
import { arrive, blend, flee, obstacleAvoidance, separation, wander, type CircleObstacle } from '../navigation/steering'
import { SensoryInterface, type SensedEntity } from '../interaction/SensoryInterface'
import { api } from '../../lib/api'
import { recordMotionSample } from '../telemetry/motionTelemetry'
import {
  SURFACE_GAIT, animationPersonality, surfaceForBiome,
} from '../upaas/universal'
import {
  normalizeCommEvents, normalizeNetwork, normalizeOrganismSocial,
  type NetworkEdge,
} from '../../lib/social'
import {
  assignFidelity, bumpSquash, classifyRelationship, decayImpulse,
  displayForIntent, emotionFromPhysiology, expressionFromState,
  fidelityIntervalS, landingSquash, loadUpaasCore, slopeLeanRoll,
  smoothExpression, NEUTRAL_EXPRESSION,
  type DisplayKind, type EmotionInput, type ExpressionParams,
  type FidelityLevel, type RelationshipContext, type UpaasCore,
} from './expressive'

export interface ExpressiveStats {
  /** Organisms per fidelity level [L0, L1, L2, L3]. */
  counts: [number, number, number, number]
  /** Honest data-source label for the habitat UI. */
  source: string
  /** Organisms with live OSIA emotion (network or detail). */
  osiaOrganisms: number
}

interface Runtime {
  org: SimOrganism
  manifest: ModelManifest
  movement: MovementController
  senses: SensoryInterface
  adapter: BehaviorActionAdapter
  goal: Goal | null
  goalAgeS: number
  path: Vec3[] | null
  senseTimer: number
  wanderHeading: number
  animState: string
  /** Arrived at an interaction point: dwell + behaviour animation
   *  (eat/drink/rest/play) before the experience event fires. */
  dwell: { goal: Goal; until: number } | null
  group: THREE.Group | null
  /** Per-frame drive channel into OrganismModel (M4 wiring). */
  drive: OrganismDrive
  manifestKey: string
  /** UPAAS expressive state (smoothed body-language params). */
  expr: ExpressionParams
  fidelity: FidelityLevel
  /** L2/L3 throttle accumulator. */
  lodTimer: number
  /** Analytic squash impulse (landing/bump), decays per frame. */
  squashImpulse: number
  /** Previous flight altitude for landing detection. */
  prevAltitude: number
  /** Nearest-neighbour tracking for startle detection. */
  nearestPrev: { id: string; dist: number } | null
  /** Expression recompute throttle (L2). */
  exprTimer: number
  /** Gaze/reach targets in organism-local space for UPAAS IK. */
  gazeLocal: Vec3 | null
  reachLocal: Vec3 | null
}

/** Movement-layer semantic states → UCAS animation vocabulary. */
const ANIM_MAP: Record<SemanticAnimState, SemanticState> = {
  idle: 'idle', sleep: 'sleep', walk: 'walk', run: 'run', jump: 'jump',
  swim: 'swim', fly: 'fly', feed: 'feed', drink: 'drink',
  display: 'display', play: 'play', react: 'react', flee: 'escape',
  investigate: 'investigate', perch: 'idle',
}

const GOAL_TTL_S = 14
const SENSE_INTERVAL_S = 0.2 // 5 Hz sensing, staggered per agent

function terrainSampler(world: WorldData): (x: number, z: number) => number {
  const hf = world.sim_geometry.heightfield
  const n = hf.length
  const size = world.sim_geometry.terrain_size_m || 240
  if (!n) return () => 0
  // Bilinear over the heightfield grid (mesh-follow; nearest-cell
  // sampling stair-stepped and clipped on slopes).
  return (x, z) => {
    const fx = Math.max(0, Math.min(n - 1, ((x + size / 2) / size) * (n - 1)))
    const fz = Math.max(0, Math.min(n - 1, ((z + size / 2) / size) * (n - 1)))
    const ix = Math.floor(fx); const iz = Math.floor(fz)
    const jx = Math.min(n - 1, ix + 1); const jz = Math.min(n - 1, iz + 1)
    const tx = fx - ix; const tz = fz - iz
    const top = (hf[iz]?.[ix] ?? 0) * (1 - tx) + (hf[iz]?.[jx] ?? 0) * tx
    const bottom = (hf[jz]?.[ix] ?? 0) * (1 - tx) + (hf[jz]?.[jx] ?? 0) * tx
    return top * (1 - tz) + bottom * tz
  }
}

function buildAffordances(world: WorldData, mesh?: NavMeshData | null): {
  afford: WorldAffordances; obstacles: CircleObstacle[]
} {
  const food: WorldAffordances['food'] = []
  const water: WorldAffordances['water'] = []
  const shelter: WorldAffordances['shelter'] = []
  const perch: WorldAffordances['perch'] = []
  const gathering: NonNullable<WorldAffordances['gathering']> = []
  // Navmesh interaction points (backend or client-derived from the
  // GLB): organisms seek them by need — forage/drink/rest/gather/
  // perch — compartment-tagged where the backend supplies it.
  for (const pt of mesh?.interactionPoints ?? []) {
    const item = { id: pt.id, position: pt.position, compartment: pt.compartment ?? null }
    const t = pt.type.toLowerCase()
    if (/forage|food|berry|fruit|graze/.test(t)) food.push(item)
    else if (/water|drink|pond|river|lake/.test(t)) water.push(item)
    else if (/shelter|rest|nest|burrow|sleep/.test(t)) shelter.push(item)
    else if (/perch|roost/.test(t)) perch.push(item)
    else gathering.push(item)
  }
  for (const zone of world.sim_geometry.resource_zones ?? []) {
    const item = { id: zone.id, position: zone.center }
    if (/food|berry|grass|fruit/i.test(zone.resource)) food.push(item)
    else if (/water|pond|lake|river/i.test(zone.resource)) water.push(item)
    else if (/shelter|nest|burrow/i.test(zone.resource)) shelter.push(item)
  }
  const obstacles: CircleObstacle[] = []
  for (const e of world.entities) {
    const [x, , z] = e.position
    if (e.category === 'tree') {
      obstacles.push({ x, z, radius: 1.6 })
      perch.push({ id: e.object_id, position: [x, e.position[1] + 5, z] })
      shelter.push({ id: e.object_id, position: e.position })
    } else if (e.category === 'rock') obstacles.push({ x, z, radius: 1.8 })
    else if (e.category === 'log') obstacles.push({ x, z, radius: 1.4 })
    else if (e.category === 'burrow') shelter.push({ id: e.object_id, position: e.position })
    else if (e.category === 'flower') food.push({ id: e.object_id, position: e.position })
  }
  for (const c of world.sim_geometry.collision_volumes ?? []) {
    obstacles.push({ x: c.center[0], z: c.center[2], radius: c.radius_m })
  }
  // Water fallback: world centre pond if no water zone declared.
  if (!water.length && world.sim_geometry.water_level_m > -Infinity) {
    water.push({ id: 'water-centre', position: [0, world.sim_geometry.water_level_m, 0] })
  }
  const boundsM = (world.sim_geometry.terrain_size_m || 240) / 2 - 4
  return { afford: { food, water, shelter, perch, gathering, boundsM }, obstacles }
}

function OrganismBillboard({ rt, selected, onSelect }: {
  rt: Runtime; selected: boolean; onSelect?: (id: string) => void
}) {
  const texture = useArtworkTexture(rt.org.species)
  const height = speciesDisplayHeight(rt.org.species)
  const asleep = rt.org.sleepState === 'asleep'
  const opacity = !rt.org.alive ? 0.25 : asleep ? 0.55 : rt.org.sleepState === 'drowsy' ? 0.8 : 1
  return (
    <group ref={(g) => { rt.group = g }} position={rt.org.position}>
      {texture ? (
        <sprite scale={[height, height, 1]} onClick={(e) => { e.stopPropagation(); onSelect?.(rt.org.id) }}>
          <spriteMaterial map={texture} transparent opacity={opacity}
            color={asleep ? '#9fb4dd' : '#ffffff'} depthWrite={false} />
        </sprite>
      ) : (
        <mesh onClick={(e) => { e.stopPropagation(); onSelect?.(rt.org.id) }}>
          <sphereGeometry args={[1.1, 16, 16]} />
          <meshStandardMaterial color={speciesColor(rt.org.species)} transparent opacity={opacity} />
        </mesh>
      )}
      {selected && (
        <mesh><torusGeometry args={[2.2, 0.15, 8, 32]} /><meshStandardMaterial color="#ffffff" /></mesh>
      )}
    </group>
  )
}

export function AutonomousOrganisms({ world, agents, manifests, maxAgents = 40, selectedId, onSelect, onExperience, modelsEnabled = true, navMesh = null, showNavMesh = false, expressive = true, onExpressiveStats }: {
  world: WorldData
  agents: WorldAgentState[]
  /** Optional species → manifest map; when absent the bulk registry
   *  index (GET /api/v1/models) is fetched once and used. Backend
   *  unreachable → inferred/local fallback manifests, scene intact. */
  manifests?: Record<string, unknown>
  maxAgents?: number
  selectedId?: string | null
  onSelect?: (id: string) => void
  onExperience?: (event: ExperienceEvent) => void
  /** 3D models on/off; off = billboards (shared nearest-24 cap). */
  modelsEnabled?: boolean
  /** Meshed-terrain navmesh (backend or client GLB-derived). When
   *  absent, one is derived from the world heightfield + props so
   *  organisms mesh-follow either way. */
  navMesh?: NavMeshData | null
  /** Navmesh debug overlay (walkable/water/obstacle + points +
   *  selected path). Default off. */
  showNavMesh?: boolean
  /** UPAAS expressive animation: OSIA emotion → body language,
   *  social displays, fidelity LOD. Default on; off = neutral
   *  posture + full-rate updates (previous behaviour). */
  expressive?: boolean
  /** Throttled fidelity counts + data-source label for the UI. */
  onExpressiveStats?: (stats: ExpressiveStats) => void
}) {
  const [fetchedManifests, setFetchedManifests] = useState<Record<string, unknown> | null>(null)
  useEffect(() => {
    if (manifests) return
    let live = true
    fetchManifestIndex().then((m) => { if (live && m) setFetchedManifests(m) })
    return () => { live = false }
  }, [manifests])
  const manifestMap = manifests ?? fetchedManifests ?? undefined
  const camera = useThree((s) => s.camera)
  const fullSet = useRef(new Set<string>())
  // Nearest-24 full models, same cap + hysteresis as OrganismRenderer;
  // autonomous agents beyond the cap stay billboards. Selected always full.
  const fullIds = useMemo(() => {
    if (!modelsEnabled) return new Set<string>()
    const cam = camera.position
    const ranked = agents
      .filter((a) => a.alive)
      .map((a) => {
        const d = Math.hypot(a.position[0] - cam.x, a.position[2] - cam.z)
        return { id: a.id, d, rank: fullSet.current.has(a.id) ? d * 0.85 : d }
      })
      .filter((r) => r.d < 170)
      .sort((x, y) => x.rank - y.rank)
    const next = new Set(ranked.slice(0, MAX_FULL_MODELS).map((r) => r.id))
    if (selectedId) next.add(selectedId)
    fullSet.current = next
    return next
    // camera position read at agent-update time by design (as OrganismRenderer)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agents, modelsEnabled, selectedId])
  const { afford, obstacles } = useMemo(
    () => buildAffordances(world, navMesh), [world, navMesh])
  // Effective navmesh: supplied (backend/GLB) or derived here from
  // the heightfield + prop obstacles + water level.
  const mesh = useMemo<NavMeshData>(() => navMesh ?? navMeshFromHeightfield(
    world.sim_geometry.heightfield,
    world.sim_geometry.terrain_size_m || 240,
    world.sim_geometry.water_level_m, obstacles),
  [navMesh, world, obstacles])
  const groundAt = useMemo(
    () => (x: number, z: number) => sampleHeight(mesh, x, z), [mesh])
  const waterY = Number.isFinite(mesh.waterLevel)
    ? mesh.waterLevel : world.sim_geometry.water_level_m
  const physics = useMemo(() => {
    const p = new PhysicsWorld()
    p.setObstacles(obstacles)
    p.groundHeight = groundAt
    p.waterLevelM = waterY
    p.boundsM = afford.boundsM
    return p
  }, [obstacles, groundAt, waterY, afford.boundsM])
  const pathCache = useMemo(() => new NavPathCache(mesh), [mesh])
  const selectedPathRef = useRef<Vec3[]>([])
  const runtimes = useRef(new Map<string, Runtime>())
  const elapsed = useRef(0)
  const telemetryTimer = useRef(0)

  // --- UPAAS expressive layer state ---------------------------------
  // Live OSIA network (valence + dominant emotion + directional
  // relationship edges incl. kinship) polled every 30s while
  // visible; full discrete emotion fetched only for the selected +
  // nearest few organisms (capped, staggered) — the rest derive
  // bounded params from network valence/dominant + physiology.
  // Communication events trigger timed social displays. All
  // presentation-layer: sim state is never written back.
  const socialRef = useRef<{
    nodes: Map<string, { valence?: number; dominant?: string }>
    edges: Map<string, NetworkEdge>
    detail: Map<string, { emotion: EmotionInput; at: number }>
    loaded: boolean
  }>({ nodes: new Map(), edges: new Map(), detail: new Map(), loaded: false })
  const pendingDisplays = useRef(new Map<string, {
    kind: DisplayKind; start: number; until: number; peak: number
  }>())
  const seenCommIds = useRef<Set<string> | null>(null)
  const upaasCore = useRef<UpaasCore | null>(null)
  const statsTimer = useRef(0)
  const selectedIdRef = useRef(selectedId)
  selectedIdRef.current = selectedId
  const expressiveRef = useRef(expressive)
  expressiveRef.current = expressive

  useEffect(() => {
    if (!expressive) return
    let cancelled = false
    loadUpaasCore().then((core) => { if (!cancelled) upaasCore.current = core })
    const poll = async () => {
      if (cancelled || document.visibilityState === 'hidden') return
      const [netRes, commRes] = await Promise.allSettled([
        api.socialNetwork(), api.communicationEvents(30),
      ])
      if (cancelled) return
      if (netRes.status === 'fulfilled' && netRes.value?.enabled !== false) {
        const { nodes, edges } = normalizeNetwork(netRes.value)
        if (nodes.length || edges.length) {
          socialRef.current.nodes = new Map(nodes.map((n) => [n.id, {
            valence: n.valence, dominant: n.dominantEmotion,
          }]))
          socialRef.current.edges = new Map(
            edges.map((e) => [`${e.source}>${e.target}`, e]))
          socialRef.current.loaded = true
        }
      }
      if (commRes.status === 'fulfilled') {
        const events = normalizeCommEvents(commRes.value)
        if (seenCommIds.current === null) {
          // Baseline: history does not replay as live displays.
          seenCommIds.current = new Set(events.map((e) => e.id))
        } else {
          const now = elapsed.current
          for (const ev of events) {
            if (seenCommIds.current.has(ev.id)) continue
            seenCommIds.current.add(ev.id)
            const { sender, receiver } = displayForIntent(
              ev.intentPrimary, ev.urgency ?? 0)
            const peak = 0.55 + Math.min(0.45, (ev.urgency ?? 0.3) * 0.6)
            if (sender !== 'none') {
              pendingDisplays.current.set(ev.senderId, {
                kind: sender, start: now, until: now + 2.8, peak,
              })
            }
            if (receiver !== 'none') {
              for (const rid of ev.receivers) {
                pendingDisplays.current.set(rid, {
                  kind: receiver, start: now + 0.35, until: now + 3.1,
                  peak: peak * 0.85,
                })
              }
            }
          }
          if (seenCommIds.current.size > 400) {
            seenCommIds.current = new Set(events.map((e) => e.id))
          }
        }
      }
      // Full emotion detail for selected + nearest (cap 5, refresh
      // at most every 55s each) — phone/budget friendly.
      const cam = camera.position
      const wanted = [...runtimes.current.values()]
        .sort((a, b) =>
          Math.hypot(a.org.position[0] - cam.x, a.org.position[2] - cam.z)
          - Math.hypot(b.org.position[0] - cam.x, b.org.position[2] - cam.z))
        .slice(0, 4).map((rt) => rt.org.id)
      if (selectedIdRef.current) wanted.unshift(selectedIdRef.current)
      for (const id of [...new Set(wanted)].slice(0, 5)) {
        const cached = socialRef.current.detail.get(id)
        if (cached && Date.now() - cached.at < 55000) continue
        try {
          const payload = await api.socialOrganism(id)
          if (cancelled) return
          const view = normalizeOrganismSocial(payload, id)
          if (view && payload?.enabled !== false) {
            socialRef.current.detail.set(id, {
              at: Date.now(),
              emotion: {
                valence: view.vad.valence ?? 0,
                arousal: view.vad.arousal ?? 0.3,
                dominance: view.vad.dominance ?? 0.5,
                dimensions: view.emotions,
                source: 'osia-detail',
              },
            })
          }
        } catch { /* organism absent from OSIA state — proxy stands */ }
      }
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
    // camera read at poll time by design
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [expressive])

  // Reconcile runtime with authoritative sim state each tick.
  const active = useMemo(() => {
    const alive = agents.filter((a) => a.alive).slice(0, maxAgents)
    const rest = agents.filter((a) => !alive.includes(a))
    const seen = new Set<string>()
    for (const a of alive) {
      seen.add(a.id)
      const org = normalizeOrganism(a)
      const existing = runtimes.current.get(a.id)
      if (existing) {
        // World swapped under us (e.g. procedural placeholder → HD
        // GLB environment): physics/nav were rebuilt, so re-add the
        // body at its current position instead of freezing.
        if (!physics.getBody(a.id)) {
          physics.addOrganism(
            a.id, existing.org.position, existing.manifest.collider,
            existing.movement.isAirborne)
        }
        // Re-anchor: snap if the sim moved it far, else keep executing.
        const body = physics.getBody(a.id)
        const drift = body
          ? Math.hypot(body.position[0] - org.position[0], body.position[2] - org.position[2])
          : Infinity
        if (body && drift > 25) {
          body.position = [...org.position] as Vec3
          existing.goal = null; existing.path = null
        }
        existing.org = { ...org, position: body ? [...body.position] as Vec3 : org.position }
        // Real manifest arrived after inferred fallback: upgrade family/
        // scale in place (movement + senses rebuilt, goal/position kept).
        const raw = manifestMap?.[org.species]
        const key = raw ? `${org.species}:backend` : `${org.species}:inferred`
        if (raw && existing.manifestKey !== key) {
          const upgraded = normalizeManifest(raw, org.species, org.capabilities)
          if (upgraded.locomotionFamily !== existing.manifest.locomotionFamily
              || upgraded.scaleM !== existing.manifest.scaleM) {
            existing.manifest = upgraded
            existing.movement = new MovementController(upgraded)
            existing.senses = new SensoryInterface(upgraded)
          } else {
            existing.manifest = upgraded
          }
          existing.manifestKey = key
        }
      } else {
        const raw = manifestMap?.[org.species]
        const manifest = normalizeManifest(raw, org.species, org.capabilities)
        const movement = new MovementController(manifest)
        // Density-aware spawn: if the sim position is crowded or off
        // the traversable mesh, spiral to the nearest spaced,
        // traversable cell (selected sets never stack in one spot).
        const profile = traversalProfile(manifest.locomotionFamily)
        let spawn: Vec3 = [org.position[0],
          groundAt(org.position[0], org.position[2]), org.position[2]]
        const crowded = [...runtimes.current.values()].some((r) =>
          Math.hypot(r.org.position[0] - spawn[0],
            r.org.position[2] - spawn[2]) < 2.5)
        if (crowded || !isTraversable(mesh, spawn[0], spawn[2], profile)) {
          outer: for (let ring = 1; ring <= 8; ring++) {
            for (let k = 0; k < ring * 8; k++) {
              const a = (k / (ring * 8)) * Math.PI * 2
              const x = spawn[0] + Math.sin(a) * ring * 2
              const z = spawn[2] + Math.cos(a) * ring * 2
              if (Math.abs(x) > afford.boundsM || Math.abs(z) > afford.boundsM) continue
              if (!isTraversable(mesh, x, z, profile)) continue
              const clash = [...runtimes.current.values()].some((r) =>
                Math.hypot(r.org.position[0] - x, r.org.position[2] - z) < 2.5)
              if (!clash) { spawn = [x, groundAt(x, z), z]; break outer }
            }
          }
        }
        org.position = spawn
        physics.addOrganism(org.id, spawn, manifest.collider, movement.isAirborne)
        runtimes.current.set(a.id, {
          org, manifest, movement,
          senses: new SensoryInterface(manifest),
          adapter: new BehaviorActionAdapter(),
          goal: null, goalAgeS: 0, path: null, dwell: null,
          senseTimer: Math.random() * SENSE_INTERVAL_S,
          wanderHeading: Math.random() * Math.PI * 2,
          animState: 'idle', group: null,
          drive: {
            position: [...org.position] as Vec3, heading: 0, velocity: 0,
            semanticState: 'idle', flightHeight: 0, energy: org.energy,
            surfaceNormal: [0, 1, 0],
          },
          manifestKey: raw ? `${org.species}:backend` : `${org.species}:inferred`,
          expr: { ...NEUTRAL_EXPRESSION }, fidelity: 1, lodTimer: 0,
          squashImpulse: 0, prevAltitude: 0, nearestPrev: null,
          exprTimer: Math.random() * 0.12, gazeLocal: null, reachLocal: null,
        })
      }
    }
    for (const id of [...runtimes.current.keys()]) {
      if (!seen.has(id)) { runtimes.current.delete(id); physics.removeOrganism(id) }
    }
    return { alive, rest }
  }, [agents, maxAgents, manifestMap, physics])

  useFrame((_, rawDt) => {
    const dt = Math.min(rawDt, 0.05)
    elapsed.current += dt
    const t = elapsed.current
    const rts = [...runtimes.current.values()]
    if (!rts.length) return

    // Shared sensed-entity hash (organisms + affordances).
    const hash = new SpatialHash<SensedEntity>(10)
    for (const rt of rts) {
      hash.insert(rt.org.id, rt.org.position, {
        id: rt.org.id, kind: 'organism', species: rt.org.species,
        position: rt.org.position, noise: rt.animState === 'run' || rt.animState === 'flee' ? 0.9 : 0.35,
      })
    }
    for (const f of afford.food) hash.insert(f.id, f.position, { id: f.id, kind: 'food', position: f.position, scent: 0.9 })
    for (const w of afford.water) hash.insert(w.id, w.position, { id: w.id, kind: 'water', position: w.position, scent: 0.5 })
    for (const s of afford.shelter) hash.insert(s.id, s.position, { id: s.id, kind: 'shelter', position: s.position, scent: 0.3 })

    // --- UPAAS fidelity + expressive pre-pass -----------------------
    // L0 selected/nearest full models (full expression + facial),
    // L1 other full models (posture), L2 billboards (throttled),
    // L3 far/off-frustum (suspended, resync in the movement loop).
    const camPos = camera.position
    const frustum = new THREE.Frustum()
    frustum.setFromProjectionMatrix(new THREE.Matrix4().multiplyMatrices(
      camera.projectionMatrix, camera.matrixWorldInverse))
    const distOf = (rt: Runtime) => Math.hypot(
      rt.org.position[0] - camPos.x, rt.org.position[2] - camPos.z)
    const fullRanked = rts.filter((rt) => fullIds.has(rt.org.id))
      .sort((a, b) => distOf(a) - distOf(b))
    const fullRank = new Map(fullRanked.map((rt, i) => [rt.org.id, i]))
    const relContexts = new Map<string, RelationshipContext>()
    const counts: [number, number, number, number] = [0, 0, 0, 0]
    let osiaCount = 0
    const social = socialRef.current
    for (const rt of rts) {
      const d = distOf(rt)
      const inFrustum = frustum.intersectsSphere(new THREE.Sphere(
        new THREE.Vector3(rt.org.position[0], rt.org.position[1] + 1,
          rt.org.position[2]), 4))
      rt.fidelity = expressive
        ? assignFidelity({
            distanceM: d, fullRank: fullRank.get(rt.org.id) ?? 999,
            isFullModel: fullIds.has(rt.org.id),
            selected: selectedId === rt.org.id, inFrustum,
            prev: rt.fidelity,
          })
        : fullIds.has(rt.org.id) ? 1 : 2
      counts[rt.fidelity] += 1
      rt.squashImpulse = decayImpulse(rt.squashImpulse, dt)
      if (!expressive) {
        rt.expr = smoothExpression(rt.expr, NEUTRAL_EXPRESSION, dt)
        continue
      }
      // Nearest neighbour + directional relationship context.
      let nearest: { id: string; species?: string; dist: number; pos: Vec3 } | null = null
      for (const e of hash.query(rt.org.position, 14)) {
        if (e.value.kind !== 'organism' || e.id === rt.org.id) continue
        const nd = Math.hypot(e.x - rt.org.position[0], e.z - rt.org.position[2])
        if (!nearest || nd < nearest.dist) {
          nearest = { id: e.id, species: e.value.species, dist: nd, pos: e.value.position }
        }
      }
      // Startle: a neighbour suddenly inside personal space.
      if (nearest && nearest.dist < 2.6
        && (!rt.nearestPrev || rt.nearestPrev.id !== nearest.id
          || rt.nearestPrev.dist > 5)) {
        if (rt.org.sleepState !== 'asleep') {
          pendingDisplays.current.set(rt.org.id, {
            kind: 'startle', start: t, until: t + 0.9, peak: 0.8,
          })
          rt.squashImpulse = Math.min(rt.squashImpulse, -0.12)
        }
      }
      rt.nearestPrev = nearest
        ? { id: nearest.id, dist: nearest.dist } : null
      const edge = nearest
        ? social.edges.get(`${rt.org.id}>${nearest.id}`) : undefined
      const rel: RelationshipContext = nearest
        ? {
            kind: edge
              ? classifyRelationship(edge.vector, edge.kinship, edge.types)
              : 'neutral',
            otherId: nearest.id, otherSpecies: nearest.species,
            distanceM: nearest.dist, vector: edge?.vector ?? {},
          }
        : { kind: 'none', otherId: null, distanceM: Infinity, vector: {} }
      relContexts.set(rt.org.id, rel)

      // Emotion: detail (selected/nearest) → network valence/
      // dominant → physiology proxy. Source stays labelled.
      const detail = social.detail.get(rt.org.id)
      const node = social.nodes.get(rt.org.id)
      let emotion: EmotionInput
      if (detail) {
        emotion = detail.emotion
        osiaCount += 1
      } else if (node && (node.valence !== undefined || node.dominant)) {
        osiaCount += 1
        const v = node.valence ?? 0
        const dims: Record<string, number> = {
          contentment: Math.max(0, Math.min(1, 0.35 + v * 0.5)),
          happiness: Math.max(0, v) * 0.8,
          fear: Math.max(0, -v) * 0.7 + rt.org.stress * 0.25,
          anxiety: rt.org.stress * 0.5,
          affection: Math.max(0, v) * 0.4,
          curiosity: rt.org.traits.curiosity ?? 0.45,
          confidence: Math.max(0, Math.min(1, 0.5 + v * 0.35)),
        }
        if (node.dominant) dims[node.dominant] = Math.max(dims[node.dominant] ?? 0, 0.65)
        emotion = {
          valence: v,
          arousal: Math.max(0, Math.min(1,
            0.3 + Math.abs(v) * 0.35 + rt.org.stress * 0.3)),
          dominance: Math.max(0, Math.min(1, 0.5 + v * 0.3)),
          dimensions: dims, dominant: node.dominant,
          source: 'osia-network',
        }
      } else {
        emotion = emotionFromPhysiology({
          energy: rt.org.energy, stress: rt.org.stress,
          hunger: rt.org.hunger, hydration: rt.org.hydration,
          traits: rt.org.traits, sleepState: rt.org.sleepState,
        })
      }

      // Timed display envelope (communication event / startle).
      const pending = pendingDisplays.current.get(rt.org.id)
      let activeDisplay: { kind: DisplayKind; intensity: number } | null = null
      if (pending) {
        if (t > pending.until) pendingDisplays.current.delete(rt.org.id)
        else if (t >= pending.start) {
          const progress = (t - pending.start)
            / Math.max(0.01, pending.until - pending.start)
          activeDisplay = {
            kind: pending.kind,
            intensity: pending.peak * Math.sin(Math.PI * Math.min(1, progress)),
          }
        }
      }

      rt.exprTimer -= dt
      const recompute = rt.fidelity <= 1 || rt.exprTimer <= 0
      if (recompute) {
        rt.exprTimer = fidelityIntervalS(rt.fidelity) || 0.12
        const target = expressionFromState({
          emotion, energy: rt.org.energy, stress: rt.org.stress,
          sleepState: rt.org.sleepState, traits: rt.org.traits,
          goalKind: rt.goal?.kind ?? null, dwelling: !!rt.dwell,
          moving: rt.animState === 'walk' || rt.animState === 'run'
            || rt.animState === 'flee',
          relationship: rel, activeDisplay,
          family: rt.movement.family,
        })
        // Gaze: interactant first (mutual gaze emerges when both
        // sides compute it), then goal target for food/water/social.
        let gazePos: Vec3 | null = null
        if (nearest && nearest.dist < 14
          && (rel.kind !== 'neutral' || activeDisplay
            || rt.goal?.targetId === nearest.id)) {
          gazePos = nearest.pos
        } else if (rt.goal?.target
          && (rt.goal.kind === 'food' || rt.goal.kind === 'water'
            || rt.goal.kind === 'social' || rt.goal.kind === 'explore')) {
          gazePos = rt.goal.target
        }
        rt.gazeLocal = null
        rt.reachLocal = null
        if (gazePos && rt.org.sleepState !== 'asleep') {
          const dx = gazePos[0] - rt.org.position[0]
          const dz = gazePos[2] - rt.org.position[2]
          const dist = Math.hypot(dx, dz)
          const want = Math.atan2(dx, dz)
          let diff = want - rt.movement.currentHeading
          diff = Math.atan2(Math.sin(diff), Math.cos(diff))
          const strength = 0.45 + (emotion.dimensions.curiosity ?? 0.4) * 0.4
            + (rel.kind === 'friend' || rel.kind === 'parent'
              || rel.kind === 'offspring' ? 0.25 : 0)
          target.gazeYaw = Math.max(-0.7, Math.min(0.7, diff))
            * Math.min(1, strength)
          // Local-space targets for UPAAS head/eye + reach IK.
          rt.gazeLocal = [
            Math.sin(diff) * dist,
            (gazePos[1] - rt.org.position[1]) * 0.5,
            Math.cos(diff) * dist,
          ]
          if (rt.dwell && (rt.goal?.kind === 'food'
            || rt.goal?.kind === 'water' || rt.goal?.kind === 'social')) {
            rt.reachLocal = rt.gazeLocal
          }
        }
        target.leanRoll = slopeLeanRoll(
          sampleNormal(mesh, rt.org.position[0], rt.org.position[2]),
          rt.movement.currentHeading)
        target.squash = rt.squashImpulse
        // UPAAS core refinement at L0 when the core is present;
        // UCAS fallback (this module) otherwise. Never throws.
        if (rt.fidelity === 0 && upaasCore.current?.refineExpression) {
          const refined = upaasCore.current.refineExpression(
            target, emotion, rt.movement.family)
          if (refined) Object.assign(target, refined)
        }
        rt.expr = smoothExpression(rt.expr, target, dt)
      } else {
        // L2/L3: keep impulses decaying smoothly between recomputes.
        rt.expr = smoothExpression(rt.expr,
          { ...rt.expr, squash: rt.squashImpulse }, dt)
      }
    }
    statsTimer.current -= dt
    if (onExpressiveStats && statsTimer.current <= 0) {
      statsTimer.current = 1
      onExpressiveStats({
        counts,
        osiaOrganisms: osiaCount,
        source: !expressive
          ? 'expressive animation off'
          : social.loaded
            ? `OSIA live emotion/relationships${upaasCore.current ? ` + ${upaasCore.current.source}` : ' + UCAS expression'}`
            : 'physiology proxy (OSIA state not loaded) + UCAS expression',
      })
    }

    for (const rt of rts) {
      const body = physics.getBody(rt.org.id)
      if (!body) continue
      rt.org.position = body.position
      // L3 suspended: no sense/goal/movement work; resync tick every
      // ~2s (one full update) and whenever it returns to L2. The
      // drive loop below still resyncs rendered position.
      if (expressive && rt.fidelity === 3) {
        rt.lodTimer += dt
        if (rt.lodTimer < fidelityIntervalS(3)) {
          body.velocity = [0, 0, 0]
          continue
        }
        rt.lodTimer = 0
      }
      rt.goalAgeS += dt
      rt.senseTimer -= dt

      const sleeping = rt.org.sleepState === 'asleep'
      if (!sleeping && !rt.dwell && (rt.senseTimer <= 0 || !rt.goal || rt.goalAgeS > GOAL_TTL_S)) {
        rt.senseTimer = SENSE_INTERVAL_S
        const stimuli = rt.senses.sense(rt.org, rt.movement.currentHeading, [], hash, physics)
        const next = rt.adapter.chooseGoal(rt.org, stimuli, afford, liveDayNight.lightLevel)
        if (!rt.goal || next.kind !== rt.goal.kind || next.targetId !== rt.goal.targetId || rt.goalAgeS > GOAL_TTL_S) {
          rt.goal = next; rt.goalAgeS = 0; rt.path = null; rt.dwell = null
          // Meshed navigation: A* over walkable/water/obstacle masks
          // (per-locomotion profile, slope costs, cached) whenever
          // the goal is far or the straight line crosses
          // non-traversable mesh. Flyers go direct.
          if (next.target) {
            const profile = traversalProfile(rt.movement.family)
            if (profile.mode !== 'fly') {
              const dist = Math.hypot(next.target[0] - body.position[0], next.target[2] - body.position[2])
              if (dist > 12 || !lineTraversable(mesh, body.position, next.target, profile)) {
                rt.path = pathCache.find(body.position, next.target, profile)
              }
            }
          }
        }
      }
      if (sleeping) rt.goal = { kind: 'rest', target: body.position, targetId: null, animState: 'sleep', urgency: 1, reason: 'asleep' }

      const goal = rt.goal
      let desired: [number, number] = [0, 0]
      const maxSpeed = rt.movement.params.runMps
      // Interaction dwell: arrived organisms eat/drink/rest/play at
      // the point for a few seconds (UCAS anim), then the
      // experience event fires and a new goal is chosen.
      if (rt.dwell && !sleeping) {
        if (t >= rt.dwell.until) {
          const event = BehaviorActionAdapter.completionEvent(
            rt.org, rt.dwell.goal, body.position)
          if (event) onExperience?.(event)
          rt.dwell = null; rt.goal = null; rt.goalAgeS = GOAL_TTL_S
        }
      }
      if (goal && !sleeping && !rt.dwell) {
        // Advance along path waypoints.
        let target = goal.target
        if (rt.path?.length) {
          const wp = rt.path[0]
          if (Math.hypot(wp[0] - body.position[0], wp[2] - body.position[2]) < 3) rt.path.shift()
          target = rt.path[0] ?? goal.target
        }
        if (goal.kind === 'flee' && target) {
          desired = flee(body.position, target, maxSpeed)
        } else if (target) {
          const dist = Math.hypot(target[0] - body.position[0], target[2] - body.position[2])
          const stopR = goal.kind === 'social' ? 4 : 1.6
          if (dist <= stopR && !rt.path?.length) {
            // Arrived at the interaction point → dwell behaviour.
            const dwellS = goal.kind === 'rest' || goal.kind === 'shelter'
              ? 9 : goal.kind === 'food' || goal.kind === 'water' ? 6 : 4.5
            rt.dwell = { goal, until: t + dwellS }
          } else {
            desired = arrive(body.position, target, maxSpeed * (0.45 + goal.urgency * 0.55), 7, stopR)
          }
        } else {
          const w = wander(rt.wanderHeading, t, rt.org.id.length * 1.7, rt.movement.params.walkMps)
          rt.wanderHeading = w.heading
          desired = w.vel
        }
        // Separation + obstacle avoidance (ground families).
        const neighbours = hash.query(body.position, 6)
          .filter((e) => e.value.kind === 'organism' && e.id !== rt.org.id)
          .map((e) => ({ x: e.x, z: e.z }))
        desired = blend([
          { vel: desired, weight: 1 },
          { vel: separation(body.position, neighbours, rt.manifest.collider.radiusM, maxSpeed), weight: 0.8 },
          ...(rt.movement.isAirborne ? [] : [{
            vel: obstacleAvoidance(body.position, desired, obstacles, rt.manifest.collider.radiusM, maxSpeed),
            weight: 1.1,
          }]),
        ], maxSpeed)
        // --- UPAAS social animation + emotion gait ----------------
        // Presentation-layer steering biases only; goals/sim state
        // unchanged. Friend approach orientation, offspring follow
        // posture (trail the parent), rival spacing, and the
        // emotion gait multiplier (fearful ≠ confident walk).
        if (expressive) {
          const rel = relContexts.get(rt.org.id)
          if (rel?.otherId && rel.distanceM < 30) {
            const other = runtimes.current.get(rel.otherId)
            if (other) {
              const dx = other.org.position[0] - body.position[0]
              const dz = other.org.position[2] - body.position[2]
              const d = Math.max(0.01, Math.hypot(dx, dz))
              const ux = dx / d; const uz = dz / d
              const walk = rt.movement.params.walkMps
              if (rel.kind === 'offspring'
                && (goal.kind === 'social' || goal.kind === 'idle'
                  || goal.kind === 'explore') && d > 4.5) {
                // Follow: trail parent at a respectful offset.
                desired = [
                  desired[0] * 0.35 + ux * walk * 0.85,
                  desired[1] * 0.35 + uz * walk * 0.85,
                ]
              } else if ((rel.kind === 'friend' || rel.kind === 'mate')
                && goal.kind === 'social' && d > 5) {
                desired = [
                  desired[0] + ux * walk * 0.3,
                  desired[1] + uz * walk * 0.3,
                ]
              } else if (rel.kind === 'rival' && d < 5
                && goal.kind !== 'flee') {
                desired = [
                  desired[0] - ux * walk * 0.45,
                  desired[1] - uz * walk * 0.45,
                ]
              }
            }
          }
          // Individual animation personality (deterministic per
          // organism, PPIL-tilted) + surface-aware gait: presentation
          // multipliers only, sim authority unchanged.
          const pers = animationPersonality(rt.org.id, rt.org.traits)
          const surf = SURFACE_GAIT[surfaceForBiome(rt.org.compartmentId)]
          const gaitMul = rt.expr.gaitSpeed * pers.gaitScale
            * surf.speedScale
          desired = [desired[0] * gaitMul, desired[1] * gaitMul]
        }
      }

      // Traversal rules on the mesh: probe ahead; if the next cell
      // is non-traversable for this locomotion (obstacle/water/too
      // steep), deflect along the boundary instead of clipping in.
      const profile = traversalProfile(rt.movement.family)
      const desiredSpeed = Math.hypot(desired[0], desired[1])
      if (desiredSpeed > 0.05 && profile.mode !== 'fly') {
        const ux = desired[0] / desiredSpeed
        const uz = desired[1] / desiredSpeed
        const probe = Math.max(1.2, mesh.cellSize * 0.75)
        if (!isTraversable(mesh,
          body.position[0] + ux * probe, body.position[2] + uz * probe,
          profile)) {
          let deflected: [number, number] | null = null
          for (const turn of [0.7, -0.7, 1.4, -1.4]) {
            const c = Math.cos(turn); const sn = Math.sin(turn)
            const dx = ux * c - uz * sn; const dz = ux * sn + uz * c
            if (isTraversable(mesh,
              body.position[0] + dx * probe, body.position[2] + dz * probe,
              profile)) {
              deflected = [dx * desiredSpeed * 0.7, dz * desiredSpeed * 0.7]
              break
            }
          }
          desired = deflected ?? [0, 0]
          // Analytic bump reaction (Mode C selective): hitting a
          // non-traversable boundary jolts the body, scaled by speed.
          if (expressive && desiredSpeed > 0.8) {
            rt.squashImpulse = Math.min(
              rt.squashImpulse, bumpSquash(desiredSpeed))
          }
        }
        // Speed by slope along heading (uphill slower).
        if (desiredSpeed > 0.05 && (desired[0] || desired[1])) {
          const f = slopeSpeedFactor(
            mesh, body.position[0], body.position[2], ux, uz)
          desired = [desired[0] * f, desired[1] * f]
        }
      }
      const groundY = groundAt(body.position[0], body.position[2])
      const intent = rt.dwell
        ? rt.dwell.goal.animState : goal?.animState ?? 'idle'
      const out = rt.movement.update(
        dt, body.position, desired, intent,
        groundY, waterY, rt.org.energy,
      )
      rt.animState = out.animState
      body.velocity = out.velocity
      body.airborne = out.airborne
    }

    const prevPos = new Map<string, Vec3>()
    for (const rt of rts) {
      const b = physics.getBody(rt.org.id)
      if (b) prevPos.set(rt.org.id, [...b.position] as Vec3)
    }
    physics.step(dt)
    // Hard traversal guard: a ground/swim body never ends a step
    // inside a non-traversable cell (slide back to previous XZ).
    for (const rt of rts) {
      const b = physics.getBody(rt.org.id)
      const prev = prevPos.get(rt.org.id)
      if (!b || !prev) continue
      const profile = traversalProfile(rt.movement.family)
      if (profile.mode === 'fly') continue
      if (!isTraversable(mesh, b.position[0], b.position[2], profile)
        && isTraversable(mesh, prev[0], prev[2], profile)) {
        b.position[0] = prev[0]; b.position[2] = prev[2]
        if (expressive) {
          const speed = Math.hypot(b.velocity[0], b.velocity[2])
          if (speed > 0.8) {
            rt.squashImpulse = Math.min(rt.squashImpulse, bumpSquash(speed))
          }
        }
      }
      // Mesh-follow: feet exactly on the surface (aquatic bodies
      // ride the water surface via flightHeight in the drive).
      if (profile.mode !== 'swim') {
        b.position[1] = groundAt(b.position[0], b.position[2])
      }
    }

    for (const rt of rts) {
      const body = physics.getBody(rt.org.id)
      if (!body) continue
      const groundY = groundAt(body.position[0], body.position[2])
      const baseY = Math.max(body.position[1], groundY)
      const airborneFamily = rt.movement.family === 'avian' || rt.movement.family === 'floating'
      const sleeping = rt.org.sleepState === 'asleep'
      // Drive the 3D model: movement output → animation state/speed/
      // heading; sleep stops movement (desired=0 above) AND forces the
      // sleep animation with zero gait velocity.
      rt.drive.position = [body.position[0], baseY, body.position[2]]
      rt.drive.heading = rt.movement.currentHeading
      rt.drive.velocity = sleeping ? 0 : Math.hypot(body.velocity[0], body.velocity[2])
      rt.drive.semanticState = sleeping
        ? 'sleep'
        : ANIM_MAP[rt.animState as SemanticAnimState] ?? 'idle'
      rt.drive.flightHeight = airborneFamily
        ? rt.movement.altitudeM
        : rt.movement.family === 'aquatic' ? Math.max(0, rt.movement.altitudeM) : 0
      // Perching: settle onto the perch point's mesh height.
      if (airborneFamily && rt.goal?.kind === 'perch' && rt.goal.target) {
        const d = Math.hypot(rt.goal.target[0] - body.position[0],
          rt.goal.target[2] - body.position[2])
        if (d < 7) {
          rt.drive.flightHeight = Math.max(0,
            Math.min(rt.drive.flightHeight,
              Math.max(0, rt.goal.target[1] - groundY) + d * 0.8))
        }
      }
      rt.drive.energy = rt.org.energy
      // UPAAS expression + fidelity into the model drive; landing
      // squash when flight altitude collapses to the ground.
      if (expressive) {
        const descent = (rt.prevAltitude - rt.drive.flightHeight)
          / Math.max(dt, 0.001)
        if (rt.prevAltitude > 0.6 && rt.drive.flightHeight <= 0.15
          && descent > 1) {
          rt.squashImpulse = Math.min(
            rt.squashImpulse, landingSquash(descent))
        }
        rt.prevAltitude = rt.drive.flightHeight
        rt.drive.expression = rt.expr
        rt.drive.fidelity = rt.fidelity
        rt.drive.gazeTargetLocal = rt.gazeLocal
        rt.drive.reachTargetLocal = rt.reachLocal
        rt.drive.terrainHeightAt = groundAt
      } else {
        rt.drive.expression = undefined
        rt.drive.fidelity = undefined
        rt.drive.gazeTargetLocal = null
        rt.drive.reachTargetLocal = null
        rt.drive.terrainHeightAt = null
      }
      // Slope alignment for grounded families; flyers/swimmers level.
      rt.drive.surfaceNormal = airborneFamily
        || rt.movement.family === 'aquatic'
        ? [0, 1, 0]
        : sampleNormal(mesh, body.position[0], body.position[2])
      if (selectedId && rt.org.id === selectedId) {
        selectedPathRef.current = rt.path?.length
          ? [[body.position[0], groundY, body.position[2]], ...rt.path]
          : rt.goal?.target
            ? [[body.position[0], groundY, body.position[2]],
               [rt.goal.target[0],
                groundAt(rt.goal.target[0], rt.goal.target[2]),
                rt.goal.target[2]]]
            : []
      }
      if (rt.group) {
        const lift = airborneFamily
          ? rt.movement.altitudeM + 1.2
          : rt.movement.family === 'aquatic'
            ? Math.max(0, rt.movement.altitudeM) + 0.6
            : 1.2
        rt.group.position.set(body.position[0], baseY + lift, body.position[2])
        rt.group.rotation.y = rt.movement.currentHeading
        // L2 billboards still carry simplified expression: crouch/
        // puff squash + balance lean on the sprite group.
        if (expressive) {
          const sy = 1 - rt.expr.crouch * 0.18 + rt.expr.squash
            + rt.expr.puff * 0.05
          const sxz = 1 + rt.expr.puff * 0.14 - rt.expr.squash * 0.5
          rt.group.scale.set(sxz, Math.max(0.65, sy), sxz)
          rt.group.rotation.z = rt.expr.leanRoll
        } else {
          rt.group.scale.set(1, 1, 1)
          rt.group.rotation.z = 0
        }
      }
    }
    // RSI Lane 1 motion telemetry: 2Hz, full models only (<=12),
    // aggregate-only proxy samples; never touches organism state.
    telemetryTimer.current += dt
    if (telemetryTimer.current >= 0.5) {
      telemetryTimer.current = 0
      let sampled = 0
      for (const rt of rts) {
        if (sampled >= 12 || !fullIds.has(rt.org.id)) continue
        sampled += 1
        recordMotionSample({
          species: rt.org.species, state: rt.drive.semanticState,
          family: rt.movement.family, velocity: rt.drive.velocity,
          flightHeight: rt.drive.flightHeight,
          groundBias: rt.drive.position[1]
            - groundAt(rt.drive.position[0], rt.drive.position[2]),
          frameMs: Math.min(250, rawDt * 1000),
        }, 'habitat')
      }
    }
  })

  return (
    <group>
      {active.alive.map((a) => {
        const rt = runtimes.current.get(a.id)
        if (!rt) return null
        if (fullIds.has(a.id)) {
          return (
            <OrganismModel
              key={a.id}
              species={rt.org.species}
              drive={rt.drive}
              position={rt.drive.position}
              heading={rt.drive.heading}
              velocity={rt.drive.velocity}
              semanticState={rt.drive.semanticState}
              sleepState={rt.org.sleepState}
              alive={rt.org.alive}
              energy={rt.org.energy}
              playfulness={rt.org.traits.playfulness ?? 0.5}
              flightHeight={rt.drive.flightHeight}
              selected={selectedId === a.id}
              onSelect={() => onSelect?.(a.id)}
              phaseSeed={(a.id.charCodeAt(0) % 10) / 10}
            />
          )
        }
        return (
          <OrganismBillboard key={a.id} rt={rt} selected={selectedId === a.id} onSelect={onSelect} />
        )
      })}
      {showNavMesh && (
        <NavMeshOverlay mesh={mesh} selectedPathRef={selectedPathRef} />
      )}
      {active.rest.map((a) => (
        <mesh key={a.id} position={[a.position[0], groundAt(a.position[0], a.position[2]) + 1.2, a.position[2]]}>
          <sphereGeometry args={[1.1, 12, 12]} />
          <meshStandardMaterial color={speciesColor(a.species)} transparent opacity={a.alive ? 0.9 : 0.25} />
        </mesh>
      ))}
    </group>
  )
}
