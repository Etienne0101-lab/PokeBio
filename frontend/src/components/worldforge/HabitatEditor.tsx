// HabitatEditor — inspect generated terrain, objects, zones and fields.
import { useState } from 'react'
import { api } from '../../lib/api'
import type { WorldData } from '../../visualization/worldTypes'
import { RawData, fmtVal } from '../organismUi'

export function HabitatEditor({ world }: { world: WorldData | null }) {
  const [sample, setSample] = useState<Record<string, unknown> | null>(null)
  const [query, setQuery] = useState('')
  if (!world) return <section className="rounded border border-graphite-700 bg-graphite-800 p-4"><h3 className="font-semibold text-forest-300">2 · Habitat Editor</h3><p className="text-sm text-gray-400">Generate or load a world first.</p></section>
  const counts: Record<string, number> = {}
  for (const e of world.entities) counts[e.category] = (counts[e.category] ?? 0) + 1
  const filtered = world.entities.filter((e) => !query || e.category.includes(query) || e.subtype.includes(query)).slice(0, 12)
  return (
    <section className="rounded border border-graphite-700 bg-graphite-800 p-4">
      <h3 className="font-semibold text-forest-300">2 · Habitat Editor — {world.name}</h3>
      <p className="text-xs text-gray-400">Render meshes: {world.render_geometry.meshes.length} · Sim collision volumes: {world.sim_geometry.collision_volumes?.length ?? 'n/a'} · Zones: {world.zones.length}</p>
      <div className="mt-2 flex flex-wrap gap-2 text-xs">
        {Object.entries(counts).map(([k, v]) => <span key={k} className="rounded bg-graphite-700 px-2 py-1">{k}: {v}</span>)}
      </div>
      <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Filter objects (e.g. tree, rock, burrow)" className="mt-3 w-full rounded bg-graphite-700 px-2 py-1 text-sm" />
      <ul className="mt-2 max-h-40 space-y-1 overflow-auto text-xs">
        {filtered.map((e) => (
          <li key={e.object_id} className="rounded bg-graphite-700 px-2 py-1">
            <span className="text-forest-300">{e.subtype}</span> · {e.category} · [{e.position.map((v) => v.toFixed(1)).join(', ')}] · {e.ecological_roles.join(', ')}
          </li>
        ))}
      </ul>
      <div className="mt-3 flex gap-2">
        <button onClick={async () => setSample(await api.worldFields(world.id, 0, 0))} className="rounded bg-graphite-700 px-3 py-1 text-xs">Sample fields at (0, 0)</button>
        <button onClick={async () => setSample(await api.analyzeWorld(world.id))} className="rounded bg-graphite-700 px-3 py-1 text-xs">Re-run interpretation</button>
      </div>
      {sample && (
        <div className="mt-2 min-w-0 rounded bg-graphite-900 p-2 text-xs">
          <p className="break-words text-gray-300">{fmtVal(sample)}</p>
          <RawData data={sample} label="Raw field sample (JSON)" />
        </div>
      )}
    </section>
  )
}
