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
import { useFrame } from '@react-three/fiber'
import * as THREE from 'three'
import { clone as cloneSkinned } from 'three/examples/jsm/utils/SkeletonUtils.js'
import {
  displayHeightM, fetchManifest, type ModelManifest,
} from '../assets/model-registry'
import { acquireModel, type LoadedModel, type ModelHandle } from '../assets/asset-loader'
import {
  AnimationController, behaviorToSemantic, type SemanticState,
} from '../animation/AnimationController'
import { ProceduralAnimator } from '../animation/procedural'
import { speciesDisplayHeight, useArtworkTexture } from '../../visualization/pokemonArtwork'
import { speciesColor } from '../../visualization/worldTypes'
import { getZzzTexture } from '../../visualization/OrganismRenderer'
import type { SleepState } from '../../lib/daynight'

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
}

export interface OrganismModelProps {
  species: string
  drive?: OrganismDrive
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
  displayH: number
  materials: THREE.Material[]
}

function buildInstance(manifest: ModelManifest, model: LoadedModel,
                       body: THREE.Group, phaseSeed: number): ReadyModel | null {
  try {
    const instance = cloneSkinned(model.scene) as THREE.Group
    const displayH = displayHeightM(manifest)
    const { size, bounds } = model
    const heightScale = displayH / Math.max(0.001, size.y)
    const lengthScale = (displayH * 1.8) / Math.max(0.001, size.x, size.z)
    const scale = Math.min(heightScale, lengthScale)
    instance.scale.setScalar(scale)
    instance.position.set(
      -((bounds.min.x + bounds.max.x) / 2) * scale,
      -bounds.min.y * scale,
      -((bounds.min.z + bounds.max.z) / 2) * scale,
    )
    // Per-instance materials so sleep dimming / death fade never leak
    // across organisms sharing a template. Geometry stays shared.
    const materials: THREE.Material[] = []
    instance.traverse((obj) => {
      const mesh = obj as THREE.Mesh
      if (!mesh.isMesh) return
      const cloneMat = (m: THREE.Material) => {
        const c = m.clone()
        materials.push(c)
        return c
      }
      mesh.material = Array.isArray(mesh.material)
        ? mesh.material.map(cloneMat)
        : cloneMat(mesh.material)
    })
    const controller = new AnimationController(instance, model.animations)
    const procedural = new ProceduralAnimator(
      body, instance, manifest.locomotion_family, manifest.secondary_family, phaseSeed)
    return { manifest, handle: null as unknown as ModelHandle, instance, controller, procedural, displayH, materials }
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
    species, drive, position, heading = 0, velocity = 0, behavior = 'idle',
    semanticState, sleepState = null, alive = true, energy = 0.8,
    playfulness = 0.5, flightHeight = 0, selected = false, onSelect,
    phaseSeed = 0,
  } = props
  const [ready, setReady] = useState<ReadyModel | null>(null)
  const [failed, setFailed] = useState(false)
  const outer = useRef<THREE.Group>(null)
  const root = useRef<THREE.Group>(null)
  const body = useRef<THREE.Group>(null)
  const zzz = useRef<THREE.Sprite>(null)
  const headingRef = useRef(heading)
  const velocityRef = useRef(0)
  const tiltRef = useRef(new THREE.Quaternion())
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
      if (std.color) std.color.copy(sleepState === 'asleep' ? SLEEP_TINT : WHITE)
      const transparent = opacity < 1
      if (mat.transparent !== transparent) {
        mat.transparent = transparent
        mat.needsUpdate = true
      }
      mat.opacity = opacity
    }
  }, [ready, alive, sleepState])

  useFrame(({ clock }, dt) => {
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
    if (root.current) root.current.position.y = liveFlight
    // Smooth heading (shortest arc) and velocity.
    let dh = liveHeading - headingRef.current
    dh = Math.atan2(Math.sin(dh), Math.cos(dh))
    headingRef.current += dh * (1 - Math.exp(-step / 0.25))
    velocityRef.current += (liveVelocity - velocityRef.current) * (1 - Math.exp(-step / 0.3))
    if (root.current) root.current.rotation.y = headingRef.current
    if (ready) {
      const clipCovers = ready.controller.setState(liveState)
      ready.controller.update(step, velocityRef.current)
      ready.procedural.update(t, step, {
        state: liveState,
        // Real clip playing: procedural becomes an aliveness layer.
        // No clip: procedural carries the state fully.
        intensity: clipCovers ? 0.3 : 1,
        velocity: velocityRef.current,
        energy: liveEnergy,
        playfulness,
      })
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
  const hoverY = flightHeight
  const blobOpacity = alive ? Math.max(0.08, 0.34 - flightHeight * 0.03) : 0.12

  return (
    <group ref={outer} position={position}>
      {/* Blob shadow: cheap grounding, no shadow maps on phones. */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.03, 0]}>
        <circleGeometry args={[displayH * 0.42, 24]} />
        <meshBasicMaterial color="#000000" transparent opacity={blobOpacity} depthWrite={false} />
      </mesh>
      <group ref={root} position={[0, hoverY, 0]}
        onClick={(e) => { e.stopPropagation(); onSelect?.() }}>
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
