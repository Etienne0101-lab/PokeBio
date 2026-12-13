// Organism social inspector — emotional state, personality,
// relationships and memories for one individual. Temperament
// (persistent predisposition), disposition (learned tendency) and
// mood/emotion (transient state) are shown as separate layers, per
// the OSIA design: a temporary feeling is not a personality change.
import { Link } from 'react-router-dom'
import {
  organismLabel, pretty, REL_KEYS,
  type OrganismSocial, type RelationshipEntry,
} from '../../lib/social'
import { addToStoredSelection } from '../../lib/organismSelection'
import LazyOrganism3DViewer from '../LazyOrganism3DViewer'

function Bar({ label, value, bipolar = false, color = 'bg-forest-400' }: {
  label: string
  value: number
  bipolar?: boolean
  color?: string
}) {
  // Bipolar (valence −1..1): bar grows from centre. Otherwise 0..1,
  // with values outside clamped for display but shown numerically.
  const v = bipolar
    ? Math.max(-1, Math.min(1, value))
    : Math.max(0, Math.min(1, value))
  return (
    <div className="flex items-center gap-2 text-xs">
      <span className="w-28 shrink-0 capitalize text-gray-400">{pretty(label)}</span>
      <div className="relative h-2 min-w-0 flex-1 overflow-hidden rounded bg-graphite-700">
        {bipolar ? (
          <>
            <div className="absolute left-1/2 top-0 h-full w-px bg-gray-500" />
            <div className={`absolute top-0 h-full ${v >= 0 ? 'bg-forest-400' : 'bg-red-400'}`}
              style={v >= 0
                ? { left: '50%', width: `${v * 50}%` }
                : { right: '50%', width: `${-v * 50}%` }} />
          </>
        ) : (
          <div className={`h-full ${color}`} style={{ width: `${v * 100}%` }} />
        )}
      </div>
      <span className="w-10 shrink-0 text-right text-gray-300">{value.toFixed(2)}</span>
    </div>
  )
}

function BarGroup({ title, values, color }: {
  title: string
  values: Record<string, number>
  color?: string
}) {
  const entries = Object.entries(values).sort((a, b) => b[1] - a[1])
  if (entries.length === 0) return null
  return (
    <div>
      <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-gray-500">{title}</h4>
      <div className="space-y-1">
        {entries.map(([k, v]) => <Bar key={k} label={k} value={v} color={color} />)}
      </div>
    </div>
  )
}

function RelationshipRow({ rel, onSelect }: {
  rel: RelationshipEntry
  onSelect: (id: string) => void
}) {
  const top = REL_KEYS
    .filter((k) => rel.vector[k] !== undefined)
    .sort((a, b) => Math.abs(rel.vector[b]!) - Math.abs(rel.vector[a]!))
    .slice(0, 4)
  return (
    <li className="rounded border border-graphite-700 bg-graphite-900 p-2">
      <button type="button" onClick={() => onSelect(rel.otherId)}
        className="text-left text-sm font-medium text-electric-300 hover:underline">
        {organismLabel(rel.otherId, rel.otherSpecies)}
      </button>
      {rel.types.length > 0 && (
        <span className="ml-2 text-xs text-gray-400">{rel.types.map(pretty).join(' · ')}</span>
      )}
      {top.length > 0 && (
        <div className="mt-1 space-y-1">
          {top.map((k) => (
            <Bar key={k} label={k} value={rel.vector[k]!}
              color={k === 'hostility' || k === 'fear' ? 'bg-red-400' : 'bg-forest-400'} />
          ))}
        </div>
      )}
      {(rel.interactions !== undefined || rel.positive !== undefined) && (
        <p className="mt-1 text-xs text-gray-500">
          {rel.interactions !== undefined && `${rel.interactions} interactions`}
          {rel.positive !== undefined && ` · ${rel.positive} positive`}
          {rel.negative !== undefined && ` · ${rel.negative} negative`}
          {rel.lastTick !== undefined && ` · last at tick ${rel.lastTick}`}
        </p>
      )}
    </li>
  )
}

