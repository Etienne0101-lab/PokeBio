import { useEffect, useState } from 'react'

const api = (p: string, init?: RequestInit) =>
  fetch(`/api/v1${p}`, init).then(r => { if (!r.ok) throw new Error(p); return r.json() })
const post = (p: string, body: unknown) => api(p, {
  method: 'POST', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body) })

type Any = Record<string, any>

export default function PaiControlCenter() {
  const [status, setStatus] = useState<Any | null>(null)
  const [proposals, setProposals] = useState<Any[]>([])
  const [evidence, setEvidence] = useState<Any[]>([])
  const [rsi, setRsi] = useState<Any | null>(null)
  const [query, setQuery] = useState('electrocyte bioelectric fish')
  const [exp, setExp] = useState<Any | null>(null)
  const [msg, setMsg] = useState('')

  const load = () => {
    api('/pai/status').then(setStatus).catch(() => setMsg('PAI status unavailable'))
    api('/pai/proposals').then(d => setProposals(d.proposals ?? [])).catch(() => {})
    api('/pai/evidence-queue').then(d => setEvidence(d.evidence_queue ?? [])).catch(() => {})
    api('/pai/rsi-proposals').then(setRsi).catch(() => {})
  }
  useEffect(load, [])

  const ingest = async () => {
    setMsg('Searching OpenAlex / Europe PMC / PubMed…')
    try {
      const r = await post('/pai/research/ingest', { query })
      setMsg(`Queued ${r.queued.added} proposed-evidence records (not authoritative).`)
      load()
    } catch { setMsg('Research ingestion failed — sources labelled in API response.') }
  }
  const runExp = async (propose: boolean) => {
    setMsg('Running bounded Pikachu bioelectric experiment + independent QA…')
    try {
      const r = await post('/pai/experiments/run',
        { candidate: { discharge_cost: 0.03 }, propose })
      setExp(r); setMsg(propose ? 'Experiment done; proposal queued for your decision.'
                                 : 'Experiment done.')
      load()
    } catch { setMsg('Experiment failed.') }
  }
  const decide = async (id: string, decision: string) => {
    try { await post(`/pai/proposals/${id}/decide`, { decision }); load() }
    catch { setMsg('Decision failed (admin token may be required).') }
  }

  const counts = status?.counts ?? {}
  return (
    <div className="p-4 space-y-4 max-w-5xl mx-auto">
      <h1 className="text-2xl font-bold">PAI — Autonomous Intelligence Control Center</h1>
      <p className="text-sm opacity-80">
        Controlled, measurable self-improvement over the existing RSI lanes.
        Level 2 supervised; Level 3 only via the bounded validated auto-apply gate.
        PAI adopts nothing itself — code, genetics, evidence and architecture
        remain your approval. Eval criteria hash: {status?.eval_criteria_hash ?? '…'}
      </p>
      {msg && <p className="text-sm">{msg}</p>}

      <section className="grid grid-cols-2 md:grid-cols-4 gap-3 text-center">
        {[['Agents', status?.agents?.length ?? 8],
          ['Awaiting your decision', counts.awaiting_stephen ?? 0],
          ['Proposed evidence', counts.evidence_queue ?? 0],
          ['RSI proposals (read-only)', rsi?.proposals?.length ?? 0]].map(([k, v]) => (
          <div key={k as string} className="rounded border p-3">
            <div className="text-2xl font-bold">{v as number}</div>
            <div className="text-xs opacity-70">{k as string}</div>
          </div>))}
      </section>

      <section>
        <h2 className="font-semibold">Agent operations</h2>
        <ul className="text-sm space-y-1">
          {(status?.agents ?? []).map((a: Any) => (
            <li key={a.id}><b>{a.name}</b> · autonomy L{a.autonomy} ·
              can: {a.can.join(', ')} · cannot: {a.cannot.join(', ')}</li>))}
        </ul>
        <p className="text-xs opacity-70 mt-1">
          Cycle: {(status?.cycle_stages ?? []).join(' → ')} · Memory:{' '}
          {Object.entries(counts.memory ?? {}).map(([k, v]) => `${k} ${v}`).join(' · ')}
        </p>
      </section>

      <section>
        <h2 className="font-semibold">Research ingestion → proposed-evidence queue</h2>
        <div className="flex gap-2 flex-wrap">
          <input className="border rounded px-2 py-1 flex-1 min-w-52 bg-transparent"
            value={query} onChange={e => setQuery(e.target.value)} />
          <button className="border rounded px-3 py-1" onClick={ingest}>Search &amp; queue</button>
        </div>
        <ul className="text-sm mt-2 space-y-1">
          {evidence.slice(-8).reverse().map((e: Any) => (
            <li key={e.id}>[{e.source}] {e.title} ({e.year ?? 'n.d.'}) — {e.evidence_grade}</li>))}
        </ul>
      </section>

      <section>
        <h2 className="font-semibold">Experiment manager — Pikachu bioelectric energy</h2>
        <div className="flex gap-2 flex-wrap">
          <button className="border rounded px-3 py-1" onClick={() => runExp(false)}>
            Run experiment + QA</button>
          <button className="border rounded px-3 py-1" onClick={() => runExp(true)}>
            Run + queue proposal</button>
        </div>
        {exp && <p className="text-sm mt-2">
          {exp.experiment.experiment_id}: implausible fraction{' '}
          {exp.experiment.baseline_metrics.implausible_fraction} →{' '}
          {exp.experiment.candidate_metrics.implausible_fraction}; QA{' '}
          {exp.qa.passed ? 'passed' : 'did not pass'} (improvement {exp.qa.improvement},
          regression {exp.qa.regression}). Labelled analytic model, not canon.
        </p>}
      </section>

      <section>
        <h2 className="font-semibold">Approval center</h2>
        {proposals.length === 0 && <p className="text-sm opacity-70">No PAI proposals yet.</p>}
        <ul className="text-sm space-y-2">
          {proposals.slice().reverse().map((p: Any) => (
            <li key={p.id} className="border rounded p-2">
              <b>{p.title}</b> · {p.kind} · by {p.agent} · {p.status}
              {p.qa && <> · QA {p.qa.passed ? 'passed' : 'rejected'}</>}
              <div className="opacity-80">{p.summary}</div>
              {p.status === 'awaiting_stephen' && (
                <div className="flex gap-2 mt-1">
                  {['approved', 'rejected', 'deferred'].map(d => (
                    <button key={d} className="border rounded px-2 py-0.5"
                      onClick={() => decide(p.id, d)}>{d}</button>))}
                </div>)}
            </li>))}
        </ul>
      </section>

      <section>
        <h2 className="font-semibold">RSI Lane 4 proposals (read-only)</h2>
        <ul className="text-sm space-y-1">
          {(rsi?.proposals ?? []).slice(0, 10).map((p: Any, i: number) => (
            <li key={p.id ?? i}>{p.title ?? p.kind ?? 'proposal'} — {p.status ?? ''}</li>))}
        </ul>
      </section>
    </div>
  )
}
