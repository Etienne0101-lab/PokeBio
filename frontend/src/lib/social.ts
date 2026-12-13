// OSIA / PUCP frontend contracts — defensive normalization.
//
// Backend agents are building the Organic Social Intelligence and
// Universal Pokémon Communication Protocol APIs concurrently, so every
// shape here is normalized from several plausible variants (wrapped
// payloads, alternate field names, nested/flat vectors). Nothing in
// this module invents data: absent fields stay absent, and callers
// render honest empty states. Natural-language "translations" are
// explanatory interpretations of structured semantic events — never a
// claim that an organism literally spoke English.

export type AnyObj = Record<string, any>

const isObj = (v: unknown): v is AnyObj =>
  typeof v === 'object' && v !== null && !Array.isArray(v)

export function asArray(payload: unknown, keys: string[] = []): AnyObj[] {
  if (Array.isArray(payload)) return payload.filter(isObj)
  if (isObj(payload)) {
    for (const k of keys) {
      if (Array.isArray(payload[k])) return payload[k].filter(isObj)
    }
    // Single-object payloads that look like one record.
    if (payload.id || payload.message_id || payload.organism_id) return [payload]
  }
  return []
}

export const str = (v: unknown): string | undefined =>
  typeof v === 'string' && v.trim() ? v : undefined

export const num = (v: unknown): number | undefined => {
  const n = typeof v === 'string' ? Number(v) : v
  return typeof n === 'number' && Number.isFinite(n) ? n : undefined
}

export const bool = (v: unknown): boolean | undefined =>
  typeof v === 'boolean' ? v : undefined

/** Record of finite numbers from an object (emotion/personality maps). */
export function numRecord(v: unknown): Record<string, number> {
  if (!isObj(v)) return {}
  const out: Record<string, number> = {}
  for (const [k, val] of Object.entries(v)) {
    const n = num(val)
    if (n !== undefined) out[k] = n
  }
  return out
}

export const pretty = (s?: string): string =>
  (s ?? '').replace(/[_-]+/g, ' ').trim()

export const titleCase = (s?: string): string =>
  pretty(s).replace(/\b\w/g, (c) => c.toUpperCase())

/** Short display label for an organism id, e.g. pikachu_001 → Pikachu 001. */
export function organismLabel(id?: string, species?: string): string {
  if (!id) return species ? titleCase(species) : 'Unknown organism'
  const m = id.match(/^([a-z][a-z-]*?)[_-]?(\d+)$/i)
  if (m) return `${titleCase(species ?? m[1])} ${m[2]}`
  return titleCase(species ?? id)
}

// ---------------------------------------------------------------------
// Communication events (PUCP)
// ---------------------------------------------------------------------

export interface CommEvent {
  id: string
  senderId: string
  senderSpecies?: string
  receivers: string[]
  receiverSpecies?: string
  tick?: number
  intentPrimary?: string
  intentSecondary?: string
  target?: string
  urgency?: number
  modalities: string[]
  signalId?: string
  emotionalContext: Record<string, number>
  relationshipContext?: string
  recognized?: boolean
  meaning?: string
  confidence?: number
  responseBehavior?: string
  responseSuccess?: boolean
  raw: AnyObj
}

