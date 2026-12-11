// pokemonArtwork — official Pokémon artwork, referenced by URL only.
//
// Source: the PokeAPI sprites repo (github.com/PokeAPI/sprites), which hosts
// the official artwork Nintendo / The Pokémon Company released for each
// species. Nothing is downloaded, bundled or redistributed by POKÉBIO — the
// renderer loads the PNGs at runtime from raw.githubusercontent.com, exactly
// as the backend already references sprite URLs only (see
// backend/app/services/pokeapi_client.py). If the artwork host is
// unreachable (offline), every caller falls back to the old procedural
// shape, so the simulation never breaks.
//
// Fallback chain per species: official-artwork -> HOME render ->
// front_default sprite. All three are the same species, same host.
import { useEffect, useState } from 'react'
import * as THREE from 'three'

const SPRITES_BASE = 'https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon'

export function officialArtworkUrl(dex: number): string {
  return `${SPRITES_BASE}/other/official-artwork/${dex}.png`
}

export function artworkUrlsFor(dex: number): string[] {
  return [
    `${SPRITES_BASE}/other/official-artwork/${dex}.png`,
    `${SPRITES_BASE}/other/home/${dex}.png`,
    `${SPRITES_BASE}/${dex}.png`,
  ]
}

/** National Pokédex number for every species the simulation can spawn,
 *  plus the species used as artwork stand-ins for habitat props. */
export const SPECIES_DEX: Record<string, number> = {
  bulbasaur: 1,
  charmander: 4,
  squirtle: 7,
  caterpie: 10,
  pidgeotto: 17,
  pikachu: 25,
  oddish: 43,
  diglett: 50,
  abra: 63,
  machop: 66,
  geodude: 74,
  exeggutor: 103,
  magikarp: 129,
  gyarados: 130,
  bellossom: 182,
  phantump: 708,
}

/** Display height (world metres) of one organism billboard. */
export const SPECIES_DISPLAY_HEIGHT: Record<string, number> = {
  bulbasaur: 2.6,
  charmander: 2.4,
  squirtle: 2.4,
  caterpie: 2.0,
  pidgeotto: 3.2,
  pikachu: 2.4,
  oddish: 2.2,
  abra: 2.4,
  machop: 2.6,
  magikarp: 2.4,
  gyarados: 5.0,
}

export function speciesDisplayHeight(species: string): number {
  return SPECIES_DISPLAY_HEIGHT[species] ?? 2.4
}

/**
 * Habitat props are not organisms, so no Pokémon *is* a tree, a rock or a
 * log. Each prop is drawn with the official artwork of the canonical
 * Pokémon that looks like it — Exeggutor is a palm tree, Geodude is a
 * boulder, Phantump is a tree stump, Bellossom is a flower, Diglett
 * pokes out of a burrow. The entity keeps its own category, position and
 * ecological roles; only the picture changes. (Bellossom, not Oddish, for
 * flowers, so a flower prop is never mistaken for an Oddish organism.)
 */
export interface HabitatArtwork {
  species: string
  dex: number
  /** Billboard height in world metres. */
  height: number
  /** How far below the entity's ground position the bottom edge sits. */
  sink: number
}

export const HABITAT_ARTWORK: Record<string, HabitatArtwork> = {
  tree: { species: 'exeggutor', dex: 103, height: 7.0, sink: 0.3 },
  rock: { species: 'geodude', dex: 74, height: 2.6, sink: 0.4 },
  log: { species: 'phantump', dex: 708, height: 2.2, sink: 0.2 },
  flower: { species: 'bellossom', dex: 182, height: 1.6, sink: 0.1 },
  burrow: { species: 'diglett', dex: 50, height: 1.8, sink: 0.5 },
}

// -- texture loading (no Suspense: a missing host must not crash the scene) --

type CacheEntry = THREE.Texture | 'failed' | 'loading'
const textureCache = new Map<string, CacheEntry>()

function loadTextureChain(urls: string[]): Promise<THREE.Texture | null> {
  return new Promise((resolve) => {
    const loader = new THREE.TextureLoader()
    loader.setCrossOrigin('anonymous')
    const tryNext = (i: number) => {
      if (i >= urls.length) return resolve(null)
      loader.load(
        urls[i],
        (tex) => {
          tex.colorSpace = THREE.SRGBColorSpace
          resolve(tex)
        },
        undefined,
        () => tryNext(i + 1),
      )
    }
    tryNext(0)
  })
}

/**
 * Load a species' official artwork as a THREE texture. Returns null while
 * loading and permanently (until reload) if every URL in the chain fails —
 * callers render their procedural fallback in that case.
 */
export function useArtworkTexture(species: string): THREE.Texture | null {
  const dex = SPECIES_DEX[species]
  const [texture, setTexture] = useState<THREE.Texture | null>(() => {
    if (dex === undefined) return null
    const cached = textureCache.get(species)
    return cached && cached !== 'failed' && cached !== 'loading' ? cached : null
  })

  useEffect(() => {
    if (dex === undefined) return
    const cached = textureCache.get(species)
    if (cached === 'failed') return
    if (cached && cached !== 'loading') {
      setTexture(cached)
      return
    }
    if (cached === 'loading') return
    textureCache.set(species, 'loading')
    let alive = true
    loadTextureChain(artworkUrlsFor(dex)).then((tex) => {
      textureCache.set(species, tex ?? 'failed')
      if (alive) setTexture(tex)
    })
    return () => {
      alive = false
    }
  }, [species, dex])

  return texture
}

/** Same loader for a habitat prop, keyed by its artwork species. */
export function useHabitatTexture(category: string): THREE.Texture | null {
  const art = HABITAT_ARTWORK[category]
  return useArtworkTexture(art ? art.species : '')
}
