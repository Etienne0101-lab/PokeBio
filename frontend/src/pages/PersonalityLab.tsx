// Personality Lab (PPIL 1.0) — Personality Intelligence Layer.
//
// Species personality kernels are evidence-derived model parameters
// with stated confidence/coverage — NOT established canon. Conflicting
// portrayals are preserved in the evidence records, not averaged.
// Individuals are generated deterministically from a seed; the same
// unfamiliar-organism encounter is presented to each so responses
// emerge from personality, not hard-coding. Hosted inference, when
// configured, is an occasional interpreter; the interpret panel
// surfaces the backend's source label honestly (live provider vs
// LOCAL FALLBACK).
import { useEffect, useState } from 'react'
import { api } from '../lib/api'

const FALLBACK_SPECIES = [
  'pikachu', 'bulbasaur', 'charmander', 'squirtle', 'pidgeotto',
  'caterpie', 'gyarados', 'machop', 'oddish', 'abra',
]
const TRAITS = [
  'sociability', 'curiosity', 'courage', 'aggression', 'playfulness',
  'independence', 'empathy', 'adaptability', 'persistence',
]

type AnyObj = Record<string, any>

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="rounded border border-graphite-700 bg-graphite-800 p-4">
      <h2 className="mb-3 text-lg font-semibold text-forest-300">{title}</h2>
      {children}
    </section>
  )
}

function TraitBar({ label, value }: { label: string; value: number }) {
  const v = Math.max(0, Math.min(1, Number(value) || 0))
  return (
    <div className="flex items-center gap-2 text-xs">
      <span className="w-24 shrink-0 capitalize text-gray-400">{label}</span>
      <div className="h-2 min-w-0 flex-1 overflow-hidden rounded bg-graphite-700">
        <div className="h-full bg-forest-400" style={{ width: `${Math.round(v * 100)}%` }} />
      </div>
      <span className="w-10 shrink-0 text-right text-gray-300">{v.toFixed(2)}</span>
    </div>
  )
}

function topMood(individual: AnyObj): string {
  const intensities: AnyObj = individual?.mood?.intensities || {}
  const top = Object.entries(intensities)
    .filter(([, v]) => Number(v) > 0.05)
    .sort((a, b) => Number(b[1]) - Number(a[1]))
    .slice(0, 3)
  return top.length
    ? top.map(([k, v]) => `${k} ${Number(v).toFixed(2)}`).join(' · ')
    : 'calm'
}

