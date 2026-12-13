// POKÉBIO API client. Talks to the FastAPI backend (Vite proxy /api -> :8000
// in dev). Falls back to live PokéAPI for canonical data when the backend
// is unreachable, so the studio stays usable offline from the backend.
const API_BASE = import.meta.env.VITE_API_BASE || '/api/v1'
const POKEAPI = 'https://pokeapi.co/api/v2'

async function fetchJson(url: string) {
  const r = await fetch(url)
  if (!r.ok) throw new Error(`${r.status} ${url}`)
  return r.json()
}

export const api = {
  // Derive from API_BASE so health works when the API is hosted on
  // another origin (VITE_API_BASE set); '/api/v1' -> '/health'.
  health: () => fetchJson(`${API_BASE.replace(/\/api\/v1$/, '')}/health`),
  listOrganisms: () => fetchJson(`${API_BASE}/organisms`),
  getOrganism: (name: string) => fetchJson(`${API_BASE}/organisms/${name}`),
  generateOrganism: (pokemon: string) =>
    fetch(`${API_BASE}/organisms/generate`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pokemon }),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  getAnalogues: (name: string) => fetchJson(`${API_BASE}/analogues/${name}`),
  discoverAnalogues: (pokemon: string, characteristics: string[] = []) =>
    fetch(`${API_BASE}/analogues/discover`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pokemon, characteristics }),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  validateOrganism: (name: string) =>
    fetch(`${API_BASE}/organisms/${name}/validate`, { method: 'POST' })
      .then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  listHabitats: () => fetchJson(`${API_BASE}/habitats`),
  runSimulation: (population: Record<string, number>, steps = 100, seed = 42) =>
    fetch(`${API_BASE}/simulations`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ population, steps, seed }),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  exportOrganism: async (pokemon: string) => {
    const job = await fetch(`${API_BASE}/exports/organism`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pokemon }),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() })
    const res = await fetch(`${API_BASE}/exports/${job.job_id}`)
    if (!res.ok) throw new Error(`export download failed: ${res.status}`)
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url; a.download = `${pokemon}-pokebio-v1.zip`; a.click()
    URL.revokeObjectURL(url)
    return job
  },
  aiStatus: () => fetchJson(`${API_BASE}/ai/status`),
  // WorldForge — AI-generated 3D habitats (HunyuanWorld generates the world;
  // POKÉBIO makes it alive). Generation is async (job ID); the local
  // provider completes in-process, cloud providers run on a GPU elsewhere.
  listWorldforgeProviders: () => fetchJson(`${API_BASE}/worldforge/providers`),
  listWorlds: () => fetchJson(`${API_BASE}/worldforge/worlds`),
  getWorld: (id: string) => fetchJson(`${API_BASE}/worldforge/worlds/${id}`),
  generateWorld: (prompt: string, settings: Record<string, unknown> = {}) =>
    fetch(`${API_BASE}/worldforge/generate`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ prompt, settings, provider: settings.provider }),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  analyzeWorld: (id: string) =>
    fetch(`${API_BASE}/worldforge/worlds/${id}/analyze`, { method: 'POST' }).then(async (r) => { if (!r.ok) throw new Error(`${r.status} ${await r.text()}`); return r.json() }),
  populateWorld: (id: string, population: Record<string, number>) =>
    fetch(`${API_BASE}/worldforge/worlds/${id}/populate`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ population }),
    }).then(async (r) => { if (!r.ok) throw new Error(`${r.status} ${await r.text()}`); return r.json() }),
  simulateWorld: (id: string, population: Record<string, number>, steps = 100, seed = 42, drought = 0) =>
    fetch(`${API_BASE}/worldforge/worlds/${id}/simulate`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ population, steps, seed, drought }),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  // Read-only snapshot of the persistent automation world (404 when
  // no automation state exists on this deployment — caller falls
  // back to a fresh Live Simulation run).
  getPersistentWorld: (terrainSizeM = 240) =>
    fetchJson(`${API_BASE}/persistent-world?terrain_size_m=${terrainSizeM}`),
  // Live environment compartments (biomes, occupancy, microclimate,
  // summary comfort/migrations). Read-only; 404 on older backends is
  // surfaced honestly by callers (overlay hides, habitat unaffected).
  environments: () => fetchJson(`${API_BASE}/environments`),
  // Environment compartments — one generated HD scene per biome.
  // Generation is on-demand only: requestEnvironmentAsset is called
  // exclusively from an explicit user tap (GPU credit, ~17 min);
  // the frontend never auto-requests. 404/405 on older backends is
  // surfaced honestly by callers.
  environmentAssets: () => fetchJson(`${API_BASE}/environment-assets`),
  environmentAsset: (biome: string) =>
    fetchJson(`${API_BASE}/environment-assets/${encodeURIComponent(biome)}`),
  requestEnvironmentAsset: (biome: string) =>
    fetch(`${API_BASE}/environment-assets/${encodeURIComponent(biome)}/request`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({}),
    }).then(async (r) => {
      if (!r.ok) throw new Error(`${r.status} ${await r.text()}`)
      return r.json()
    }),
  droughtExperiment: (id: string, population: Record<string, number>, steps = 120, seed = 42) =>
    fetch(`${API_BASE}/worldforge/worlds/${id}/experiments/drought`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ population, steps, seed }),
    }).then(async (r) => { if (!r.ok) throw new Error(`${r.status} ${await r.text()}`); return r.json() }),
  worldFields: (id: string, x = 0, z = 0) =>
    fetchJson(`${API_BASE}/worldforge/worlds/${id}/fields?x=${x}&z=${z}`),
  aiInterpret: (pokemon: string) =>
    fetch(`${API_BASE}/ai/interpret`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pokemon }),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  // Autopoiesis v1.1 — native autonomous behavioral manifestation.
  // Lifecycle phases emerge from physiology guards; mutations are
  // validated data evaluated in shadow sims; lineage is versioned.
  autopoiesisInfo: () => fetchJson(`${API_BASE}/autopoiesis`),
  autopoiesisStats: () => fetchJson(`${API_BASE}/autopoiesis/stats`),
  createAutopoieticOrganism: (species: string, seed = 42) =>
    fetch(`${API_BASE}/autopoiesis/organisms`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ species, seed }),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  getAutopoieticOrganism: (id: string) => fetchJson(`${API_BASE}/autopoiesis/organisms/${id}`),
  tickAutopoieticOrganism: (id: string, steps = 1, physiology?: Record<string, number>) =>
    fetch(`${API_BASE}/autopoiesis/organisms/${id}/tick`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ steps, ...(physiology ? { physiology } : {}) }),
    }).then(async (r) => { if (!r.ok) throw new Error(`${r.status} ${await r.text()}`); return r.json() }),
  proposeMutation: (id: string, source: 'rule_based' | 'ai' = 'rule_based') =>
    fetch(`${API_BASE}/autopoiesis/organisms/${id}/mutations/propose`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ source }),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  evaluateMutation: (id: string, mutationId: string, steps = 60, seed = 42) =>
    fetch(`${API_BASE}/autopoiesis/organisms/${id}/mutations/${mutationId}/evaluate`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ steps, seed }),
    }).then(async (r) => { if (!r.ok) throw new Error(`${r.status} ${await r.text()}`); return r.json() }),
  getLineage: (id: string) => fetchJson(`${API_BASE}/autopoiesis/organisms/${id}/lineage`),
  reproduceOrganism: (id: string) =>
    fetch(`${API_BASE}/autopoiesis/organisms/${id}/reproduce`, { method: 'POST' }).then(async (r) => { if (!r.ok) throw new Error(`${r.status} ${await r.text()}`); return r.json() }),
  setDormancy: (id: string, action: 'enter' | 'exit') =>
    fetch(`${API_BASE}/autopoiesis/organisms/${id}/dormancy`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action }),
    }).then(async (r) => { if (!r.ok) throw new Error(`${r.status} ${await r.text()}`); return r.json() }),
  recycleOrganism: (id: string) =>
    fetch(`${API_BASE}/autopoiesis/organisms/${id}/recycle`, { method: 'POST' }).then(async (r) => { if (!r.ok) throw new Error(`${r.status} ${await r.text()}`); return r.json() }),
  rollbackMutation: (id: string, mutationId: string) =>
    fetch(`${API_BASE}/autopoiesis/organisms/${id}/lineage/rollback`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mutation_id: mutationId }),
    }).then(async (r) => { if (!r.ok) throw new Error(`${r.status} ${await r.text()}`); return r.json() }),
  runAutopoieticForest: (steps = 120, seed = 42) =>
    fetch(`${API_BASE}/autopoiesis/simulations/living-forest`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ steps, seed }),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  // Evolutionary Intelligence M1 — reproduction and breeding.
  // Compatibility + inheritance are deterministic rules + seeded RNG;
  // breeding passes the same guards as autonomous breeding.
  evolutionInfo: () => fetchJson(`${API_BASE}/evolution`),
  evolutionSeedData: () => fetchJson(`${API_BASE}/evolution/seed-data`),
  evolutionBreedingRules: () => fetchJson(`${API_BASE}/evolution/breeding-rules`),
  evolutionCompatibility: (a: Record<string, unknown>, b: Record<string, unknown>) =>
    fetch(`${API_BASE}/evolution/compatibility`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ a, b }),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  evolutionBreed: (species: string, seed = 42, parentA: Record<string, unknown>, parentB?: Record<string, unknown>) =>
    fetch(`${API_BASE}/evolution/breed`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ species, seed, parent_a: parentA, ...(parentB ? { parent_b: parentB } : {}) }),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  evolutionOffspringDevelopment: (id: string) => fetchJson(`${API_BASE}/evolution/offspring/${id}/development`),
  evolutionAdvanceOffspring: (id: string, steps = 10) =>
    fetch(`${API_BASE}/evolution/offspring/${id}/advance`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ steps }),
    }).then(async (r) => { if (!r.ok) throw new Error(`${r.status} ${await r.text()}`); return r.json() }),
  evolutionParentalCare: (id: string) => fetchJson(`${API_BASE}/evolution/parental-care/${id}`),
  runEvolutionForest: (steps = 200, seed = 42) =>
    fetch(`${API_BASE}/evolution/simulations/living-forest`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ steps, seed }),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  // Evolutionary Intelligence M2 — genetics and heredity.
  // Synthetic diploid genome, Mendelian segregation, tskit pedigree,
  // measured heritability. No selection inside M2.
  geneticsInfo: () => fetchJson(`${API_BASE}/genetics`),
  geneticsLoci: () => fetchJson(`${API_BASE}/genetics/loci`),
  geneticsGenotype: (payload: Record<string, unknown>) =>
    fetch(`${API_BASE}/genetics/genotype`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  geneticsCross: (payload: Record<string, unknown>) =>
    fetch(`${API_BASE}/genetics/cross`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  geneticsBreed: (species: string, seed = 42, parentA: Record<string, unknown>, parentB?: Record<string, unknown>) =>
    fetch(`${API_BASE}/genetics/breed`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ species, seed, parent_a: parentA, ...(parentB ? { parent_b: parentB } : {}) }),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  geneticsPedigree: (lineageId: string) => fetchJson(`${API_BASE}/genetics/pedigree/${lineageId}`),
  geneticsHeritability: () => fetchJson(`${API_BASE}/genetics/heritability`),
  geneticsSeedData: () => fetchJson(`${API_BASE}/genetics/seed-data`),
  runGeneticsForest: (steps = 200, seed = 42) =>
    fetch(`${API_BASE}/genetics/simulations/living-forest`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ steps, seed }),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  // Evolutionary Intelligence M3 — evolution and speciation.
  // Population statistics are measurements that never feed back
  // into a run; a speciation candidate is a report only.
  populationInfo: () => fetchJson(`${API_BASE}/population`),
  populationFrequencies: (runId?: string) => fetchJson(`${API_BASE}/population/frequencies${runId ? `?run_id=${runId}` : ''}`),
  populationSelection: (runId?: string) => fetchJson(`${API_BASE}/population/selection${runId ? `?run_id=${runId}` : ''}`),
  populationDrift: (runId?: string, locus = 'THERM') => fetchJson(`${API_BASE}/population/drift?locus=${locus}${runId ? `&run_id=${runId}` : ''}`),
  populationFst: (runId?: string) => fetchJson(`${API_BASE}/population/fst${runId ? `?run_id=${runId}` : ''}`),
  populationDivergence: (demeA: string, demeB: string, runId?: string) => fetchJson(`${API_BASE}/population/divergence/${demeA}/${demeB}${runId ? `?run_id=${runId}` : ''}`),
  populationGM30: (runId?: string, locus = 'METAB') => fetchJson(`${API_BASE}/population/g-m3-0?locus=${locus}${runId ? `&run_id=${runId}` : ''}`),
  runPopulationForest: (payload: Record<string, unknown>) =>
    fetch(`${API_BASE}/population/simulations/living-forest`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  populationRun: (runId: string) => fetchJson(`${API_BASE}/population/runs/${runId}`),
  // Canonical evolution (M3 Part B) — individual evolution for
  // all Pokemon, chains as canonical fictional data.
  canonicalInfo: () => fetchJson(`${API_BASE}/canonical-evolution`),
  canonicalChains: () => fetchJson(`${API_BASE}/canonical-evolution/chains`),
  canonicalChain: (species: string) => fetchJson(`${API_BASE}/canonical-evolution/chains/${species}`),
  canonicalStages: (species: string) => fetchJson(`${API_BASE}/canonical-evolution/stages/${species}`),
  canonicalTriggers: () => fetchJson(`${API_BASE}/canonical-evolution/triggers`),
  canonicalEligibility: (organism: Record<string, unknown>, context: Record<string, unknown>) =>
    fetch(`${API_BASE}/canonical-evolution/eligibility`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ organism, context }),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  canonicalEvolve: (organism: Record<string, unknown>, context: Record<string, unknown>) =>
    fetch(`${API_BASE}/canonical-evolution/evolve`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ organism, context }),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  canonicalEvents: (organismId?: string) => fetchJson(`${API_BASE}/canonical-evolution/events${organismId ? `?organism_id=${organismId}` : ''}`),
  // PPIL 1.0 — Personality Intelligence Layer. Kernel values are
  // evidence-derived model parameters, not canon; interpret results
  // carry an honest source label (hosted provider vs local fallback).
  personalityInfo: () => fetchJson(`${API_BASE}/personality`),
  personalitySpecies: (species: string) => fetchJson(`${API_BASE}/personality/${species}`),
  personalityKernel: (species: string) => fetchJson(`${API_BASE}/personality/${species}/kernel`),
  personalityGenerate: (species: string, seed = 42, count = 5) =>
    fetch(`${API_BASE}/personality/generate`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ species, seed, count }),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  personalityEncounter: (payload: Record<string, unknown>) =>
    fetch(`${API_BASE}/personality/encounter`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  personalityInterpret: (payload: Record<string, unknown>) =>
    fetch(`${API_BASE}/personality/interpret`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  // PPIL 1.1 — governed emergent-trait registry. Candidates are
  // recorded with provenance/evidence, never silently canonized.
  personalityTraits: () => fetchJson(`${API_BASE}/personality/traits`),
  personalityAcceptTrait: (name: string, reason = 'explicit acceptance via Personality Lab') =>
    fetch(`${API_BASE}/personality/traits/accept`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, reason }),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  // Governed trait-ledger merge between the API registry and the
  // sim-world registry. Conflicts are surfaced for explicit
  // resolution, never auto-resolved. Endpoints may not exist on
  // older backends — callers must handle 404/405 honestly.
  personalityMergeTraits: () =>
    fetch(`${API_BASE}/personality/traits/merge`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({}),
    }).then(async (r) => {
      if (!r.ok) throw new Error(`${r.status} ${await r.text()}`)
      return r.json()
    }),
  personalityResolveTraitConflict: (payload: Record<string, unknown>) =>
    fetch(`${API_BASE}/personality/traits/conflicts/resolve`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }).then(async (r) => {
      if (!r.ok) throw new Error(`${r.status} ${await r.text()}`)
      return r.json()
    }),
  canonicalSyncChains: (limit = 10, offset = 0) =>
    fetch(`${API_BASE}/canonical-evolution/chains/sync`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ limit, offset }),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  organismVersions: (name: string) => fetchJson(`${API_BASE}/organisms/${name}/versions`),
  cloneOrganism: (name: string) =>
    fetch(`${API_BASE}/organisms/${name}/clone`, { method: 'POST' })
      .then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  createHabitat: (payload: Record<string, unknown>) =>
    fetch(`${API_BASE}/habitats`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }).then(async (r) => { if (!r.ok) throw new Error(await r.text()); return r.json() }),
  biologyOrganisms: () => fetchJson(`${API_BASE}/biology/organisms`),
  // OSIA / PUCP — Organic Social Intelligence + Universal Pokémon
  // Communication Protocol (2026-12-13). Read-only observatory
  // surfaces; endpoints may 404 until the backend subsystem is
  // deployed/enabled — callers render honest empty states, never
  // fabricated events.
  communicationEvents: (limit = 100) =>
    fetchJson(`${API_BASE}/communication/events?limit=${limit}`),
  communicationConventions: () => fetchJson(`${API_BASE}/communication/conventions`),
  communicationRepertoire: (species: string) =>
    fetchJson(`${API_BASE}/communication/repertoire/${encodeURIComponent(species)}`),
  socialOrganism: (id: string) =>
    fetchJson(`${API_BASE}/social/organisms/${encodeURIComponent(id)}`),
  socialNetwork: () => fetchJson(`${API_BASE}/social/network`),
  socialGroups: () => fetchJson(`${API_BASE}/social/groups`),
  socialEvents: (limit = 100) => fetchJson(`${API_BASE}/social/events?limit=${limit}`),
  // Direct PokéAPI fallback (canonical data only).
  pokeapiSpecies: (name: string) => fetchJson(`${POKEAPI}/pokemon/${name}`),
  pokeapiList: (limit = 151) => fetchJson(`${POKEAPI}/pokemon?limit=${limit}`),
}
