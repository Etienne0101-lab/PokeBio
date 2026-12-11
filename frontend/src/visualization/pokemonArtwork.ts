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

/** National Pokédex number for every Gen 1 species (1-151,
 * verified against the live PokéAPI list endpoint), plus the
 * two species used as artwork stand-ins for habitat props
 * (bellossom, phantump). */
export const SPECIES_DEX: Record<string, number> = {
  bulbasaur: 1,
  ivysaur: 2,
  venusaur: 3,
  charmander: 4,
  charmeleon: 5,
  charizard: 6,
  squirtle: 7,
  wartortle: 8,
  blastoise: 9,
  caterpie: 10,
  metapod: 11,
  butterfree: 12,
  weedle: 13,
  kakuna: 14,
  beedrill: 15,
  pidgey: 16,
  pidgeotto: 17,
  pidgeot: 18,
  rattata: 19,
  raticate: 20,
  spearow: 21,
  fearow: 22,
  ekans: 23,
  arbok: 24,
  pikachu: 25,
  raichu: 26,
  sandshrew: 27,
  sandslash: 28,
  'nidoran-f': 29,
  nidorina: 30,
  nidoqueen: 31,
  'nidoran-m': 32,
  nidorino: 33,
  nidoking: 34,
  clefairy: 35,
  clefable: 36,
  vulpix: 37,
  ninetales: 38,
  jigglypuff: 39,
  wigglytuff: 40,
  zubat: 41,
  golbat: 42,
  oddish: 43,
  gloom: 44,
  vileplume: 45,
  paras: 46,
  parasect: 47,
  venonat: 48,
  venomoth: 49,
  diglett: 50,
  dugtrio: 51,
  meowth: 52,
  persian: 53,
  psyduck: 54,
  golduck: 55,
  mankey: 56,
  primeape: 57,
  growlithe: 58,
  arcanine: 59,
  poliwag: 60,
  poliwhirl: 61,
  poliwrath: 62,
  abra: 63,
  kadabra: 64,
  alakazam: 65,
  machop: 66,
  machoke: 67,
  machamp: 68,
  bellsprout: 69,
  weepinbell: 70,
  victreebel: 71,
  tentacool: 72,
  tentacruel: 73,
  geodude: 74,
  graveler: 75,
  golem: 76,
  ponyta: 77,
  rapidash: 78,
  slowpoke: 79,
  slowbro: 80,
  magnemite: 81,
  magneton: 82,
  farfetchd: 83,
  doduo: 84,
  dodrio: 85,
  seel: 86,
  dewgong: 87,
  grimer: 88,
  muk: 89,
  shellder: 90,
  cloyster: 91,
  gastly: 92,
  haunter: 93,
  gengar: 94,
  onix: 95,
  drowzee: 96,
  hypno: 97,
  krabby: 98,
  kingler: 99,
  voltorb: 100,
  electrode: 101,
  exeggcute: 102,
  exeggutor: 103,
  cubone: 104,
  marowak: 105,
  hitmonlee: 106,
  hitmonchan: 107,
  lickitung: 108,
  koffing: 109,
  weezing: 110,
  rhyhorn: 111,
  rhydon: 112,
  chansey: 113,
  tangela: 114,
  kangaskhan: 115,
  horsea: 116,
  seadra: 117,
  goldeen: 118,
  seaking: 119,
  staryu: 120,
  starmie: 121,
  'mr-mime': 122,
  scyther: 123,
  jynx: 124,
  electabuzz: 125,
  magmar: 126,
  pinsir: 127,
  tauros: 128,
  magikarp: 129,
  gyarados: 130,
  lapras: 131,
  ditto: 132,
  eevee: 133,
  vaporeon: 134,
  jolteon: 135,
  flareon: 136,
  porygon: 137,
  omanyte: 138,
  omastar: 139,
  kabuto: 140,
  kabutops: 141,
  aerodactyl: 142,
  snorlax: 143,
  articuno: 144,
  zapdos: 145,
  moltres: 146,
  dratini: 147,
  dragonair: 148,
  dragonite: 149,
  mewtwo: 150,
  mew: 151,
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
