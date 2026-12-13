// Trait-ledger / governed-merge normalization (PPIL).
//
// The canonical trait ledger merges two governed vocabularies: the
// API registry (traits proposed via inference / explicit acceptance)
// and the sim-world registry (traits crystallized from experience,
// social learning, heredity). Merges happen at run boundaries
// (snapshot isolation), conflicts are surfaced for governed
// resolution — never auto-resolved silently — and every merge
// advances a ledger version {seq, hash}.
//
// The backend surface is evolving, so every parser here is defensive:
// shapes are normalized flexibly and absent fields yield null/empty,
// letting the UI hide ledger chrome rather than invent data.

type AnyObj = Record<string, any>

export interface LedgerVersion {
  seq: string | null
  hash: string | null
}

export interface ConflictOption {
  value: unknown
  source: string | null
}

export interface TraitConflict {
  key: string
  trait: string
  field: string
  options: ConflictOption[]
  id: string | null
  raw: AnyObj
}

export interface MergeSummary {
  mergedTraits: number | null
  mergedNames: string[]
  conflictCount: number | null
  version: LedgerVersion | null
  at: string | null
}

export interface LedgerState {
  version: LedgerVersion | null
  conflicts: TraitConflict[]
  lastMerge: MergeSummary | null
  /** True when the backend reported any ledger field at all. */
  reported: boolean
}

function isObj(v: unknown): v is AnyObj {
  return typeof v === 'object' && v !== null && !Array.isArray(v)
}

function firstString(...vals: unknown[]): string | null {
  for (const v of vals) {
    if (typeof v === 'string' && v.trim()) return v
    if (typeof v === 'number' && Number.isFinite(v)) return String(v)
  }
  return null
}

/** Parse a ledger version from any plausible shape. */
export function parseLedgerVersion(input: unknown): LedgerVersion | null {
  if (input == null) return null
  if (typeof input === 'number' || typeof input === 'string') {
    return { seq: String(input), hash: null }
  }
  if (!isObj(input)) return null
  const seq = firstString(
    input.seq, input.sequence, input.version, input.revision,
    input.ledger_seq, input.merge_seq, input.index,
  )
  const hash = firstString(
    input.hash, input.content_hash, input.sha256, input.digest, input.checksum,
    input.ledger_hash, input.state_hash, input.id,
  )
  if (seq == null && hash == null) return null
  return { seq, hash }
}

export function shortHash(hash: string | null): string | null {
  if (!hash) return null
  return hash.length > 10 ? `${hash.slice(0, 10)}…` : hash
}

export function formatLedgerVersion(v: LedgerVersion | null): string | null {
  if (!v) return null
  const parts: string[] = []
  if (v.seq != null) parts.push(`seq ${v.seq}`)
  const h = shortHash(v.hash)
  if (h) parts.push(`#${h}`)
  return parts.length ? parts.join(' · ') : null
}

function normalizeConflict(raw: unknown, index: number): TraitConflict | null {
  if (!isObj(raw)) return null
  const trait = firstString(raw.trait, raw.name, raw.trait_name) ?? 'unknown trait'
  const field = firstString(raw.field, raw.attribute, raw.property) ?? 'value'
  const options: ConflictOption[] = []

  const sources: unknown[] = Array.isArray(raw.sources) ? raw.sources : []
  if (Array.isArray(raw.values)) {
    raw.values.forEach((entry: unknown, i: number) => {
      if (isObj(entry) && 'value' in entry) {
        options.push({
          value: entry.value,
          source: firstString(entry.source, entry.origin, entry.registry, sources[i]),
        })
      } else {
        options.push({ value: entry, source: firstString(sources[i]) })
      }
    })
  }
  // Named-side shapes: {api_value, world_value}, {local, remote}, …
  const sides: Array<[string, string[]]> = [
    ['api', ['api_value', 'api']],
    ['world', ['world_value', 'world', 'sim_value', 'simulation_value']],
    ['local', ['local_value', 'local']],
    ['remote', ['remote_value', 'remote']],
    ['left', ['left_value', 'left']],
    ['right', ['right_value', 'right']],
    ['side A', ['a_value', 'a']],
    ['side B', ['b_value', 'b']],
    ['current', ['current_value', 'current']],
    ['incoming', ['incoming_value', 'incoming']],
  ]
  if (options.length === 0) {
    for (const [label, keys] of sides) {
      for (const k of keys) {
        if (k in raw && raw[k] !== undefined) {
          options.push({ value: raw[k], source: label })
          break
        }
      }
    }
  }
  const id = firstString(raw.id, raw.conflict_id)
  return { key: id ?? `${trait}:${field}:${index}`, trait, field, options, id, raw }
}

export function normalizeConflicts(input: unknown): TraitConflict[] {
  if (!Array.isArray(input)) return []
  return input
    .map((c, i) => normalizeConflict(c, i))
    .filter((c): c is TraitConflict => c !== null)
}

