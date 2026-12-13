// Evolution Lab (Milestone 1 + M3 Part B) — Reproduction and Breeding,
// plus the Evolution Chains workspace (canonical individual evolution).
//
// Breeding Laboratory and Offspring Development are Milestone 1.
// Evolution Chains is M3 Part B: canonical evolution chains from
// PokéAPI (canonical_fictional_data), trigger details, eligibility
// checker, and evolution event history. A canonical evolution never
// creates a Darwinian species. Genetic Lab, Pedigree Explorer, and
// Speciation Lab live in their own modules. Every number comes from
// the /api/v1/evolution and /api/v1/canonical-evolution APIs;
// breeding and evolving pass the same guards as the autonomous
// simulation and can never force an incompatible or ineligible event.
import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import SpeciesPicker from '../components/SpeciesPicker'
import LazyOrganism3DViewer from '../components/LazyOrganism3DViewer'
import { fmtVal } from '../components/organismUi'
import { isLaterGeneration, normalizeSpeciesList, useSpeciesList } from '../lib/species'

const STAGES = ['fertilization', 'embryonic', 'incubation', 'hatching', 'juvenile', 'subadult', 'adult', 'senescent']

function Bar({ label, value }: { label: string; value: number | null }) {
  const v = value ?? 0
  const pct = Math.round(Math.max(0, Math.min(1, v)) * 100)
  return (
    <div className="flex items-center gap-2 text-xs">
      <span className="w-32 shrink-0 text-gray-400 sm:w-36">{label}</span>
      <div className="h-2 min-w-0 flex-1 rounded bg-graphite-700">
        <div className="h-2 rounded bg-forest-400" style={{ width: `${pct}%` }} />
      </div>
      <span className="w-10 shrink-0 text-right text-gray-300">{pct}%</span>
    </div>
  )
}

