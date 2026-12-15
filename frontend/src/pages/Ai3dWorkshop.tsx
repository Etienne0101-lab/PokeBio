// P3DES AI 3D Workshop — autonomous 3D engineering studio UI.
// Inspect PQI + engineering record, request diagnosis / refinement
// plan. Candidate-only: nothing here applies, deploys or pushes;
// Stephen approves every production change.
import { useCallback, useEffect, useState } from 'react'
import LazyOrganism3DViewer from '../components/LazyOrganism3DViewer'

const API = '/api/v1/studio'
const BENCHMARK = ['pikachu', 'bulbasaur', 'pidgeotto', 'squirtle',
                   'gyarados']

interface PqiRow { species: string; dex: number; family: string
                   pqi: number; animation_status: string }
interface Defect { id: string; kind: string; severity: string
                   evidence: string; pqi_dimension: string }
interface Record_ {
  species: string; family: string; engineering_status: string
  upaas_compatibility: string; next_priority: string | null
  pqi: { pqi: number; dimensions: Record<string, number>
         label: string }
  defects: Defect[]
  history: { ts: number; kind: string; summary: string }[]
}
interface Status {
  species_tracked: number; pqi_mean: number
  deepseek: { configured: boolean; label: string
              model_routine: string }
  blender: { available: boolean; mode: string
             operations_registered: number }
  governance: string
}
interface Agent { id: string; title: string
                  responsibilities: string; tools: string[] }
interface PlanTask { id: string; agent: string; operation: string
                     description: string; priority: number }
interface Plan { id: string; status: string; pqi_before: number
                 expected_outcome: string; tasks: PlanTask[] }

async function getJson<T>(url: string): Promise<T> {
  const r = await fetch(url)
  if (!r.ok) throw new Error(`${url} -> ${r.status}`)
  return r.json() as Promise<T>
}
async function postJson<T>(url: string, body: unknown): Promise<T> {
  const r = await fetch(url, { method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body) })
  if (!r.ok) throw new Error(`${url} -> ${r.status}`)
  return r.json() as Promise<T>
}

const card = 'rounded-xl border border-graphite-700 bg-graphite-900 p-4'
const btn = 'rounded-lg bg-forest-600 px-3 py-2 text-sm font-medium ' +
            'text-white disabled:opacity-50'

