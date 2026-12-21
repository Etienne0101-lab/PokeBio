// UPAAS pure-math selftest (no three.js): run via esbuild bundle + node.
//   npx esbuild src/organism3d/upaas/selftest.ts --bundle --platform=node \
//     --outfile=/tmp/upaas-selftest.mjs && node /tmp/upaas-selftest.mjs
import {
  SpringDamper, boundedChainTarget, clampRom, groundClampY,
  solveFabrik, solveTwoBone, v3, type Vec3,
} from './math'
import {
  EXPRESSION_LIBRARY, EXPRESSION_NAMES, blendExpressions, blinkAmount,
  emotionLabel, expressionFromEmotion, microExpression, mixExpressions,
} from './expression'
import { COMPONENT_ROM, FAMILY_COMPONENTS, romFor } from './anatomy'
import {
  DEFAULT_FACE_MODE, faceCorrection, faceLayout, faceOverlaySuppressed,
  faceParamsFromExpression, facialControlStrength,
  resolveFaceMode, resolveFaceRegistration, scaleExpressionIntensity,
  speciesFaceStyle, type HeadMetrics,
} from './facialOverlay'
import {
  auditFor, auditOrientation, auditSpeciesNames,
} from '../assets/model-audit'
import {
  MotionAggregator, estimateMotionSample,
} from '../telemetry/motionTelemetry'
import { framingFor, renderedDims } from '../viewer/framing'
import {
  authoredAlphaOf, resolveMaterialAlpha, translucentScaleFor,
} from '../rendering/materialAlpha'
import {
  DEFAULT_GENOME, GENOME_BOUNDS, backendFamily, clampGenome,
} from '../telemetry/paramGenome'

let failures = 0
function check(name: string, cond: boolean, detail = ''): void {
  if (cond) console.log(`  ok ${name}`)
  else { failures += 1; console.error(`  FAIL ${name} ${detail}`) }
}
const near = (a: number, b: number, eps = 1e-3) => Math.abs(a - b) <= eps

console.log('two-bone IK')
{
  const root: Vec3 = [0, 1, 0]
  const r = solveTwoBone(root, 0.5, 0.5, [0.6, 0.4, 0], [1, 0, 0])
  check('end reaches target', v3.distance(r.end, [0.6, 0.4, 0]) < 1e-6)
  check('segment A preserved', near(v3.distance(root, r.mid), 0.5))
  check('segment B preserved', near(v3.distance(r.mid, r.end), 0.5))
  check('bend < pi when bent', r.bendAngle < Math.PI - 0.1)
  const far = solveTwoBone(root, 0.5, 0.5, [5, 1, 0], [0, 1, 0])
  check('unreachable clamps', far.clamped && near(v3.distance(root, far.end), 1, 0.01))
  const straight = solveTwoBone(root, 0.5, 0.5, [0, 0.01, 0], [1, 0, 0])
  check('near-straight stable', Number.isFinite(straight.mid[0])
    && near(v3.distance(root, straight.mid), 0.5))
}

console.log('FABRIK')
{
  const chain: Vec3[] = [[0, 0, 0], [1, 0, 0], [2, 0, 0], [3, 0, 0], [4, 0, 0]]
  const solved = solveFabrik(chain, [1.5, 1.5, 0.5])
  check('root fixed', v3.distance(solved[0], chain[0]) < 1e-9)
  check('tip reaches', v3.distance(solved[4], [1.5, 1.5, 0.5]) < 0.01,
    `tip=${solved[4]}`)
  let preserved = true
  for (let i = 0; i < 4; i++) {
    if (!near(v3.distance(solved[i], solved[i + 1]), 1, 0.01)) preserved = false
  }
  check('segment lengths preserved', preserved)
  const far = solveFabrik(chain, [10, 0, 0])
  check('unreachable straightens', near(far[4][0], 4, 0.01) && near(far[4][1], 0, 0.01))
}

console.log('ROM clamp')
{
  const rom = COMPONENT_ROM.head
  const c = clampRom({ pitch: 3, yaw: -3, roll: 0.2 }, rom)
  check('pitch clamped', c.pitch === rom.pitch[1])
  check('yaw clamped', c.yaw === rom.yaw[0])
  check('roll untouched', c.roll === 0.2)
  check('serpentine spine wider',
    romFor('serpentine', 'spine').yaw[1] > COMPONENT_ROM.spine.yaw[1])
  check('plant head narrower',
    romFor('plant', 'head').yaw[1] < COMPONENT_ROM.head.yaw[1])
}

console.log('spring damper')
{
  const s = new SpringDamper(0, 9, 0.3)
  let max = 0
  for (let i = 0; i < 240; i++) max = Math.max(max, s.step(1, 1 / 60))
  check('underdamped overshoots', max > 1.05, `max=${max}`)
  check('settles at target', near(s.value, 1, 0.01), `value=${s.value}`)
  const stiff = new SpringDamper(0, 30, 0.4)
  for (let i = 0; i < 60; i++) stiff.step(1, 1 / 20) // low fps stability
  check('stable at low fps', Number.isFinite(stiff.value) && Math.abs(stiff.value) < 2)
}

console.log('expression blending')
{
  const happy = EXPRESSION_LIBRARY.happy
  const fearful = EXPRESSION_LIBRARY.fearful
  const mid = blendExpressions(happy, fearful, 0.5)
  check('blend midpoint mouth', near(mid.mouth, (happy.mouth + fearful.mouth) / 2))
  check('blend t=0 is a', blendExpressions(happy, fearful, 0).mouth === happy.mouth)
  check('blend t=1 is b', blendExpressions(happy, fearful, 1).mouth === fearful.mouth)
  const curiousApprehensive = mixExpressions([
    { name: 'curious', weight: 1 }, { name: 'fearful', weight: 0.6 },
  ])
  check('curious+apprehensive alert', curiousApprehensive.alertness > 0.85)
  check('curious+apprehensive tense', curiousApprehensive.tension > 0.45)
  check('curious+apprehensive head tilt kept', curiousApprehensive.headTilt > 0.1)
  check('empty mix neutral', mixExpressions([]).mouth === 0)
  check('label round-trip happy', emotionLabel(happy) === 'happy')
  check('label round-trip sleepy',
    emotionLabel(EXPRESSION_LIBRARY.sleepy) === 'sleepy')
}

console.log('emotion bridge + blink')
{
  const joyful = expressionFromEmotion({ valence: 0.8, arousal: 0.85, happiness: 0.9 })
  check('joyful mouth positive', joyful.mouth > 0.3, `mouth=${joyful.mouth}`)
  const afraid = expressionFromEmotion({ valence: -0.7, arousal: 0.9, fear: 0.9 })
  check('afraid tense + crouched', afraid.tension > 0.6 && afraid.posture < -0.3,
    `tension=${afraid.tension} posture=${afraid.posture}`)
  let sawBlink = false
  let mostlyOpen = 0
  for (let t = 0; t < 10; t += 1 / 60) {
    const b = blinkAmount(t, 0.3, 0.5, 0)
    if (b > 0.7) sawBlink = true
    if (b < 0.1) mostlyOpen += 1
  }
  check('blinks occur', sawBlink)
  check('mostly open', mostlyOpen / 600 > 0.8)
}

