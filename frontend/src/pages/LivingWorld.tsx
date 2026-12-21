import { useEffect, useState } from 'react'
import LazyOrganism3DViewer from '../components/LazyOrganism3DViewer'
import type { SemanticState } from '../organism3d/animation/AnimationController'

type Any = Record<string, any>
const api = (p: string, init?: RequestInit) =>
  fetch(`/api/v1${p}`, init).then(async r => {
    if (!r.ok) throw new Error((await r.json().catch(() => ({})))?.detail ?? p)
    return r.json()
  })
const post = (p: string, body: unknown) => api(p, {
  method: 'POST', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body) })
const pretty = (s: string) => s.replace(/_/g, ' ')
const ANIM: Record<string, SemanticState> = {
  idle: 'idle', greet: 'greet', call: 'display', social: 'greet',
  eat: 'feed', play: 'play', walk: 'walk', sleep: 'sleep' }
const ACTIONS = ['greet', 'call', 'pet', 'feed', 'play', 'give_object',
  'invite_follow', 'communicate', 'observe', 'rest_together',
  'explore_together', 'teach', 'offer_enrichment']
const HABITAT = ['add_vegetation', 'create_shelter', 'water_feature',
  'enrichment_object', 'habitat_compartment']

function Bars({ data }: { data: Any }) {
  return <div className="space-y-1">{Object.entries(data ?? {}).map(([k, v]) => (
    <div key={k} className="flex items-center gap-2 text-xs">
      <span className="w-28 text-gray-400">{pretty(k)}</span>
      <div className="h-2 flex-1 rounded bg-graphite-700">
        <div className="h-2 rounded bg-emerald-500"
          style={{ width: `${Math.round(Number(v) * 100)}%` }} /></div>
      <span>{Number(v).toFixed(2)}</span></div>))}</div>
}

