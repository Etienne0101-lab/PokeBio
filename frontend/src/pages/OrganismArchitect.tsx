// Organism Architect — profile workspace for the selected species:
// canonical data, interpretation summary, and profile generation.
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../lib/api'
import { useStore } from '../store/useStore'
import {
  AnalogueCards, BaseStats, Card, KeyVals, LoadError, OrganismHeader,
  PageShell, RawData, SpeciesSelect, ValidationScores, titleCase,
  useOrganism,
} from '../components/organismUi'
import LazyOrganism3DViewer from '../components/LazyOrganism3DViewer'

export default function OrganismArchitect() {
  const { selectedPokemon } = useStore()
  const { profile, loading, error, reload } = useOrganism(selectedPokemon)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)

  const generate = () => {
    setBusy(true); setNotice(null)
    api.generateOrganism(selectedPokemon)
      // Backend generate returns the existing profile unchanged when
      // one already exists — say so instead of claiming a refresh.
      .then((p: { version?: number }) => {
        setNotice(`Profile ready for ${titleCase(selectedPokemon)}` +
          (p?.version ? ` (v${p.version})` : '') +
          '. Existing profiles are returned unchanged by the backend.')
        reload()
      })
      .catch((e) => setNotice(`Generation failed: ${String(e)}`))
      .finally(() => setBusy(false))
  }

  return (
    <PageShell title="Organism Architect"
      blurb="The main development workspace: canonical data, biological interpretation and profile generation for the selected species.">
      <SpeciesSelect />
      <div className="mt-4 flex flex-wrap gap-2">
        <button type="button" onClick={generate} disabled={busy}
          className="rounded bg-forest-600 px-4 py-2 text-sm font-medium text-white hover:bg-forest-500 disabled:opacity-50">
          {busy ? 'Generating…' : `Generate / refresh ${titleCase(selectedPokemon)} profile`}
        </button>
        <Link to="/physiology" className="rounded bg-graphite-700 px-4 py-2 text-sm text-gray-200 hover:bg-graphite-600">Physiology</Link>
        <Link to="/behavior" className="rounded bg-graphite-700 px-4 py-2 text-sm text-gray-200 hover:bg-graphite-600">Behavior</Link>
        <Link to="/ai" className="rounded bg-graphite-700 px-4 py-2 text-sm text-gray-200 hover:bg-graphite-600">AI Research</Link>
        <Link to="/personality" className="rounded bg-graphite-700 px-4 py-2 text-sm text-gray-200 hover:bg-graphite-600">Personality Lab</Link>
      </div>
      {notice && <p className="mt-3 break-words text-sm text-electric-400">{notice}</p>}
      <LoadError loading={loading} error={error} what="organism profile" />
      {profile && (
        <>
          <OrganismHeader profile={profile} />
          <div className="mt-4"><LazyOrganism3DViewer species={selectedPokemon} /></div>
          <div className="mt-5 grid min-w-0 gap-4 lg:grid-cols-2">
            <Card title="Canonical base stats"><BaseStats profile={profile} /></Card>
            <Card title="Validation"><ValidationScores validation={profile.validation} /></Card>
            <Card title="Ecology & morphology">
              <KeyVals data={{
                ...(profile.ecology ?? {}),
                ...(profile.morphology ?? {}),
                evolution_chain: Array.isArray(profile.ecology?.evolution_chain) &&
                  profile.ecology.evolution_chain.length
                  ? profile.ecology.evolution_chain.map(titleCase).join(' → ')
                  : 'none recorded',
              }} />
            </Card>
            <Card title="Habitat">
              <KeyVals data={profile.habitat
                ? { ...profile.habitat, biome: titleCase(profile.habitat.biome) }
                : profile.habitat}
                keys={['name', 'biome', 'temperature_c', 'humidity', 'light_level',
                       'water_available', 'food_available', 'vegetation_density']} />
            </Card>
          </div>
          <Card title="Biological analogues" className="mt-4">
            <AnalogueCards analogues={Array.isArray(profile.analogues) ? profile.analogues : []} />
          </Card>
          {profile.data_provenance && (
            <p className="mt-4 break-words text-xs text-gray-500">
              Provenance: {profile.data_provenance.source} · {profile.data_provenance.classification}
              {profile.data_provenance.license ? ` · ${profile.data_provenance.license}` : ''}
            </p>
          )}
          <RawData data={profile} label="Raw organism profile (JSON)" />
        </>
      )}
    </PageShell>
  )
}
