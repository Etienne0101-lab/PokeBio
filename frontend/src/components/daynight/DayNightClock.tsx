// DayNightClock — phase, sun/moon arc, light level, sim time and
// cycle progress, with local-preview time controls. When the backend
// supplies daynight state it is authoritative (labelled "Backend");
// otherwise a local preview cycle runs and is labelled as such.
// The sky strip behind the clock uses the shared CSS variables that
// the day/night engine updates per frame — no React re-render needed
// for the gradient itself.
import { useEffect } from 'react'
import {
  PHASE_LABEL, formatSimTime, useDayNight, useDayNightLoop,
} from '../../lib/daynight'

const SPEED_OPTIONS: { value: number; label: string }[] = [
  { value: 1, label: 'Real-time' },
  { value: 60, label: '60× (1 min = 1 sim hour)' },
  { value: 360, label: '360× (day in 4 min)' },
  { value: 1440, label: '1440× (day in 1 min)' },
]

function SunMoonArc({ cycleProgress, lightLevel }: {
  cycleProgress: number
  lightLevel: number
}) {
  // Sun travels the upper arc 06:00–18:00; moon the lower arc at night.
  // Position is continuous in cycleProgress, so motion is fluid.
  const angle = ((cycleProgress * 24 - 6) / 12) * Math.PI
  const cx = 60
  const cy = 34
  const rx = 52
  const ry = 28
  const sunX = cx + Math.cos(angle) * rx
  const sunY = cy - Math.sin(angle) * ry
  const moonX = cx - Math.cos(angle) * rx
  const moonY = cy + Math.sin(angle) * ry
  const sunOpacity = Math.max(0.15, Math.min(1, lightLevel * 1.6))
  const moonOpacity = Math.max(0.15, Math.min(1, (1 - lightLevel) * 1.6))
  return (
    <svg viewBox="0 0 120 68" className="h-14 w-28 shrink-0" role="img"
      aria-label="Sun and moon position in the day/night cycle">
      <ellipse cx={cx} cy={cy} rx={rx} ry={ry} fill="none"
        stroke="currentColor" strokeOpacity="0.25" strokeDasharray="3 4" />
      <line x1="4" y1={cy} x2="116" y2={cy} stroke="currentColor" strokeOpacity="0.35" />
      <circle cx={sunX} cy={sunY} r="5" fill="#ffd54f" opacity={sunOpacity} />
      <circle cx={sunX} cy={sunY} r="8.5" fill="#ffd54f" opacity={sunOpacity * 0.25} />
      <path
        d={`M ${moonX + 4} ${moonY - 4} A 5.5 5.5 0 1 0 ${moonX + 4} ${moonY + 4} A 4.4 4.4 0 1 1 ${moonX + 4} ${moonY - 4} Z`}
        fill="#c5cae9" opacity={moonOpacity}
      />
    </svg>
  )
}

export function DayNightClock({ compact = false }: { compact?: boolean }) {
  const displayed = useDayNight((s) => s.displayed)
  const source = useDayNight((s) => s.source)
  const speed = useDayNight((s) => s.speed)
  const paused = useDayNight((s) => s.paused)
  const setSpeed = useDayNight((s) => s.setSpeed)
  const setPaused = useDayNight((s) => s.setPaused)
  const useLocalPreview = useDayNight((s) => s.useLocalPreview)

  useEffect(() => useDayNightLoop(), [])

  const lightPct = Math.round(displayed.lightLevel * 100)
  return (
    <section
      aria-label="Day/night cycle"
      className="dn-sky min-w-0 overflow-hidden rounded border border-graphite-700"
    >
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 bg-black/35 p-3 text-gray-100">
        <SunMoonArc cycleProgress={displayed.cycleProgress} lightLevel={displayed.lightLevel} />
        <div className="min-w-0">
          <p className="text-base font-semibold leading-tight">
            {PHASE_LABEL[displayed.phase]}
            <span className="ml-2 text-sm font-normal text-gray-300">
              {formatSimTime(displayed.simTimeHours)} sim time
            </span>
          </p>
          <p className="text-xs text-gray-300">
            Light {lightPct}% · solar elevation {displayed.solarElevation.toFixed(2)}
          </p>
          <div
            className="mt-1.5 h-1.5 w-40 max-w-full overflow-hidden rounded bg-white/20"
            role="progressbar" aria-label="Cycle progress"
            aria-valuemin={0} aria-valuemax={100}
            aria-valuenow={Math.round(displayed.cycleProgress * 100)}
          >
            <div className="h-full bg-amber-300"
              style={{ width: `${displayed.cycleProgress * 100}%` }} />
          </div>
        </div>
        <div className="ml-auto flex min-w-0 flex-wrap items-center gap-2 text-xs">
          <span className={`rounded-full border px-2 py-0.5 font-medium ${
            source === 'backend'
              ? 'border-forest-500/70 bg-forest-500/20 text-forest-300'
              : 'border-amber-500/70 bg-amber-900/50 text-amber-200'
          }`}>
            {source === 'backend' ? 'Backend cycle' : 'Local preview cycle'}
          </span>
          {!compact && source === 'local-preview' && (
            <>
              <label className="flex items-center gap-1 text-gray-300">
                Cycle speed
                <select
                  value={speed}
                  onChange={(e) => setSpeed(Number(e.target.value))}
                  className="min-w-0 rounded bg-graphite-700 px-1.5 py-1 text-xs text-gray-100"
                  aria-label="Local preview cycle speed"
                >
                  {SPEED_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>{o.label}</option>
                  ))}
                </select>
              </label>
              <button
                onClick={() => setPaused(!paused)}
                className="rounded bg-graphite-700 px-2.5 py-1 font-medium text-gray-100 hover:bg-graphite-600"
              >
                {paused ? 'Resume' : 'Pause'}
              </button>
            </>
          )}
          {!compact && source === 'backend' && (
            <button
              onClick={useLocalPreview}
              className="rounded bg-graphite-700 px-2.5 py-1 font-medium text-gray-100 hover:bg-graphite-600"
              title="Backend state remains authoritative in the simulation; this only switches the visualization preview"
            >
              Preview locally
            </button>
          )}
        </div>
      </div>
      {source === 'local-preview' && !compact && (
        <p className="bg-black/35 px-3 pb-2 text-[11px] text-gray-400">
          Preview only — the backend has not supplied day/night state for this
          view yet, so the cycle runs locally from wall-clock time.
        </p>
      )}
    </section>
  )
}
