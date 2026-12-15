// Communication Observatory + Social Intelligence Explorer (OSIA-6).
//
// Live PUCP communication feed with observer / semantic /
// natural-language display modes, signal inspection, learned
// conventions, and the relationship network + organism inspector.
// Everything is read-only and defensive: endpoints that are absent
// or empty render honest empty states — events are never fabricated.
// Natural-language lines are explanatory interpretations of
// structured semantic events, not literal speech.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../lib/api'
import NetworkGraph from '../components/observatory/NetworkGraph'
import MotionQualityPanel from '../components/observatory/MotionQualityPanel'
import ParamEvolutionPanel from '../components/observatory/ParamEvolutionPanel'
import RsiProposalsPanel from '../components/observatory/RsiProposalsPanel'
import OrganismInspector from '../components/observatory/OrganismInspector'
import {
  normalizeCommEvents, normalizeConventions, normalizeGroups,
  normalizeNetwork, normalizeOrganismSocial, organismLabel, pretty,
  translateEvent,
  type CommEvent, type Convention, type NetworkEdge, type NetworkNode,
  type OrganismSocial, type SocialGroup,
} from '../lib/social'

type Mode = 'observer' | 'semantic' | 'natural'
type Tab = 'feed' | 'explorer'

const POLL_MS = 20000

/** Poll fn while mounted + tab visible; keeps last good data on error.
 *  `enabled=false` pauses polling entirely (inactive Observatory tab
 *  must not keep fetching the large network/roster payloads on a
 *  phone); flipping back to true refreshes immediately. */
function usePolled<T>(fn: () => Promise<T>, intervalMs = POLL_MS, enabled = true) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null)
  const fnRef = useRef(fn)
  fnRef.current = fn
  const refresh = useCallback(async () => {
    try {
      const result = await fnRef.current()
      setData(result)
      setError(null)
      setUpdatedAt(new Date())
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    }
  }, [])
  useEffect(() => {
    if (!enabled) return
    void refresh()
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') void refresh()
    }, intervalMs)
    const onVisible = () => {
      if (document.visibilityState === 'visible') void refresh()
    }
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [refresh, intervalMs, enabled])
  return { data, error, updatedAt, refresh }
}

function Section({ title, children, right }: {
  title: string
  children: React.ReactNode
  right?: React.ReactNode
}) {
  return (
    <section className="rounded border border-graphite-700 bg-graphite-800 p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-semibold text-forest-300">{title}</h2>
        {right}
      </div>
      {children}
    </section>
  )
}

function ConfidenceBar({ value }: { value: number }) {
  const v = Math.max(0, Math.min(1, value))
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-gray-400">
      <span className="h-1.5 w-16 overflow-hidden rounded bg-graphite-700">
        <span className="block h-full bg-electric-400" style={{ width: `${v * 100}%` }} />
      </span>
      confidence {v.toFixed(2)}
    </span>
  )
}

function Chips({ items }: { items: (string | false | undefined)[] }) {
  const shown = items.filter(Boolean) as string[]
  if (shown.length === 0) return null
  return (
    <span className="flex flex-wrap gap-1">
      {shown.map((c) => (
        <span key={c} className="rounded bg-graphite-700 px-1.5 py-0.5 text-[11px] capitalize text-gray-300">
          {pretty(c)}
        </span>
      ))}
    </span>
  )
}

