// OrganismRenderer — one official-artwork billboard per agent, from
// simulation state. Artwork is loaded by URL only (see pokemonArtwork.ts);
// while it loads, or if the host is unreachable, the agent falls back to
// its old coloured sphere, so the scene never breaks offline.
// Colour = species (fallback tint); height = flight (Pidgeotto flies above
// the canopy); opacity fades when the agent is dead (it stays visible as
// a record).
//
// Waking routines: when the backend supplies sleep_state, asleep agents
// dim toward moonlight blue with a floating Zzz marker and slow
// breathing scale, waking agents stretch-pulse, drowsy agents sink and
// fade slightly. Absent sleep_state = exactly the previous rendering.
import { useMemo, useRef } from 'react'
import { useFrame, useThree } from '@react-three/fiber'
import * as THREE from 'three'
import { speciesColor } from './worldTypes'
import { speciesDisplayHeight, useArtworkTexture } from './pokemonArtwork'
import { parseSleepState } from '../lib/daynight'
import { OrganismModel } from '../organism3d/rendering/OrganismModel'
import type { WorldAgentState } from './worldTypes'

// One shared Zzz texture for every sleeping organism.
let zzzTexture: THREE.CanvasTexture | null = null
export function getZzzTexture(): THREE.CanvasTexture {
  if (zzzTexture) return zzzTexture
  const canvas = document.createElement('canvas')
  canvas.width = 128
  canvas.height = 64
  const ctx = canvas.getContext('2d')
  if (ctx) {
    ctx.font = 'bold 40px ui-sans-serif, system-ui, sans-serif'
    ctx.fillStyle = '#c5cae9'
    ctx.strokeStyle = 'rgba(10,14,30,0.85)'
    ctx.lineWidth = 6
    ctx.strokeText('Zzz', 18, 44)
    ctx.fillText('Zzz', 18, 44)
  }
  zzzTexture = new THREE.CanvasTexture(canvas)
  return zzzTexture
}

const SLEEP_OPACITY: Record<string, number> = {
  asleep: 0.55, drowsy: 0.8, waking: 0.95, active: 1,
}

function Organism({ a, selected, onSelect }: {
  a: WorldAgentState
  selected: boolean
  onSelect?: (id: string) => void
}) {
  const texture = useArtworkTexture(a.species)
  const group = useRef<THREE.Group>(null)
  const zzz = useRef<THREE.Sprite>(null)
  const sleepState = a.alive ? parseSleepState(a.sleep_state) : null
  const baseOpacity = !a.alive ? 0.25 : sleepState ? SLEEP_OPACITY[sleepState] : 1
  const y = a.position[1] + (a.capabilities.includes('flight') ? 6 : 1.2)
  const height = speciesDisplayHeight(a.species)
  const zzzMap = useMemo(() => (sleepState === 'asleep' ? getZzzTexture() : null), [sleepState])

  useFrame(({ clock }) => {
    if (!sleepState || !group.current) return
    const t = clock.elapsedTime
    if (sleepState === 'asleep') {
      // Slow breathing; Zzz drifts upward and fades in a loop.
      const breathe = 1 + Math.sin(t * 1.4 + a.position[0]) * 0.03
      group.current.scale.set(breathe, breathe, 1)
      if (zzz.current) {
        const cycle = (t * 0.35 + Math.abs(a.position[0] % 1)) % 1
        zzz.current.position.y = height * 0.72 + cycle * 1.6
        const mat = zzz.current.material as THREE.SpriteMaterial
        mat.opacity = Math.sin(cycle * Math.PI) * 0.95
      }
    } else if (sleepState === 'waking') {
      // Stretch pulse: taller, then settling.
      const stretch = 1 + Math.max(0, Math.sin(t * 2.2 + a.position[2])) * 0.12
      group.current.scale.set(1, stretch, 1)
    } else if (sleepState === 'drowsy') {
      group.current.position.y = y - 0.25 + Math.sin(t * 0.9 + a.position[0]) * 0.08
    }
  })

  return (
    <group ref={group} position={[a.position[0], y, a.position[2]]}>
      {texture ? (
        <sprite
          scale={[height, height, 1]}
          onClick={(e) => { e.stopPropagation(); onSelect?.(a.id) }}
        >
          <spriteMaterial
            map={texture}
            transparent
            opacity={baseOpacity}
            color={sleepState === 'asleep' ? '#9fb4dd' : '#ffffff'}
            depthWrite={false}
          />
        </sprite>
      ) : (
        <mesh onClick={(e) => { e.stopPropagation(); onSelect?.(a.id) }}>
          <sphereGeometry args={[a.species === 'pidgeotto' ? 1.6 : 1.1, 16, 16]} />
          <meshStandardMaterial
            color={speciesColor(a.species)}
            transparent
            opacity={baseOpacity}
          />
        </mesh>
      )}
      {zzzMap && (
        <sprite ref={zzz} position={[height * 0.45, height * 0.72, 0]} scale={[2.6, 1.3, 1]}>
          <spriteMaterial map={zzzMap} transparent opacity={0.9} depthWrite={false} />
        </sprite>
      )}
      {selected && (
        <mesh>
          <torusGeometry args={[2.2, 0.15, 8, 32]} />
          <meshStandardMaterial color="#ffffff" />
        </mesh>
      )}
    </group>
  )
}

