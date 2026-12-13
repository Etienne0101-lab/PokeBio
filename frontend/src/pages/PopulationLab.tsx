// Population Lab (Milestone 3) — Evolution and Speciation.
//
// Two workspaces only: Population Genetics and Speciation Lab.
// Every number comes from the /api/v1/population API; no mock
// data, no random walks. Population statistics are measurements
// that never feed back into a run: there is no selection, no
// culling, and no breeder pick list in this package. A
// speciation candidate is a report only — it never creates a
// species. Linkage is deferred to M3.x (independent assortment
// only); the WorldForge-native spatial layer is deferred to a
// gated follow-on (2D demes only in M3).
import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import SpeciesPicker from '../components/SpeciesPicker'
import { useSpeciesList } from '../lib/species'
import { fmtVal } from '../components/organismUi'

const LOCI = ['THERM', 'SIZE', 'METAB', 'SPEED', 'HYDRO', 'RECOV', 'BOLD', 'SOC']

type AnyObj = Record<string, any>

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="min-w-0 rounded border border-graphite-700 bg-graphite-800 p-4">
      <h2 className="mb-3 text-lg font-semibold text-forest-300">{title}</h2>
      {children}
    </section>
  )
}

// Backend errors are {detail: string | {blocks, reasons} | [...]};
// api.ts throws the raw body. Show the guard's words, not JSON.
function errText(e: unknown): string {
  const msg = String(e)
  const m = msg.match(/\{.*\}/s) || msg.match(/\[.*\]/s)
  if (m) {
    try {
      const detail = JSON.parse(m[0])?.detail ?? JSON.parse(m[0])
      if (typeof detail === 'string') return detail
      if (Array.isArray(detail?.blocks)) return detail.blocks.join('; ')
      if (Array.isArray(detail)) return detail.map((d: AnyObj) => d?.msg ?? String(d)).join('; ')
    } catch { /* keep raw message */ }
  }
  return msg
}