function EventCard({ ev, mode, expanded, onToggle, onInspect }: {
  ev: CommEvent
  mode: Mode
  expanded: boolean
  onToggle: () => void
  onInspect: (id: string) => void
}) {
  const sender = organismLabel(ev.senderId, ev.senderSpecies)
  const receivers = ev.receivers.length > 0
    ? ev.receivers.map((r) => organismLabel(r, ev.receiverSpecies)).join(', ')
    : 'nearby organisms'
  const topEmotions = Object.entries(ev.emotionalContext)
    .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1])).slice(0, 3)
  return (
    <li className="rounded border border-graphite-700 bg-graphite-900 p-3">
      <button type="button" onClick={onToggle} className="w-full text-left"
        aria-expanded={expanded}>
        <div className="flex flex-wrap items-baseline gap-x-2 text-sm">
          <span className="font-semibold text-electric-300">{sender}</span>
          <span className="text-gray-500">→</span>
          <span className="font-medium text-gray-200">{receivers}</span>
          {ev.tick !== undefined && (
            <span className="ml-auto text-xs text-gray-500">tick {ev.tick}</span>
          )}
        </div>

        {mode === 'natural' && (
          <p className="mt-1 text-sm italic text-gray-100">“{translateEvent(ev)}”</p>
        )}
        {mode === 'semantic' && (
          <p className="mt-1 text-sm text-gray-200">
            {pretty(ev.intentPrimary ?? ev.meaning ?? 'signal')}
            {ev.intentSecondary && <span className="text-gray-400"> + {pretty(ev.intentSecondary)}</span>}
            {ev.target && <span className="text-gray-400"> · target {pretty(ev.target)}</span>}
            {ev.urgency !== undefined && (
              <span className="text-gray-400"> · urgency {ev.urgency.toFixed(2)}</span>
            )}
          </p>
        )}
        {mode === 'observer' && (
          <p className="mt-1 text-sm text-gray-300">
            Signal: {ev.modalities.length > 0 ? ev.modalities.map(pretty).join(' + ') : 'unspecified modality'}
            {ev.signalId && <span className="text-gray-500"> ({ev.signalId})</span>}
            {ev.meaning && (
              <span className="block text-gray-400">
                Probable meaning: {pretty(ev.meaning)}
              </span>
            )}
          </p>
        )}

        <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1">
          {ev.recognized !== undefined && (
            <span className={`text-xs ${ev.recognized ? 'text-emerald-300' : 'text-amber-300'}`}>
              {ev.recognized ? 'Understood' : 'Not recognised'}
            </span>
          )}
          {ev.confidence !== undefined && <ConfidenceBar value={ev.confidence} />}
          {ev.responseBehavior && (
            <span className="text-xs text-gray-400">
              Response: {pretty(ev.responseBehavior)}
              {ev.responseSuccess !== undefined && (ev.responseSuccess ? ' ✓' : ' ✗')}
            </span>
          )}
          <Chips items={[
            ...topEmotions.map(([k, v]) => `${k} ${v.toFixed(2)}`),
            ev.relationshipContext,
          ]} />
        </div>
      </button>

      {expanded && (
        <div className="mt-3 space-y-2 border-t border-graphite-700 pt-3 text-sm">
          <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs sm:text-sm">
            <dt className="text-gray-500">Sender</dt>
            <dd className="break-all">{sender} <span className="text-gray-500">({ev.senderId})</span></dd>
            <dt className="text-gray-500">Receivers</dt>
            <dd className="break-all">{ev.receivers.join(', ') || 'broadcast / unspecified'}</dd>
            <dt className="text-gray-500">Signal</dt>
            <dd>{ev.modalities.map(pretty).join(', ') || '—'}{ev.signalId ? ` · ${ev.signalId}` : ''}</dd>
            <dt className="text-gray-500">Intent</dt>
            <dd>{pretty(ev.intentPrimary ?? '—')}
              {ev.intentSecondary && ` + ${pretty(ev.intentSecondary)}`}
              {ev.target && ` · target ${pretty(ev.target)}`}
              {ev.urgency !== undefined && ` · urgency ${ev.urgency.toFixed(2)}`}</dd>
            <dt className="text-gray-500">Interpretation</dt>
            <dd>{ev.meaning ? pretty(ev.meaning) : '—'}
              {ev.recognized !== undefined && (ev.recognized ? ' · recognised' : ' · not recognised')}
              {ev.confidence !== undefined && ` · confidence ${ev.confidence.toFixed(2)}`}</dd>
            <dt className="text-gray-500">Response</dt>
            <dd>{ev.responseBehavior ? pretty(ev.responseBehavior) : '—'}
              {ev.responseSuccess !== undefined && (ev.responseSuccess ? ' · succeeded' : ' · did not succeed')}</dd>
            {topEmotions.length > 0 && (
              <>
                <dt className="text-gray-500">Emotional context</dt>
                <dd>{Object.entries(ev.emotionalContext)
                  .map(([k, v]) => `${pretty(k)} ${v.toFixed(2)}`).join(' · ')}</dd>
              </>
            )}
          </dl>
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={() => onInspect(ev.senderId)}
              className="rounded bg-graphite-700 px-2 py-1 text-xs hover:bg-graphite-600">
              Inspect {sender}
            </button>
            {ev.receivers.slice(0, 3).map((r) => (
              <button key={r} type="button" onClick={() => onInspect(r)}
                className="rounded bg-graphite-700 px-2 py-1 text-xs hover:bg-graphite-600">
                Inspect {organismLabel(r)}
              </button>
            ))}
          </div>
          <details>
            <summary className="cursor-pointer text-xs text-gray-500">Raw event (JSON)</summary>
            <pre className="mt-1 max-h-64 overflow-auto whitespace-pre-wrap break-all rounded bg-black/40 p-2 text-[11px] text-gray-400">
              {JSON.stringify(ev.raw, null, 2)}
            </pre>
          </details>
        </div>
      )}
    </li>
  )
}

