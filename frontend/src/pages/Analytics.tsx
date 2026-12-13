// Analytics — validation/plausibility report for the selected
// organism from POST /organisms/{species}/validate.
import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../lib/api'
import { useStore } from '../store/useStore'
import {
  Card, LoadError, OrganismHeader, PageShell, RawData, SpeciesSelect,
  ValidationScores, fmtVal, titleCase, useOrganism, type AnyObj,
} from '../components/organismUi'

export default function Analytics() {
  const { selectedPokemon } = useStore()
  const { profile } = useOrganism(selectedPokemon)
  const [report, setReport] = useState<AnyObj | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Clear the previous report and guard by sequence so a stale
  // species' scores are never shown under the new selection.
  const seq = useRef(0)
  const run = useCallback((species: string) => {
    const mine = ++seq.current
    setBusy(true); setError(null); setReport(null)
    api.validateOrganism(species)
      .then((d: AnyObj) => { if (seq.current === mine) setReport(d) })
      .catch((e) => { if (seq.current === mine) setError(`Validation failed: ${String(e)}`) })
      .finally(() => { if (seq.current === mine) setBusy(false) })
  }, [])
  useEffect(() => { run(selectedPokemon) }, [selectedPokemon, run])

  const contradictions: unknown[] = Array.isArray(report?.contradictions) ? report.contradictions : []
  return (
    <PageShell title="Analytics"
      blurb="Biological plausibility scores and validation reports, by category.">
      <SpeciesSelect />
      {profile && <OrganismHeader profile={profile} />}
      <button type="button" onClick={() => run(selectedPokemon)} disabled={busy}
        className="mt-5 rounded bg-forest-600 px-4 py-2 text-sm font-medium text-white hover:bg-forest-500 disabled:opacity-50">
        {busy ? 'Validating…' : `Re-validate ${titleCase(selectedPokemon)}`}
      </button>
      <LoadError loading={busy} error={error} what="validation report" />
      {report && (
        <div className="mt-4 grid min-w-0 gap-4">
          <Card title={`Validation — ${titleCase(report.organism ?? selectedPokemon)}`}>
            <ValidationScores validation={report} />
          </Card>
          <Card title="Contradictions">
            {contradictions.length === 0
              ? <p className="mt-2 text-sm text-forest-300">None detected.</p>
              : <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-amber-300">
                  {contradictions.map((c, i) => <li key={i} className="break-words">{fmtVal(c)}</li>)}
                </ul>}
          </Card>
          {profile?.validation && (
            <Card title="Stored profile validation">
              <ValidationScores validation={profile.validation} />
            </Card>
          )}
          <RawData data={report} label="Raw validation report (JSON)" />
        </div>
      )}
    </PageShell>
  )
}
