// Shared organism UI kit — rendered cards/bars/tables for organism
// profile data, replacing raw JSON dumps across studio pages. Raw
// payloads stay available behind a collapsed <details> toggle.
import { useEffect, useState, type ReactNode } from 'react'
import { api } from '../lib/api'
import { GEN1_SPECIES, dexOf } from '../lib/species'
import { useStore } from '../store/useStore'

export type AnyObj = Record<string, any>

export const titleCase = (s: unknown) =>
  String(s ?? '').replace(/[_-]+/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())

export function fmtVal(v: unknown): string {
  if (v === null || v === undefined) return '—'
  if (typeof v === 'boolean') return v ? 'yes' : 'no'
  if (typeof v === 'number') return Number.isInteger(v) ? String(v) : v.toFixed(3).replace(/0+$/, '').replace(/\.$/, '')
  if (Array.isArray(v)) return v.length ? v.map(fmtVal).join(', ') : 'none'
  if (typeof v === 'object') {
    const entries = Object.entries(v as AnyObj)
    return entries.length ? entries.map(([k, val]) => `${titleCase(k)}: ${fmtVal(val)}`).join(' · ') : '—'
  }
  return String(v)
}

export function PageShell({ title, blurb, children }: { title: string; blurb: string; children: ReactNode }) {
  return (
    <div className="min-w-0 p-4 sm:p-6">
      <h1 className="text-2xl font-bold text-forest-300">{title}</h1>
      <p className="mt-2 max-w-3xl break-words text-gray-400">{blurb}</p>
      {children}
    </div>
  )
}

/** Compact species selector wired to the global store selection. */
export function SpeciesSelect({ label = 'Organism' }: { label?: string }) {
  const { selectedPokemon, setSelectedPokemon } = useStore()
  const options = GEN1_SPECIES.includes(selectedPokemon)
    ? GEN1_SPECIES : [selectedPokemon, ...GEN1_SPECIES]
  return (
    <label className="mt-4 block max-w-sm text-xs text-gray-400">
      {label}
      <select
        value={selectedPokemon}
        onChange={(e) => setSelectedPokemon(e.target.value)}
        className="mt-1 block w-full min-w-0 rounded bg-graphite-700 px-2 py-2 text-sm capitalize text-gray-100"
        aria-label={`Select ${label.toLowerCase()}`}
      >
        {options.map((s) => (
          <option key={s} value={s}>
            {dexOf(s) !== null ? `#${String(dexOf(s)).padStart(3, '0')} ` : ''}{titleCase(s)}
          </option>
        ))}
      </select>
    </label>
  )
}

export interface OrganismState {
  profile: AnyObj | null
  loading: boolean
  error: string | null
  reload: () => void
}

/** Load the selected organism's profile; refetches on selection
 *  change so displayed data always matches the selector. */
export function useOrganism(species: string): OrganismState {
  const [profile, setProfile] = useState<AnyObj | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [nonce, setNonce] = useState(0)
  useEffect(() => {
    let cancelled = false
    setLoading(true); setError(null)
    api.getOrganism(species)
      .then((d: AnyObj) => { if (!cancelled) { setProfile(d); setLoading(false) } })
      .catch((e) => {
        if (!cancelled) {
          setProfile(null); setLoading(false)
          setError(`Could not load ${titleCase(species)} from the backend (${String(e)}). ` +
            'It may not have a generated profile yet — Organism Architect can generate one.')
        }
      })
    return () => { cancelled = true }
  }, [species, nonce])
  return { profile, loading, error, reload: () => setNonce((n) => n + 1) }
}

export function LoadError({ loading, error, what = 'data' }: { loading: boolean; error: string | null; what?: string }) {
  if (loading) return <p className="mt-4 text-sm text-gray-500">Loading {what} from backend…</p>
  if (error) return <p className="mt-4 break-words rounded border border-red-900 bg-red-950/40 p-3 text-sm text-red-300">{error}</p>
  return null
}

export function Card({ title, children, className = '' }: { title?: string; children: ReactNode; className?: string }) {
  return (
    <section className={`min-w-0 rounded border border-graphite-700 bg-graphite-800 p-4 ${className}`}>
      {title && <h2 className="text-base font-semibold text-gray-100">{title}</h2>}
      {children}
    </section>
  )
}

