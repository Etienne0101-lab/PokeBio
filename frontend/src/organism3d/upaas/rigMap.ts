// UPAAS runtime rig mapping — inspect a loaded GLB skeleton and map its
// bones to the universal anatomical vocabulary.
//
// Game/fan skeletons use wildly inconsistent bone names, so mapping is
// layered: explicit name patterns first (high confidence), then
// structural heuristics (chain position/depth) at low confidence.
// Unmapped models degrade honestly to whole-body procedural expression,
// labelled in the capability report — never silently faked.
import * as THREE from 'three'
import type { AnatomicalComponent } from './anatomy'

export interface MappedBone {
  bone: THREE.Bone
  name: string
  component: AnatomicalComponent
  side: -1 | 0 | 1
  /** 0..1 mapping confidence (name match high, heuristic low). */
  confidence: number
  depth: number
  restEuler: THREE.Euler
}

export interface BlendshapeControl {
  mesh: THREE.Mesh
  index: number
  name: string
  /** Semantic guess: blink/jaw/mouth/brow/cheek/other. */
  semantic: 'blink' | 'jaw' | 'mouth' | 'brow' | 'cheek' | 'other'
  side: -1 | 0 | 1
}

export interface RigMap {
  bones: MappedBone[]
  byComponent: Partial<Record<AnatomicalComponent, MappedBone[]>>
  /** Ordered chains (root->tip) for FABRIK/spring secondary motion. */
  chains: Partial<Record<'tail' | 'spine' | 'neck' | 'antenna' | 'appendage', MappedBone[]>>
  blendshapes: BlendshapeControl[]
  totalBones: number
  mappedBones: number
  /** Mean confidence over mapped bones, 0 when none. */
  meanConfidence: number
  /** True when nothing mapped: whole-body fallback only. */
  wholeBodyFallback: boolean
  summary: string
}

const PATTERNS: { component: AnatomicalComponent; re: RegExp; confidence: number }[] = [
  { component: 'jaw', re: /jaw|mandible|chin|beak_?lower|lower_?beak/i, confidence: 0.95 },
  { component: 'eyes', re: /eye(?!lid)|eyeball|pupil|iris/i, confidence: 0.9 },
  { component: 'ears', re: /ear(?!th)|pinna/i, confidence: 0.9 },
  { component: 'antenna', re: /antenna|feeler|horn(?!s$)/i, confidence: 0.85 },
  { component: 'whisker', re: /whisker|barbel|moustache|mustache/i, confidence: 0.9 },
  { component: 'wing', re: /wing|pinion|feather|alula|patagium|primary_?feather/i, confidence: 0.9 },
  { component: 'fin', re: /fin|flipper|dorsal|pectoral|caudal/i, confidence: 0.85 },
  { component: 'tail', re: /tail|caudal_?spine/i, confidence: 0.9 },
  { component: 'head', re: /head|skull|cranium|beak(?!_?lower)/i, confidence: 0.9 },
  { component: 'neck', re: /neck|cervical/i, confidence: 0.9 },
  { component: 'hand', re: /hand|wrist|finger|claw_?hand|paw_?front/i, confidence: 0.85 },
  { component: 'foot', re: /foot|ankle|toe|talon|hoof/i, confidence: 0.85 },
  { component: 'arm', re: /arm|shoulder|elbow|forearm|upper_?arm|humerus|upper_?limb/i, confidence: 0.85 },
  { component: 'leg', re: /leg|thigh|knee|shin|calf|femur|tibia|fibula|hip_?leg|hind|foreleg|rear_?leg/i, confidence: 0.85 },
  { component: 'spine', re: /spine|vertebra|back|chest|ribcage|thorax/i, confidence: 0.85 },
  { component: 'torso', re: /torso|pelvis|hips?|waist|root|body|abdomen|belly|shell|bulb/i, confidence: 0.7 },
  { component: 'appendage', re: /tentacle|vine|tendril|stalk|stem|leaf|petal|arm_?extra/i, confidence: 0.75 },
]

const LEFT_RE = /(^|[^a-z])(l|left)([^a-z]|$)|_l$|\.l$|[a-z]L$|left/i
const RIGHT_RE = /(^|[^a-z])(r|right)([^a-z]|$)|_r$|\.r$|[a-z]R$|right/i
// Game skeletons prefix sides directly onto the component with no
// separator and a capitalised component: LEar1_5, RArm, LFeelerC01_26,
// "038 LArm". The separator regexes above never matched those, so every
// paired bone reported side 0 (blink L/R, ear side, limb side all
// degraded). Match an L/R prefix followed by a capitalised component.
const SIDE_PREFIX_RE = /(?:^|[\s_\d])([LR])(?=[A-Z])/

