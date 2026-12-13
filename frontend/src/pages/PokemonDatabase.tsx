// Pokémon Database — searchable browser over the benchmark species
// served by the backend (the original 151 at full coverage). Species
// come from /api/v1/organisms; the local Gen 1 dex list is only a
// labelled fallback when the backend is unreachable. Canonical data
// (PokéAPI) stays separate from PokeBio interpretation.
import { useEffect, useMemo, useState } from 'react'
import { api } from '../lib/api'
import { useStore } from '../store/useStore'
import { GEN1_SPECIES, dexOf, normalizeSpeciesList } from '../lib/species'
import { ChronotypeBadge } from '../components/daynight/badges'
import { parseChronotype, type Chronotype } from '../lib/daynight'
import LazyOrganism3DViewer from '../components/LazyOrganism3DViewer'

export default function PokemonDatabase() {
  const { selectedPokemon, setSelectedPokemon } = useStore()
  const [species, setSpecies] = useState<string[]>(GEN1_SPECIES)
  const [source, setSource] = useState<'api' | 'fallback'>('fallback')
  const [loading, setLoading] = useState(true)
  const [query, setQuery] = useState('')
  // Chronotype per species, only when backend rows actually carry it
  // (live /organisms rows have no chronotype field today, so badges
  // stay absent until the backend sends one). Derived from the SAME
  // payload as the species list — /organisms returns full profiles
  // (~1.1 MB), so fetching it twice for badges doubled phone data.
  const [chronotypes, setChronotypes] = useState<Record<string, Chronotype>>({})
  useEffect(() => {
    let cancelled = false
    api.listOrganisms()
      .then((d: { organisms?: Record<string, unknown>[] }) => {
        if (cancelled) return
        const list = normalizeSpeciesList(d)
        if (list.length) { setSpecies(list); setSource('api') }
        const map: Record<string, Chronotype> = {}
        for (const row of d.organisms ?? []) {
          const name = String(row.pokemon ?? row.species ?? row.name ?? '').toLowerCase()
          const chronotype = parseChronotype(row.chronotype)
          if (name && chronotype) map[name] = chronotype
        }
        setChronotypes(map)
      })
      .catch(() => { /* labelled local fallback stays; badges absent offline */ })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [])
  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase().replace(/^#/, '')
    if (!q) return species
    return species.filter((s) =>
      s.includes(q) || String(dexOf(s) ?? '').padStart(3, '0') === q.padStart(3, '0'))
  }, [species, query])

  return (
    <div className="min-w-0 p-4 sm:p-6">
      <h1 className="text-2xl font-bold text-forest-300">Pokémon Database</h1>
      <p className="mt-2 break-words text-gray-400">
        Benchmark species records from the backend, with source provenance.
        Canonical species data originates from PokéAPI and is kept separate
        from biological interpretation.
      </p>
      <p className="mt-4 break-words text-sm text-gray-500">
        Selected organism: <span className="capitalize text-electric-400">{selectedPokemon}</span>
        {dexOf(selectedPokemon) !== null
          ? ` (#${String(dexOf(selectedPokemon)).padStart(3, '0')})` : ''}
      </p>
      <p className="mt-1 text-xs text-gray-500">
        {loading
          ? 'Loading species from backend…'
          : source === 'api'
            ? `${species.length} benchmark species from the backend.`
            : 'Backend unreachable — showing the original 151 from the local dex map; records load when the backend is back.'}
      </p>
      <div className="mt-4 max-w-3xl">
        <LazyOrganism3DViewer species={selectedPokemon} showSpeciesPicker
          onSpeciesChange={setSelectedPokemon} compact />
      </div>
      <input
        type="search"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="Search by name or dex #…"
        aria-label="Search species"
        className="mt-3 block w-full min-w-0 rounded bg-graphite-700 px-2 py-1.5 text-sm text-gray-200 sm:max-w-sm"
      />
      <div className="mt-3 grid max-h-[32rem] gap-2 overflow-y-auto pr-1 sm:grid-cols-2 lg:grid-cols-3">
        {filtered.map((s) => (
          <button
            key={s}
            onClick={() => setSelectedPokemon(s)}
            className={`flex min-w-0 items-center gap-2 rounded border px-3 py-2 text-left text-sm capitalize ${
              s === selectedPokemon
                ? 'border-forest-500 bg-forest-600 font-semibold text-white'
                : 'border-graphite-700 bg-graphite-800 text-gray-300 hover:bg-graphite-700'
            }`}
          >
            <span className="w-12 shrink-0 text-xs text-gray-500">
              {dexOf(s) !== null ? `#${String(dexOf(s)).padStart(3, '0')}` : '—'}
            </span>
            <span className="min-w-0 flex-1 truncate">{s.replace(/-/g, ' ')}</span>
            {chronotypes[s] && <ChronotypeBadge chronotype={chronotypes[s]} />}
          </button>
        ))}
        {filtered.length === 0 && (
          <p className="text-sm text-gray-500">No species match “{query}”.</p>
        )}
      </div>
    </div>
  )
}
