import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useStore } from '../store/useStore'

const BENCHMARKS = ['pikachu', 'bulbasaur', 'charmander', 'squirtle', 'pidgeotto', 'caterpie', 'gyarados', 'machop', 'oddish', 'abra']

export default function Dashboard() {
  const { setOrganisms, setBackendOnline, setSelectedPokemon } = useStore()
  const [count, setCount] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    api.listOrganisms()
      .then((d: { organisms: unknown[]; count: number }) => { setCount(d.count); setOrganisms(d.organisms as never); setBackendOnline(true) })
      .catch((e) => { setError(String(e)); setBackendOnline(false) })
  }, [setOrganisms, setBackendOnline])
  return (
    <div className="p-6">
      <h1 className="text-2xl font-bold text-forest-300">Dashboard</h1>
      <p className="mt-2 text-gray-400">Biomimetic Organism Intelligence &amp; Behavior Generation Studio — v1.0</p>
      <div className="mt-6 grid gap-4 md:grid-cols-3">
        <div className="rounded border border-graphite-700 bg-graphite-800 p-4">
          <div className="text-sm text-gray-500">Organism profiles</div>
          <div className="text-3xl font-bold">{count ?? '—'}</div>
          <div className="text-xs text-gray-500">10 seeded benchmarks</div>
        </div>
        <div className="rounded border border-graphite-700 bg-graphite-800 p-4">
          <div className="text-sm text-gray-500">Backend</div>
          <div className="text-3xl font-bold">{error ? 'Offline' : 'Online'}</div>
          <div className="text-xs text-gray-500">FastAPI · /api/v1 · OpenAPI at /docs</div>
        </div>
        <div className="rounded border border-graphite-700 bg-graphite-800 p-4">
          <div className="text-sm text-gray-500">Canonical source</div>
          <div className="text-xl font-bold">PokéAPI</div>
          <div className="text-xs text-gray-500">Canonical data kept separate from interpretation</div>
        </div>
      </div>
      <h2 className="mt-8 text-lg font-semibold">Benchmark organisms</h2>
      <div className="mt-3 flex flex-wrap gap-2">
        {BENCHMARKS.map((b) => (
          <button key={b} onClick={() => setSelectedPokemon(b)}
            className="rounded-full border border-forest-500 px-4 py-1 text-sm capitalize hover:bg-forest-500 hover:text-white">{b}</button>
        ))}
      </div>
      {error && <p className="mt-4 text-sm text-red-400">Backend unreachable: {error}. Canonical data can still be read directly from PokéAPI.</p>}
    </div>
  )
}
