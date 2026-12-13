// WorldForge Studio — AI-generated, biologically interactive 3D habitats.
// HunyuanWorld generates the world; POKÉBIO makes it alive. The page loads
// the Living Forest demo by default (local procedural provider — no GPU),
// and can generate new worlds, populate them, run the nav-aware simulation
// and run the drought experiment. All simulation state is backend-
// authoritative; the Three.js view only displays it.
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../lib/api'
import { WorldRenderer } from '../visualization/WorldRenderer'
import type { WorldAgentState, WorldData } from '../visualization/worldTypes'
import { WorldGenerator } from '../components/worldforge/WorldGenerator'
import { HabitatEditor } from '../components/worldforge/HabitatEditor'
import { PopulationManager, LIVING_FOREST_DEFAULTS } from '../components/worldforge/PopulationManager'
import { LiveSimulation } from '../components/worldforge/LiveSimulation'
import { EcologicalAnalytics } from '../components/worldforge/EcologicalAnalytics'
import { GlbWorldViewer } from '../components/worldforge/GlbWorldViewer'
import { DayNightClock } from '../components/daynight/DayNightClock'
import { useDayNight } from '../lib/daynight'
import { OrganismPicker } from '../components/worldforge/OrganismPicker'
import {
  aliveAgents, loadStoredSelection, representatives, storeSelection,
} from '../lib/organismSelection'

/** Hard cap on organisms handed to either 3D renderer (phone budget).
 *  The picker warns above its softer budget; this cap is stated in
 *  the UI wherever it bites so nothing is silently dropped. */
const RENDER_CAP = 60

const DEFAULT_POPULATION: Record<string, number> = Object.fromEntries(
  Object.entries(LIVING_FOREST_DEFAULTS).map(([s, m]) => [s, m.count]))

