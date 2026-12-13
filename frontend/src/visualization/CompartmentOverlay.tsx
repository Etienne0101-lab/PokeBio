// CompartmentOverlay — live environment-compartment cells rendered
// over the HD GLB habitat so environment change is visible as it
// happens. Each of the 20 compartments (100x100 sim grid) maps onto
// the habitat bounds as a translucent biome-coloured ground quad
// (flat at the sampled centre height — an approximation, labelled
// in the legend), with a biome + occupancy label on occupied cells,
// comfort tinting when comfort data is present, and a flash/pulse
// animation when a snapshot diff shows organisms moving in or out.
// Animation runs in useFrame against refs — no per-frame React state.
import { useEffect, useMemo, useRef } from 'react'
import { useFrame } from '@react-three/fiber'
import * as THREE from 'three'
import {
  biomeColor, comfortColor, type CompartmentCell,
} from '../lib/compartments'

export interface FlashState {
  /** cellId → flash start time (ms epoch) + direction. */
  flashes: Map<string, { at: number; dir: 'in' | 'out' }>
}

const FLASH_MS = 2600

function labelTexture(lines: string[], accent: string): THREE.CanvasTexture {
  const canvas = document.createElement('canvas')
  canvas.width = 256
  canvas.height = lines.length > 1 ? 112 : 72
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = 'rgba(12,16,22,0.72)'
  const r = 18
  ctx.beginPath()
  ctx.roundRect(4, 4, canvas.width - 8, canvas.height - 8, r)
  ctx.fill()
  ctx.strokeStyle = accent
  ctx.lineWidth = 4
  ctx.stroke()
  ctx.textAlign = 'center'
  ctx.fillStyle = '#ffffff'
  ctx.font = 'bold 34px system-ui, sans-serif'
  ctx.fillText(lines[0], canvas.width / 2, 48)
  if (lines[1]) {
    ctx.font = '28px system-ui, sans-serif'
    ctx.fillStyle = '#cfd8dc'
    ctx.fillText(lines[1], canvas.width / 2, 88)
  }
  const tex = new THREE.CanvasTexture(canvas)
  tex.colorSpace = THREE.SRGBColorSpace
  return tex
}

function CellQuad({ cell, terrainSizeM, groundAt, flashState }: {
  cell: CompartmentCell
  terrainSizeM: number
  groundAt: (x: number, z: number) => number
  flashState: React.MutableRefObject<FlashState>
}) {
  const fill = useRef<THREE.MeshBasicMaterial>(null)
  const border = useRef<THREE.LineBasicMaterial>(null)
  const sprite = useRef<THREE.Sprite>(null)

  // Grid (0..100, y north) → habitat metres centred on origin,
  // matching the persistent-world render contract exactly.
  const geom = useMemo(() => {
    const toM = (g: number) => (g / 100 - 0.5) * terrainSizeM
    const x0 = toM(cell.bounds.xMin)
    const x1 = toM(cell.bounds.xMax)
    const z0 = toM(cell.bounds.yMin)
    const z1 = toM(cell.bounds.yMax)
    const cx = (x0 + x1) / 2
    const cz = (z0 + z1) / 2
    const w = Math.abs(x1 - x0)
    const d = Math.abs(z1 - z0)
    const y = groundAt(cx, cz) + 0.35
    const borderPts = new Float32Array([
      -w / 2, 0, -d / 2, w / 2, 0, -d / 2,
      w / 2, 0, -d / 2, w / 2, 0, d / 2,
      w / 2, 0, d / 2, -w / 2, 0, d / 2,
      -w / 2, 0, d / 2, -w / 2, 0, -d / 2,
    ])
    return { cx, cz, w, d, y, borderPts }
  }, [cell.bounds, terrainSizeM, groundAt])

  const baseColor = useMemo(() => {
    const c = new THREE.Color(biomeColor(cell.biome))
    if (cell.comfort !== null) {
      // Comfort tint: blend biome colour toward green/amber/red.
      c.lerp(new THREE.Color(comfortColor(cell.comfort)), 0.45)
    }
    return c
  }, [cell.biome, cell.comfort])

  const label = cell.occupancy > 0
    ? `${cell.biomeName} · ${cell.occupancy}`
    : null
  const sub = cell.occupancy > 0 && cell.comfort !== null
    ? `comfort ${cell.comfort.toFixed(2)}`
    : cell.occupancy > 0 && cell.temperatureC !== null
      ? `${cell.temperatureC.toFixed(0)}°C`
      : null
  const texture = useMemo(
    () => (label
      ? labelTexture(sub ? [label, sub] : [label], biomeColor(cell.biome))
      : null),
    [label, sub, cell.biome])
  useEffect(() => () => { texture?.dispose() }, [texture])

  const baseOpacity = cell.occupancy > 0 ? 0.30 : 0.13

  useFrame(() => {
    const flash = flashState.current.flashes.get(cell.id)
    let boost = 0
    let pulse = 1
    if (flash) {
      const t = (Date.now() - flash.at) / FLASH_MS
      if (t >= 1) {
        flashState.current.flashes.delete(cell.id)
      } else {
        // Two soft pulses over the flash window.
        const wave = Math.sin(t * Math.PI * 2) * (1 - t)
        boost = Math.max(0, wave) * 0.45
        pulse = 1 + Math.max(0, wave) * 0.18
      }
    }
    if (fill.current) fill.current.opacity = baseOpacity + boost
    if (border.current) {
      border.current.opacity = (cell.occupancy > 0 ? 0.85 : 0.4) + boost
    }
    if (sprite.current) {
      const s = geom.w * 0.72 * pulse
      sprite.current.scale.set(s, s * (sub ? 0.44 : 0.28), 1)
    }
  })

  return (
    <group position={[geom.cx, geom.y, geom.cz]}>
      <mesh rotation={[-Math.PI / 2, 0, 0]} renderOrder={3}>
        <planeGeometry args={[geom.w * 0.985, geom.d * 0.985]} />
        <meshBasicMaterial
          ref={fill}
          color={baseColor}
          transparent
          opacity={baseOpacity}
          depthWrite={false}
          side={THREE.DoubleSide}
        />
      </mesh>
      <lineSegments renderOrder={4}>
        <bufferGeometry>
          <bufferAttribute
            attach="attributes-position"
            args={[geom.borderPts, 3]}
          />
        </bufferGeometry>
        <lineBasicMaterial
          ref={border}
          color={cell.comfort !== null
            ? comfortColor(cell.comfort)
            : biomeColor(cell.biome)}
          transparent
          opacity={cell.occupancy > 0 ? 0.85 : 0.4}
          depthWrite={false}
        />
      </lineSegments>
      {texture && (
        <sprite ref={sprite} position={[0, 3.2, 0]} renderOrder={5}>
          <spriteMaterial
            map={texture}
            transparent
            depthWrite={false}
            depthTest={false}
          />
        </sprite>
      )}
    </group>
  )
}

export function CompartmentOverlay({ cells, terrainSizeM, groundAt, flashState }: {
  cells: CompartmentCell[]
  terrainSizeM: number
  groundAt: (x: number, z: number) => number
  flashState: React.MutableRefObject<FlashState>
}) {
  return (
    <group>
      {cells.map((cell) => (
        <CellQuad
          key={cell.id}
          cell={cell}
          terrainSizeM={terrainSizeM}
          groundAt={groundAt}
          flashState={flashState}
        />
      ))}
    </group>
  )
}
