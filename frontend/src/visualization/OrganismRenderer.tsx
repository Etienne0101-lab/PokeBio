// OrganismRenderer — one official-artwork billboard per agent, from
// simulation state. Artwork is loaded by URL only (see pokemonArtwork.ts);
// while it loads, or if the host is unreachable, the agent falls back to
// its old coloured sphere, so the scene never breaks offline.
// Colour = species (fallback tint); height = flight (Pidgeotto flies above
// the canopy); opacity fades when the agent is dead (it stays visible as
// a record).
import { speciesColor } from './worldTypes'
import { speciesDisplayHeight, useArtworkTexture } from './pokemonArtwork'
import type { WorldAgentState } from './worldTypes'

function Organism({ a, selected, onSelect }: {
  a: WorldAgentState
  selected: boolean
  onSelect?: (id: string) => void
}) {
  const texture = useArtworkTexture(a.species)
  const y = a.position[1] + (a.capabilities.includes('flight') ? 6 : 1.2)
  const height = speciesDisplayHeight(a.species)
  return (
    <group position={[a.position[0], y, a.position[2]]}>
      {texture ? (
        <sprite
          scale={[height, height, 1]}
          onClick={(e) => { e.stopPropagation(); onSelect?.(a.id) }}
        >
          <spriteMaterial map={texture} transparent opacity={a.alive ? 1 : 0.25} depthWrite={false} />
        </sprite>
      ) : (
        <mesh onClick={(e) => { e.stopPropagation(); onSelect?.(a.id) }}>
          <sphereGeometry args={[a.species === 'pidgeotto' ? 1.6 : 1.1, 16, 16]} />
          <meshStandardMaterial color={speciesColor(a.species)} transparent opacity={a.alive ? 1 : 0.25} />
        </mesh>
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
