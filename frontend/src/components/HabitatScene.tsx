// Minimal Three.js habitat scene (React Three Fiber). Organisms are
// official Pokémon artwork billboards (see visualization/pokemonArtwork.ts
// — artwork by URL only, never bundled); a sphere in the species colour
// is the fallback while artwork loads or if the host is unreachable.
import { Canvas } from '@react-three/fiber'
import { speciesColor } from '../visualization/worldTypes'
import { speciesDisplayHeight, useArtworkTexture } from '../visualization/pokemonArtwork'
import { DayNightSky } from '../visualization/DayNightSky'
import { parseSleepState } from '../lib/daynight'

type HabitatAgent = {
  x: number; y: number; species: string
  sleep_state?: string; chronotype?: string
}

function Agent({ a, i }: { a: HabitatAgent; i: number }) {
  const texture = useArtworkTexture(a.species)
  const height = speciesDisplayHeight(a.species)
  const sleepState = parseSleepState(a.sleep_state)
  const opacity = sleepState === 'asleep' ? 0.55 : sleepState === 'drowsy' ? 0.8 : 1
  return (
    <group key={i} position={[a.x - 50, 1.5, a.y - 50]}>
      {texture ? (
        <sprite scale={[height, height, 1]}>
          <spriteMaterial
            map={texture} transparent opacity={opacity} depthWrite={false}
            color={sleepState === 'asleep' ? '#9fb4dd' : '#ffffff'}
          />
        </sprite>
      ) : (
        <mesh>
          <sphereGeometry args={[1.2, 16, 16]} />
          <meshStandardMaterial color={speciesColor(a.species)} transparent opacity={opacity} />
        </mesh>
      )}
    </group>
  )
}

export function HabitatScene({ agents = [] as HabitatAgent[] }) {
  return (
    <Canvas camera={{ position: [0, 40, 60], fov: 50 }} style={{ height: 420 }}>
      <DayNightSky radius={90} />
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0, 0]}>
        <planeGeometry args={[100, 100]} />
        <meshStandardMaterial color="#1d3a24" />
      </mesh>
      <mesh position={[-30, 1, -20]}>
        <boxGeometry args={[20, 2, 20]} />
        <meshStandardMaterial color="#2a5a8a" />
      </mesh>
      {agents.map((a, i) => (
        <Agent key={i} a={a} i={i} />
      ))}
    </Canvas>
  )
}