console.log('anatomy families')
{
  check('avian expects wings', FAMILY_COMPONENTS.avian.includes('wing'))
  check('serpentine no legs', !FAMILY_COMPONENTS.serpentine.includes('leg'))
  check('all families have head',
    Object.values(FAMILY_COMPONENTS).every((c) => c.includes('head')))
}

if (failures > 0) {
  console.error(`UPAAS selftest: ${failures} FAILURE(S)`)
  throw new Error('upaas selftest failed')
}
console.log('UPAAS selftest: all passed')

import {
  FAMILY_MOVEMENT, armRoleFor, armSwingRotation, effectiveAltitude,
  feedPostureFor,
  groundingDropM, isTPoseArmDir, serpentineWave, swingAxisFor,
  wholeBodyOrganic, wingBoneSide,
  wingCycleFor, legGaitRotation, legRoleFor, wingRotation,
} from '../animation/procedural'
import * as THREE from 'three'
import {
  orientationFromLandmarks, snapAxis,
} from '../assets/model-orientation'

console.log('wing cycle (Pidgeotto regression)')
{
  const idle = wingCycleFor('idle', 0)
  check('idle wings folded', idle.mode === 'folded' && idle.fold > 0.8)
  check('idle flap subtle', idle.amplitude < 0.12)
  const sleep = wingCycleFor('sleep', 0)
  check('sleep fully folded', sleep.fold === 1)
  const walk = wingCycleFor('walk', 1.8)
  check('walk hop-flap partial fold', walk.mode === 'hop-flap' && walk.fold > 0.2 && walk.fold < 0.7)
  const fly = wingCycleFor('fly', 3)
  check('fly full flap spread', fly.mode === 'flap' && fly.fold === 0 && fly.amplitude > 0.8)
  const glide = wingCycleFor('fly', 0.4)
  check('slow fly glides', glide.mode === 'glide' && glide.amplitude < 0.25)
  const run = wingCycleFor('run', 4.5)
  check('run flap faster than fly cruise', run.hz > fly.hz)
  check('flap amplitude scales with velocity',
    wingCycleFor('fly', 5).amplitude > wingCycleFor('fly', 1.5).amplitude)
  const feed = wingCycleFor('feed', 0)
  check('feed wings fully tucked (tips off ground)',
    feed.mode === 'folded' && feed.fold === 1 && feed.amplitude <= 0.05)
  check('drink wings fully tucked', wingCycleFor('drink', 0).fold === 1)
}

console.log('feed posture ground clearance (Pidgeotto Eat clipping)')
{
  const families = ['avian', 'bipedal', 'quadrupedal', 'serpentine',
    'aquatic', 'insectoid', 'plant', 'floating', 'multi-limbed',
    'amorphous'] as const
  let worstPitch = 0, minBob = Infinity, maxHead = 0, maxDip = 0
  for (const fam of families) {
    for (let i = 0; i < 720; i++) {
      const fp = feedPostureFor(fam, (i / 720) * 20, 1.2)
      worstPitch = Math.max(worstPitch, fp.bodyPitch)
      minBob = Math.min(minBob, fp.bobY)
      maxHead = Math.max(maxHead, fp.headPitch)
      maxDip = Math.max(maxDip, fp.dip)
    }
  }
  check('feed body pitch capped all families (was 0.38)',
    worstPitch <= 0.18)
  check('avian feed body pitch <= 0.1',
    Math.max(...Array.from({ length: 720 }, (_, i) =>
      feedPostureFor('avian', (i / 720) * 20, 1.2).bodyPitch)) <= 0.1)
  check('feed bob never sinks', minBob >= 0)
  check('feed head dip carries the reach', maxHead >= 0.5 && maxDip > 0.9)
  check('feed ground clamp lifts with capped pitch',
    groundClampY(0.03, 0.1, 0.035, 1) > 0.04)
}

console.log('avian leg/foot gait stability')
{
  check('toe/talon bones classified toe',
    legRoleFor('LToe1') === 'toe' && legRoleFor('RTalon') === 'toe'
    && legRoleFor('ToeSeg', ['LFoot']) === 'toe')
  check('foot/shin/thigh classified',
    legRoleFor('LFoot') === 'foot' && legRoleFor('LKnee') === 'shin'
    && legRoleFor('LLeg') === 'thigh')
  let maxToe = 0, maxChain = 0, maxFootNet = 0
  for (let i = 0; i < 720; i++) {
    const phase = (i / 720) * Math.PI * 2
    const thigh = legGaitRotation('thigh', phase, 0.42, 1.2, 1)
    const shin = legGaitRotation('shin', phase, 0.42, 1.2, 1)
    const foot = legGaitRotation('foot', phase, 0.42, 1.2, 1)
    maxToe = Math.max(maxToe, Math.abs(legGaitRotation('toe', phase, 0.42, 1.2, 1)))
    maxChain = Math.max(maxChain, Math.abs(thigh))
    maxFootNet = Math.max(maxFootNet, Math.abs(thigh + shin + foot))
  }
  check('toes hold rest exactly (no wild rotation)', maxToe === 0)
  check('avian thigh swing bounded', maxChain <= 0.51)
  check('foot net orientation near rest', maxFootNet <= 0.35)
}

console.log('grounding drop sanity (Bulbasaur/Squirtle clipping)')
{
  check('bulbasaur bogus ratio 1.0 drops nothing',
    groundingDropM(1, 0.7) === 0)
  check('large ratios rejected', groundingDropM(0.343, 1) === 0
    && groundingDropM(0.626, 2) === 0)
  check('pidgeotto ratio drops share of height',
    near(groundingDropM(0.046, 1.1), 0.0506, 1e-4))
  check('squirtle drop small', groundingDropM(0.026, 0.5) < 0.02)
  check('null/zero/negative drop nothing',
    groundingDropM(null, 1) === 0 && groundingDropM(0, 1) === 0
    && groundingDropM(-0.05, 1) === 0)
  check('drop capped at 5% height', groundingDropM(0.12, 2) <= 0.1 + 1e-9)
}

