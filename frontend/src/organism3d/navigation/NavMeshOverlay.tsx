// NavMeshOverlay — debug/info layer for the meshed habitat:
// walkable (green) / water (blue) / obstacle (red) translucent grid
// draped on the mesh heights, interaction-point markers, and the
// selected organism's live path. Default off (parent toggle);
// geometry is merged into one draw call and rebuilt only when the
// mesh changes. Grid is stride-downsampled past 128 cells/axis so
// phone GPUs stay comfortable.
import { useMemo, useRef } from 'react'
import { useFrame } from '@react-three/fiber'
import * as THREE from 'three'
import type { Vec3 } from '../bridge/contracts'
import { sampleHeight, type NavMeshData } from './navMesh'

const COLORS = {
  walkable: new THREE.Color('#2ecc71'),
  water: new THREE.Color('#2196f3'),
  obstacle: new THREE.Color('#e53935'),
}

const POINT_COLORS: Record<string, string> = {
  forage: '#8bc34a', food: '#8bc34a', water: '#42a5f5',
  shelter: '#bcaaa4', rest: '#bcaaa4', gathering: '#ffd54f',
  social: '#ffd54f', perch: '#ba68c8',
}

function buildGridGeometry(mesh: NavMeshData): THREE.BufferGeometry {
  const stride = Math.max(
    1, Math.ceil(Math.max(mesh.cols, mesh.rows) / 128))
  const positions: number[] = []
  const colors: number[] = []
  const half = (mesh.cellSize * stride) / 2
  for (let cz = 0; cz < mesh.rows; cz += stride) {
    for (let cx = 0; cx < mesh.cols; cx += stride) {
      const i = cz * mesh.cols + cx
      const color = mesh.water[i] ? COLORS.water
        : mesh.obstacle[i] ? COLORS.obstacle
          : mesh.walkable[i] ? COLORS.walkable : null
      if (!color) continue
      const x = mesh.originX + cx * mesh.cellSize
      const z = mesh.originZ + cz * mesh.cellSize
      // Quad corners draped on the bilinear surface (+offset so it
      // never z-fights the GLB).
      const corners: [number, number][] = [
        [x - half, z - half], [x + half, z - half],
        [x + half, z + half], [x - half, z + half],
      ]
      const ys = corners.map(([px, pz]) => sampleHeight(mesh, px, pz) + 0.18)
      const idx = [0, 1, 2, 0, 2, 3]
      for (const k of idx) {
        positions.push(corners[k][0], ys[k], corners[k][1])
        colors.push(color.r, color.g, color.b)
      }
    }
  }
  const geo = new THREE.BufferGeometry()
  geo.setAttribute('position',
    new THREE.Float32BufferAttribute(positions, 3))
  geo.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3))
  return geo
}

const MAX_PATH_POINTS = 256

export function NavMeshOverlay({ mesh, selectedPathRef }: {
  mesh: NavMeshData
  /** Live selected-organism path, written per frame by the
   *  autonomous layer (world coords, mesh heights applied). */
  selectedPathRef?: React.MutableRefObject<Vec3[]>
}) {
  const geometry = useMemo(() => buildGridGeometry(mesh), [mesh])
  const lineRef = useRef<THREE.Line>(null)
  const lineGeometry = useMemo(() => {
    const geo = new THREE.BufferGeometry()
    geo.setAttribute('position', new THREE.BufferAttribute(
      new Float32Array(MAX_PATH_POINTS * 3), 3))
    geo.setDrawRange(0, 0)
    return geo
  }, [])
  const lineObject = useMemo(() => {
    const line = new THREE.Line(
      lineGeometry,
      new THREE.LineBasicMaterial({ color: '#ffffff', transparent: true, opacity: 0.9 }))
    line.frustumCulled = false
    return line
  }, [lineGeometry])

  useFrame(() => {
    const pts = selectedPathRef?.current ?? []
    const attr = lineGeometry.attributes.position as THREE.BufferAttribute
    const n = Math.min(pts.length, MAX_PATH_POINTS)
    for (let i = 0; i < n; i++) {
      attr.setXYZ(i, pts[i][0], pts[i][1] + 0.35, pts[i][2])
    }
    lineGeometry.setDrawRange(0, n)
    attr.needsUpdate = true
    if (lineRef.current) lineRef.current.visible = n > 1
  })

  return (
    <group>
      <mesh geometry={geometry}>
        <meshBasicMaterial
          vertexColors transparent opacity={0.32}
          depthWrite={false} side={THREE.DoubleSide}
        />
      </mesh>
      {mesh.interactionPoints.slice(0, 96).map((p) => (
        <group key={p.id} position={[p.position[0], p.position[1] + 0.4, p.position[2]]}>
          <mesh>
            <sphereGeometry args={[0.7, 12, 12]} />
            <meshBasicMaterial
              color={POINT_COLORS[p.type.toLowerCase()] ?? '#ffffff'}
              transparent opacity={0.85}
            />
          </mesh>
          <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.25, 0]}>
            <ringGeometry args={[1.4, 1.8, 24]} />
            <meshBasicMaterial
              color={POINT_COLORS[p.type.toLowerCase()] ?? '#ffffff'}
              transparent opacity={0.6} side={THREE.DoubleSide} depthWrite={false}
            />
          </mesh>
        </group>
      ))}
      <primitive object={lineObject} ref={lineRef} />
    </group>
  )
}
