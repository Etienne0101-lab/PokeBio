// WorldGenerator — text-to-world / image-to-world generation (WorldForge A).
// Submits an async job to the selected provider and polls its status; the
// local provider completes in-process, cloud providers (RunPod/Modal/HF)
// run on a GPU elsewhere. The browser never runs HunyuanWorld inference.
import { useState } from 'react'
import { api } from '../../lib/api'

const BIOMES = ['temperate_forest', 'tropical_rainforest', 'grassland', 'wetland', 'mountain', 'desert']

export function WorldGenerator({ onWorld }: { onWorld: (world: unknown) => void }) {
  const [prompt, setPrompt] = useState(
    'vast temperate forest ecosystem featuring an expansive woodland, a freshwater river system, a waterfall, moss-covered boulders, underground burrows, fallen trees, dense vegetation, and multiple clearings')
  const [provider, setProvider] = useState('local')
  const [biome, setBiome] = useState('temperate_forest')
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)

  async function generate() {
    if (!prompt.trim()) { setStatus('Enter a world prompt first.'); return }
    setBusy(true)
    setStatus('Submitting generation job…')
    try {
      const job = await api.generateWorld(prompt, { provider, biome, seed: 42 })
      setStatus(`Job ${job.id}: ${job.status}`)
      if (job.world_id) {
        const world = await api.getWorld(job.world_id)
        onWorld(world)
        setStatus(`World ready: ${world.name} (${world.entities?.length ?? 0} entities, ${world.zones?.length ?? 0} zones)`)
      } else if (job.error) {
        setStatus(`Failed: ${job.error}`)
      } else {
        // Backend generation is synchronous from the client's view;
        // a non-ready job with no world/error is reported, not hidden.
        setStatus(`Job ${job.id} ended as "${job.status}" with no world — try the local provider.`)
      }
    } catch (e) {
      setStatus(`Backend unreachable — using the built-in Living Forest demo instead. (${String(e)})`)
      const world = await api.getWorld('living-forest').catch(() => null)
      if (world) onWorld(world)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="rounded border border-graphite-700 bg-graphite-800 p-4">
      <h3 className="font-semibold text-forest-300">1 · World Generator</h3>
      <label className="mt-2 block text-xs text-gray-400">Provider</label>
      <select value={provider} onChange={(e) => setProvider(e.target.value)} className="mt-1 w-full rounded bg-graphite-700 px-2 py-1 text-sm">
        <option value="local">local — seeded procedural (no GPU, works now)</option>
        <option value="runpod">runpod — HunyuanWorld-1.0 on RunPod Serverless</option>
        <option value="modal">modal — HunyuanWorld-1.0 on Modal GPU</option>
        <option value="huggingface">huggingface — HunyuanWorld Space / Endpoint</option>
        <option value="manual">manual — upload a GLB/GLTF world</option>
      </select>
      <label className="mt-2 block text-xs text-gray-400">Biome</label>
      <select value={biome} onChange={(e) => setBiome(e.target.value)} className="mt-1 w-full rounded bg-graphite-700 px-2 py-1 text-sm">
        {BIOMES.map((b) => <option key={b} value={b}>{b}</option>)}
      </select>
      <label className="mt-2 block text-xs text-gray-400">World prompt</label>
      <textarea value={prompt} onChange={(e) => setPrompt(e.target.value)} rows={4} className="mt-1 w-full rounded bg-graphite-700 px-2 py-1 text-sm" />
      <button onClick={generate} disabled={busy || provider === 'manual'} className="mt-3 rounded bg-forest-600 px-4 py-2 text-sm font-semibold disabled:opacity-50">
        {busy ? 'Generating…' : 'Generate 3D Habitat'}
      </button>
      {provider === 'manual' && (
        <p className="mt-2 text-xs text-amber-300">
          Manual upload has no upload form in this UI yet — paste a direct
          GLB URL in the Generated world viewer below instead.
        </p>
      )}
      {provider !== 'local' && provider !== 'manual' && (
        <p className="mt-2 text-xs text-gray-500">
          Cloud generation runs server-side and can take many minutes;
          keep this page open until it finishes.
        </p>
      )}
      {status && <p className="mt-2 text-xs text-gray-300">{status}</p>}
      <p className="mt-2 text-xs text-gray-500">
        HunyuanWorld generates the world; POKÉBIO makes it alive. Cloud providers need
        WORLDFORGE_PROVIDER + credentials on the backend (see docs/RUNPOD_DEPLOYMENT.md).
      </p>
    </section>
  )
}
