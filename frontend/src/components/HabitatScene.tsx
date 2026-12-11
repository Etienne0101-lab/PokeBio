// Minimal Three.js habitat scene (React Three Fiber). Procedural geometry
// only — no Pokémon artwork is bundled or redistributed.
import { Canvas } from '@react-three/fiber'

export function HabitatScene({ agents = [] as { x: number; y: number; species: string }[] }) {
  return (
    <Canvas camera={{ position: [0, 40, 60], fov: 50 }} style={{ height: 420 }}>
      <ambientLight intensity={0.6} />
      <directionalLight position={[10, 20, 10]} intensity={1.2} />
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0, 0]}>
        <planeGeometry args={[100, 100]} />
        <meshStandardMaterial color="#1d3a24" />
      </mesh>
      <mesh position={[-30, 1, -20]}>
        <boxGeometry args={[20, 2, 20]} />
        <meshStandardMaterial color="#2a5a8a" />
      </mesh>
      {agents.map((a, i) => (
        <mesh key={i} position={[a.x - 50, 1.5, a.y - 50]}>
          <sphereGeometry args={[1.2, 16, 16]} />
          <meshStandardMaterial color="#f5c518" />
        </mesh>
      ))}
    </Canvas>
  )
}
