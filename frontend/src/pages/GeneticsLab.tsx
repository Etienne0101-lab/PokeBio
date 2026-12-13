// Genetics Lab (Milestone 2) — Genetics and Heredity.
//
// Two workspaces only: Genetic Lab and Pedigree Explorer. No
// Speciation Lab, no population panel — those belong to Milestone 3
// and are NOT built here, not even as placeholders. Every number
// comes from the /api/v1/genetics API; no mock data, no random
// walks. Genotypes are synthetic (labelled speculative) and affect
// physiology only — the genotype never writes a behavior rule, a
// utility weight, or a behavior-tree node.
import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import SpeciesPicker from '../components/SpeciesPicker'
import LazyOrganism3DViewer from '../components/LazyOrganism3DViewer'
import { useSpeciesList } from '../lib/species'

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

function LocusTable({ title, summary, trace }: { title: string; summary: AnyObj | null; trace: AnyObj | null }) {
  if (!summary) return <p className="text-sm text-gray-500">No genotype loaded yet.</p>
  return (
    <div>
      <h3 className="mb-2 text-sm font-semibold text-gray-200">{title}</h3>
      <div className="overflow-x-auto">
      <table className="w-full min-w-[26rem] text-left text-xs">
        <thead>
          <tr className="text-gray-500">
            <th className="py-1">Locus</th><th>Genotype</th><th>Field</th><th>Effect</th><th>Value</th>
          </tr>
        </thead>
        <tbody>
          {LOCI.map((locus) => {
            const t = trace?.loci?.[locus] || {}
            return (
              <tr key={locus} className="border-t border-graphite-700 text-gray-300">
                <td className="py-1 font-mono">{locus}</td>
                <td className="font-mono font-bold text-electric-300">{summary[locus]}</td>
                <td>{t.field || ''}</td>
                <td>{t.effect ?? ''}</td>
                <td>{t.value ?? ''}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
      </div>
    </div>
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

export default function GeneticsLab() {
  // Picker species from the benchmark organisms (all 151 — founder
  // draws and same-species breeding work for every one). The genetics
  // seed-data `species` field is a dict of the few species with skewed
  // founder allele frequencies, not a species list; those names are
  // kept only to label which founders use skewed frequencies.
  const [skewedSpecies, setSkewedSpecies] = useState<string[]>([])
  const { species: speciesList, source: speciesSource } = useSpeciesList(() => api.listOrganisms())
  useEffect(() => {
    api.geneticsSeedData()
      .then((d: AnyObj) => setSkewedSpecies(
        d?.species && typeof d.species === 'object' ? Object.keys(d.species) : []))
      .catch(() => { /* label simply absent offline */ })
  }, [])
  const [loci, setLoci] = useState<AnyObj[]>([])
  const [speciesA, setSpeciesA] = useState('pikachu')
  const [speciesB, setSpeciesB] = useState('pikachu')
  const [seed, setSeed] = useState(42)
  const [genoA, setGenoA] = useState<AnyObj | null>(null)
  const [genoB, setGenoB] = useState<AnyObj | null>(null)
  const [cross, setCross] = useState<AnyObj | null>(null)
  const [observed, setObserved] = useState<AnyObj | null>(null)
  const [observedN, setObservedN] = useState(0)
  const [lineageId, setLineageId] = useState('')
  const [pedigree, setPedigree] = useState<AnyObj | null>(null)
  const [selectedNode, setSelectedNode] = useState<AnyObj | null>(null)
  const [heritability, setHeritability] = useState<AnyObj | null>(null)
  const [forest, setForest] = useState<AnyObj | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const [lociError, setLociError] = useState<string | null>(null)
  const [heritabilityError, setHeritabilityError] = useState<string | null>(null)
  const [breedProgress, setBreedProgress] = useState(0)
  useEffect(() => {
    api.geneticsLoci()
      .then((d) => setLoci(Array.isArray(d.loci) ? d.loci : []))
      .catch((e) => setLociError(errText(e)))
    api.geneticsHeritability().then(setHeritability)
      .catch((e) => setHeritabilityError(errText(e)))
  }, [])

  const loadFounders = async () => {
    setBusy(true); setError(null)
    try {
      const [a, b] = await Promise.all([
        api.geneticsGenotype({ species: speciesA, seed }),
        api.geneticsGenotype({ species: speciesB, seed: seed + 1 }),
      ])
      setGenoA(a); setGenoB(b); setCross(null); setObserved(null); setObservedN(0)
    } catch (e) { setError(errText(e)) } finally { setBusy(false) }
  }

  const predictCross = async () => {
    if (!genoA || !genoB) return
    setBusy(true); setError(null)
    try {
      setCross(await api.geneticsCross({
        genotype_a: genoA.genotype, genotype_b: genoB.genotype, seed,
      }))
    } catch (e) { setError(errText(e)) } finally { setBusy(false) }
  }

  const breedObserved = async (n = 40) => {
    setBusy(true); setError(null); setBreedProgress(0)
    try {
      // Observed counts must come from the same two founders the
      // predicted cross describes — draw them first if needed, and
      // pass their genotypes explicitly. Without genotype_a/b the
      // backend draws fresh founder parents on every breed call, so
      // the counts would not be comparable to the prediction.
      let a = genoA; let b = genoB
      if (!a || !b) {
        const [fa, fb] = await Promise.all([
          api.geneticsGenotype({ species: speciesA, seed }),
          api.geneticsGenotype({ species: speciesB, seed: seed + 1 }),
        ])
        a = fa; b = fb; setGenoA(fa); setGenoB(fb)
      }
      const counts: AnyObj = {}
      for (let i = 0; i < n; i++) {
        const parentA = { id: `${speciesA}_dad`, species: speciesA, sex: 'male', age_ticks: 80, mature: true, energy: 0.9, injury: 0.0, reproductive_drive: 0.8 }
        const parentB = { id: `${speciesB}_mom`, species: speciesB, sex: 'female', age_ticks: 80, mature: true, energy: 0.9, injury: 0.0, reproductive_drive: 0.8 }
        // Direct call: api.geneticsBreed cannot pass genotype_a/b
        // (shared api.ts) — same base derivation as api.ts.
        const base = import.meta.env.VITE_API_BASE || '/api/v1'
        const r = await fetch(`${base}/genetics/breed`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            species: speciesA, seed: seed + i,
            parent_a: parentA, parent_b: parentB,
            genotype_a: (a as AnyObj).genotype, genotype_b: (b as AnyObj).genotype,
          }),
        })
        if (!r.ok) {
          const body = await r.text()
          let msg = body
          try {
            const detail = JSON.parse(body)?.detail
            msg = Array.isArray(detail?.blocks)
              ? `Breeding blocked: ${detail.blocks.join('; ')}`
              : typeof detail === 'string' ? detail : body
          } catch { /* keep raw body */ }
          throw new Error(msg)
        }
        const res = await r.json()
        const summary = res.genotype_summary as AnyObj
        for (const locus of LOCI) {
          counts[locus] = counts[locus] || {}
          const gt = summary[locus]
          counts[locus][gt] = (counts[locus][gt] || 0) + 1
        }
        setBreedProgress(i + 1)
        setObserved({ ...counts }); setObservedN(i + 1)
      }
    } catch (e) { setError(errText(e)) } finally { setBusy(false) }
  }

  const loadPedigree = async () => {
    if (!lineageId.trim()) return
    setBusy(true); setError(null); setSelectedNode(null)
    try {
      setPedigree(await api.geneticsPedigree(lineageId.trim()))
    } catch (e) { setError(errText(e)) } finally { setBusy(false) }
  }

  const loadNodeGenotype = async (organismId: string) => {
    setBusy(true); setError(null)
    try {
      setSelectedNode(await api.geneticsGenotype({ organism_id: organismId }))
    } catch (e) { setError(errText(e)) } finally { setBusy(false) }
  }

  const refreshHeritability = async () => {
    try { setHeritability(await api.geneticsHeritability()) } catch (e) { setError(errText(e)) }
  }

  const runForest = async () => {
    setBusy(true); setError(null)
    try {
      const res = await api.runGeneticsForest(200, 42)
      setForest(res)
      await refreshHeritability()
    } catch (e) { setError(errText(e)) } finally { setBusy(false) }
  }

  const ibdPairs: AnyObj[] = pedigree?.ibd_pairs || []
  const flagged = ibdPairs.filter((p) => p.ibd >= 0.125)

  return (
    <div className="min-w-0 space-y-6 p-4 sm:p-6">
      <header>
        <h1 className="text-2xl font-bold text-forest-300">Genetics Lab</h1>
        <p className="text-sm text-gray-400">
          Milestone 2 — Genetics and Heredity. Synthetic diploid genome (8 loci), Mendelian segregation,
          genotype→phenotype map, tskit pedigree, measured heritability. All values are synthetic models,
          labelled speculative — not real Pokémon genetics. No selection inside M2: inheritance is recorded
          and heritability measured; selection stays in the v1.1 shadow sim.
        </p>
        {error && <p className="mt-2 break-words rounded bg-red-900/40 p-3 text-sm text-red-300">{error}</p>}
      </header>

      <Section title="Genetic Lab — founders">
        <div className="grid gap-3 sm:grid-cols-2">
          <SpeciesPicker species={speciesList} value={speciesA}
            onChange={(v) => { setSpeciesA(v); setGenoA(null); setCross(null); setObserved(null); setObservedN(0) }} label="Parent A" />
          <SpeciesPicker species={speciesList} value={speciesB}
            onChange={(v) => { setSpeciesB(v); setGenoB(null); setCross(null); setObserved(null); setObservedN(0) }} label="Parent B" />
        </div>
        <div className="mt-4 max-w-3xl"><LazyOrganism3DViewer species={speciesA} compact title={`${speciesA} — parent A in 3D`} /></div>
        {speciesSource === 'fallback' && (
          <p className="mt-1 text-xs text-gray-500">Backend unreachable — showing the original 151 from the local dex map.</p>
        )}
        {skewedSpecies.length > 0 && (
          <p className="mt-1 break-words text-xs text-gray-500">
            Founder allele frequencies are skewed for {skewedSpecies.join(', ')} (seed data);
            every other species draws from the default frequencies.
          </p>
        )}
        <div className="mt-3 flex flex-wrap items-end gap-3">
          <label className="text-xs text-gray-400">Seed
            <input type="number" value={seed} onChange={(e) => { setSeed(Number(e.target.value)); setGenoA(null); setGenoB(null); setCross(null); setObserved(null); setObservedN(0) }} className="ml-2 w-20 rounded bg-graphite-700 px-2 py-1 text-sm text-gray-200" />
          </label>
          <button onClick={loadFounders} disabled={busy} className="rounded bg-forest-600 px-3 py-1 text-sm text-white disabled:opacity-50">
            Draw founder genotypes
          </button>
          <button onClick={predictCross} disabled={busy || !genoA || !genoB} className="rounded bg-electric-600 px-3 py-1 text-sm text-white disabled:opacity-50">
            Predict offspring distribution
          </button>
          <button onClick={() => breedObserved(40)} disabled={busy} className="rounded bg-graphite-600 px-3 py-1 text-sm text-white disabled:opacity-50">
            {busy && breedProgress > 0 ? `Breeding… ${breedProgress}/40` : 'Breed 40× and count observed'}
          </button>
        </div>
        <p className="mt-2 text-xs text-gray-500">
          Observed counts breed the two displayed founders (drawn first if needed) through the guarded
          /genetics/breed endpoint, so they are directly comparable to the predicted cross.
          Cross-species pairs still have to pass the egg-group guard.
        </p>
        <div className="mt-4 grid gap-4 md:grid-cols-2">
          <LocusTable title={`Parent A — ${genoA?.species ?? speciesA}`} summary={genoA?.summary || null} trace={genoA?.trace || null} />
          <LocusTable title={`Parent B — ${genoB?.species ?? speciesB}`} summary={genoB?.summary || null} trace={genoB?.trace || null} />
        </div>
        {genoA && (
          <div className="mt-4 text-xs text-gray-400">
            <p>Genotype→phenotype trace (Parent A): inherited temp tolerance {genoA.inherited_params?.temp_tolerance_c} °C,
              max speed {genoA.inherited_params?.max_speed_ms} m/s, basal cost {genoA.inherited_params?.basal_metabolic_cost},
              boldness {genoA.personality_overrides?.boldness}, sociability {genoA.personality_overrides?.sociability}.</p>
            <p className="mt-1">Size multiplier {genoA.trace?.size_multiplier} × speed factor {genoA.trace?.size_speed_factor} — larger is slower.</p>
          </div>
        )}
      </Section>

      {(cross || observed) && (
        <Section title="Predicted vs observed offspring distribution">
          <p className="mb-3 text-xs text-gray-400">
            Mendelian prediction per locus (no birth) beside observed counts from {observedN} real breed calls
            of the same two founders through the guarded /genetics/breed endpoint.
            Expected 1:2:1 for a heterozygous × heterozygous cross.
            {!cross && ' Predict the cross above to fill the prediction column.'}
            {cross && !observed && ' Breed 40× above to fill the observed column.'}
          </p>
          <div className="overflow-x-auto">
          <table className="w-full min-w-[34rem] text-left text-xs">
            <thead>
              <tr className="text-gray-500">
                <th className="py-1">Locus</th><th>Predicted</th><th>Observed (n={observedN})</th><th>Expected trait mean</th>
              </tr>
            </thead>
            <tbody>
              {LOCI.map((locus) => (
                <tr key={locus} className="border-t border-graphite-700 text-gray-300">
                  <td className="py-1 font-mono">{locus}</td>
                  <td>{cross ? Object.entries(cross.probabilities[locus] || {}).map(([gt, p]) => `${gt} ${(p as number).toFixed(2)}`).join('  ') : '—'}</td>
                  <td>{observed?.[locus] ? Object.entries(observed[locus]).map(([gt, c]) => `${gt} ${c}`).join('  ') : '—'}</td>
                  <td>{cross ? `${cross.expected_traits?.[locus]?.mean ?? ''} (min ${cross.expected_traits?.[locus]?.min ?? ''}, max ${cross.expected_traits?.[locus]?.max ?? ''})` : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        </Section>
      )}

      <Section title="Locus registry — 8 loci, no ninth">
        <p className="mb-3 text-xs text-gray-400">
          Each locus maps to exactly one existing PhysiologyParams / Personality field. No locus for electrical
          output or specialized organs. No linkage in M2 (independent assortment only).
        </p>
        {lociError && <p className="mb-2 break-words text-sm text-red-400">Locus registry unavailable: {lociError}</p>}
        {!lociError && loci.length === 0 && <p className="mb-2 text-sm text-gray-500">Loading locus registry…</p>}
        <div className="overflow-x-auto">
        <table className="w-full min-w-[36rem] text-left text-xs">
          <thead>
            <tr className="text-gray-500"><th className="py-1">Locus</th><th>Trait</th><th>Field</th><th>Model</th><th>Base</th></tr>
          </thead>
          <tbody>
            {loci.map((r) => (
              <tr key={r.locus} className="border-t border-graphite-700 text-gray-300">
                <td className="py-1 font-mono">{r.locus}</td>
                <td>{r.trait}</td>
                <td className="font-mono">{r.field}</td>
                <td>{r.model}</td>
                <td>{r.base} {r.unit}</td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      </Section>

      <Section title="Pedigree Explorer — tskit pedigree">
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-xs text-gray-400">Lineage ID
            <input value={lineageId} onChange={(e) => setLineageId(e.target.value)} placeholder="lin_..." className="ml-2 w-56 max-w-full min-w-0 rounded bg-graphite-700 px-2 py-1 text-sm text-gray-200" />
          </label>
          <button onClick={loadPedigree} disabled={busy || !lineageId.trim()} className="rounded bg-forest-600 px-3 py-1 text-sm text-white disabled:opacity-50">Load pedigree</button>
          <span className="text-xs text-gray-500">Tip: breed in the Evolution Lab or Genetic Lab, then paste the returned lineage_id here.</span>
        </div>
        {!pedigree && <p className="mt-3 text-sm text-gray-500">No pedigree loaded yet.</p>}
        {pedigree && (
          <div className="mt-4">
            <p className="text-xs text-gray-400">
              Focal organism {pedigree.focal_organism} ({pedigree.species}) — {pedigree.nodes?.length || 0} organisms,{' '}
              {pedigree.edges?.length || 0} parent links, tskit {pedigree.tskit?.individuals} individuals /{' '}
              {pedigree.tskit?.nodes} nodes / {pedigree.tskit?.edges} edges. {flagged.length} IBD pair(s) ≥ 0.125 highlighted.
            </p>
            <div className="mt-3 grid gap-4 md:grid-cols-2">
              <div>
                <h3 className="mb-2 text-sm font-semibold text-gray-200">Pedigree tree (click a node for its genotype)</h3>
                <ul className="max-h-64 space-y-1 overflow-auto text-xs">
                  {(pedigree.nodes || []).map((n: AnyObj) => (
                    <li key={n.organism_id}>
                      <button onClick={() => loadNodeGenotype(n.organism_id)} className="max-w-full break-all rounded px-2 py-1 text-left font-mono text-electric-300 hover:bg-graphite-700">
                        {n.organism_id} · gen {n.generation} · {Object.values(n.genotype || {}).join(' ')}
                      </button>
                    </li>
                  ))}
                </ul>
                <h3 className="mb-2 mt-4 text-sm font-semibold text-gray-200">Parent links</h3>
                <ul className="max-h-32 space-y-1 overflow-auto text-xs text-gray-400">
                  {(pedigree.edges || []).map((e: AnyObj, i: number) => (
                    <li key={i} className="break-all font-mono">{e.from} → {e.to}</li>
                  ))}
                </ul>
              </div>
              <div>
                <h3 className="mb-2 text-sm font-semibold text-gray-200">IBD pairs (coancestry: full sibs 0.5, half sibs 0.25)</h3>
                <ul className="max-h-64 space-y-1 overflow-auto text-xs">
                  {ibdPairs.length === 0 && <li className="text-gray-500">No related pairs in this family.</li>}
                  {ibdPairs.map((p: AnyObj, i: number) => (
                    <li key={i} className={p.ibd >= 0.125 ? 'break-all rounded bg-yellow-900/40 px-2 py-1 font-mono text-yellow-200' : 'break-all px-2 py-1 font-mono text-gray-400'}>
                      {p.a} ↔ {p.b}: IBD {p.ibd}{p.ibd >= 0.25 ? ' — would block a pairing' : p.ibd >= 0.125 ? ' — flagged, score reduced' : ''}
                    </li>
                  ))}
                </ul>
                {selectedNode && (
                  <div className="mt-4 rounded border border-graphite-700 p-3 text-xs text-gray-300">
                    <h3 className="mb-2 text-sm font-semibold text-gray-200">Selected: {selectedNode.organism_id}</h3>
                    <p className="font-mono">{Object.entries(selectedNode.summary || {}).map(([l, g]) => `${l}:${g}`).join('  ')}</p>
                    <p className="mt-1">Temp tolerance {selectedNode.inherited_params?.temp_tolerance_c} °C · max speed {selectedNode.inherited_params?.max_speed_ms} m/s</p>
                  </div>
                )}
              </div>
            </div>
          </div>
        )}
      </Section>

      <Section title="Heritability — parent-offspring regression (measured, never assumed)">
        <div className="flex flex-wrap items-center gap-3">
          <button onClick={refreshHeritability} disabled={busy} className="rounded bg-graphite-600 px-3 py-1 text-sm text-white disabled:opacity-50">Refresh</button>
          <button onClick={runForest} disabled={busy} className="rounded bg-forest-600 px-3 py-1 text-sm text-white disabled:opacity-50">
            Run Living Forest with genetics (200 steps, seed 42)
          </button>
          <span className="text-xs text-gray-500">
            h² is the regression slope with n and SE — never a bare number. The regression runs on measured
            phenotypes (genetic value plus seeded environmental deviation), so additive loci are expected
            ≈ 0.5 under random mating; THERM (partial dominance) ≈ 0.4–0.5.
          </span>
        </div>
        {heritabilityError && !heritability && (
          <p className="mt-3 break-words text-sm text-red-400">Heritability unavailable: {heritabilityError}</p>
        )}
        {!heritability && !heritabilityError && <p className="mt-3 text-sm text-gray-500">Loading heritability…</p>}
        {heritability && (
          <div className="mt-3 overflow-x-auto">
          <table className="w-full min-w-[24rem] text-left text-xs">
            <thead>
              <tr className="text-gray-500"><th className="py-1">Trait</th><th>h² (slope)</th><th>n</th><th>SE</th><th>r</th></tr>
            </thead>
            <tbody>
              {Object.entries(heritability.traits || {}).map(([trait, v]: [string, any]) => (
                <tr key={trait} className="border-t border-graphite-700 text-gray-300">
                  <td className="py-1 font-mono">{trait}</td>
                  <td>{v.h2 ?? '—'}</td>
                  <td>{v.n}</td>
                  <td>{v.se ?? '—'}</td>
                  <td>{v.r ?? '—'}{v.note ? <span className="text-gray-500"> ({v.note})</span> : null}</td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        )}
        <p className="mt-2 break-words text-xs text-gray-500">
          Births recorded: {heritability?.births_recorded ?? '—'} (n for regression: {heritability?.n_births ?? '—'}).
          {heritability?.note ? ` ${String(heritability.note)}` : ''}
        </p>
        {forest && (
          <p className="mt-2 text-xs text-gray-400">
            Living Forest run: {forest.evolution?.stats?.pairings} pairings, {forest.evolution?.stats?.hatchings} hatchings,{' '}
            {forest.evolution?.stats?.care_feedings} care feedings, {forest.genetics?.births_recorded_in_run} births recorded,{' '}
            {forest.genetics?.locus_mutations_total} locus mutations in the pedigree.
          </p>
        )}
      </Section>
    </div>
  )
}
