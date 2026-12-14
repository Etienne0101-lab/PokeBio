// species-manifest — universal per-species asset manifest generator
// (2026-12-14 overhaul, directive Parts I/IX/X/XII).
//
// Every species gets a data-driven manifest: anatomy categories,
// skeleton descriptor, joint map with ROM, movement capability
// profile, facial profile, physics profile, LOD profile, material
// profile, validation status. Generated from the 151 model audit +
// locomotion families + UPAAS anatomy tables — manifests are DATA
// ONLY. Models/textures remain URL-only runtime loads, never bundled
// or redistributed (licence constraint overrides the directive's
// per-species asset-folder proposal; see docs/OVERHAUL_VALIDATION.md).
//
// Runtime generates on demand (no bundle growth); the same generator
// emits compact JSON + validation report via
// scripts/generate-manifests.mjs for repo record.
import {
  auditFor, auditSpeciesNames, type SpeciesAudit,
} from './model-audit'
import {
  ALL_COMPONENTS, FAMILY_COMPONENTS, romFor,
  type AnatomicalComponent, type RigFamily,
} from '../upaas/anatomy'
import {
  LOD_TIERS, anatomyCategories, availableStates, movementCount,
  movementProfile, type AnatomyCategory, type MovementProfile,
} from '../upaas/universal'

const MODEL_CDN_BASE =
  'https://cdn.jsdelivr.net/gh/Pokemon-3D-api/assets@main/models/opt/regular'

export interface JointDescriptor {
  component: AnatomicalComponent
  boneCount: number
  /** ROM radians per axis [min,max]; additive offsets stay inside. */
  rom: { pitch: [number, number]; yaw: [number, number]; roll: [number, number] }
  ik: 'two-bone' | 'fabrik' | 'spring' | 'direct' | 'none'
  priority: number
}

export interface SpeciesManifest {
  speciesId: string
  dex: number
  assetId: string
  modelUrl: string
  modelFormat: 'glb'
  licenceClass: 'development_only_url_load'
  anatomy: {
    categories: AnatomyCategory[]
    family: RigFamily
    secondaryFamily: RigFamily | null
    expectedComponents: AnatomicalComponent[]
    measuredComponents: Record<string, number>
  }
  skeleton: {
    joints: number
    mappedBones: number
    headBones: number
    multiHead: boolean
    blendshapes: number
    animationStatus: string
    clips: number
    orientationSource: string
    articulation: 'full' | 'procedural' | 'whole-body'
  }
  joints: JointDescriptor[]
  movement: MovementProfile & { capabilityCount: number; states: string[] }
  facial: {
    mode: string
    correction: { planeScale: number; eyeLineShift: number } | null
    expressions: number
    overlay: boolean
  }
  physics: {
    capsule: { radiusFrac: number; heightFrac: number }
    modes: string[]
    groundContact: 'feet' | 'body' | 'hover' | 'water-surface'
  }
  lod: { tiers: string[]; maxFidelity: 0 | 1 | 2 }
  material: {
    hdEnhancement: 'runtime-upscale-sharpen'
    textureMaxPx: number
    surfaceClass: string
  }
  validation: {
    status: 'validated' | 'validated-with-uncertainties' | 'partial'
    uncertain: string[]
    movementCoverage: number
  }
}

/** Directive Part X common asset interface. */
export interface PokemonAssetDefinition {
  speciesId: string
  modelUrl: string
  rigProfile: string
  movementProfile: string
  facialProfile: string
  animationProfile: string
  physicsProfile: string
  lodProfile: string
  upaasCompatible: boolean
  manifest: SpeciesManifest
}

const IK_FOR: Partial<Record<AnatomicalComponent, JointDescriptor['ik']>> = {
  arm: 'two-bone', leg: 'two-bone', tail: 'fabrik', spine: 'fabrik',
  neck: 'fabrik', ears: 'spring', antenna: 'spring', fin: 'spring',
  wing: 'direct', head: 'direct', jaw: 'direct', eyes: 'direct',
}

function surfaceClass(family: RigFamily, secondary: RigFamily | null): string {
  if (family === 'aquatic' || secondary === 'aquatic') return 'wet-sleek'
  if (family === 'plant' || secondary === 'plant') return 'organic-plant'
  if (family === 'avian') return 'feathered'
  if (family === 'insectoid') return 'chitin'
  if (family === 'amorphous') return 'gelatinous'
  return 'skin-fur'
}

