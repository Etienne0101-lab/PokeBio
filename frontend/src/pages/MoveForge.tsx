import { useEffect, useMemo, useState } from 'react'
import LazyOrganism3DViewer from '../components/LazyOrganism3DViewer'
import MoveEffectOverlay from '../moveforge/MoveEffectOverlay'
import type { MoveEffect } from '../moveforge/effects'
import { GEN1_SPECIES } from '../lib/species'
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
const pretty = (s: string) => s.replace(/-/g, ' ')

export default function MoveForge() {
  const [species, setSpecies] = useState('pikachu')
  const [scope, setScope] = useState('all')
  const [generation, setGeneration] = useState('')
  const [type, setType] = useState('')
  const [category, setCategory] = useState('')
  const [q, setQ] = useState('')
  const [pool, setPool] = useState<Any | null>(null)
  const [status, setStatus] = useState<Any | null>(null)
  const [selected, setSelected] = useState<Any | null>(null)
  const [result, setResult] = useState<Any | null>(null)
  const [plan, setPlan] = useState<Any | null>(null)
  const [intent, setIntent] = useState('defend')
  const [weather, setWeather] = useState('')
  const [state, setState] = useState({ energy: 0.85, hydration: 0.85, fatigue: 0.1 })
  const [ctxState, setCtxState] = useState<SemanticState | null>(null)
  const [effect, setEffect] = useState<MoveEffect | null>(null)
  const [runId, setRunId] = useState(0)
  const [msg, setMsg] = useState('')

  useEffect(() => { api('/moveforge/status').then(setStatus).catch(() => {}) }, [])
  useEffect(() => {
    const params = new URLSearchParams({ scope, interpreted: 'true' })
    if (generation) params.set('generation', generation)
    if (type) params.set('type', type)
    if (category) params.set('category', category)
    api(`/moveforge/species/${species}/moves?${params}`)
      .then(d => { setPool(d); setSelected(null) })
      .catch(e => setMsg(String(e.message ?? e)))
  }, [species, scope, generation, type, category])

  const moves = useMemo(() => (pool?.moves ?? []).filter((m: Any) =>
    !q || m.name.includes(q.toLowerCase())), [pool, q])
  const types = useMemo(() => [...new Set((pool?.moves ?? [])
    .map((m: Any) => m.type))].sort(), [pool])

  const execute = async (move: Any) => {
    setSelected(move); setMsg('')
    try {
      const r = await post('/moveforge/execute', {
        species, move: move.name, state,
        weather: weather || null })
      setResult(r)
      setState({ energy: r.physiology.state_after.energy,
                 hydration: r.physiology.state_after.hydration,
                 fatigue: r.physiology.state_after.fatigue })
      setCtxState(r.interpretation.animation.semantic_state)
      setEffect(r.effect); setRunId(id => id + 1)
      setTimeout(() => setCtxState(null),
        (r.effect.duration_s + 0.6) * 1000)
    } catch (e: any) { setMsg(String(e.message ?? e)) }
  }

  const autonomous = async () => {
    setMsg('Planning autonomously from physiology + context…')
    try {
      const r = await post('/moveforge/plan', {
        species, context: { ...state, intent,
          weather: weather || null, seed: runId + 42,
          personality: { curiosity: 0.6, aggression: 0.5, caution: 0.5 } } })
      setPlan(r); setMsg('')
      if (r.chosen) {
        const mv = (pool?.moves ?? []).find((m: Any) => m.name === r.chosen.move)
        if (mv) await execute(mv)
      }
    } catch (e: any) { setMsg(String(e.message ?? e)) }
  }

  const bar = (label: string, v: number, color: string) => (
    <div className="flex items-center gap-2 text-xs">
      <span className="w-20 capitalize">{label}</span>
      <div className="h-2 flex-1 rounded bg-graphite-700">
        <div className="h-2 rounded" style={{ width: `${v * 100}%`, background: color }} />
      </div><span>{v.toFixed(2)}</span>
    </div>)

  return (
    <div className="mx-auto max-w-6xl space-y-4 p-4">
      <h1 className="text-2xl font-bold">MoveForge — Move Intelligence &amp; Biological Action</h1>
      <p className="text-sm opacity-80">
        Canonical move pools for all 151, biologically interpreted and
        physiologically costed. Physiology drives behavior; behavior drives
        interactions. {status && <>Coverage: {status.coverage.species_with_pools}/151
        species · {status.coverage.distinct_moves} moves ·{' '}
        {status.coverage.gen1_moves} Gen I moves.</>}
      </p>
      {msg && <p className="text-sm text-amber-300">{msg}</p>}

      <div className="grid gap-4 lg:grid-cols-2">
        <div className="relative">
          <LazyOrganism3DViewer species={species} contextState={ctxState}
            title={`${pretty(species)} — MoveForge`} />
          <MoveEffectOverlay effect={effect} runId={runId} />
          <div className="mt-2 space-y-1 rounded border border-graphite-700 p-3">
            {bar('energy', state.energy, '#78c850')}
            {bar('hydration', state.hydration, '#6890f0')}
            {bar('fatigue', state.fatigue, '#f08030')}
            <button className="mt-1 rounded bg-graphite-700 px-2 py-1 text-xs"
              onClick={() => setState({ energy: 0.85, hydration: 0.85, fatigue: 0.1 })}>
              Rest / recover</button>
            {result && <p className="text-xs opacity-80">
              {pretty(result.move.name)} cost: energy {result.cost.energy},
              fatigue +{result.cost.fatigue}, hydration {result.cost.hydration},
              organ {pretty(result.cost.organ)} ({result.cost.organ_expenditure}),
              recovery {result.cost.recovery_s}s
              {result.physiology.exhausted && ' — exhausted'}</p>}
          </div>
        </div>

        <div className="space-y-3">
          <div className="flex flex-wrap gap-2 text-sm">
            <select aria-label="Species" value={species}
              onChange={e => setSpecies(e.target.value)}
              className="rounded bg-graphite-800 p-2 capitalize">
              {GEN1_SPECIES.map(s => <option key={s} value={s}>{pretty(s)}</option>)}
            </select>
            <select aria-label="Scope" value={scope} onChange={e => setScope(e.target.value)}
              className="rounded bg-graphite-800 p-2">
              <option value="all">All supported moves</option>
              <option value="gen1">Gen I learnset</option>
              <option value="gen1-moves">Gen I moves (any gen)</option>
              <option value="later">Later-generation only</option>
            </select>
            <select aria-label="Generation" value={generation}
              onChange={e => setGeneration(e.target.value)}
              className="rounded bg-graphite-800 p-2">
              <option value="">Any generation</option>
              {[1,2,3,4,5,6,7,8,9].map(g =>
                <option key={g} value={g}>Generation {g}</option>)}
            </select>
            <select aria-label="Type" value={type} onChange={e => setType(e.target.value)}
              className="rounded bg-graphite-800 p-2 capitalize">
              <option value="">Any type</option>
              {types.map(t => <option key={t as string} value={t as string}>{t as string}</option>)}
            </select>
            <select aria-label="Category" value={category}
              onChange={e => setCategory(e.target.value)}
              className="rounded bg-graphite-800 p-2 capitalize">
              <option value="">Any category</option>
              {['physical','special','status'].map(c =>
                <option key={c} value={c}>{c}</option>)}
            </select>
            <input aria-label="Search moves" value={q} placeholder="Search moves"
              onChange={e => setQ(e.target.value)}
              className="rounded bg-graphite-800 p-2" />
          </div>

          <div className="flex flex-wrap items-center gap-2 text-sm">
            <select aria-label="Intent" value={intent} onChange={e => setIntent(e.target.value)}
              className="rounded bg-graphite-800 p-2 capitalize">
              {['defend','forage','social','explore','rest','play','hunt'].map(i =>
                <option key={i} value={i}>{i}</option>)}
            </select>
            <select aria-label="Weather" value={weather} onChange={e => setWeather(e.target.value)}
              className="rounded bg-graphite-800 p-2 capitalize">
              <option value="">No weather</option>
              {['rain','thunderstorm','sunny','snow','fog','sandstorm','wind','night'].map(w =>
                <option key={w} value={w}>{w}</option>)}
            </select>
            <button onClick={autonomous}
              className="rounded bg-forest-600 px-3 py-2 font-semibold">
              Autonomous choice</button>
            <span className="text-xs opacity-70">
              {pool ? `${moves.length} of ${pool.count} moves` : 'loading…'}</span>
          </div>

          {plan?.chosen && <div className="rounded border border-graphite-700 p-3 text-sm">
            <b>Autonomous plan:</b> {pretty(plan.chosen.move)} (score {plan.chosen.score})
            <ul className="list-disc pl-5 text-xs opacity-80">
              {plan.chosen.reasons.map((r: string) => <li key={r}>{r}</li>)}
            </ul>
            <p className="text-xs opacity-60">Runners-up: {plan.ranked.slice(1, 5)
              .map((r: Any) => `${pretty(r.move)} ${r.score}`).join(' · ')}</p>
          </div>}

          <ul className="max-h-[28rem] space-y-1 overflow-y-auto pr-1">
            {moves.map((m: Any) => (
              <li key={m.id}>
                <button onClick={() => execute(m)}
                  className={`w-full rounded border p-2 text-left text-sm ${
                    selected?.id === m.id ? 'border-forest-500 bg-graphite-800'
                                           : 'border-graphite-700'}`}>
                  <span className="font-semibold capitalize">{pretty(m.name)}</span>{' '}
                  <span className="opacity-70">{m.type} · {m.category}
                    {m.power ? ` · pow ${m.power}` : ''} · PP {m.pp}
                    {m.stab ? ' · STAB' : ''} · gen {m.generation}</span>
                  <span className="block text-xs opacity-60">
                    {m.interpretation.mechanics.join(', ')} ·{' '}
                    {m.interpretation.evidence_class.replace(/_/g, ' ')} ·{' '}
                    energy {m.cost.energy}</span>
                </button>
              </li>))}
          </ul>

          {selected && <div className="rounded border border-graphite-700 p-3 text-sm">
            <b className="capitalize">{pretty(selected.name)}</b>
            <p className="mt-1 text-xs opacity-85">
              {selected.interpretation.biological_interpretation}</p>
            <p className="text-xs opacity-60">{selected.interpretation.canonical_note}</p>
            <p className="text-xs opacity-70">Animation:{' '}
              {selected.interpretation.animation.phases
                .map((p: Any) => `${p.phase} ${p.duration_s}s`).join(' → ')}
              {' '}· effect {selected.interpretation.effect.kind}</p>
            <p className="text-xs opacity-70">Learned via:{' '}
              {[...new Set(selected.learn_details.map((d: Any) =>
                `${d.method}${d.level ? ` Lv${d.level}` : ''} (gen ${d.generation})`))]
                .slice(0, 6).join(', ')}</p>
          </div>}
        </div>
      </div>
    </div>
  )
}
