// BehaviorActionAdapter — behaviour-to-action bridge. Maps backend
// behaviour strings + physiology needs + PPIL personality + sleep/
// chronotype state to a spatial Goal and semantic animation state.
// The backend remains authoritative for *why*; this layer decides
// *where/how* between sim ticks and emits experience events on goal
// completion in a shape backend memory can consume (see contracts).
import type {
  ExperienceEvent, Goal, GoalKind, SemanticAnimState, SimOrganism,
  Stimulus, Vec3,
} from './contracts'

export interface AffordancePoint {
  id: string
  position: Vec3
  /** Environment compartment the point belongs to, when known. */
  compartment?: string | null
}

export interface WorldAffordances {
  food: AffordancePoint[]
  water: AffordancePoint[]
  shelter: AffordancePoint[]
  perch: AffordancePoint[]
  /** Social gathering points (navmesh interaction points). */
  gathering?: AffordancePoint[]
  boundsM: number
}

const BEHAVIOR_GOAL: Record<string, { kind: GoalKind; anim: SemanticAnimState }> = {
  seek_food: { kind: 'food', anim: 'feed' },
  forage: { kind: 'food', anim: 'feed' },
  feed: { kind: 'food', anim: 'feed' },
  hunt: { kind: 'food', anim: 'feed' },
  seek_water: { kind: 'water', anim: 'drink' },
  drink: { kind: 'water', anim: 'drink' },
  seek_shelter: { kind: 'shelter', anim: 'idle' },
  seek_light: { kind: 'explore', anim: 'investigate' },
  rest: { kind: 'rest', anim: 'sleep' },
  recover_energy: { kind: 'rest', anim: 'sleep' },
  sleep: { kind: 'rest', anim: 'sleep' },
  social: { kind: 'social', anim: 'play' },
  socialize: { kind: 'social', anim: 'play' },
  communicate: { kind: 'social', anim: 'display' },
  groom: { kind: 'social', anim: 'play' },
  play: { kind: 'social', anim: 'play' },
  display: { kind: 'social', anim: 'display' },
  explore: { kind: 'explore', anim: 'investigate' },
  explore_territory: { kind: 'explore', anim: 'investigate' },
  investigate_environment: { kind: 'explore', anim: 'investigate' },
  investigate: { kind: 'explore', anim: 'investigate' },
  escape_threat: { kind: 'flee', anim: 'flee' },
  flee: { kind: 'flee', anim: 'flee' },
  perch: { kind: 'perch', anim: 'perch' },
}

function nearest(
  pos: Vec3, items: AffordancePoint[], compartmentId?: string | null,
): { id: string; position: Vec3; dist: number } | null {
  let best: { id: string; position: Vec3; dist: number } | null = null
  let bestScore = Infinity
  for (const it of items) {
    const dist = Math.hypot(it.position[0] - pos[0], it.position[2] - pos[2])
    // Compartment-aware: destinations in the organism's own live
    // compartment are preferred (its comfort zone), not exclusive.
    const score = compartmentId && it.compartment === compartmentId
      ? dist * 0.55 : dist
    if (score < bestScore) { bestScore = score; best = { ...it, dist } }
  }
  return best
}

/** Deterministic pseudo-random from id+seed (stable explore targets). */
function hash01(s: string): number {
  let h = 2166136261
  for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619) }
  return ((h >>> 0) % 10000) / 10000
}

export class BehaviorActionAdapter {
  private goalSeed = 0

