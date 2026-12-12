// Searchable species picker for 151+ species: type-to-filter input
// plus a scrollable list showing dex numbers. Later-generation chain
// members (dex > 151 / not in the Gen 1 map) are flagged, not hidden.
import { useMemo, useState } from 'react'
import { dexOf, isLaterGeneration } from '../lib/species'

interface Props {
  species: string[]
  value: string
  onChange: (species: string) => void
  label?: string
  /** Show the "later generation" flag (canonical chain picker). */
  flagLaterGeneration?: boolean
}

export default function SpeciesPicker({
  species, value, onChange, label = 'Species', flagLaterGeneration = false,
}: Props) {
  const [query, setQuery] = useState('')
  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return species
    return species.filter((s) =>
      s.includes(q) || String(dexOf(s) ?? '').padStart(3, '0') === q.padStart(3, '0'))
  }, [species, query])

  return (
    <div className="min-w-0">
      <label className="block text-xs text-gray-400">
        {label} ({species.length} available)
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Filter by name or dex #…"
          aria-label={`Filter ${label}`}
          className="mt-1 block w-full min-w-0 rounded bg-graphite-700 px-2 py-1.5 text-sm text-gray-200"
        />
      </label>
      <div
        role="listbox"
        aria-label={label}
        className="mt-1 max-h-44 overflow-y-auto rounded border border-graphite-700 bg-graphite-900"
      >
        {filtered.length === 0 && (
          <p className="px-2 py-2 text-xs text-gray-500">No species match “{query}”.</p>
        )}
        {filtered.map((s) => {
          const dex = dexOf(s)
          const later = flagLaterGeneration && isLaterGeneration(s)
          const selected = s === value
          return (
            <button
              key={s}
              type="button"
              role="option"
              aria-selected={selected}
              onClick={() => onChange(s)}
              className={`flex w-full min-w-0 items-center gap-2 px-2 py-1.5 text-left text-sm capitalize ${
                selected
                  ? 'bg-forest-600 font-semibold text-white'
                  : 'text-gray-300 hover:bg-graphite-700'
              }`}
            >
              <span className="w-12 shrink-0 text-xs text-gray-500">
                {dex !== null ? `#${String(dex).padStart(3, '0')}` : '—'}
              </span>
              <span className="min-w-0 flex-1 truncate">{s.replace(/-/g, ' ')}</span>
              {later && (
                <span className="shrink-0 rounded bg-amber-900 px-1.5 py-0.5 text-[10px] font-semibold text-amber-100">
                  later gen
                </span>
              )}
            </button>
          )
        })}
      </div>
      <p className="mt-1 break-words text-xs text-gray-500">
        Selected: <span className="capitalize text-gray-300">{value.replace(/-/g, ' ')}</span>
        {dexOf(value) !== null ? ` (#${String(dexOf(value)).padStart(3, '0')})` : ''}
        {flagLaterGeneration && isLaterGeneration(value)
          ? ' — later-generation chain member (canonical chain data, not one of the original 151)'
          : ''}
      </p>
    </div>
  )
}
