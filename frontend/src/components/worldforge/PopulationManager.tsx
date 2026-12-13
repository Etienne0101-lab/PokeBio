// PopulationManager — pick species, counts, starting zones (WorldForge §3.3).
import { useEffect, useState } from 'react'

export const LIVING_FOREST_DEFAULTS: Record<string, { count: number; role: string; zones: string[] }> = {
  pikachu: { count: 8, role: 'small terrestrial omnivore-like organism', zones: ['clearing', 'forest'] },
  bulbasaur: { count: 8, role: 'herbivorous / photosynthetic organism', zones: ['clearing', 'meadow'] },
  caterpie: { count: 12, role: 'small herbivorous insect analogue', zones: ['forest', 'meadow'] },
  pidgeotto: { count: 4, role: 'flying predator', zones: ['canopy', 'clearing'] },
  squirtle: { count: 6, role: 'semi-aquatic organism', zones: ['riverine', 'pond'] },
  oddish: { count: 10, role: 'photosynthetic organism', zones: ['meadow', 'clearing'] },
}

export function PopulationManager({ population, onChange }: {
  population: Record<string, number>
  onChange: (population: Record<string, number>) => void
}) {
  const [draft, setDraft] = useState<Record<string, number>>(population)
  const [applied, setApplied] = useState(false)
  // Stay in sync if the parent population changes elsewhere.
  useEffect(() => { setDraft(population) }, [population])
  const dirty = Object.keys(LIVING_FOREST_DEFAULTS)
    .some((s) => (draft[s] ?? 0) !== (population[s] ?? 0))
  return (
    <section className="rounded border border-graphite-700 bg-graphite-800 p-4">
      <h3 className="font-semibold text-forest-300">3 · Organism Population Manager</h3>
      <div className="mt-2 space-y-2">
        {Object.entries(LIVING_FOREST_DEFAULTS).map(([species, meta]) => (
          <div key={species} className="flex flex-wrap items-center gap-2 text-sm">
            <span className="w-24 capitalize">{species}</span>
            <input type="number" min={0} max={30} value={draft[species] ?? 0}
              aria-label={`${species} count`}
              onChange={(e) => {
                setApplied(false)
                setDraft({ ...draft, [species]: Math.min(30, Math.max(0, Number(e.target.value) || 0)) })
              }}
              className="w-16 rounded bg-graphite-700 px-2 py-1 text-sm" />
            <span className="min-w-0 flex-1 text-xs text-gray-400">{meta.role} · {meta.zones.join(', ')}</span>
          </div>
        ))}
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button onClick={() => { onChange(draft); setApplied(true) }}
          className="rounded bg-forest-600 px-4 py-1 text-sm font-semibold">Apply population</button>
        <span className="text-xs text-gray-400">
          {dirty ? 'Unapplied changes — Live Simulation still uses the previous population.'
            : applied ? 'Applied — used by Live Simulation and the drought experiment.'
            : 'Used by Live Simulation and the drought experiment.'}
        </span>
      </div>
    </section>
  )
}
