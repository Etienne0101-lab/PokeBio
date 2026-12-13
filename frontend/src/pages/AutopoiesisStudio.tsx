// Autopoiesis Studio (v1.1) — native autonomous behavioral manifestation.
//
// The seven lifecycle phases (initialize, grow, mature, mutate,
// reproduce, dormancy, recycle) emerge from physiology guards in the
// backend; this page only displays them. Every number comes from the
// /api/v1/autopoiesis API — no random walks, no mock generator.
// Layout reference: the supplied autopoietic-organism demo's
// phase-controls + vitals panels (design only, not its numbers).
import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import SpeciesPicker from '../components/SpeciesPicker'
import { useSpeciesList } from '../lib/species'
import { RawData, fmtVal } from '../components/organismUi'

const PHASES = ['initialize', 'grow', 'mature', 'mutate', 'reproduce', 'dormancy', 'recycle']

type Org = {
  id: string; species: string; lineage_id: string; phase: string; age_ticks: number
  genome: { utility_weights: Record<string, number>; behavior_costs: Record<string, number>; personality: Record<string, number> }
  physiology: Record<string, number | null>; mutation_budget: number
  history: { phase: string; step: number; reason: string }[]
  mutations_proposed: number; mutations_adopted: number; mutations_rejected: number
  offspring: number; dormancy_ticks: number; proposals: string[]
}

function Bar({ label, value }: { label: string; value: number | null }) {
  const v = value ?? 0
  const pct = Math.round(Math.max(0, Math.min(1, v)) * 100)
  return (
    <div className="flex items-center gap-2 text-xs">
      <span className="w-28 text-gray-400">{label}</span>
      <div className="h-2 flex-1 rounded bg-graphite-700">
        <div className="h-2 rounded bg-forest-400" style={{ width: `${pct}%` }} />
      </div>
      <span className="w-10 text-right text-gray-300">{pct}%</span>
    </div>
  )
}

