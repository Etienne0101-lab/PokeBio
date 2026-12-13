// Settings — read-only deployment/provider status. There is no
// settings write endpoint; nothing here pretends to save.
import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useStore } from '../store/useStore'
import {
  Card, KeyVals, PageShell, RawData, SpeciesSelect, type AnyObj,
} from '../components/organismUi'

export default function Settings() {
  const { backendOnline, setBackendOnline } = useStore()
  const [ai, setAi] = useState<AnyObj | null>(null)
  const [health, setHealth] = useState<AnyObj | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loadingHealth, setLoadingHealth] = useState(true)
  const [loadingAi, setLoadingAi] = useState(true)

  useEffect(() => {
    api.health()
      .then((d: AnyObj) => { setHealth(d); setBackendOnline(true) })
      .catch((e) => { setError(`Backend unreachable: ${String(e)}`); setBackendOnline(false) })
      .finally(() => setLoadingHealth(false))
    api.aiStatus().then(setAi).catch(() => setAi(null))
      .finally(() => setLoadingAi(false))
  }, [setBackendOnline])

  return (
    <PageShell title="Settings"
      blurb="Deployment and AI provider status. Configuration is managed server-side (environment/secrets) — this page is read-only and saves nothing.">
      <SpeciesSelect label="Reference organism" />
      {error && <p className="mt-4 break-words rounded border border-red-900 bg-red-950/40 p-3 text-sm text-red-300">{error}</p>}
      <div className="mt-5 grid min-w-0 gap-4 lg:grid-cols-2">
        <Card title="Backend">
          <p className="mt-2 text-sm text-gray-300">
            Status: {backendOnline === null ? 'checking…' : backendOnline ? 'online' : 'offline (PokéAPI fallback)'}
          </p>
          {loadingHealth
            ? <p className="mt-2 text-sm text-gray-500">Checking backend…</p>
            : <KeyVals data={health ?? undefined} />}
        </Card>
        <Card title="AI provider">
          {loadingAi
            ? <p className="mt-2 text-sm text-gray-500">Checking provider…</p>
            : ai ? <KeyVals data={ai} />
            : <p className="mt-2 text-sm text-gray-500">Provider status unavailable.</p>}
          <p className="mt-3 text-xs text-gray-500">
            Personality interpretation uses hosted edge inference when configured;
            the Research Assistant uses local structured reasoning unless a live
            LLM is enabled server-side.
          </p>
        </Card>
      </div>
      <RawData data={{ health, ai }} label="Raw status (JSON)" />
    </PageShell>
  )
}
