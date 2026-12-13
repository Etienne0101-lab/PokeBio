import { useEffect, useMemo, useState } from 'react'
import { api } from '../lib/api'
import { useStore } from '../store/useStore'
import { GEN1_SPECIES, dexOf, normalizeSpeciesList } from '../lib/species'
import { Link } from 'react-router-dom'
import { DayNightClock } from '../components/daynight/DayNightClock'

export default function Dashboard() {
  const { setOrganisms, setBackendOnline, setSelectedPokemon, selectedPokemon } = useStore()
  const [count, setCount] = useState<number | null>(null)
  const [benchmarks, setBenchmarks] = useState<string[]>([])
  const [query, setQuery] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  useEffect(() => {
    api.listOrganisms()
      .then((d: { organisms: unknown[]; count: number }) => {
        setCount(d.count)
        setBenchmarks(normalizeSpeciesList(d))
        setOrganisms(d.organisms as never)
        setBackendOnline(true)
      })
      .catch((e) => { setError(String(e)); setBackendOnline(false) })
      .finally(() => setLoading(false))
  }, [setOrganisms, setBackendOnline])

  // Benchmark species come from the backend (151 at full coverage);
  // the local Gen 1 dex list is only a labelled offline fallback.
  const speciesList = benchmarks.length ? benchmarks : GEN1_SPECIES
  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    return q ? speciesList.filter((s) => s.includes(q)) : speciesList
  }, [speciesList, query])

  return (
    <div className="min-w-0 p-4 sm:p-6">
      <h1 className="text-2xl font-bold text-forest-300">Dashboard</h1>
      <p className="mt-2 text-gray-400">Biomimetic Organism Intelligence &amp; Behavior Generation Studio — v1.0</p>
      <div className="mt-6">
        <DayNightClock compact />
      </div>
      <div className="mt-6 grid min-w-0 gap-4 md:grid-cols-3">
        <div className="rounded border border-graphite-700 bg-graphite-800 p-4">
          <div className="text-sm text-gray-500">Organism profiles</div>
          <div className="text-3xl font-bold">{count ?? '—'}</div>
          <div className="text-xs text-gray-500">
            {benchmarks.length
              ? `${benchmarks.length} benchmark species (original 151 at full coverage)`
              : 'benchmark species from the backend'}
          </div>
        </div>
        <div className="rounded border border-graphite-700 bg-graphite-800 p-4">
          <div className="text-sm text-gray-500">Backend</div>
          <div className="text-3xl font-bold">{loading ? 'Checking…' : error ? 'Offline' : 'Online'}</div>
          <div className="text-xs text-gray-500">FastAPI · /api/v1 · OpenAPI at /docs</div>
        </div>
        <div className="rounded border border-graphite-700 bg-graphite-800 p-4">
          <div className="text-sm text-gray-500">Canonical source</div>
          <div className="text-xl font-bold">PokéAPI</div>
          <div className="text-xs text-gray-500">Canonical data kept separate from interpretation</div>
        </div>
      </div>
      <h2 className="mt-8 text-lg font-semibold">
        Benchmark organisms ({speciesList.length})
      </h2>
      {loading && <p className="mt-1 text-xs text-gray-500">Loading benchmark species from the backend…</p>}
      {!loading && !benchmarks.length && (
        <p className="mt-1 text-xs text-gray-500">
          Backend unreachable — showing the original 151 from the local dex map.
        </p>
      )}
      <p className="mt-2 break-words text-sm text-gray-400">
        Selected: <span className="capitalize text-electric-400">{selectedPokemon.replace(/-/g, ' ')}</span>
        {' · '}<Link to="/architect" className="text-forest-300 underline">Open in Organism Architect</Link>
      </p>
      <input
        type="search"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="Filter species by name…"
        aria-label="Filter benchmark species"
        className="mt-3 block w-full min-w-0 rounded bg-graphite-700 px-2 py-1.5 text-sm text-gray-200 sm:max-w-sm"
      />
      <div className="mt-3 flex max-h-64 flex-wrap gap-2 overflow-y-auto pr-1">
        {filtered.map((b) => (
          <button key={b} onClick={() => setSelectedPokemon(b)}
            className={`rounded-full border px-3 py-1 text-sm capitalize ${
              b === selectedPokemon
                ? 'border-forest-500 bg-forest-500 text-white'
                : 'border-forest-500 hover:bg-forest-500 hover:text-white'
            }`}>
            {dexOf(b) !== null ? `#${String(dexOf(b)).padStart(3, '0')} ` : ''}{b.replace(/-/g, ' ')}
          </button>
        ))}
        {filtered.length === 0 && (
          <p className="text-sm text-gray-500">No species match “{query}”.</p>
        )}
      </div>
      {error && <p className="mt-4 break-words text-sm text-red-400">Backend unreachable: {error}. Canonical data can still be read directly from PokéAPI.</p>}
    </div>
  )
}