export default function LivingWorld() {
  const [status, setStatus] = useState<Any | null>(null)
  const [roster, setRoster] = useState<Any | null>(null)
  const [org, setOrg] = useState<Any | null>(null)
  const [result, setResult] = useState<Any | null>(null)
  const [companion, setCompanion] = useState<Any | null>(null)
  const [journal, setJournal] = useState<Any[]>([])
  const [initiative, setInitiative] = useState<Any[]>([])
  const [anim, setAnim] = useState<SemanticState | null>(null)
  const [msg, setMsg] = useState('')
  const player = 'player'

  const refreshSide = (id?: string) => {
    api(`/living-world/journal?player_id=${player}`)
      .then(d => setJournal(d.discoveries ?? [])).catch(() => {})
    api(`/living-world/initiative?player_id=${player}`)
      .then(d => setInitiative(d.proposals ?? [])).catch(() => {})
    if (id) api(`/living-world/companions/${id}`)
      .then(setCompanion).catch(() => {})
  }
  useEffect(() => {
    api('/living-world/status').then(setStatus).catch(e => setMsg(String(e)))
    post('/living-world/session', { player_id: player }).catch(() => {})
    api('/living-world/roster?limit=24').then(d => {
      setRoster(d); setOrg(d.organisms?.[0] ?? null)
      refreshSide(d.organisms?.[0]?.id)
    }).catch(e => setMsg(String(e.message ?? e)))
  }, [])

  const interact = async (action: string) => {
    if (!org) return
    setMsg('')
    try {
      const r = await post('/living-world/interact', {
        player_id: player, action, distance_m: 3,
        organism: { id: org.id, species: org.species, ...org.context } })
      setResult(r); setAnim(ANIM[r.animation_state] ?? 'idle')
      setOrg({ ...org, bond: r.bond, milestone: r.milestone, affect: r.affect })
      refreshSide(org.id)
    } catch (e: any) { setMsg(String(e.message ?? e)) }
  }
  const habitat = async (kind: string) => {
    try {
      const r = await post('/living-world/habitat', {
        player_id: player, kind, biome: 'grassland',
        species: org?.species })
      setMsg(`${pretty(kind)}: ${r.approved ? 'approved' : 'rejected'} `
        + `(suitability ${r.suitability}) — ${r.effect}`)
      refreshSide(org?.id)
    } catch (e: any) { setMsg(String(e.message ?? e)) }
  }
  const ai = async () => {
    if (!org) return
    const r = await post('/living-world/ai-propose', {
      organism: { id: org.id, species: org.species },
      action: 'greet', use_ai: true }).catch(() => null)
    if (r) setMsg(`Assistant (${r.source}): ${r.proposal?.rationale ?? ''}`)
  }

  return (
    <div className="space-y-4 p-4">
      <header>
        <h1 className="text-2xl font-bold">Living World</h1>
        <p className="text-sm text-gray-400">
          You participate; you do not command. Every organism decides
          for itself — accept, decline, ignore, delay, modify, or
          misinterpret — from physiology, personality, affect, trust
          and memory.
          {status && <> Roster: {pretty(status.roster_source)}
            {status.population != null &&
              <> · population {status.population} · tick {status.world_tick}</>}
            {' '}· assistant {status.ai?.configured
              ? `Gemini (${status.ai.key_env_name})`
              : 'deterministic fallback (GAME_ENGINE_API not configured)'}
          </>}
        </p>
        {msg && <p className="mt-1 text-sm text-amber-300">{msg}</p>}
      </header>

      <div className="flex flex-wrap gap-2">
        {(roster?.organisms ?? []).map((o: Any) => (
          <button key={o.id} onClick={() => {
            setOrg(o); setResult(null); refreshSide(o.id) }}
            className={`rounded px-2 py-1 text-xs ${org?.id === o.id
              ? 'bg-emerald-600 text-white' : 'bg-graphite-700'}`}>
            {pretty(o.species)} · {pretty(o.milestone)}</button>))}
      </div>

      {org && (
        <div className="grid gap-4 lg:grid-cols-2">
          <section className="space-y-3">
            <LazyOrganism3DViewer species={org.species}
              individualId={org.id} contextState={anim}
              title={`${pretty(org.species)} — ${org.id}`} />
            <div>
              <h2 className="mb-2 font-semibold">Interaction wheel</h2>
              <div className="flex flex-wrap gap-2">
                {ACTIONS.map(a => (
                  <button key={a} onClick={() => interact(a)}
                    className="rounded bg-graphite-700 px-3 py-1.5 text-sm hover:bg-emerald-700">
                    {pretty(a)}</button>))}
                <button onClick={ai}
                  className="rounded bg-indigo-700 px-3 py-1.5 text-sm">
                  Ask assistant</button>
              </div>
            </div>
            {result && (
              <div className="rounded border border-graphite-700 p-3 text-sm">
                <b>{pretty(result.action)} → {pretty(result.outcome)}</b>
                {result.effective_action !== result.action &&
                  <> (chose {pretty(result.effective_action)} instead)</>}
                <div className="text-gray-400">
                  score {result.score} · milestone {pretty(result.milestone)}
                  {result.reasons?.length > 0 &&
                    <> · {result.reasons.join('; ')}</>}
                </div>
                {result.communication && (
                  <div className="mt-1 text-gray-300">
                    Signal ({result.communication.modality}):{' '}
                    {result.communication.interpretations
                      .map((i: Any) =>
                        `${pretty(i.meaning)} ${(i.confidence * 100).toFixed(0)}%`)
                      .join(' · ')}
                    <span className="text-gray-500">
                      {' '}— interpretation, not literal speech</span>
                  </div>)}
              </div>)}
            <div>
              <h2 className="mb-2 font-semibold">Habitat architect</h2>
              <div className="flex flex-wrap gap-2">
                {HABITAT.map(h => (
                  <button key={h} onClick={() => habitat(h)}
                    className="rounded bg-graphite-700 px-3 py-1.5 text-sm hover:bg-teal-700">
                    {pretty(h)}</button>))}
              </div>
            </div>
          </section>

          <section className="space-y-4">
            <div className="rounded border border-graphite-700 p-3">
              <h2 className="font-semibold">Companion — {pretty(org.species)}</h2>
              <p className="mb-2 text-xs text-gray-400">
                {pretty(org.milestone)} · behaviour {org.context?.behavior}
                {' '}· sleep {org.context?.sleep_state ?? 'active'}</p>
              <h3 className="text-sm text-gray-300">Bond</h3>
              <Bars data={org.bond} />
              <h3 className="mt-3 text-sm text-gray-300">Affect (modelled)</h3>
              <Bars data={org.affect} />
              <h3 className="mt-3 text-sm text-gray-300">Personality</h3>
              <Bars data={org.traits} />
            </div>
            <div className="rounded border border-graphite-700 p-3">
              <h2 className="font-semibold">Memories</h2>
              {(companion?.memories ?? []).slice(-8).reverse().map((m: Any) => (
                <div key={m.id} className="text-xs text-gray-300">
                  {pretty(m.context)} → {pretty(m.outcome)} · valence {m.valence}
                  {' '}· salience {m.effective_salience}</div>))}
              {!companion?.memories?.length &&
                <p className="text-xs text-gray-500">No memories yet — interact.</p>}
            </div>
            <div className="rounded border border-graphite-700 p-3">
              <h2 className="font-semibold">Autonomous initiative</h2>
              {initiative.map((i: Any) => (
                <div key={i.id} className="text-xs text-gray-300">
                  {pretty(i.species)}: {pretty(i.kind)} (drive {i.drive})</div>))}
              {!initiative.length &&
                <p className="text-xs text-gray-500">
                  No organism is seeking contact right now.</p>}
            </div>
            <div className="rounded border border-graphite-700 p-3">
              <h2 className="font-semibold">Naturalist journal</h2>
              {journal.slice(-12).reverse().map((d: Any) => (
                <div key={d.id} className="text-xs text-gray-300">
                  {d.title} <span className="text-gray-500">
                    [{pretty(d.kind)} · evidence {d.evidence_event_id}]</span>
                </div>))}
              {!journal.length &&
                <p className="text-xs text-gray-500">
                  Discoveries appear only from real events.</p>}
            </div>
          </section>
        </div>)}
    </div>
  )
}
