// LiveSimulation — start/pause/step, speed, follow an agent, inspect it.
// Simulation state comes from the backend (authoritative); the page only
// displays it and sends control intents.
import { useState } from 'react'
import { api } from '../../lib/api'
import { speciesColor } from '../../visualization/worldTypes'
import { ChronotypeBadge, SleepStateBadge } from '../daynight/badges'
import { parseChronotype, parseSleepState, previewSleepState, useDayNight } from '../../lib/daynight'
import { comfortColor } from '../../lib/compartments'
import type { WorldAgentState } from '../../visualization/worldTypes'

export function LiveSimulation({ worldId, population, agents, onRun }: {
  worldId: string
  population: Record<string, number>
  agents: WorldAgentState[]
  onRun: (result: { render_state: { agents: WorldAgentState[] }; metrics: Record<string, unknown> }) => void
}) {
  const [steps, setSteps] = useState(60)
  const [seed, setSeed] = useState(42)
  const [running, setRunning] = useState(false)
  const [selected, setSelected] = useState<WorldAgentState | null>(null)
  const [status, setStatus] = useState('')
  const displayedDayNight = useDayNight((s) => s.displayed)

  async function run(drought = 0) {
    setRunning(true)
    setStatus('Running simulation…')
    try {
      const result = await api.simulateWorld(worldId, population, steps, seed, drought)
      onRun(result)
      const m = result.metrics as Record<string, unknown>
      setStatus(`Step ${steps}: ${m.alive}/${m.population} alive · avg energy ${m.avg_energy} · hydration ${m.avg_hydration} · competition ${m.competition_events}`)
    } catch (e) {
      setStatus(`Simulation failed: ${String(e)}`)
    } finally {
      setRunning(false)
    }
  }

  return (
    <section className="rounded border border-graphite-700 bg-graphite-800 p-4">
      <h3 className="font-semibold text-forest-300">4 · Live Simulation</h3>
      <div className="mt-2 flex flex-wrap items-center gap-2 text-sm">
        <label>Steps <input type="number" value={steps} onChange={(e) => setSteps(Number(e.target.value) || 60)} className="w-16 rounded bg-graphite-700 px-2 py-1" /></label>
        <label>Seed <input type="number" value={seed} onChange={(e) => setSeed(Number(e.target.value) || 42)} className="w-16 rounded bg-graphite-700 px-2 py-1" /></label>
        <button onClick={() => run(0)} disabled={running} className="rounded bg-forest-600 px-4 py-1 font-semibold disabled:opacity-50">{running ? 'Running…' : 'Run'}</button>
        <button onClick={() => run(0.8)} disabled={running} className="rounded bg-amber-700 px-4 py-1 font-semibold disabled:opacity-50">Run drought</button>
      </div>
      {status && <p className="mt-2 text-xs text-gray-300">{status}</p>}
      <div className="mt-3">
        <label className="text-xs text-gray-400">Inspect organism</label>
        <select value={selected?.id ?? ''} onChange={(e) => setSelected(agents.find((a) => a.id === e.target.value) ?? null)} className="mt-1 w-full rounded bg-graphite-700 px-2 py-1 text-sm">
          <option value="">— select —</option>
          {agents.map((a) => <option key={a.id} value={a.id}>{a.id} · {a.species} · {a.behavior}</option>)}
        </select>
        {selected && (
          <div className="mt-2 rounded bg-graphite-900 p-2 text-xs">
            <p><span style={{ color: speciesColor(selected.species) }}>●</span> {selected.id} — {selected.behavior} {selected.alive ? '' : '(dead)'}</p>
            <p>Energy {selected.energy} · Hydration {selected.hydration} · Hunger {selected.hunger} · Stress {selected.stress}</p>
            <p>Capabilities: {selected.capabilities.join(', ')}</p>
            {(parseChronotype(selected.chronotype) || parseSleepState(selected.sleep_state)) && (
              <p className="mt-1.5 flex flex-wrap gap-1.5">
                {parseChronotype(selected.chronotype) && (
                  <ChronotypeBadge chronotype={parseChronotype(selected.chronotype)!} />
                )}
                {parseSleepState(selected.sleep_state) ? (
                  <SleepStateBadge sleepState={parseSleepState(selected.sleep_state)!} />
                ) : parseChronotype(selected.chronotype) ? (
                  <SleepStateBadge
                    sleepState={previewSleepState(parseChronotype(selected.chronotype)!, displayedDayNight)}
                    preview
                  />
                ) : null}
              </p>
            )}
            {(selected.compartment_id || selected.env_comfort != null) && (
              <p>
                Environment compartment: {selected.compartment_id ?? '—'}
                {selected.env_comfort != null && (
                  <>
                    {' '}· comfort{' '}
                    <span style={{ color: comfortColor(selected.env_comfort) }}>
                      ● {selected.env_comfort.toFixed(2)}
                    </span>
                  </>
                )}
              </p>
            )}
            <p>Position: [{selected.position.map((v) => v.toFixed(1)).join(', ')}]</p>
          </div>
        )}
      </div>
    </section>
  )
}
