// Species list plumbing for the 151-species scale-up.
//
// Species offered by pickers come from the backend API (benchmarks,
// personality, genetics/evolution seed-data, canonical chains) so new
// backend coverage flows through with no frontend edit. The only
// local list is a fallback derived from SPECIES_DEX (already the
// artwork dex map, verified 1-151) for when the backend is
// unreachable — it is labelled as a fallback wherever it is used.
import { useEffect, useState } from 'react'
import { SPECIES_DEX } from '../visualization/pokemonArtwork'

export function dexOf(species: string): number | null {
  return SPECIES_DEX[species.toLowerCase()] ?? null
}

/** Chain members beyond the original 151 (e.g. pichu, bellossom,
 *  crobat) are canonical chain data from later generations. Anything
 *  not in the Gen 1 dex map, or with dex > 151, is later-generation. */
export function isLaterGeneration(species: string): boolean {
  const dex = dexOf(species)
  return dex === null || dex > 151
}

/** Fallback only: the original 151, derived from SPECIES_DEX. */
export const GEN1_SPECIES: string[] = Object.entries(SPECIES_DEX)
  .filter(([, dex]) => dex >= 1 && dex <= 151)
  .sort((a, b) => a[1] - b[1])
  .map(([name]) => name)

type AnyObj = Record<string, any>

/** Accept the species-list shapes the backend returns: string arrays,
 *  row objects ({species|name|pokemon}), {species:[...]},
 *  {organisms:[{pokemon}]}, {chains:[{species:[...]}]}, nested arrays. */
export function normalizeSpeciesList(raw: unknown): string[] {
  const out: string[] = []
  const push = (v: unknown) => {
    if (typeof v === 'string' && v.trim()) out.push(v.trim().toLowerCase())
    else if (Array.isArray(v)) v.forEach(push)
    else if (v && typeof v === 'object') {
      const o = v as AnyObj
      push(o.species ?? o.name ?? o.pokemon)
    }
  }
  if (Array.isArray(raw)) raw.forEach(push)
  else if (raw && typeof raw === 'object') {
    const o = raw as AnyObj
    if (Array.isArray(o.species)) o.species.forEach(push)
    else if (Array.isArray(o.organisms)) o.organisms.forEach(push)
    else if (Array.isArray(o.chains)) o.chains.forEach((c: AnyObj) => push(c?.species))
    else if (Array.isArray(o.rows)) o.rows.forEach(push)
    else push(o)
  }
  return [...new Set(out)].sort((a, b) => {
    const da = dexOf(a) ?? Number.MAX_SAFE_INTEGER
    const db = dexOf(b) ?? Number.MAX_SAFE_INTEGER
    return da - db || a.localeCompare(b)
  })
}

export interface SpeciesListState {
  species: string[]
  /** 'api' when the list came from the backend, 'fallback' otherwise. */
  source: 'api' | 'fallback'
  loading: boolean
}

/** Load a species list from an API fetcher; fall back to the Gen 1
 *  dex list (labelled) when the backend is unreachable or returns
 *  nothing usable. */
export function useSpeciesList(
  fetcher: () => Promise<unknown>,
  fallback: string[] = GEN1_SPECIES,
): SpeciesListState {
  const [state, setState] = useState<SpeciesListState>({
    species: fallback, source: 'fallback', loading: true,
  })
  useEffect(() => {
    let cancelled = false
    fetcher()
      .then((raw) => {
        if (cancelled) return
        const list = normalizeSpeciesList(raw)
        setState(list.length
          ? { species: list, source: 'api', loading: false }
          : { species: fallback, source: 'fallback', loading: false })
      })
      .catch(() => {
        if (!cancelled) setState({ species: fallback, source: 'fallback', loading: false })
      })
    return () => { cancelled = true }
    // Fetcher identity is intentionally not a dependency: callers pass
    // a stable endpoint wrapper; re-running on every render would loop.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  return state
}
