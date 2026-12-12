// Chronotype + sleep-state badges for waking-routine visualization.
// Inline SVG icons (sun / moon / twilight) — no emoji, no icon font.
// Badges render only from real data: a backend chronotype/sleep_state,
// or a clearly-labelled local preview derivation.
import {
  CHRONOTYPE_LABEL, SLEEP_LABEL,
  type Chronotype, type SleepState,
} from '../../lib/daynight'

function SunIcon({ className = 'h-3.5 w-3.5' }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
      className={className} aria-hidden="true">
      <circle cx="12" cy="12" r="4" fill="currentColor" stroke="none" />
      <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
    </svg>
  )
}

function MoonIcon({ className = 'h-3.5 w-3.5' }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="currentColor" className={className} aria-hidden="true">
      <path d="M20.4 14.2A8.5 8.5 0 1 1 9.8 3.6a7 7 0 1 0 10.6 10.6Z" />
    </svg>
  )
}

function TwilightIcon({ className = 'h-3.5 w-3.5' }: { className?: string }) {
  // Half sun over a horizon line: dawn/dusk activity.
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
      className={className} aria-hidden="true">
      <path d="M6 17a6 6 0 0 1 12 0" fill="currentColor" stroke="none" />
      <path d="M2 17h20M12 5V3M5.6 7.6 4.2 6.2M18.4 7.6l1.4-1.4" />
    </svg>
  )
}

function CycleIcon({ className = 'h-3.5 w-3.5' }: { className?: string }) {
  // Sun/moon pair: active around the clock (cathemeral).
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
      className={className} aria-hidden="true">
      <circle cx="8" cy="9" r="3" fill="currentColor" stroke="none" />
      <path d="M8 2.5v1.5M2.5 9H4M4 4l1 1" />
      <path d="M20.5 19.5a5.5 5.5 0 1 1-6.8-6.8 4.5 4.5 0 1 0 6.8 6.8Z" fill="currentColor" stroke="none" />
    </svg>
  )
}

const CHRONOTYPE_STYLE: Record<Chronotype, { icon: typeof SunIcon; classes: string }> = {
  diurnal: { icon: SunIcon, classes: 'border-amber-600/60 bg-amber-900/40 text-amber-200' },
  nocturnal: { icon: MoonIcon, classes: 'border-indigo-500/60 bg-indigo-900/50 text-indigo-200' },
  crepuscular: { icon: TwilightIcon, classes: 'border-orange-500/60 bg-orange-900/40 text-orange-200' },
  cathemeral: { icon: CycleIcon, classes: 'border-teal-500/60 bg-teal-900/40 text-teal-200' },
}

export function ChronotypeBadge({ chronotype, provenance }: {
  chronotype: Chronotype
  provenance?: string | null
}) {
  const { icon: Icon, classes } = CHRONOTYPE_STYLE[chronotype]
  return (
    <span
      title={provenance
        ? `Chronotype: ${CHRONOTYPE_LABEL[chronotype]} (${provenance})`
        : `Chronotype: ${CHRONOTYPE_LABEL[chronotype]}`}
      className={`inline-flex shrink-0 items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium ${classes}`}
    >
      <Icon />
      {CHRONOTYPE_LABEL[chronotype]}
    </span>
  )
}

const SLEEP_STYLE: Record<SleepState, string> = {
  asleep: 'border-indigo-500/60 bg-indigo-900/50 text-indigo-200',
  waking: 'border-amber-500/60 bg-amber-900/40 text-amber-200',
  active: 'border-forest-500/60 bg-forest-500/15 text-forest-300',
  drowsy: 'border-purple-500/60 bg-purple-900/40 text-purple-200',
}

export function SleepStateBadge({ sleepState, preview = false }: {
  sleepState: SleepState
  /** True when derived locally from chronotype + cycle, not backend state. */
  preview?: boolean
}) {
  return (
    <span
      title={preview
        ? `${SLEEP_LABEL[sleepState]} — local preview from chronotype and cycle phase, not backend state`
        : `Sleep state: ${SLEEP_LABEL[sleepState]}`}
      className={`inline-flex shrink-0 items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium ${SLEEP_STYLE[sleepState]}`}
    >
      {sleepState === 'asleep' && <MoonIcon />}
      {sleepState === 'waking' && <TwilightIcon />}
      {sleepState === 'drowsy' && <MoonIcon />}
      {sleepState === 'active' && <SunIcon />}
      {SLEEP_LABEL[sleepState]}
      {sleepState === 'asleep' && <span className="dn-zzz font-semibold" aria-hidden="true">Zzz</span>}
      {preview && <span className="opacity-70">(preview)</span>}
    </span>
  )
}
