// Ecosystem Simulator — run a bounded ecosystem simulation for the
// selected species via POST /simulations and read measured metrics.
// The living 3D habitat itself is WorldForge Studio.
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../lib/api'
import { useStore } from '../store/useStore'
import { DayNightClock } from '../components/daynight/DayNightClock'
import {
  Card, KeyVals, PageShell, RawData, SpeciesSelect, fmtVal, titleCase,
  type AnyObj,
} from '../components/organismUi'

export default function EcosystemSimulator() {
  const { selectedPokemon } = useStore()
  const [count, setCount] = useState(12)
  const [steps, setSteps] = useState(100)
  const [seed, setSeed] = useState(42)
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<AnyObj | null>(null)
  const [error, setError] = useState<string | null>(null)

  const run = () => {
    setBusy(true); setError(null)
    api.runSimulation({ [selectedPokemon]: count }, steps, seed)
      .then((d: AnyObj) => setResult(d))
      .catch((e) => { setResult(null); setError(`Simulation failed: ${String(e)}`) })
      .finally(() => setBusy(false))
  }

  const metrics: AnyObj = result?.metrics ?? {}
  const events: AnyObj[] = Array.isArray(result?.events) ? result.events : []
  const finals: AnyObj[] = Array.isArray(result?.final_states) ? result.final_states : []
  const history: AnyObj[] = Array.isArray(result?.metrics_history) ? result.metrics_history : []

  return (
    <PageShell title="Ecosystem Simulator"
      blurb="Bounded ecosystem runs with measured metrics. For the living 3D habitat with the persistent population, open WorldForge Studio.">
      <div className="mt-4 max-w-2xl"><DayNightClock /></div>
      <SpeciesSelect />
      <div className="mt-4 grid max-w-xl gap-3 sm:grid-cols-3">
        <label className="block text-xs text-gray-400">
          Population
          <input type="number" min={1} max={60} value={count}
            onChange={(e) => setCount(Math.max(1, Math.min(60, Number(e.target.value) || 1)))}
            className="mt-1 block w-full min-w-0 rounded bg-graphite-700 px-2 py-2 text-sm text-gray-100" />
        </label>
        <label className="block text-xs text-gray-400">
          Steps
          <input type="number" min={1} max={500} value={steps}
            onChange={(e) => setSteps(Math.max(1, Math.min(500, Number(e.target.value) || 1)))}
            className="mt-1 block w-full min-w-0 rounded bg-graphite-700 px-2 py-2 text-sm text-gray-100" />
        </label>
        <label className="block text-xs text-gray-400">
          Seed
          <input type="number" value={seed}
            onChange={(e) => setSeed(Number(e.target.value) || 0)}
            className="mt-1 block w-full min-w-0 rounded bg-graphite-700 px-2 py-2 text-sm text-gray-100" />
        </label>
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        <button type="button" onClick={run} disabled={busy}
          className="rounded bg-forest-600 px-4 py-2 text-sm font-medium text-white hover:bg-forest-500 disabled:opacity-50">
          {busy ? 'Simulating…' : `Run ${count} × ${titleCase(selectedPokemon)}`}
        </button>
        <Link to="/worldforge" className="rounded bg-graphite-700 px-4 py-2 text-sm text-gray-200 hover:bg-graphite-600">
          Open living habitat
        </Link>
      </div>
      {error && <p className="mt-3 break-words rounded border border-red-900 bg-red-950/40 p-3 text-sm text-red-300">{error}</p>}
      {!result && !error && !busy && (
        <p className="mt-3 text-sm text-gray-500">No run yet — set population, steps and seed, then run. Same seed and settings reproduce the same run.</p>
      )}
      {result && (
        <div className="mt-5 grid min-w-0 gap-4">
          <Card title={`Run complete — ${fmtVal(result.steps_run)} steps, status ${fmtVal(result.status)}`}>
            <KeyVals data={metrics} />
            <p className="mt-2 text-xs text-gray-500">
              Deterministic: {fmtVal(result.deterministic)} · final organisms: {finals.length} · events: {events.length}
            </p>
            {history.length > 1 && (
              <p className="mt-1 break-words text-xs text-gray-500">
                Avg energy {fmtVal(history[0].avg_energy)} → {fmtVal(history[history.length - 1].avg_energy)}
                {' · '}avg hunger {fmtVal(history[0].avg_hunger)} → {fmtVal(history[history.length - 1].avg_hunger)}
                {' · '}population {fmtVal(history[0].population)} → {fmtVal(history[history.length - 1].population)}
              </p>
            )}
          </Card>
          {finals.length > 0 && (
            <Card title={`Final organisms (${finals.length})`}>
              <ul className="mt-2 max-h-48 space-y-1 overflow-y-auto text-sm text-gray-300">
                {finals.map((f, i) => (
                  <li key={f.id ?? i} className="break-words">
                    {fmtVal(f.id)} · {titleCase(f.species)} · {titleCase(f.behavior)}
                    {' · '}{f.alive ? 'alive' : 'dead'}
                    {typeof f.physiology?.energy === 'number'
                      ? ` · energy ${fmtVal(f.physiology.energy)}` : ''}
                  </li>
                ))}
              </ul>
            </Card>
          )}
          {events.length > 0 && (
            <Card title="Recent events">
              <ul className="mt-2 max-h-48 space-y-1 overflow-y-auto text-sm text-gray-300">
                {events.slice(-15).map((e, i) => (
                  <li key={i} className="break-words">
                    step {fmtVal(e.step ?? e.tick)}: {titleCase(e.type ?? e.event ?? '')}
                    {e.agent ? ` · ${fmtVal(e.agent)}` : ''}
                    {e.species ? ` · ${fmtVal(e.species)}` : ''}
                    {e.cause ? ` · cause: ${titleCase(e.cause)}` : ''}
                  </li>
                ))}
              </ul>
            </Card>
          )}
          <RawData data={result} label="Raw simulation result (JSON)" />
        </div>
      )}
    </PageShell>
  )
}
