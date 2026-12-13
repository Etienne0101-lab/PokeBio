// WorldForge visualization — shared types for the R3F world renderer.
// The renderer displays simulation-authoritative state; it never decides
// behaviour. Worlds arrive as WorldForge JSON (render + sim geometry kept
// separate by the backend schema).
export interface WorldAgentState {
  id: string
  species: string
  position: [number, number, number]
  behavior: string
  alive: boolean
  energy: number
  hydration: number
  hunger: number
  stress: number
  capabilities: string[]
  /** Additive day/night fields; absent until the backend supplies them. */
  sleep_state?: 'asleep' | 'waking' | 'active' | 'drowsy'
  chronotype?: 'diurnal' | 'nocturnal' | 'crepuscular' | 'cathemeral'
  /** Additive environment fields; absent until the backend supplies them. */
  compartment_id?: string
  env_comfort?: number | null
}

export interface WorldEntity {
  object_id: string
  category: string
  subtype: string
  position: [number, number, number]
  properties: Record<string, unknown>
  ecological_roles: string[]
}

export interface WorldData {
  id: string
  name: string
  biome: string
  size_m: number
  drought_factor: number
  weather: Record<string, unknown>
  render_geometry: { meshes: { id: string; kind: string; instance_count: number }[] }
  sim_geometry: {
    terrain_resolution: number
    terrain_size_m: number
    heightfield: number[][]
    water_level_m: number
    resource_zones: { id: string; resource: string; center: [number, number, number]; radius_m: number; amount: number }[]
    collision_volumes?: { id: string; kind: string; center: [number, number, number]; radius_m: number }[]
    nav_surfaces?: { id: string; kind: string; area: string; area_m2: number }[]
  }
  entities: WorldEntity[]
  zones: { id: string; name: string; kind: string; bounds: [number, number, number, number] }[]
  /** Additive backend day/night state; absent until supplied. */
  daynight?: {
    phase: 'dawn' | 'day' | 'dusk' | 'night'
    light_level: number
    solar_elevation: number
    cycle_progress: number
    sim_time_hours: number
  }
}

export const SPECIES_COLORS: Record<string, string> = {
  pikachu: '#f5c518', bulbasaur: '#4caf50', caterpie: '#8bc34a',
  pidgeotto: '#8d6e63', squirtle: '#42a5f5', oddish: '#7e57c2',
  gyarados: '#1565c0', magikarp: '#ef5350', charmander: '#ff7043',
  machop: '#bcaaa4', abra: '#ba68c8',
}

export function speciesColor(species: string): string {
  return SPECIES_COLORS[species] ?? '#9e9e9e'
}

/** Small seeded RNG for the offline procedural fallback world. */
export function mulberry32(seed: number) {
  let a = seed >>> 0
  return () => {
    a |= 0; a = (a + 0x6d2b79f5) | 0
    let t = Math.imul(a ^ (a >>> 15), 1 | a)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}
