// Analogue Explorer — ranked biological analogues for the selected
// species from /analogues/{species}, with evidence and similarity.
import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useStore } from '../store/useStore'
import {
  AnalogueCards, Card, LoadError, OrganismHeader, PageShell, RawData,
  SpeciesSelect, titleCase, useOrganism, type AnyObj,
} from '../components/organismUi'

export default function AnalogueExplorer() {
  const { selectedPokemon } = useStore()
  const { profile } = useOrganism(selectedPokemon)
  const [analogues, setAnalogues] = useState<AnyObj[] | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const load = useCallback((species: string) => {
    setLoading(true); setError(null)
    api.getAnalogues(species)
      .then((d: AnyObj) => setAnalogues(Array.isArray(d?.analogues) ? d.analogues : []))
      .catch((e) => { setAnalogues(null); setError(`Could not load analogues: ${String(e)}`) })
      .finally(() => setLoading(false))
  }, [])
  useEffect(() => { load(selectedPokemon) }, [selectedPokemon, load])

  const discover = () => {
    setBusy(true); setError(null)
    api.discoverAnalogues(selectedPokemon)
      .then((d: AnyObj) => setAnalogues(Array.isArray(d?.analogues) ? d.analogues : []))
      .catch((e) => setError(`Discovery failed: ${String(e)}`))
      .finally(() => setBusy(false))
  }

  return (
    <PageShell title="Analogue Explorer"
      blurb="Ranked biological analogues with evidence, similarity scores and confidence classifications.">
      <SpeciesSelect />
      {profile && <OrganismHeader profile={profile} />}
      <div className="mt-5 flex flex-wrap items-center gap-3">
        <button type="button" onClick={discover} disabled={busy}
          className="rounded bg-forest-600 px-4 py-2 text-sm font-medium text-white hover:bg-forest-500 disabled:opacity-50">
          {busy ? 'Discovering…' : `Discover analogues for ${titleCase(selectedPokemon)}`}
        </button>
        {analogues && <span className="text-xs text-gray-500">{analogues.length} analogue(s) recorded</span>}
      </div>
      <LoadError loading={loading} error={error} what="analogues" />
      {analogues && (
        <Card title={`Analogues for ${titleCase(selectedPokemon)}`} className="mt-4">
          <AnalogueCards analogues={analogues} />
          <RawData data={analogues} label="Raw analogues (JSON)" />
        </Card>
      )}
    </PageShell>
  )
}
