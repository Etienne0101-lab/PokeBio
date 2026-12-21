// UPAAS animator — additive articulation/expression layer.
//
// Runs AFTER shipped clips (AnimationController) and the UCAS
// procedural layer each frame, adding: facial expression, head/eye
// look-at, reach IK, foot-placement IK, FABRIK tail/spine chains, and
// spring-damper secondary motion (ears, tail, wings, antennae, fins).
// Additive layers compose: locomotion + look + expression + secondary
// happen simultaneously without interrupting each other.
//
// Bone offsets are tracked per bone and removed before re-applying, so
// the layer composes with clip/procedural writers instead of fighting
// or accumulating. If another writer overwrote a bone since last frame
// (detected by quaternion mismatch), its value is treated as the base.
import * as THREE from 'three'
import { auditHeadAnchor } from '../assets/model-audit'
import {
  SpringDamper, boundedChainTarget, clamp, clamp01, solveFabrik,
  solveTwoBone, v3, yawPitchOf, type Vec3,
} from './math'
import {
  blinkAmount, microExpression, type OrganismExpression,
} from './expression'
import {
  secondaryDrive, type SecondaryEnv,
} from './universal'
import { romFor, type FidelityLevel, type RigFamily } from './anatomy'
import { mapRig, type MappedBone, type RigMap } from './rigMap'
import {
  DEFAULT_FACE_MODE, faceOverlaySuppressed, faceParamsFromExpression,
  facialControlStrength,
  resolveFaceMode, resolveFaceRegistration, scaleExpressionIntensity,
  speciesFaceStyle,
  type FaceMode, type HeadMetrics,
} from './facialOverlay'
import { FacialOverlayMesh } from './facialOverlayMesh'
import {
  clampGenome, DEFAULT_GENOME, type ParamGenome,
} from '../telemetry/paramGenome'

export interface UpaasParams {
  expression: OrganismExpression
  /** Look target in organism-local space (+Z forward), or null. */
  lookTargetLocal?: Vec3 | null
  /** Reach target in organism-local space, or null. */
  reachTargetLocal?: Vec3 | null
  /** Terrain height sampler (world x,z) for foot-placement IK. */
  terrainHeightAt?: ((x: number, z: number) => number | null) | null
  /** Organism world position + heading, for terrain IK. */
  worldPosition?: Vec3
  heading?: number
  /** Secondary-motion strength 0..1. */
  secondary?: number
  fidelity?: FidelityLevel
  velocity?: number
  /** Blink phase seed (per individual). */
  seed?: number
  /** Facial rendering mode. Default hybrid: real-time overlay face
   *  carries eyes/brows/mouth (sampled Gen-1 rigs have no blendshapes
   *  or eye bones), bones carry jaw/ears/head. 'bones' = rig only,
   *  'overlay' = overlay only. Habitat passes hybrid at L0 only. */
  faceMode?: FaceMode
  /** Expression intensity multiplier (viewer slider). Default 1. */
  faceIntensity?: number
  /** Species slug for overlay face styling (iris/cheeks/beak). */
  species?: string
  /** Display height (world units) for overlay head-size heuristic. */
  displayHeight?: number
  /** Camera world position for overlay billboard/turn-away fade. */
  cameraPosition?: Vec3 | null
  /** Environment for secondary motion (wind/water); accel/turn derived. */
  env?: SecondaryEnv
  /** RSI Lane 3 approved parameter genome; defaults when absent. */
  genome?: Partial<ParamGenome>
}

/** Mutable per-frame drive channel (mirrors OrganismDrive pattern). */
export interface UpaasDrive {
  expression: OrganismExpression
  lookTargetLocal: Vec3 | null
  reachTargetLocal: Vec3 | null
  secondary: number
  fidelity: FidelityLevel
  terrainHeightAt?: ((x: number, z: number) => number | null) | null
  onRigMapped?: (rig: RigMap) => void
  faceMode?: FaceMode
  faceIntensity?: number
}

const _q2 = new THREE.Quaternion()
const _q3 = new THREE.Quaternion()
const _v1 = new THREE.Vector3()
const _v2 = new THREE.Vector3()
const _e = new THREE.Euler()

interface OffsetRecord {
  offset: THREE.Quaternion
  applied: THREE.Quaternion
  /** Exact base the offset was composed on. Returning this (instead
   *  of current*offset^-1) when the bone still holds our applied
   *  value prevents drift when another writer's pose coincidentally
   *  lands within the mismatch threshold of our applied value. */
  base: THREE.Quaternion
}

