// Parameter evolution panel — RSI Lane 3.
// Shadow-evolved animation parameter sets per locomotion family.
// Fitness is a telemetry-derived proxy, not visual truth; candidates
// await Stephen's approval and nothing is auto-applied.
import { useEffect, useState } from 'react'

interface FamilyRow {
  family: string
  overlay_applied: boolean
  overlay_version: number | null
  best_fitness: number | null
  baseline_fitness: number | null
  fitness_gain: number | null
  baseline_source: string | null
  telemetry_samples: number
}
interface Candidate {
  id: string; family: string; kind: string; status: string
  fitness: number; fitness_gain: number; baseline_source: string
  telemetry_samples: number; evidence_runs: number
  approved: boolean; applied: boolean
  genome: Record<string, number>
}
interface Status {
  label: string; families: FamilyRow[]; candidates: Candidate[]
  overlay_version: number
  runs: { id: string; label: string; seed: number }[]
}

export default function ParamEvolutionPanel() {
  const [data, setData] = useState<Status | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let live = true
    const load = () => {
      if (document.visibilityState !== 'visible') return
      fetch('/api/v1/telemetry/evolution')
        .then((r) => (r.ok ? r.json()
          : Promise.reject(new Error(String(r.status)))))
        .then((d) => { if (live) { setData(d); setError(null) } })
        .catch((e) => { if (live) setError(String(e)) })
    }
    load()
    const t = window.setInterval(load, 30_000)
    return () => { live = false; window.clearInterval(t) }
  }, [])

  const awaiting = data?.candidates.filter(
    (c) => c.status === 'ready_for_approval'
      || c.status === 'collecting_evidence') ?? []

  return (
    <section className="rounded-xl border border-graphite-700 bg-graphite-800/60 p-4">
      <h2 className="text-base font-semibold text-gray-100">
        Parameter evolution (RSI Lane 3)
      </h2>
      <p className="mt-1 text-xs text-gray-400">
        Animation parameter genomes evolve in shadow against motion
        telemetry quality scores. Fitness is a proxy, not visual
        truth. Evolved sets become candidates awaiting Stephen's
        approval — never auto-applied; approved sets are reversible.
      </p>
      {error && (
        <p className="mt-2 text-xs text-red-300">
          Evolution status unavailable ({error}).
        </p>
      )}
      {data && (
        <>
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left text-xs text-gray-300">
              <thead>
                <tr className="text-gray-500">
                  <th className="py-1 pr-2">Family</th>
                  <th className="py-1 pr-2">Baseline → best fitness</th>
                  <th className="py-1 pr-2">Gain</th>
                  <th className="py-1 pr-2">Evidence</th>
                  <th className="py-1">Overlay</th>
                </tr>
              </thead>
              <tbody>
                {data.families.map((f) => (
                  <tr key={f.family} className="border-t border-graphite-700/60">
                    <td className="py-1 pr-2 capitalize">{f.family}</td>
                    <td className="py-1 pr-2">
                      {f.baseline_fitness === null
                        ? 'not run yet'
                        : `${f.baseline_fitness.toFixed(2)} → ${f.best_fitness?.toFixed(2)}`}
                    </td>
                    <td className="py-1 pr-2">
                      {f.fitness_gain === null
                        ? '—' : `+${f.fitness_gain.toFixed(2)}`}
                    </td>
                    <td className="py-1 pr-2">
                      {f.baseline_source === 'telemetry'
                        ? `${f.telemetry_samples} samples`
                        : f.baseline_source === 'prior'
                          ? 'prior (no telemetry yet)' : '—'}
                    </td>
                    <td className="py-1">
                      {f.overlay_applied
                        ? `approved v${f.overlay_version}`
                        : 'defaults'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <h3 className="mt-4 text-sm font-semibold text-gray-200">
            Candidate parameter sets awaiting approval ({awaiting.length})
          </h3>
          {awaiting.length === 0 ? (
            <p className="mt-1 text-xs text-gray-400">
              None yet — candidates appear when a shadow-evolved set
              beats the incumbent by ≥0.5 proxy-fitness points.
            </p>
          ) : (
            <ul className="mt-2 space-y-2">
              {awaiting.map((c) => (
                <li key={c.id}
                  className="rounded-lg border border-graphite-700 p-2 text-xs text-gray-300">
                  <span className="font-semibold capitalize">
                    {c.family}
                  </span>{' '}
                  · fitness {c.fitness.toFixed(2)} (+
                  {c.fitness_gain.toFixed(2)}) · {c.status.replace(/_/g, ' ')}
                  {' '}· {c.baseline_source} evidence
                  ({c.telemetry_samples} samples, {c.evidence_runs} run
                  {c.evidence_runs === 1 ? '' : 's'})
                  <div className="mt-1 text-gray-500">
                    {Object.entries(c.genome)
                      .filter(([, v]) => Math.abs(v - 1) > 0.05
                        && Math.abs(v - 0.35) > 0.001)
                      .map(([g, v]) => `${g} ${v.toFixed(2)}`)
                      .join(' · ') || 'near defaults'}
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