export function normalizeCommEvent(raw: AnyObj, index = 0): CommEvent {
  const intent = isObj(raw.semantic_intent) ? raw.semantic_intent
    : isObj(raw.intent) ? raw.intent : {}
  const signal = isObj(raw.signal) ? raw.signal : {}
  const interp = isObj(raw.receiver_interpretation) ? raw.receiver_interpretation
    : isObj(raw.interpretation) ? raw.interpretation : {}
  const response = isObj(raw.response) ? raw.response : {}
  const receiversRaw = raw.receivers ?? raw.receiver_ids ?? raw.receiver_id ?? raw.receiver
  const receivers = (Array.isArray(receiversRaw) ? receiversRaw : [receiversRaw])
    .map((r) => (isObj(r) ? str(r.id ?? r.organism_id) : str(r)))
    .filter((r): r is string => Boolean(r))
  const modalitiesRaw = signal.modalities ?? signal.modality ?? raw.modalities
  return {
    id: str(raw.message_id ?? raw.id ?? raw.event_id) ?? `event-${index}`,
    senderId: str(raw.sender_id ?? raw.sender ?? raw.from_id) ?? 'unknown',
    senderSpecies: str(raw.sender_species ?? raw.species),
    receivers,
    receiverSpecies: str(raw.receiver_species),
    tick: num(raw.tick ?? raw.timestamp ?? raw.sim_tick ?? raw.time),
    intentPrimary: str(intent.primary ?? intent.intent ?? raw.intent_primary ?? raw.primary_intent),
    intentSecondary: str(intent.secondary ?? raw.intent_secondary),
    target: str(intent.target ?? raw.target),
    urgency: num(intent.urgency ?? raw.urgency),
    modalities: (Array.isArray(modalitiesRaw) ? modalitiesRaw : [modalitiesRaw])
      .map((m) => str(m)).filter((m): m is string => Boolean(m)),
    signalId: str(signal.signal_id ?? signal.id ?? raw.signal_id),
    emotionalContext: numRecord(raw.emotional_context ?? raw.emotion ?? raw.emotional_state),
    relationshipContext: str(raw.relationship_context ?? raw.relationship),
    recognized: bool(interp.recognized ?? interp.understood ?? raw.recognized),
    meaning: str(interp.meaning ?? interp.semantic_meaning ?? raw.meaning),
    confidence: num(interp.confidence ?? raw.confidence),
    responseBehavior: str(response.behavior ?? response.behaviour ?? response.action),
    responseSuccess: bool(response.success ?? response.succeeded),
    raw,
  }
}

export function normalizeCommEvents(payload: unknown): CommEvent[] {
  return asArray(payload, ['events', 'messages', 'communications', 'items', 'results'])
    .map(normalizeCommEvent)
    .sort((a, b) => (b.tick ?? 0) - (a.tick ?? 0))
}

/**
 * Explanatory English interpretation of a structured semantic event.
 * Deterministic template from intent/target/urgency — labelled in the
 * UI as interpretation, not literal speech.
 */
export function translateEvent(ev: CommEvent): string {
  const key = `${ev.intentPrimary ?? ''} ${ev.meaning ?? ''} ${ev.target ?? ''}`.toLowerCase()
  const urgent = (ev.urgency ?? 0) >= 0.7
  const rules: [RegExp, string][] = [
    [/resource|food|forag/, 'There is food over here — come and see.'],
    [/water|drink/, 'Water is this way.'],
    [/shelter|rest|sleep/, 'This is a safe place to rest.'],
    [/danger|warning|predator|alarm/, urgent ? 'Danger — move now!' : 'Careful, something dangerous is near.'],
    [/threat|territor|warning_display|defend/, 'Keep your distance — this is my space.'],
    [/greet|hello|acknowledg/, 'Hello — I recognise you.'],
    [/invit|play|social/, 'Come and join me.'],
    [/follow|lead|come/, 'Follow me.'],
    [/help|assist|rescue/, urgent ? 'Help — I need you now!' : 'I could use some help here.'],
    [/share|cooperat|together/, 'Let us share this.'],
    [/court|mate|attract/, 'I am interested in you.'],
    [/parent|offspring|care|protect/, 'Stay close — I will look after you.'],
    [/surrender|submit|appease/, 'I mean no harm — I yield.'],
    [/leave|depart|go_away/, 'I am leaving now.'],
    [/wait|stay/, 'Wait here with me.'],
    [/curios|investigat|interest|discover/, 'There is something interesting over here.'],
    [/fear|afraid|distress/, 'I am frightened.'],
    [/happy|content|affection|bond/, 'I am glad you are here.'],
    [/anger|frustrat/, 'I am frustrated — back off.'],
  ]
  for (const [re, text] of rules) if (re.test(key)) return text
  if (ev.meaning) return `Signal interpreted as: ${pretty(ev.meaning)}.`
  if (ev.intentPrimary) return `Intent: ${pretty(ev.intentPrimary)}${ev.target ? ` (${pretty(ev.target)})` : ''}.`
  return 'Signal recorded; meaning not yet interpreted.'
}