interface BindTransform {
  scale: THREE.Vector3
  position: THREE.Vector3
}

interface ChainRest {
  rootLocal: Vec3
  tipLocal: Vec3
  length: number
}

export class UpaasAnimator {
  readonly rig: RigMap
  private family: RigFamily
  private body: THREE.Group
  private instance: THREE.Object3D
  private offsets = new Map<THREE.Bone, OffsetRecord>()
  private springs = new Map<string, SpringDamper>()
  private smoothedExpr: OrganismExpression | null = null
  private faceOverlay: FacialOverlayMesh | null = null
  /** Measured head geometry (body-local rest units) or null. */
  private headMetrics: HeadMetrics | null = null
  private headMetricsTried = false
  /** 0..1 how much face the rig itself can show (see facialOverlay). */
  readonly facialStrength: number
  /** Bind-pose scale/position per mapped bone: hard invariant —
   *  animation layers never grow/shrink/translate bones. */
  private bindTransforms = new Map<THREE.Bone, BindTransform>()
  private chainRest = new Map<string, ChainRest>()
  private prevVelocity = 0
  private prevHeading: number | null = null
  private genome: ParamGenome = { ...DEFAULT_GENOME }
  private lookYaw = new SpringDamper(0, 7, 0.85)
  private lookPitch = new SpringDamper(0, 7, 0.85)

  constructor(
    body: THREE.Group, instance: THREE.Object3D, family: RigFamily,
  ) {
    this.body = body
    this.instance = instance
    this.family = family
    this.rig = mapRig(instance)
    this.facialStrength = facialControlStrength(this.rig)
    // Measure head geometry NOW, while the instance is still
    // parentless at rest scale/offset: later it sits under heading/
    // posture transforms that would rotate the measured axes.
    this.headMetricsTried = true
    try { this.headMetrics = this.measureHeadMetrics() } catch {
      this.headMetrics = null
    }
    for (const mapped of this.rig.bones) {
      this.bindTransforms.set(mapped.bone, {
        scale: mapped.bone.scale.clone(),
        position: mapped.bone.position.clone(),
      })
    }
    // Rest chain geometry (body-local) for anchored FABRIK sway.
    try {
      instance.updateMatrixWorld(true)
      body.updateWorldMatrix(true, false)
      for (const key of ['tail', 'spine'] as const) {
        const chain = this.rig.chains[key]
        if (!chain || chain.length < 2) continue
        const pts = chain.map((m) => m.bone.getWorldPosition(
          new THREE.Vector3()))
        let length = 0
        for (let i = 1; i < pts.length; i++) {
          length += pts[i].distanceTo(pts[i - 1])
        }
        const toLocal = (w: THREE.Vector3): Vec3 => {
          const l = body.worldToLocal(w.clone())
          return [l.x, l.y, l.z]
        }
        this.chainRest.set(key, {
          rootLocal: toLocal(pts[0]),
          tipLocal: toLocal(pts[pts.length - 1]),
          length,
        })
      }
    } catch { /* anchored sway falls back to bounded current tip */ }
  }

  /** Hard invariant: mapped bones keep bind scale + position.
   *  Eyes keep bind x/z; blink owns y relative to bind. */
  private enforceBindTransforms(): void {
    for (const mapped of this.rig.bones) {
      const bind = this.bindTransforms.get(mapped.bone)
      if (!bind) continue
      mapped.bone.position.copy(bind.position)
      if (mapped.component === 'eyes') {
        mapped.bone.scale.x = bind.scale.x
        mapped.bone.scale.z = bind.scale.z
      } else {
        mapped.bone.scale.copy(bind.scale)
      }
    }
  }

  /** Hide the facial overlay (drive absent / UPAAS toggled off). */
  hideFaceOverlay(): void {
    this.faceOverlay?.hide()
  }

  /** Dispose overlay GPU resources (model unmount/species change). */
  disposeFaceOverlay(): void {
    this.faceOverlay?.dispose()
    this.faceOverlay = null
  }