function sideOf(name: string): -1 | 0 | 1 {
  const prefix = SIDE_PREFIX_RE.exec(name)
  if (prefix) return prefix[1] === 'L' ? -1 : 1
  if (LEFT_RE.test(name)) return -1
  if (RIGHT_RE.test(name)) return 1
  return 0
}

function depthOf(obj: THREE.Object3D): number {
  let d = 0
  let n: THREE.Object3D | null = obj
  while (n?.parent) { d += 1; n = n.parent }
  return d
}

function blendshapeSemantic(name: string): BlendshapeControl['semantic'] {
  if (/blink|eye.*clos|lid/i.test(name)) return 'blink'
  if (/jaw|mouth.*open|open.*mouth/i.test(name)) return 'jaw'
  if (/smile|frown|mouth|lip/i.test(name)) return 'mouth'
  if (/brow|forehead/i.test(name)) return 'brow'
  if (/cheek|puff/i.test(name)) return 'cheek'
  return 'other'
}

/** Inspect a loaded model instance and build its anatomical rig map. */
export function mapRig(root: THREE.Object3D): RigMap {
  const bones: MappedBone[] = []
  const blendshapes: BlendshapeControl[] = []
  let totalBones = 0
  const allBones: THREE.Bone[] = []

  root.traverse((obj) => {
    const bone = obj as THREE.Bone
    if (bone.isBone) { totalBones += 1; allBones.push(bone) }
    const mesh = obj as THREE.Mesh
    if (mesh.isMesh && mesh.morphTargetDictionary && mesh.morphTargetInfluences) {
      for (const [name, index] of Object.entries(mesh.morphTargetDictionary)) {
        blendshapes.push({
          mesh, index, name,
          semantic: blendshapeSemantic(name),
          side: sideOf(name),
        })
      }
    }
  })

  for (const bone of allBones) {
    const name = bone.name || ''
    const hit = PATTERNS.find((p) => p.re.test(name))
    if (!hit) continue
    bones.push({
      bone, name, component: hit.component, side: sideOf(name),
      confidence: hit.confidence, depth: depthOf(bone),
      restEuler: bone.rotation.clone(),
    })
  }

  // Structural heuristic (low confidence): if no head was named, the
  // highest deep bone is probably the head; if no tail, a long chain
  // extending behind the torso probably is one. Only when a skeleton
  // exists but names gave us almost nothing.
  if (totalBones >= 4 && bones.length < 3) {
    root.updateMatrixWorld(true)
    const pos = new THREE.Vector3()
    const placed = allBones.map((bone) => {
      bone.getWorldPosition(pos)
      return { bone, p: pos.clone(), depth: depthOf(bone) }
    })
    const mapped = new Set(bones.map((b) => b.bone))
    const highest = [...placed]
      .filter((x) => !mapped.has(x.bone))
      .sort((a, b) => b.p.y - a.p.y)[0]
    if (highest && !bones.some((b) => b.component === 'head')) {
      bones.push({
        bone: highest.bone, name: highest.bone.name || '(unnamed)',
        component: 'head', side: 0, confidence: 0.35,
        depth: highest.depth, restEuler: highest.bone.rotation.clone(),
      })
    }
  }

  const byComponent: RigMap['byComponent'] = {}
  for (const b of bones) {
    (byComponent[b.component] ??= []).push(b)
  }
  for (const list of Object.values(byComponent)) {
    list?.sort((a, b) => a.depth - b.depth)
  }
  const chains: RigMap['chains'] = {}
  for (const key of ['tail', 'spine', 'neck', 'antenna', 'appendage'] as const) {
    const list = byComponent[key]
    if (list && list.length >= 2) chains[key] = list
  }
  const meanConfidence = bones.length
    ? bones.reduce((s, b) => s + b.confidence, 0) / bones.length : 0
  const wholeBodyFallback = bones.length === 0
  const components = Object.keys(byComponent)
  const summary = wholeBodyFallback
    ? totalBones === 0
      ? 'static model — whole-body procedural expression only'
      : `${totalBones} bones, none anatomically mapped — whole-body fallback`
    : `${bones.length}/${totalBones} bones mapped (${components.join(', ')})`
      + ` · confidence ${meanConfidence.toFixed(2)}`
      + (blendshapes.length ? ` · ${blendshapes.length} blendshapes` : ' · no blendshapes')
  return {
    bones, byComponent, chains, blendshapes,
    totalBones, mappedBones: bones.length, meanConfidence,
    wholeBodyFallback, summary,
  }
}