function countOrNames(v: unknown): { count: number | null; names: string[] } {
  if (typeof v === 'number') return { count: v, names: [] }
  if (Array.isArray(v)) {
    const names = v
      .map((e) => (typeof e === 'string' ? e : isObj(e) ? firstString(e.name, e.trait) : null))
      .filter((n): n is string => n !== null)
    return { count: v.length, names }
  }
  return { count: null, names: [] }
}

/** Normalize a merge response (or a stored last-merge summary). */
export function normalizeMergeSummary(input: unknown): MergeSummary | null {
  if (!isObj(input)) return null
  const merged = countOrNames(
    input.merged_traits ?? input.merged ?? input.traits_merged ?? input.merged_count,
  )
  const conflictsRaw = input.conflicts ?? input.pending_conflicts ?? input.conflict_count
  const conflictCount = typeof conflictsRaw === 'number'
    ? conflictsRaw
    : Array.isArray(conflictsRaw) ? conflictsRaw.length : null
  const version = parseLedgerVersion(
    input.ledger_version ?? input.version ?? input.new_version ?? input.ledger,
  )
  const at = firstString(input.at, input.merged_at, input.timestamp, input.time)
  if (merged.count == null && conflictCount == null && version == null && at == null) {
    return null
  }
  return {
    mergedTraits: merged.count,
    mergedNames: merged.names,
    conflictCount,
    version,
    at,
  }
}

/** Extract ledger state from a GET /personality/traits payload. */
export function extractLedger(registry: AnyObj | null): LedgerState {
  const empty: LedgerState = { version: null, conflicts: [], lastMerge: null, reported: false }
  if (!isObj(registry)) return empty
  const ledger = isObj(registry.ledger) ? registry.ledger : {}
  const version = parseLedgerVersion(
    registry.ledger_version ?? ledger.version ?? ledger.ledger_version ??
    (registry.ledger_seq != null || registry.ledger_hash != null
      ? { seq: registry.ledger_seq, hash: registry.ledger_hash }
      : null),
  )
  const conflicts = normalizeConflicts(
    registry.pending_conflicts ?? registry.conflicts ??
    ledger.pending_conflicts ?? ledger.conflicts,
  )
  const lastMerge = normalizeMergeSummary(
    registry.last_merge ?? ledger.last_merge ?? registry.merge_summary ?? ledger.merge_summary,
  )
  const reported = version != null || lastMerge != null ||
    'pending_conflicts' in registry || 'conflicts' in registry || 'ledger' in registry
  return { version, conflicts, lastMerge, reported }
}

export type TraitOrigin = 'api' | 'world' | 'merged'

const API_SOURCE = /api|inference|explicit|accept|manual|proposed|interpret/
const WORLD_SOURCE = /world|sim|experience|social|mutation|hered|crystal|tick|evolution|learn/

function classifySource(s: string): TraitOrigin | null {
  const v = s.toLowerCase()
  if (/merged|both|ledger/.test(v)) return 'merged'
  const api = API_SOURCE.test(v)
  const world = WORLD_SOURCE.test(v)
  if (api && world) return 'merged'
  if (api) return 'api'
  if (world) return 'world'
  return null
}

/**
 * Origin badge for a trait row, from whatever provenance the backend
 * reports. Null when nothing is reported — the UI shows no badge
 * rather than guessing. Core traits get no origin badge.
 */
export function traitOrigin(t: AnyObj): TraitOrigin | null {
  if (!isObj(t) || t.kind === 'core') return null
  if (t.merged === true) return 'merged'
  const found = new Set<TraitOrigin>()
  const consider = (v: unknown) => {
    if (typeof v === 'string') {
      const c = classifySource(v)
      if (c) found.add(c)
    } else if (Array.isArray(v)) {
      v.forEach(consider)
    }
  }
  consider(t.origin)
  consider(t.source)
  consider(t.sources)
  consider(t.origins)
  if (isObj(t.provenance)) {
    consider(t.provenance.origin)
    consider(t.provenance.source)
    consider(t.provenance.sources)
    consider(t.provenance.origins)
    if (t.provenance.merged === true) found.add('merged')
  }
  if (found.has('merged') || (found.has('api') && found.has('world'))) return 'merged'
  if (found.has('api')) return 'api'
  if (found.has('world')) return 'world'
  return null
}

export const ORIGIN_LABEL: Record<TraitOrigin, string> = {
  api: 'API-proposed',
  world: 'world-crystallized',
  merged: 'merged',
}

export function formatConflictValue(v: unknown): string {
  if (v === null || v === undefined) return '—'
  const s = typeof v === 'object' ? JSON.stringify(v) : String(v)
  return s.length > 80 ? `${s.slice(0, 80)}…` : s
}