  /**
   * Measure the head from skinned geometry: vertices weighted to the
   * head subtree (jaw included; hair/ears/antennae excluded so crests
   * don't inflate the face), in body-local rest coordinates relative
   * to the head bone. Bind-pose positions + weights only, so the
   * result is pose-independent. One-time, sampled.
   */
  private measureHeadMetrics(): HeadMetrics | null {
    const headBone = this.bonesOf('head')[0]?.bone
    if (!headBone) return null
    const headSet = new Set<THREE.Bone>()
    headBone.traverse((obj) => {
      const b = obj as THREE.Bone
      if (!b.isBone) return
      if (b !== headBone
        && /hair|crest|ear(?!th)|antenna|feeler|whisker|horn|spike|frill|mane|fin/i.test(b.name || '')) {
        return
      }
      headSet.add(b)
    })
    this.instance.updateMatrixWorld(true)
    const headPos = headBone.getWorldPosition(new THREE.Vector3())
    const xs: number[] = []
    const ys: number[] = []
    const zs: number[] = []
    const v = new THREE.Vector3()
    this.instance.traverse((obj) => {
      const mesh = obj as THREE.SkinnedMesh
      if (!mesh.isSkinnedMesh || !mesh.skeleton) return
      const geo = mesh.geometry
      const posAttr = geo.attributes.position
      const idxAttr = geo.attributes.skinIndex
      const wAttr = geo.attributes.skinWeight
      if (!posAttr || !idxAttr || !wAttr) return
      const bones = mesh.skeleton.bones
      const stride = Math.max(1, Math.floor(posAttr.count / 6000))
      for (let i = 0; i < posAttr.count; i += stride) {
        let wHead = 0
        for (let k = 0; k < 4; k++) {
          const bone = bones[idxAttr.getComponent(i, k)]
          if (bone && headSet.has(bone)) wHead += wAttr.getComponent(i, k)
        }
        if (wHead < 0.45) continue
        v.fromBufferAttribute(posAttr, i).applyMatrix4(mesh.matrixWorld)
        xs.push(v.x - headPos.x)
        ys.push(v.y - headPos.y)
        zs.push(v.z - headPos.z)
      }
    })
    if (xs.length < 24) return null
    const pct = (arr: number[], q: number) => {
      const sorted = [...arr].sort((a, b) => a - b)
      return sorted[Math.min(sorted.length - 1,
        Math.max(0, Math.floor(q * sorted.length)))]
    }
    // v2 head CORE bounds (2026-12-14 cross-model screenshots):
    // ears/crests/horns are often skinned to the head bone itself, so
    // full bounds inflated the top and pushed the eye line above the
    // painted eyes (sandshrew/nidoqueen/alakazam double eyes). Core
    // percentiles trim appendage outliers; eye line sits at the
    // middle of the core, where painted eyes actually are; front
    // offset is measured in the eye band, not at snout/beak tip.
    const width = pct(xs, 0.90) - pct(xs, 0.10)
    const bottom = pct(ys, 0.08)
    const top = pct(ys, 0.84)
    const height = top - bottom
    if (width < 0.03 || height < 0.03) return null
    const eyeLineY = bottom + 0.50 * height
    const centerAll = pct(xs, 0.5)
    const bandX: number[] = []
    const bandZ: number[] = []
    for (let i = 0; i < xs.length; i++) {
      if (Math.abs(ys[i] - eyeLineY) <= height * 0.24
        && Math.abs(xs[i] - centerAll) <= width * 0.34) {
        bandX.push(xs[i]); bandZ.push(zs[i])
      }
    }
    return {
      width,
      height,
      centerX: bandX.length >= 12 ? pct(bandX, 0.5) : centerAll,
      eyeLineY,
      frontOffset: bandZ.length >= 12 ? pct(bandZ, 0.88) : pct(zs, 0.90),
      samples: xs.length,
    }
  }

