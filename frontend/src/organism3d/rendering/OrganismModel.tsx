// OrganismModel — UORIE 3D organism component.
//
// One organism as a real GLB model: manifest from the model registry
// (backend or local fallback), template from the refcounted asset
// loader, per-instance SkeletonUtils clone, semantic AnimationController
// for shipped clips + UCAS procedural layer for everything else.
// Fallback chain is mandatory and seamless: while the model loads (or
// forever, if the CDN is unreachable) the official-artwork billboard
// shows; if artwork also fails, the coloured sphere. The scene never
// breaks offline.
//
// The simulation remains authoritative: position/behaviour/sleep state
// arrive as props; this component only expresses them spatially.
import { useEffect, useMemo, useRef, useState } from 'react'
import { useFrame, useThree } from '@react-three/fiber'
import * as THREE from 'three'
import { clone as cloneSkinned } from 'three/examples/jsm/utils/SkeletonUtils.js'
import {
  displayHeightM, fetchManifest, type ModelManifest,
} from '../assets/model-registry'
import { acquireModel, type LoadedModel, type ModelHandle } from '../assets/asset-loader'
import {
  resolveOrientation, rotatedBounds, type OrientationCorrection,
} from '../assets/model-orientation'
import {
  AnimationController, behaviorToSemantic, type SemanticState,
} from '../animation/AnimationController'
import {
  ProceduralAnimator, effectiveAltitude, groundingDropM,
} from '../animation/procedural'
import {
  correctionFor, ensureCorrectionsLoaded, ensureOverlayLoaded,
  genomeForFamily,
} from '../telemetry/paramGenome'
import { auditFor } from '../assets/model-audit'
import {
  enhanceOrganismMaterials, setMaxAnisotropy, type HdMaterialHandle,
} from './hdTextures'
import {
  authoredAlphaOf, resolveMaterialAlpha, translucentScaleFor,
  type AuthoredAlpha,
} from './materialAlpha'
import { UpaasAnimator, type UpaasDrive } from '../upaas/UpaasAnimator'
import { expressionFromHabitatParams } from '../upaas/expression'
import { DEFAULT_FACE_MODE } from '../upaas/facialOverlay'
import { speciesDisplayHeight, useArtworkTexture } from '../../visualization/pokemonArtwork'
import { speciesColor } from '../../visualization/worldTypes'
import { getZzzTexture } from '../../visualization/OrganismRenderer'
import type { SleepState } from '../../lib/daynight'
import type { ExpressionParams, FidelityLevel } from '../bridge/expressive'

/** Mutable per-frame drive channel (M4): the autonomous movement layer
 *  writes position/heading/velocity/semantic state here every frame;
 *  OrganismModel reads it in useFrame. Avoids React re-render per frame
 *  for up to 24 concurrent models. Props remain the static fallback. */
export interface OrganismDrive {
  position: [number, number, number]
  heading: number
  velocity: number
  semanticState: SemanticState
  flightHeight: number
  energy: number
  /** Meshed-terrain surface normal at the feet (ground families);
   *  the model pitch/roll-aligns to it, smoothed and tilt-clamped.
   *  Absent/up = flat. Flyers/swimmers send up. */
  surfaceNormal?: [number, number, number]
  /** UPAAS expressive body language (habitat only; absent in viewer
   *  pages → neutral posture, unchanged behaviour). Written by the
   *  autonomous layer each frame, already smoothed + bounded. */
  expression?: ExpressionParams
  /** UPAAS fidelity L0–L3: L0 full + facial morphs, L1 posture only,
   *  L2 animation updates throttled, L3 suspended (position resync
   *  only). Absent = L0. */
  fidelity?: FidelityLevel
  /** Gaze target in organism-local space (+Z forward) for UPAAS
   *  head/eye look-at IK at L0/L1. */
  gazeTargetLocal?: [number, number, number] | null
  /** Reach target (local) for UPAAS arm IK at L0 (food/social). */
  reachTargetLocal?: [number, number, number] | null
  /** Terrain sampler for UPAAS foot-placement IK at L0. */
  terrainHeightAt?: ((x: number, z: number) => number | null) | null
}

