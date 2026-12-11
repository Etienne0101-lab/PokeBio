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
  health: () => fetchJson('/health'),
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
    }).then((r) => r.json()),
  validateOrganism: (name: string) =>
    fetch(`${API_BASE}/organisms/${name}/validate`, { method: 'POST' }).then((r) => r.json()),
  listHabitats: () => fetchJson(`${API_BASE}/habitats`),
  runSimulation: (population: Record<string, number>, steps = 100, seed = 42) =>
    fetch(`${API_BASE}/simulations`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ population, steps, seed }),
    }).then((r) => r.json()),
  exportOrganism: async (pokemon: string) => {
    const job = await fetch(`${API_BASE}/exports/organism`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pokemon }),
    }).then((r) => r.json())
    const res = await fetch(`${API_BASE}/exports/${job.job_id}`)
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url; a.download = `${pokemon}-pokebio-v1.zip`; a.click()
    URL.revokeObjectURL(url)
    return job
  },
  aiStatus: () => fetchJson(`${API_BASE}/ai/status`),
  aiInterpret: (pokemon: string) =>
    fetch(`${API_BASE}/ai/interpret`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pokemon }),
    }).then((r) => r.json()),
  // Direct PokéAPI fallback (canonical data only).
  pokeapiSpecies: (name: string) => fetchJson(`${POKEAPI}/pokemon/${name}`),
  pokeapiList: (limit = 151) => fetchJson(`${POKEAPI}/pokemon?limit=${limit}`),
}