  private updateFaceOverlay(
    elapsed: number, e: OrganismExpression,
    blinkL: number, blinkR: number, p: UpaasParams,
  ): void {
    const resolved = resolveFaceMode(p.faceMode ?? DEFAULT_FACE_MODE, this.facialStrength)
    // Multi-head species: one plane cannot register on several heads
    // (dugtrio rotated-face screenshot). Bones/posture still express.
    const headNames = this.bonesOf('head').map((b) => b.name)
    if (!resolved.overlay
      || faceOverlaySuppressed(p.species ?? '', headNames)) {
      this.hideFaceOverlay(); return
    }
    if (!this.faceOverlay) {
      try {
        this.faceOverlay = new FacialOverlayMesh()
      } catch {
        return // no canvas: bone expression continues, labelled in UI
      }
      // Parent to the scene root of the instance so world transforms
      // we compute each frame apply directly.
      let root: THREE.Object3D = this.instance
      while (root.parent) root = root.parent
      root.add(this.faceOverlay.mesh)
    }
    const displayH = p.displayHeight ?? 1
    const reg = resolveFaceRegistration(
      this.headMetrics, displayH, this.family, p.species ?? '')
    this.body.updateWorldMatrix(true, false)
    const bodyQ = this.body.getWorldQuaternion(new THREE.Quaternion())
    const facing = new THREE.Vector3(0, 0, 1).applyQuaternion(bodyQ)
    const up = new THREE.Vector3(0, 1, 0).applyQuaternion(bodyQ)
    const headBone = this.bonesOf('head')[0]?.bone
    let anchor: THREE.Vector3
    if (headBone) {
      headBone.updateWorldMatrix(true, false)
      anchor = headBone.getWorldPosition(new THREE.Vector3())
    } else {
      // No head bone mapped (e.g. oddish): anchor near the top-front
      // of the body so expression still reads.
      const auditAnchor = auditHeadAnchor(p.species ?? '')
      anchor = this.body.getWorldPosition(new THREE.Vector3())
        .addScaledVector(up, displayH * (auditAnchor?.heightFrac ?? 0.72))
        .addScaledVector(facing, displayH * (auditAnchor?.forwardFrac ?? 0))
    }
    const style = speciesFaceStyle(p.species ?? '')
    const scaled = scaleExpressionIntensity(e,
      (p.faceIntensity ?? 1) * this.genome.expression_intensity)
    const params = faceParamsFromExpression(scaled, blinkL, blinkR, style)
    // Metrics are body-local rest units; body world scale (~1, plus
    // posture puff) converts them to world units each frame.
    const bodyScale = this.body.getWorldScale(new THREE.Vector3()).x || 1
    this.faceOverlay.update(
      elapsed, anchor, facing, up,
      p.cameraPosition ? new THREE.Vector3(...p.cameraPosition) : null,
      reg.planeWidth * bodyScale, params, style, resolved.overlayOpacity,
      reg.planeHeight * bodyScale,
      [reg.anchorRight * bodyScale, reg.anchorUp * bodyScale,
        reg.anchorForward * bodyScale])
  }

  private spring(key: string, omega: number, zeta: number): SpringDamper {
    let s = this.springs.get(key)
    if (!s) { s = new SpringDamper(0, omega, zeta); this.springs.set(key, s) }
    // RSI Lane 3 genome: stiffness scale + damping (gene is absolute
    // zeta around the shipped 0.35, applied as a ratio per spring).
    s.omega = omega * this.genome.spring_omega_scale
    s.zeta = Math.max(0.05, Math.min(1.2,
      zeta * (this.genome.spring_zeta / 0.35)))
    return s
  }

  /** Current base quaternion of a bone with our previous offset removed. */
  private baseQuaternion(bone: THREE.Bone): THREE.Quaternion {
    const rec = this.offsets.get(bone)
    if (!rec) return bone.quaternion.clone()
    // If another writer (clip/procedural) overwrote the bone, its
    // current value is the new base — do not subtract a stale offset.
    if (bone.quaternion.angleTo(rec.applied) > 0.02) {
      return bone.quaternion.clone()
    }
    return rec.base.clone()
  }

  private applyOffset(bone: THREE.Bone, offset: THREE.Quaternion): void {
    const base = this.baseQuaternion(bone)
    const applied = base.clone().multiply(offset)
    bone.quaternion.copy(applied)
    this.offsets.set(bone, {
      offset: offset.clone(), applied: applied.clone(), base,
    })
  }

  private applyEuler(
    mapped: MappedBone, pitch: number, yaw: number, roll: number,
  ): void {
    const rom = romFor(this.family, mapped.component)
    _e.set(
      clamp(pitch, rom.pitch[0], rom.pitch[1]),
      clamp(yaw, rom.yaw[0], rom.yaw[1]),
      clamp(roll, rom.roll[0], rom.roll[1]),
      'YXZ',
    )
    this.applyOffset(mapped.bone, _q2.setFromEuler(_e))
  }