export function StatBar({ label, value, max = 1, suffix = '' }: { label: string; value: unknown; max?: number; suffix?: string }) {
  const n = typeof value === 'number' ? value : null
  const pct = n === null ? 0 : Math.max(0, Math.min(100, (n / max) * 100))
  return (
    <div className="min-w-0">
      <div className="flex items-baseline justify-between gap-2 text-xs">
        <span className="truncate text-gray-400">{label}</span>
        <span className="shrink-0 font-medium text-gray-200">{n === null ? '—' : `${fmtVal(n)}${suffix}`}</span>
      </div>
      <div className="mt-1 h-2 overflow-hidden rounded bg-graphite-900" role="img" aria-label={`${label}: ${n ?? 'unknown'}`}>
        <div className="h-full rounded bg-forest-500" style={{ width: `${pct}%` }} />
      </div>
    </div>
  )
}

export function KeyVals({ data, keys }: { data: AnyObj | null | undefined; keys?: string[] }) {
  if (!data) return <p className="mt-2 text-sm text-gray-500">No data reported.</p>
  const entries = (keys ?? Object.keys(data)).filter((k) => data[k] !== undefined)
  if (!entries.length) return <p className="mt-2 text-sm text-gray-500">No data reported.</p>
  return (
    <dl className="mt-2 grid gap-x-4 gap-y-1.5 text-sm sm:grid-cols-2">
      {entries.map((k) => (
        <div key={k} className="flex min-w-0 items-baseline justify-between gap-3">
          <dt className="shrink-0 text-gray-500">{titleCase(k)}</dt>
          <dd className="min-w-0 break-words text-right text-gray-200">{fmtVal(data[k])}</dd>
        </div>
      ))}
    </dl>
  )
}

/** Collapsed raw payload for research use — never the primary UI. */
export function RawData({ data, label = 'Raw data (JSON)' }: { data: unknown; label?: string }) {
  if (data === null || data === undefined) return null
  return (
    <details className="mt-4 min-w-0 rounded border border-graphite-700 bg-graphite-900/60 p-3">
      <summary className="cursor-pointer text-xs font-medium text-gray-400">{label}</summary>
      <pre className="mt-2 max-h-80 overflow-auto whitespace-pre-wrap break-words text-xs text-gray-400">
        {JSON.stringify(data, null, 2)}
      </pre>
    </details>
  )
}

export function OrganismHeader({ profile }: { profile: AnyObj }) {
  const c: AnyObj = profile.canonical_data ?? {}
  const artwork = c.official_artwork_url || c.sprite_url
  return (
    <div className="mt-4 flex min-w-0 flex-wrap items-start gap-4">
      {artwork && (
        <img src={artwork} alt={`${titleCase(profile.pokemon)} official artwork`}
          className="h-28 w-28 shrink-0 rounded border border-graphite-700 bg-graphite-800 object-contain p-2" loading="lazy" />
      )}
      <div className="min-w-0 flex-1">
        <h2 className="text-xl font-bold capitalize text-gray-100">
          {titleCase(profile.pokemon)}
          {dexOf(String(profile.pokemon)) !== null && (
            <span className="ml-2 text-sm font-normal text-gray-500">
              #{String(dexOf(String(profile.pokemon))).padStart(3, '0')}
            </span>
          )}
        </h2>
        <div className="mt-1 flex flex-wrap gap-1.5">
          {(c.types ?? []).map((t: string) => (
            <span key={t} className="rounded-full bg-graphite-700 px-2.5 py-0.5 text-xs capitalize text-electric-400">{t}</span>
          ))}
          {c.habitat && <span className="rounded-full bg-graphite-700 px-2.5 py-0.5 text-xs capitalize text-forest-300">{titleCase(c.habitat)}</span>}
        </div>
        {c.flavor_text && <p className="mt-2 max-w-2xl break-words text-sm italic text-gray-400">“{c.flavor_text}”</p>}
        <p className="mt-2 text-xs text-gray-500">
          {fmtVal(c.height_m)} m · {fmtVal(c.weight_kg)} kg
          {c.abilities?.length ? ` · Abilities: ${c.abilities.map(titleCase).join(', ')}` : ''}
          {profile.version ? ` · Profile v${profile.version}` : ''}
        </p>
      </div>
    </div>
  )
}

export function BaseStats({ profile }: { profile: AnyObj }) {
  const stats: AnyObj = profile.canonical_data?.base_stats ?? {}
  if (!Object.keys(stats).length) return null
  // Canonical base stats run to 255 (e.g. Blissey HP); a 160 max
  // clamped real values to a full bar.
  return (
    <div className="mt-3 grid gap-2 sm:grid-cols-2">
      {Object.entries(stats).map(([k, v]) => (
        <StatBar key={k} label={titleCase(k)} value={v} max={255} />
      ))}
    </div>
  )
}

