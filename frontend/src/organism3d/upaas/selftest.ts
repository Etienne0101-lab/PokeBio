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
