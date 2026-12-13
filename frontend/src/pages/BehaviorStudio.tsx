// Behavior Studio — behavior tree, utility rules and personality
// parameters from the selected organism's profile.
import { useState } from 'react'
import { useStore } from '../store/useStore'
import LazyOrganism3DViewer from '../components/LazyOrganism3DViewer'
import { behaviorToSemantic, type SemanticState } from '../organism3d/animation/AnimationController'
import {
  BehaviorTree, Card, KeyVals, LoadError, OrganismHeader, PageShell,
  RawData, SpeciesSelect, StatBar, fmtVal, titleCase, useOrganism, type AnyObj,
} from '../components/organismUi'

export default function BehaviorStudio() {
  const { selectedPokemon } = useStore()
  const { profile, loading, error } = useOrganism(selectedPokemon)
  const rules: AnyObj[] = Array.isArray(profile?.behavior_rules) ? profile.behavior_rules : []
  const personality: AnyObj = profile?.personality ?? {}
  const [contextState, setContextState] = useState<SemanticState | null>(null)
  const [contextLabel, setContextLabel] = useState<string | null>(null)
  return (
    <PageShell title="Behavior Studio"
      blurb="Behavior tree, utility rules and personality parameters for the selected organism. Editing is not exposed by the backend yet — this view is read-only.">
      <SpeciesSelect />
      <LoadError loading={loading} error={error} what="organism profile" />
      {profile && (
        <>
          <OrganismHeader profile={profile} />
          <div className="mt-4">
            <LazyOrganism3DViewer species={selectedPokemon} contextState={contextState}
              title={contextLabel ? `${selectedPokemon} — ${contextLabel}` : undefined} />
            <p className="mt-1 text-xs text-gray-500">Tap a utility rule below and the organism acts it out.</p>
          </div>
          <div className="mt-5 grid min-w-0 gap-4 lg:grid-cols-2">
            <Card title="Behavior tree">
              <BehaviorTree tree={profile.behavior_tree} />
            </Card>
            <div className="grid min-w-0 content-start gap-4">
              <Card title="Personality parameters">
                <div className="mt-3 grid gap-2 sm:grid-cols-2">
                  {Object.entries(personality).map(([k, v]) => (
                    <StatBar key={k} label={titleCase(k)} value={v} />
                  ))}
                </div>
                {Object.keys(personality).length === 0 && (
                  <p className="mt-2 text-sm text-gray-500">No personality parameters in this profile.</p>
                )}
                {profile.social_model && (
                  <KeyVals data={{
                    ...profile.social_model,
                    ...(profile.social_model.grouping
                      ? { grouping: titleCase(profile.social_model.grouping) } : {}),
                  }} />
                )}
              </Card>
              <Card title={`Utility rules (${rules.length})`}>
                {rules.length === 0
                  ? <p className="mt-2 text-sm text-gray-500">No behavior rules in this profile.</p>
                  : (
                    <div className="mt-2 grid gap-2">
                      {rules.map((r, i) => (
                        <button type="button" key={i}
                          onClick={() => { setContextState(behaviorToSemantic(String(r.behavior ?? 'idle'))); setContextLabel(titleCase(r.behavior)) }}
                          className="min-w-0 rounded border border-graphite-700 bg-graphite-900/50 p-3 text-left hover:border-forest-500">
                          <p className="break-words text-sm font-medium text-gray-100">
                            {titleCase(r.behavior)}
                            <span className="font-normal text-gray-500"> · trigger: {fmtVal(r.trigger)}</span>
                          </p>
                          <div className="mt-2 grid gap-1.5 sm:grid-cols-2">
                            {(['physiological_need', 'relevance', 'opportunity', 'preference', 'context_modifier', 'cost', 'risk'] as const)
                              .filter((k) => typeof r[k] === 'number')
                              .map((k) => <StatBar key={k} label={titleCase(k)} value={r[k]} />)}
                          </div>
                        </button>
                      ))}
                    </div>
                  )}
              </Card>
            </div>
          </div>
          <RawData data={{ behavior_tree: profile.behavior_tree, behavior_rules: rules }}
            label="Raw behavior model (JSON)" />
        </>
      )}
    </PageShell>
  )
}
