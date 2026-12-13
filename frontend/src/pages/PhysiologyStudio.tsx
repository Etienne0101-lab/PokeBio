// Physiology Studio — live physiological variables, parameters and
// specialized organs from the selected organism's profile.
import { useStore } from '../store/useStore'
import {
  Card, KeyVals, LoadError, OrganismHeader, PageShell, RawData,
  SpeciesSelect, StatBar, fmtVal, titleCase, useOrganism, type AnyObj,
} from '../components/organismUi'
import LazyOrganism3DViewer from '../components/LazyOrganism3DViewer'

const UNIT_VARS = ['energy', 'hunger', 'hydration', 'fatigue', 'stress', 'injury',
  'thermal_stress', 'social_need', 'reproductive_drive', 'specialized_reserve', 'electrical_reserve']

export default function PhysiologyStudio() {
  const { selectedPokemon } = useStore()
  const { profile, loading, error } = useOrganism(selectedPokemon)
  const phys: AnyObj = profile?.physiology ?? {}
  const organs: AnyObj[] = Array.isArray(profile?.specialized_organs) ? profile.specialized_organs : []
  return (
    <PageShell title="Physiology Studio"
      blurb="Physiological variables, specialized organ modules and energy parameters for the selected organism.">
      <SpeciesSelect />
      <LoadError loading={loading} error={error} what="organism profile" />
      {profile && (
        <>
          <OrganismHeader profile={profile} />
          <div className="mt-4"><LazyOrganism3DViewer species={selectedPokemon} compact /></div>
          <div className="mt-5 grid min-w-0 gap-4 lg:grid-cols-2">
            <Card title="Physiological state">
              <div className="mt-3 grid gap-2 sm:grid-cols-2">
                {UNIT_VARS.filter((k) => phys[k] !== undefined && phys[k] !== null)
                  .map((k) => <StatBar key={k} label={titleCase(k)} value={phys[k]} />)}
              </div>
              {UNIT_VARS.every((k) => phys[k] === undefined || phys[k] === null) && (
                <p className="mt-2 text-sm text-gray-500">No physiological state variables in this profile.</p>
              )}
              {/* specialized_reserve_name is null for most species — omit rather than show a dash row. */}
              <KeyVals data={Object.fromEntries(
                ['temperature_c', 'specialized_reserve_name']
                  .filter((k) => phys[k] !== undefined && phys[k] !== null)
                  .map((k) => [k, phys[k]]))} />
            </Card>
            <div className="grid min-w-0 content-start gap-4">
              <Card title="Physiology parameters">
                <KeyVals data={profile.physiology_params} />
              </Card>
              <Card title={`Specialized organs (${organs.length})`}>
                {organs.length === 0
                  ? <p className="mt-2 text-sm text-gray-500">No specialized organs modelled for this species.</p>
                  : organs.map((o, i) => (
                    <div key={i} className="mt-2 min-w-0 rounded border border-graphite-700 bg-graphite-900/50 p-3">
                      <p className="break-words font-medium capitalize text-gray-100">{titleCase(o.name)}</p>
                      {o.description && <p className="mt-1 break-words text-sm text-gray-400">{o.description}</p>}
                      <p className="mt-1 break-words text-xs text-gray-500">
                        {fmtVal(o.classification)} · capacity {fmtVal(o.capacity)} ·
                        recharge {fmtVal(o.recharge_rate)} · cost/use {fmtVal(o.energy_cost_per_use)}
                      </p>
                    </div>
                  ))}
              </Card>
            </div>
          </div>
          <RawData data={{ physiology: phys, physiology_params: profile.physiology_params }}
            label="Raw physiology (JSON)" />
        </>
      )}
    </PageShell>
  )
}