// Backend errors are {detail: string | {blocks, reasons} | [...]};
// api.ts throws the raw body. Show the guard's words, not JSON.
function errText(e: unknown): string {
  const msg = String(e)
  const m = msg.match(/\{.*\}/s) || msg.match(/\[.*\]/s)
  if (m) {
    try {
      const detail = JSON.parse(m[0])?.detail ?? JSON.parse(m[0])
      if (typeof detail === 'string') return detail
      if (Array.isArray(detail?.blocks)) return detail.blocks.join('; ')
      if (Array.isArray(detail)) return detail.map((d: Record<string, unknown>) => d?.msg ?? String(d)).join('; ')
    } catch { /* keep raw message */ }
  }
  return msg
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
  // Evolution Chains (M3 Part B).
  const [chainSpecies, setChainSpecies] = useState('pikachu')
  const [chain, setChain] = useState<Record<string, unknown> | null>(null)
  const [chainStages, setChainStages] = useState<Record<string, unknown> | null>(null)
  const [evoOrganismId, setEvoOrganismId] = useState('pikachu_001')
  const [evoLevel, setEvoLevel] = useState(36)
  const [evoItem, setEvoItem] = useState('thunder-stone')
  const [evoHappiness, setEvoHappiness] = useState(220)
  const [evoTimeOfDay, setEvoTimeOfDay] = useState('')
  const [evoTrigger, setEvoTrigger] = useState('level-up')
  const [elig, setElig] = useState<Record<string, unknown> | null>(null)
  const [evolved, setEvolved] = useState<Record<string, unknown> | null>(null)
  const [evoEvents, setEvoEvents] = useState<Record<string, unknown>[]>([])

  const [seedError, setSeedError] = useState<string | null>(null)
  const [evoEventsLoaded, setEvoEventsLoaded] = useState(false)
  useEffect(() => {
    api.evolutionSeedData()
      .then((d) => setSeedRows(Array.isArray(d.species) ? d.species : []))
      .catch((e) => setSeedError(errText(e)))
  }, [])
  // Breeding species from evolution seed-data rows, else benchmarks.
  const seedSpecies = normalizeSpeciesList(seedRows)
  const { species: benchmarkSpecies, source: benchmarkSource } =
    useSpeciesList(() => api.listOrganisms())
  const breedingSpecies = seedSpecies.length ? seedSpecies : benchmarkSpecies
  // Chain species from the canonical chain store (includes
  // later-generation members, flagged in the picker).
  const { species: chainSpeciesList, source: chainSource } =
    useSpeciesList(() => api.canonicalChains())

  const parentDesc = (species: string, sex: string, id: string) => ({
    id, species, sex, age_ticks: 80, mature: true, energy: 0.9, injury: 0.0, reproductive_drive: 0.8,
  })

  const checkCompat = async () => {
    setBusy(true); setError(null); setCompat(null)
    try {
      setCompat(await api.evolutionCompatibility(
        parentDesc(speciesA, 'male', `${speciesA}_dad`),
        parentDesc(speciesB, 'female', `${speciesB}_mom`)))
    } catch (e) { setError(errText(e)) } finally { setBusy(false) }
  }

  const breed = async () => {
    setBusy(true); setError(null); setBred(null)
    try {
      const r = await api.evolutionBreed(speciesA, 42,
        parentDesc(speciesA, 'male', `${speciesA}_dad`),
        parentDesc(speciesB, 'female', `${speciesB}_mom`))
      setBred(r); setOffspringId(r.offspring_id); setDev(null); setDevEvents([])
    } catch (e) { setError(errText(e)) } finally { setBusy(false) }
  }

  const loadDev = async () => {
    if (!offspringId) return
    setBusy(true); setError(null)
    try { setDev(await api.evolutionOffspringDevelopment(offspringId)) }
    catch (e) { setError(errText(e)) } finally { setBusy(false) }
  }

  const advance = async (steps: number) => {
    if (!offspringId) return
    setBusy(true); setError(null)
    try {
      const r = await api.evolutionAdvanceOffspring(offspringId, steps)
      if (!r?.development || !Array.isArray(r.events)) {
        throw new Error(typeof r?.detail === 'string' ? r.detail : 'unexpected advance response')
      }
      setDev({ development: r.development, inherited_params: (dev as Record<string, unknown> | null)?.inherited_params, juvenile_state: (dev as Record<string, unknown> | null)?.juvenile_state, genome: (dev as Record<string, unknown> | null)?.genome })
      setDevEvents((ev) => [...r.events, ...ev].slice(0, 20))
    } catch (e) { setError(errText(e)) } finally { setBusy(false) }
  }

  const runForest = async () => {
    setBusy(true); setError(null)
    try { setForest(await api.runEvolutionForest(200, 42)) }
    catch (e) { setError(errText(e)) } finally { setBusy(false) }
  }

  // Evolution Chains (M3 Part B) — canonical individual evolution.
  const evoFacts = () => ({
    id: evoOrganismId, species: chainSpecies, dev_stage: 'adult', mature: true,
    energy: 0.9, injury: 0.0, age_ticks: 100,
  })
  const evoContext = () => {
    const ctx: Record<string, unknown> = { trigger: evoTrigger }
    if (evoTrigger === 'level-up') { ctx.level = evoLevel; ctx.happiness = evoHappiness; if (evoTimeOfDay) ctx.time_of_day = evoTimeOfDay }
    if (evoTrigger === 'use-item') ctx.item = evoItem
    if (evoTrigger === 'trade') ctx.traded = true
    return ctx
  }

  const loadChain = async () => {
    setBusy(true); setError(null); setChain(null); setChainStages(null); setElig(null); setEvolved(null)
    try {
      const [c, s] = await Promise.all([api.canonicalChain(chainSpecies), api.canonicalStages(chainSpecies)])
      setChain(c); setChainStages(s)
    } catch (e) { setError(errText(e)) } finally { setBusy(false) }
  }

  const checkEligibility = async () => {
    setBusy(true); setError(null); setElig(null)
    try { setElig(await api.canonicalEligibility(evoFacts(), evoContext())) }
    catch (e) { setError(errText(e)) } finally { setBusy(false) }
  }

  const evolve = async () => {
    setBusy(true); setError(null); setEvolved(null)
    try {
      const r = await api.canonicalEvolve(evoFacts(), evoContext())
      setEvolved(r)
      const ev = await api.canonicalEvents(evoOrganismId)
      setEvoEvents(Array.isArray(ev) ? ev : (ev?.events ?? []))
      setEvoEventsLoaded(true)
    } catch (e) { setError(errText(e)) } finally { setBusy(false) }
  }

  const loadEvoEvents = async () => {
    setBusy(true); setError(null)
      try {
        const ev = await api.canonicalEvents(evoOrganismId)
        setEvoEvents(Array.isArray(ev) ? ev : (ev?.events ?? []))
        setEvoEventsLoaded(true)
      }
    catch (e) { setError(errText(e)) } finally { setBusy(false) }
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
    <div className="p-4 sm:p-6">
      <h1 className="break-words text-2xl font-bold text-forest-300">Evolution Lab — Milestone 1: Reproduction &amp; Breeding</h1>
      <p className="mt-2 text-gray-400">
        Breeding is not scripted: in the simulation, organisms choose mates by utility and breed only
        when the lifecycle&apos;s reproduce guard fires. The controls below run the same compatibility
        and physiology guards — they can never force an incompatible or immature pairing. Offspring
        hatch as stage-scaled juveniles, never as adults. All numbers below are measured by the backend.
      </p>
      {error && <p className="mt-4 break-words rounded bg-red-900/40 p-3 text-sm text-red-300">{error}</p>}

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <section className="min-w-0 rounded border border-graphite-700 bg-graphite-800 p-4">
          <h2 className="text-lg font-semibold text-electric-300">Breeding Laboratory</h2>
          <p className="mt-1 text-sm text-gray-400">Pick two organisms and examine compatibility, then breed through the guards.</p>
          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            <SpeciesPicker species={breedingSpecies} value={speciesA}
              onChange={(v) => { setSpeciesA(v); setCompat(null); setBred(null) }} label="Parent A (male)" />
            <SpeciesPicker species={breedingSpecies} value={speciesB}
              onChange={(v) => { setSpeciesB(v); setCompat(null); setBred(null) }} label="Parent B (female)" />
          <div className="mt-4 max-w-3xl"><LazyOrganism3DViewer species={speciesA} compact title={`${speciesA} — breeding parent in 3D`} /></div>
          </div>
          {!seedSpecies.length && benchmarkSource === 'fallback' && (
            <p className="mt-1 text-xs text-gray-500">Backend unreachable — showing the original 151 from the local dex map.</p>
          )}
          {seedError && (
            <p className="mt-1 break-words text-xs text-amber-300">
              Reference life-history seed data unavailable ({seedError}) — breeding still runs through the backend guards.
            </p>
          )}
          {!compat && !bred && (
            <p className="mt-3 text-sm text-gray-500">No result yet — check compatibility, or breed through the guards.</p>
          )}
          <div className="mt-3 flex flex-wrap gap-3">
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
              <p className="break-words text-gray-300">Nest: {fmtVal((bred.nest_site as Record<string, unknown>)?.nest_type)} · care level {String(bred.care_level)} · lineage <span className="break-all">{String(bred.lineage_id ?? '—')}</span></p>
              <p className="break-words text-gray-300">
                Predicted ranges (±5% of inherited value):{' '}
                {Object.entries((bred.predicted_offspring_ranges as Record<string, number[]>) ?? {})
                  .map(([k, r]) => `${k.replace(/_/g, ' ')} ${r[0]}–${r[1]}`).join(' · ')}
              </p>
              <p className="text-gray-400">Inherited temp tolerance: {String((bred.event as Record<string, unknown>)?.details ? ((bred.event as Record<string, unknown>).details as Record<string, unknown>).inherited_temp_tolerance_c : '')} °C</p>
            </div>
          )}
          {seedRows.length > 0 && (
            <div className="mt-4 text-xs text-gray-400">
              <p className="font-semibold text-gray-300">Reference life history (seed data — not measured Pokémon biology)</p>
              {seedRows.filter((r) => r.species === speciesA).map((r) => (
                <p key={String(r.species)} className="break-words">Maturation {String(r.maturation_ticks)} ticks · lifespan {String(r.lifespan_ticks)} · clutch {String(r.offspring_per_breeding)} · {String(r.mating_system)} · care {String(r.parental_care)}</p>
              ))}
              {!seedRows.some((r) => r.species === speciesA) && (
                <p>No seed life-history row for {speciesA} — the backend uses its default maturation/lifespan for this species.</p>
              )}
            </div>
          )}
        </section>

        <section className="min-w-0 rounded border border-graphite-700 bg-graphite-800 p-4">
          <h2 className="text-lg font-semibold text-electric-300">Offspring Development</h2>
          <p className="mt-1 text-sm text-gray-400">Incubation, hatching, juvenile growth, maturation — physiology scales with stage.</p>
          <div className="mt-4 flex flex-wrap gap-3">
            <input value={offspringId} onChange={(e) => setOffspringId(e.target.value)} placeholder="offspring id" className="min-w-0 max-w-full flex-1 rounded border border-graphite-600 bg-graphite-900 px-2 py-1 text-sm sm:flex-none" />
            <button onClick={loadDev} disabled={busy || !offspringId} className="rounded bg-forest-600 px-3 py-1 text-sm hover:bg-forest-500 disabled:opacity-50">Load</button>
            <button onClick={() => advance(10)} disabled={busy || !offspringId} className="rounded bg-graphite-600 px-3 py-1 text-sm hover:bg-graphite-500 disabled:opacity-50">Advance 10 ticks</button>
            <button onClick={() => advance(40)} disabled={busy || !offspringId} className="rounded bg-graphite-600 px-3 py-1 text-sm hover:bg-graphite-500 disabled:opacity-50">Advance 40 ticks</button>
          </div>
          {!devRec?.development && (
            <p className="mt-4 text-sm text-gray-500">
              {offspringId ? 'Not loaded yet — Load, or Advance to move development forward.' : 'Breed above (the offspring id fills in), or paste an offspring id from an earlier breed.'}
            </p>
          )}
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

      <section className="mt-6 min-w-0 rounded border border-graphite-700 bg-graphite-800 p-4">
        <h2 className="text-lg font-semibold text-electric-300">Living Forest — autonomous breeding</h2>
        <p className="mt-1 text-sm text-gray-400">Runs the forest with evolution enabled: pairings are chosen by the organisms themselves, inside the simulation.</p>
        <button onClick={runForest} disabled={busy} className="mt-3 rounded bg-forest-600 px-3 py-1 text-sm hover:bg-forest-500 disabled:opacity-50">Run 200 steps (seed 42)</button>
        {!evoStats && <p className="mt-3 text-sm text-gray-500">No run yet.</p>}
        {evoStats && (
          <div className="mt-3 break-words text-sm text-gray-300">
            <p>Pairings {String((evoStats.stats as Record<string, unknown>).pairings)} · pairing failures {String((evoStats.stats as Record<string, unknown>).pairing_failures)} · fertilizations {String((evoStats.stats as Record<string, unknown>).fertilizations)} · hatchings {String((evoStats.stats as Record<string, unknown>).hatchings)} · maturations {String((evoStats.stats as Record<string, unknown>).maturations)} · care feedings {String((evoStats.stats as Record<string, unknown>).care_feedings)}</p>
            <p className="text-xs text-gray-400">Deterministic per seed — re-running seed 42 reproduces these numbers exactly.</p>
          </div>
        )}
      </section>

      <section className="mt-6 min-w-0 rounded border border-graphite-700 bg-graphite-800 p-4">
        <h2 className="text-lg font-semibold text-electric-300">Evolution Chains — canonical individual evolution (M3 Part B)</h2>
        <p className="mt-1 text-sm text-gray-400">
          Chains are canonical fictional data from PokéAPI (evolution-chain), distinct from biological interpretation.
          A canonical evolution preserves organism identity and lineage — same organism, new species stage — and never
          creates a Darwinian species. Eligibility guards cannot be bypassed: an ineligible evolve call returns 422
          with reasons. Pre-evolutions (babies) may evolve forward; they may not breed.
        </p>
        <div className="mt-4 grid gap-3 sm:grid-cols-[minmax(0,20rem)_1fr] sm:items-start">
          <div className="min-w-0">
            <SpeciesPicker
              species={chainSpeciesList}
              value={chainSpecies}
              onChange={(v) => { setChainSpecies(v); setChain(null); setChainStages(null); setElig(null); setEvolved(null) }}
              label="Chain species"
              flagLaterGeneration
            />
            {chainSource === 'fallback' && (
              <p className="mt-1 text-xs text-gray-500">Backend unreachable — showing the original 151 from the local dex map.</p>
            )}
          </div>
          <div className="flex flex-wrap items-end gap-3">
          <button onClick={loadChain} disabled={busy} className="rounded bg-forest-600 px-3 py-1 text-sm hover:bg-forest-500 disabled:opacity-50">Load chain</button>
          <label className="text-sm text-gray-300">Organism ID
            <input value={evoOrganismId} onChange={(e) => setEvoOrganismId(e.target.value)} className="ml-2 w-36 rounded border border-graphite-600 bg-graphite-900 px-2 py-1 text-sm" />
          </label>
          <label className="text-sm text-gray-300">Trigger
            <select value={evoTrigger} onChange={(e) => setEvoTrigger(e.target.value)} className="ml-2 rounded border border-graphite-600 bg-graphite-900 px-2 py-1 text-sm">
              <option value="level-up">level-up</option>
              <option value="use-item">use-item</option>
              <option value="trade">trade</option>
            </select>
          </label>
          {evoTrigger === 'level-up' && (
            <>
              <label className="text-sm text-gray-300">Level
                <input type="number" value={evoLevel} onChange={(e) => setEvoLevel(Number(e.target.value))} className="ml-2 w-16 rounded border border-graphite-600 bg-graphite-900 px-2 py-1 text-sm" />
              </label>
              <label className="text-sm text-gray-300">Happiness
                <input type="number" value={evoHappiness} onChange={(e) => setEvoHappiness(Number(e.target.value))} className="ml-2 w-16 rounded border border-graphite-600 bg-graphite-900 px-2 py-1 text-sm" />
              </label>
              <label className="text-sm text-gray-300">Time of day
                <select value={evoTimeOfDay} onChange={(e) => setEvoTimeOfDay(e.target.value)} className="ml-2 rounded border border-graphite-600 bg-graphite-900 px-2 py-1 text-sm">
                  <option value="">—</option><option value="day">day</option><option value="night">night</option>
                </select>
              </label>
            </>
          )}
          {evoTrigger === 'use-item' && (
            <label className="text-sm text-gray-300">Item
              <input value={evoItem} onChange={(e) => setEvoItem(e.target.value)} className="ml-2 w-36 rounded border border-graphite-600 bg-graphite-900 px-2 py-1 text-sm" />
            </label>
          )}
          <button onClick={checkEligibility} disabled={busy} className="rounded bg-graphite-600 px-3 py-1 text-sm hover:bg-graphite-500 disabled:opacity-50">Check eligibility</button>
          <button onClick={evolve} disabled={busy} className="rounded bg-electric-600 px-3 py-1 text-sm hover:bg-electric-500 disabled:opacity-50">Evolve (guarded)</button>
          <button onClick={loadEvoEvents} disabled={busy} className="rounded bg-graphite-600 px-3 py-1 text-sm hover:bg-graphite-500 disabled:opacity-50">Load event history</button>
          </div>
        </div>
        {!chainStages && <p className="mt-4 text-sm text-gray-500">No chain loaded yet — Load chain for {chainSpecies}.</p>}
        {chainStages && (
          <div className="mt-4 text-sm text-gray-300">
            <p>Chain {(chain as Record<string, unknown> | null)?.chain_id ? ` #${String((chain as Record<string, unknown>).chain_id)}` : ''} — stages:</p>
            <div className="mt-2 flex flex-wrap gap-1">
              {((chainStages.chain_stages as Record<string, unknown>[]) || []).map((s) => (
                <span key={String(s.species)} className={`rounded px-2 py-1 text-xs ${String(s.species) === chainSpecies ? 'bg-forest-600 text-white' : 'bg-graphite-700 text-gray-400'}`}>
                  {String(s.species)} · {String(s.stage_label)}{(s as Record<string, unknown>).is_baby ? ' (baby)' : ''}{isLaterGeneration(String(s.species)) ? ' · later gen' : ''}{String(s.pre_evolution || '') ? ` ← ${String(s.pre_evolution)}` : ''}
                </span>
              ))}
            </div>
            <p className="mt-2 text-xs text-gray-400">
              Pre-evolution: {String((chainStages.stage as Record<string, unknown>).pre_evolution ?? 'none')} ·
              evolves to: {fmtVal((chainStages.stage as Record<string, unknown>).evolves_to)} ·
              restrictions: {fmtVal((chainStages.stage as Record<string, unknown>).restrictions)}
            </p>
            {((chain as Record<string, unknown> | null)?.root as Record<string, unknown> | undefined) && (
              <div className="mt-2 text-xs text-gray-400">
                <p className="font-semibold text-gray-300">Trigger details (canonical):</p>
                {(chain as Record<string, unknown>).root != null && (
                  <ChainTree node={(chain as Record<string, unknown>).root as Record<string, unknown>} depth={0} />
                )}
              </div>
            )}
          </div>
        )}
        {elig && (
          <div className="mt-4 text-sm">
            <p>Eligible: <span className={elig.eligible ? 'text-forest-300' : 'text-red-300'}>{String(elig.eligible)}</span>
              {elig.target_species ? ` → ${String(elig.target_species)}` : ''}</p>
            {((elig.reasons as string[]) || []).map((r, i) => <p key={i} className="text-gray-300">· {r}</p>)}
            {elig.trigger ? (
              <p className="break-words text-xs text-gray-400">
                Matched trigger: {(() => {
                  const t = elig.trigger as Record<string, unknown>
                  return [t.trigger, t.min_level ? `level ≥ ${String(t.min_level)}` : null,
                    t.item ? `item ${String(t.item)}` : null,
                    t.min_happiness ? `happiness ≥ ${String(t.min_happiness)}` : null,
                    t.time_of_day ? String(t.time_of_day) : null,
                    t.version_group ? `(${String(t.version_group)})` : null]
                    .filter(Boolean).join(' · ')
                })()}
              </p>
            ) : null}
          </div>
        )}
        {evolved && (
          <p className="mt-4 text-sm text-forest-300">
            Evolved: {String(((evolved.event as Record<string, unknown>) || {}).from_species)} → {String(((evolved.event as Record<string, unknown>) || {}).to_species)} ·
            organism {String(((evolved.event as Record<string, unknown>) || {}).organism_id)} · identity preserved.
          </p>
        )}
        {evoEventsLoaded && evoEvents.length === 0 && (
          <p className="mt-4 text-sm text-gray-500">No canonical evolution events recorded for {evoOrganismId} yet (events are in-memory and reset on backend restart).</p>
        )}
        {evoEvents.length > 0 && (
          <div className="mt-4 text-xs text-gray-400">
            <p className="font-semibold text-gray-300">Evolution event history — {evoOrganismId}</p>
            {evoEvents.map((e, i) => <p key={i} className="break-words">· {String(e.from_species)} → {String(e.to_species)} (step {String(e.step ?? '—')}, trigger {String((e.trigger as Record<string, unknown>)?.trigger ?? e.trigger ?? '—')})</p>)}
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

function ChainTree({ node, depth }: { node: Record<string, unknown>; depth: number }) {
  const edges = (node.evolves_to as Record<string, unknown>[]) || []
  return (
    <div style={{ marginLeft: depth * 16 }}>
      <p className="break-words font-mono text-gray-300">{String(node.species)}{(node as Record<string, unknown>).is_baby ? ' (baby)' : ''}{isLaterGeneration(String(node.species)) ? ' (later generation — canonical chain data)' : ''}</p>
      {edges.map((e, i) => (
        <div key={i}>
          <p className="break-words text-gray-400">→ {String(e.to_species)}: {((e.details as Record<string, unknown>[]) || []).map((d) => `${String(d.trigger)}${d.min_level ? ` ≥ ${String(d.min_level)}` : ''}${d.item ? ` (${String(d.item)})` : ''}${d.min_happiness ? ` happiness ≥ ${String(d.min_happiness)}` : ''}${d.time_of_day ? ` ${String(d.time_of_day)}` : ''}`).join(' | ') || 'no details'}</p>
          <ChainTree node={e.node as Record<string, unknown>} depth={depth + 1} />
        </div>
      ))}
    </div>
  )
}
