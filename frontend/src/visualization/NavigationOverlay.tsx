// NavigationOverlay — shows the simulation nav surfaces: walkable ground,
// water regions (barrier for terrestrial agents), shelter and nesting
// zones. This is the SIMULATION geometry, not the render meshes.
import type { WorldData } from './worldTypes'

const ZONE_COLORS: Record<string, string> = {
  walkable: '#2e7d32', water: '#1565c0', shelter: '#6d4c41', nesting: '#7e57c2', climbable: '#558b2f',
}

export function NavigationOverlay({ world, visible }: { world: WorldData; visible: boolean }) {
  if (!visible) return null
  return (
    <group>
      {world.sim_geometry.resource_zones.map((rz) => (
        <mesh key={rz.id} position={[rz.center[0], 0.4, rz.center[2]]} rotation={[-Math.PI / 2, 0, 0]}>
          <circleGeometry args={[rz.radius_m, 32]} />
          <meshStandardMaterial color={ZONE_COLORS[rz.resource] ?? '#9e9e9e'} transparent opacity={0.25} />
        </mesh>
      ))}
      <mesh position={[-60, 0.6, 0]} rotation={[-Math.PI / 2, 0, 0]}>
        <planeGeometry args={[28, 240]} />
        <meshStandardMaterial color={ZONE_COLORS.water} transparent opacity={0.18} />
      </mesh>
    </group>
  )
}
