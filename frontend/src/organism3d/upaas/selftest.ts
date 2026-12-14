// UPAAS pure-math selftest (no three.js): run via esbuild bundle + node.
//   npx esbuild src/organism3d/upaas/selftest.ts --bundle --platform=node \
//     --outfile=/tmp/upaas-selftest.mjs && node /tmp/upaas-selftest.mjs
import {
  SpringDamper, clampRom, solveFabrik, solveTwoBone, v3, type Vec3,
} from './math'
import {
  EXPRESSION_LIBRARY, blendExpressions, blinkAmount, emotionLabel,
  expressionFromEmotion, mixExpressions,
} from './expression'
import { COMPONENT_ROM, FAMILY_COMPONENTS, romFor } from './anatomy'
import {
  faceLayout, faceParamsFromExpression, facialControlStrength,
  resolveFaceMode, resolveFaceRegistration, scaleExpressionIntensity,
  speciesFaceStyle, type HeadMetrics,
} from './facialOverlay'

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
  FAMILY_MOVEMENT, effectiveAltitude, wingBoneSide, wingCycleFor,
  wingRotation,
} from '../animation/procedural'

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
  check('floating keeps labelled hover',
    effectiveAltitude('floating', 'idle', 0) >= 0.3)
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

if (failures) throw new Error(`${failures} UPAAS selftest failures`)
console.log('all UPAAS selftests pass')
