// Project Manager — profile version/clone management for the
// selected species. Backend store is session memory; labelled.
import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useStore } from '../store/useStore'
import {
  Card, KeyVals, LoadError, OrganismHeader, PageShell, RawData,
  SpeciesSelect, fmtVal, titleCase, useOrganism, type AnyObj,
} from '../components/organismUi'

export default function ProjectManager() {
  const { selectedPokemon } = useStore()
  const { profile, loading, error, reload } = useOrganism(selectedPokemon)
  const [versions, setVersions] = useState<AnyObj | null>(null)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)

  const loadVersions = useCallback((species: string) => {
    api.organismVersions(species).then(setVersions).catch(() => setVersions(null))
  }, [])
  useEffect(() => { loadVersions(selectedPokemon) }, [selectedPokemon, loadVersions])

  const clone = () => {
    setBusy(true); setNotice(null)
    api.cloneOrganism(selectedPokemon)
      .then((c: AnyObj) => setNotice(`Cloned as ${fmtVal(c.id)} (v${fmtVal(c.version)}).`))
      .catch((e) => setNotice(`Clone failed: ${String(e)}`))
      .finally(() => { setBusy(false); reload(); loadVersions(selectedPokemon) })
  }

  const versionRows: AnyObj[] = Array.isArray(versions?.versions) ? versions.versions : []
  return (
    <PageShell title="Project Manager"
      blurb="Organism profile versions and clones. Profiles live in backend session memory and reset on redeploy — export from Export Center to keep a copy.">
      <SpeciesSelect />
      <LoadError loading={loading} error={error} what="organism profile" />
      {profile && <OrganismHeader profile={profile} />}
      <div className="mt-5 grid min-w-0 gap-4 lg:grid-cols-2">
        <Card title="Profile">
          <KeyVals data={profile ?? undefined}
            keys={['id', 'pokemon', 'version', 'created_at', 'updated_at']} />
          <button type="button" onClick={clone} disabled={busy || !profile}
            className="mt-4 rounded bg-forest-600 px-4 py-2 text-sm font-medium text-white hover:bg-forest-500 disabled:opacity-50">
            {busy ? 'Cloning…' : `Clone ${titleCase(selectedPokemon)} profile`}
          </button>
          {notice && <p className="mt-3 break-words text-sm text-electric-400">{notice}</p>}
        </Card>
        <Card title="Versions">
          {versionRows.length === 0
            ? <p className="mt-2 text-sm text-gray-500">No version history reported.</p>
            : (
              <ul className="mt-2 space-y-1 text-sm text-gray-300">
                {versionRows.map((v, i) => (
                  <li key={i} className="break-words">
                    v{fmtVal(v.version)} · updated {fmtVal(v.updated_at)}
                  </li>
                ))}
              </ul>
            )}
        </Card>
      </div>
      <RawData data={versions} label="Raw version data (JSON)" />
    </PageShell>
  )
}
