// Evolution Lab (Milestone 1) — Reproduction and Breeding.
//
// Two workspaces only: Breeding Laboratory and Offspring Development.
// Genetic Lab, Pedigree Explorer, Evolutionary Simulation, and
// Speciation Lab belong to Milestones 2/3 and are NOT built here —
// not even as placeholders. Every number comes from the
// /api/v1/evolution API; breeding passes the same compatibility and
// physiology guards as autonomous breeding and can never force an
// incompatible or immature pairing.
import { useEffect, useState } from 'react'
import { api } from '../lib/api'

const SPECIES = ['pikachu', 'bulbasaur', 'charmander', 'squirtle', 'pidgeotto', 'caterpie', 'gyarados', 'machop', 'oddish', 'abra']
const STAGES = ['fertilization', 'embryonic', 'incubation', 'hatching', 'juvenile', 'subadult', 'adult', 'senescent']

function Bar({ label, value }: { label: string; value: number | null }) {
  const v = value ?? 0
  const pct = Math.round(Math.max(0, Math.min(1, v)) * 100)
  return (
    <div className="flex items-center gap-2 text-xs">
      <span className="w-36 text-gray-400">{label}</span>
      <div className="h-2 flex-1 rounded bg-graphite-700">
        <div className="h-2 rounded bg-forest-400" style={{ width: `${pct}%` }} />
      </div>
      <span className="w-10 text-right text-gray-300">{pct}%</span>
    </div>
  )
}

