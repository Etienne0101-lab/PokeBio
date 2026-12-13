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
import { NavGrid } from '../navigation/navGrid'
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
  return (x, z) => {
    const ix = Math.max(0, Math.min(n - 1, Math.round(((x + size / 2) / size) * (n - 1))))
    const iz = Math.max(0, Math.min(n - 1, Math.round(((z + size / 2) / size) * (n - 1))))
    return hf[iz]?.[ix] ?? 0
  }
}

function buildAffordances(world: WorldData): {
  afford: WorldAffordances; obstacles: CircleObstacle[]
} {
  const food: WorldAffordances['food'] = []
  const water: WorldAffordances['water'] = []
  const shelter: WorldAffordances['shelter'] = []
  const perch: WorldAffordances['perch'] = []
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
  return { afford: { food, water, shelter, perch, boundsM }, obstacles }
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

export function AutonomousOrganisms({ world, agents, manifests, maxAgents = 40, selectedId, onSelect, onExperience, modelsEnabled = true }: {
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
  const { afford, obstacles } = useMemo(() => buildAffordances(world), [world])
  const groundAt = useMemo(() => terrainSampler(world), [world])
  const physics = useMemo(() => {
    const p = new PhysicsWorld()
    p.setObstacles(obstacles)
    p.groundHeight = groundAt
    p.waterLevelM = world.sim_geometry.water_level_m
    p.boundsM = afford.boundsM
    return p
  }, [world, obstacles, groundAt, afford.boundsM])
  const nav = useMemo(
    () => new NavGrid(-afford.boundsM, -afford.boundsM, afford.boundsM * 2, 4, obstacles),
    [afford.boundsM, obstacles],
  )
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
        physics.addOrganism(org.id, org.position, manifest.collider, movement.isAirborne)
        runtimes.current.set(a.id, {
          org, manifest, movement,
          senses: new SensoryInterface(manifest),
          adapter: new BehaviorActionAdapter(),
          goal: null, goalAgeS: 0, path: null,
          senseTimer: Math.random() * SENSE_INTERVAL_S,
          wanderHeading: Math.random() * Math.PI * 2,
          animState: 'idle', group: null,
          drive: {
            position: [...org.position] as Vec3, heading: 0, velocity: 0,
            semanticState: 'idle', flightHeight: 0, energy: org.energy,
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
      if (!sleeping && (rt.senseTimer <= 0 || !rt.goal || rt.goalAgeS > GOAL_TTL_S)) {
        rt.senseTimer = SENSE_INTERVAL_S
        const stimuli = rt.senses.sense(rt.org, rt.movement.currentHeading, [], hash, physics)
        const next = rt.adapter.chooseGoal(rt.org, stimuli, afford, liveDayNight.lightLevel)
        if (!rt.goal || next.kind !== rt.goal.kind || next.targetId !== rt.goal.targetId || rt.goalAgeS > GOAL_TTL_S) {
          rt.goal = next; rt.goalAgeS = 0; rt.path = null
          // Long ground goals route around obstacles via A*.
          if (next.target && rt.movement.family !== 'avian' && rt.movement.family !== 'floating') {
            const dist = Math.hypot(next.target[0] - body.position[0], next.target[2] - body.position[2])
            if (dist > 16) rt.path = nav.findPath(body.position, next.target)
          }
        }
      }
      if (sleeping) rt.goal = { kind: 'rest', target: body.position, targetId: null, animState: 'sleep', urgency: 1, reason: 'asleep' }

      const goal = rt.goal
      let desired: [number, number] = [0, 0]
      const maxSpeed = rt.movement.params.runMps
      if (goal && !sleeping) {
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
            // Goal reached → experience event, then re-decide next sense.
            const event = BehaviorActionAdapter.completionEvent(rt.org, goal, body.position)
            if (event) onExperience?.(event)
            rt.goal = null; rt.goalAgeS = GOAL_TTL_S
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

      const groundY = groundAt(body.position[0], body.position[2])
      const out = rt.movement.update(
        dt, body.position, desired, goal?.animState ?? 'idle',
        groundY, world.sim_geometry.water_level_m, rt.org.energy,
      )
      rt.animState = out.animState
      body.velocity = out.velocity
      body.airborne = out.airborne
    }

    physics.step(dt)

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
      rt.drive.energy = rt.org.energy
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
      {active.rest.map((a) => (
        <mesh key={a.id} position={[a.position[0], a.position[1] + 1.2, a.position[2]]}>
          <sphereGeometry args={[1.1, 12, 12]} />
          <meshStandardMaterial color={speciesColor(a.species)} transparent opacity={a.alive ? 0.9 : 0.25} />
        </mesh>
      ))}
    </group>
  )
}
