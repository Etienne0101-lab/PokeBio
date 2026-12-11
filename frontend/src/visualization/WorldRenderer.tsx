// WorldRenderer — Three.js / React Three Fiber habitat renderer.
// Displays the world's RENDER geometry (terrain, water, habitat objects)
// and the simulation-authoritative agent state. The renderer never
// decides behaviour: positions come from the sim's render-state DTO.
import { useMemo } from 'react'
import { Canvas } from '@react-three/fiber'
import * as THREE from 'three'
import { HabitatObjects } from './HabitatObjects'
import { OrganismRenderer } from './OrganismRenderer'
import { NavigationOverlay } from './NavigationOverlay'
import { EnvironmentalEffects } from './EnvironmentalEffects'
import type { WorldAgentState, WorldData } from './worldTypes'

function Terrain({ world }: { world: WorldData }) {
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
      <meshStandardMaterial color="#2e5d33" flatShading />
    </mesh>
  )
}

export function WorldRenderer({ world, agents, showNav = false, selectedId, onSelectAgent }: {
  world: WorldData
  agents: WorldAgentState[]
  showNav?: boolean
  selectedId?: string | null
  onSelectAgent?: (id: string) => void
}) {
  const waterLevel = world.sim_geometry.water_level_m
  const precip = Number(world.weather?.precipitation ?? 0.2)
  return (
    <Canvas camera={{ position: [90, 70, 110], fov: 50 }} style={{ height: 480 }}>
      <ambientLight intensity={0.55} />
      <directionalLight position={[60, 80, 40]} intensity={1.1} />
      <Terrain world={world} />
      <mesh position={[0, waterLevel, 0]} rotation={[-Math.PI / 2, 0, 0]}>
        <planeGeometry args={[240, 240]} />
        <meshStandardMaterial color="#1e88e5" transparent opacity={0.55} />
      </mesh>
      <HabitatObjects entities={world.entities} />
      <OrganismRenderer agents={agents} selectedId={selectedId} onSelect={onSelectAgent} />
      <NavigationOverlay world={world} visible={showNav} />
      <EnvironmentalEffects precipitation={precip} drought={world.drought_factor} />
    </Canvas>
  )
}