// ---------------------------------------------------------------------
// Conventions + repertoire
// ---------------------------------------------------------------------

export interface Convention {
  id: string
  signalId?: string
  meaning?: string
  species?: string
  understoodBy: string[]
  strength?: number
  uses?: number
  origin?: string
  raw: AnyObj
}

export function normalizeConventions(payload: unknown): Convention[] {
  return asArray(payload, ['conventions', 'items', 'results']).map((raw, i) => {
    const understood = raw.understood_by ?? raw.understoodBy ?? raw.known_by ?? raw.organisms
    return {
      id: str(raw.id ?? raw.convention_id ?? raw.signal_id) ?? `convention-${i}`,
      signalId: str(raw.signal_id ?? raw.signal),
      meaning: str(raw.meaning ?? raw.semantic_meaning ?? raw.intent ?? raw.primary),
      species: str(raw.species ?? raw.origin_species),
      understoodBy: (Array.isArray(understood) ? understood : [])
        .map((u) => (isObj(u) ? str(u.id ?? u.organism_id ?? u.species) : str(u)))
        .filter((u): u is string => Boolean(u)),
      strength: num(raw.strength ?? raw.confidence ?? raw.reliability),
      uses: num(raw.uses ?? raw.use_count ?? raw.observations ?? raw.count),
      origin: str(raw.origin ?? raw.originated_by ?? raw.source),
      raw,
    }
  })
}

export interface RepertoireSignal {
  signalId: string
  modalities: string[]
  meaning?: string
  raw: AnyObj
}

export function normalizeRepertoire(payload: unknown): RepertoireSignal[] {
  const list = asArray(payload, ['signals', 'repertoire', 'items'])
  return list.map((raw, i) => ({
    signalId: str(raw.signal_id ?? raw.id ?? raw.name) ?? `signal-${i}`,
    modalities: (Array.isArray(raw.modalities) ? raw.modalities : [raw.modality])
      .map((m) => str(m)).filter((m): m is string => Boolean(m)),
    meaning: str(raw.meaning ?? raw.intent ?? raw.semantic_meaning),
    raw,
  }))
}

// ---------------------------------------------------------------------
// Social network / relationships / groups
// ---------------------------------------------------------------------

export interface RelVector {
  trust?: number
  affection?: number
  fear?: number
  hostility?: number
  cooperation?: number
  familiarity?: number
  respect?: number
  dependency?: number
  competition?: number
}

export const REL_KEYS: (keyof RelVector)[] = [
  'trust', 'affection', 'fear', 'hostility', 'cooperation',
  'familiarity', 'respect', 'dependency', 'competition',
]

export function relVector(raw: AnyObj): RelVector {
  const src = isObj(raw.vector) ? raw.vector
    : isObj(raw.relationship) ? raw.relationship : raw
  const out: RelVector = {}
  for (const k of REL_KEYS) {
    const n = num(src[k])
    if (n !== undefined) out[k] = n
  }
  return out
}

export interface NetworkNode {
  id: string
  species?: string
  label: string
  degree: number
  /** Live OSIA node fields (network_view): dominant emotion name,
   *  valence -1..1, group id. Absent on older backends. */
  dominantEmotion?: string
  valence?: number
  groupId?: string
}

export interface NetworkEdge {
  source: string
  target: string
  vector: RelVector
  types: string[]
  interactions?: number
  affinity?: number
  /** parent|offspring|sibling|mate when the edge is kinship. */
  kinship?: string
}

/** Overall bond strength 0..1 for opacity/weight ranking. */
export function edgeStrength(e: NetworkEdge): number {
  const v = e.vector
  return Math.min(1, Math.max(
    Math.abs(e.affinity ?? 0), v.trust ?? 0, v.affection ?? 0,
    v.hostility ?? 0, v.fear ?? 0, (v.familiarity ?? 0) * 0.8,
    v.cooperation ?? 0))
}