  /** Orient a bone so its child direction points at a world target. */
  private orientToward(
    mapped: MappedBone, worldTarget: THREE.Vector3, maxAngle: number,
    strength = 1,
  ): void {
    const bone = mapped.bone
    const child = bone.children.find((c) => (c as THREE.Bone).isBone)
    if (!child) return
    bone.updateWorldMatrix(true, false)
    child.updateWorldMatrix(true, false)
    const bonePos = bone.getWorldPosition(_v1)
    const childPos = child.getWorldPosition(_v2)
    const currentDir = childPos.sub(bonePos)
    if (currentDir.lengthSq() < 1e-10) return
    currentDir.normalize()
    const desiredDir = worldTarget.clone().sub(bonePos)
    if (desiredDir.lengthSq() < 1e-10) return
    desiredDir.normalize()
    const angle = currentDir.angleTo(desiredDir)
    if (angle < 1e-4) return
    const axis = new THREE.Vector3().crossVectors(currentDir, desiredDir)
    if (axis.lengthSq() < 1e-10) return
    axis.normalize()
    const deltaWorld = new THREE.Quaternion()
      .setFromAxisAngle(axis, Math.min(angle, maxAngle) * strength)
    const boneWorldQ = bone.getWorldQuaternion(new THREE.Quaternion())
    const parentWorldQ = bone.parent
      ? bone.parent.getWorldQuaternion(new THREE.Quaternion())
      : new THREE.Quaternion()
    const desiredLocal = parentWorldQ.invert()
      .multiply(deltaWorld).multiply(boneWorldQ)
    const base = this.baseQuaternion(bone)
    const offset = base.clone().invert().multiply(desiredLocal)
    this.applyOffset(bone, offset)
    bone.updateWorldMatrix(false, true)
  }

  private bonesOf(component: MappedBone['component']): MappedBone[] {
    return this.rig.byComponent[component] ?? []
  }