export default function EvolutionLab() {
  const [speciesA, setSpeciesA] = useState('pikachu')
  const [speciesB, setSpeciesB] = useState('pikachu')
  const [compat, setCompat] = useState<Record<string, unknown> | null>(null)
  const [bred, setBred] = useState<Record<string, unknown> | null>(null)
  const [offspringId, setOffspringId] = useState('')
  const [dev, setDev] = useState<Record<string, unknown> | null>(null)
  const [devEvents, setDevEvents] = useState<Record<string, unknown>[]>([])
  const [forest, setForest] = useState<Record<string, unknown> | null>(null)
  const [seedRows, setSeedRows] = useState<Record<string, unknown>[]>([])
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api.evolutionSeedData().then((d) => setSeedRows(d.species)).catch(() => {})
  }, [])

  const parentDesc = (species: string, sex: string, id: string) => ({
    id, species, sex, age_ticks: 80, mature: true, energy: 0.9, injury: 0.0, reproductive_drive: 0.8,
  })

  const checkCompat = async () => {
    setBusy(true); setError(null); setCompat(null)
    try {
      setCompat(await api.evolutionCompatibility(
        parentDesc(speciesA, 'male', `${speciesA}_dad`),
        parentDesc(speciesB, 'female', `${speciesB}_mom`)))
    } catch (e) { setError(String(e)) } finally { setBusy(false) }
  }

  const breed = async () => {
    setBusy(true); setError(null); setBred(null)
    try {
      const r = await api.evolutionBreed(speciesA, 42,
        parentDesc(speciesA, 'male', `${speciesA}_dad`),
        parentDesc(speciesB, 'female', `${speciesB}_mom`))
      setBred(r); setOffspringId(r.offspring_id); setDev(null); setDevEvents([])
    } catch (e) { setError(String(e)) } finally { setBusy(false) }
  }

  const loadDev = async () => {
    if (!offspringId) return
    setBusy(true); setError(null)
    try { setDev(await api.evolutionOffspringDevelopment(offspringId)) }
    catch (e) { setError(String(e)) } finally { setBusy(false) }
  }

  const advance = async (steps: number) => {
    if (!offspringId) return
    setBusy(true); setError(null)
    try {
      const r = await api.evolutionAdvanceOffspring(offspringId, steps)
      setDev({ development: r.development, inherited_params: (dev as Record<string, unknown> | null)?.inherited_params, juvenile_state: (dev as Record<string, unknown> | null)?.juvenile_state, genome: (dev as Record<string, unknown> | null)?.genome })
      setDevEvents((ev) => [...r.events, ...ev].slice(0, 20))
    } catch (e) { setError(String(e)) } finally { setBusy(false) }
  }

  const runForest = async () => {
    setBusy(true); setError(null)
    try { setForest(await api.runEvolutionForest(200, 42)) }
    catch (e) { setError(String(e)) } finally { setBusy(false) }
  }

  const devStage = (dev?.development as Record<string, unknown> | undefined)?.stage as string | undefined
  // Typed view of the untyped API payload, so TS can narrow the
  // conditional sections (unknown && JSX is not a valid ReactNode).
  const devRec = dev as {
    development?: Record<string, unknown>
    juvenile_state?: Record<string, number>
    inherited_params?: Record<string, number>
  } | null
  const evoStats = (forest as Record<string, unknown> | null)?.evolution as Record<string, unknown> | undefined

  return (
    <div className="p-6">
      <h1 className="text-2xl font-bold text-forest-300">Evolution Lab — Milestone 1: Reproduction &amp; Breeding</h1>
      <p className="mt-2 text-gray-400">
        Breeding is not scripted: in the simulation, organisms choose mates by utility and breed only
        when the lifecycle&apos;s reproduce guard fires. The controls below run the same compatibility
        and physiology guards — they can never force an incompatible or immature pairing. Offspring
        hatch as stage-scaled juveniles, never as adults. All numbers below are measured by the backend.
      </p>
      {error && <p className="mt-4 rounded bg-red-900/40 p-3 text-sm text-red-300">{error}</p>}

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <section className="rounded border border-graphite-700 bg-graphite-800 p-4">
          <h2 className="text-lg font-semibold text-electric-300">Breeding Laboratory</h2>
          <p className="mt-1 text-sm text-gray-400">Pick two organisms and examine compatibility, then breed through the guards.</p>
          <div className="mt-4 flex flex-wrap gap-3">
            <label className="text-sm text-gray-300">Parent A (male)
              <select value={speciesA} onChange={(e) => setSpeciesA(e.target.value)} className="ml-2 rounded border border-graphite-600 bg-graphite-900 px-2 py-1 text-sm">
                {SPECIES.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </label>
            <label className="text-sm text-gray-300">Parent B (female)
              <select value={speciesB} onChange={(e) => setSpeciesB(e.target.value)} className="ml-2 rounded border border-graphite-600 bg-graphite-900 px-2 py-1 text-sm">
                {SPECIES.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </label>
            <button onClick={checkCompat} disabled={busy} className="rounded bg-forest-600 px-3 py-1 text-sm hover:bg-forest-500 disabled:opacity-50">Check compatibility</button>
            <button onClick={breed} disabled={busy} className="rounded bg-electric-600 px-3 py-1 text-sm hover:bg-electric-500 disabled:opacity-50">Breed (via guards)</button>
          </div>
          {compat && (
            <div className="mt-4 space-y-1 text-sm">
              <p>Compatible: <span className={compat.compatible ? 'text-forest-300' : 'text-red-300'}>{String(compat.compatible)}</span> · score {String(compat.score)}</p>
              {((compat.reasons as string[]) || []).map((r, i) => <p key={i} className="text-gray-300">· {r}</p>)}
              {((compat.blocks as string[]) || []).map((r, i) => <p key={i} className="text-red-300">✕ {r}</p>)}
            </div>
          )}
          {bred && (
            <div className="mt-4 space-y-1 text-sm">
              <p className="text-forest-300">Offspring {String(bred.offspring_id)} ({String(bred.sex)}) — embryo, not adult.</p>
              <p className="text-gray-300">Nest: {JSON.stringify((bred.nest_site as Record<string, unknown>)?.nest_type)} · care level {String(bred.care_level)}</p>
              <p className="text-gray-300">Predicted ranges: {JSON.stringify(bred.predicted_offspring_ranges)}</p>
              <p className="text-gray-400">Inherited temp tolerance: {String((bred.event as Record<string, unknown>)?.details ? ((bred.event as Record<string, unknown>).details as Record<string, unknown>).inherited_temp_tolerance_c : '')} °C</p>
            </div>
          )}
          {seedRows.length > 0 && (
            <div className="mt-4 text-xs text-gray-400">
              <p className="font-semibold text-gray-300">Reference life history (seed data — not measured Pokémon biology)</p>
              {seedRows.filter((r) => r.species === speciesA).map((r) => (
                <p key={String(r.species)}>Maturation {String(r.maturation_ticks)} ticks · lifespan {String(r.lifespan_ticks)} · clutch {String(r.offspring_per_breeding)} · {String(r.mating_system)} · care {String(r.parental_care)}</p>
              ))}
            </div>
          )}
        </section>

        <section className="rounded border border-graphite-700 bg-graphite-800 p-4">
          <h2 className="text-lg font-semibold text-electric-300">Offspring Development</h2>
          <p className="mt-1 text-sm text-gray-400">Incubation, hatching, juvenile growth, maturation — physiology scales with stage.</p>
          <div className="mt-4 flex flex-wrap gap-3">
            <input value={offspringId} onChange={(e) => setOffspringId(e.target.value)} placeholder="offspring id" className="rounded border border-graphite-600 bg-graphite-900 px-2 py-1 text-sm" />
            <button onClick={loadDev} disabled={busy || !offspringId} className="rounded bg-forest-600 px-3 py-1 text-sm hover:bg-forest-500 disabled:opacity-50">Load</button>
            <button onClick={() => advance(10)} disabled={busy || !offspringId} className="rounded bg-graphite-600 px-3 py-1 text-sm hover:bg-graphite-500 disabled:opacity-50">Advance 10 ticks</button>
            <button onClick={() => advance(40)} disabled={busy || !offspringId} className="rounded bg-graphite-600 px-3 py-1 text-sm hover:bg-graphite-500 disabled:opacity-50">Advance 40 ticks</button>
          </div>
          {devRec && devRec.development && (
            <div className="mt-4 space-y-3">
              <div className="flex flex-wrap gap-1">
                {STAGES.map((s) => (
                  <span key={s} className={`rounded px-2 py-1 text-xs ${s === devStage ? 'bg-forest-600 text-white' : 'bg-graphite-700 text-gray-400'}`}>{s}</span>
                ))}
              </div>
              <p className="text-sm text-gray-300">Stage age {String((devRec.development as Record<string, unknown>).stage_age_ticks)} · total age {String((devRec.development as Record<string, unknown>).total_age_ticks)} · maturity at {String((devRec.development as Record<string, unknown>).maturation_ticks)} ticks · progress {String((devRec.development as Record<string, unknown>).progress_to_maturity)}</p>
              {devRec && devRec.juvenile_state && (
                <div className="space-y-1">
                  <p className="text-sm font-semibold text-gray-300">Juvenile starting physiology (stage-scaled)</p>
                  <Bar label="energy" value={(devRec.juvenile_state as Record<string, number>).energy} />
                  <Bar label="hunger" value={(devRec.juvenile_state as Record<string, number>).hunger} />
                  <Bar label="social need" value={(devRec.juvenile_state as Record<string, number>).social_need} />
                  <Bar label="reproductive drive" value={(devRec.juvenile_state as Record<string, number>).reproductive_drive} />
                </div>
              )}
              {devRec && devRec.inherited_params && (
                <p className="text-xs text-gray-400">Inherited: temp tolerance {String((devRec.inherited_params as Record<string, number>).temp_tolerance_c)} °C · max speed {String((devRec.inherited_params as Record<string, number>).max_speed_ms)} m/s · preferred temp {String((devRec.inherited_params as Record<string, number>).preferred_temp_c)} °C</p>
              )}
              {devEvents.length > 0 && (
                <div className="text-xs text-gray-400">
                  {devEvents.map((e, i) => <p key={i}>· {String(e.stage)} — {String(e.note)}</p>)}
                </div>
              )}
            </div>
          )}
        </section>
      </div>

      <section className="mt-6 rounded border border-graphite-700 bg-graphite-800 p-4">
        <h2 className="text-lg font-semibold text-electric-300">Living Forest — autonomous breeding</h2>
        <p className="mt-1 text-sm text-gray-400">Runs the forest with evolution enabled: pairings are chosen by the organisms themselves, inside the simulation.</p>
        <button onClick={runForest} disabled={busy} className="mt-3 rounded bg-forest-600 px-3 py-1 text-sm hover:bg-forest-500 disabled:opacity-50">Run 200 steps (seed 42)</button>
        {evoStats && (
          <div className="mt-3 text-sm text-gray-300">
            <p>Pairings {String((evoStats.stats as Record<string, unknown>).pairings)} · pairing failures {String((evoStats.stats as Record<string, unknown>).pairing_failures)} · fertilizations {String((evoStats.stats as Record<string, unknown>).fertilizations)} · hatchings {String((evoStats.stats as Record<string, unknown>).hatchings)} · maturations {String((evoStats.stats as Record<string, unknown>).maturations)} · care feedings {String((evoStats.stats as Record<string, unknown>).care_feedings)}</p>
            <p className="text-xs text-gray-400">Deterministic per seed — re-running seed 42 reproduces these numbers exactly.</p>
          </div>
        )}
      </section>

      <p className="mt-6 text-xs text-gray-500">
        Safety: compatibility and inheritance are deterministic rules + seeded RNG. No AI decides pairings.
        Canonical game data (PokéAPI) is kept separate from biological interpretation; inherited traits are
        labelled speculative until validated. Milestone 1 only — no genetics lab, pedigree explorer,
        evolutionary simulation, or speciation lab.
      </p>
    </div>
  )
}
