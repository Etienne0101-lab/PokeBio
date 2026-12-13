// Biological Knowledge — structured trait registry with provenance,
// searchable. Loading/error/empty states are explicit.
import { useEffect, useMemo, useState } from 'react'
import { api } from '../lib/api'
import { Card, LoadError, PageShell, RawData, titleCase, type AnyObj } from '../components/organismUi'

export default function BiologicalKnowledge() {
  const [rows, setRows] = useState<AnyObj[] | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [query, setQuery] = useState('')

  useEffect(() => {
    api.biologyOrganisms()
      .then((d: AnyObj) => setRows(Array.isArray(d?.organisms) ? d.organisms : []))
      .catch((e) => setError(`Could not load trait registry: ${String(e)}`))
      .finally(() => setLoading(false))
  }, [])

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q || !rows) return rows ?? []
    return rows.filter((o) => [o.scientific_name, o.trait_name, o.description, o.source]
      .some((v) => String(v ?? '').toLowerCase().includes(q)))
  }, [rows, query])

  return (
    <PageShell title="Biological Knowledge"
      blurb="Structured biological trait registry with evidence provenance. Every record retains its source and confidence.">
      <input type="search" value={query} onChange={(e) => setQuery(e.target.value)}
        placeholder="Search organism, trait, source…"
        aria-label="Search trait registry"
        className="mt-4 block w-full min-w-0 rounded bg-graphite-700 px-2 py-2 text-sm text-gray-100 sm:max-w-md" />
      <LoadError loading={loading} error={error} what="trait registry" />
      {rows && (
        <>
          <p className="mt-3 text-xs text-gray-500">{filtered.length} of {rows.length} trait records</p>
          {filtered.length === 0
            ? <p className="mt-4 text-sm text-gray-500">{query.trim()
                ? <>No trait records match “{query}”.</>
                : 'The backend returned no trait records.'}</p>
            : (
              <div className="mt-3 grid min-w-0 gap-3 md:grid-cols-2">
                {filtered.map((o, i) => (
                  <Card key={`${o.scientific_name}-${o.trait_name}-${i}`}>
                    <div className="break-words font-semibold italic text-gray-100">{o.scientific_name}</div>
                    <div className="break-words text-sm text-electric-400">{titleCase(o.trait_name)}</div>
                    {o.description && <p className="mt-2 break-words text-sm text-gray-400">{o.description}</p>}
                    {o.source && <p className="mt-2 break-words text-xs text-gray-500">Source: {o.source}</p>}
                    {o.confidence !== undefined && o.confidence !== null && (
                      <p className="mt-1 text-xs text-gray-500">Confidence: {String(o.confidence)}</p>
                    )}
                  </Card>
                ))}
              </div>
            )}
          <RawData data={rows} label="Raw trait registry (JSON)" />
        </>
      )}
    </PageShell>
  )
}
