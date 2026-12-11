// HabitatObjects — renders interpreted environmental entities as official
// Pokémon artwork billboards (see pokemonArtwork.ts for the mapping and
// the URL-only licensing note). A tree is drawn as Exeggutor, a rock as
// Geodude, a log as Phantump, a flower as Bellossom, a burrow as Diglett —
// the entity keeps its own category, position and ecological roles; only
// the picture changes. While artwork loads, or if the host is unreachable,
// each prop falls back to its old procedural shape.
import { HABITAT_ARTWORK, useHabitatTexture } from './pokemonArtwork'
import type { WorldEntity } from './worldTypes'

function ProceduralFallback({ category, x, y, z }: { category: string; x: number; y: number; z: number }) {
  if (category === 'tree') {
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
  if (category === 'rock') {
    return (
      <mesh position={[x, y + 0.8, z]}>
        <dodecahedronGeometry args={[1.4]} />
        <meshStandardMaterial color="#78909c" />
      </mesh>
    )
  }
  if (category === 'log') {
    return (
      <mesh position={[x, y + 0.5, z]} rotation={[0, 0, Math.PI / 2]}>
        <cylinderGeometry args={[0.5, 0.5, 4, 8]} />
        <meshStandardMaterial color="#6d4c41" />
      </mesh>
    )
  }
  if (category === 'burrow') {
    return (
      <mesh position={[x, y + 0.2, z]} scale={[1.6, 0.7, 1.6]}>
        <sphereGeometry args={[1, 12, 8]} />
        <meshStandardMaterial color="#4e342e" />
      </mesh>
    )
  }
  return (
    <mesh position={[x, y + 0.3, z]}>
      <sphereGeometry args={[0.35, 8, 8]} />
      <meshStandardMaterial color="#ec407a" />
    </mesh>
  )
}

function HabitatProp({ entity }: { entity: WorldEntity }) {
  const texture = useHabitatTexture(entity.category)
  const art = HABITAT_ARTWORK[entity.category]
  const [x, y, z] = entity.position
  if (!texture || !art) {
    return <ProceduralFallback category={entity.category} x={x} y={y} z={z} />
  }
  // Sprite centre is (0.5, 0.5) by default, so lift it by half its height
  // (less the sink) to stand it on the ground.
  return (
    <sprite
      position={[x, y + art.height / 2 - art.sink, z]}
      scale={[art.height, art.height, 1]}
    >
      <spriteMaterial map={texture} transparent depthWrite={false} />
    </sprite>
  )
}

export function HabitatObjects({ entities }: { entities: WorldEntity[] }) {
  const trees = entities.filter((e) => e.category === 'tree').slice(0, 120)
  const rocks = entities.filter((e) => e.category === 'rock')
  const logs = entities.filter((e) => e.category === 'log')
  const flowers = entities.filter((e) => e.category === 'flower')
  const burrows = entities.filter((e) => e.category === 'burrow')
  const props = [...trees, ...rocks, ...logs, ...flowers, ...burrows]
  return (
    <group>
      {props.map((e) => (
        <HabitatProp key={e.object_id} entity={e} />
      ))}
    </group>
  )
}