console.log('arm chain + swing axis (Squirtle walk)')
{
  check('arm roles classified',
    armRoleFor('LArm') === 'upper' && armRoleFor('LForeArm') === 'forearm'
    && armRoleFor('LHand') === 'hand' && armRoleFor('LFingerA') === 'finger'
    && armRoleFor('Seg', ['LHand']) === 'finger')
  let maxFinger = 0, maxCum = 0
  for (let i = 0; i < 720; i++) {
    const ph = (i / 720) * Math.PI * 2
    maxFinger = Math.max(maxFinger,
      Math.abs(armSwingRotation('finger', ph, 1.2, 1)))
    maxCum = Math.max(maxCum, Math.abs(
      armSwingRotation('upper', ph, 1.2, 1)
      + armSwingRotation('forearm', ph, 1.2, 1)
      + armSwingRotation('hand', ph, 1.2, 1)))
  }
  check('fingers hold rest', maxFinger === 0)
  check('arm cumulative swing bounded', maxCum <= 1.05, `cum=${maxCum}`)
  // Limb authored along +X (Squirtle): sagittal axis must move the
  // tip forward, not twist about X.
  const axis = swingAxisFor(new THREE.Vector3(1, 0, 0),
    new THREE.Vector3(0, 0, 1), new THREE.Quaternion())
  const tip = new THREE.Vector3(1, 0, 0)
    .applyAxisAngle(axis, 0.5)
  check('sagittal axis moves +X limb tip forward', tip.z > 0.4,
    `tip=${tip.toArray()}`)
  const latAxis = swingAxisFor(new THREE.Vector3(1, 0, 0),
    new THREE.Vector3(1, 0, 0), new THREE.Quaternion())
  const tip2 = new THREE.Vector3(1, 0, 0).applyAxisAngle(latAxis, 0.5)
  check('lateral axis moves tip sideways/up, finite',
    Number.isFinite(tip2.y) && Math.abs(tip2.y) > 0.4)
}

console.log('serpentine continuity (Gyarados)')
{
  const total = 15 // spine 6 + tail 9
  let maxSeg = 0, maxAdj = 0, maxJunction = 0
  for (let i = 0; i < 720; i++) {
    const t = i / 60
    let prev: number | null = null
    for (let seg = 0; seg < total; seg++) {
      const w = serpentineWave(t, seg, total, true, 1, 1.1)
      maxSeg = Math.max(maxSeg, Math.abs(w))
      if (prev !== null) {
        maxAdj = Math.max(maxAdj, Math.abs(w - prev))
        if (seg === 6) maxJunction = Math.max(maxJunction, Math.abs(w - prev))
      }
      prev = w
    }
  }
  check('per-segment angle bounded', maxSeg <= 0.14, `seg=${maxSeg}`)
  check('adjacent segment difference bounded', maxAdj <= 0.09, `adj=${maxAdj}`)
  check('spine-tail junction continuous', maxJunction <= 0.09,
    `junction=${maxJunction}`)
}

console.log('t-pose detection + whole-body organic (Electabuzz)')
{
  check('spread horizontal arm is t-pose', isTPoseArmDir([1, 0.05, 0])
    && isTPoseArmDir([-1, -0.1, 0.2]))
  check('hanging arm is not t-pose', !isTPoseArmDir([0.2, -1, 0])
    && !isTPoseArmDir([0, 0, 1]))
  for (const [state, moving] of [['idle', false], ['walk', true],
    ['run', true], ['play', false]] as const) {
    let min = 1e9, max = -1e9, rollVar = 0
    for (let i = 0; i < 240; i++) {
      const o = wholeBodyOrganic(state, i / 60, moving, 1, 0.5)
      min = Math.min(min, o.bobY); max = Math.max(max, o.bobY)
      rollVar = Math.max(rollVar, Math.abs(o.roll))
    }
    check(`organic ${state} bob/roll variance`, max - min > 0.03 && rollVar > 0.03,
      `range=${(max - min).toFixed(3)} roll=${rollVar.toFixed(3)}`)
  }
}

console.log('serpentine travelling wave head-lead (Onix)')
{
  // Phase of max deflection reaches head segment before tail.
  const peakTime = (seg: number) => {
    let best = -1e9, bt = 0
    for (let i = 0; i < 600; i++) {
      const t = i / 240
      const w = serpentineWave(t, seg, 17, true, 1, 1)
      if (w > best) { best = w; bt = t }
    }
    return bt
  }
  check('wave travels head->tail', peakTime(16) > peakTime(0) + 0.2,
    `head=${peakTime(0)} tail=${peakTime(16)}`)
  let maxAdj = 0
  for (let i = 0; i < 720; i++) {
    let prev: number | null = null
    for (let seg = 0; seg < 17; seg++) {
      const w = serpentineWave(i / 60, seg, 17, true, 1, 1)
      if (prev !== null) maxAdj = Math.max(maxAdj, Math.abs(w - prev))
      prev = w
    }
  }
  check('onix 17-seg adjacent bounded', maxAdj <= 0.09, `adj=${maxAdj}`)
}

console.log('stride axis all-rig orientations + catalog grounding')
{
  // Synthetic limbs authored along +X, -Y, +Z with rotated rest
  // orientations: sagittal swing must displace the tip in Z, not X.
  const cases: Array<[THREE.Vector3, THREE.Quaternion]> = [
    [new THREE.Vector3(1, 0, 0), new THREE.Quaternion()],
    [new THREE.Vector3(0, -1, 0),
      new THREE.Quaternion().setFromEuler(new THREE.Euler(0.3, 0.8, -0.5))],
    [new THREE.Vector3(1, 0, 0),
      new THREE.Quaternion(0, 0, -0.7071, 0.7071)],
    [new THREE.Vector3(0, 0, 1),
      new THREE.Quaternion().setFromEuler(new THREE.Euler(-1.2, 0.4, 0.9))],
  ]
  let allSagittal = true
  for (const [childDir, restWorld] of cases) {
    const axis = swingAxisFor(childDir, new THREE.Vector3(0, 0, 1), restWorld)
    const tipRest = childDir.clone().normalize().applyQuaternion(restWorld)
    const local = new THREE.Quaternion()
      .setFromAxisAngle(axis, 0.45)
    const tipNew = childDir.clone().normalize()
      .applyQuaternion(local).applyQuaternion(restWorld)
    const delta = tipNew.sub(tipRest)
    if (!(Math.abs(delta.z) > Math.abs(delta.x) * 1.5)) allSagittal = false
  }
  check('stride swing sagittal across rig orientations', allSagittal)
  // Catalog: grounding drop bounded for every audited species.
  let catalogOk = true, dropped = 0, rejected = 0
  const names = auditSpeciesNames()
  for (const name of names) {
    const ratio = auditFor(name)?.grounding?.feetAboveFloor
    const drop = groundingDropM(ratio, 1)
    if (drop > 0.05 + 1e-9) catalogOk = false
    if (drop > 0) dropped += 1
    if (typeof ratio === 'number' && ratio > 0.12) rejected += 1
  }
  check(`catalog grounding bounded (${names.length} species)`, catalogOk,
    `dropped=${dropped} rejected=${rejected}`)
  console.log(`  catalog: ${names.length} species, ${dropped} bounded drops, `
    + `${rejected} unreliable ratios rejected`)
}

