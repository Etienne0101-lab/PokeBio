// EcologicalAnalytics — population distribution, feeding, territories,
// habitat utilisation, movement trails (from render-state positions),
// predator-prey relationships, resource consumption.
import type { WorldAgentState } from '../../visualization/worldTypes'

export function EcologicalAnalytics({ agents, metrics, drought }: {
  agents: WorldAgentState[]
  metrics: Record<string, unknown> | null
  drought: { baseline: Record<string, unknown>; drought: Record<string, unknown>; shifts: Record<string, unknown> } | null
}) {
  const bySpecies: Record<string, number> = {}
  const byBehavior: Record<string, number> = {}
  for (const a of agents) {
    if (!a.alive) continue
    bySpecies[a.species] = (bySpecies[a.species] ?? 0) + 1
    byBehavior[a.behavior] = (byBehavior[a.behavior] ?? 0) + 1
  }
  const aliveFromAgents = agents.filter((a) => a.alive).length
  // Two metrics shapes reach this panel: Live Simulation metrics
  // (alive / avg_hydration / competition_events / zone occupancy)
  // and the persistent-world snapshot (population / avg_energy /
  // avg_hunger / avg_stress, no hydration or competition). Render
  // only fields that are actually present — never "undefined".
  const num = (v: unknown): string | null =>
    typeof v === 'number' && Number.isFinite(v)
      ? String(Math.round(v * 1000) / 1000) : null
  const cards: [string, string][] = []
  if (metrics) {
    const alive = num(metrics.alive) ?? (agents.length ? String(aliveFromAgents) : null)
    const population = num(metrics.population)
    if (alive !== null) {
      cards.push(['Alive', population !== null ? `${alive} / ${population}` : alive])
    }
    const fields: [string, string][] = [
      ['Avg energy', 'avg_energy'], ['Avg hydration', 'avg_hydration'],
      ['Avg hunger', 'avg_hunger'], ['Avg stress', 'avg_stress'],
      ['Competition', 'competition_events'],
      ['Predation', 'predation_events'],
      ['Water-zone use', 'water_zone_occupancy'],
      ['Shelter-zone use', 'shelter_zone_occupancy'],
    ]
    for (const [label, key] of fields) {
      const v = num(metrics[key])
      if (v !== null) cards.push([label, v])
    }
  }
  const shift = (label: string, key: string) => {
    const b = num(drought?.baseline[key])
    const d = num(drought?.drought[key])
    return b !== null && d !== null ? `${label} ${b} → ${d}` : null
  }
  const droughtLine = drought ? [
    shift('Alive', 'alive'), shift('Hydration', 'avg_hydration'),
    shift('Hunger', 'avg_hunger'), shift('Stress', 'avg_stress'),
    shift('Competition', 'competition_events'),
    shift('Water-zone occupancy', 'water_zone_occupancy'),
  ].filter(Boolean).join(' · ') : ''
  return (
    <section className="rounded border border-graphite-700 bg-graphite-800 p-4">
      <h3 className="font-semibold text-forest-300">5 · Ecological Analytics</h3>
      {cards.length > 0 ? (
        <div className="mt-2 grid grid-cols-2 gap-2 text-sm md:grid-cols-4">
          {cards.map(([label, value]) => (
            <div key={label} className="rounded bg-graphite-900 p-2">
              {label}<br /><b>{value}</b>
            </div>
          ))}
        </div>
      ) : <p className="mt-2 text-sm text-gray-400">Run a simulation to see live metrics.</p>}
      <h4 className="mt-3 text-sm font-semibold">Population distribution (alive)</h4>
      {Object.keys(bySpecies).length > 0
        ? <ul className="text-sm">{Object.entries(bySpecies).map(([s, n]) => <li key={s} className="capitalize">{s}: {n}</li>)}</ul>
        : <p className="text-sm text-gray-400">No living organisms loaded yet.</p>}
      <h4 className="mt-3 text-sm font-semibold">Behaviour mix</h4>
      {Object.keys(byBehavior).length > 0
        ? <ul className="text-sm">{Object.entries(byBehavior).map(([b, n]) => <li key={b}>{b}: {n}</li>)}</ul>
        : <p className="text-sm text-gray-400">—</p>}
      {drought && droughtLine && (
        <div className="mt-3 rounded bg-graphite-900 p-2 text-xs">
          <h4 className="text-sm font-semibold text-amber-300">Drought experiment — measured shifts (baseline → drought)</h4>
          <p>{droughtLine}</p>
        </div>
      )}
    </section>
  )
}