  update(elapsed: number, dt: number, p: UpaasParams): void {
    const fidelity = p.fidelity ?? 0
    if (fidelity >= 3) { this.reset(); return }
    const step = Math.min(dt, 0.05)
    this.genome = clampGenome(p.genome)
    const secondary = clamp01((p.secondary ?? 0.8)
      * this.genome.secondary_gain)
    // Smooth expression transitions (~0.25s) so state changes melt.
    const target = p.expression
    if (!this.smoothedExpr) this.smoothedExpr = { ...target }
    const k = 1 - Math.exp(-step / 0.25)
    const e = this.smoothedExpr
    for (const key of [
      'blinkLeft', 'blinkRight', 'jawOpen', 'mouth', 'tension',
      'alertness', 'droop', 'posture', 'puff', 'headTilt',
    ] as const) {
      e[key] += (target[key] - e[key]) * k
    }
    e.eyeDirection = target.eyeDirection
    // Organic facial behaviour: microexpressions/asymmetry/gaze
    // avoidance (fear-tension turns gaze away/down), bounded.
    const micro = microExpression(e, elapsed, p.seed ?? 0, {
      avoidance: clamp01((e.tension - 0.62) * 1.8),
      engagement: e.alertness,
    })
    e.blinkLeft = micro.blinkLeft; e.blinkRight = micro.blinkRight
    e.mouth = micro.mouth; e.headTilt = micro.headTilt
    e.eyeDirection = micro.eyeDirection
    // Environment-responsive secondary drive (accel/turn derived from
    // drive velocity/heading; wind/water supplied by caller).
    const vel = p.velocity ?? 0
    const accel = step > 0 ? (vel - this.prevVelocity) / step : 0
    this.prevVelocity = vel
    let turnRate = 0
    if (p.heading !== undefined && this.prevHeading !== null && step > 0) {
      let d = p.heading - this.prevHeading
      while (d > Math.PI) d -= Math.PI * 2
      while (d < -Math.PI) d += Math.PI * 2
      turnRate = d / step
    }
    if (p.heading !== undefined) this.prevHeading = p.heading
    const sec = secondaryDrive({
      accel, turnRate, speed: vel,
      wind: p.env?.wind, inWater: p.env?.inWater,
    })

    const t = elapsed
    const blink = blinkAmount(t, p.seed ?? 0, e.alertness,
      clamp01(1 - e.alertness) * (e.blinkLeft + e.blinkRight) / 2)
    const blinkL = clamp01(Math.max(e.blinkLeft, blink))
    const blinkR = clamp01(Math.max(e.blinkRight, blink))
    const tremor = e.tension > 0.75
      ? Math.sin(t * 31) * 0.008 * (e.tension - 0.75) * 4 : 0

    // -- whole-body organic expression (composes over procedural) -----
    // Procedural layer rewrites body transform each frame before us,
    // so additive edits here never accumulate.
    this.body.rotation.x += -e.posture * 0.16 + tremor
    this.body.rotation.z += e.headTilt * 0.25
    // Feet origin: additive posture may never sink the model
    // through the ground mesh.
    this.body.position.y = Math.max(0,
      this.body.position.y + e.posture * 0.05 - e.droop * 0.03)
    const puffScale = clamp(1 + e.puff * 0.07, 0.92, 1.1)
    this.body.scale.x = clamp(this.body.scale.x * puffScale, 0.85, 1.18)
    this.body.scale.z = clamp(this.body.scale.z * puffScale, 0.85, 1.18)
    // Breathing depth follows tension/alertness (secondary layer).
    const breath = Math.sin(t * (1.1 + e.alertness * 1.3))
      * 0.008 * (1.2 - e.tension * 0.6) * secondary
    this.body.scale.y = clamp(this.body.scale.y * (1 + breath), 0.85, 1.18)

    // Real-time facial overlay: runs even for whole-body-fallback
    // rigs — those are exactly the models whose faces cannot move.
    this.updateFaceOverlay(t, e, blinkL, blinkR, p)

    if (this.rig.wholeBodyFallback) { this.enforceBindTransforms(); return }

    // -- look-at: gaze -> neck/head/eyes, ROM-clamped ------------------
    let lookYaw = 0
    let lookPitch = 0
    if (p.lookTargetLocal) {
      const yp = yawPitchOf(p.lookTargetLocal)
      lookYaw = clamp(yp.yaw, -1.25, 1.25)
      lookPitch = clamp(yp.pitch, -0.7, 0.7)
    } else {
      const yp = yawPitchOf(e.eyeDirection)
      lookYaw = clamp(yp.yaw, -1.25, 1.25)
      lookPitch = clamp(yp.pitch, -0.7, 0.7)
    }
    const yaw = this.lookYaw.step(lookYaw, step)
    const pitch = this.lookPitch.step(lookPitch, step)
    for (const neck of this.bonesOf('neck')) {
      this.applyEuler(neck, -pitch * 0.45, yaw * 0.45, e.headTilt * 0.3)
    }
    for (const head of this.bonesOf('head')) {
      this.applyEuler(head,
        -pitch * 0.55 + e.droop * 0.22 - e.posture * 0.1,
        yaw * 0.55,
        e.headTilt + tremor * 2)
    }
    for (const eye of this.bonesOf('eyes')) {
      this.applyEuler(eye, -pitch * 0.5, yaw * 0.5, 0)
      const blinkSide = eye.side < 0 ? blinkL : eye.side > 0 ? blinkR
        : Math.max(blinkL, blinkR)
      const bindY = this.bindTransforms.get(eye.bone)?.scale.y ?? 1
      eye.bone.scale.y = bindY * Math.max(0.08, 1 - blinkSide * 0.92)
    }

    // -- facial: jaw, blendshapes (skipped in overlay-only mode) -------
    const boneFace = (p.faceMode ?? DEFAULT_FACE_MODE) !== 'overlay'
    for (const jaw of boneFace ? this.bonesOf('jaw') : []) {
      this.applyEuler(jaw, e.jawOpen * 0.75 + Math.max(0, e.mouth) * 0.05, 0, 0)
    }
    for (const bs of boneFace ? this.rig.blendshapes : []) {
      const influences = bs.mesh.morphTargetInfluences
      if (!influences) continue
      let value = 0
      switch (bs.semantic) {
        case 'blink':
          value = bs.side < 0 ? blinkL : bs.side > 0 ? blinkR
            : Math.max(blinkL, blinkR)
          break
        case 'jaw': value = e.jawOpen; break
        case 'mouth': value = Math.abs(e.mouth); break
        case 'brow': value = e.tension * 0.8; break
        case 'cheek': value = e.puff; break
        default: value = 0
      }
      influences[bs.index] = clamp01(value)
    }

    // -- secondary appendages: ears / antennae / whiskers / fins -------
    const sway = Math.sin(t * 2.1 * sec.freqScale) * 0.05 * secondary * sec.ampScale * sec.flutter
    const velocityLag = clamp((p.velocity ?? 0) * 0.03, 0, 0.25)
    for (const ear of this.bonesOf('ears')) {
      const s = this.spring(`ear${ear.side}`, 9, 0.3)
      const droopAngle = s.step(e.droop * 0.85 - e.alertness * 0.25, step)
      this.applyEuler(ear,
        droopAngle * 0.7 + sway + velocityLag + sec.accelLag,
        0,
        (ear.side || 1) * droopAngle * 0.55)
    }
    for (const ant of this.bonesOf('antenna')) {
      const s = this.spring(`ant${ant.side}${ant.depth}`, 7, 0.25)
      const v = s.step(Math.sin(t * 2.7 * sec.freqScale + ant.depth) * 0.16 * secondary * sec.ampScale
        + e.alertness * 0.1, step)
      this.applyEuler(ant, v, v * 0.6 * (ant.side || 1), 0)
    }
    for (const fin of this.bonesOf('fin')) {
      const s = this.spring(`fin${fin.side}${fin.depth}`, 8, 0.4)
      const v = s.step(Math.sin(t * 3.1 * sec.freqScale + fin.depth * 0.8) * 0.14 * secondary * sec.ampScale
        + e.posture * 0.12, step)
      this.applyEuler(fin, v, 0, (fin.side || 1) * v * 0.7)
    }
    for (const wing of this.bonesOf('wing')) {
      // Fold/display secondary only; flap stays with UCAS/clips.
      const s = this.spring(`wing${wing.side}${wing.depth}`, 6, 0.45)
      const v = s.step(e.posture * 0.22 + e.tension * 0.1, step)
      this.applyEuler(wing, sec.accelLag * 0.5, sec.turnSway * 0.4, (wing.side || 1) * v * secondary * sec.flutter)
    }

    if (fidelity >= 2) { this.enforceBindTransforms(); return }

    // -- FABRIK chains: tail / spine sway with spring lag ---------------
    this.instance.updateMatrixWorld(true)
    const tailChain = this.rig.chains.tail
    if (tailChain && tailChain.length >= 2) {
      const swayX = this.spring('tailSway', 5.5, 0.28)
        .step(Math.sin(t * 1.9 * sec.freqScale) * (0.16 + e.alertness * 0.2)
          * secondary * sec.ampScale + yaw * 0.12 + sec.turnSway, step)
      this.applyChainSway('tail', tailChain, swayX, e.posture * 0.18)
    }
    const spineChain = this.rig.chains.spine
    if (spineChain && spineChain.length >= 3
      && (this.family === 'serpentine' || this.family === 'aquatic')) {
      const swayX = this.spring('spineSway', 4.5, 0.5)
        .step(Math.sin(t * 1.9) * 0.3 * secondary, step)
      this.applyChainSway('spine', spineChain, swayX, 0)
    }

    if (fidelity >= 1) { this.enforceBindTransforms(); return }

    // -- reach IK (arm chain toward local target) ------------------------
    if (p.reachTargetLocal) {
      const arms = this.bonesOf('arm')
      const hands = this.bonesOf('hand')
      const side: -1 | 1 = p.reachTargetLocal[0] < 0 ? -1 : 1
      const chain = [
        ...arms.filter((a) => a.side === side || a.side === 0),
        ...hands.filter((h) => h.side === side || h.side === 0),
      ].sort((a, b) => a.depth - b.depth)
      if (chain.length >= 2) {
        const targetWorld = this.localToWorld(p.reachTargetLocal)
        this.applyFabrikChain(chain, targetWorld, 0.9)
      }
    }

    // -- foot-placement IK to terrain ------------------------------------
    if (p.terrainHeightAt && p.worldPosition) {
      this.applyFootPlacement(p)
    }
    this.enforceBindTransforms()
  }

