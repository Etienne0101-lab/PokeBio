// organism3d contracts — shared shapes for movement / navigation /
// physics / interaction / bridge. Defensive normalization: backend DTOs
// and the concurrent model-manifest work may vary in field naming; every
// consumer here works from these normalized forms only. The simulation
// backend remains authoritative for biological state; this layer only
// executes spatial goals between sim ticks.

export type Vec3 = [number, number, number]

export type LocomotionFamily =
  | 'bipedal' | 'quadrupedal' | 'avian' | 'serpentine' | 'aquatic'
  | 'insectoid' | 'plant' | 'floating' | 'multi_limb' | 'amorphous'

export type SemanticAnimState =
  | 'idle' | 'sleep' | 'walk' | 'run' | 'jump' | 'swim' | 'fly' | 'feed'
  | 'drink' | 'display' | 'play' | 'react' | 'flee' | 'investigate' | 'perch'

export type SleepState = 'asleep' | 'waking' | 'active' | 'drowsy'
export type Chronotype = 'diurnal' | 'nocturnal' | 'crepuscular' | 'cathemeral'

export interface SensoryProfile {
  visionM: number
  hearingM: number
  smellM: number
  /** Data-driven special senses, labelled stubs (e.g. electroreception
   *  for electric types). Detection is implemented generically as a
   *  short-range radius sense; species truth comes from the manifest. */
  special: string[]
}

export interface ModelManifest {
  speciesId: number | null
  name: string
  locomotionFamily: LocomotionFamily
  scaleM: number
  collider: { radiusM: number; heightM: number }
  sensory: SensoryProfile
  capabilities: string[]
}

export interface SimOrganism {
  id: string
  species: string
  position: Vec3
  behavior: string
  alive: boolean
  energy: number      // 0..1 normalized (backend may send 0..100)
  hydration: number   // 0..1
  hunger: number      // 0..1, higher = hungrier
  stress: number      // 0..1
  capabilities: string[]
  sleepState: SleepState | null
  chronotype: Chronotype | null
  /** PPIL trait values when present (0..1), keyed by trait name. */
  traits: Record<string, number>
  /** Live environment compartment (persistent world), when supplied. */
  compartmentId: string | null
}

export type GoalKind =
  | 'food' | 'water' | 'rest' | 'social' | 'explore' | 'shelter'
  | 'flee' | 'perch' | 'idle'

export interface Goal {
  kind: GoalKind
  target: Vec3 | null
  targetId: string | null
  animState: SemanticAnimState
  urgency: number // 0..1
  reason: string
}

/** Experience event shape the backend memory/PPIL layer can consume.
 *  Emitted client-side when a goal completes; no backend call is made
 *  by this layer — a future sync can POST these verbatim. */
export interface ExperienceEvent {
  organism_id: string
  species: string
  kind: 'fed' | 'drank' | 'rested' | 'socialized' | 'fled' | 'explored'
    | 'displayed' | 'played' | 'perched' | 'investigated'
  valence: number // -1..1
  at: Vec3
  sim_behavior: string
  timestamp_ms: number
}

export interface Stimulus {
  kind: 'organism' | 'food' | 'water' | 'shelter' | 'obstacle' | 'sound' | 'scent'
  id: string
  species?: string
  position: Vec3
  distanceM: number
  sense: 'vision' | 'hearing' | 'smell' | 'special'
  strength: number // 0..1, falls off with distance
}

const FAMILIES: LocomotionFamily[] = [
  'bipedal', 'quadrupedal', 'avian', 'serpentine', 'aquatic',
  'insectoid', 'plant', 'floating', 'multi_limb', 'amorphous',
]

function num(v: unknown, fallback: number): number {
  const n = typeof v === 'number' ? v : Number(v)
  return Number.isFinite(n) ? n : fallback
}

function unit(v: unknown, fallback: number): number {
  let n = num(v, fallback)
  if (n > 1) n = n / 100 // backend sometimes reports percents
  return Math.max(0, Math.min(1, n))
}

function strArr(v: unknown): string[] {
  return Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : []
}

function vec3(v: unknown): Vec3 {
  if (Array.isArray(v) && v.length >= 3) return [num(v[0], 0), num(v[1], 0), num(v[2], 0)]
  if (v && typeof v === 'object') {
    const o = v as Record<string, unknown>
    return [num(o.x, 0), num(o.y, 0), num(o.z, 0)]
  }
  return [0, 0, 0]
}

/** Fallback locomotion family from capabilities/species hints when no
 *  manifest is available yet. Manifest data always wins. */