export default function WorldForgeStudio() {
  const [world, setWorld] = useState<WorldData | null>(null)
  const [agents, setAgents] = useState<WorldAgentState[]>([])
  const [metrics, setMetrics] = useState<Record<string, unknown> | null>(null)
  const [population, setPopulation] = useState<Record<string, number>>(DEFAULT_POPULATION)
  const [showNav, setShowNav] = useState(false)
  const [autonomous, setAutonomous] = useState(true)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [drought, setDrought] = useState<{ baseline: Record<string, unknown>; drought: Record<string, unknown>; shifts: Record<string, unknown> } | null>(null)
  const [loadError, setLoadError] = useState('')
  const [droughtBusy, setDroughtBusy] = useState(false)
  const [droughtError, setDroughtError] = useState('')
  // Explicit picker "Clear": an empty selection the user asked for
  // (render none), distinct from "no selection yet" (render all).
  const [selectionCleared, setSelectionCleared] = useState(false)
  const [agentSource, setAgentSource] = useState('')
  const setBackendDayNight = useDayNight((s) => s.setBackendDayNight)
  const [searchParams] = useSearchParams()
  // Organism selection for the 3D world: rendered subset only; the
  // whole population keeps simulating backend-side. Default =
  // species representatives; persisted selection wins; an
  // Observatory deep link (?organism=id) adds + focuses that one.
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
  const [selectionLabel, setSelectionLabel] = useState('Representatives')
  const selectionInit = useRef(false)
  const deepLinkId = searchParams.get('organism')

  function applySelection(ids: string[], label: string) {
    setSelectionCleared(ids.length === 0)
    setSelectedIds(new Set(ids))
    setSelectionLabel(label)
    storeSelection({ ids, label })
  }

  useEffect(() => {
    if (selectionInit.current || !agents.length) return
    selectionInit.current = true
    const aliveIds = new Set(aliveAgents(agents).map((a) => a.id))
    const stored = loadStoredSelection()
    let ids = stored?.ids.filter((id) => aliveIds.has(id)) ?? []
    let label = stored?.label ?? 'Representatives (1–2 per species)'
    // A stored explicit Clear stays cleared across reloads.
    const cleared = !!stored && stored.ids.length === 0 && label === 'None' && !deepLinkId
    if (!ids.length && !cleared) ids = representatives(agents)
    if (cleared) setSelectionCleared(true)
    if (deepLinkId && aliveIds.has(deepLinkId)) {
      if (!ids.includes(deepLinkId)) ids = [...ids, deepLinkId]
      setSelectedId(deepLinkId)
    }
    setSelectedIds(new Set(ids))
    setSelectionLabel(label)
    storeSelection({ ids, label })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agents])

  const displayAgents = useMemo(() => {
    if (selectionCleared) return []
    if (!selectedIds.size) return agents
    const filtered = agents.filter((a) => selectedIds.has(a.id))
    // A fresh Live Simulation run has new ids: never show an empty
    // world because the stored selection belongs to another roster.
    return filtered.some((a) => a.alive) ? filtered : agents
  }, [agents, selectedIds, selectionCleared])
  const aliveCount = useMemo(() => aliveAgents(agents).length, [agents])

  // The persistent automation world is the default population: the
  // actual individuals the 15-minute cron keeps alive, in both the
  // habitat and the generated-world tandem viewer. A Live Simulation
  // run replaces them (labelled as such); 404 (no automation state
  // on this deployment) leaves the previous behaviour untouched.
  async function loadPersistentWorld(terrainSizeM = 240, manual = false) {
    try {
      const snap = await api.getPersistentWorld(terrainSizeM)
      if (Array.isArray(snap.agents) && snap.agents.length > 0) {
        setAgents(snap.agents as WorldAgentState[])
        setMetrics(snap.metrics ?? null)
        const when = snap.last_tick_at
          ? new Date(snap.last_tick_at).toLocaleTimeString() : 'unknown'
        setAgentSource(
          `Persistent world · tick ${snap.world_tick} · ` +
          `${snap.population} alive · persisted ${when}`)
      } else if (manual) {
        setAgentSource('Persistent world returned no organisms — try Live Simulation below.')
      }
    } catch {
      /* no persistent state here — Live Simulation path */
      if (manual) setAgentSource('Persistent world unreachable — try Live Simulation below.')
    }
  }

  useEffect(() => {
    api.getWorld('living-forest')
      .then((w) => {
        setWorld(w as WorldData)
        loadPersistentWorld(
          (w as WorldData).sim_geometry?.terrain_size_m || 240)
      })
      .catch(() => setLoadError('Backend unreachable — generate a world once the backend is online, or run docker compose up.'))
  }, [])

  async function runDrought() {
    if (!world || droughtBusy) return
    setDroughtBusy(true)
    setDroughtError('')
    try {
      const result = await api.droughtExperiment(world.id, population, 120, 42)
      if (!result?.baseline || !result?.drought) {
        throw new Error(result?.detail ?? 'unexpected drought response')
      }
      setDrought(result)
      setMetrics(result.drought as Record<string, unknown>)
      // show the drought end-state agents by re-running the drought sim
      const sim = await api.simulateWorld(world.id, population, 120, 42, 0.8)
      setAgents(sim.render_state.agents as WorldAgentState[])
      setAgentSource('Drought experiment end-state (not the persistent world)')
    } catch (e) {
      setDroughtError(`Drought experiment failed: ${e instanceof Error ? e.message : String(e)}`)
    } finally {
      setDroughtBusy(false)
    }
  }

  return (
    <div className="p-4 sm:p-6">
      <h1 className="text-2xl font-bold">WorldForge Studio</h1>
      <p className="text-sm text-gray-400">
        AI-generated, biologically interactive 3D habitats. HunyuanWorld generates the world;
        POKÉBIO makes it alive — physiology, behaviour and ecology decide what happens in it.
        {' '}<Link to="/observatory" className="text-electric-300 hover:underline">
          Communication Observatory →
        </Link>
        {selectedId && (
          <>
            {' '}<Link to={`/observatory?tab=explorer&organism=${encodeURIComponent(selectedId)}`}
              className="text-electric-300 hover:underline">
              Inspect selected organism socially →
            </Link>
          </>
        )}
      </p>
      {loadError && <p className="mt-2 rounded bg-amber-900 p-2 text-sm">{loadError}</p>}
      <div className="mt-4">
        <DayNightClock />
      </div>
      {world && (
        <div className="mt-4 rounded border border-graphite-700 bg-graphite-800 p-2">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-semibold">{world.name} <span className="text-xs text-gray-400">· {world.biome} · {world.entities.length} entities · {world.zones.length} zones · HD compartment environment in habitat below</span></h2>
            <span className="flex flex-wrap gap-3">
              <label className="text-xs"><input type="checkbox" checked={autonomous} onChange={(e) => setAutonomous(e.target.checked)} /> Autonomous movement</label>
              <label className="text-xs"><input type="checkbox" checked={showNav} onChange={(e) => setShowNav(e.target.checked)} /> Show nav / resource overlay</label>
            </span>
          </div>
          <div className="mb-2">
            <OrganismPicker
              agents={agents}
              selectedIds={selectedIds}
              selectionLabel={selectionLabel}
              onChange={applySelection}
              focusedId={selectedId}
              renderCap={RENDER_CAP}
            />
          </div>
          <WorldRenderer world={world} agents={displayAgents} showNav={showNav} selectedId={selectedId} onSelectAgent={setSelectedId} autonomous={autonomous} maxAgents={Math.max(1, Math.min(displayAgents.length, RENDER_CAP))} />
          {aliveCount > 0 && (
            <p className="mt-1 text-xs text-gray-500">
              Showing {Math.min(displayAgents.filter((a) => a.alive).length, RENDER_CAP)} of{' '}
              {aliveCount} living organisms in 3D
              {displayAgents.filter((a) => a.alive).length > RENDER_CAP
                ? ` (render cap ${RENDER_CAP} — narrow the selection to choose which)`
                : ''}
              {' '}— all continue simulating; unselected organisms
              remain in the Observatory and ecosystem state.
            </p>
          )}
          {agentSource && (
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <span className="text-xs text-emerald-300">{agentSource}</span>
              <button onClick={() => loadPersistentWorld(world.sim_geometry?.terrain_size_m || 240, true)}
                className="rounded bg-graphite-700 px-2 py-0.5 text-xs">Refresh persistent world</button>
            </div>
          )}
          <div className="mt-2 flex flex-wrap gap-2">
            <button onClick={runDrought} disabled={droughtBusy}
              className="rounded bg-amber-700 px-4 py-1 text-sm font-semibold disabled:opacity-50">
              {droughtBusy ? 'Running drought…' : 'Run drought experiment'}
            </button>
            <span className="text-xs text-gray-400 self-center">Drought: water and food decline, organisms shift to remaining water and shelter, competition rises — measured, not asserted.</span>
          </div>
          {droughtError && <p className="mt-2 break-words text-sm text-red-400">{droughtError}</p>}
        </div>
      )}
      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <WorldGenerator onWorld={(w) => {
          const next = w as WorldData
          setWorld(next); setAgents([]); setMetrics(null)
          setDrought(null); setSelectedId(null); setAgentSource('')
          loadPersistentWorld(next.sim_geometry?.terrain_size_m || 240)
        }} />
        <HabitatEditor world={world} />
        <PopulationManager population={population} onChange={setPopulation} />
        <LiveSimulation worldId={world?.id ?? 'living-forest'} population={population} agents={agents}
          onRun={(r) => {
            setAgents(r.render_state.agents); setMetrics(r.metrics)
            setAgentSource('Live Simulation run (not the persistent world)')
            // Backend day/night state (when supplied) drives the sky/clock.
            setBackendDayNight(r.render_state) || setBackendDayNight(r.metrics) || setBackendDayNight(r)
          }} />
      </div>
      <div className="mt-4">
        <EcologicalAnalytics agents={agents} metrics={metrics} drought={drought} />
      </div>
      <div className="mt-4">
        <GlbWorldViewer agents={displayAgents} simWorld={world}
          selectedId={selectedId} onSelectAgent={setSelectedId}
          maxAgents={Math.max(1, Math.min(displayAgents.length, RENDER_CAP))} />
      </div>
    </div>
  )
}