  /** Choose the current goal. Physiology hard-overrides personality:
   *  exhaustion/thirst/hunger outrank social/explore; sleep state
   *  stops movement entirely. Personality tilts optional choices. */
  chooseGoal(
    org: SimOrganism, stimuli: Stimulus[], afford: WorldAffordances,
    lightLevel = 1,
  ): Goal {
    if (!org.alive) return { kind: 'idle', target: null, targetId: null, animState: 'idle', urgency: 0, reason: 'dead' }
    if (org.sleepState === 'asleep') {
      return { kind: 'rest', target: org.position, targetId: null, animState: 'sleep', urgency: 1, reason: 'asleep' }
    }
    const traits = org.traits
    const sociability = traits.sociability ?? 0.5
    const curiosity = traits.curiosity ?? 0.5
    const courage = traits.courage ?? 0.5
    const playfulness = traits.playfulness ?? 0.5

    // Threat response: strong nearby organism stimulus + stress, gated
    // by courage (brave individuals display instead of fleeing).
    const threat = stimuli.find((s) =>
      s.kind === 'organism' && s.species && s.species !== org.species &&
      s.distanceM < 10 && s.strength > 0.55)
    if (threat && org.stress > 0.55) {
      if (courage > 0.68 && org.energy > 0.35) {
        return { kind: 'social', target: threat.position, targetId: threat.id, animState: 'display', urgency: 0.85, reason: 'threat display (courage)' }
      }
      return { kind: 'flee', target: threat.position, targetId: threat.id, animState: 'flee', urgency: 0.95, reason: 'escape threat' }
    }

    // Hard physiology needs.
    if (org.hydration < 0.3) {
      const w = nearest(org.position, afford.water, org.compartmentId)
      if (w) return { kind: 'water', target: w.position, targetId: w.id, animState: 'drink', urgency: 0.95, reason: 'thirst' }
    }
    if (org.hunger > 0.72) {
      const f = nearest(org.position, afford.food, org.compartmentId)
      if (f) return { kind: 'food', target: f.position, targetId: f.id, animState: 'feed', urgency: 0.9, reason: 'hunger' }
    }
    if (org.energy < 0.18 || org.sleepState === 'drowsy') {
      const s = nearest(org.position, afford.shelter, org.compartmentId)
      return {
        kind: 'rest', target: s?.position ?? org.position, targetId: s?.id ?? null,
        animState: 'sleep', urgency: 0.88, reason: 'exhaustion',
      }
    }

    // Backend behaviour intent, tilted by personality + chronotype.
    const mapped = BEHAVIOR_GOAL[org.behavior.toLowerCase()]
    const nightMismatch =
      (org.chronotype === 'diurnal' && lightLevel < 0.25) ||
      (org.chronotype === 'nocturnal' && lightLevel > 0.8)
    if (nightMismatch && org.energy < 0.55 && mapped?.kind !== 'food' && mapped?.kind !== 'water') {
      const s = nearest(org.position, afford.shelter, org.compartmentId)
      return {
        kind: 'rest', target: s?.position ?? org.position, targetId: s?.id ?? null,
        animState: 'sleep', urgency: 0.7, reason: 'chronotype rest window',
      }
    }
    if (mapped) {
      switch (mapped.kind) {
        case 'food': {
          const sensed = stimuli.find((s) => s.kind === 'food' || (s.sense === 'smell'))
          const f = sensed
            ? { id: sensed.id, position: sensed.position }
            : nearest(org.position, afford.food, org.compartmentId)
          if (f) return { kind: 'food', target: f.position, targetId: f.id, animState: 'feed', urgency: 0.6 + org.hunger * 0.3, reason: org.behavior }
          break
        }
        case 'water': {
          const w = nearest(org.position, afford.water, org.compartmentId)
          if (w) return { kind: 'water', target: w.position, targetId: w.id, animState: 'drink', urgency: 0.6 + (1 - org.hydration) * 0.3, reason: org.behavior }
          break
        }
        case 'social': {
          const peer = stimuli.find((s) => s.kind === 'organism' && s.species === org.species)
            ?? stimuli.find((s) => s.kind === 'organism')
          if (peer) {
            return {
              kind: 'social', target: peer.position, targetId: peer.id,
              animState: playfulness > 0.6 ? 'play' : mapped.anim,
              urgency: 0.35 + sociability * 0.4, reason: org.behavior,
            }
          }
          const gather = nearest(
            org.position, afford.gathering ?? [], org.compartmentId)
          if (gather) {
            return {
              kind: 'social', target: gather.position, targetId: gather.id,
              animState: playfulness > 0.6 ? 'play' : 'display',
              urgency: 0.3 + sociability * 0.35,
              reason: 'gathering point',
            }
          }
          break
        }
        case 'shelter': {
          const s = nearest(org.position, afford.shelter, org.compartmentId)
          if (s) return { kind: 'shelter', target: s.position, targetId: s.id, animState: 'idle', urgency: 0.55, reason: org.behavior }
          break
        }
        case 'rest':
          return { kind: 'rest', target: org.position, targetId: null, animState: 'sleep', urgency: 0.65, reason: org.behavior }
        case 'flee': {
          const t = stimuli.find((s) => s.kind === 'organism')
          return {
            kind: 'flee', target: t?.position ?? org.position, targetId: t?.id ?? null,
            animState: 'flee', urgency: 0.9, reason: org.behavior,
          }
        }
        case 'perch': {
          const p = nearest(org.position, afford.perch, org.compartmentId)
          if (p) return { kind: 'perch', target: p.position, targetId: p.id, animState: 'perch', urgency: 0.5, reason: org.behavior }
          break
        }
        default:
          break
      }
    }

    // Optional behaviour: curiosity explores, sociability seeks peers,
    // otherwise wander near home position.
    this.goalSeed += 1
    const roll = hash01(`${org.id}:${this.goalSeed}`)
    if (roll < curiosity * 0.55) {
      const angle = hash01(`${org.id}:a${this.goalSeed}`) * Math.PI * 2
      const radius = 18 + hash01(`${org.id}:r${this.goalSeed}`) * afford.boundsM * 0.55
      return {
        kind: 'explore',
        target: [
          Math.max(-afford.boundsM, Math.min(afford.boundsM, org.position[0] + Math.sin(angle) * radius)),
          0,
          Math.max(-afford.boundsM, Math.min(afford.boundsM, org.position[2] + Math.cos(angle) * radius)),
        ],
        targetId: null, animState: 'investigate',
        urgency: 0.3 + curiosity * 0.3, reason: 'curiosity explore',
      }
    }
    const peer = stimuli.find((s) => s.kind === 'organism' && s.species === org.species)
    if (peer && roll < curiosity * 0.55 + sociability * 0.35) {
      return {
        kind: 'social', target: peer.position, targetId: peer.id,
        animState: playfulness > 0.6 ? 'play' : 'investigate',
        urgency: 0.35, reason: 'sociability',
      }
    }
    return { kind: 'idle', target: null, targetId: null, animState: 'idle', urgency: 0.15, reason: 'wander/idle' }
  }

  /** Experience event for a completed goal (backend-memory shape). */
  static completionEvent(org: SimOrganism, goal: Goal, at: Vec3): ExperienceEvent | null {
    const map: Partial<Record<GoalKind, { kind: ExperienceEvent['kind']; valence: number }>> = {
      food: { kind: 'fed', valence: 0.7 },
      water: { kind: 'drank', valence: 0.6 },
      rest: { kind: 'rested', valence: 0.5 },
      social: { kind: goal.animState === 'play' ? 'played' : 'socialized', valence: 0.6 },
      flee: { kind: 'fled', valence: -0.7 },
      explore: { kind: 'explored', valence: 0.35 },
      perch: { kind: 'perched', valence: 0.3 },
      shelter: { kind: 'rested', valence: 0.4 },
    }
    const m = map[goal.kind]
    if (!m) return null
    return {
      organism_id: org.id, species: org.species, kind: m.kind,
      valence: m.valence, at: [...at] as Vec3,
      sim_behavior: org.behavior, timestamp_ms: Date.now(),
    }
  }
}
