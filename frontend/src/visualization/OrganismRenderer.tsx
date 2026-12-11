// OrganismRenderer — one marker per agent, from simulation state.
// Colour = species; height = flight (Pidgeotto flies above the canopy);
// opacity fades when the agent is dead (it stays visible as a record).
import { speciesColor } from './worldTypes'
import type { WorldAgentState } from './worldTypes'

export function OrganismRenderer({ agents, selectedId, onSelect }: {
  agents: WorldAgentState[]
  selectedId?: string | null
  onSelect?: (id: string) => void
}) {
  return (
    <group>
      {agents.map((a) => (
        <group key={a.id} position={[a.position[0], a.position[1] + (a.capabilities.includes('flight') ? 6 : 1.2), a.position[2]]}
          onClick={(e) => { e.stopPropagation(); onSelect?.(a.id) }}>
          <mesh>
            <sphereGeometry args={[a.species === 'pidgeotto' ? 1.6 : 1.1, 16, 16]} />
            <meshStandardMaterial color={speciesColor(a.species)} transparent opacity={a.alive ? 1 : 0.25} />
          </mesh>
          {selectedId === a.id && (
            <mesh>
              <torusGeometry args={[2.2, 0.15, 8, 32]} />
              <meshStandardMaterial color="#ffffff" />
            </mesh>
          )}
        </group>
      ))}
    </group>
  )
}