export default function PopulationLab() {
  const [species, setSpecies] = useState('caterpie')
  const { species: speciesList, source: speciesSource } = useSpeciesList(() => api.listOrganisms())
  const [steps, setSteps] = useState(600)
  const [seed, setSeed] = useState(42)
  const [coldTemp, setColdTemp] = useState(0)
  const [warmTemp, setWarmTemp] = useState(20)
  const [variantBudget, setVariantBudget] = useState(0)
  const [run, setRun] = useState<AnyObj | null>(null)
  const [gm30, setGm30] = useState<AnyObj | null>(null)
  const [gm30Locus, setGm30Locus] = useState('METAB')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [busyLabel, setBusyLabel] = useState('')
  const [info, setInfo] = useState<AnyObj | null>(null)
  const [infoError, setInfoError] = useState<string | null>(null)
  const [drift, setDrift] = useState<AnyObj | null>(null)
  const [driftLocus, setDriftLocus] = useState('THERM')

  useEffect(() => {
    api.populationInfo().then(setInfo).catch((e) => setInfoError(errText(e)))
  }, [])

  const runSplit = async (longRun: boolean) => {
    setBusy(true); setBusyLabel(longRun ? 'Running long split (3000 steps) — this can take a minute or two. Deterministic per seed.' : 'Running split experiment…'); setError(null); setRun(null); setGm30(null); setDrift(null)
    try {
      const res = await api.runPopulationForest({
        species,
        counts_per_deme: { cold: 8, warm: 8 },
        zones: [
          { id: 'cold', x_min: 0, x_max: 50, temperature_c: coldTemp, food_available: 1.0 },
          { id: 'warm', x_min: 50, x_max: 100, temperature_c: warmTemp, food_available: 1.0 },
        ],
        steps: longRun ? 3000 : steps,
        seed,
        migration: 'blocked',
        variant_budget: variantBudget,
      })
      setRun(res)
    } catch (e) { setError(errText(e)) } finally { setBusy(false) }
  }

  const runOpen = async () => {
    setBusy(true); setBusyLabel('Running open-forest experiment…'); setError(null); setRun(null); setGm30(null); setDrift(null)
    try {
      const res = await api.runPopulationForest({
        species,
        counts_per_deme: { forest: 16 },
        steps,
        seed,
        migration: 'open',
        variant_budget: variantBudget,
      })
      setRun(res)
    } catch (e) { setError(errText(e)) } finally { setBusy(false) }
  }

  const loadGM30 = async () => {
    if (!run) return
    setBusy(true); setBusyLabel('Measuring G-M3-0 on this run…'); setError(null)
    try { setGm30(await api.populationGM30(run.run_id, gm30Locus)) }
    catch (e) { setError(errText(e)) } finally { setBusy(false) }
  }

  const loadDrift = async () => {
    if (!run) return
    setBusy(true); setBusyLabel('Measuring drift / Ne…'); setError(null)
    try { setDrift(await api.populationDrift(run.run_id, driftLocus)) }
    catch (e) { setError(errText(e)) } finally { setBusy(false) }
  }

  const freqs: AnyObj = run?.frequency_series || {}
  const demes: string[] = Object.keys(freqs)
  const fstPairs: AnyObj = run?.fst_final || {}
  const divergence: AnyObj[] = run?.divergence || []
  const selection: AnyObj[] = run?.selection_responses || []
  const latestGen = run ? run.max_generation : 0

  return (
    <div className="min-w-0 space-y-6 p-4 sm:p-6">
      <header>
        <h1 className="text-2xl font-bold text-forest-300">Population Lab</h1>
        <p className="text-sm text-gray-400">
          Milestone 3 — Evolution and Speciation. Allele frequencies from the tskit pedigree, breeder&apos;s-equation
          selection response with measured heritability, Wright–Fisher drift with pedigree-measured Ne, Weir–Cockerham
          FST, and divergence / speciation-candidate reports. All values are measurements from the run below — a
          speciation candidate is a report only and never creates a species. Linkage deferred to M3.x;
          WorldForge-native spatial layer deferred (2D demes only).
        </p>
        {infoError && <p className="mt-1 break-words text-xs text-amber-300">Population info unavailable ({infoError}) — runs still go through the backend.</p>}
        {info && (
          <p className="mt-1 text-xs text-gray-500">
            Variant budget per run {String(info.variant_budget_per_run)} · variant effect range {String(info.variant_effect_range)} ·
            latest run {String(info.latest_run ?? 'none yet')}
          </p>
        )}
        {error && <p className="mt-2 break-words rounded bg-red-900/40 p-3 text-sm text-red-300">{error}</p>}
      </header>

      <Section title="Run a population experiment">
        <div className="grid gap-3 sm:grid-cols-[minmax(0,20rem)_1fr] sm:items-start">
          <div className="min-w-0">
            <SpeciesPicker species={speciesList} value={species} onChange={setSpecies} />
            {speciesSource === 'fallback' && (
              <p className="mt-1 text-xs text-gray-500">Backend unreachable — showing the original 151 from the local dex map.</p>
            )}
          </div>
          <div className="flex flex-wrap items-end gap-3">
          <label className="text-xs text-gray-400">Steps
            <input type="number" min={1} max={3000} value={steps} onChange={(e) => setSteps(Math.max(1, Math.min(3000, Number(e.target.value) || 1)))} className="ml-2 w-20 rounded bg-graphite-700 px-2 py-1 text-sm text-gray-200" />
          </label>
          <label className="text-xs text-gray-400">Seed
            <input type="number" value={seed} onChange={(e) => setSeed(Number(e.target.value))} className="ml-2 w-20 rounded bg-graphite-700 px-2 py-1 text-sm text-gray-200" />
          </label>
          <label className="text-xs text-gray-400">Cold deme °C
            <input type="number" value={coldTemp} onChange={(e) => setColdTemp(Number(e.target.value))} className="ml-2 w-16 rounded bg-graphite-700 px-2 py-1 text-sm text-gray-200" />
          </label>
          <label className="text-xs text-gray-400">Warm deme °C
            <input type="number" value={warmTemp} onChange={(e) => setWarmTemp(Number(e.target.value))} className="ml-2 w-16 rounded bg-graphite-700 px-2 py-1 text-sm text-gray-200" />
          </label>
          <label className="text-xs text-gray-400">Variant budget
            <input type="number" min={0} max={Number(info?.variant_budget_per_run ?? 5)} value={variantBudget} onChange={(e) => setVariantBudget(Math.max(0, Math.min(Number(info?.variant_budget_per_run ?? 5), Number(e.target.value) || 0)))} className="ml-2 w-16 rounded bg-graphite-700 px-2 py-1 text-sm text-gray-200" />
          </label>
          <button onClick={() => runSplit(false)} disabled={busy} className="rounded bg-forest-600 px-3 py-1 text-sm text-white disabled:opacity-50">
            Run split (cold vs warm, migration blocked)
          </button>
          <button onClick={() => runSplit(true)} disabled={busy} className="rounded bg-electric-600 px-3 py-1 text-sm text-white disabled:opacity-50">
            Run long split (3000 steps — speciation candidate)
          </button>
          <button onClick={runOpen} disabled={busy} className="rounded bg-graphite-600 px-3 py-1 text-sm text-white disabled:opacity-50">
            Run open forest (single deme)
          </button>
          </div>
        </div>
        {busy && <p className="mt-2 text-xs text-gray-400">{busyLabel || 'Working…'}</p>}
        {run && (
          <p className="mt-3 break-words text-xs text-gray-400">
            Run <span className="break-all">{run.run_id}</span> · {String(run.config?.species ?? species)} ·
            migration {String(run.config?.migration ?? '—')} · seed {String(run.config?.seed ?? seed)} ·
            {run.steps_run} steps · max generation {run.max_generation} · {run.births_total} sexual births ·
            census {fmtVal(run.final_census)} · pairings {run.behavior?.pairings} · hatchings {run.behavior?.hatchings} ·
            care feedings {run.behavior?.care_feedings} · variants introduced {run.variants_introduced?.length ?? 0} ·
            bottlenecks {run.bottlenecks?.length ?? 0} · migration events {run.migration?.total_events ?? 0}
          </p>
        )}
      </Section>

      <Section title="Population Genetics — allele-frequency trajectories">
        {!run && <p className="text-sm text-gray-500">No run yet. Run a split or an open forest above.</p>}
        {run && demes.map((deme) => (
          <div key={deme} className="mb-4">
            <h3 className="mb-2 text-sm font-semibold text-gray-200">Deme {deme} — upper-allele frequency per generation (n = allele copies counted)</h3>
            <div className="overflow-x-auto">
            <table className="w-full min-w-[36rem] text-left text-xs">
              <thead>
                <tr className="text-gray-500">
                  <th className="py-1">Locus</th>
                  {(freqs[deme]?.THERM?.generations || []).map((g: number) => <th key={g} className="py-1">gen {g}</th>)}
                </tr>
              </thead>
              <tbody>
                {LOCI.map((locus) => {
                  const s = freqs[deme]?.[locus]
                  if (!s) return null
                  return (
                    <tr key={locus} className="border-t border-graphite-700 text-gray-300">
                      <td className="py-1 font-mono">{locus}</td>
                      {s.frequencies.map((f: number, i: number) => (
                        <td key={i} className="py-1 font-mono">{f.toFixed(3)} <span className="text-gray-500">(n={s.n[i]})</span></td>
                      ))}
                    </tr>
                  )
                })}
              </tbody>
            </table>
            </div>
          </div>
        ))}
      </Section>

      <Section title="FST heatmap — Weir–Cockerham, per locus">
        {!run && <p className="text-sm text-gray-500">No run yet.</p>}
        {run && Object.keys(fstPairs).length === 0 && <p className="text-sm text-gray-500">FST needs two demes — run a split experiment.</p>}
        {Object.entries(fstPairs).map(([pair, per]: [string, any]) => (
          <div key={pair} className="mb-2">
            <h3 className="mb-2 text-sm font-semibold text-gray-200">Pair {pair.replace('__', ' ↔ ')}</h3>
            <div className="overflow-x-auto">
            <table className="w-full min-w-[20rem] text-left text-xs">
              <thead><tr className="text-gray-500"><th className="py-1">Locus</th><th>FST</th><th>Threshold</th><th>Above</th></tr></thead>
              <tbody>
                {LOCI.map((locus) => (
                  <tr key={locus} className="border-t border-graphite-700 text-gray-300">
                    <td className="py-1 font-mono">{locus}</td>
                    <td className="font-mono">{(per[locus] ?? 0).toFixed(3)}</td>
                    <td className="text-gray-500">0.150</td>
                    <td className={(per[locus] ?? 0) > 0.15 ? 'font-bold text-yellow-300' : 'text-gray-500'}>{(per[locus] ?? 0) > 0.15 ? 'yes' : 'no'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            </div>
          </div>
        ))}
      </Section>

      <Section title="Selection response — breeder's equation, both sides shown">
        {!run && <p className="text-sm text-gray-500">No run yet.</p>}
        {run && selection.length === 0 && <p className="text-sm text-gray-500">No generation step with sexual births yet — run longer.</p>}
        {run && selection.length > 0 && (
          <div className="overflow-x-auto">
          <table className="w-full min-w-[44rem] text-left text-xs">
            <thead><tr className="text-gray-500"><th className="py-1">Locus</th><th>Gen</th><th>S</th><th>h² used</th><th>Predicted R</th><th>Realised R</th><th>SE</th><th>Within 1 SE</th></tr></thead>
            <tbody>
              {selection.slice(0, 40).map((r: AnyObj, i: number) => (
                <tr key={i} className="border-t border-graphite-700 text-gray-300">
                  <td className="py-1 font-mono">{r.locus}</td>
                  <td>{r.generation}→{r.generation + 1}</td>
                  <td className="font-mono">{r.selection_differential?.toFixed(4)}</td>
                  <td className="font-mono">{r.h2_used} ({r.h2_source})</td>
                  <td className="font-mono">{r.predicted_response?.toFixed(4)}</td>
                  <td className="font-mono">{r.realised_response?.toFixed(4)}</td>
                  <td className="font-mono">{r.se?.toFixed(4)}</td>
                  <td>{r.within_one_se ? 'yes' : 'no'}</td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        )}
        <div className="mt-4 flex flex-wrap items-end gap-3 border-t border-graphite-700 pt-4">
          <span className="text-xs text-gray-400">G-M3-0 — energy-trait selection measurement (forest METAB/RECOV deviation):</span>
          <label className="text-xs text-gray-400">Locus
            <select value={gm30Locus} onChange={(e) => setGm30Locus(e.target.value)} className="ml-2 rounded bg-graphite-700 px-2 py-1 text-sm text-gray-200">
              <option value="METAB">METAB</option><option value="RECOV">RECOV</option>
            </select>
          </label>
          <button onClick={loadGM30} disabled={busy || !run} className="rounded bg-forest-600 px-3 py-1 text-sm text-white disabled:opacity-50">Measure G-M3-0 on this run</button>
        </div>
        {gm30 && (
          <div className="mt-3 text-xs text-gray-300">
            <p className="font-semibold text-gray-200">Locus {String(gm30.locus ?? gm30Locus)}</p>
            <p>Parent mean shift {gm30.parent_mean_shift_sd} SD · parent genetic SD ratio {gm30.parent_genetic_sd_ratio} · parent env SD ratio {gm30.parent_env_sd_ratio}</p>
            <p>Predicted slope {gm30.predicted_slope} · measured slope {gm30.measured_slope} · error {gm30.slope_prediction_error}</p>
            <p>Parent rate, lowest basal-cost quartile {gm30.parent_rate_lowest_cost_quartile} · highest {gm30.parent_rate_highest_cost_quartile}</p>
            <p className="font-semibold text-electric-300">Named pathway: {gm30.pathway}</p>
          </div>
        )}
      </Section>

      <Section title="Drift / Ne — Wright–Fisher, pedigree-measured Ne">
        {!run && <p className="text-sm text-gray-500">No run yet.</p>}
        {run && (
          <div className="text-xs text-gray-300">
            <p>Migration events in this run: {run.migration?.total_events ?? 0} (measured from recorded boundary crossings).</p>
            <p className="break-words">Bottlenecks: {run.bottlenecks?.length ? run.bottlenecks.map((b: AnyObj) => `${b.deme} at step ${b.step}: census ${b.before} → ${b.after}`).join('; ') : 'none recorded'}.</p>
            <div className="mt-3 flex flex-wrap items-end gap-3">
              <label className="text-xs text-gray-400">Locus
                <select value={driftLocus} onChange={(e) => setDriftLocus(e.target.value)} className="ml-2 rounded bg-graphite-700 px-2 py-1 text-sm text-gray-200">
                  {LOCI.map((l) => <option key={l} value={l}>{l}</option>)}
                </select>
              </label>
              <button onClick={loadDrift} disabled={busy} className="rounded bg-forest-600 px-3 py-1 text-sm text-white disabled:opacity-50">
                Measure drift / Ne
              </button>
            </div>
            <p className="mt-2 text-gray-500">
              Ne is measured from the whole recorded pedigree (the endpoint is pedigree-wide, not
              run-scoped); the replicate control re-simulates drift at that Ne for comparison.
            </p>
            {drift && (
              <div className="mt-3 space-y-1">
                <p>Pedigree Ne {fmtVal(drift.ne_measured)} · census N {fmtVal(drift.census_n)} · mean offspring k̄ {fmtVal(drift.mean_offspring_kbar)}</p>
                <p>Expected drift variance / generation {fmtVal(drift.expected_variance_per_generation)} · observed across replicates {fmtVal(drift.observed_variance_across_replicates)}</p>
                <p>
                  Observed/expected ratio {fmtVal(drift.ratio_observed_expected)} —{' '}
                  <span className={drift.within_band ? 'text-forest-300' : 'text-amber-300'}>
                    {drift.within_band ? 'within the Wright–Fisher band' : 'outside the Wright–Fisher band'}
                  </span>
                </p>
                {Array.isArray(drift.variance_trajectory) && drift.variance_trajectory.length > 0 && (
                  <p className="break-words text-gray-400">
                    Variance trajectory: {drift.variance_trajectory.map((v: number) => Number(v).toFixed(4)).join(' → ')}
                  </p>
                )}
              </div>
            )}
          </div>
        )}
      </Section>

      <Section title="Speciation Lab — deme-pair divergence">
        {!run && <p className="text-sm text-gray-500">No run yet.</p>}
        {run && divergence.length === 0 && <p className="text-sm text-gray-500">Divergence needs two demes — run a split experiment.</p>}
        {divergence.map((d: AnyObj, i: number) => (
          <div key={i} className="text-sm text-gray-300">
            <p className="text-base font-semibold">
              {d.deme_a} ↔ {d.deme_b} — status:{' '}
              <span className={d.status === 'speciation_candidate' ? 'font-bold text-yellow-300' : 'text-electric-300'}>{d.status}</span>
            </p>
            <p className="mt-2 text-xs text-gray-400">
              Thresholds (pre-registered): diverging at FST &gt; 0.15 at ≥ 4/8 loci for 3 generations; reproductively
              isolated when hybrid compatibility is below the M1 floor for ≥ 50% of sampled cross-deme pairs.
              A candidate is a report only — it never creates a species.
            </p>
            <div className="mt-3 overflow-x-auto">
            <table className="w-full min-w-[32rem] text-left text-xs">
              <thead><tr className="text-gray-500"><th className="py-1">Measure</th><th>Measured</th><th>Threshold</th><th>Met</th></tr></thead>
              <tbody>
                <tr className="border-t border-graphite-700"><td className="py-1">Loci above FST 0.15</td><td className="font-mono">{d.loci_above_threshold?.length ?? 0}/8 ({(d.loci_above_threshold || []).join(', ') || 'none'})</td><td className="font-mono">≥ 4</td><td>{(d.loci_above_threshold?.length ?? 0) >= 4 ? 'yes' : 'no'}</td></tr>
                <tr className="border-t border-graphite-700"><td className="py-1">Generations above threshold</td><td className="font-mono">{d.generations_above_threshold}</td><td className="font-mono">≥ 3</td><td>{d.generations_above_threshold >= 3 ? 'yes' : 'no'}</td></tr>
                <tr className="border-t border-graphite-700"><td className="py-1">Diverging</td><td className="font-mono">{String(d.diverging)}</td><td className="font-mono">both above</td><td>{d.diverging ? 'yes' : 'no'}</td></tr>
                <tr className="border-t border-graphite-700"><td className="py-1">Hybrid compatibility (mean score)</td><td className="font-mono">{d.hybrid_compatibility_mean}</td><td className="font-mono">—</td><td>—</td></tr>
                <tr className="border-t border-graphite-700"><td className="py-1">Hybrid pairs incompatible</td><td className="font-mono">{(d.hybrid_fraction_incompatible * 100).toFixed(0)}% of {d.hybrid_pairs_sampled} sampled</td><td className="font-mono">≥ 50%</td><td>{d.hybrid_fraction_incompatible >= 0.5 ? 'yes' : 'no'}</td></tr>
                <tr className="border-t border-graphite-700"><td className="py-1">Hybrid mechanism</td><td className="font-mono">{d.hybrid_mechanism || 'none'}</td><td className="font-mono">named</td><td>—</td></tr>
                <tr className="border-t border-graphite-700"><td className="py-1">Reproductively isolated</td><td className="font-mono">{String(d.reproductively_isolated)}</td><td className="font-mono">≥ 50% incompatible</td><td>{d.reproductively_isolated ? 'yes' : 'no'}</td></tr>
                <tr className="border-t border-graphite-700"><td className="py-1">Generations since split</td><td className="font-mono">{d.generations_since_split}</td><td className="font-mono">—</td><td>—</td></tr>
                <tr className="border-t border-graphite-700"><td className="py-1">Migration rate (measured)</td><td className="font-mono">{d.migration_rate}</td><td className="font-mono">0 when blocked</td><td>—</td></tr>
              </tbody>
            </table>
            </div>
            {d.status === 'speciation_candidate' && (
              <p className="mt-3 rounded bg-yellow-900/40 p-3 text-xs text-yellow-200">
                Speciation candidate: this deme pair crosses both pre-registered thresholds. This is a report for
                review — no new species has been created, no organism&apos;s species has changed, and no canonical
                chain has been touched.
              </p>
            )}
          </div>
        ))}
      </Section>
    </div>
  )
}