  private localToWorld(local: Vec3): THREE.Vector3 {
    this.body.updateWorldMatrix(true, false)
    return this.body.localToWorld(new THREE.Vector3(...local))
  }

  /** FABRIK-solve a bone chain toward a world target, then orient. */
  private applyFabrikChain(
    chain: MappedBone[], targetWorld: THREE.Vector3, strength: number,
  ): void {
    this.instance.updateMatrixWorld(true)
    const points: Vec3[] = chain.map((m) => {
      const wp = m.bone.getWorldPosition(new THREE.Vector3())
      return [wp.x, wp.y, wp.z]
    })
    // Virtual tip beyond last bone so the end bone also orients.
    const tipBone = chain[chain.length - 1].bone
    const tipChild = tipBone.children.find((c) => (c as THREE.Bone).isBone)
    const tipPos = tipChild
      ? tipChild.getWorldPosition(new THREE.Vector3())
      : new THREE.Vector3(...points[points.length - 1])
        .add(new THREE.Vector3(0, 0.2, 0))
    points.push([tipPos.x, tipPos.y, tipPos.z])
    const solved = solveFabrik(points,
      [targetWorld.x, targetWorld.y, targetWorld.z], 10)
    chain.forEach((mapped, i) => {
      const next = solved[i + 1]
      if (!next) return
      const rom = romFor(this.family, mapped.component)
      // Chain segments get a per-segment cap well inside single-joint
      // ROM: FABRIK orienting every tail/spine bone by up to the full
      // 70° ROM cumulatively curls the chain out of proportion.
      const chainCap = mapped.component === 'tail' ? 0.38
        : mapped.component === 'spine' ? 0.45 : Infinity
      const maxAngle = Math.min(chainCap, Math.max(
        Math.abs(rom.pitch[0]), Math.abs(rom.pitch[1]),
        Math.abs(rom.yaw[0]), Math.abs(rom.yaw[1])))
      this.orientToward(mapped, new THREE.Vector3(...next), maxAngle, strength)
    })
  }