export default function AutopoiesisStudio() {
  const [species, setSpecies] = useState('pikachu')
  const { species: speciesList, source: speciesSource } = useSpeciesList(() => api.listOrganisms())
  const [org, setOrg] = useState<Org | null>(null)
  const [stats, setStats] = useState<Record<string, number> | null>(null)
  const [proposal, setProposal] = useState<Record<string, unknown> | null>(null)
  const [verdict, setVerdict] = useState<Record<string, unknown> | null>(null)
  const [lineage, setLineage] = useState<Record<string, unknown> | null>(null)
  const [forest, setForest] = useState<Record<string, unknown> | null>(null)
  const [events, setEvents] = useState<Record<string, unknown>[]>([])
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const refreshStats = () => api.autopoiesisStats().then(setStats).catch((e) => setError(String(e)))
  useEffect(() => { refreshStats() }, [])

  const create = async () => {
    setBusy(true); setError(null)
    try {
      const o = await api.createAutopoieticOrganism(species, 42)
      setOrg(o); setProposal(null); setVerdict(null); setLineage(null); setEvents([])
      refreshStats()
    } catch (e) { setError(String(e)) } finally { setBusy(false) }
  }

  const tick = async (steps: number) => {
    if (!org) return
    setBusy(true)
    try {
      const r = await api.tickAutopoieticOrganism(org.id, steps)
      setOrg(r.organism); setEvents((e) => [...r.events, ...e].slice(0, 30))
    } catch (e) { setError(String(e)) } finally { setBusy(false) }
  }

  const propose = async (source: 'rule_based' | 'ai') => {
    if (!org) return
    setBusy(true); setVerdict(null)
    try { setProposal(await api.proposeMutation(org.id, source)) }
    catch (e) { setError(String(e)) } finally { setBusy(false) }
  }

  const evaluate = async () => {
    if (!org || !proposal) return
    setBusy(true)
    try {
      const r = await api.evaluateMutation(org.id, String(proposal.id))
      setVerdict(r.verdict)
      setProposal(r.proposal)
      setOrg(await api.getAutopoieticOrganism(org.id))
      refreshStats()
    } catch (e) { setError(String(e)) } finally { setBusy(false) }
  }

  const loadLineage = async () => {
    if (!org) return
    try { setLineage(await api.getLineage(org.id)) } catch (e) { setError(String(e)) }
  }

  const reproduce = async () => {
    if (!org) return
    setBusy(true)
    try {
      const r = await api.reproduceOrganism(org.id)
      setOrg(r.parent); setEvents((e) => [{ step: r.parent.age_ticks, type: 'reproduction', offspring: r.offspring.id }, ...e])
      refreshStats()
    } catch (e) { setError(String(e)) } finally { setBusy(false) }
  }

  const runForest = async () => {
    setBusy(true); setError(null)
    try { setForest(await api.runAutopoieticForest(120, 42)); refreshStats() }
    catch (e) { setError(String(e)) } finally { setBusy(false) }
  }

  return (
    <div className="p-6">
      <h1 className="text-2xl font-bold text-forest-300">Autopoiesis Studio</h1>
      <p className="mt-2 text-gray-400">
        The organism maintains, modifies, and reproduces itself. Phases emerge from physiology —
        not from a timer. Mutations are validated data, adopted only on measured fitness improvement
        in a shadow simulation. All numbers below are measured by the backend.
      </p>
      {error && <p className="mt-4 rounded bg-red-900/40 p-3 text-sm text-red-300">{error}</p>}

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* Lifecycle panel */}
        <section className="rounded border border-graphite-700 bg-graphite-800 p-4">
          <h2 className="text-lg font-semibold text-electric-300">Lifecycle</h2>
          <div className="mt-3 min-w-0">
            <SpeciesPicker species={speciesList} value={species} onChange={setSpecies} />
            {speciesSource === 'fallback' && (
              <p className="mt-1 text-xs text-gray-500">Backend unreachable — showing the original 151 from the local dex map.</p>
            )}
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <button onClick={create} disabled={busy}
              className="rounded bg-forest-600 px-3 py-1 text-sm hover:bg-forest-500 disabled:opacity-50">
              {org ? 'New organism' : 'Create organism'}
            </button>
            {org && <>
              <button onClick={() => tick(1)} disabled={busy} className="rounded bg-graphite-700 px-3 py-1 text-sm hover:bg-graphite-600">Tick +1</button>
              <button onClick={() => tick(10)} disabled={busy} className="rounded bg-graphite-700 px-3 py-1 text-sm hover:bg-graphite-600">Tick +10</button>
              <button onClick={() => tick(50)} disabled={busy} className="rounded bg-graphite-700 px-3 py-1 text-sm hover:bg-graphite-600">Tick +50</button>
            </>}
          </div>
          {org && (
            <div className="mt-4 space-y-3">
              <p className="text-sm text-gray-300">
                <span className="text-electric-400">{org.id}</span> · {org.species} · age {org.age_ticks} ticks ·
                lineage <span className="text-gray-400">{org.lineage_id}</span> · mutation budget {org.mutation_budget}
              </p>
              <div className="flex flex-wrap gap-2">
                {PHASES.map((p) => (
                  <span key={p} className={`rounded-full px-3 py-1 text-xs ${org.phase === p ? 'bg-forest-500 text-white' : 'bg-graphite-700 text-gray-400'}`}>
                    {p}
                  </span>
                ))}
              </div>
              <div className="space-y-1">
                <Bar label="Energy" value={org.physiology.energy as number} />
                <Bar label="Hunger" value={org.physiology.hunger as number} />
                <Bar label="Hydration" value={org.physiology.hydration as number} />
                <Bar label="Fatigue" value={org.physiology.fatigue as number} />
                <Bar label="Stress" value={org.physiology.stress as number} />
                <Bar label="Repro drive" value={org.physiology.reproductive_drive as number} />
              </div>
              <div className="flex gap-2">
                <button onClick={() => org && api.setDormancy(org.id, 'enter').then(setOrg).catch((e) => setError(String(e)))}
                  className="rounded bg-graphite-700 px-3 py-1 text-xs hover:bg-graphite-600">Enter dormancy</button>
                <button onClick={() => org && api.setDormancy(org.id, 'exit').then(setOrg).catch((e) => setError(String(e)))}
                  className="rounded bg-graphite-700 px-3 py-1 text-xs hover:bg-graphite-600">Wake</button>
                <button onClick={() => org && api.recycleOrganism(org.id).then((r) => setOrg(r.organism)).catch((e) => setError(String(e)))}
                  className="rounded bg-graphite-700 px-3 py-1 text-xs hover:bg-graphite-600">Recycle (biomass)</button>
              </div>
              <div>
                <h3 className="text-sm font-semibold text-gray-300">Transition history</h3>
                <ul className="mt-1 max-h-32 space-y-1 overflow-auto text-xs text-gray-400">
                  {org.history.slice(-10).map((h, i) => (
                    <li key={i}>tick {h.step}: → {h.phase} — {h.reason}</li>
                  ))}
                  {org.history.length === 0 && <li>No transitions yet — tick the organism.</li>}
                </ul>
              </div>
            </div>
          )}
        </section>

        {/* Mutation Lab */}
        <section className="rounded border border-graphite-700 bg-graphite-800 p-4">
          <h2 className="text-lg font-semibold text-electric-300">Mutation Lab</h2>
          <p className="mt-1 text-xs text-gray-500">
            Proposals are JSON patches to the policy genome (utility weights, behavior costs,
            personality). They are schema-validated, checked for physiological consistency, and
            adopted only if a seeded shadow simulation measures a fitness improvement.
          </p>
          <div className="mt-3 flex gap-2">
            <button onClick={() => propose('rule_based')} disabled={!org || busy}
              className="rounded bg-forest-600 px-3 py-1 text-sm hover:bg-forest-500 disabled:opacity-50">Propose (rule-based)</button>
            <button onClick={() => propose('ai')} disabled={!org || busy}
              className="rounded bg-graphite-700 px-3 py-1 text-sm hover:bg-graphite-600 disabled:opacity-50">Propose (AI provider)</button>
            <button onClick={evaluate} disabled={!org || !proposal || busy}
              className="rounded bg-electric-600 px-3 py-1 text-sm hover:bg-electric-500 disabled:opacity-50">Evaluate in shadow sim</button>
          </div>
          {proposal && (
            <div className="mt-3 min-w-0 rounded bg-graphite-900 p-3 text-xs text-gray-300">
              <p className="break-words">{fmtVal(proposal)}</p>
              <RawData data={proposal} label="Raw proposal patch (JSON)" />
            </div>
          )}
          {verdict && (
            <div className="mt-3 rounded bg-graphite-900 p-3 text-xs text-gray-300">
              <p className="font-semibold text-forest-300">
                {(verdict as { adopted?: boolean }).adopted ? 'ADOPTED' : 'REJECTED'} —{' '}
                {String((verdict as { reason?: string }).reason ?? '')}
              </p>
              <p className="mt-1">Fitness delta: {String((verdict as { fitness_delta?: number }).fitness_delta ?? '')}</p>
              <p className="break-words">Control: {fmtVal((verdict as { control?: unknown }).control)}</p>
              <p className="break-words">Mutant: {fmtVal((verdict as { mutant?: unknown }).mutant)}</p>
            </div>
          )}
        </section>

        {/* Lineage */}
        <section className="rounded border border-graphite-700 bg-graphite-800 p-4">
          <h2 className="text-lg font-semibold text-electric-300">Lineage</h2>
          <div className="mt-3 flex gap-2">
            <button onClick={reproduce} disabled={!org || busy}
              className="rounded bg-forest-600 px-3 py-1 text-sm hover:bg-forest-500 disabled:opacity-50">Reproduce</button>
            <button onClick={loadLineage} disabled={!org}
              className="rounded bg-graphite-700 px-3 py-1 text-sm hover:bg-graphite-600">Load lineage graph</button>
          </div>
          {org && <p className="mt-2 text-xs text-gray-400">Offspring: {org.offspring} · Adopted: {org.mutations_adopted} · Rejected: {org.mutations_rejected} · Dormancy ticks: {org.dormancy_ticks}</p>}
          {lineage && (
            <div className="mt-3 min-w-0 rounded bg-graphite-900 p-3 text-xs text-gray-300">
              <p className="break-words">{fmtVal(lineage)}</p>
              <RawData data={lineage} label="Raw lineage graph (JSON)" />
            </div>
          )}
          {events.length > 0 && (
            <div className="mt-3">
              <h3 className="text-sm font-semibold text-gray-300">Recent events</h3>
              <ul className="mt-1 max-h-32 space-y-1 overflow-auto text-xs text-gray-400">
                {events.slice(0, 15).map((e, i) => (
                  <li key={i}>tick {String(e.step ?? '')}: {String(e.type ?? '')} {String(e.phase ?? e.offspring ?? '')}</li>
                ))}
              </ul>
            </div>
          )}
        </section>

        {/* Analytics */}
        <section className="rounded border border-graphite-700 bg-graphite-800 p-4">
          <h2 className="text-lg font-semibold text-electric-300">Autopoiesis Analytics</h2>
          <p className="mt-1 text-xs text-gray-500">Real measured counts — no simulated success rates.</p>
          {stats && (
            <div className="mt-3 grid grid-cols-2 gap-2 text-sm">
              {Object.entries(stats).map(([k, v]) => (
                <div key={k} className="rounded bg-graphite-900 p-2">
                  <p className="text-xs text-gray-500">{k.split('_').join(' ')}</p>
                  <p className="font-bold text-forest-300">{v}</p>
                </div>
              ))}
            </div>
          )}
          <button onClick={runForest} disabled={busy}
            className="mt-4 rounded bg-forest-600 px-3 py-1 text-sm hover:bg-forest-500 disabled:opacity-50">
            Run Living Forest with autopoiesis (120 steps, seed 42)
          </button>
          {forest && (
            <div className="mt-3 min-w-0 rounded bg-graphite-900 p-3 text-xs text-gray-300">
              <p className="break-words">{fmtVal((forest as { autopoiesis?: unknown }).autopoiesis ?? forest)}</p>
              <RawData data={(forest as { autopoiesis?: unknown }).autopoiesis ?? forest}
                label="Raw forest autopoiesis (JSON)" />
            </div>
          )}
        </section>
      </div>
    </div>
  )
}
