import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useStore } from '../store/useStore'

export default function AnalogueExplorer() {
  const { selectedPokemon } = useStore()
  const [data, setData] = useState<unknown>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    api.listOrganisms().then(setData).catch((e) => setError(String(e)))
  }, [])
  return (
    <div className="p-6">
      <h1 className="text-2xl font-bold text-forest-300">Analogue Explorer</h1>
      <p className="mt-2 text-gray-400">Ranked biological analogues with evidence, similarity scores and confidence classifications.</p>
      <p className="mt-4 text-sm text-gray-500">Selected organism: <span className="text-electric-400">{selectedPokemon}</span></p>
      {error ? <p className="mt-4 text-sm text-red-400">Backend unreachable. The studio falls back to live PokéAPI for canonical data.</p>
       : data ? <pre className="mt-4 overflow-auto rounded bg-graphite-800 p-4 text-xs">{JSON.stringify(data, null, 2).slice(0, 2000)}</pre>
       : <p className="mt-4 text-sm text-gray-500">Loading from backend…</p>}
    </div>
  )
}
