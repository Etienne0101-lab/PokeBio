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
import { useFrame } from '@react-three/fiber'
import * as THREE from 'three'
import { speciesColor } from './worldTypes'
import { speciesDisplayHeight, useArtworkTexture } from './pokemonArtwork'
import { parseSleepState } from '../lib/daynight'
import type { WorldAgentState } from './worldTypes'

// One shared Zzz texture for every sleeping organism.
let zzzTexture: THREE.CanvasTexture | null = null
function getZzzTexture(): THREE.CanvasTexture {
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

export function OrganismRenderer({ agents, selectedId, onSelect }: {
  agents: WorldAgentState[]
  selectedId?: string | null
  onSelect?: (id: string) => void
}) {
  return (
    <group>
      {agents.map((a) => (
        <Organism key={a.id} a={a} selected={selectedId === a.id} onSelect={onSelect} />
      ))}
    </group>
  )
}