export default function PersonalityLab() {
  const [speciesList, setSpeciesList] = useState<string[]>(FALLBACK_SPECIES)
  const [species, setSpecies] = useState('pikachu')
  const [info, setInfo] = useState<AnyObj | null>(null)
  const [profile, setProfile] = useState<AnyObj | null>(null)
  const [seed, setSeed] = useState(11)
  const [count, setCount] = useState(5)
  const [individuals, setIndividuals] = useState<AnyObj[]>([])
  const [encounters, setEncounters] = useState<Record<string, AnyObj>>({})
  const [threat, setThreat] = useState(0.2)
  const [novelty, setNovelty] = useState(0.8)
  const [recordOutcome, setRecordOutcome] = useState(false)
  const [context, setContext] = useState(
    'An unfamiliar organism approaches at the edge of the clearing while food is nearby.')
  const [interpretation, setInterpretation] = useState<AnyObj | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState('')

  useEffect(() => {
    api.personalityInfo()
      .then((d: AnyObj) => {
        setInfo(d)
        if (Array.isArray(d.species) && d.species.length) setSpeciesList(d.species)
      })
      .catch(() => { /* species picker falls back to the 10 benchmark species */ })
  }, [])

  useEffect(() => {
    setProfile(null)
    setIndividuals([])
    setEncounters({})
    setInterpretation(null)
    api.personalitySpecies(species)
      .then(setProfile)
      .catch((e) => setError(`Could not load ${species} profile: ${String(e)}`))
  }, [species])

  async function generate() {
    setBusy('generate'); setError(null); setEncounters({})
    try {
      const res = await api.personalityGenerate(species, seed, count)
      setIndividuals(res.individuals || [])
    } catch (e) { setError(String(e)) } finally { setBusy('') }
  }

  async function runEncounters() {
    setBusy('encounter'); setError(null)
    try {
      const results: Record<string, AnyObj> = {}
      const updated: AnyObj[] = []
      for (const individual of individuals) {
        const res = await api.personalityEncounter({
          individual,
          encounter: {
            kind: 'unfamiliar_organism',
            threat_level: threat,
            novelty,
            familiarity: 0,
            social: true,
            description: 'Identical unfamiliar-organism encounter for every individual.',
          },
          ...(recordOutcome ? { outcome_valence: 0.8 } : {}),
        })
        results[individual.individual_id] = res
        updated.push(res.individual || individual)
      }
      setEncounters(results)
      setIndividuals(updated)
    } catch (e) { setError(String(e)) } finally { setBusy('') }
  }

  async function interpret() {
    setBusy('interpret'); setError(null)
    try {
      const res = await api.personalityInterpret({
        species,
        context,
        ...(individuals[0] ? { individual: individuals[0] } : {}),
      })
      setInterpretation(res)
    } catch (e) { setError(String(e)) } finally { setBusy('') }
  }

  const kernel: AnyObj | null = profile?.kernel || null
  const evidence: AnyObj[] = profile?.evidence || []
  const providers: AnyObj[] = info?.providers || []

  return (
    <div className="space-y-6 p-4 sm:p-6">
      <header>
        <h1 className="text-2xl font-bold text-forest-300">Personality Lab</h1>
        <p className="text-sm text-gray-400">
          PPIL 1.0 — Personality Intelligence Layer. Each Pokémon is an individual organism
          with temperament, disposition, mood, preferences and attachments — not a chatbot.
          Personality modulates behaviour; physiology and instinct remain hard constraints.
        </p>
        <p className="mt-2 rounded bg-amber-900 p-2 text-sm text-amber-100">
          Kernel values are <strong>evidence-derived model parameters, not canon</strong>,
          shown with their confidence and evidence coverage. Conflicting portrayals are
          preserved in the evidence records, not averaged away.
        </p>
        {providers.length > 0 && (
          <p className="mt-2 break-words text-xs text-gray-500">
            Inference providers:{' '}
            {providers.map((p) =>
              `${p.provider} (${p.configured ? 'configured' : 'not configured'}${p.model ? `, ${p.model}` : ''})`,
            ).join(' · ')}
          </p>
        )}
        {error && <p className="mt-2 break-words text-sm text-red-400">{error}</p>}
      </header>

      <Section title="Species personality kernel">
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-xs text-gray-400">Species
            <select
              value={species}
              onChange={(e) => setSpecies(e.target.value)}
              className="ml-2 rounded bg-graphite-700 px-2 py-1.5 text-sm capitalize text-gray-200"
            >
              {speciesList.map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          </label>
          {kernel && (
            <span className="text-xs text-gray-500">
              confidence {Number(kernel.confidence).toFixed(2)} · evidence coverage{' '}
              {Number(kernel.evidence_coverage).toFixed(2)} · trait SD{' '}
              {Number(kernel.trait_sd).toFixed(2)} · {evidence.length} evidence records
            </span>
          )}
        </div>

        {!kernel && <p className="mt-3 text-sm text-gray-500">Loading kernel…</p>}
        {kernel && (
          <div className="mt-4 grid gap-4 md:grid-cols-2">
            <div className="space-y-1.5">
              {TRAITS.map((t) => (
                <TraitBar key={t} label={t} value={kernel.baseline_traits?.[t] ?? 0} />
              ))}
            </div>
            <div className="min-w-0 space-y-3 text-sm text-gray-300">
              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wide text-gray-500">
                  Behavioural tendencies
                </h3>
                <div className="mt-1 flex flex-wrap gap-1.5">
                  {(kernel.behavioral_tendencies || []).map((t: string) => (
                    <span key={t} className="rounded bg-graphite-700 px-2 py-0.5 text-xs">{t}</span>
                  ))}
                </div>
              </div>
              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wide text-gray-500">
                  Social preferences
                </h3>
                <ul className="mt-1 space-y-0.5 text-xs text-gray-400">
                  {Object.entries(kernel.social_preferences || {}).map(([k, v]) => (
                    <li key={k} className="break-words">
                      {k.replace(/_/g, ' ')}: <span className="text-gray-200">{String(v)}</span>
                    </li>
                  ))}
                </ul>
              </div>
              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wide text-gray-500">
                  Emotional characteristics
                </h3>
                <div className="mt-1 space-y-1.5">
                  {['reactivity', 'recovery', 'attachment'].map((k) => (
                    <TraitBar
                      key={k}
                      label={k}
                      value={kernel.emotional_characteristics?.[k] ?? 0}
                    />
                  ))}
                </div>
              </div>
            </div>
          </div>
        )}
        {profile?.note && (
          <p className="mt-3 break-words text-xs text-gray-500">{String(profile.note)}</p>
        )}
      </Section>

      <Section title={`Evidence records (${evidence.length})`}>
        {evidence.length === 0 && (
          <p className="text-sm text-gray-500">No evidence records loaded.</p>
        )}
        <ul className="space-y-2">
          {evidence.map((r) => (
            <li key={r.id} className="rounded border border-graphite-700 bg-graphite-900 p-3">
              <p className="break-words text-sm text-gray-200">{String(r.observation)}</p>
              <p className="mt-1 break-words text-xs text-gray-500">
                trait: <span className="capitalize text-gray-300">{String(r.trait)}</span>
                {' · '}source: {String(r.source_type)} — {String(r.source)}
                {' · '}confidence {Number(r.confidence).toFixed(2)}
                {' · '}scope: {String(r.scope)}
                {r.species_generalization === false ? ' · not species-generalized' : ''}
              </p>
              {r.provenance && (
                <p className="mt-0.5 break-all text-xs text-gray-600">{String(r.provenance)}</p>
              )}
            </li>
          ))}
        </ul>
      </Section>

      <Section title="Generate individuals">
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-xs text-gray-400">Seed
            <input
              type="number" value={seed}
              onChange={(e) => setSeed(Number(e.target.value))}
              className="ml-2 w-24 rounded bg-graphite-700 px-2 py-1.5 text-sm text-gray-200"
            />
          </label>
          <label className="text-xs text-gray-400">Count
            <input
              type="number" min={1} max={20} value={count}
              onChange={(e) => setCount(Math.max(1, Math.min(20, Number(e.target.value) || 1)))}
              className="ml-2 w-20 rounded bg-graphite-700 px-2 py-1.5 text-sm text-gray-200"
            />
          </label>
          <button
            onClick={generate}
            disabled={busy !== ''}
            className="rounded bg-forest-500 px-4 py-1.5 text-sm font-semibold text-white disabled:opacity-50"
          >
            {busy === 'generate' ? 'Generating…' : `Generate ${count} ${species}`}
          </button>
          <span className="text-xs text-gray-500">
            Deterministic: same species + seed + index reproduces the same individual.
          </span>
        </div>

        {individuals.length > 0 && (
          <>
            <div className="mt-4 flex flex-wrap items-end gap-3">
              <label className="text-xs text-gray-400">
                Encounter threat {threat.toFixed(2)}
                <input
                  type="range" min={0} max={1} step={0.05} value={threat}
                  onChange={(e) => setThreat(Number(e.target.value))}
                  className="ml-2 align-middle"
                />
              </label>
              <label className="text-xs text-gray-400">
                Novelty {novelty.toFixed(2)}
                <input
                  type="range" min={0} max={1} step={0.05} value={novelty}
                  onChange={(e) => setNovelty(Number(e.target.value))}
                  className="ml-2 align-middle"
                />
              </label>
              <label className="text-xs text-gray-400">
                <input
                  type="checkbox" checked={recordOutcome}
                  onChange={(e) => setRecordOutcome(e.target.checked)}
                  className="mr-1 align-middle"
                />
                Record positive outcome (experience learning)
              </label>
              <button
                onClick={runEncounters}
                disabled={busy !== ''}
                className="rounded bg-electric-500 px-4 py-1.5 text-sm font-semibold text-white disabled:opacity-50"
              >
                {busy === 'encounter'
                  ? 'Running encounter…'
                  : 'Present identical unfamiliar-organism encounter to all'}
              </button>
            </div>

            <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {individuals.map((ind, i) => {
                const enc = encounters[ind.individual_id]
                return (
                  <article
                    key={ind.individual_id}
                    className="min-w-0 rounded border border-graphite-700 bg-graphite-900 p-3"
                  >
                    <h3 className="break-words text-sm font-semibold capitalize text-gray-200">
                      {species} #{i}
                      <span className="ml-2 break-all text-xs font-normal text-gray-500">
                        {String(ind.individual_id)}
                      </span>
                    </h3>
                    <div className="mt-2 space-y-1">
                      {TRAITS.map((t) => (
                        <TraitBar key={t} label={t} value={ind.traits?.[t] ?? 0} />
                      ))}
                    </div>
                    <p className="mt-2 break-words text-xs text-gray-400">
                      approach tendency{' '}
                      {Number(ind.disposition?.approach_tendency ?? 0).toFixed(3)}
                      {' · '}mood: {topMood(ind)}
                    </p>
                    {enc && (
                      <div className="mt-2 rounded bg-graphite-700 p-2">
                        <p className="text-sm font-semibold capitalize text-electric-400">
                          {String(enc.response).replace(/_/g, ' ')}
                        </p>
                        <p className="mt-0.5 break-words text-xs text-gray-400">
                          mood after: {topMood(enc.individual || ind)}
                        </p>
                        {enc.experience && (
                          <p className="mt-0.5 break-words text-xs text-gray-400">
                            experience recorded (valence{' '}
                            {Number(enc.experience.outcome_valence).toFixed(2)}); disposition
                            updated, traits unchanged:{' '}
                            {String(enc.experience.traits_unchanged)}
                          </p>
                        )}
                      </div>
                    )}
                  </article>
                )
              })}
            </div>
          </>
        )}
      </Section>

      <Section title="Contextual interpretation">
        <p className="mb-3 text-sm text-gray-400">
          Hosted inference is an occasional interpreter, never a per-tick decision-maker.
          With no provider configured the backend returns a clearly labelled local fallback.
          {individuals[0]
            ? ' The first generated individual is included as context.'
            : ' Generate individuals above to include one as context.'}
        </p>
        <textarea
          value={context}
          onChange={(e) => setContext(e.target.value)}
          rows={3}
          className="w-full min-w-0 rounded bg-graphite-700 px-2 py-1.5 text-sm text-gray-200"
        />
        <button
          onClick={interpret}
          disabled={busy !== '' || !context.trim()}
          className="mt-3 rounded bg-forest-500 px-4 py-1.5 text-sm font-semibold text-white disabled:opacity-50"
        >
          {busy === 'interpret' ? 'Interpreting…' : `Interpret for ${species}`}
        </button>

        {interpretation && (
          <div className="mt-4 rounded border border-graphite-700 bg-graphite-900 p-3">
            <p
              className={`inline-block rounded px-2 py-0.5 text-xs font-semibold ${
                interpretation.source === 'local_fallback'
                  ? 'bg-amber-900 text-amber-100'
                  : 'bg-forest-500 text-white'
              }`}
            >
              {String(interpretation.label || interpretation.source || 'interpretation')}
            </p>
            <p className="mt-2 break-words text-sm text-gray-200">
              {String(interpretation.interpretation || '')}
            </p>
            <p className="mt-2 break-words text-xs text-gray-400">
              suggested response:{' '}
              <span className="capitalize text-gray-200">
                {String(interpretation.suggested_response || '').replace(/_/g, ' ')}
              </span>
              {' · '}confidence {Number(interpretation.confidence ?? 0).toFixed(2)}
              {interpretation.provider
                ? ` · provider ${String(interpretation.provider)}`
                : ''}
              {interpretation.model ? ` · model ${String(interpretation.model)}` : ''}
              {Array.isArray(interpretation.rationale_traits) &&
              interpretation.rationale_traits.length
                ? ` · rationale traits: ${interpretation.rationale_traits.join(', ')}`
                : ''}
            </p>
            {interpretation.fallback_reason && (
              <p className="mt-1 break-words text-xs text-gray-500">
                Fallback reason: {String(interpretation.fallback_reason)}
              </p>
            )}
          </div>
        )}
      </Section>
    </div>
  )
}
