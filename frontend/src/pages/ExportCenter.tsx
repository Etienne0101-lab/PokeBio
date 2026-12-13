// Export Center — intentional JSON/package export: organism ZIP
// package download, plus copy/download of the profile JSON.
import { useState } from 'react'
import { api } from '../lib/api'
import { useStore } from '../store/useStore'
import {
  Card, LoadError, OrganismHeader, PageShell, SpeciesSelect, titleCase,
  useOrganism,
} from '../components/organismUi'

export default function ExportCenter() {
  const { selectedPokemon } = useStore()
  const { profile, loading, error } = useOrganism(selectedPokemon)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)

  const exportZip = () => {
    setBusy(true); setNotice(null)
    api.exportOrganism(selectedPokemon)
      .then((job: { files?: string[]; size_bytes?: number }) => setNotice(
        `Package downloaded for ${titleCase(selectedPokemon)}` +
        (job.files?.length ? ` (${job.files.length} files)` : '') + '.'))
      .catch((e) => setNotice(`Export failed: ${String(e)}`))
      .finally(() => setBusy(false))
  }

  const downloadJson = () => {
    if (!profile) return
    const blob = new Blob([JSON.stringify(profile, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url; a.download = `${selectedPokemon}-profile.json`; a.click()
    // Revoking synchronously can cancel the download in some browsers.
    setTimeout(() => URL.revokeObjectURL(url), 1000)
    setNotice(`Profile JSON downloaded for ${titleCase(selectedPokemon)}.`)
  }

  const copyJson = () => {
    if (!profile) return
    if (!navigator.clipboard?.writeText) {
      setNotice('Clipboard unavailable in this browser — use Download JSON.')
      return
    }
    navigator.clipboard.writeText(JSON.stringify(profile, null, 2))
      .then(() => setNotice('Profile JSON copied to clipboard.'))
      .catch(() => setNotice('Clipboard unavailable in this browser — use Download JSON.'))
  }

  return (
    <PageShell title="Export Center"
      blurb="Export organism packages (ZIP), behavior trees and physiology parameters for the selected species.">
      <SpeciesSelect />
      <LoadError loading={loading} error={error} what="organism profile" />
      {profile && <OrganismHeader profile={profile} />}
      <Card title={`Export ${titleCase(selectedPokemon)}`} className="mt-5 max-w-xl">
        <div className="mt-3 flex flex-wrap gap-2">
          <button type="button" onClick={exportZip} disabled={busy || !profile}
            className="rounded bg-forest-600 px-4 py-2 text-sm font-medium text-white hover:bg-forest-500 disabled:opacity-50">
            {busy ? 'Packaging…' : 'Download organism package (ZIP)'}
          </button>
          <button type="button" onClick={downloadJson} disabled={!profile}
            className="rounded bg-graphite-700 px-4 py-2 text-sm text-gray-200 hover:bg-graphite-600 disabled:opacity-50">
            Download profile JSON
          </button>
          <button type="button" onClick={copyJson} disabled={!profile}
            className="rounded bg-graphite-700 px-4 py-2 text-sm text-gray-200 hover:bg-graphite-600 disabled:opacity-50">
            Copy profile JSON
          </button>
        </div>
        {notice && <p className="mt-3 break-words text-sm text-electric-400">{notice}</p>}
        <p className="mt-3 text-xs text-gray-500">
          The ZIP package is built by the backend export service; JSON exports are the
          exact profile payload, provided intentionally for research tooling.
        </p>
      </Card>
    </PageShell>
  )
}