  /** Lateral sway of a chain via FABRIK toward a rest-anchored,
   *  bounded tip target (see boundedChainTarget: displacing from
   *  the current tip each frame walked Pikachu's tail into a
   *  straightened slab). */
  private applyChainSway(
    key: string, chain: MappedBone[], swayX: number, lift: number,
  ): void {
    const rest = this.chainRest.get(key)
    let targetLocal: Vec3
    if (rest) {
      targetLocal = boundedChainTarget(
        rest.rootLocal, rest.tipLocal, rest.length, swayX, lift)
    } else {
      this.instance.updateMatrixWorld(true)
      const tip = chain[chain.length - 1].bone
        .getWorldPosition(new THREE.Vector3())
      const root = chain[0].bone.getWorldPosition(new THREE.Vector3())
      const length = tip.distanceTo(root) || 1
      const localTip = this.body.worldToLocal(tip.clone())
      const localRoot = this.body.worldToLocal(root.clone())
      targetLocal = boundedChainTarget(
        [localRoot.x, localRoot.y, localRoot.z],
        [localTip.x, localTip.y, localTip.z], length, swayX, lift)
    }
    const targetWorld = this.body.localToWorld(
      new THREE.Vector3(...targetLocal))
    this.applyFabrikChain(chain, targetWorld, 0.5)
  }

  /** Two-bone leg IK: feet planted at terrain height. */
  private applyFootPlacement(p: UpaasParams): void {
    const legs = this.bonesOf('leg')
    const feet = this.bonesOf('foot')
    if (!legs.length || !p.terrainHeightAt) return
    this.instance.updateMatrixWorld(true)
    for (const side of [-1, 1] as const) {
      const upper = legs.filter((l) => l.side === side)
        .sort((a, b) => a.depth - b.depth)[0]
      const lower = legs.filter((l) => l.side === side)
        .sort((a, b) => a.depth - b.depth)[1]
        ?? feet.find((f) => f.side === side)
      if (!upper || !lower) continue
      const footBone = feet.find((f) => f.side === side)?.bone ?? lower.bone
      const rootPos = upper.bone.getWorldPosition(new THREE.Vector3())
      const midPos = lower.bone.getWorldPosition(new THREE.Vector3())
      const footPos = footBone.getWorldPosition(new THREE.Vector3())
      const groundY = p.terrainHeightAt(footPos.x, footPos.z)
      if (groundY === null) continue
      const lenA = rootPos.distanceTo(midPos)
      const lenB = Math.max(0.05, midPos.distanceTo(footPos))
      if (lenA < 0.03) continue
      const target: Vec3 = [footPos.x, groundY, footPos.z]
      const pole: Vec3 = [
        rootPos.x + Math.sin(p.heading ?? 0),
        rootPos.y,
        rootPos.z + Math.cos(p.heading ?? 0),
      ]
      const solved = solveTwoBone(
        [rootPos.x, rootPos.y, rootPos.z], lenA, lenB, target,
        v3.sub(pole, [rootPos.x, rootPos.y, rootPos.z]))
      const rom = romFor(this.family, 'leg')
      const maxAngle = Math.max(Math.abs(rom.pitch[0]), Math.abs(rom.pitch[1]))
      this.orientToward(upper, new THREE.Vector3(...solved.mid), maxAngle, 0.85)
      this.orientToward(lower, new THREE.Vector3(...solved.end), maxAngle, 0.85)
    }
  }

  /** Remove all additive offsets (fidelity L3 / disposal). */
  reset(): void {
    this.hideFaceOverlay()
    for (const [bone, rec] of this.offsets) {
      if (bone.quaternion.angleTo(rec.applied) <= 0.02) {
        bone.quaternion.multiply(_q3.copy(rec.offset).invert())
      }
    }
    this.offsets.clear()
    for (const bs of this.rig.blendshapes) {
      if (bs.mesh.morphTargetInfluences) bs.mesh.morphTargetInfluences[bs.index] = 0
    }
    for (const [bone, bind] of this.bindTransforms) {
      bone.scale.copy(bind.scale)
      bone.position.copy(bind.position)
    }
  }
}