export interface OrganismModelProps {
  species: string
  drive?: OrganismDrive
  /** UPAAS additive articulation/expression channel. Absent = UCAS only
   *  (habitat default until a caller opts in). */
  upaas?: UpaasDrive
  /** Ground/water-surface position; model feet rest here. */
  position: [number, number, number]
  /** Yaw radians the organism faces (smoothed internally). */
  heading?: number
  /** Scene units/s, drives gait speed. */
  velocity?: number
  behavior?: string
  semanticState?: SemanticState
  sleepState?: SleepState | null
  alive?: boolean
  /** 0..1 physiology energy. */
  energy?: number
  /** 0..1 personality playfulness. */
  playfulness?: number
  /** Hover height above position for flyers/floaters. */
  flightHeight?: number
  selected?: boolean
  onSelect?: () => void
  phaseSeed?: number
}

interface ReadyModel {
  manifest: ModelManifest
  handle: ModelHandle
  instance: THREE.Group
  controller: AnimationController
  procedural: ProceduralAnimator
  upaasAnimator: UpaasAnimator
  displayH: number
  /** Actual rendered height (length cap can shrink below displayH). */
  actualH: number
  materials: THREE.Material[]
  /** Runtime HD texture enhancement (upscaled/sharpened client-side). */
  hd: HdMaterialHandle
  /** Native-axis correction applied to the instance (labelled). */
  orientation: OrientationCorrection
}

function buildInstance(manifest: ModelManifest, model: LoadedModel,
                       body: THREE.Group, phaseSeed: number): ReadyModel | null {
  try {
    const instance = cloneSkinned(model.scene) as THREE.Group
    const displayH = displayHeightM(manifest)
    const { bounds } = model
    // Native-axis normalization BEFORE scaling/grounding and before
    // the procedural/UPAAS constructors inspect bone world positions:
    // Pikachu is authored Z-up/-Y-forward and rendered face-planted
    // uncorrected. Scale/centering use the corrected bounds so the
    // standing height (not the prone length) drives display size and
    // the feet rest exactly on the ground plane.
    const orientation = resolveOrientation(
      manifest.name, manifest.locomotion_family, instance)
    const corrected = rotatedBounds(bounds, orientation.quaternion)
    const size = corrected.getSize(new THREE.Vector3())
    const heightScale = displayH / Math.max(0.001, size.y)
    const lengthScale = (displayH * 1.8) / Math.max(0.001, size.x, size.z)
    const scale = Math.min(heightScale, lengthScale)
    instance.quaternion.set(...orientation.quaternion)
    instance.scale.setScalar(scale)
    // Grounding correction: feetAboveFloor is a body-height RATIO,
    // not native units. Sanity-bounded drop (unreliable ratios like
    // Bulbasaur's 1.0 drop nothing — bbox-min already floors the
    // mesh), plus any validated auto-applied grounding_offset.
    const groundDrop = groundingDropM(
      auditFor(manifest.name)?.grounding?.feetAboveFloor, size.y * scale)
    instance.position.set(
      -((corrected.min.x + corrected.max.x) / 2) * scale,
      -corrected.min.y * scale - groundDrop
        + correctionFor(manifest.name, 'grounding_offset'),
      -((corrected.min.z + corrected.max.z) / 2) * scale,
    )
    // Per-instance materials so sleep dimming / death fade never leak
    // across organisms sharing a template. Geometry stays shared.
    const materials: THREE.Material[] = []
    instance.traverse((obj) => {
      const mesh = obj as THREE.Mesh
      if (!mesh.isMesh) return
      const cloneMat = (m: THREE.Material) => {
        const c = m.clone()
        // Record authored alpha BEFORE any state treatment: BLEND
        // gas/membrane materials (gastly, koffing) must stay
        // translucent in every life state — the sleep/death effect
        // multiplies this, never replaces it (2026-12-20 opaque
        // Gastly blob). BLEND surfaces also stop writing depth and
        // draw after the opaque core so the face reads through.
        const authored = authoredAlphaOf(c)
        const gas = translucentScaleFor(manifest.name, c.name, authored)
        if (gas.forceTransparent) authored.transparent = true
        authored.opacity *= gas.scale
        c.userData.authoredAlpha = authored
        const resolved = resolveMaterialAlpha(authored, 1)
        c.transparent = resolved.transparent
        c.opacity = resolved.opacity
        c.depthWrite = resolved.depthWrite
        if (resolved.renderOrder > 0) {
          mesh.renderOrder = Math.max(mesh.renderOrder, resolved.renderOrder)
        }
        materials.push(c)
        return c
      }
      mesh.material = Array.isArray(mesh.material)
        ? mesh.material.map(cloneMat)
        : cloneMat(mesh.material)
    })
    const hd = enhanceOrganismMaterials(materials, {
      family: manifest.locomotion_family,
      secondaryFamily: manifest.secondary_family,
    })
    const controller = new AnimationController(instance, model.animations)
    const procedural = new ProceduralAnimator(
      body, instance, manifest.locomotion_family, manifest.secondary_family, phaseSeed)
    const upaasAnimator = new UpaasAnimator(
      body, instance, manifest.locomotion_family)
    return { manifest, handle: null as unknown as ModelHandle, instance, controller, procedural, upaasAnimator, displayH, actualH: size.y * scale, materials, hd, orientation }
  } catch {
    return null
  }
}