/** Concurrent full 3D models cap (phone performance); rest billboards. */
export const MAX_FULL_MODELS = 24
/** Beyond this camera distance organisms are billboards regardless. */
const MODEL_LOD_DISTANCE = 170

interface MotionEstimate { velocity: number; heading: number; x: number; z: number; t: number }

export function OrganismRenderer({ agents, selectedId, onSelect, modelsEnabled = true }: {
  agents: WorldAgentState[]
  selectedId?: string | null
  onSelect?: (id: string) => void
  /** UORIE 3D models on/off; off = classic artwork billboards. */
  modelsEnabled?: boolean
}) {
  const camera = useThree((s) => s.camera)
  const motion = useRef(new Map<string, MotionEstimate>())
  const fullSet = useRef(new Set<string>())

  // Nearest-N full models with hysteresis: an incumbent keeps its model
  // unless a challenger is meaningfully closer, so organisms do not
  // flicker between model and billboard at the cap boundary. Selected
  // organism is always full. Recomputed when agent state updates.
  const fullIds = useMemo(() => {
    if (!modelsEnabled) return new Set<string>()
    const cam = camera.position
    const ranked = agents
      .filter((a) => a.alive)
      .map((a) => {
        const d = Math.hypot(a.position[0] - cam.x, a.position[2] - cam.z)
        // Hysteresis: incumbents rank as if 15% closer, so organisms
        // do not flicker model<->billboard at the cap boundary.
        return { id: a.id, d, rank: fullSet.current.has(a.id) ? d * 0.85 : d }
      })
      .filter((r) => r.d < MODEL_LOD_DISTANCE)
      .sort((x, y) => x.rank - y.rank)
    const next = new Set(ranked.slice(0, MAX_FULL_MODELS).map((r) => r.id))
    if (selectedId) next.add(selectedId)
    fullSet.current = next
    return next
    // camera position is read at agent-update time by design.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agents, modelsEnabled, selectedId])

  // Velocity/heading from position deltas between sim updates.
  const motionFor = (a: WorldAgentState): MotionEstimate => {
    const now = performance.now() / 1000
    const prev = motion.current.get(a.id)
    let est: MotionEstimate = prev ?? {
      velocity: 0, heading: 0, x: a.position[0], z: a.position[2], t: now,
    }
    if (prev && now > prev.t + 0.05) {
      const dx = a.position[0] - prev.x
      const dz = a.position[2] - prev.z
      const dist = Math.hypot(dx, dz)
      const dt = now - prev.t
      est = {
        velocity: dist / dt,
        heading: dist > 0.05 ? Math.atan2(dx, dz) : prev.heading,
        x: a.position[0], z: a.position[2], t: now,
      }
      motion.current.set(a.id, est)
    } else if (!prev) {
      motion.current.set(a.id, est)
    }
    return est
  }

  return (
    <group>
      {agents.map((a) => {
        if (modelsEnabled && fullIds.has(a.id)) {
          const m = motionFor(a)
          const flying = a.capabilities.includes('flight')
          return (
            <OrganismModel
              key={a.id}
              species={a.species}
              position={[a.position[0], a.position[1], a.position[2]]}
              heading={m.heading}
              velocity={m.velocity}
              behavior={a.behavior}
              sleepState={a.alive ? parseSleepState(a.sleep_state) : null}
              alive={a.alive}
              energy={Math.max(0, Math.min(1, a.energy))}
              flightHeight={flying ? 6 : 0}
              selected={selectedId === a.id}
              onSelect={() => onSelect?.(a.id)}
              phaseSeed={(a.id.charCodeAt(0) % 10) / 10}
            />
          )
        }
        return (
          <Organism key={a.id} a={a} selected={selectedId === a.id} onSelect={onSelect} />
        )
      })}
    </group>
  )
}
