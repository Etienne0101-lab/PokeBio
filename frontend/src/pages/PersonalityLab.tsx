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
import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api'
import SpeciesPicker from '../components/SpeciesPicker'
import LazyOrganism3DViewer from '../components/LazyOrganism3DViewer'
import { GEN1_SPECIES, normalizeSpeciesList } from '../lib/species'
import { fmtVal } from '../components/organismUi'
import { ChronotypeBadge, SleepStateBadge } from '../components/daynight/badges'
import { DayNightClock } from '../components/daynight/DayNightClock'
import {
  parseChronotype, parseSleepState, previewSleepState, useDayNight,
} from '../lib/daynight'
import {
  ORIGIN_LABEL, extractLedger, formatConflictValue, formatLedgerVersion,
  normalizeMergeSummary, traitOrigin,
  type MergeSummary, type TraitConflict, type ConflictOption,
} from '../lib/traitLedger'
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

function OriginBadge({ trait }: { trait: AnyObj }) {
  const origin = traitOrigin(trait)
  if (!origin) return null
  const cls = origin === 'merged'
    ? 'bg-electric-500 text-white'
    : origin === 'world'
      ? 'bg-forest-500 text-white'
      : 'bg-graphite-600 text-gray-200'
  return (
    <span
      className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${cls}`}
      title={origin === 'api'
        ? 'Proposed through the API (inference or explicit acceptance)'
        : origin === 'world'
          ? 'Crystallized inside the simulated world (experience, social learning, heredity)'
          : 'Present in both vocabularies; reconciled by the governed ledger merge'}
    >
      {ORIGIN_LABEL[origin]}
    </span>
  )
}

function MergeSummaryLine({ summary }: { summary: MergeSummary }) {
  const version = formatLedgerVersion(summary.version)
  const parts: string[] = []
  if (summary.mergedTraits != null) {
    parts.push(`${summary.mergedTraits} trait${summary.mergedTraits === 1 ? '' : 's'} merged`)
  }
  if (summary.conflictCount != null) {
    parts.push(`${summary.conflictCount} conflict${summary.conflictCount === 1 ? '' : 's'}`)
  }
  if (version) parts.push(`ledger ${version}`)
  if (summary.at) parts.push(summary.at)
  if (!parts.length) return null
  return (
    <span className="break-words">
      {parts.join(' · ')}
      {summary.mergedNames.length > 0 && (
        <span className="text-gray-500"> ({summary.mergedNames.join(', ')})</span>
      )}
    </span>
  )
}

// Backend error bodies are {detail: "..."}; api.ts throws the raw
// body text. Surface the detail, not the JSON wrapper.
function errorDetail(e: unknown): string {
  const msg = String(e)
  const m = msg.match(/\{.*\}/s)
  if (m) {
    try {
      const detail = JSON.parse(m[0])?.detail
      if (typeof detail === 'string') return detail
    } catch { /* keep raw message */ }
  }
  return msg
}

// The backend's pending conflicts carry {trait, field, base, a, b,
// resolution, governance}; lib/traitLedger only recognises named
// sides (api/world/…), so a/b options would render as "not reported"
// and resolution would be a dead control. Fill options from a/b here.
function withConflictOptions(conflicts: TraitConflict[]): TraitConflict[] {
  return conflicts.map((c) => {
    if (c.options.length) return c
    const raw = c.raw as AnyObj
    const options: ConflictOption[] = []
    if ('a' in raw) options.push({ value: raw.a, source: 'side A (canonical ledger)' })
    if ('b' in raw) options.push({ value: raw.b, source: 'side B (submitted registry)' })
    return { ...c, options }
  })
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
  const [infoLoaded, setInfoLoaded] = useState(false)
  const [registry, setRegistry] = useState<AnyObj | null>(null)
  const [registryError, setRegistryError] = useState<string | null>(null)
  const [mergeSummary, setMergeSummary] = useState<MergeSummary | null>(null)
  const [mergeNotice, setMergeNotice] = useState<string | null>(null)
  const [mergeUnavailable, setMergeUnavailable] = useState(false)
  const [resolveUnavailable, setResolveUnavailable] = useState(false)
  const [profileLoading, setProfileLoading] = useState(true)
  const [profileError, setProfileError] = useState<string | null>(null)
  const [chronotypeInfo, setChronotypeInfo] = useState<AnyObj | null>(null)

  useEffect(() => {
    api.personalityInfo()
      .then((d: AnyObj) => setInfo(d))
      .catch(() => { /* picker falls back to the Gen 1 dex list, labelled */ })
      .finally(() => setInfoLoaded(true))
  }, [])

  const loadRegistry = useCallback(() => {
    api.personalityTraits()
      .then((d: AnyObj) => { setRegistry(d); setRegistryError(null) })
      .catch((e) => setRegistryError(errorDetail(e)))
  }, [])
  useEffect(() => { loadRegistry() }, [loadRegistry])

  async function acceptTrait(name: string) {
    setBusy(`accept:${name}`); setError(null)
    try {
      await api.personalityAcceptTrait(name)
      loadRegistry()
    } catch (e) { setError(errorDetail(e)) } finally { setBusy('') }
  }

  // Governed merge: reconciles the API registry with the sim-world
  // registry into the canonical trait ledger. Conflicts come back
  // pending for explicit resolution — the UI never auto-resolves.
  async function runMerge() {
    setBusy('merge'); setMergeNotice(null)
    try {
      const res = await api.personalityMergeTraits()
      const summary = normalizeMergeSummary(res)
      const mergeHash = (res as AnyObj)?.ledger_version?.content_hash
      setMergeSummary(summary && mergeHash && summary.version && !summary.version.hash
        ? { ...summary, version: { ...summary.version, hash: String(mergeHash) } }
        : summary)
      setMergeNotice('Governed merge complete. Registry refreshed below.')
      loadRegistry()
    } catch (e) {
      const msg = String(e)
      if (/\b(404|405|409)\b/.test(msg)) {
        setMergeUnavailable(true)
        setMergeNotice(
          'Governed merge unavailable on this backend — ' +
          `${errorDetail(e)} Nothing was changed.`)
      } else {
        setMergeNotice(`Merge failed: ${errorDetail(e)}`)
      }
    } finally { setBusy('') }
  }

  async function resolveConflict(conflict: TraitConflict, option: ConflictOption) {
    setBusy(`resolve:${conflict.key}`); setMergeNotice(null)
    try {
      await api.personalityResolveTraitConflict({
        trait: conflict.trait,
        field: conflict.field,
        ...(conflict.id ? { conflict_id: conflict.id } : {}),
        chosen_value: option.value,
        reason: 'explicit resolution via Personality Lab',
      })
      setMergeNotice(
        `Conflict on ${conflict.trait.replace(/_/g, ' ')} (${conflict.field}) ` +
        'resolved explicitly. Registry refreshed below.')
      loadRegistry()
    } catch (e) {
      const msg = String(e)
      if (/\b(404|405|409)\b/.test(msg)) {
        setResolveUnavailable(true)
        setMergeNotice(
          'Conflict resolution unavailable on this backend — ' +
          `${errorDetail(e)} Conflicts are shown read-only; nothing was auto-resolved.`)
      } else {
        setMergeNotice(`Resolution failed: ${errorDetail(e)}`)
      }
    } finally { setBusy('') }
  }

  useEffect(() => {
    let cancelled = false
    setProfile(null)
    setProfileLoading(true)
    setProfileError(null)
    setChronotypeInfo(null)
    setIndividuals([])
    setEncounters({})
    setInterpretation(null)
    api.personalitySpecies(species)
      .then((d) => { if (!cancelled) setProfile(d) })
      .catch((e) => {
        if (!cancelled) setProfileError(`Could not load ${species} profile: ${errorDetail(e)}`)
      })
      .finally(() => { if (!cancelled) setProfileLoading(false) })
    const base = import.meta.env.VITE_API_BASE || '/api/v1'
    fetch(`${base}/personality/chronotypes/${encodeURIComponent(species)}`)
      .then(async (r) => { if (r.ok && !cancelled) setChronotypeInfo(await r.json()) })
      .catch(() => { /* badge simply absent offline */ })
    return () => { cancelled = true }
  }, [species])

  async function generate() {
    setBusy('generate'); setError(null); setEncounters({})
    try {
      const res = await api.personalityGenerate(species, seed, count)
      setIndividuals(res.individuals || [])
    } catch (e) { setError(errorDetail(e)) } finally { setBusy('') }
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
        // Publish incrementally so a mid-loop failure keeps the
        // encounters that already completed.
        setEncounters({ ...results })
        setIndividuals([...updated, ...individuals.slice(updated.length)])
      }
    } catch (e) { setError(errorDetail(e)) } finally { setBusy('') }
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
      loadRegistry()
    } catch (e) { setError(errorDetail(e)) } finally { setBusy('') }
  }

  const apiSpecies = normalizeSpeciesList(info?.species)
  const speciesList = apiSpecies.length ? apiSpecies : GEN1_SPECIES
  const kernel: AnyObj | null = profile?.kernel || null
  const speciesChronotype = parseChronotype(
    chronotypeInfo?.chronotype ?? profile?.chronotype ?? kernel?.chronotype)
  const chronotypeProvenance: string | null =
    chronotypeInfo
      ? `${String(chronotypeInfo.provenance ?? 'backend')}` +
        (chronotypeInfo.rationale ? ` — ${String(chronotypeInfo.rationale)}` : '')
      : profile?.chronotype_provenance ?? kernel?.chronotype_provenance ?? null
  const displayedDayNight = useDayNight((s) => s.displayed)
  const evidence: AnyObj[] = profile?.evidence || []
  const providers: AnyObj[] = info?.providers || []

  return (
    <div className="space-y-6 p-4 sm:p-6">
      <header>
        <h1 className="text-2xl font-bold text-forest-300">Personality Lab</h1>
        <p className="text-sm text-gray-400">
          PPIL 1.1 — Personality Intelligence Layer (adaptive & hereditary behaviour). Each Pokémon is an individual organism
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
        <div className="mt-3">
          <DayNightClock compact />
        </div>
      </header>

      <LazyOrganism3DViewer species={species} onSpeciesChange={setSpecies} compact />
      <Section title="Species personality kernel">
        <div className="grid gap-3 sm:grid-cols-[minmax(0,20rem)_1fr] sm:items-start">
          <div className="min-w-0">
            <SpeciesPicker species={speciesList} value={species} onChange={setSpecies} />
            <p className="mt-1 break-words text-xs text-gray-500">
              {apiSpecies.length
                ? `${speciesList.length} species with personality kernels, from the backend.`
                : infoLoaded
                  ? 'Backend unreachable — showing the original 151 from the local dex map; kernels will load when the backend is back.'
                  : 'Loading species list…'}
            </p>
          </div>
          {kernel && (
            <span className="text-xs text-gray-500">
              confidence {Number(kernel.confidence).toFixed(2)} · evidence coverage{' '}
              {Number(kernel.evidence_coverage).toFixed(2)} · trait SD{' '}
              {Number(kernel.trait_sd).toFixed(2)} · {evidence.length} evidence records
            </span>
          )}
          {speciesChronotype && (
            <span className="flex flex-wrap items-center gap-1.5">
              <ChronotypeBadge chronotype={speciesChronotype} provenance={chronotypeProvenance} />
              <SleepStateBadge
                sleepState={previewSleepState(speciesChronotype, displayedDayNight)}
                preview
              />
              {chronotypeProvenance && (
                <span className="break-words text-xs text-gray-500">{chronotypeProvenance}</span>
              )}
            </span>
          )}
        </div>

        {!kernel && profileLoading && <p className="mt-3 text-sm text-gray-500">Loading kernel…</p>}
        {!kernel && !profileLoading && (
          <p className="mt-3 break-words text-sm text-red-400">
            {profileError ?? `No personality kernel returned for ${species}.`}
          </p>
        )}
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
          <p className="text-sm text-gray-500">
            {profileLoading ? 'Loading evidence records…'
              : profileError ? 'Evidence unavailable — profile failed to load.'
              : `No evidence records for ${species}.`}
          </p>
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
                    {(() => {
                      const indChronotype = parseChronotype(ind.chronotype) ?? speciesChronotype
                      const indSleep = parseSleepState(ind.sleep_state)
                      if (!indChronotype && !indSleep) return null
                      return (
                        <div className="mt-1.5 flex flex-wrap gap-1.5">
                          {indChronotype && (
                            <ChronotypeBadge chronotype={indChronotype} provenance={chronotypeProvenance} />
                          )}
                          {indSleep ? (
                            <SleepStateBadge sleepState={indSleep} />
                          ) : indChronotype ? (
                            <SleepStateBadge
                              sleepState={previewSleepState(indChronotype, displayedDayNight)}
                              preview
                            />
                          ) : null}
                        </div>
                      )
                    })()}
                    <div className="mt-2 space-y-1">
                      {TRAITS.map((t) => (
                        <TraitBar key={t} label={t} value={ind.traits?.[t] ?? 0} />
                      ))}
                    </div>
                    {ind.emergent_traits && Object.keys(ind.emergent_traits).length > 0 && (
                      <div className="mt-2 space-y-1">
                        <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">
                          Emergent traits (adaptive, governed — not canon)
                        </p>
                        {Object.entries(ind.emergent_traits).map(([t, v]) => (
                          <TraitBar key={t} label={t.replace(/_/g, ' ')} value={Number(v)} />
                        ))}
                      </div>
                    )}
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
                            updated, core traits unchanged:{' '}
                            {String(enc.experience.traits_unchanged)}
                            {enc.experience.adaptation
                              ? ` · adaptation pressure: ${fmtVal(enc.experience.adaptation.pressure)}` +
                                (Array.isArray(enc.experience.adaptation.crystallized) &&
                                 enc.experience.adaptation.crystallized.length
                                  ? ` · crystallized: ${enc.experience.adaptation.crystallized
                                      .map((c: AnyObj) => String(c.label ?? c.trait ?? c.name ?? 'trait')).join(', ')}`
                                  : '')
                              : ''}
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
            {Array.isArray(interpretation.emergent_candidates) &&
              interpretation.emergent_candidates.length > 0 && (
              <div className="mt-2 rounded bg-graphite-700 p-2">
                <p className="text-xs font-semibold uppercase tracking-wide text-gray-400">
                  Emergent trait candidates recorded
                </p>
                <ul className="mt-1 space-y-1 text-xs text-gray-300">
                  {interpretation.emergent_candidates.map((c: AnyObj) => (
                    <li key={String(c.name)} className="break-words">
                      <span className="capitalize">{String(c.name).replace(/_/g, ' ')}</span>
                      {' — recorded as candidate trait (status: '}{String(c.status)}
                      {', evidence '}{String(c.evidence_count)}
                      {c.locus_link ? `, locus link ${String(c.locus_link)}` : ''}
                      {'). Governed model parameter, not canon; see the trait registry below.'}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {interpretation.fallback_reason && (
              <p className="mt-1 break-words text-xs text-gray-500">
                Fallback reason: {String(interpretation.fallback_reason)}
              </p>
            )}
          </div>
        )}
      </Section>

      <Section title="Trait registry — open but governed (PPIL 1.1)">
        <p className="mb-3 break-words text-sm text-gray-400">
          The 9 core traits are accepted and immutable. New behavioural labels proposed by
          inference, crystallized from experience, transmitted socially, or arising by
          mutation are recorded as <strong>candidates</strong> with provenance and an
          evidence count — never silently discarded, never silently canonized. A candidate
          is promoted to <strong>accepted</strong> at the evidence threshold
          {registry?.promotion_threshold ? ` (${String(registry.promotion_threshold)})` : ''}
          {' '}or by explicit acceptance below. Emergent traits are governed model
          parameters, not canon; accepted ones can be expressed, inherited, and spread socially.
        </p>
        {(() => {
          const rawLedger = extractLedger(registry)
          const contentHash = (registry?.ledger_version as AnyObj | undefined)?.content_hash
          const ledger = {
            ...rawLedger,
            version: rawLedger.version
              ? { ...rawLedger.version, hash: rawLedger.version.hash ?? (contentHash ? String(contentHash) : null) }
              : rawLedger.version,
            conflicts: withConflictOptions(rawLedger.conflicts),
          }
          const shownMerge = mergeSummary ?? ledger.lastMerge
          const versionText = formatLedgerVersion(mergeSummary?.version ?? ledger.version)
          return (
            <div className="mb-3 space-y-3">
              {(ledger.reported || mergeSummary) && (
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded border border-graphite-700 bg-graphite-900 px-3 py-2 text-xs text-gray-300">
                  <span className="font-semibold uppercase tracking-wide text-gray-500">
                    Trait ledger
                  </span>
                  {versionText
                    ? <span>version {versionText}</span>
                    : <span className="text-gray-500">version not reported</span>}
                  <span className={ledger.conflicts.length ? 'text-amber-300' : 'text-gray-400'}>
                    {ledger.conflicts.length} pending conflict{ledger.conflicts.length === 1 ? '' : 's'}
                  </span>
                  {shownMerge && (
                    <span className="min-w-0 break-words text-gray-400">
                      last merge: <MergeSummaryLine summary={shownMerge} />
                    </span>
                  )}
                </div>
              )}
              <div className="flex flex-wrap items-center gap-2">
                <button
                  onClick={runMerge}
                  disabled={busy !== '' || mergeUnavailable || Boolean(registryError)}
                  className="rounded bg-electric-500 px-3 py-1.5 text-sm font-semibold text-white disabled:opacity-50"
                  title="Reconcile the API registry and the sim-world registry into the canonical trait ledger. Conflicts stay pending for explicit resolution."
                >
                  {busy === 'merge'
                    ? 'Merging…'
                    : mergeUnavailable
                      ? 'Governed merge unavailable on this backend'
                      : 'Run governed merge'}
                </button>
                <button
                  onClick={loadRegistry}
                  className="rounded bg-graphite-600 px-3 py-1.5 text-sm text-gray-200 hover:bg-graphite-500"
                >
                  Refresh registry
                </button>
                {registry && !ledger.reported && !mergeUnavailable && (
                  <span className="min-w-0 break-words text-xs text-gray-500">
                    This backend has not reported a ledger version yet; the merge
                    may be unavailable until the ledger is deployed.
                  </span>
                )}
              </div>
              {mergeNotice && (
                <p className="break-words rounded bg-graphite-900 px-3 py-2 text-xs text-gray-300">
                  {mergeNotice}
                  {mergeSummary && <> <MergeSummaryLine summary={mergeSummary} /></>}
                </p>
              )}
              {ledger.conflicts.length > 0 && (
                <div className="rounded border border-amber-900 bg-graphite-900 p-3">
                  <h3 className="text-xs font-semibold uppercase tracking-wide text-amber-300">
                    Pending merge conflicts ({ledger.conflicts.length})
                  </h3>
                  <p className="mt-1 break-words text-xs text-gray-400">
                    The API and sim-world vocabularies disagree on these fields.
                    Nothing is auto-resolved: pick the value to keep, or leave the
                    conflict pending.
                    {resolveUnavailable
                      ? ' Resolution endpoint unavailable on this backend — read-only.'
                      : ''}
                  </p>
                  <ul className="mt-2 space-y-2">
                    {ledger.conflicts.map((c) => (
                      <li key={c.key} className="min-w-0 rounded border border-graphite-700 bg-graphite-800 p-2">
                        <p className="break-words text-sm text-gray-200">
                          <span className="capitalize">{c.trait.replace(/_/g, ' ')}</span>
                          <span className="text-gray-500"> · {c.field}</span>
                        </p>
                        {(c.raw as AnyObj).governance ? (
                          <p className="mt-0.5 break-words text-xs text-gray-500">
                            {String((c.raw as AnyObj).governance)}
                            {'base' in (c.raw as AnyObj)
                              ? ` · base value kept: ${formatConflictValue((c.raw as AnyObj).base)}` : ''}
                          </p>
                        ) : null}
                        {c.options.length === 0 ? (
                          <p className="mt-1 break-words text-xs text-gray-500">
                            Competing values not reported by the backend.
                          </p>
                        ) : (
                          <ul className="mt-1.5 space-y-1.5">
                            {c.options.map((opt, i) => (
                              <li key={i} className="flex flex-wrap items-center gap-2 text-xs">
                                <span className="min-w-0 break-all rounded bg-graphite-700 px-2 py-1 text-gray-200">
                                  {formatConflictValue(opt.value)}
                                </span>
                                {opt.source && (
                                  <span className="text-gray-500">from {opt.source}</span>
                                )}
                                <button
                                  onClick={() => resolveConflict(c, opt)}
                                  disabled={busy !== '' || resolveUnavailable}
                                  className="rounded bg-forest-500 px-2 py-0.5 font-semibold text-white disabled:opacity-50"
                                >
                                  {busy === `resolve:${c.key}` ? 'Resolving…' : 'Keep this value'}
                                </button>
                              </li>
                            ))}
                          </ul>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              <details className="rounded border border-graphite-700 bg-graphite-900 px-3 py-2">
                <summary className="cursor-pointer text-xs font-semibold uppercase tracking-wide text-gray-400">
                  How determinism works here
                </summary>
                <p className="mt-2 break-words text-xs leading-relaxed text-gray-400">
                  A world is reproducible from three things together: its{' '}
                  <strong className="text-gray-300">seed</strong>, the{' '}
                  <strong className="text-gray-300">trait-ledger version</strong>{' '}
                  (sequence + hash above) it ran against, and the{' '}
                  <strong className="text-gray-300">inference event log</strong>{' '}
                  of generative interpretations applied along the way. Each
                  simulation run works on a snapshot of the ledger; governed
                  merges between the API and sim-world vocabularies apply only
                  at run boundaries, so a run never sees its trait vocabulary
                  change mid-flight. Conflicts stay pending until explicitly
                  resolved — the merge records them, it does not silently pick
                  a winner.
                </p>
              </details>
            </div>
          )
        })()}
        {registryError && (
          <p className="mt-2 break-words text-sm text-red-400">
            Trait registry unavailable (backend unreachable?): {registryError}
          </p>
        )}
        {!registry && !registryError && (
          <p className="mt-2 text-sm text-gray-500">Loading trait registry…</p>
        )}
        {registry && (() => {
          const traits: AnyObj[] = Array.isArray(registry.traits) ? registry.traits : []
          const core = traits.filter((t) => t.kind === 'core')
          const emergent = traits.filter((t) => t.kind !== 'core')
          const renderTrait = (t: AnyObj) => (
            <li key={String(t.name)} className="min-w-0 rounded border border-graphite-700 bg-graphite-900 p-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="break-words text-sm font-semibold capitalize text-gray-200">
                  {String(t.name).replace(/_/g, ' ')}
                </span>
                <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                  t.status === 'accepted' ? 'bg-forest-500 text-white' : 'bg-amber-900 text-amber-100'}`}>
                  {String(t.status)}
                </span>
                <span className="rounded bg-graphite-700 px-1.5 py-0.5 text-[10px] text-gray-300">
                  {String(t.kind)}
                </span>
                <OriginBadge trait={t} />
                {t.locus_link && (
                  <span className="rounded bg-graphite-700 px-1.5 py-0.5 text-[10px] text-gray-300">
                    locus {String(t.locus_link)}
                  </span>
                )}
                <span className="text-xs text-gray-500">evidence {String(t.evidence_count ?? 0)}</span>
                {t.kind !== 'core' && t.status !== 'accepted' && (
                  <button
                    onClick={() => acceptTrait(String(t.name))}
                    disabled={busy !== ''}
                    className="rounded bg-forest-500 px-2 py-0.5 text-xs font-semibold text-white disabled:opacity-50"
                  >
                    {busy === `accept:${String(t.name)}` ? 'Accepting…' : 'Accept trait'}
                  </button>
                )}
              </div>
              {t.description ? (
                <p className="mt-1 break-words text-xs text-gray-400">{String(t.description)}</p>
              ) : null}
              <p className="mt-1 break-words text-xs text-gray-500">
                heritable: {String(Boolean(t.heritable))}
                {Array.isArray(t.species_scope) && t.species_scope.length
                  ? ` · species scope: ${t.species_scope.join(', ')}`
                  : ' · species scope: general'}
                {t.provenance?.source ? ` · source: ${String(t.provenance.source)}` : ''}
                {t.provenance?.first_seen ? ` · first seen: ${String(t.provenance.first_seen)}` : ''}
                {t.promotion_reason ? ` · promotion: ${String(t.promotion_reason)}` : ''}
              </p>
            </li>
          )
          return (
            <div className="mt-3 space-y-4">
              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wide text-gray-500">
                  Core traits ({core.length})
                </h3>
                <ul className="mt-2 grid gap-2 sm:grid-cols-2">{core.map(renderTrait)}</ul>
              </div>
              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wide text-gray-500">
                  Emergent traits ({emergent.length})
                </h3>
                {emergent.length === 0 ? (
                  <p className="mt-2 break-words text-sm text-gray-500">
                    No emergent traits yet — the registry holds only the 9 core traits.
                    Candidates appear here when inference proposes a new label, experience
                    crystallizes one, or heredity mutates one.
                  </p>
                ) : (
                  <ul className="mt-2 grid gap-2 sm:grid-cols-2">{emergent.map(renderTrait)}</ul>
                )}
              </div>
            </div>
          )
        })()}
      </Section>
    </div>
  )
}
