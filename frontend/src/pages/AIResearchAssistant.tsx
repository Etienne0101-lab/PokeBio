// AI Research Assistant — structured biological reasoning for the
// selected organism: hypotheses with mechanisms/evidence, analogue
// cards, contradiction check. Provider is local structured reasoning
// unless a live LLM is configured (labelled honestly from /ai/status).
import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../lib/api'
import { useStore } from '../store/useStore'
import {
  AnalogueCards, Card, LoadError, OrganismHeader, PageShell, RawData,
  SpeciesSelect, StatBar, fmtVal, titleCase, useOrganism, type AnyObj,
} from '../components/organismUi'

export default function AIResearchAssistant() {
  const { selectedPokemon } = useStore()
  const { profile, loading, error } = useOrganism(selectedPokemon)
  const [result, setResult] = useState<AnyObj | null>(null)
  const [status, setStatus] = useState<AnyObj | null>(null)
  const [busy, setBusy] = useState(false)
  const [runError, setRunError] = useState<string | null>(null)

  // Sequence guard: a slow interpretation for a previous species
  // must not land under the new selection.
  const seq = useRef(0)
  const run = useCallback((species: string) => {
    const mine = ++seq.current
    setBusy(true); setRunError(null)
    api.aiInterpret(species)
      .then((d: AnyObj) => { if (seq.current === mine) setResult(d) })
      .catch((e) => { if (seq.current === mine) { setResult(null); setRunError(`Interpretation failed: ${String(e)}`) } })
      .finally(() => { if (seq.current === mine) setBusy(false) })
  }, [])

  // Re-run whenever the selection changes so results always match it.
  useEffect(() => { run(selectedPokemon) }, [selectedPokemon, run])
  useEffect(() => { api.aiStatus().then(setStatus).catch(() => setStatus(null)) }, [])

  const hypotheses: AnyObj[] = Array.isArray(result?.hypotheses) ? result.hypotheses : []
  const contradictions: unknown[] = Array.isArray(result?.contradictions) ? result.contradictions : []
  const suggestions: string[] = Array.isArray(result?.research_suggestions) ? result.research_suggestions : []

  return (
    <PageShell title="AI Research Assistant"
      blurb="Structured biological reasoning: hypotheses, analogues and contradiction checks for the selected organism.">
      <SpeciesSelect />
      {status && (
        <p className="mt-2 break-words text-xs text-gray-500">
          Reasoning provider: {fmtVal(status.provider)} · {fmtVal(status.model)}
          {status.live_llm ? ' · live LLM' : ' · local structured reasoning (no live LLM)'}
          {status.note ? ` — ${status.note}` : ''}
        </p>
      )}
      <LoadError loading={loading} error={error} what="organism profile" />
      {profile && <OrganismHeader profile={profile} />}

      <div className="mt-5 flex flex-wrap items-center gap-3">
        <button type="button" onClick={() => run(selectedPokemon)} disabled={busy}
          className="rounded bg-forest-600 px-4 py-2 text-sm font-medium text-white hover:bg-forest-500 disabled:opacity-50">
          {busy ? 'Reasoning…' : `Re-run interpretation for ${titleCase(selectedPokemon)}`}
        </button>
        {result?.organism && (
          <span className="text-xs text-gray-500">
            Showing interpretation for <span className="capitalize text-electric-400">{result.organism}</span>
            {Array.isArray(result.canonical_types) && result.canonical_types.length
              ? ` (${result.canonical_types.join(' / ')})` : ''}
          </span>
        )}
      </div>
      {runError && <p className="mt-3 break-words rounded border border-red-900 bg-red-950/40 p-3 text-sm text-red-300">{runError}</p>}
      {busy && <p className="mt-3 text-sm text-gray-500">Reasoning about {titleCase(selectedPokemon)}…</p>}

      {result && !busy && (
        <div className="mt-5 grid min-w-0 gap-4">
          <Card title={`Hypotheses (${hypotheses.length})`}>
            {hypotheses.length === 0
              ? <p className="mt-2 text-sm text-gray-500">No hypotheses generated for this species yet — analogue coverage may be missing.</p>
              : (
                <div className="mt-3 grid gap-3 md:grid-cols-2">
                  {hypotheses.map((h, i) => (
                    <article key={i} className="min-w-0 rounded border border-graphite-700 bg-graphite-900/50 p-3">
                      <h3 className="break-words font-semibold capitalize text-gray-100">{titleCase(h.hypothesis)}</h3>
                      {h.mechanism?.description && (
                        <p className="mt-1 break-words text-sm text-gray-400">{h.mechanism.description}</p>
                      )}
                      {h.mechanism?.classification && (
                        <p className="mt-1 text-xs capitalize text-gray-500">Classification: {h.mechanism.classification}</p>
                      )}
                      {Array.isArray(h.behavioral_implications) && h.behavioral_implications.map((b: AnyObj, j: number) => (
                        <div key={j} className="mt-2 min-w-0">
                          <p className="break-words text-sm text-gray-300">
                            {titleCase(b.behavior)} <span className="text-gray-500">when {fmtVal(b.trigger)} → {fmtVal(b.action)}</span>
                          </p>
                          {typeof b.confidence === 'number' && <StatBar label="Confidence" value={b.confidence} />}
                        </div>
                      ))}
                      {Array.isArray(h.evidence) && h.evidence.map((e: AnyObj, j: number) => (
                        <p key={j} className="mt-2 break-words text-xs text-gray-500">
                          Evidence: {fmtVal(e.source)}{e.relationship ? ` (${fmtVal(e.relationship)})` : ''}
                        </p>
                      ))}
                    </article>
                  ))}
                </div>
              )}
          </Card>

          <Card title="Contradiction check">
            {contradictions.length === 0
              ? <p className="mt-2 text-sm text-forest-300">No contradictions detected in the current model.</p>
              : (
                <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-amber-300">
                  {contradictions.map((c, i) => <li key={i} className="break-words">{fmtVal(c)}</li>)}
                </ul>
              )}
          </Card>

          {profile && (
            <Card title="Biological analogues">
              <AnalogueCards analogues={Array.isArray(profile.analogues) ? profile.analogues : []} />
            </Card>
          )}

          {suggestions.length > 0 && (
            <Card title="Research suggestions">
              <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-gray-300">
                {suggestions.map((s, i) => <li key={i} className="break-words">{s}</li>)}
              </ul>
            </Card>
          )}
          {result.disclaimer && <p className="break-words text-xs italic text-gray-500">{result.disclaimer}</p>}
          <RawData data={result} label="Raw interpretation (JSON)" />
        </div>
      )}
    </PageShell>
  )
}