const UP = new THREE.Vector3(0, 1, 0)
const _normal = new THREE.Vector3()
const _targetTilt = new THREE.Quaternion()
const SLEEP_TINT = new THREE.Color('#9fb4dd')
const WHITE = new THREE.Color('#ffffff')

export function OrganismModel(props: OrganismModelProps) {
  const {
    species, drive, upaas, position, heading = 0, velocity = 0, behavior = 'idle',
    semanticState, sleepState = null, alive = true, energy = 0.8,
    playfulness = 0.5, flightHeight = 0, selected = false, onSelect,
    phaseSeed = 0,
  } = props
  const [ready, setReady] = useState<ReadyModel | null>(null)
  const [failed, setFailed] = useState(false)
  const outer = useRef<THREE.Group>(null)
  const root = useRef<THREE.Group>(null)
  const posture = useRef<THREE.Group>(null)
  const body = useRef<THREE.Group>(null)
  /** L2/L3 animation-update accumulator (fidelity throttling). */
  const lodAccum = useRef(0)
  const zzz = useRef<THREE.Sprite>(null)
  const headingRef = useRef(heading)
  const velocityRef = useRef(0)
  const altitudeRef = useRef(0)
  const tiltRef = useRef(new THREE.Quaternion())
  const gl = useThree((s) => s.gl)
  useEffect(() => {
    void ensureOverlayLoaded()
    void ensureCorrectionsLoaded()
    setMaxAnisotropy(gl.capabilities.getMaxAnisotropy())
  }, [gl])
  const texture = useArtworkTexture(species)
  const billboardH = speciesDisplayHeight(species)
  const displayH = ready?.displayH ?? billboardH

  useEffect(() => {
    let cancelled = false
    let handle: ModelHandle | null = null
    let built: ReadyModel | null = null
    setReady(null)
    setFailed(false)
    ;(async () => {
      const manifest = await fetchManifest(species)
      if (cancelled || !manifest) {
        if (!cancelled) setFailed(true)
        return
      }
      handle = await acquireModel(manifest.model_url, { sizeBytes: manifest.size_bytes })
      if (cancelled || !handle || !body.current) {
        handle?.release()
        if (!cancelled) setFailed(true)
        return
      }
      built = buildInstance(manifest, handle.model, body.current, phaseSeed)
      if (!built) {
        handle.release()
        if (!cancelled) setFailed(true)
        return
      }
      built.handle = handle
      setReady(built)
    })()
    return () => {
      cancelled = true
      if (built) {
        built.controller.dispose()
        built.procedural.reset()
        built.upaasAnimator.reset()
        built.upaasAnimator.disposeFaceOverlay()
        built.hd.dispose()
        built.materials.forEach((m) => m.dispose())
      }
      handle?.release()
    }
    // phaseSeed is an instance constant; species change reloads.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [species])

  const state: SemanticState = semanticState ?? behaviorToSemantic(behavior, {
    alive,
    sleepState,
    flying: flightHeight > 0.5 && ready?.manifest.locomotion_family === 'avian',
    swimming: ready?.manifest.locomotion_family === 'aquatic',
  })

  // Sleep/death material treatment.
  useEffect(() => {
    if (!ready) return
    const opacity = !alive ? 0.3 : sleepState === 'asleep' ? 0.75 : sleepState === 'drowsy' ? 0.9 : 1
    for (const mat of ready.materials) {
      const std = mat as THREE.MeshStandardMaterial
      if (std.color) {
        // Tint relative to the authored base colour (HD layer records
        // it), never flattening materials to plain white.
        const base = (std.userData.hdBaseColor as THREE.Color | undefined) ?? WHITE
        std.color.copy(base)
        if (sleepState === 'asleep') std.color.multiply(SLEEP_TINT)
      }
      // Multiply authored alpha — never force opaque. Forcing
      // transparent=false/opacity=1 awake turned Gastly's BLEND
      // gas cloud into a solid purple shell hiding its face.
      const authored = (mat.userData.authoredAlpha as AuthoredAlpha | undefined)
        ?? authoredAlphaOf(mat)
      const resolved = resolveMaterialAlpha(authored, opacity)
      if (mat.transparent !== resolved.transparent
        || mat.depthWrite !== resolved.depthWrite) {
        mat.transparent = resolved.transparent
        mat.depthWrite = resolved.depthWrite
        mat.needsUpdate = true
      }
      mat.opacity = resolved.opacity
    }
  }, [ready, alive, sleepState])

  // Report UPAAS rig mapping to the caller (viewer inspector).
  const rigReportedFor = useRef<ReadyModel | null>(null)
  useEffect(() => {
    if (ready && upaas?.onRigMapped && rigReportedFor.current !== ready) {
      rigReportedFor.current = ready
      upaas.onRigMapped(ready.upaasAnimator.rig)
    }
  }, [ready, upaas])

  useFrame(({ clock, camera }, dt) => {
    const t = clock.elapsedTime
    const step = Math.min(dt, 0.05)
    // Drive channel (autonomous movement) wins over static props.
    const liveState = drive?.semanticState ?? state
    const liveHeading = drive?.heading ?? heading
    const liveVelocity = drive?.velocity ?? velocity
    const liveFlight = drive?.flightHeight ?? flightHeight
    const liveEnergy = drive?.energy ?? energy
    if (drive && outer.current) {
      outer.current.position.set(drive.position[0], drive.position[1], drive.position[2])
      // Slope alignment: tilt the whole organism (feet origin, blob
      // shadow included) toward the mesh surface normal, clamped so
      // steep ground never tips the model over; smoothed per frame.
      const n = drive.surfaceNormal
      _targetTilt.identity()
      if (n && n[1] < 0.999) {
        _normal.set(n[0], n[1], n[2]).normalize()
        const maxTilt = 0.6 // ~34 degrees
        const angle = Math.acos(Math.max(-1, Math.min(1, _normal.y)))
        if (angle > maxTilt) {
          _normal.lerp(UP, 1 - maxTilt / angle).normalize()
        }
        _targetTilt.setFromUnitVectors(UP, _normal)
      }
      tiltRef.current.slerp(_targetTilt, 1 - Math.exp(-step / 0.18))
      outer.current.quaternion.copy(tiltRef.current)
    }
    // Grounding gate: requested altitude honoured only in airborne
    // states (avian perch at idle/feed/sleep; see effectiveAltitude).
    // Smoothed so takeoff/landing melt instead of popping.
    const family = ready?.manifest.locomotion_family ?? 'bipedal'
    const targetAltitude = effectiveAltitude(family, liveState, liveFlight)
    altitudeRef.current += (targetAltitude - altitudeRef.current)
      * (1 - Math.exp(-step / 0.45))
    if (Math.abs(targetAltitude - altitudeRef.current) < 0.005) {
      altitudeRef.current = targetAltitude
    }
    if (root.current) root.current.position.y = altitudeRef.current
    // Smooth heading (shortest arc) and velocity.
    let dh = liveHeading - headingRef.current
    dh = Math.atan2(Math.sin(dh), Math.cos(dh))
    headingRef.current += dh * (1 - Math.exp(-step / 0.25))
    velocityRef.current += (liveVelocity - velocityRef.current) * (1 - Math.exp(-step / 0.3))
    if (root.current) root.current.rotation.y = headingRef.current

    // --- UPAAS expressive posture (habitat drive only) -------------
    // Posture wrapper sits between heading root and the UCAS body
    // group, so emotion-driven crouch/puff/lean/bounce compose with
    // procedural/clip animation instead of fighting it.
    const expr = drive?.expression
    const fidelity = drive?.fidelity ?? 0
    if (posture.current) {
      if (expr) {
        const moving = velocityRef.current > 0.15
        const bobHz = 1.6 * expr.stride
        const bounceY = moving
          ? Math.abs(Math.sin(t * Math.PI * bobHz + phaseSeed * 6.28))
            * 0.07 * expr.bounce
          : Math.sin(t * 1.5 + phaseSeed * 6.28) * 0.015 * expr.bounce
        const headBobPitch = moving
          ? Math.sin(t * Math.PI * 2 * bobHz + phaseSeed * 6.28)
            * 0.07 * expr.headBob
          : Math.sin(t * 0.9 + phaseSeed * 6.28) * 0.03 * expr.headBob
        const squashY = 1 - expr.crouch * 0.16 + expr.squash
          + expr.puff * 0.05
        const puffXZ = 1 + expr.puff * 0.13 - expr.squash * 0.55
        // Crouch lowers via squashY, never by sinking feet through
        // the terrain mesh.
        posture.current.position.y = Math.max(0, bounceY
          + expr.headHeight * displayH * 0.045 - expr.crouch * displayH * 0.06)
        posture.current.rotation.set(
          expr.headPitch + expr.crouch * 0.16 - expr.headHeight * 0.06
            + headBobPitch,
          expr.gazeYaw,
          expr.leanRoll + expr.crouch * 0.03,
        )
        posture.current.scale.set(puffXZ, Math.max(0.62, squashY), puffXZ)
      } else {
        posture.current.position.y = 0
        posture.current.rotation.set(0, 0, 0)
        posture.current.scale.set(1, 1, 1)
      }
    }

    // --- Fidelity-gated animation update ---------------------------
    // L0/L1 every frame; L2 throttled to ~12 Hz with accumulated dt
    // (motion stays continuous, just coarser); L3 suspended — the
    // drive position above still resyncs the organism each frame.
    let animStep = step
    if (fidelity === 3) {
      animStep = 0
      lodAccum.current = 0
    } else if (fidelity === 2) {
      lodAccum.current += step
      if (lodAccum.current < 0.083) animStep = 0
      else { animStep = Math.min(lodAccum.current, 0.16); lodAccum.current = 0 }
    }
    if (ready && animStep > 0) {
      const clipCovers = ready.controller.setState(liveState)
      ready.controller.update(animStep, velocityRef.current)
      ready.procedural.update(t, animStep, {
        state: liveState,
        // Real clip playing: procedural becomes an aliveness layer.
        // No clip: procedural carries the state fully.
        intensity: clipCovers ? 0.3 : 1,
        velocity: velocityRef.current * (expr?.stride ?? 1),
        energy: liveEnergy,
        playfulness,
        // RSI Lane 3: Stephen-approved overlay genome for this
        // family, shipped defaults otherwise (never auto-applied).
        genome: genomeForFamily(ready.manifest.locomotion_family),
      })
      // UPAAS core additive layer: facial, look-at, IK, secondary —
      // after clips + procedural. Viewer opt-in via `upaas` drive;
      // habitat via expressive drive params (OSIA-derived), adapted
      // through the core's expressionFromHabitatParams. L0 full
      // (reach + foot IK), L1 expression/secondary only.
      if (upaas) {
        ready.upaasAnimator.update(t, animStep, {
          expression: upaas.expression,
          lookTargetLocal: upaas.lookTargetLocal,
          reachTargetLocal: upaas.reachTargetLocal,
          secondary: upaas.secondary,
          fidelity: upaas.fidelity,
          terrainHeightAt: upaas.terrainHeightAt ?? null,
          worldPosition: drive?.position ?? position,
          heading: headingRef.current,
          velocity: velocityRef.current,
          seed: phaseSeed,
          faceMode: upaas.faceMode ?? DEFAULT_FACE_MODE,
          faceIntensity: upaas.faceIntensity ?? 1,
          species,
          displayHeight: ready.actualH,
          cameraPosition: [camera.position.x, camera.position.y, camera.position.z],
          env: { wind: 0.2, inWater: liveState === 'swim' },
          genome: genomeForFamily(ready.manifest.locomotion_family),
        })
      } else if (expr && fidelity <= 1) {
        ready.upaasAnimator.update(t, animStep, {
          expression: expressionFromHabitatParams(expr),
          lookTargetLocal: drive?.gazeTargetLocal ?? null,
          reachTargetLocal: fidelity === 0
            ? drive?.reachTargetLocal ?? null : null,
          secondary: fidelity === 0 ? 0.9 : 0.55,
          fidelity,
          terrainHeightAt: fidelity === 0
            ? drive?.terrainHeightAt ?? null : null,
          worldPosition: drive?.position ?? position,
          heading: headingRef.current,
          velocity: velocityRef.current,
          seed: phaseSeed,
          faceMode: DEFAULT_FACE_MODE,
          genome: genomeForFamily(ready.manifest.locomotion_family),
          species,
          displayHeight: ready.actualH,
          cameraPosition: [camera.position.x, camera.position.y, camera.position.z],
          env: { wind: 0.25, inWater: liveState === 'swim' },
        })
      } else if (ready) {
        // No expression drive (UPAAS toggled off / L2+): overlay off.
        ready.upaasAnimator.hideFaceOverlay()
      }
    }
    if (zzz.current && sleepState === 'asleep') {
      const cycle = (t * 0.35 + Math.abs(phaseSeed % 1)) % 1
      zzz.current.position.y = displayH * 0.95 + cycle * 1.4
      const mat = zzz.current.material as THREE.SpriteMaterial
      mat.opacity = Math.sin(cycle * Math.PI) * 0.95
    }
  })

  const zzzMap = useMemo(
    () => (sleepState === 'asleep' && alive ? getZzzTexture() : null),
    [sleepState, alive],
  )
  const hoverY = 0 // altitude applied per-frame via altitudeRef gate
  const blobOpacity = alive ? 0.22 : 0.1

  return (
    <group ref={outer} position={position}>
      {/* Blob shadow: cheap grounding, no shadow maps on phones. */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.03, 0]}>
        <circleGeometry args={[displayH * 0.42, 24]} />
        <meshBasicMaterial color="#000000" transparent opacity={blobOpacity} depthWrite={false} />
      </mesh>
      <group ref={root} position={[0, hoverY, 0]}
        onClick={(e) => { e.stopPropagation(); onSelect?.() }}>
        <group ref={posture}>
        <group ref={body}>
          {ready ? (
            <primitive object={ready.instance} />
          ) : texture ? (
            // Loading or model failed: artwork billboard (fallback chain).
            <sprite scale={[billboardH, billboardH, 1]} position={[0, billboardH / 2, 0]}>
              <spriteMaterial
                map={texture} transparent depthWrite={false}
                opacity={!alive ? 0.25 : sleepState === 'asleep' ? 0.55 : 1}
                color={sleepState === 'asleep' ? '#9fb4dd' : '#ffffff'}
              />
            </sprite>
          ) : (
            <mesh position={[0, 1.1, 0]}>
              <sphereGeometry args={[1.1, 16, 16]} />
              <meshStandardMaterial
                color={speciesColor(species)} transparent
                opacity={!alive ? 0.25 : 1}
              />
            </mesh>
          )}
        </group>
        </group>
        {zzzMap && (
          <sprite ref={zzz} position={[displayH * 0.4, displayH * 0.95, 0]} scale={[2.2, 1.1, 1]}>
            <spriteMaterial map={zzzMap} transparent opacity={0.9} depthWrite={false} />
          </sprite>
        )}
      </group>
      {selected && (
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.06, 0]}>
          <torusGeometry args={[displayH * 0.62, 0.09, 8, 40]} />
          <meshStandardMaterial color="#ffffff" />
        </mesh>
      )}
      {/* failed state is intentionally silent: billboard IS the fallback */}
      {failed && null}
    </group>
  )
}