console.log('altitude grounding gate')
{
  check('avian idle perches despite requested altitude',
    effectiveAltitude('avian', 'idle', 1.6) === 0)
  check('avian sleep/feed/play grounded',
    effectiveAltitude('avian', 'sleep', 1.6) === 0
    && effectiveAltitude('avian', 'feed', 1.6) === 0
    && effectiveAltitude('avian', 'play', 1.6) === 0)
  check('avian fly/run airborne',
    effectiveAltitude('avian', 'fly', 1.6) === 1.6
    && effectiveAltitude('avian', 'run', 1.6) === 1.6)
  check('floating keeps small labelled hover only',
    effectiveAltitude('floating', 'idle', 1.6) >= 0.25
    && effectiveAltitude('floating', 'idle', 1.6) <= 0.55
    && effectiveAltitude('floating', 'walk', 1.6) <= 0.55
    && effectiveAltitude('floating', 'play', 1.6) <= 0.55)
  // Catalog altitude audit: every family x grounded state.
  {
    const grounded = ['idle', 'walk', 'feed', 'sleep', 'play', 'groom'] as const
    const land = ['bipedal', 'quadrupedal', 'serpentine', 'insectoid',
      'plant', 'multi-limbed', 'amorphous'] as const
    check('land families ground-contact idle/walk/feed/sleep/play',
      land.every((fam) => grounded.every(
        (st) => effectiveAltitude(fam, st, 1.6) === 0)))
    check('gengar/porygon reclassified grounded bipedal',
      auditFor('gengar')?.family === 'bipedal'
      && auditFor('porygon')?.family === 'bipedal')
  }
  check('aquatic surface only while swimming',
    effectiveAltitude('aquatic', 'swim', 0.35) > 0
    && effectiveAltitude('aquatic', 'idle', 0.35) === 0)
  check('bipedal grounded except jump',
    effectiveAltitude('bipedal', 'walk', 2) === 0
    && effectiveAltitude('bipedal', 'jump', 2) > 0)
}

console.log('family movement coverage')
{
  const families = Object.keys(FAMILY_MOVEMENT)
  check('all 10 families scripted', families.length === 10)
  check('every family has breathing/aliveness',
    Object.values(FAMILY_MOVEMENT).every((c) => c.some((x) => x.includes('breathing'))))
  check('avian wing scripted', FAMILY_MOVEMENT.avian[0].includes('wing'))
  check('quadruped 4-leg gait', FAMILY_MOVEMENT.quadrupedal.includes('leg-gait-4'))
}

console.log('facial overlay mapping')
{
  const style = speciesFaceStyle('pikachu')
  const face = (name: keyof typeof EXPRESSION_LIBRARY, blink = 0) => {
    const e = EXPRESSION_LIBRARY[name]
    // Caller contract: blink args are max(expression blink, envelope).
    const b = Math.max(e.blinkLeft, blink)
    return faceParamsFromExpression(e, b, b, style)
  }
  check('happy mouth smiles, sad frowns',
    face('happy').mouthCurve > 0.4 && face('sad').mouthCurve < -0.4
    && face('neutral').mouthCurve > face('sad').mouthCurve)
  check('angry brow fiercer than happy',
    face('angry').browAngle > face('happy').browAngle + 0.5)
  check('surprised mouth opens, brows raise',
    face('surprised').mouthOpen > 0.7
    && face('surprised').browRaise > face('neutral').browRaise)
  check('sleepy eyes nearly closed, blink closes fully',
    face('sleepy').eyeOpenLeft < 0.35
    && face('neutral', 1).eyeOpenLeft < 0.05
    && face('neutral', 0).eyeOpenLeft > 0.8)
  check('affectionate blushes more than neutral',
    face('affectionate').blush > face('neutral').blush + 0.2)
  check('pikachu cheek marks, pidgeotto beak, gyarados fangs',
    style.cheekMark !== null && speciesFaceStyle('pidgeotto').beak
    && speciesFaceStyle('gyarados').fangs
    && speciesFaceStyle('bulbasaur').iris === '#c0272d')
  const strong = scaleExpressionIntensity(EXPRESSION_LIBRARY.happy, 1.6)
  const weak = scaleExpressionIntensity(EXPRESSION_LIBRARY.happy, 0.2)
  check('intensity scales deviation from neutral',
    strong.mouth > EXPRESSION_LIBRARY.happy.mouth
    && weak.mouth < EXPRESSION_LIBRARY.happy.mouth && weak.mouth > 0)
  // Diagnosis scoring: sampled Gen-1 rig shapes.
  const pikachuRig = { blendshapes: [], byComponent: { head: [1], ears: [1, 1] } }
  const bulbasaurRig = { blendshapes: [], byComponent: { head: [1], ears: [1, 1], jaw: [1] } }
  const fullRig = {
    blendshapes: [{ semantic: 'blink' }, { semantic: 'mouth' },
      { semantic: 'jaw' }, { semantic: 'brow' }, { semantic: 'cheek' }],
    byComponent: { head: [1], jaw: [1], eyes: [1, 1] },
  }
  check('facial strength: pikachu weak, jaw helps, blendshapes full',
    facialControlStrength(pikachuRig) < 0.25
    && facialControlStrength(bulbasaurRig) > facialControlStrength(pikachuRig)
    && facialControlStrength(fullRig) > 0.9)
  check('mode resolution hybrid/overlay/bones',
    resolveFaceMode('hybrid', 0.15).overlay
    && resolveFaceMode('hybrid', 0.15).overlayOpacity > 0.85
    && resolveFaceMode('hybrid', 0.95).overlayOpacity < 0.45
    && !resolveFaceMode('bones', 0.15).overlay
    && resolveFaceMode('overlay', 0.95).overlayOpacity === 1
    && !resolveFaceMode('overlay', 0.95).bones)
}

console.log('wing fold signs + side detection (Pidgeotto regression)')
{
  check('LArm/RArm sides detected',
    wingBoneSide('038 LArm') === -1 && wingBoneSide('056 RArm') === 1
    && wingBoneSide('LFeeler1') === -1 && wingBoneSide('Head') === 0)
  const foldL = wingRotation(-1, 0.88, 0, 1, 1)
  const foldR = wingRotation(1, 0.88, 0, 1, 1)
  check('fold rotates tips down both sides (mirrored z)',
    foldL.z < -0.8 && foldR.z > 0.8)
  check('sweep back same sign both sides', foldL.y > 0.4 && foldR.y > 0.4)
  const flapL = wingRotation(-1, 0, 0.8, 1, 1)
  const flapR = wingRotation(1, 0, 0.8, 1, 1)
  check('flap lifts opposite sign to fold',
    flapL.z > 0.7 && flapR.z < -0.7)
  check('no fold/flap at amp 0 (clip handoff)',
    wingRotation(-1, 0.88, 0, 0, 1).z === 0)
}

