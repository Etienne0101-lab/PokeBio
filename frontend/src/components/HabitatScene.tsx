// Minimal Three.js habitat scene (React Three Fiber). Organisms render
// as UORIE 3D GLB models when enabled (nearest 24; URL-only models with
// artwork-billboard then coloured-sphere fallback — the scene never
// breaks offline), or as official Pokémon artwork billboards when the
// 3D toggle is off (see visualization/pokemonArtwork.ts).
import { useEffect, useMemo, useRef, useState } from 'react'
import { Canvas, useThree } from '@react-three/fiber'
import { speciesColor } from '../visualization/worldTypes'
import { speciesDisplayHeight, useArtworkTexture } from '../visualization/pokemonArtwork'
import { DayNightSky } from '../visualization/DayNightSky'
import { parseSleepState } from '../lib/daynight'
import { OrganismModel } from '../organism3d/rendering/OrganismModel'
import { MAX_FULL_MODELS } from '../visualization/OrganismRenderer'
import {
  useGlbEnvironment, heightfieldSampler,
} from './worldforge/GlbEnvironment'
import { fetchCompartments } from '../lib/environmentAssets'

type HabitatAgent = {
  x: number; y: number; species: string
  sleep_state?: string; chronotype?: string
  behavior?: string; alive?: boolean; energy?: number
}

function BillboardAgent({ a, groundY = 0 }: { a: HabitatAgent; groundY?: number }) {
  const texture = useArtworkTexture(a.species)
  const height = speciesDisplayHeight(a.species)
  const sleepState = parseSleepState(a.sleep_state)
  const opacity = sleepState === 'asleep' ? 0.55 : sleepState === 'drowsy' ? 0.8 : 1
  return (
    <group position={[a.x - 50, groundY + 1.5, a.y - 50]}>
      {texture ? (
        <sprite scale={[height, height, 1]}>
          <spriteMaterial
            map={texture} transparent opacity={opacity} depthWrite={false}
            color={sleepState === 'asleep' ? '#9fb4dd' : '#ffffff'}
          />
        </sprite>
      ) : (
        <mesh>
          <sphereGeometry args={[1.2, 16, 16]} />
          <meshStandardMaterial color={speciesColor(a.species)} transparent opacity={opacity} />
        </mesh>
      )}
    </group>
  )
}