export default function OrganismInspector({ profile, onSelect }: {
  profile: OrganismSocial
  onSelect: (id: string) => void
}) {
  const { vad } = profile
  const hasVad = vad.valence !== undefined || vad.arousal !== undefined
    || vad.dominance !== undefined
  const hasAnything = hasVad
    || Object.keys(profile.emotions).length > 0
    || Object.keys(profile.temperament).length > 0
    || Object.keys(profile.disposition).length > 0
    || profile.relationships.length > 0
    || profile.memories.length > 0

  return (
    <div className="space-y-4">
      <div>
        <h3 className="text-base font-semibold">
          {organismLabel(profile.id, profile.species)}
          <span className="ml-2 break-all text-xs font-normal text-gray-500">{profile.id}</span>
        </h3>
        {profile.groups.length > 0 && (
          <p className="mt-0.5 break-all text-xs text-gray-400">
            Groups: {profile.groups.join(', ')}
          </p>
        )}
        <Link
          to={`/worldforge?organism=${encodeURIComponent(profile.id)}`}
          onClick={() => addToStoredSelection(profile.id)}
          className="mt-2 inline-block rounded bg-forest-500 px-3 py-1 text-sm font-semibold text-white"
        >
          View in 3D world →
        </Link>
        <span className="ml-2 text-xs text-gray-500">
          adds this organism to the 3D selection
        </span>
        {profile.species && (
          <div className="mt-3">
            <LazyOrganism3DViewer species={profile.species}
              individualId={profile.id} compact />
          </div>
        )}
      </div>

      {!hasAnything && (
        <p className="text-sm text-gray-400">
          No social profile recorded for this organism yet — emotional
          state, relationships and memories appear once OSIA is active
          in the simulation and this individual has experiences to record.
        </p>
      )}

      {hasVad && (
        <div>
          <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-gray-500">
            Emotional state (valence · arousal · dominance)
          </h4>
          <div className="space-y-1">
            {vad.valence !== undefined && <Bar label="valence" value={vad.valence} bipolar />}
            {vad.arousal !== undefined && <Bar label="arousal" value={vad.arousal} color="bg-amber-400" />}
            {vad.dominance !== undefined && <Bar label="dominance" value={vad.dominance} color="bg-electric-400" />}
          </div>
        </div>
      )}

      <BarGroup title="Emotions" values={profile.emotions} color="bg-amber-400" />
      <BarGroup title="Temperament (persistent predisposition)" values={profile.temperament} />
      <BarGroup title="Disposition (learned tendency)" values={profile.disposition} color="bg-electric-400" />

      {profile.relationships.length > 0 && (
        <div>
          <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-gray-500">
            Relationships ({profile.relationships.length}, directional)
          </h4>
          <ul className="space-y-2">
            {profile.relationships.slice(0, 30).map((rel) => (
              <RelationshipRow key={rel.otherId} rel={rel} onSelect={onSelect} />
            ))}
          </ul>
          {profile.relationships.length > 30 && (
            <p className="mt-1 text-xs text-gray-500">
              Showing 30 of {profile.relationships.length} relationships.
            </p>
          )}
        </div>
      )}

      {profile.memories.length > 0 && (
        <div>
          <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-gray-500">
            Memories ({profile.memories.length}{profile.memories.length > 20 ? ', showing 20' : ''})
          </h4>
          <ul className="space-y-1 text-sm">
            {profile.memories.slice(0, 20).map((m) => (
              <li key={m.id} className="rounded border border-graphite-700 bg-graphite-900 px-2 py-1.5">
                <span className="capitalize">{pretty(m.event)}</span>
                {m.participants.length > 0 && (
                  <span className="text-gray-400"> · with {m.participants.map((p) => organismLabel(p)).join(', ')}</span>
                )}
                <span className="block text-xs text-gray-500">
                  {m.tick !== undefined && `tick ${m.tick}`}
                  {m.strength !== undefined && ` · strength ${m.strength.toFixed(2)}`}
                  {m.valence !== undefined && ` · valence ${m.valence.toFixed(2)}`}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