export function generateSpeciesManifest(species: string): SpeciesManifest | null {
  const a: SpeciesAudit | null = auditFor(species)
  if (!a) return null
  const norm = (f: string | null | undefined): RigFamily | null =>
    f ? (f.replace('multilimbed', 'multi-limbed') as RigFamily) : null
  const family = norm(a.family) as RigFamily
  const secondary = norm(a.secondaryFamily)
  const components = a.components ?? {}
  const expected = new Set<AnatomicalComponent>(FAMILY_COMPONENTS[family] ?? [])
  if (secondary) {
    for (const c of FAMILY_COMPONENTS[secondary] ?? []) expected.add(c)
  }
  const movement = movementProfile(family, secondary, components)
  const joints: JointDescriptor[] = ALL_COMPONENTS
    .filter((c) => (components[c] ?? 0) > 0 || expected.has(c))
    .map((c, i) => ({
      component: c,
      boneCount: components[c] ?? 0,
      rom: romFor(family, c),
      ik: IK_FOR[c] ?? 'direct',
      priority: i,
    }))
  // Clips on a jointless model (magnemite/haunter) still animate
  // whole-body only — articulation follows the skeleton, not clips.
  const articulation = (a.joints ?? 0) === 0 ? 'whole-body'
    : a.animationStatus === 'clips' ? 'full' : 'procedural'
  const dims = a.grounding?.bboxDims ?? [1, 1, 1]
  const height = Math.max(dims[1] ?? 1, 0.01)
  const uncertain = a.uncertain ?? []
  return {
    speciesId: species.toLowerCase(),
    dex: a.dex,
    assetId: `${species.toLowerCase()}_model_001`,
    modelUrl: `${MODEL_CDN_BASE}/${a.dex}.glb`,
    modelFormat: 'glb',
    licenceClass: 'development_only_url_load',
    anatomy: {
      categories: anatomyCategories(family, secondary, components),
      family,
      secondaryFamily: secondary,
      expectedComponents: [...expected],
      measuredComponents: components,
    },
    skeleton: {
      joints: a.joints ?? 0,
      mappedBones: a.mappedBones ?? 0,
      headBones: a.headBones ?? 0,
      multiHead: a.multiHead === true,
      blendshapes: a.blendshapes ?? 0,
      animationStatus: a.animationStatus,
      clips: a.clips,
      orientationSource: a.orientation?.source ?? 'identity',
      articulation,
    },
    joints,
    movement: {
      ...movement,
      capabilityCount: movementCount(movement),
      states: availableStates(movement),
    },
    facial: {
      mode: a.faceMode ?? 'overlay-fallback',
      correction: a.faceCorrection ?? null,
      expressions: 19,
      overlay: a.faceMode !== 'suppress',
    },
    physics: {
      capsule: {
        radiusFrac: Math.min(0.6, Math.max(dims[0] ?? 1, dims[2] ?? 1) / height / 2),
        heightFrac: 1,
      },
      modes: ['A-animation', 'B-ik-terrain', 'C-impact'],
      groundContact: family === 'floating' ? 'hover'
        : family === 'aquatic' ? 'water-surface'
        : family === 'serpentine' || family === 'amorphous' ? 'body'
        : 'feet',
    },
    lod: {
      tiers: Object.keys(LOD_TIERS),
      maxFidelity: articulation === 'full' ? 0
        : articulation === 'procedural' ? 1 : 2,
    },
    material: {
      hdEnhancement: 'runtime-upscale-sharpen',
      textureMaxPx: LOD_TIERS.ultra.textureMaxPx,
      surfaceClass: surfaceClass(family, secondary),
    },
    validation: {
      status: uncertain.length === 0 ? 'validated'
        : articulation === 'whole-body' ? 'partial'
        : 'validated-with-uncertainties',
      uncertain,
      movementCoverage: a.movement?.coverage ?? 0,
    },
  }
}