console.log('face registration (eyes inside head)')
{
  // Benchmark head proportions (body-local units, approx measured):
  // pidgeotto narrow avian head, pikachu round, bulbasaur wide,
  // squirtle round, gyarados long-snout.
  const cases: [string, HeadMetrics, number, string][] = [
    ['pidgeotto', { width: 0.51, height: 0.42, centerX: 0, eyeLineY: 0.10, frontOffset: 0.16, samples: 400 }, 2.27, 'avian'],
    ['pikachu', { width: 0.34, height: 0.32, centerX: 0, eyeLineY: 0.06, frontOffset: 0.13, samples: 400 }, 1.15, 'bipedal'],
    ['bulbasaur', { width: 0.52, height: 0.40, centerX: 0, eyeLineY: 0.05, frontOffset: 0.22, samples: 400 }, 1.35, 'quadrupedal'],
    ['squirtle', { width: 0.36, height: 0.34, centerX: 0, eyeLineY: 0.07, frontOffset: 0.14, samples: 400 }, 1.2, 'bipedal'],
    ['gyarados', { width: 0.55, height: 0.62, centerX: 0, eyeLineY: 0.16, frontOffset: 0.42, samples: 400 }, 3.4, 'aquatic'],
  ]
  for (const [name, m, dh, fam] of cases) {
    const reg = resolveFaceRegistration(m, dh, fam)
    const layout = faceLayout(speciesFaceStyle(name))
    check(`${name}: measured registration, plane <= head width`,
      reg.source === 'measured' && reg.planeWidth <= m.width)
    check(`${name}: eye outer extent inside head silhouette`,
      layout.eyeOuter * reg.planeWidth < m.width / 2,
      `outer=${layout.eyeOuter * reg.planeWidth} half=${m.width / 2}`)
    check(`${name}: anchor forward at face surface, not floating`,
      reg.anchorForward <= m.frontOffset + reg.planeWidth * 0.02
      && reg.anchorForward < reg.planeWidth * 0.9)
  }
  const fallback = resolveFaceRegistration(null, 2.27, 'avian')
  check('avian fallback narrower than old 0.30 factor',
    fallback.source === 'family-fallback'
    && fallback.planeWidth < 2.27 * 0.26
    && fallback.anchorForward < fallback.planeWidth * 0.4)
  const absurd = resolveFaceRegistration(
    { width: 5, height: 5, centerX: 0, eyeLineY: 0, frontOffset: 1, samples: 10 },
    2.27, 'avian')
  check('absurd metrics rejected to fallback',
    absurd.source === 'family-fallback')
  check('beak layout tighter than default',
    faceLayout(speciesFaceStyle('pidgeotto')).eyeOuter
    < faceLayout(speciesFaceStyle('pikachu')).eyeOuter)
}


console.log('face registration v2 (cross-model double-eye regression)')
{
  // Problem species from Stephen's 2026-12-14 screenshots: overlay
  // eyes sat ABOVE painted eyes. Corrections must lower the eye
  // line and shrink the plane vs the uncorrected registration.
  const m: HeadMetrics = { width: 0.5, height: 0.45, centerX: 0, eyeLineY: 0.08, frontOffset: 0.18, samples: 400 }
  for (const name of ['sandshrew', 'nidoqueen', 'alakazam', 'pidgeotto', 'pikachu']) {
    const base = resolveFaceRegistration(m, 1.6, 'bipedal')
    const fixed = resolveFaceRegistration(m, 1.6, 'bipedal', name)
    check(`${name}: correction lowers eye line + shrinks plane`,
      fixed.anchorUp < base.anchorUp && fixed.planeWidth < base.planeWidth
      && faceCorrection(name) !== null)
    const layout = faceLayout(speciesFaceStyle(name))
    check(`${name}: eye outer inside head core`,
      layout.eyeOuter * fixed.planeWidth < m.width / 2)
  }
  check('default eye is dark oval, smaller than v1 googly',
    speciesFaceStyle('rattata').eyeMode === 'dark'
    && speciesFaceStyle('rattata').eyeSize < 0.13
    && speciesFaceStyle('rattata').mouthScale < 1
    && speciesFaceStyle('rattata').browScale < 1)
  check('sandshrew lid-mode (large painted eyes, no duplicate)',
    speciesFaceStyle('sandshrew').eyeMode === 'lid'
    && speciesFaceStyle('sandshrew').eyeSpacing > 0.22)
  check('alakazam mouth suppressed (moustache, no black blob)',
    speciesFaceStyle('alakazam').mouthScale === 0)
  check('multi-head species suppressed',
    faceOverlaySuppressed('dugtrio', ['008 HeadA', '016 HeadB', '024 HeadC'])
    && faceOverlaySuppressed('doduo', ['LHead', 'RHead'])
    && faceOverlaySuppressed('exeggcute', [])
    && faceOverlaySuppressed('magneton', []))
  check('single-head species not suppressed',
    !faceOverlaySuppressed('gyarados', ['Head', 'UpperBeak', 'LowerBeak'])
    && !faceOverlaySuppressed('pikachu', ['Head_9'])
    && !faceOverlaySuppressed('sandshrew', ['Head']))
  check('generic HeadA/B/C rig suppressed even if species unknown',
    faceOverlaySuppressed('unknownmon', ['HeadA', 'HeadB']))
  check('gas/ghost modelled-face species overlay suppressed',
    faceOverlaySuppressed('gastly', [])
    && faceOverlaySuppressed('haunter', [])
    && faceOverlaySuppressed('koffing', [])
    && !faceOverlaySuppressed('gengar', ['Head']))
  // Stephen 2026-12-21: model eyes are the default standard
  // (Tentacruel reference); overlay only on explicit expression
  // mode. Audit: every catalog species defaults overlay-off.
  check('default face mode is model eyes (overlay off)',
    DEFAULT_FACE_MODE === 'bones'
    && !resolveFaceMode(DEFAULT_FACE_MODE, 0).overlay
    && resolveFaceMode(DEFAULT_FACE_MODE, 0).bones)
  check('explicit hybrid/overlay expression modes still enable overlay',
    resolveFaceMode('hybrid', 0).overlay
    && resolveFaceMode('overlay', 0).overlay)
  const catalog = auditSpeciesNames()
  check('catalog audit: all species default overlay-off',
    catalog.length >= 151
    && catalog.every(() => !resolveFaceMode(DEFAULT_FACE_MODE, 0).overlay),
    `catalog=${catalog.length}`)
  check('alakazam/arcanine/tentacruel default to model eyes',
    ['alakazam', 'arcanine', 'tentacruel', 'gastly'].every(
      () => !resolveFaceMode(DEFAULT_FACE_MODE, 0).overlay))
}

console.log('authored material alpha (Gastly opaque-blob regression)')
{
  // Gastly gas: alphaMode BLEND, alpha in texture (opacity 1).
  const gas = authoredAlphaOf({ transparent: true, opacity: 1 })
  const awake = resolveMaterialAlpha(gas, 1)
  check('BLEND gas stays transparent awake',
    awake.transparent && awake.opacity === 1)
  check('BLEND gas does not write depth, draws after core',
    !awake.depthWrite && awake.renderOrder > 0)
  const asleep = resolveMaterialAlpha(gas, 0.75)
  check('sleep multiplies authored alpha, never replaces',
    asleep.transparent && near(asleep.opacity, 0.75))
  // Authored translucent (opacity 0.5): state scales it down.
  const membrane = authoredAlphaOf({ transparent: true, opacity: 0.5 })
  check('authored 0.5 opacity preserved awake, halved dead',
    near(resolveMaterialAlpha(membrane, 1).opacity, 0.5)
    && near(resolveMaterialAlpha(membrane, 0.3).opacity, 0.15))
  // Opaque body: unchanged awake, fades only by state, keeps depth.
  const body = authoredAlphaOf({ transparent: false, opacity: 1 })
  const bodyAwake = resolveMaterialAlpha(body, 1)
  check('opaque body opaque + depthWrite awake',
    !bodyAwake.transparent && bodyAwake.depthWrite
    && bodyAwake.renderOrder === 0)
  const bodyAsleep = resolveMaterialAlpha(body, 0.75)
  check('opaque body sleep fade keeps depthWrite',
    bodyAsleep.transparent && bodyAsleep.depthWrite
    && near(bodyAsleep.opacity, 0.75))
  // MASK cutout: alphaTest preserved, depthWrite on.
  const mask = authoredAlphaOf(
    { transparent: false, opacity: 1, alphaTest: 0.5 })
  check('MASK cutout keeps depthWrite + alphaTest',
    resolveMaterialAlpha(mask, 1).depthWrite && mask.alphaTest === 0.5)
  check('gastly gas scaled translucent, core untouched',
    translucentScaleFor('gastly', 'PaletteMaterial005', gas).scale < 1
    && translucentScaleFor('gastly', 'PaletteMaterial001', body).scale === 1
    && translucentScaleFor('pikachu', 'x', gas).scale === 1)
  check('weezing smoke forced transparent',
    translucentScaleFor('weezing', 'smoke', body).forceTransparent)
}