function ConventionsPanel({ conventions, error }: {
  conventions: Convention[] | null
  error: string | null
}) {
  return (
    <Section title="Learned conventions">
      {conventions === null && !error && <p className="text-sm text-gray-400">Loading…</p>}
      {error && conventions === null && (
        <p className="text-sm text-gray-400">
          Convention registry not available on this backend yet.
        </p>
      )}
      {conventions !== null && conventions.length === 0 && (
        <p className="text-sm text-gray-400">
          No shared conventions learned yet. Conventions emerge when a
          signal–meaning association is reinforced through successful
          interactions — they are learned, never pre-installed as a dictionary.
        </p>
      )}
      {conventions !== null && conventions.length > 0 && (
        <ul className="space-y-2">
          {conventions.map((c) => (
            <li key={c.id} className="rounded border border-graphite-700 bg-graphite-900 p-2 text-sm">
              <span className="font-medium">{c.signalId ?? c.id}</span>
              {c.meaning && <span className="text-gray-300"> → {pretty(c.meaning)}</span>}
              <span className="block text-xs text-gray-500">
                {c.species && `origin ${pretty(c.species)} · `}
                understood by {c.understoodBy.length}
                {c.understoodBy.length > 0 && `: ${c.understoodBy.slice(0, 6).map((u) => organismLabel(u)).join(', ')}${c.understoodBy.length > 6 ? '…' : ''}`}
                {c.strength !== undefined && ` · strength ${c.strength.toFixed(2)}`}
                {c.uses !== undefined && ` · ${c.uses} uses`}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Section>
  )
}

export default function Observatory() {
  const [params, setParams] = useSearchParams()
  const tab: Tab = params.get('tab') === 'explorer' ? 'explorer' : 'feed'
  const [mode, setMode] = useState<Mode>('natural')
  const [filter, setFilter] = useState('')
  const [expandedId, setExpandedId] = useState<string | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(params.get('organism'))
  const [profile, setProfile] = useState<OrganismSocial | null>(null)
  const [profileError, setProfileError] = useState<string | null>(null)
  const [profileLoading, setProfileLoading] = useState(false)

  const eventsQ = usePolled(useCallback(
    async () => normalizeCommEvents(await api.communicationEvents(100)), []),
    POLL_MS, tab === 'feed')
  const conventionsQ = usePolled(useCallback(
    async () => normalizeConventions(await api.communicationConventions()), []),
    60000, tab === 'feed')
  const networkQ = usePolled(useCallback(
    async () => normalizeNetwork(await api.socialNetwork()), []),
    30000, tab === 'explorer')
  const groupsQ = usePolled(useCallback(
    async () => normalizeGroups(await api.socialGroups()), []),
    60000, tab === 'explorer')
  // Persistent-world roster: lets the inspector work even before the
  // social network has edges (honest list of real individuals).
  const rosterQ = usePolled(useCallback(async () => {
    const snap = await api.getPersistentWorld()
    const agents = Array.isArray(snap?.agents) ? snap.agents : []
    return agents
      .filter((a: any) => a && typeof a.id === 'string')
      .map((a: any) => ({ id: a.id as string, species: a.species as string | undefined }))
  }, []), 60000, tab === 'explorer')

  const setTab = (t: Tab) => {
    const next = new URLSearchParams(params)
    if (t === 'explorer') next.set('tab', 'explorer'); else next.delete('tab')
    setParams(next, { replace: true })
  }

  const inspect = useCallback((id: string) => {
    setSelectedId(id)
    setProfileError(null)
    const next = new URLSearchParams(params)
    next.set('tab', 'explorer')
    next.set('organism', id)
    setParams(next, { replace: true })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params])

  useEffect(() => {
    if (!selectedId) { setProfile(null); return }
    let cancelled = false
    setProfileLoading(true)
    api.socialOrganism(selectedId)
      .then((payload) => {
        if (cancelled) return
        setProfile(normalizeOrganismSocial(payload, selectedId))
        setProfileError(null)
      })
      .catch((e) => {
        if (cancelled) return
        setProfile(null)
        setProfileError(e instanceof Error ? e.message : String(e))
      })
      .finally(() => { if (!cancelled) setProfileLoading(false) })
    return () => { cancelled = true }
  }, [selectedId])

  const events = eventsQ.data ?? []
  const filtered = useMemo(() => {
    const q = filter.trim().toLowerCase()
    if (!q) return events
    return events.filter((ev) => [
      ev.senderId, ev.senderSpecies, ...ev.receivers, ev.receiverSpecies,
      ev.intentPrimary, ev.meaning, ev.signalId,
    ].some((f) => f?.toLowerCase().includes(q)))
  }, [events, filter])

  const nodes: NetworkNode[] = networkQ.data?.nodes ?? []
  const edges: NetworkEdge[] = networkQ.data?.edges ?? []
  const groups: SocialGroup[] = groupsQ.data ?? []
  const roster = rosterQ.data ?? []
  const pickerOptions = useMemo(() => {
    const map = new Map<string, string | undefined>()
    for (const n of nodes) map.set(n.id, n.species)
    for (const a of roster) if (!map.has(a.id)) map.set(a.id, a.species)
    return [...map.entries()]
      .map(([id, species]) => ({ id, species }))
      .sort((a, b) => organismLabel(a.id, a.species).localeCompare(organismLabel(b.id, b.species)))
  }, [nodes, roster])

  const feedUnavailable = eventsQ.data === null && eventsQ.error !== null

  return (
    <div className="mx-auto max-w-6xl p-4 sm:p-6">
      <h1 className="text-2xl font-bold">Communication Observatory</h1>
      <p className="mt-1 max-w-3xl text-sm text-gray-400">
        Watch organisms communicate through the Universal Pokémon
        Communication Protocol — shared semantic intent expressed through
        species-specific signals, interpreted independently by receivers.
        Misunderstanding is possible; conventions are learned, not installed.
        {' '}<Link to="/worldforge" className="text-electric-300 hover:underline">Open the living habitat →</Link>
      </p>

      <div className="mt-4 flex flex-wrap gap-2" role="tablist" aria-label="Observatory views">
        {([['feed', 'Live communication feed'], ['explorer', 'Social Intelligence Explorer']] as [Tab, string][])
          .map(([t, label]) => (
            <button key={t} type="button" role="tab" aria-selected={tab === t}
              onClick={() => setTab(t)}
              className={`min-w-0 flex-1 rounded px-3 py-1.5 text-sm font-medium sm:flex-none ${
                tab === t ? 'bg-forest-600 text-white' : 'bg-graphite-700 text-gray-300 hover:bg-graphite-600'}`}>
              {label}
            </button>
          ))}
      </div>

      {tab === 'feed' && (
        <div className="mt-4 grid gap-4 lg:grid-cols-[1fr_340px]">
          <Section title="Live communication feed"
            right={eventsQ.updatedAt && (
              <span className="text-xs text-gray-500">
                updated {eventsQ.updatedAt.toLocaleTimeString()} · polls every {POLL_MS / 1000}s
              </span>
            )}>
            <div className="mb-3 flex flex-wrap items-center gap-2">
              <div className="flex overflow-hidden rounded border border-graphite-600" role="group" aria-label="Display mode">
                {([['observer', 'Observer'], ['semantic', 'Semantic'], ['natural', 'Natural language']] as [Mode, string][])
                  .map(([m, label]) => (
                    <button key={m} type="button" onClick={() => setMode(m)}
                      aria-pressed={mode === m}
                      className={`px-2.5 py-1 text-xs font-medium ${
                        mode === m ? 'bg-forest-600 text-white' : 'bg-graphite-800 text-gray-300 hover:bg-graphite-700'}`}>
                      {label}
                    </button>
                  ))}
              </div>
              <input value={filter} onChange={(e) => setFilter(e.target.value)}
                placeholder="Filter by organism, species, intent…"
                aria-label="Filter communication events"
                className="min-w-0 flex-1 rounded border border-graphite-600 bg-graphite-900 px-2 py-1 text-sm" />
              <button type="button" onClick={() => void eventsQ.refresh()}
                className="rounded bg-graphite-700 px-2 py-1 text-xs hover:bg-graphite-600">
                Refresh
              </button>
            </div>
            {mode === 'natural' && (
              <p className="mb-3 text-xs text-gray-500">
                Translations are explanatory interpretations of structured
                semantic events — not a claim that organisms literally speak English.
              </p>
            )}

            {eventsQ.data === null && !feedUnavailable && (
              <p className="text-sm text-gray-400">Loading communication events…</p>
            )}
            {feedUnavailable && (
              <div className="rounded border border-amber-800 bg-amber-950/40 p-3 text-sm text-amber-200">
                No communication events yet — the observatory is built and
                listening, but the communication system is not active on
                this backend deployment (endpoint unavailable). Once OSIA /
                PUCP is enabled in the simulation, real events will appear
                here. Nothing is simulated for display.
              </div>
            )}
            {eventsQ.data !== null && events.length === 0 && (
              <div className="rounded border border-graphite-700 bg-graphite-900 p-3 text-sm text-gray-300">
                No communication events recorded yet. The system is live but
                no organism has signalled — or communication is not yet
                enabled in the automation. Events appear here as they happen.
              </div>
            )}
            {events.length > 0 && filtered.length === 0 && (
              <p className="text-sm text-gray-400">No events match “{filter}”.</p>
            )}
            {filtered.length > 60 && (
              <p className="mb-2 text-xs text-gray-500">
                Showing the latest 60 of {filtered.length} events — filter to narrow.
              </p>
            )}
            <ul className="space-y-2">
              {filtered.slice(0, 60).map((ev) => (
                <EventCard key={ev.id} ev={ev} mode={mode}
                  expanded={expandedId === ev.id}
                  onToggle={() => setExpandedId(expandedId === ev.id ? null : ev.id)}
                  onInspect={inspect} />
              ))}
            </ul>
          </Section>

          <ConventionsPanel conventions={conventionsQ.data} error={conventionsQ.error} />
        </div>
      )}

      {tab === 'explorer' && (
        <div className="mt-4 grid gap-4 lg:grid-cols-[1fr_380px]">
          <div className="space-y-4">
            <Section title="Relationship network"
              right={networkQ.updatedAt && (
                <span className="text-xs text-gray-500">
                  {nodes.length} organisms · {edges.length} directional relationships
                </span>
              )}>
              {networkQ.data === null && !networkQ.error && (
                <p className="text-sm text-gray-400">Loading relationship network…</p>
              )}
              {networkQ.data === null && networkQ.error && (
                <div className="rounded border border-amber-800 bg-amber-950/40 p-3 text-sm text-amber-200">
                  Social network not available on this backend yet — the
                  explorer is built and will populate once OSIA relationships
                  are active in the simulation. You can still inspect
                  individuals from the persistent-world roster.
                </div>
              )}
              {networkQ.data !== null && (
                <NetworkGraph nodes={nodes} edges={edges}
                  selectedId={selectedId} onSelect={inspect} />
              )}
            </Section>

            <Section title="Social groups">
              {groupsQ.data === null && !groupsQ.error && (
                <p className="text-sm text-gray-400">Loading groups…</p>
              )}
              {groups.length === 0 && groupsQ.data !== null && (
                <p className="text-sm text-gray-400">
                  No groups formed yet — family units, friend groups and
                  foraging parties emerge from relationship history.
                </p>
              )}
              {groups.length === 0 && groupsQ.data === null && groupsQ.error && (
                <p className="text-sm text-gray-400">Group data not available on this backend yet.</p>
              )}
              <ul className="space-y-2">
                {groups.map((g) => (
                  <li key={g.id} className="rounded border border-graphite-700 bg-graphite-900 p-2 text-sm">
                    <span className="font-medium">{g.name}</span>
                    {g.kind && <span className="ml-2 text-xs capitalize text-gray-400">{pretty(g.kind)}</span>}
                    <span className="block text-xs text-gray-500">
                      {g.members.length} members
                      {g.members.length > 0 && `: ${g.members.slice(0, 8).map((m) => organismLabel(m)).join(', ')}${g.members.length > 8 ? '…' : ''}`}
                    </span>
                  </li>
                ))}
              </ul>
            </Section>
          </div>

          <Section title="Organism inspector">
            <label className="mb-3 block text-xs text-gray-400">
              Individual
              <select value={selectedId ?? ''}
                onChange={(e) => e.target.value && inspect(e.target.value)}
                className="mt-1 w-full min-w-0 rounded border border-graphite-600 bg-graphite-900 px-2 py-1.5 text-sm text-gray-100">
                <option value="">— select an organism —</option>
                {pickerOptions.map((o) => (
                  <option key={o.id} value={o.id}>
                    {organismLabel(o.id, o.species)} · {o.id}
                  </option>
                ))}
              </select>
            </label>
            {pickerOptions.length === 0 && (
              <p className="mb-3 text-xs text-gray-500">
                No roster available yet (persistent world unreachable and no
                social network) — deep links with ?organism=&lt;id&gt; still work.
              </p>
            )}
            {!selectedId && (
              <p className="text-sm text-gray-400">
                Select an organism — or tap a node in the network — to see its
                emotional state, personality, relationships and memories.
              </p>
            )}
            {selectedId && profileLoading && (
              <p className="text-sm text-gray-400">Loading social profile…</p>
            )}
            {selectedId && !profileLoading && profileError && (
              <div className="rounded border border-amber-800 bg-amber-950/40 p-3 text-sm text-amber-200">
                No social profile for {organismLabel(selectedId)} yet — OSIA
                may not be active for this individual, or the endpoint is
                not deployed. Emotional state and relationships will appear
                once recorded.
              </div>
            )}
            {profile && !profileLoading && (
              <OrganismInspector profile={profile} onSelect={inspect} />
            )}
          </Section>
        </div>
      )}
      <div className="mt-4"><MotionQualityPanel /></div>
      <div className="mt-4"><ParamEvolutionPanel /></div>
      <div className="mt-4"><RsiProposalsPanel /></div>
    </div>
  )
}