export function normalizeNetwork(payload: unknown): { nodes: NetworkNode[]; edges: NetworkEdge[] } {
  const root = isObj(payload) ? payload : {}
  const rawEdges = asArray(root.edges ?? root.relationships ?? root.links, ['edges', 'relationships'])
  const edges: NetworkEdge[] = rawEdges.map((raw) => ({
    // Live backend shape is source_id/target_id with a flat vector.
    source: str(raw.source_id ?? raw.source ?? raw.from_id ?? raw.from
      ?? raw.organism_a ?? raw.a_id ?? raw.sender_id) ?? '',
    target: str(raw.target_id ?? raw.target ?? raw.to_id ?? raw.to
      ?? raw.organism_b ?? raw.b_id ?? raw.receiver_id) ?? '',
    vector: relVector(raw),
    types: (Array.isArray(raw.types) ? raw.types : [raw.type ?? raw.relationship_type])
      .map((t) => str(t)).filter((t): t is string => Boolean(t)),
    interactions: num(raw.interaction_count ?? raw.interactions),
    affinity: num(raw.affinity),
    kinship: str(raw.kinship),
  })).filter((e) => e.source && e.target && e.source !== e.target)

  const degree = new Map<string, number>()
  for (const e of edges) {
    degree.set(e.source, (degree.get(e.source) ?? 0) + 1)
    degree.set(e.target, (degree.get(e.target) ?? 0) + 1)
  }
  const rawNodes = asArray(root.nodes ?? root.organisms, ['nodes', 'organisms'])
  const seen = new Map<string, NetworkNode>()
  for (const raw of rawNodes) {
    const id = str(raw.id ?? raw.organism_id)
    if (!id) continue
    const species = str(raw.species)
    seen.set(id, {
      id, species, label: organismLabel(id, species),
      degree: degree.get(id) ?? 0,
      dominantEmotion: str(raw.dominant_emotion ?? raw.dominantEmotion),
      valence: num(raw.valence),
      groupId: str(raw.group_id ?? raw.groupId),
    })
  }
  for (const id of degree.keys()) {
    if (!seen.has(id)) seen.set(id, { id, label: organismLabel(id), degree: degree.get(id) ?? 0 })
  }
  return { nodes: [...seen.values()], edges }
}

export interface SocialGroup {
  id: string
  name: string
  kind?: string
  members: string[]
}

export function normalizeGroups(payload: unknown): SocialGroup[] {
  return asArray(payload, ['groups', 'items']).map((raw, i) => ({
    id: str(raw.id ?? raw.group_id) ?? `group-${i}`,
    name: str(raw.name ?? raw.label) ?? `Group ${i + 1}`,
    kind: str(raw.kind ?? raw.type ?? raw.group_type),
    members: (Array.isArray(raw.members ?? raw.member_ids) ? (raw.members ?? raw.member_ids) : [])
      .map((m: unknown) => (isObj(m) ? str(m.id ?? m.organism_id) : str(m)))
      .filter((m: string | undefined): m is string => Boolean(m)),
  }))
}

// ---------------------------------------------------------------------
// Organism social profile (emotion / personality / relationships)
// ---------------------------------------------------------------------

export interface RelationshipEntry {
  otherId: string
  otherSpecies?: string
  vector: RelVector
  types: string[]
  interactions?: number
  positive?: number
  negative?: number
  lastTick?: number
}

export interface MemoryEntry {
  id: string
  event: string
  participants: string[]
  tick?: number
  strength?: number
  valence?: number
  raw: AnyObj
}

export interface OrganismSocial {
  id: string
  species?: string
  vad: { valence?: number; arousal?: number; dominance?: number }
  emotions: Record<string, number>
  temperament: Record<string, number>
  disposition: Record<string, number>
  relationships: RelationshipEntry[]
  memories: MemoryEntry[]
  groups: string[]
  raw: AnyObj
}