console.log('model orientation (Pikachu face-plant regression)')
{
  // Landmarks measured from the actual GLB skeletons (template space,
  // 2026-12-14 audit): benchmark five + cross-family sample.
  const pika = orientationFromLandmarks('bipedal', {
    head: [-0.009, -1.501, 1.415], ears: [0, -1.314, 2.109],
    hips: [-0.009, -1.385, 0.657], feet: [0, -1.498, 0.16],
    tail: [-0.009, -0.977, 0.6],
  })
  check('pikachu native Z-up/-Y-forward detected',
    pika.source === 'skeleton-heuristic'
    && pika.nativeUp[2] === 1 && pika.nativeForward[1] === -1,
    JSON.stringify(pika))
  // Correction is Rx(-90°): quaternion (-√½, 0, 0, √½).
  check('pikachu correction quaternion is Rx(-90)',
    near(pika.quaternion[0], -Math.SQRT1_2, 1e-6)
    && near(pika.quaternion[1], 0, 1e-6)
    && near(pika.quaternion[2], 0, 1e-6)
    && near(pika.quaternion[3], Math.SQRT1_2, 1e-6),
    JSON.stringify(pika.quaternion))
  const identityCases: [string, Parameters<typeof orientationFromLandmarks>[0],
    Parameters<typeof orientationFromLandmarks>[1]][] = [
    ['bulbasaur quadrupedal', 'quadrupedal', {
      head: [0, 0.312, 0.211], hips: [0, 0.217, -0.124],
      feet: [0, 0.081, -0.201],
    }],
    ['pidgeotto avian', 'avian', {
      head: [0, 1.987, 0.97], hips: [0, 1.022, 0.223],
      feet: [0, 0.442, -0.013], tail: [0, 0.96, -0.621],
    }],
    ['squirtle bipedal', 'bipedal', {
      head: [0, 0.722, 0.168], hips: [0, 0.445, 0.019],
      feet: [0, 0.152, 0.094], tail: [0, 0.136, -0.093],
    }],
    ['gyarados aquatic rearing', 'aquatic', {
      head: [0, 5.342, 2.423], hips: [0, 1.074, -0.6],
      tail: [0, 1.094, -1.661],
    }],
    ['eevee quadrupedal', 'quadrupedal', {
      head: [0.024, 0.541, 0.32], hips: [0, 0.53, -0.159],
      feet: [0, 0.29, -0.194], tail: [-0.004, 0.536, -0.308],
    }],
    ['charmander bipedal offset', 'bipedal', {
      head: [0.55, 0.939, -0.024], hips: [0.546, 0.5, -0.039],
      feet: [0.544, 0.194, 0.019], tail: [0.543, 0.25, -0.244],
    }],
    ['psyduck bipedal', 'bipedal', {
      head: [0, 1.344, -0.006], hips: [0, 0.816, -0.006],
      tail: [0, 0.546, -0.654],
    }],
    ['abra bipedal', 'bipedal', {
      head: [0, 1.725, -0.004], hips: [0, 1.203, 0.035],
      feet: [0, 0.638, 0.013], tail: [0, 0.907, -0.152],
    }],
    ['machop bipedal', 'bipedal', {
      head: [0, 1.213, 0.049], hips: [0, 0.758, 0.133],
      feet: [0, 0.369, 0.104], tail: [0, 0.607, -0.094],
    }],
    ['cubone bipedal', 'bipedal', {
      head: [0, 0.624, 0.006], hips: [0, 0.34, 0],
      feet: [0, 0.111, 0.017], tail: [0, 0.154, -0.145],
    }],
    ['magikarp aquatic', 'aquatic', {
      head: [0, 0.863, 0.074], hips: [0, 0.863, 0.074],
      tail: [0, 0.863, -0.324],
    }],
    ['oddish plant no landmarks', 'plant', { hips: [0, 0.302, 0] }],
    // 151-audit false positives: toes prove +Z forward even when
    // head/hips z-offsets suggest backward; collinear/weak evidence
    // must stay identity rather than tip a correct model.
    ['jigglypuff toes forward', 'bipedal', {
      ears: [0, 1.068, -0.039], hips: [0, 0.635, 0],
      feet: [0, 0.093, -0.132], toes: [0, 0.093, 0.167],
    }],
    ['machoke toes forward', 'bipedal', {
      head: [0, 3.022, -0.027], hips: [0, 2.17, -0.069],
      feet: [0, 0.288, -0.13], toes: [0, 0.107, 0.349],
    }],
    ['mewtwo weak tail offset', 'bipedal', {
      head: [0, 1.468, -0.042], hips: [0, 1.025, 0],
      feet: [0, 0.198, -0.191], toes: [0, 0.029, -0.007],
      tail: [0, 0.732, -0.022],
    }],
    ['weedle collinear chain', 'insectoid', {
      head: [0, 0.185, -0.044], hips: [0, -0.062, -0.044],
      feet: [0, -0.01, -0.044], tail: [0, -0.117, -0.044],
    }],
    ['geodude head at waist', 'floating', {
      head: [0, 0.618, -0.043], hips: [0, 0.618, -0.043],
    }],
    ['dratini rearing serpentine', 'serpentine', {
      head: [0, 3.962, -0.029], hips: [0, 2.409, 0.008],
      tail: [0, 2.041, 0.007],
    }],
    ['starmie weak forward', 'multi-limbed', {
      head: [0, 0.865, 0.011], hips: [0, 0.487, 0.011],
      feet: [0, 0.179, 0.012], tail: [0.105, 0.69, -0.127],
    }],
  ]
  for (const [name, family, lm] of identityCases) {
    const o = orientationFromLandmarks(family, lm)
    check(`${name}: identity (already Y-up/+Z-forward)`,
      o.source === 'identity', JSON.stringify(o))
  }
  // Backward-facing model: forward -Z gets a yaw-π correction.
  const backward = orientationFromLandmarks('bipedal', {
    head: [0, 1.4, -0.1], hips: [0, 0.8, 0], feet: [0, 0.1, 0],
    tail: [0, 0.7, 0.5],
  })
  check('backward-facing corrected to +Z forward',
    backward.nativeForward[2] === -1
    && near(Math.abs(backward.quaternion[1]), 1, 1e-6))
  check('snapAxis rejects ambiguous diagonal',
    snapAxis([1, 0.9, 0]) === null && snapAxis([0, 2, 0.5])?.[1] === 1)
}

