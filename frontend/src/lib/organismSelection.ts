// organismSelection — which living organisms populate the 3D world.
//
// The persistent population (168+ and growing) all keep simulating
// backend-side; the 3D habitat renders a selected subset so phones
// stay fast and the bounded terrain stays uncrowded. Selection
// persists in localStorage; default is species representatives.
// Presets draw on live data only (roster, /social/groups,
// /social/network) — family/kin only when the roster carries
// parent fields, otherwise the preset is honestly unavailable.
import type { WorldAgentState } from '../visualization/worldTypes'

const API_BASE = import.meta.env.VITE_API_BASE || '/api/v1'
const STORAGE_KEY = 'pokebio-3d-selection-v1'

/** Comfortable autonomous-render budget on a phone. */
export const RENDER_BUDGET = 36
/** Above this, density/performance warning (never silent dropping). */
export const DENSITY_WARN = 48

export interface StoredSelection {
  ids: string[]
  label: string
}

export function loadStoredSelection(): StoredSelection | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as StoredSelection
    if (!Array.isArray(parsed.ids)) return null
    return { ids: parsed.ids.filter((x) => typeof x === 'string'),
      label: String(parsed.label ?? 'Custom selection') }
  } catch {
    return null
  }
}

export function storeSelection(sel: StoredSelection): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(sel))
  } catch { /* private mode — selection just won't persist */ }
}

/** Add one organism (Observatory deep link) to the stored selection. */
export function addToStoredSelection(id: string): void {
  const current = loadStoredSelection()
  const ids = new Set(current?.ids ?? [])
  ids.add(id)
  storeSelection({ ids: [...ids], label: current?.label ?? 'Custom selection' })
}

export function aliveAgents(agents: WorldAgentState[]): WorldAgentState[] {
  return agents.filter((a) => a.alive)
}

/** 1–2 per species, spread across compartments, capped. */
export function representatives(
  agents: WorldAgentState[], perSpecies = 2, cap = RENDER_BUDGET,
): string[] {
  const bySpecies = new Map<string, WorldAgentState[]>()
  for (const a of aliveAgents(agents)) {
    const list = bySpecies.get(a.species) ?? []
    list.push(a)
    bySpecies.set(a.species, list)
  }
  const picked: string[] = []
  // Round-robin by species so every species is represented first.
  for (let round = 0; round < perSpecies; round++) {
    for (const list of bySpecies.values()) {
      if (picked.length >= cap) return picked
      const candidate = list[round]
      if (candidate) picked.push(candidate.id)
    }
  }
  return picked
}

export function byCompartment(
  agents: WorldAgentState[], compartmentId: string, cap = 60,
): string[] {
  return aliveAgents(agents)
    .filter((a) => a.compartment_id === compartmentId)
    .slice(0, cap)
    .map((a) => a.id)
}

export function randomSample(
  agents: WorldAgentState[], count = RENDER_BUDGET,
): string[] {
  const pool = [...aliveAgents(agents)]
  for (let i = pool.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1))
    ;[pool[i], pool[j]] = [pool[j], pool[i]]
  }
  return pool.slice(0, count).map((a) => a.id)
}

/** Parent fields, when the roster carries them (defensive). */
export function kinOf(
  agents: WorldAgentState[], id: string,
): string[] | null {
  const raw = agents as unknown as Record<string, unknown>[]
  const parentOf = (a: Record<string, unknown>) =>
    [a.parent_id, a.mother_id, a.father_id, a.parent_a_id, a.parent_b_id]
      .filter((v) => typeof v === 'string') as string[]
  const self = raw.find((a) => a.id === id)
  if (!self) return null
  const parents = parentOf(self)
  const children = raw.filter((a) => parentOf(a).includes(id))
    .map((a) => String(a.id))
  const siblings = parents.length
    ? raw.filter((a) => a.id !== id
        && parentOf(a).some((p) => parents.includes(p)))
        .map((a) => String(a.id))
    : []
  const kin = [...new Set([id, ...parents, ...children, ...siblings])]
  const aliveIds = new Set(aliveAgents(agents).map((a) => a.id))
  const living = kin.filter((k) => aliveIds.has(k))
  return living.length > 1 ? living : null
}

export interface SocialGroupOption {
  id: string
  label: string
  memberIds: string[]
}

/** Groups from GET /social/groups (defensive shapes). */
export async function fetchSocialGroups(): Promise<SocialGroupOption[]> {
  try {
    const r = await fetch(`${API_BASE}/social/groups`)
    if (!r.ok) return []
    const data = await r.json() as Record<string, any>
    const groups = Array.isArray(data) ? data
      : Array.isArray(data.groups) ? data.groups : []
    return groups.map((g: any, i: number) => {
      const members = g.member_ids ?? g.members ?? g.organism_ids ?? []
      const memberIds = (Array.isArray(members) ? members : [])
        .map((m: any) => String(typeof m === 'string' ? m : m?.id ?? m?.organism_id ?? ''))
        .filter(Boolean)
      return {
        id: String(g.id ?? g.group_id ?? `group-${i}`),
        label: String(g.name ?? g.label
          ?? `Group ${i + 1} (${memberIds.length} members)`),
        memberIds,
      }
    }).filter((g: SocialGroupOption) => g.memberIds.length > 0)
  } catch {
    return []
  }
}

/** Most-connected hubs from GET /social/network degree. */
export async function fetchHubIds(
  agents: WorldAgentState[], count = RENDER_BUDGET,
): Promise<string[]> {
  try {
    const r = await fetch(`${API_BASE}/social/network`)
    if (!r.ok) return []
    const data = await r.json() as Record<string, any>
    const edges = data.edges ?? data.relationships ?? data.links ?? []
    if (!Array.isArray(edges)) return []
    const degree = new Map<string, number>()
    for (const e of edges) {
      const src = String(e?.source_id ?? e?.source ?? e?.from ?? '')
      const tgt = String(e?.target_id ?? e?.target ?? e?.to ?? '')
      if (src) degree.set(src, (degree.get(src) ?? 0) + 1)
      if (tgt) degree.set(tgt, (degree.get(tgt) ?? 0) + 1)
    }
    const aliveIds = new Set(aliveAgents(agents).map((a) => a.id))
    return [...degree.entries()]
      .filter(([id]) => aliveIds.has(id))
      .sort((a, b) => b[1] - a[1])
      .slice(0, count)
      .map(([id]) => id)
  } catch {
    return []
  }
}