export function inferFamily(species: string, capabilities: string[]): LocomotionFamily {
  const caps = capabilities.join(' ').toLowerCase()
  if (/flight|fly|wing/.test(caps)) return 'avian'
  if (/swim|aquatic|water/.test(caps)) return 'aquatic'
  if (/hover|float|levitat/.test(caps)) return 'floating'
  const s = species.toLowerCase()
  if (/(pidgey|pidgeotto|pidgeot|spearow|fearow|zubat|golbat|farfetch|doduo|dodrio|articuno|zapdos|moltres)/.test(s)) return 'avian'
  if (/(gyarados|magikarp|squirtle|wartortle|blastoise|psyduck|golduck|poliwag|poliwhirl|poliwrath|tentacool|tentacruel|seel|dewgong|shellder|cloyster|krabby|kingler|horsea|seadra|goldeen|seaking|staryu|starmie|lapras|vaporeon|omanyte|omastar|kabuto|kabutops|dratini|dragonair)/.test(s)) return 'aquatic'
  if (/(ekans|arbok|onix|dragonite)/.test(s)) return 'serpentine'
  if (/(caterpie|metapod|butterfree|weedle|kakuna|beedrill|venonat|venomoth|paras|parasect|scyther|pinsir)/.test(s)) return 'insectoid'
  if (/(oddish|gloom|vileplume|bellsprout|weepinbell|victreebel|tangela|exeggcute|exeggutor)/.test(s)) return 'plant'
  if (/(magnemite|magneton|gastly|haunter|gengar|koffing|weezing|abra|kadabra|alakazam|mew)/.test(s)) return 'floating'
  if (/(ditto|muk|grimer)/.test(s)) return 'amorphous'
  if (/(bulbasaur|ivysaur|venusaur|vulpix|ninetales|growlithe|arcanine|ponyta|rapidash|eevee|vaporeon|jolteon|flareon|tauros|kangaskhan|rhyhorn|rhydon|nidoran|nidorina|nidorino|nidoking|nidoqueen)/.test(s)) return 'quadrupedal'
  return 'bipedal'
}

export function normalizeManifest(raw: unknown, species: string, capabilities: string[] = []): ModelManifest {
  const o = (raw && typeof raw === 'object' ? raw : {}) as Record<string, unknown>
  const collider = (o.collider && typeof o.collider === 'object' ? o.collider : {}) as Record<string, unknown>
  const sensory = (o.sensory && typeof o.sensory === 'object' ? o.sensory : {}) as Record<string, unknown>
  // Backend registry shape (M1): locomotion {family, secondary_family},
  // interaction_capabilities, sensory.extra_channels, family spelled
  // "multilimbed". Flat/frontend shapes also accepted.
  const loco = (o.locomotion && typeof o.locomotion === 'object' ? o.locomotion : {}) as Record<string, unknown>
  const famRaw = String(o.locomotion_family ?? o.locomotionFamily ?? loco.family ?? '')
    .toLowerCase().replace(/[\s-]/g, '_').replace('multilimbed', 'multi_limb')
  const manifestCaps = [...strArr(o.capabilities), ...strArr(o.interaction_capabilities)]
  const family = (FAMILIES as string[]).includes(famRaw)
    ? (famRaw as LocomotionFamily)
    : inferFamily(species, [...capabilities, ...manifestCaps])
  const scaleM = Math.max(0.1, num(o.scale_m ?? o.scaleM ?? o.height_m, 1))
  const caps = [...new Set([...capabilities, ...manifestCaps])]
  const special = [...strArr(sensory.special), ...strArr(sensory.extra_channels)]
  // Labelled data-driven stub: electric capability → electroreception.
  if (/electric/.test(caps.join(' ').toLowerCase()) && !special.includes('electroreception')) {
    special.push('electroreception')
  }
  return {
    speciesId: o.species_id != null ? num(o.species_id, 0) || null : null,
    name: typeof o.name === 'string' ? o.name : species,
    locomotionFamily: family,
    scaleM,
    collider: {
      radiusM: Math.max(0.1, num(collider.radius_m ?? collider.radiusM, scaleM * 0.4)),
      heightM: Math.max(0.2, num(collider.height_m ?? collider.heightM, scaleM)),
    },
    sensory: {
      visionM: Math.max(1, num(sensory.vision_m ?? sensory.visionM, 30)),
      hearingM: Math.max(1, num(sensory.hearing_m ?? sensory.hearingM, 20)),
      smellM: Math.max(1, num(sensory.smell_m ?? sensory.smellM, 25)),
      special,
    },
    capabilities: caps,
  }
}

export function normalizeOrganism(raw: unknown): SimOrganism {
  const o = (raw && typeof raw === 'object' ? raw : {}) as Record<string, unknown>
  const sleep = String(o.sleep_state ?? o.sleepState ?? '')
  const chrono = String(o.chronotype ?? '')
  const traitsRaw = (o.traits ?? o.personality_traits ?? o.personality) as Record<string, unknown> | undefined
  const traits: Record<string, number> = {}
  if (traitsRaw && typeof traitsRaw === 'object') {
    for (const [k, v] of Object.entries(traitsRaw)) {
      if (typeof v === 'number' && Number.isFinite(v)) traits[k] = Math.max(0, Math.min(1, v))
    }
  }
  return {
    id: String(o.id ?? o.organism_id ?? o.agent_id ?? 'unknown'),
    species: String(o.species ?? o.name ?? 'unknown'),
    position: vec3(o.position),
    behavior: String(o.behavior ?? o.behaviour ?? o.action ?? 'idle'),
    alive: o.alive !== false,
    energy: unit(o.energy, 0.7),
    hydration: unit(o.hydration, 0.7),
    hunger: unit(o.hunger, 0.3),
    stress: unit(o.stress, 0.2),
    capabilities: strArr(o.capabilities),
    sleepState: (['asleep', 'waking', 'active', 'drowsy'] as string[]).includes(sleep)
      ? (sleep as SleepState) : null,
    chronotype: (['diurnal', 'nocturnal', 'crepuscular', 'cathemeral'] as string[]).includes(chrono)
      ? (chrono as Chronotype) : null,
    traits,
    compartmentId: o.compartment_id != null ? String(o.compartment_id)
      : o.compartmentId != null ? String(o.compartmentId) : null,
  }
}