export function AnalogueCards({ analogues }: { analogues: AnyObj[] }) {
  if (!analogues?.length) {
    return <p className="mt-2 text-sm text-gray-500">No biological analogues recorded for this species yet.</p>
  }
  return (
    <div className="mt-3 grid gap-3 md:grid-cols-2">
      {analogues.map((a, i) => (
        <article key={`${a.analogue_organism}-${i}`} className="min-w-0 rounded border border-graphite-700 bg-graphite-900/50 p-3">
          <div className="flex min-w-0 flex-wrap items-baseline justify-between gap-2">
            <h3 className="min-w-0 break-words font-semibold text-gray-100">{a.analogue_organism}</h3>
            {typeof a.score === 'number' && (
              <span className="shrink-0 rounded-full bg-forest-600 px-2 py-0.5 text-xs font-semibold text-white">
                score {a.score.toFixed(2)}
              </span>
            )}
          </div>
          <p className="mt-1 break-words text-sm text-electric-400">
            {titleCase(a.pokemon_characteristic)} → {titleCase(a.analogue_trait)}
            {a.classification ? <span className="text-gray-500"> · {a.classification}</span> : null}
          </p>
          <div className="mt-2 grid gap-1.5">
            {(['functional_similarity', 'physiological_similarity', 'morphological_similarity',
               'behavioral_similarity', 'ecological_similarity', 'evidence_quality'] as const)
              .filter((k) => typeof a[k] === 'number')
              .map((k) => <StatBar key={k} label={titleCase(k.replace('_similarity', ''))} value={a[k]} />)}
          </div>
          {a.evidence && <p className="mt-2 break-words text-xs text-gray-400">{a.evidence}</p>}
          {a.source && <p className="mt-1 break-words text-xs text-gray-500">Source: {a.source}</p>}
          {a.rationale && <p className="mt-1 break-words text-xs text-gray-500">{a.rationale}</p>}
        </article>
      ))}
    </div>
  )
}

export function ValidationScores({ validation }: { validation: AnyObj | null | undefined }) {
  if (!validation) return <p className="mt-2 text-sm text-gray-500">No validation report yet.</p>
  const scores: AnyObj = validation.scores ?? {}
  return (
    <div className="mt-2">
      <p className="text-sm text-gray-300">
        Overall <span className="font-bold text-forest-300">{fmtVal(validation.overall)}</span>
        {' · '}{validation.passed ? 'Passed' : 'Did not pass'}
      </p>
      <div className="mt-3 grid gap-2 sm:grid-cols-2">
        {Object.entries(scores).map(([k, v]) => <StatBar key={k} label={titleCase(k)} value={v} />)}
      </div>
      {Array.isArray(validation.warnings) && validation.warnings.length > 0 && (
        <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-amber-300">
          {validation.warnings.map((w: unknown, i: number) => <li key={i} className="break-words">{fmtVal(w)}</li>)}
        </ul>
      )}
    </div>
  )
}

function TreeNode({ node, depth }: { node: AnyObj; depth: number }) {
  const children: AnyObj[] = Array.isArray(node.children) ? node.children : []
  return (
    <li className="min-w-0">
      <div className="flex min-w-0 flex-wrap items-baseline gap-x-2 py-0.5" style={{ paddingLeft: depth * 14 }}>
        <span className={`min-w-0 break-words ${children.length ? 'font-semibold text-gray-100' : 'text-gray-300'}`}>{titleCase(node.name)}</span>
        {node.type && <span className="rounded bg-graphite-700 px-1.5 py-0.5 text-[10px] uppercase tracking-wide text-gray-400">{node.type}</span>}
        {typeof node.energy_cost === 'number' && <span className="text-xs text-gray-500">energy {fmtVal(node.energy_cost)}</span>}
        {node.description && <span className="min-w-0 break-words text-xs text-gray-500">— {node.description}</span>}
      </div>
      {children.length > 0 && (
        <ul>{children.map((c, i) => <TreeNode key={`${c.name}-${i}`} node={c} depth={depth + 1} />)}</ul>
      )}
    </li>
  )
}

export function BehaviorTree({ tree }: { tree: AnyObj | null | undefined }) {
  if (!tree) return <p className="mt-2 text-sm text-gray-500">No behavior tree in this profile.</p>
  return <ul className="mt-2 min-w-0"><TreeNode node={tree} depth={0} /></ul>
}