export function normalizeOrganismSocial(payload: unknown, fallbackId = ''): OrganismSocial | null {
  if (!isObj(payload)) return null
  const root = isObj(payload.organism) ? { ...payload, ...payload.organism } : payload
  const emotion = isObj(root.emotion) ? root.emotion
    : isObj(root.emotional_state) ? root.emotional_state
    : isObj(root.emotions) ? root.emotions : {}
  const personality = isObj(root.personality) ? root.personality : {}
  const temperament = numRecord(personality.temperament ?? root.temperament)
  const disposition = numRecord(
    personality.disposition ?? root.disposition
    // Flat personality map: treat as disposition when no split supplied.
    ?? (Object.keys(temperament).length === 0 ? personality : {}))
  const emotions = numRecord(emotion.discrete ?? emotion.dimensions ?? emotion)
  delete emotions.valence; delete emotions.arousal; delete emotions.dominance
  const rels = asArray(root.relationships, ['relationships']).map((raw) => ({
    // Live shape: source_id is this organism, target_id the other.
    otherId: str(raw.other_id ?? raw.target_id ?? raw.target ?? raw.organism_b ?? raw.id) ?? 'unknown',
    otherSpecies: str(raw.other_species ?? raw.species),
    vector: relVector(raw),
    types: (Array.isArray(raw.types) ? raw.types : [raw.type ?? raw.relationship_type])
      .map((t) => str(t)).filter((t): t is string => Boolean(t)),
    interactions: num(raw.interaction_count ?? raw.interactions),
    positive: num(raw.positive_interactions ?? raw.positive),
    negative: num(raw.negative_interactions ?? raw.negative),
    lastTick: num(raw.last_interaction_tick ?? raw.last_tick ?? raw.last_interaction),
  }))
  const memories = asArray(root.memories ?? root.memory ?? root.events, ['memories', 'events'])
    .map((raw, i) => ({
      id: str(raw.id ?? raw.event_id) ?? `memory-${i}`,
      event: str(raw.event ?? raw.type ?? raw.kind ?? raw.description) ?? 'event',
      participants: (Array.isArray(raw.participants) ? raw.participants : [])
        .map((p: unknown) => str(p)).filter((p: string | undefined): p is string => Boolean(p)),
      tick: num(raw.tick ?? raw.timestamp),
      strength: num(raw.memory_strength ?? raw.strength ?? raw.importance),
      valence: num(raw.valence ?? (isObj(raw.emotional_response) ? raw.emotional_response.valence : undefined)),
      raw,
    }))
  return {
    id: str(root.id ?? root.organism_id) ?? fallbackId,
    species: str(root.species),
    vad: {
      valence: num(emotion.valence ?? root.valence),
      arousal: num(emotion.arousal ?? root.arousal),
      dominance: num(emotion.dominance ?? root.dominance),
    },
    emotions,
    temperament,
    disposition,
    relationships: rels,
    memories,
    groups: (Array.isArray(root.groups) ? root.groups : [])
      .map((g: unknown) => (isObj(g) ? str(g.name ?? g.id) : str(g)))
      .filter((g: string | undefined): g is string => Boolean(g)),
    raw: root,
  }
}

/** Edge colour: trust/affection green, hostility/fear red, else grey. */
export function edgeColor(v: RelVector): string {
  const warm = Math.max(v.trust ?? 0, v.affection ?? 0, v.cooperation ?? 0)
  const cold = Math.max(v.hostility ?? 0, v.fear ?? 0)
  if (warm >= 0.35 && warm >= cold) return '#4caf50'
  if (cold >= 0.35 && cold > warm) return '#ef5350'
  return '#9e9e9e'
}

export function edgeWeight(v: RelVector): number {
  const m = Math.max(
    v.trust ?? 0, v.affection ?? 0, v.hostility ?? 0,
    v.fear ?? 0, v.familiarity ?? 0, v.cooperation ?? 0)
  return 1 + Math.min(1, Math.abs(m)) * 2.5
}
