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

export function AutonomousOrganisms({ world, agents, manifests, maxAgents = 40, selectedId, onSelect, onExperience, modelsEnabled = true, navMesh = null, showNavMesh = false }: {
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

    for (const rt of rts) {
      const body = physics.getBody(rt.org.id)
      if (!body) continue
      rt.org.position = body.position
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
