// Motion quality (telemetry) panel — RSI Lane 1.
// Telemetry-derived proxy scores per species/state + governed
// correction candidates. Candidates are never auto-applied:
// promotion requires repeated evidence + Stephen's approval.
import { useEffect, useState } from 'react'

interface SpeciesRow {
  species: string
  score: number | null
  worst_state_score: number | null
  samples: number
  states: Record<string, { score: number | null; samples: number }>
}
interface Candidate {
  species: string; state: string; kind: string; metric: string
  threshold: number; rolling_mean?: number; suggested_delta?: number
  breach_batches: number; breach_samples: number
  status: string; approved: boolean; applied: boolean
}
interface Summary {
  label: string; species_tracked: number; batches_total: number
  worst_offenders: SpeciesRow[]; candidates: Candidate[]
}

function scoreColor(score: number | null): string {
  if (score === null) return 'text-gray-400'
  if (score >= 85) return 'text-emerald-300'
  if (score >= 65) return 'text-amber-300'
  return 'text-red-300'
}

export default function MotionQualityPanel() {
  const [data, setData] = useState<Summary | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let live = true
    const load = () => {
      if (document.visibilityState !== 'visible') return
      fetch('/api/v1/telemetry/motion/summary')
        .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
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
        Motion quality (telemetry)
      </h2>
      <p className="mt-1 text-xs text-gray-400">
        Telemetry-derived proxy scores (foot-slide, ground error, wing
        error, overlay registration, snap, frame time) — not visual
        proof. Correction candidates require repeated evidence plus
        Stephen's approval; nothing is auto-applied.
      </p>
      {error && (
        <p className="mt-2 text-xs text-red-300">
          Telemetry unavailable ({error}).
        </p>
      )}
      {data && data.species_tracked === 0 && (
        <p className="mt-2 text-sm text-gray-300">
          No motion telemetry yet — open a 3D viewer or the habitat
          and samples will accumulate here within ~30s.
        </p>
      )}
      {data && data.species_tracked > 0 && (
        <>
          <p className="mt-2 text-xs text-gray-400">
            {data.species_tracked} species tracked ·{' '}
            {data.batches_total} batches ingested · worst first
          </p>
          <ul className="mt-2 space-y-1">
            {data.worst_offenders.slice(0, 10).map((r) => (
              <li key={r.species}
                className="flex items-baseline justify-between gap-2 text-sm">
                <span className="capitalize text-gray-200">{r.species}</span>
                <span className="text-xs text-gray-500">
                  {r.samples} samples · worst state{' '}
                  {r.worst_state_score ?? '—'}
                </span>
                <span className={`font-mono font-semibold ${scoreColor(r.score)}`}>
                  {r.score ?? '—'}
                </span>
              </li>
            ))}
          </ul>
          <h3 className="mt-4 text-sm font-semibold text-gray-100">
            Correction candidates ({data.candidates.length})
          </h3>
          {data.candidates.length === 0 ? (
            <p className="mt-1 text-xs text-gray-400">
              No threshold breaches recorded yet.
            </p>
          ) : (
            <ul className="mt-1 space-y-1 text-xs text-gray-300">
              {data.candidates.slice(0, 12).map((c) => (
                <li key={`${c.species}:${c.state}:${c.kind}`}>
                  <span className="capitalize">{c.species}</span> · {c.state} ·{' '}
                  {c.kind} ({c.metric} mean {c.rolling_mean ?? '—'} &gt;{' '}
                  {c.threshold}, suggested Δ {c.suggested_delta ?? '—'}) ·{' '}
                  {c.breach_batches} batches / {c.breach_samples} samples ·{' '}
                  <span className={c.status === 'ready_for_approval'
                    ? 'text-amber-300' : 'text-gray-400'}>
                    {c.status.replace(/_/g, ' ')}
                  </span>
                  {c.applied ? ' · applied' : ' · not applied'}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  )
}
