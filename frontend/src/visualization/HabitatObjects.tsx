// HabitatObjects — renders interpreted environmental entities as
// procedural geometry (no Pokémon artwork, no external assets).
import { speciesColor } from './worldTypes'
import type { WorldEntity } from './worldTypes'

function Tree({ x, y, z }: { x: number; y: number; z: number }) {
  return (
    <group position={[x, y, z]}>
      <mesh position={[0, 1.5, 0]}>
        <cylinderGeometry args={[0.3, 0.45, 3, 6]} />
        <meshStandardMaterial color="#5d4037" />
      </mesh>
      <mesh position={[0, 4.2, 0]}>
        <coneGeometry args={[2.2, 4.5, 8]} />
        <meshStandardMaterial color="#2e7d32" />
      </mesh>
    </group>
  )
}

export function HabitatObjects({ entities }: { entities: WorldEntity[] }) {
  const trees = entities.filter((e) => e.category === 'tree').slice(0, 120)
  const rocks = entities.filter((e) => e.category === 'rock')
  const logs = entities.filter((e) => e.category === 'log')
  const flowers = entities.filter((e) => e.category === 'flower')
  return (
    <group>
      {trees.map((e) => (
        <Tree key={e.object_id} x={e.position[0]} y={e.position[1]} z={e.position[2]} />
      ))}
      {rocks.map((e) => (
        <mesh key={e.object_id} position={[e.position[0], e.position[1] + 0.8, e.position[2]]}>
          <dodecahedronGeometry args={[1.4]} />
          <meshStandardMaterial color="#78909c" />
        </mesh>
      ))}
      {logs.map((e) => (
        <mesh key={e.object_id} position={[e.position[0], e.position[1] + 0.5, e.position[2]]} rotation={[0, 0, Math.PI / 2]}>
          <cylinderGeometry args={[0.5, 0.5, 4, 8]} />
          <meshStandardMaterial color="#6d4c41" />
        </mesh>
      ))}
      {flowers.map((e) => (
        <mesh key={e.object_id} position={[e.position[0], e.position[1] + 0.3, e.position[2]]}>
          <sphereGeometry args={[0.35, 8, 8]} />
          <meshStandardMaterial color="#ec407a" />
        </mesh>
      ))}
    </group>
  )
}

export { speciesColor }