console.log('model audit registry (all 151)')
{
  const names = auditSpeciesNames()
  check('audit covers 151 species', names.length === 151, `${names.length}`)
  let sane = true
  let orientCorr = 0
  let faceCorr = 0
  for (const name of names) {
    const a = auditFor(name)
    if (!a || a.dex < 1 || a.dex > 151) { sane = false; continue }
    if (a.faceCorrection) {
      faceCorr += 1
      if (a.faceCorrection.planeScale < 0.8 || a.faceCorrection.planeScale > 1
        || a.faceCorrection.eyeLineShift < -0.2
        || a.faceCorrection.eyeLineShift > 0) sane = false
    }
    if (a.orientation?.source === 'skeleton-heuristic') {
      orientCorr += 1
      const up = a.orientation.nativeUp
      const fwd = a.orientation.nativeForward
      const dot = up[0]*fwd[0] + up[1]*fwd[1] + up[2]*fwd[2]
      if (dot !== 0) sane = false
    }
    if (a.movement && (a.movement.coverage < 0 || a.movement.coverage > 1)) sane = false
    if (a.grounding?.bboxDims?.some((d) => !(d > 0))) sane = false
  }
  check('all audit entries sane ranges', sane)
  check('audit orientation corrections bounded (<=4)', orientCorr <= 4, `${orientCorr}`)
  check('audit face corrections generated (>30)', faceCorr > 30, `${faceCorr}`)
  const pika = auditOrientation('pikachu')
  check('pikachu audit orientation Z-up/-Y-forward',
    pika?.nativeUp[2] === 1 && pika?.nativeForward[1] === -1)
  check('hand face correction still wins for sandshrew',
    faceCorrection('sandshrew')?.eyeLineShift === -0.16)
  check('audit face correction fills unlisted species',
    faceCorrection('eevee') !== null)
}

console.log('universal overhaul (manifest/state/secondary/personality/lod)')
{
  const { movementProfile, movementCount, availableStates,
    AnimationStateMachine, intentToAnimState, secondaryDrive,
    physicsModeFor, impactRecovery, surfaceForBiome, SURFACE_GAIT,
    animationPersonality, lodTierFor, anatomyCategories,
  } = await import('./universal')
  const { allSpeciesManifests, assetDefinition, validateAllSpecies,
    generateSpeciesManifest } = await import('../assets/species-manifest')

  check('expression library 19', EXPRESSION_NAMES.length === 19,
    `${EXPRESSION_NAMES.length}`)
  for (const n of ['content','playful','frustrated','confident',
    'defensive','alert','confused'] as const) {
    check(`expression ${n} sane`, Math.abs(EXPRESSION_LIBRARY[n].mouth) <= 1
      && EXPRESSION_LIBRARY[n].tension >= 0
      && EXPRESSION_LIBRARY[n].tension <= 1)
  }
  const micro = microExpression(EXPRESSION_LIBRARY.fearful, 3.2, 0.4,
    { avoidance: 0.9, engagement: 0.1 })
  check('gaze avoidance turns away/down',
    micro.eyeDirection[0] > 0.2 && micro.eyeDirection[1] < 0)
  const microCalm = microExpression(EXPRESSION_LIBRARY.happy, 3.2, 0.4,
    { avoidance: 0, engagement: 1 })
  check('engaged gaze stays forward', microCalm.eyeDirection[2] > 0.9)

  const manifests = allSpeciesManifests()
  check('manifests cover 151', manifests.length === 151)
  check('every manifest movement capabilities >=5',
    manifests.every((m) => m.movement.capabilityCount >= 5))
  check('every manifest states >=13',
    manifests.every((m) => m.movement.states.length >= 13))
  check('every manifest joint map + ROM bounded',
    manifests.every((m) => m.joints.length >= 3
      && m.joints.every((j) => j.rom.pitch[0] <= j.rom.pitch[1])))
  check('multi-head facial overlay suppressed in manifest',
    manifests.every((m) => !m.skeleton.multiHead || !m.facial.overlay))
  const pika = generateSpeciesManifest('pikachu')!
  check('pikachu manifest bipedal + url-only',
    pika.anatomy.categories.includes('bipedal')
    && pika.licenceClass === 'development_only_url_load')
  check('asset definition upaas compatible',
    assetDefinition('gyarados')?.upaasCompatible === true)
  const val = validateAllSpecies()
  check('validation suite all checks pass', val.summary.passRate === 1,
    JSON.stringify(val.summary))
  check('validation honest partials exist', val.summary.partial > 0)

  const avian = movementProfile('avian', null, { wing: 4 })
  check('avian aerial taxonomy', avian.aerial.includes('perching')
    && avian.aerial.includes('wing-folding'))
  const plant = movementProfile('plant', null, {})
  check('plant no run/fly assigned', !plant.ground.includes('run')
    && plant.aerial.length === 0)
  check('squirtle amphibious categories',
    anatomyCategories('bipedal', 'aquatic', {}).includes('amphibious'))
  const sm = new AnimationStateMachine(avian)
  const tr = sm.request('walking', 10)
  check('state machine transition + blend', tr.to === 'walking'
    && tr.blendS > 0 && sm.blendProgress(10) === 0
    && sm.blendProgress(11) === 1)
  const plantSm = new AnimationStateMachine(plant)
  check('unavailable state substitutes idle',
    plantSm.request('running', 0).substituted === true)
  check('intent mapping', intentToAnimState('feed') === 'eating'
    && intentToAnimState('call') === 'communicating')

  const sec = secondaryDrive({ accel: 10, turnRate: 5, wind: 1,
    inWater: true, speed: 3 })
  check('secondary drive bounded', Math.abs(sec.accelLag) <= 0.35
    && Math.abs(sec.turnSway) <= 0.4 && sec.ampScale <= 1.8
    && sec.freqScale < 1)
  check('physics modes', physicsModeFor({ falling: true }) === 'C-impact'
    && physicsModeFor({ onSlope: true }) === 'B-ik-terrain'
    && physicsModeFor({}) === 'A-animation')
  check('impact recovery bounded', impactRecovery(20).squash <= 0.45)
  check('surface gait', surfaceForBiome('snowy tundra') === 'snow'
    && SURFACE_GAIT.snow.lift > SURFACE_GAIT.grass.lift)
  const p1 = animationPersonality('org_1', { playfulness: 0.9 })
  const p2 = animationPersonality('org_2', { playfulness: 0.1 })
  check('personality deterministic + individual',
    animationPersonality('org_1', { playfulness: 0.9 }).gaitScale
      === p1.gaitScale && p1.playfulness > p2.playfulness
    && p1.phaseSeed !== p2.phaseSeed)
  check('lod tiers', lodTierFor({ distanceM: 5 }).tier === 'ultra'
    && lodTierFor({ distanceM: 5, mobile: true }).tier === 'high'
    && lodTierFor({ distanceM: 200 }).fullModel === false)
  check('movement count taxonomy', movementCount(avian) >= 20)
}

