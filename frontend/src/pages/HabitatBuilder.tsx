// Habitat Builder — biome presets from /habitats plus creating a
// custom habitat (POST /habitats). Created habitats live in backend
// memory for the session; labelled honestly.
import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useStore } from '../store/useStore'
import {
  Card, LoadError, PageShell, RawData, SpeciesSelect, StatBar, fmtVal,
  titleCase, useOrganism, type AnyObj,
} from '../components/organismUi'

const UNIT_FIELDS = ['humidity', 'precipitation', 'light_level', 'water_available',
  'food_available', 'shelter_available', 'vegetation_density']

export default function HabitatBuilder() {
  const { selectedPokemon } = useStore()
  const { profile } = useOrganism(selectedPokemon)
  const [habitats, setHabitats] = useState<AnyObj[] | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [name, setName] = useState('')
  const [temp, setTemp] = useState(22)
  const [humidity, setHumidity] = useState(0.6)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)

  const load = useCallback(() => {
    setLoading(true)
    api.listHabitats()
      .then((d: AnyObj) => { setHabitats(Array.isArray(d?.habitats) ? d.habitats : []); setError(null) })
      .catch((e) => setError(`Could not load habitats: ${String(e)}`))
      .finally(() => setLoading(false))
  }, [])
  useEffect(load, [load])

  const create = () => {
    if (!name.trim()) { setNotice('Give the habitat a name first.'); return }
    // Backend stores habitats by id in one dict: reusing a preset's
    // name/id (e.g. "Desert") would silently overwrite that preset.
    const newId = name.trim().toLowerCase().replace(/\s+/g, '_')
    if ((habitats ?? []).some((h) => h.id === newId ||
        String(h.name ?? '').toLowerCase() === name.trim().toLowerCase())) {
      setNotice(`A habitat named “${name.trim()}” already exists — pick a different name so it is not overwritten.`)
      return
    }
    setBusy(true); setNotice(null)
    api.createHabitat({
      name: name.trim(), biome: name.trim().toLowerCase().replace(/\s+/g, '_'),
      temperature_c: temp, humidity, precipitation: humidity * 0.8,
      light_level: 0.7, water_available: humidity, food_available: 0.6,
      shelter_available: 0.5, vegetation_density: 0.6,
    })
      .then((h: AnyObj) => {
        setNotice(`Created habitat “${h.name}” (backend session memory — resets on redeploy).`)
        setName(''); load()
      })
      .catch((e) => setNotice(`Create failed: ${String(e)}`))
      .finally(() => setBusy(false))
  }

  return (
    <PageShell title="Habitat Builder"
      blurb="Biome presets and climate configuration. For live compartment environments and HD generated scenes, use WorldForge Studio.">
      <SpeciesSelect label="Reference organism" />
      {profile?.habitat && (
        <p className="mt-2 break-words text-sm text-gray-400">
          {titleCase(selectedPokemon)} profile habitat: <span className="text-forest-300">{fmtVal(profile.habitat.name)}</span>
          {' '}({fmtVal(profile.habitat.temperature_c)}°C, humidity {fmtVal(profile.habitat.humidity)})
        </p>
      )}
      <LoadError loading={loading} error={error} what="habitats" />
      {habitats && habitats.length === 0 && !loading && (
        <p className="mt-4 text-sm text-gray-500">No habitats reported by the backend yet — create one below.</p>
      )}
      {habitats && (
        <div className="mt-5 grid min-w-0 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {habitats.map((h) => (
            <Card key={h.id ?? h.name} title={h.name}>
              <p className="mt-1 text-sm text-gray-400">
                {fmtVal(h.temperature_c)}°C · biome {titleCase(h.biome)}
              </p>
              {h.description && <p className="mt-1 break-words text-sm text-gray-500">{h.description}</p>}
              <div className="mt-2 grid gap-1.5">
                {UNIT_FIELDS.filter((k) => typeof h[k] === 'number')
                  .map((k) => <StatBar key={k} label={titleCase(k)} value={h[k]} />)}
              </div>
            </Card>
          ))}
        </div>
      )}
      <Card title="Create custom habitat" className="mt-5 max-w-xl">
        <div className="mt-3 grid gap-3">
          <label className="block text-xs text-gray-400">
            Name
            <input value={name} onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Misty Highland"
              className="mt-1 block w-full min-w-0 rounded bg-graphite-700 px-2 py-2 text-sm text-gray-100" />
          </label>
          <label className="block text-xs text-gray-400">
            Temperature: {temp}°C
            <input type="range" min={-10} max={45} value={temp}
              onChange={(e) => setTemp(Number(e.target.value))} className="mt-1 block w-full" />
          </label>
          <label className="block text-xs text-gray-400">
            Humidity: {humidity.toFixed(2)}
            <input type="range" min={0} max={1} step={0.05} value={humidity}
              onChange={(e) => setHumidity(Number(e.target.value))} className="mt-1 block w-full" />
          </label>
          <button type="button" onClick={create} disabled={busy}
            className="justify-self-start rounded bg-forest-600 px-4 py-2 text-sm font-medium text-white hover:bg-forest-500 disabled:opacity-50">
            {busy ? 'Creating…' : 'Create habitat'}
          </button>
          {notice && <p className="break-words text-sm text-electric-400">{notice}</p>}
        </div>
      </Card>
      <RawData data={habitats} label="Raw habitats (JSON)" />
    </PageShell>
  )
}
