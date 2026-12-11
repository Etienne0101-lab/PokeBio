import { useEffect, useState } from 'react'
import { api } from '../lib/api'

export default function BiologicalKnowledge() {
  const [data, setData] = useState<{ organisms?: { scientific_name: string; trait_name: string; description: string; source: string }[] } | null>(null)
  useEffect(() => { fetch('/api/v1/biology/organisms').then((r) => r.json()).then(setData).catch(() => setData(null)) }, [])
  return (
    <div className="p-6">
      <h1 className="text-2xl font-bold text-forest-300">Biological Knowledge</h1>
      <p className="mt-2 text-gray-400">Structured biological trait registry with evidence provenance. Every record retains its source and confidence.</p>
      <div className="mt-6 grid gap-4 md:grid-cols-2">
        {(data?.organisms || []).map((o) => (
          <div key={o.scientific_name + o.trait_name} className="rounded border border-graphite-700 bg-graphite-800 p-4">
            <div className="font-semibold italic">{o.scientific_name}</div>
            <div className="text-sm text-electric-400">{o.trait_name}</div>
            <p className="mt-2 text-sm text-gray-400">{o.description}</p>
            <p className="mt-2 text-xs text-gray-500">Source: {o.source}</p>
          </div>
        ))}
      </div>
      {!data && <p className="mt-4 text-sm text-gray-500">Loading trait registry… (backend required)</p>}
    </div>
  )
}