export default function Ai3dWorkshop() {
  const [status, setStatus] = useState<Status | null>(null)
  const [agents, setAgents] = useState<Agent[]>([])
  const [ranking, setRanking] = useState<PqiRow[]>([])
  const [species, setSpecies] = useState('pikachu')
  const [record, setRecord] = useState<Record_ | null>(null)
  const [instruction, setInstruction] = useState('')
  const [diagnosis, setDiagnosis] = useState<string | null>(null)
  const [plan, setPlan] = useState<Plan | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    getJson<Status>(`${API}/status`).then(setStatus)
      .catch(e => setError(String(e)))
    getJson<{ agents: Agent[] }>(`${API}/agents`)
      .then(d => setAgents(d.agents)).catch(() => {})
    getJson<{ ranking_worst_first: PqiRow[] }>(`${API}/pqi?limit=15`)
      .then(d => setRanking(d.ranking_worst_first)).catch(() => {})
  }, [])

  const loadRecord = useCallback((sp: string) => {
    setSpecies(sp); setPlan(null); setDiagnosis(null)
    getJson<Record_>(`${API}/species/${sp}`).then(setRecord)
      .catch(e => setError(String(e)))
  }, [])
  useEffect(() => { loadRecord('pikachu') }, [loadRecord])

  const run = async (kind: 'diagnose' | 'plan') => {
    setBusy(true); setError(null)
    try {
      if (kind === 'diagnose') {
        const d = await postJson<{ diagnosis: { source: string
          label: string; summary: string } }>(
          `${API}/diagnose`, { species, instruction })
        setDiagnosis(`[${d.diagnosis.source}] ${d.diagnosis.summary}` +
                     `\n${d.diagnosis.label}`)
      } else {
        setPlan(await postJson<Plan>(`${API}/plan`,
                                     { species, instruction }))
      }
      loadRecord(species)
    } catch (e) { setError(String(e)) } finally { setBusy(false) }
  }

  return (
    <div className="space-y-4 p-4">
      <header>
        <h1 className="text-2xl font-bold">AI 3D Workshop (P3DES)</h1>
        <p className="text-sm opacity-80">
          Autonomous 3D engineering studio: inspect, diagnose, plan
          candidate refinements. {status?.governance}
        </p>
        {status && (
          <p className="mt-1 text-xs opacity-70">
            {status.species_tracked} species tracked · mean PQI{' '}
            {status.pqi_mean} · DeepSeek{' '}
            {status.deepseek.configured
              ? `configured (${status.deepseek.model_routine})`
              : 'unconfigured — local deterministic diagnosis'} ·
            Blender {status.blender.available ? 'worker available'
              : `dry-run plans (${status.blender.operations_registered} operations registered)`}
          </p>)}
        {error && <p className="text-sm text-red-400">{error}</p>}
      </header>

      <div className="flex flex-wrap items-center gap-2">
        {BENCHMARK.map(sp => (
          <button key={sp} onClick={() => loadRecord(sp)}
            className={species === sp ? btn
              : 'rounded-lg border border-graphite-700 px-3 py-2 text-sm'}>
            {sp}</button>))}
        <select aria-label="Worst PQI species" value=""
          onChange={e => e.target.value && loadRecord(e.target.value)}
          className="rounded-lg border border-graphite-700 bg-graphite-900 px-2 py-2 text-sm">
          <option value="">Worst PQI…</option>
          {ranking.map(r => (
            <option key={r.species} value={r.species}>
              {r.species} — PQI {r.pqi}</option>))}
        </select>
      </div>

      <LazyOrganism3DViewer species={species} showSpeciesPicker onSpeciesChange={loadRecord} />

      {record && (
        <section className={card}>
          <h2 className="text-lg font-semibold">
            {record.species} — PQI {record.pqi.pqi} ·{' '}
            {record.engineering_status} · UPAAS{' '}
            {record.upaas_compatibility}</h2>
          <div className="mt-2 grid grid-cols-2 gap-2 text-sm sm:grid-cols-3">
            {Object.entries(record.pqi.dimensions).map(([k, v]) => (
              <div key={k}>
                <div className="flex justify-between">
                  <span>{k.replace(/_/g, ' ')}</span><span>{v}</span>
                </div>
                <div className="h-1.5 rounded bg-graphite-700">
                  <div className="h-1.5 rounded bg-forest-500"
                       style={{ width: `${v}%` }} />
                </div>
              </div>))}
          </div>
          <p className="mt-2 text-xs opacity-70">{record.pqi.label}</p>
          <h3 className="mt-3 font-medium">
            Defects ({record.defects.length}) — next:{' '}
            {record.next_priority ?? 'none'}</h3>
          <ul className="mt-1 space-y-1 text-sm">
            {record.defects.map(d => (
              <li key={d.id}>
                <span className="font-medium">[{d.severity}] {d.kind}</span>
                {' — '}{d.evidence}</li>))}
          </ul>
          {record.history.length > 0 && (
            <details className="mt-2 text-xs opacity-80">
              <summary>Engineering memory ({record.history.length})</summary>
              <ul>{record.history.slice(-8).map((h, i) => (
                <li key={i}>{new Date(h.ts * 1000).toLocaleString()} ·{' '}
                  {h.kind}: {h.summary}</li>))}</ul>
            </details>)}
        </section>)}

      <section className={card}>
        <label className="text-sm font-medium" htmlFor="instruction">
          Instruction to the Chief 3D Architect</label>
        <input id="instruction" value={instruction} maxLength={500}
          onChange={e => setInstruction(e.target.value)}
          placeholder="e.g. Improve tail articulation during running"
          className="mt-1 w-full rounded-lg border border-graphite-700 bg-graphite-800 px-3 py-2 text-sm" />
        <div className="mt-2 flex gap-2">
          <button className={btn} disabled={busy}
                  onClick={() => run('diagnose')}>Diagnose</button>
          <button className={btn} disabled={busy}
                  onClick={() => run('plan')}>Refinement plan</button>
        </div>
        {diagnosis && (
          <pre className="mt-3 whitespace-pre-wrap text-sm">
            {diagnosis}</pre>)}
        {plan && (
          <div className="mt-3 text-sm">
            <p className="font-medium">{plan.id} · {plan.status} ·
              PQI before {plan.pqi_before}</p>
            <p className="opacity-80">{plan.expected_outcome}</p>
            <ol className="mt-2 list-decimal space-y-1 pl-5">
              {plan.tasks.map(t => (
                <li key={t.id}><span className="font-medium">
                  {t.agent}</span> · {t.operation} — {t.description}
                  {' '}(priority {t.priority})</li>))}
            </ol>
          </div>)}
      </section>

      <section className={card}>
        <h2 className="text-lg font-semibold">Engineering team</h2>
        <ul className="mt-2 space-y-2 text-sm">
          {agents.map(a => (
            <li key={a.id}><span className="font-medium">{a.title}</span>
              {' — '}{a.responsibilities}
              <span className="block text-xs opacity-70">
                tools: {a.tools.join(', ')}</span></li>))}
        </ul>
      </section>
    </div>
  )
}
