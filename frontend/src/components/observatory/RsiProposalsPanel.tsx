// RSI Lane 4 orchestrator panel — ranked, bounded proposals from
// Lane 1 telemetry, Lane 2 visual QA and Lane 3 parameter evolution,
// awaiting Stephen's one-line decision. Read-only: nothing here
// applies, deploys or pushes.
import { useEffect, useState } from 'react'

interface Proposal {
  id: string; source: string; species: string | null
  family: string | null; state: string | null; kind: string
  title: string; status: string
  triage: { score: number; severity: number; evidence_factor: number
            confidence: number; corroborated: boolean }
  bounded_change: { description: string }
  expected_metric_movement: string
  rollback: string
  corroborated_by?: string[]
}
interface Payload {
  label: string; proposals: Proposal[]
  counts: { total: number; awaiting_stephen: number
            collecting_evidence: number
            by_source: Record<string, number> }
}

export default function RsiProposalsPanel() {
  const [data, setData] = useState<Payload | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let live = true
    const load = () => {
      if (document.visibilityState !== 'visible') return
      fetch('/api/v1/telemetry/rsi/proposals')
        .then((r) => (r.ok ? r.json()
          : Promise.reject(new Error(String(r.status)))))
        .then((d) => { if (live) { setData(d); setError(null) } })
        .catch((e) => { if (live) setError(String(e)) })
    }
    load()
    const t = window.setInterval(load, 30_000)
    return () => { live = false; window.clearInterval(t) }
  }, [])

  return (
    <section className="rounded-xl border border-graphite-700 bg-graphite-800/60 p-4">
      <h2 className="text-base font-semibold text-gray-100">
        RSI orchestrator proposals (Lane 4)
      </h2>
      <p className="mt-1 text-xs text-gray-400">
        Lane 1–3 candidates triaged by severity × evidence ×
        confidence into bounded proposals. Each awaits Stephen's
        one-line approve / reject / defer — nothing auto-applies,
        auto-deploys or auto-pushes.
      </p>
      {error && (
        <p className="mt-2 text-xs text-red-300">
          Proposals unavailable ({error}).
        </p>
      )}
      {data && (
        <>
          <p className="mt-2 text-xs text-gray-400">
            {data.counts.awaiting_stephen} awaiting decision ·{' '}
            {data.counts.collecting_evidence} collecting evidence ·{' '}
            {Object.entries(data.counts.by_source)
              .map(([s, n]) => `${s.replace(/_/g, ' ')} ${n}`)
              .join(' · ') || 'no candidates yet'}
          </p>
          {data.proposals.length === 0 ? (
            <p className="mt-1 text-xs text-gray-400">
              No proposals — lanes have produced no candidates, or
              all are decided. That is the healthy state.
            </p>
          ) : (
            <ul className="mt-2 space-y-2">
              {data.proposals.map((p) => (
                <li key={p.id}
                  className="rounded-lg border border-graphite-700 p-2 text-xs text-gray-300">
                  <span className="font-semibold">
                    [{p.triage.score.toFixed(1)}]
                  </span>{' '}
                  {p.title}
                  <div className="mt-1 text-gray-500">
                    {p.source.replace(/_/g, ' ')} ·{' '}
                    {p.status.replace(/_/g, ' ')}
                    {p.corroborated_by
                      ? ` · corroborated by ${p.corroborated_by.join(', ')}`
                      : ''}
                    {' '}· severity {p.triage.severity.toFixed(2)} ·
                    evidence {p.triage.evidence_factor.toFixed(2)} ·
                    confidence {p.triage.confidence.toFixed(2)}
                  </div>
                  <div className="mt-1">
                    Change: {p.bounded_change.description}
                  </div>
                  <div className="text-gray-500">
                    Expected: {p.expected_metric_movement} ·
                    Rollback: {p.rollback}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  )
}
