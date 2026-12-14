// generate-manifests — emit compact per-species universal manifests
// (data only; models URL-only) + machine-readable validation report.
// Usage: node scripts/generate-manifests.mjs
// Bundles the TS generator with esbuild (same pattern as selftest),
// runs it, writes:
//   src/organism3d/assets/species-manifests.json
//   src/organism3d/assets/validation-report.json
import { execFileSync } from 'node:child_process'
import { writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const root = join(here, '..')
const bundle = '/tmp/pokebio-manifest-gen.mjs'
execFileSync(join(root, 'node_modules/.bin/esbuild'), [
  join(root, 'src/organism3d/assets/species-manifest.ts'),
  '--bundle', '--platform=node', '--format=esm', `--outfile=${bundle}`,
], { stdio: 'inherit' })

const gen = await import(bundle)
const manifests = gen.allSpeciesManifests()
const validation = gen.validateAllSpecies()

const compact = {
  schema: 'pokebio.species_manifests/v1',
  generated: new Date().toISOString().slice(0, 10),
  note: 'Data-only manifests generated from 151 model audit; '
    + 'models/textures URL-only, never bundled (licence).',
  count: manifests.length,
  species: Object.fromEntries(manifests.map((m) => [m.speciesId, m])),
}
writeFileSync(join(root, 'src/organism3d/assets/species-manifests.json'),
  JSON.stringify(compact))
writeFileSync(join(root, 'src/organism3d/assets/validation-report.json'),
  JSON.stringify({
    schema: 'pokebio.overhaul_validation/v1',
    generated: compact.generated,
    summary: validation.summary,
    species: validation.species,
  }))
console.log(`manifests: ${manifests.length} species`)
console.log('validation:', JSON.stringify(validation.summary))
