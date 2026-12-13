// OrganismPicker — choose which living organisms populate the 3D
// world. The full population keeps simulating backend-side; this
// only selects the rendered subset (phone performance + habitat
// density). Presets + search/filter + multi-select; selection
// persists via the parent (localStorage).
import { useMemo, useState } from 'react'
import type { WorldAgentState } from '../../visualization/worldTypes'
import {
  aliveAgents, byCompartment, fetchHubIds, fetchSocialGroups, kinOf,
  randomSample, representatives, DENSITY_WARN, RENDER_BUDGET,
  type SocialGroupOption,
} from '../../lib/organismSelection'

export function OrganismPicker({ agents, selectedIds, selectionLabel,
  onChange, focusedId, renderCap }: {
  agents: WorldAgentState[]
  selectedIds: Set<string>
  selectionLabel: string
  onChange: (ids: string[], label: string) => void
  /** Currently inspected organism (family preset anchor). */
  focusedId?: string | null
  /** Hard renderer cap; stated when the selection exceeds it. */
  renderCap?: number
}) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [speciesFilter, setSpeciesFilter] = useState('')
  const [compartmentFilter, setCompartmentFilter] = useState('')
  const [groups, setGroups] = useState<SocialGroupOption[] | null>(null)
  const [busy, setBusy] = useState('')
  const [note, setNote] = useState('')
  const [groupChoice, setGroupChoice] = useState('')

  const alive = useMemo(() => aliveAgents(agents), [agents])
  const species = useMemo(
    () => [...new Set(alive.map((a) => a.species))].sort(), [alive])
  const compartments = useMemo(
    () => [...new Set(alive.map((a) => a.compartment_id)
      .filter(Boolean) as string[])].sort(), [alive])
  const filtered = useMemo(() => alive.filter((a) => {
    if (speciesFilter && a.species !== speciesFilter) return false
    if (compartmentFilter && a.compartment_id !== compartmentFilter) return false
    if (query) {
      const q = query.toLowerCase()
      return a.id.toLowerCase().includes(q)
        || a.species.toLowerCase().includes(q)
        || (a.compartment_id ?? '').toLowerCase().includes(q)
    }
    return true
  }), [alive, query, speciesFilter, compartmentFilter])

  const overBudget = selectedIds.size > RENDER_BUDGET
  const overDensity = selectedIds.size > DENSITY_WARN

  function toggle(id: string, checked: boolean) {
    const next = new Set(selectedIds)
    if (checked) next.add(id)
    else next.delete(id)
    onChange([...next], 'Custom selection')
  }

  async function loadGroups() {
    setBusy('groups')
    const fetched = await fetchSocialGroups()
    setGroups(fetched)
    setBusy('')
    setNote(fetched.length ? '' : 'No social groups reported by the backend yet.')
  }

  async function loadHubs() {
    setBusy('hubs')
    const ids = await fetchHubIds(agents)
    setBusy('')
    if (ids.length) { setNote(''); onChange(ids, 'Most connected hubs') }
    else setNote('Relationship network unavailable — hubs preset skipped.')
  }

  const kin = focusedId ? kinOf(agents, focusedId) : null

  return (
    <div className="rounded border border-graphite-700 bg-graphite-800 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          aria-expanded={open}
          className="rounded bg-graphite-700 px-3 py-1 text-sm font-semibold text-gray-100"
        >
          {open ? 'Hide organism picker' : 'Choose organisms for the 3D world'}
        </button>
        <span className="text-xs text-gray-300">
          Showing <strong>{selectedIds.size}</strong> of {alive.length} living
          {' '}({selectionLabel}) — all {alive.length} continue simulating
          backend-side; selection only controls 3D rendering.
        </span>
        <span className={`text-xs ${overBudget ? 'text-amber-300' : 'text-gray-500'}`}>
          Render budget ~{RENDER_BUDGET}
          {renderCap !== undefined && selectedIds.size > renderCap
            ? ` — renderers cap at ${renderCap}, so ${selectedIds.size - renderCap} selected will not be drawn; narrow the selection to choose which.`
            : overDensity
              ? ' — above comfortable density: expect crowding and slower frames on phones.'
              : overBudget ? ' — above budget, may slow phones.' : ''}
        </span>
      </div>

      {open && (
        <div className="mt-3 space-y-3">
          <div className="flex flex-wrap gap-2 text-xs">
            <button type="button" className="rounded bg-forest-500 px-2 py-1 font-semibold text-white"
              onClick={() => onChange(representatives(agents), 'Representatives (1–2 per species)')}>
              Representatives
            </button>
            <button type="button" className="rounded bg-graphite-700 px-2 py-1 text-gray-200"
              onClick={() => onChange(randomSample(agents), 'Random sample')}>
              Random sample
            </button>
            <button type="button" className="rounded bg-graphite-700 px-2 py-1 text-gray-200"
              disabled={busy === 'hubs'} onClick={loadHubs}>
              {busy === 'hubs' ? 'Loading hubs…' : 'Most connected hubs'}
            </button>
            <button type="button" className="rounded bg-graphite-700 px-2 py-1 text-gray-200"
              disabled={busy === 'groups'} onClick={loadGroups}>
              {busy === 'groups' ? 'Loading groups…' : 'Social group…'}
            </button>
            {kin && (
              <button type="button" className="rounded bg-graphite-700 px-2 py-1 text-gray-200"
                onClick={() => onChange(kin, 'Family / kin')}>
                Family of selected ({kin.length})
              </button>
            )}
            <button type="button" className="rounded bg-amber-700 px-2 py-1 font-semibold text-white"
              onClick={() => onChange(alive.map((a) => a.id), 'All living organisms')}>
              All ({alive.length}){alive.length > RENDER_BUDGET
                ? ' — performance warning' : ''}
            </button>
            <button type="button" className="rounded bg-graphite-700 px-2 py-1 text-gray-200"
              onClick={() => onChange([], 'None')}>
              Clear
            </button>
          </div>

          {groups && groups.length > 0 && (
            <label className="block text-xs text-gray-400">
              Social group
              <select
                className="ml-2 max-w-full rounded bg-graphite-700 px-2 py-1 text-xs text-gray-200"
                value={groupChoice}
                onChange={(e) => {
                  setGroupChoice(e.target.value)
                  const group = groups.find((g) => g.id === e.target.value)
                  if (group) {
                    const aliveIds = new Set(alive.map((a) => a.id))
                    onChange(
                      group.memberIds.filter((id) => aliveIds.has(id)),
                      `Social group: ${group.label}`)
                  }
                }}
              >
                <option value="" disabled>Pick a group…</option>
                {groups.map((g) => (
                  <option key={g.id} value={g.id}>{g.label}</option>
                ))}
              </select>
            </label>
          )}

          <div className="flex flex-wrap gap-2 text-xs">
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search id / species / compartment"
              className="min-w-0 flex-1 rounded bg-graphite-700 px-2 py-1.5 text-sm text-gray-200"
              aria-label="Search organisms"
            />
            <select value={speciesFilter}
              onChange={(e) => setSpeciesFilter(e.target.value)}
              className="rounded bg-graphite-700 px-2 py-1.5 text-gray-200"
              aria-label="Filter by species">
              <option value="">All species</option>
              {species.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
            <select value={compartmentFilter}
              onChange={(e) => setCompartmentFilter(e.target.value)}
              className="rounded bg-graphite-700 px-2 py-1.5 text-gray-200"
              aria-label="Filter by compartment">
              <option value="">All compartments</option>
              {compartments.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
            {compartmentFilter && (
              <button type="button"
                className="rounded bg-forest-500 px-2 py-1.5 font-semibold text-white"
                onClick={() => onChange(
                  byCompartment(agents, compartmentFilter),
                  `Compartment: ${compartmentFilter}`)}>
                Populate this compartment
              </button>
            )}
          </div>

          {note && <p className="text-xs text-amber-300">{note}</p>}
          <p className="text-xs text-gray-500">
            {filtered.length} match filters · {selectedIds.size} selected
            {' '}· selection is saved on this device.
            {!kin && focusedId
              ? ' Family preset unavailable: roster carries no parent data for the selected organism.'
              : ''}
          </p>
          <ul className="max-h-64 space-y-0.5 overflow-y-auto pr-1 text-sm">
            {filtered.slice(0, 300).map((a) => (
              <li key={a.id}>
                <label className="flex min-w-0 items-center gap-2 rounded px-1 py-0.5 hover:bg-graphite-700">
                  <input
                    type="checkbox"
                    checked={selectedIds.has(a.id)}
                    onChange={(e) => toggle(a.id, e.target.checked)}
                  />
                  <span className="min-w-0 truncate text-gray-200">
                    <span className="capitalize">{a.species}</span>
                    {' '}<span className="text-gray-500">{a.id}</span>
                  </span>
                  <span className="ml-auto min-w-0 truncate text-xs text-gray-500">
                    {a.compartment_id ?? '—'}
                    {a.sleep_state ? ` · ${a.sleep_state}` : ''}
                    {a.behavior ? <span className="hidden sm:inline">{` · ${a.behavior}`}</span> : ''}
                  </span>
                </label>
              </li>
            ))}
          </ul>
          {filtered.length > 300 && (
            <p className="text-xs text-gray-500">
              List capped at 300 rows — narrow the filters to see the rest.
            </p>
          )}
        </div>
      )}
    </div>
  )
}