function Agents({ agents, modelsEnabled, groundAt }: {
  agents: HabitatAgent[]
  modelsEnabled: boolean
  /** HD-environment ground height; absent = flat procedural plane. */
  groundAt?: (x: number, z: number) => number
}) {
  const camera = useThree((s) => s.camera)
  const fullSet = useRef(new Set<number>())
  const fullIds = useMemo(() => {
    if (!modelsEnabled) return new Set<number>()
    const cam = camera.position
    const ranked = agents
      .map((a, i) => {
        const d = Math.hypot(a.x - 50 - cam.x, a.y - 50 - cam.z)
        return { i, rank: fullSet.current.has(i) ? d * 0.85 : d }
      })
      .sort((x, y) => x.rank - y.rank)
    const next = new Set(ranked.slice(0, MAX_FULL_MODELS).map((r) => r.i))
    fullSet.current = next
    return next
    // camera position is read at agent-update time by design.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agents, modelsEnabled])

  return (
    <group>
      {agents.map((a, i) => (
        modelsEnabled && fullIds.has(i) ? (
          <OrganismModel
            key={i}
            species={a.species}
            position={[a.x - 50, groundAt ? groundAt(a.x - 50, a.y - 50) : 0, a.y - 50]}
            behavior={a.behavior ?? 'idle'}
            sleepState={parseSleepState(a.sleep_state)}
            alive={a.alive ?? true}
            energy={a.energy}
            phaseSeed={(i % 10) / 10}
          />
        ) : (
          <BillboardAgent key={i} a={a} groundY={groundAt ? groundAt(a.x - 50, a.y - 50) : 0} />
        )
      ))}
    </group>
  )
}

export function HabitatScene({ agents = [] as HabitatAgent[] }) {
  const [modelsEnabled, setModelsEnabled] = useState(true)
  const [hdEnabled, setHdEnabled] = useState(true)
  const [hdUrl, setHdUrl] = useState<string | null>(null)
  const [hdName, setHdName] = useState('')
  // HD compartment environment (first live biome) replaces the
  // procedural plane when available; plane is loading/fallback only.
  useEffect(() => {
    let live = true
    fetchCompartments()
      .then((snap) => {
        if (!live) return
        const entry = snap.entries.find((e) => e.status === 'live')
        if (entry) {
          setHdUrl(entry.sceneWebUrl ?? entry.sceneUrl)
          setHdName(entry.name)
        }
      })
      .catch(() => { /* procedural fallback stays */ })
    return () => { live = false }
  }, [])
  const env = useGlbEnvironment(hdUrl, 100, hdEnabled && !!hdUrl)
  const hdActive = hdEnabled && env.status === 'ready' && !!env.scene
  const groundAt = useMemo(
    () => (hdActive ? heightfieldSampler(env.heightfield, 100) : undefined),
    [hdActive, env.heightfield])
  return (
    <div style={{ position: 'relative' }}>
      <span
        style={{
          position: 'absolute', top: 8, left: 8, zIndex: 2,
          padding: '4px 10px', borderRadius: 999, fontSize: 12,
          border: '1px solid rgba(255,255,255,0.35)',
          background: hdActive ? 'rgba(46,93,51,0.85)' : 'rgba(20,24,32,0.75)',
          color: '#fff', maxWidth: '65%',
        }}
      >
        {hdActive
          ? `HD environment: ${hdName} (generated GLB)`
          : hdEnabled && hdUrl
            ? 'Procedural placeholder — HD environment loading/unavailable'
            : 'Procedural placeholder'}
      </span>
      <span style={{ position: 'absolute', top: 8, right: 8, zIndex: 2, display: 'flex', gap: 6 }}>
        <button
          type="button"
          onClick={() => setHdEnabled((v) => !v)}
          aria-pressed={hdEnabled}
          title="Toggle HD generated environment (procedural placeholder when off)"
          style={{
            padding: '4px 10px', borderRadius: 999, fontSize: 12,
            border: '1px solid rgba(255,255,255,0.35)',
            background: hdEnabled ? 'rgba(46,93,51,0.85)' : 'rgba(20,24,32,0.75)',
            color: '#fff', cursor: 'pointer',
          }}
        >
          HD env {hdEnabled ? 'on' : 'off'}
        </button>
        <button
          type="button"
          onClick={() => setModelsEnabled((v) => !v)}
          aria-pressed={modelsEnabled}
          title="Toggle 3D organism models (artwork billboards when off or unreachable)"
          style={{
            padding: '4px 10px', borderRadius: 999, fontSize: 12,
            border: '1px solid rgba(255,255,255,0.35)',
            background: modelsEnabled ? 'rgba(46,93,51,0.85)' : 'rgba(20,24,32,0.75)',
            color: '#fff', cursor: 'pointer',
          }}
        >
          3D models {modelsEnabled ? 'on' : 'off'}
        </button>
      </span>
      <Canvas camera={{ position: [0, 40, 60], fov: 50 }} style={{ height: 420 }}>
        <DayNightSky radius={90} />
        {hdActive && env.scene ? (
          <primitive object={env.scene} />
        ) : (
          <>
            <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0, 0]}>
              <planeGeometry args={[100, 100]} />
              <meshStandardMaterial color="#1d3a24" />
            </mesh>
            <mesh position={[-30, 1, -20]}>
              <boxGeometry args={[20, 2, 20]} />
              <meshStandardMaterial color="#2a5a8a" />
            </mesh>
          </>
        )}
        <Agents agents={agents} modelsEnabled={modelsEnabled} groundAt={groundAt} />
      </Canvas>
    </div>
  )
}
