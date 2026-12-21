import { useEffect, useState } from 'react'
import LazyOrganism3DViewer from '../components/LazyOrganism3DViewer'

type Any = Record<string, any>
const api = (p: string, init?: RequestInit) =>
  fetch(`/api/v1${p}`, init).then(async r => {
    if (!r.ok) throw new Error((await r.json().catch(() => ({})))?.detail ?? p)
    return r.json()
  })
const post = (p: string, body: unknown) => api(p, {
  method: 'POST', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body) })
const pretty = (s: string) => String(s).replace(/_/g, ' ')
const BIOMES = ['grassland', 'temperate_forest', 'wetland', 'canopy',
  'mountain', 'desert', 'tundra', 'volcanic', 'cave', 'urban_edge']
const EGG_SPECIES = ['bulbasaur', 'charmander', 'squirtle', 'pikachu',
  'eevee', 'dratini', 'togepi', 'pichu']

export default function Adoption() {
  const player = 'player'
  const [assess, setAssess] = useState<Any | null>(null)
  const [state, setState] = useState<Any | null>(null)
  const [network, setNetwork] = useState<Any | null>(null)
  const [cand, setCand] = useState<Any | null>(null)
  const [msg, setMsg] = useState('')
  const [biome, setBiome] = useState('grassland')
  const [eggSpecies, setEggSpecies] = useState('bulbasaur')
  const [interactions, setInteractions] = useState<Record<string, number>>({})

  const refresh = () => {
    api('/pasn/assessment').then(d => {
      setAssess(d); setCand((c: Any) => c ?? d.candidates?.[0] ?? null)
    }).catch(e => setMsg(String(e.message ?? e)))
    api(`/pasn/player/${player}`).then(d => {
      setState(d); setBiome(d.sanctuary?.biome ?? 'grassland')
    }).catch(() => {})
    api('/pasn/network').then(setNetwork).catch(() => {})
  }
  useEffect(refresh, [])

  const act = async (fn: () => Promise<any>, ok: (r: any) => string) => {
    setMsg('')
    try { const r = await fn(); setMsg(ok(r)); refresh() }
    catch (e: any) { setMsg(String(e.message ?? e)) }
  }
  const meet = () => cand && setInteractions(m => ({
    ...m, [cand.organism_id]: (m[cand.organism_id] ?? 0) + 1 }))
  const adopt = () => cand && act(() => post('/pasn/adopt', {
    player_id: player, organism_id: cand.organism_id,
    species: cand.species, context: cand.context,
    interactions: interactions[cand.organism_id] ?? 0 }),
    r => `${pretty(cand.species)}: ${pretty(r.outcome)} (score ${r.score}) — ${r.reasons.join('; ')}`)

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-bold">Adoption &amp; Sanctuary Network</h1>
        <p className="text-sm text-gray-400">Conservation, not collection.
          Adoption is mutual — the organism evaluates you. Eggs hatch into
          individuals. Your sanctuary downloads as a standalone habitat
          carrying the same identity, never a duplicate.</p>
        {msg && <p className="mt-2 rounded bg-graphite-700 p-2 text-sm">{msg}</p>}
      </header>

      <section className="rounded-xl bg-graphite-800 p-4">
        <h2 className="font-semibold">Conservation assessment
          {assess && <span className="ml-2 text-xs text-gray-400">
            tick {assess.world_tick ?? '—'} · pop {assess.population} ·
            {' '}{assess.species_present} species · {pretty(assess.source)}</span>}
        </h2>
        <div className="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {(assess?.assessments ?? []).slice(0, 9).map((r: Any) => (
            <div key={r.species} className="rounded bg-graphite-700 p-2 text-xs">
              <b className="capitalize">{pretty(r.species)}</b> {r.population}
              /{r.carrying_reference} · pressure {r.pressure_ratio} ·
              stress {r.habitat_stress}<br />
              <span className={r.recommended_intervention === 'assisted_adoption'
                ? 'text-amber-300' : 'text-gray-400'}>
                {pretty(r.recommended_intervention)}</span>
              {' '}· adoptable headroom {r.adoptable_headroom}
            </div>))}
        </div>
        <p className="mt-2 text-xs text-gray-500">Safeguards: minimum viable
          wild population {assess?.safeguards?.min_viable_wild}, no forced
          extraction, social-essential individuals protected, return to
          conservation supported. Modelled assessment, not canon.</p>
      </section>

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="rounded-xl bg-graphite-800 p-4">
          <h2 className="font-semibold">Adoption center</h2>
          <div className="mt-2 flex flex-wrap gap-1">
            {(assess?.candidates ?? []).map((c: Any) => (
              <button key={c.organism_id} onClick={() => setCand(c)}
                className={`rounded px-2 py-1 text-xs capitalize ${cand?.organism_id === c.organism_id ? 'bg-emerald-600' : 'bg-graphite-700'}`}>
                {pretty(c.species)} · {c.reasons.map(pretty).join(', ')}
              </button>))}
            {!assess?.candidates?.length &&
              <p className="text-sm text-gray-400">No eligible candidates
                under current safeguards.</p>}
          </div>
          {cand && <>
            <div className="mt-3"><LazyOrganism3DViewer
              species={cand.species} individualId={cand.organism_id} title={cand.species} /></div>
            <p className="mt-2 text-sm capitalize">{pretty(cand.species)} ·
              {' '}{pretty(cand.lifecycle_stage)} · population {cand.population}
              {' '}· sociability {cand.traits?.sociability} · independence
              {' '}{cand.traits?.independence}</p>
            <div className="mt-2 flex gap-2">
              <button className="rounded bg-graphite-700 px-3 py-2 text-sm"
                onClick={meet}>Spend time together
                ({interactions[cand.organism_id] ?? 0})</button>
              <button className="rounded bg-emerald-600 px-3 py-2 text-sm font-semibold"
                onClick={adopt}>Request adoption</button>
            </div>
          </>}
        </section>

        <section className="space-y-6">
          <div className="rounded-xl bg-graphite-800 p-4">
            <h2 className="font-semibold">Your sanctuary</h2>
            <p className="text-sm text-gray-400">
              {state?.sanctuary?.occupancy ?? 0}/{state?.sanctuary?.capacity ?? 6}
              {' '}residents · biome {pretty(biome)}</p>
            <div className="mt-2 flex gap-2">
              <select value={biome} onChange={e => setBiome(e.target.value)}
                className="rounded bg-graphite-700 px-2 py-2 text-sm">
                {BIOMES.map(b => <option key={b} value={b}>{pretty(b)}</option>)}
              </select>
              <button className="rounded bg-graphite-700 px-3 py-2 text-sm"
                onClick={() => act(() => post('/pasn/sanctuary',
                  { player_id: player, biome }), () => 'Sanctuary updated')}>
                Set biome</button>
              <a className="rounded bg-emerald-600 px-3 py-2 text-sm font-semibold"
                href={`/api/v1/pasn/sanctuary/${player}/download`}>
                Download standalone habitat</a>
            </div>
            <ul className="mt-2 text-sm">
              {(state?.adoptions ?? []).map((a: Any) => (
                <li key={a.organism_id} className="flex justify-between py-1">
                  <span className="capitalize">{pretty(a.species)} ·
                    {' '}{pretty(a.status)}</span>
                  {a.status === 'adopted' && <button
                    className="text-xs text-amber-300"
                    onClick={() => act(() => post(
                      `/pasn/return/${a.organism_id}?player_id=${player}`, {}),
                      () => 'Returned to conservation population')}>
                    Return to conservation</button>}
                </li>))}
              {(state?.individuals ?? []).map((i: Any) => (
                <li key={i.organism_id} className="capitalize py-1">
                  {pretty(i.species)} · {pretty(i.lifecycle_stage)} ·
                  hatched individual</li>))}
            </ul>
          </div>

          <div className="rounded-xl bg-graphite-800 p-4">
            <h2 className="font-semibold">Egg incubation</h2>
            <div className="mt-2 flex gap-2">
              <select value={eggSpecies}
                onChange={e => setEggSpecies(e.target.value)}
                className="rounded bg-graphite-700 px-2 py-2 text-sm capitalize">
                {EGG_SPECIES.map(s => <option key={s} value={s}>{s}</option>)}
              </select>
              <button className="rounded bg-emerald-600 px-3 py-2 text-sm font-semibold"
                onClick={() => act(() => post('/pasn/eggs',
                  { player_id: player, species: eggSpecies }),
                  r => `Egg received: ${r.required_steps} steps, prefers ${pretty(r.environment_preference)}`)}>
                Receive conservation egg</button>
            </div>
            {(state?.eggs ?? []).map((e: Any) => (
              <div key={e.egg_id} className="mt-3 rounded bg-graphite-700 p-2 text-sm">
                <b className="capitalize">{pretty(e.species)} egg</b> ·
                {' '}{pretty(e.stage)} · {Math.round(e.progress_fraction * 100)}%
                {' '}({Math.round(e.progress_steps)}/{e.required_steps} steps)
                <div className="mt-1 h-2 rounded bg-graphite-800">
                  <div className="h-2 rounded bg-amber-400"
                    style={{ width: `${e.progress_fraction * 100}%` }} /></div>
                <p className="text-xs text-gray-400">movement {e.observable_signs.movement}
                  {' '}· warmth {e.observable_signs.warmth} · cracks {e.observable_signs.cracks}</p>
                {e.status === 'incubating' && <div className="mt-1 flex flex-wrap gap-1">
                  {(['exploration', 'companion', 'environment', 'incubator', 'activity'] as const).map(src => (
                    <button key={src} className="rounded bg-graphite-800 px-2 py-1 text-xs"
                      onClick={() => act(() => post(`/pasn/eggs/${e.egg_id}/incubate`, {
                        steps: 640, source: src,
                        environment: e.environment_preference,
                        incubator_quality: 0.8 }),
                        r => `${pretty(src)} ×${r.multiplier}: ${pretty(r.stage)}`)}>
                      +640 {src}</button>))}
                  <button className="rounded bg-amber-500 px-2 py-1 text-xs font-semibold text-black"
                    onClick={() => act(() => post(`/pasn/eggs/${e.egg_id}/hatch`, {}),
                      r => `Hatched ${r.individual.species} — ${r.individual.organism_id}`)}>
                    Hatch</button>
                </div>}
              </div>))}
          </div>

          <div className="rounded-xl bg-graphite-800 p-4 text-sm">
            <h2 className="font-semibold">Conservation network</h2>
            <p className="text-gray-400">{network?.sanctuaries ?? 0} sanctuaries ·
              {' '}{network?.adoptions_active ?? 0} active adoptions ·
              {' '}{network?.eggs_incubating ?? 0} eggs incubating ·
              {' '}{network?.candidates_available ?? 0} candidates available</p>
            {!!network?.species_needing_intervention?.length &&
              <p className="mt-1">Needing intervention:
                {' '}{network.species_needing_intervention.join(', ')}</p>}
          </div>
        </section>
      </div>
    </div>
  )
}