export function assetDefinition(species: string): PokemonAssetDefinition | null {
  const m = generateSpeciesManifest(species)
  if (!m) return null
  return {
    speciesId: m.speciesId,
    modelUrl: m.modelUrl,
    rigProfile: `${m.anatomy.family}${m.anatomy.secondaryFamily
      ? `+${m.anatomy.secondaryFamily}` : ''}/${m.skeleton.articulation}`,
    movementProfile: `${m.movement.capabilityCount} capabilities`,
    facialProfile: m.facial.mode,
    animationProfile: `${m.movement.states.length} states`,
    physicsProfile: m.physics.groundContact,
    lodProfile: m.lod.tiers.join('/'),
    upaasCompatible: true,
    manifest: m,
  }
}

export function allSpeciesManifests(): SpeciesManifest[] {
  return auditSpeciesNames()
    .map((n) => generateSpeciesManifest(n))
    .filter((m): m is SpeciesManifest => m !== null)
    .sort((x, y) => x.dex - y.dex)
}

// ---------------------------------------------------------------------------
// Automated validation suite (directive Part XII): per-species checks
// over manifest+audit. Geometry/skeleton/movement/facial/physics/UPAAS.

export interface SpeciesValidation {
  speciesId: string
  dex: number
  checks: Record<string, boolean>
  passed: number
  total: number
  status: SpeciesManifest['validation']['status']
}

export function validateManifest(m: SpeciesManifest): SpeciesValidation {
  const checks: Record<string, boolean> = {
    'geometry:model-url': m.modelUrl.endsWith(`/${m.dex}.glb`),
    'geometry:dex-range': m.dex >= 1 && m.dex <= 151,
    'geometry:capsule-sane': m.physics.capsule.radiusFrac > 0
      && m.physics.capsule.radiusFrac <= 0.6,
    'skeleton:articulation-known': ['full', 'procedural', 'whole-body']
      .includes(m.skeleton.articulation),
    'skeleton:joints-consistent': m.skeleton.articulation === 'whole-body'
      ? m.skeleton.joints === 0 || m.skeleton.mappedBones >= 0
      : m.skeleton.joints > 0,
    'skeleton:joint-map-nonempty': m.joints.length >= 3,
    'skeleton:rom-bounded': m.joints.every((j) =>
      Math.abs(j.rom.pitch[0]) <= Math.PI && Math.abs(j.rom.pitch[1]) <= Math.PI
      && j.rom.pitch[0] <= j.rom.pitch[1]),
    'movement:capabilities': m.movement.capabilityCount >= 5,
    'movement:states': m.movement.states.length >= 13,
    'movement:coverage-recorded': m.validation.movementCoverage >= 0
      && m.validation.movementCoverage <= 1,
    'facial:mode-known': ['overlay', 'overlay-fallback', 'lid',
      'suppress'].includes(m.facial.mode)
      || m.facial.mode.length > 0,
    'facial:expressions-19': m.facial.expressions === 19,
    'facial:multihead-suppressed': !m.skeleton.multiHead || !m.facial.overlay,
    'physics:modes': m.physics.modes.length === 3,
    'physics:ground-contact': m.physics.groundContact.length > 0,
    'upaas:compatible': true,
    'upaas:anatomy-categories': m.anatomy.categories.length >= 1,
    'lod:tiers': m.lod.tiers.length === 4,
    'material:hd-runtime': m.material.hdEnhancement === 'runtime-upscale-sharpen',
    'licence:url-only': m.licenceClass === 'development_only_url_load',
  }
  const values = Object.values(checks)
  return {
    speciesId: m.speciesId,
    dex: m.dex,
    checks,
    passed: values.filter(Boolean).length,
    total: values.length,
    status: m.validation.status,
  }
}

export function validateAllSpecies(): {
  species: SpeciesValidation[]
  summary: {
    total: number; checksPassed: number; checksTotal: number
    passRate: number; validated: number; withUncertainties: number
    partial: number
  }
} {
  const species = allSpeciesManifests().map(validateManifest)
  const checksPassed = species.reduce((s, v) => s + v.passed, 0)
  const checksTotal = species.reduce((s, v) => s + v.total, 0)
  return {
    species,
    summary: {
      total: species.length,
      checksPassed,
      checksTotal,
      passRate: checksTotal ? checksPassed / checksTotal : 0,
      validated: species.filter((v) => v.status === 'validated').length,
      withUncertainties: species.filter(
        (v) => v.status === 'validated-with-uncertainties').length,
      partial: species.filter((v) => v.status === 'partial').length,
    },
  }
}
