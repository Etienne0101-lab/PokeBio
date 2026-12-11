// EnvironmentalEffects — rain, drought tint and light, driven by the
// world's weather dict. Purely visual: the simulation decides the effects.
export function EnvironmentalEffects({ precipitation = 0.2, drought = 0 }: {
  precipitation?: number
  drought?: number
}) {
  const drops = Array.from({ length: Math.round(precipitation * 120) }, (_, i) => ({
    x: ((i * 37) % 240) - 120, y: ((i * 53) % 40) + 5, z: ((i * 91) % 240) - 120,
  }))
  return (
    <group>
      {drought > 0.3 && (
        <mesh position={[0, 30, 0]}>
          <planeGeometry args={[240, 240]} />
          <meshStandardMaterial color="#ff8f00" transparent opacity={0.06} />
        </mesh>
      )}
      {drops.map((d, i) => (
        <mesh key={i} position={[d.x, d.y, d.z]}>
          <boxGeometry args={[0.08, 1.2, 0.08]} />
          <meshStandardMaterial color="#90caf9" transparent opacity={0.5} />
        </mesh>
      ))}
    </group>
  )
}
