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
  return (
    <section className="rounded border border-graphite-700 bg-graphite-800 p-4">
      <h3 className="font-semibold text-forest-300">5 · Ecological Analytics</h3>
      {metrics ? (
        <div className="mt-2 grid grid-cols-2 gap-2 text-sm md:grid-cols-4">
          <div className="rounded bg-graphite-900 p-2">Alive<br /><b>{String(metrics.alive)} / {String(metrics.population)}</b></div>
          <div className="rounded bg-graphite-900 p-2">Avg energy<br /><b>{String(metrics.avg_energy)}</b></div>
          <div className="rounded bg-graphite-900 p-2">Avg hydration<br /><b>{String(metrics.avg_hydration)}</b></div>
          <div className="rounded bg-graphite-900 p-2">Competition<br /><b>{String(metrics.competition_events)}</b></div>
          <div className="rounded bg-graphite-900 p-2">Predation<br /><b>{String(metrics.predation_events)}</b></div>
          <div className="rounded bg-graphite-900 p-2">Water-zone use<br /><b>{String(metrics.water_zone_occupancy)}</b></div>
          <div className="rounded bg-graphite-900 p-2">Shelter-zone use<br /><b>{String(metrics.shelter_zone_occupancy)}</b></div>
          <div className="rounded bg-graphite-900 p-2">Avg stress<br /><b>{String(metrics.avg_stress)}</b></div>
        </div>
      ) : <p className="mt-2 text-sm text-gray-400">Run a simulation to see live metrics.</p>}
      <h4 className="mt-3 text-sm font-semibold">Population distribution (alive)</h4>
      <ul className="text-sm">{Object.entries(bySpecies).map(([s, n]) => <li key={s} className="capitalize">{s}: {n}</li>)}</ul>
      <h4 className="mt-3 text-sm font-semibold">Behaviour mix</h4>
      <ul className="text-sm">{Object.entries(byBehavior).map(([b, n]) => <li key={b}>{b}: {n}</li>)}</ul>
      {drought && (
        <div className="mt-3 rounded bg-graphite-900 p-2 text-xs">
          <h4 className="text-sm font-semibold text-amber-300">Drought experiment — measured shifts (baseline → drought)</h4>
          <p>Alive {String(drought.baseline.alive)} → {String(drought.drought.alive)} · Hydration {String(drought.baseline.avg_hydration)} → {String(drought.drought.avg_hydration)} · Hunger {String(drought.baseline.avg_hunger)} → {String(drought.drought.avg_hunger)} · Stress {String(drought.baseline.avg_stress)} → {String(drought.drought.avg_stress)}</p>
          <p>Competition {String(drought.baseline.competition_events)} → {String(drought.drought.competition_events)} (Δ {String(drought.shifts.competition_events)}) · Water-zone occupancy {String(drought.baseline.water_zone_occupancy)} → {String(drought.drought.water_zone_occupancy)}</p>
        </div>
      )}
    </section>
  )
}