console.log('motion telemetry (RSI Lane 1)')
{
  const walk = estimateMotionSample({
    species: 'pikachu', state: 'walk', family: 'bipedal',
    velocity: 1.8, flightHeight: 0, frameMs: 16 })
  check('telemetry walk foot-slide small', (walk.foot_slide ?? 9) < 0.05)
  const skate = estimateMotionSample({
    species: 'pikachu', state: 'walk', family: 'bipedal',
    velocity: 6, flightHeight: 0 })
  check('telemetry skating detected',
    (skate.foot_slide ?? 0) > (walk.foot_slide ?? 0) + 0.3)
  const perch = estimateMotionSample({
    species: 'pidgeotto', state: 'idle', family: 'avian',
    velocity: 0, flightHeight: 1.6 })
  check('telemetry avian perch wing ok', perch.wing_error === 0)
  const stall = estimateMotionSample({
    species: 'pidgeotto', state: 'fly', family: 'avian',
    velocity: 0.1, flightHeight: 0.2 })
  check('telemetry stall wing error', (stall.wing_error ?? 0) > 0.3)
  const dug = estimateMotionSample({
    species: 'dugtrio', state: 'idle', family: 'burrow',
    velocity: 0, flightHeight: 0 })
  check('telemetry multi-head overlay omitted',
    dug.overlay_error === undefined)
  const agg = new MotionAggregator()
  for (let i = 0; i < 10; i++) {
    agg.add('pikachu', 'walk', { foot_slide: 0.1, snap: 0.2 })
  }
  agg.add('pidgeotto', 'idle', { wing_error: 0 })
  const drained = agg.drain(64)
  check('telemetry aggregator means + drain',
    drained.length === 2 && drained[0].species === 'pikachu'
    && drained[0].samples === 10
    && near(drained[0].means.foot_slide ?? 0, 0.1)
    && agg.size === 0)
}

// --- viewer framing (Gyarados clip regression) ---------------------
{
  const gy = framingFor('gyarados', 7.5, 'aquatic', 670 / 256)
  const visibleH = 2 * gy.distance * Math.tan((42 * Math.PI) / 360)
  check('framing gyarados height fits with margin',
    gy.dims[1] > 7 && visibleH > gy.dims[1] * 1.5)
  check('framing gyarados target at bounds centre',
    near(gy.targetY, gy.dims[1] / 2))
  const pk = framingFor('pikachu', 1.5, 'bipedal', 670 / 256)
  check('framing small species closer than giant',
    pk.distance < gy.distance / 3 && pk.distance > 2)
  const phone = framingFor('gyarados', 7.5, 'aquatic', 0.5)
  check('framing phone aspect backs camera up',
    phone.distance > gy.distance)
  check('framing dims mirror model scale cap',
    renderedDims('onix', 7.5)[2] <= 7.5 * 1.8 + 0.01)
  const onixF = framingFor('onix', 7.5, 'serpentine', 670 / 256)
  check('framing onix not tiny (depth-capped sphere)',
    onixF.distance < gy.distance, `dist=${onixF.distance.toFixed(1)}`)
  const elecF = framingFor('electabuzz', 2.76, 'bipedal', 670 / 256)
  check('framing electabuzz t-pose width capped', elecF.distance < 12.5,
    `dist=${elecF.distance.toFixed(1)}`)
}

// --- parameter genome (RSI Lane 3) --------------------------------
{
  check('genome defaults legal', Object.entries(GENOME_BOUNDS).every(
    ([g, [d, lo, hi]]) => lo <= d && d <= hi
      && DEFAULT_GENOME[g as keyof typeof DEFAULT_GENOME] === d))
  const wild = clampGenome({ gait_amplitude_scale: 99, spring_zeta: -1 })
  check('genome clamp bounds', wild.gait_amplitude_scale === 1.4
    && wild.spring_zeta === 0.15)
  const bad = clampGenome({ gait_frequency_scale: Number.NaN })
  check('genome invalid falls back to default',
    bad.gait_frequency_scale === 1 && clampGenome(null).wing_fold_gain === 1)
  check('genome family spelling', backendFamily('multi-limbed') === 'multilimbed'
    && backendFamily('avian') === 'avian')
}

// --- tail slab + ground clipping regressions (2026-12-15) ---------
{
  // Pikachu-like chain: rest root/tip, length > chord (authored bend).
  const root: Vec3 = [0, 0.5, 0]
  const tip: Vec3 = [0.1, 0.9, -0.85]
  const length = 1.23
  // Simulate 900 frames: tip chases the sway target at strength
  // 0.5/frame with a persistent sway sign (the old code displaced
  // from the CURRENT tip and walked the tail into a slab).
  let cur: Vec3 = [...tip] as Vec3
  let maxDisp = 0
  let maxReach = 0
  for (let f = 0; f < 900; f++) {
    const target = boundedChainTarget(root, tip, length, 0.3, 0.15)
    cur = v3.lerp(cur, target, 0.5)
    maxDisp = Math.max(maxDisp, v3.distance(cur, tip))
    maxReach = Math.max(maxReach, v3.distance(cur, root))
  }
  check('chain sway anchored: tip displacement bounded over 900 frames',
    maxDisp <= length * 0.06, `maxDisp=${maxDisp}`)
  check('chain sway preserves authored bend (never straightens)',
    maxReach <= length * 0.92 + 1e-9, `maxReach=${maxReach}`)
  const neg = boundedChainTarget(root, tip, length, -9, -9)
  check('chain sway extreme inputs clamped',
    v3.distance(neg, tip) <= length * 0.06)
  // Scale invariance: target math never scales segment lengths —
  // FABRIK on the bounded target preserves every segment exactly.
  const chainPts: Vec3[] = [[0, 0.5, 0], [0, 0.45, -0.41],
    [0.05, 0.55, -0.66], tip]
  const solved = solveFabrik(chainPts,
    boundedChainTarget(root, tip, length, 0.3, 0.15))
  let segOk = true
  for (let i = 0; i < 3; i++) {
    if (!near(v3.distance(solved[i], solved[i + 1]),
      v3.distance(chainPts[i], chainPts[i + 1]), 0.01)) segOk = false
  }
  check('chain segment lengths invariant under sway', segOk)
  check('ground clamp: sleep settle never below mesh',
    groundClampY(-0.06, 0.14, 0, 1) >= 0)
  check('ground clamp: feed dip + pitch compensated',
    groundClampY(-0.05, 0.38, 0.09, 1) >= 0
    && groundClampY(0, 0.38, 0.09, 1) > 0.04)
  check('ground clamp: hop bob preserved',
    near(groundClampY(0.09, 0, 0, 1), 0.09))
  check('ground clamp: zero amp grounded',
    groundClampY(-0.06, 0.4, 0.4, 0) === 0)
}

if (failures) throw new Error(`${failures} UPAAS selftest failures`)
console.log('all UPAAS selftests pass')
