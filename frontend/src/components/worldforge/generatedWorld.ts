// Generated-world tandem helpers: map a HunyuanWorld GLB scene into
// simulation coordinates and derive a ground heightfield from its
// geometry, so autonomous UORIE organisms can live inside it.
//
// Coordinate contract: the generated mesh is environment only. It is
// scaled so its larger horizontal extent equals the simulation
// terrain size (metres), centred on the origin in XZ, with its
// lowest point at y=0. Simulation organism positions (metres,
// centred origin) therefore map 1:1 into the scene. The simulation
// remains authoritative; nothing is written back from the viewer.
import * as THREE from 'three'
import type { WorldData } from '../../visualization/worldTypes'
import {
  navMeshFromHeightfield, type InteractionPoint, type NavMeshData,
} from '../../organism3d/navigation/navMesh'

export interface NormalizedScene {
  /** Horizontal extent after scaling (= simulation terrain size). */
  sizeM: number
  /** Vertical extent after scaling. */
  heightM: number
  scale: number
}

/** Centre XZ on origin, ground at y=0, scale to terrain size. */
export function normalizeScene(
  scene: THREE.Object3D, targetSizeM: number,
): NormalizedScene {
  const box = new THREE.Box3().setFromObject(scene)
  const size = box.getSize(new THREE.Vector3())
  const center = box.getCenter(new THREE.Vector3())
  const extent = Math.max(size.x, size.z, 1e-6)
  const scale = targetSizeM / extent
  scene.scale.setScalar(scale)
  scene.position.set(-center.x * scale, -box.min.y * scale, -center.z * scale)
  scene.updateMatrixWorld(true)
  return { sizeM: targetSizeM, heightM: size.y * scale, scale }
}

const MAX_SAMPLES = 400_000

/**
 * Sample a ground heightfield (gridN x gridN, hf[iz][ix], matching
 * WorldData.sim_geometry.heightfield) from scene geometry.
 *
 * Per cell we keep a low percentile of vertex heights: the generated
 * mesh is one surface including trees/props, so the max would put
 * organisms on treetops and the min falls into pits; ~20th percentile
 * approximates walkable ground. Vertex sampling is stride-capped so
 * a multi-million-vertex scene stays a one-off ~sub-second CPU cost.
 * Empty cells are diffusion-filled, then the grid is 3x3 smoothed.
 * This is an approximation — overhangs, bridges and interiors are
 * not represented.
 */
export function sampleHeightfield(
  scene: THREE.Object3D, sizeM: number, gridN = 65,
): number[][] {
  return sampleNavMesh(scene, sizeM, gridN).heightfield
}

export interface SampledNavMesh {
  heightfield: number[][]
  navMesh: NavMeshData
}

/**
 * One vertex pass over the GLB → heightfield + full navmesh.
 * Per cell: ground height = ~20th percentile of vertex heights;
 * obstacle mask = large vertical spread (p90−p20: trees, rocks,
 * structures rising from the ground) or steep gradient. Derived
 * interaction points are heuristics over the same grid, labelled
 * client-derived: perch on high obstacle cells, shelter beside
 * obstacles, forage on gentle vegetated ground, gathering on flat
 * open ground. Water is not segmented from the mesh (no water
 * level known client-side) — backend navmesh supplies it.
 */
export function sampleNavMesh(
  scene: THREE.Object3D, sizeM: number, gridN = 65,
): SampledNavMesh {
  const cells: number[][] = Array.from(
    { length: gridN * gridN }, () => [])
  const v = new THREE.Vector3()
  let totalVerts = 0
  scene.traverse((obj) => {
    const mesh = obj as THREE.Mesh
    const pos = mesh.geometry?.attributes?.position as
      THREE.BufferAttribute | undefined
    if (pos) totalVerts += pos.count
  })
  const stride = Math.max(1, Math.floor(totalVerts / MAX_SAMPLES))
  scene.traverse((obj) => {
    const mesh = obj as THREE.Mesh
    const pos = mesh.geometry?.attributes?.position as
      THREE.BufferAttribute | undefined
    if (!pos) return
    for (let i = 0; i < pos.count; i += stride) {
      v.fromBufferAttribute(pos, i).applyMatrix4(mesh.matrixWorld)
      const ix = Math.round(((v.x + sizeM / 2) / sizeM) * (gridN - 1))
      const iz = Math.round(((v.z + sizeM / 2) / sizeM) * (gridN - 1))
      if (ix < 0 || iz < 0 || ix >= gridN || iz >= gridN) continue
      const cell = cells[iz * gridN + ix]
      if (cell.length < 256) cell.push(v.y)
    }
  })

  const hf: number[][] = Array.from(
    { length: gridN }, () => new Array(gridN).fill(NaN))
  // Vertical spread per cell (p90 − p20): props/trees/structures
  // rising well above the ground percentile mark obstacle cells.
  const spread = new Float32Array(gridN * gridN)
  const top = new Float32Array(gridN * gridN)
  for (let iz = 0; iz < gridN; iz++) {
    for (let ix = 0; ix < gridN; ix++) {
      const cell = cells[iz * gridN + ix]
      if (!cell.length) continue
      cell.sort((a, b) => a - b)
      const ground = cell[Math.floor(cell.length * 0.2)]
      hf[iz][ix] = ground
      top[iz * gridN + ix] = cell[Math.floor(cell.length * 0.9)]
      spread[iz * gridN + ix] = top[iz * gridN + ix] - ground
    }
  }
  // Diffusion-fill empty cells from neighbours.
  for (let pass = 0; pass < gridN; pass++) {
    let filled = true
    for (let iz = 0; iz < gridN; iz++) {
      for (let ix = 0; ix < gridN; ix++) {
        if (!Number.isNaN(hf[iz][ix])) continue
        const near = [
          hf[iz - 1]?.[ix], hf[iz + 1]?.[ix],
          hf[iz]?.[ix - 1], hf[iz]?.[ix + 1],
        ].filter((n) => n !== undefined && !Number.isNaN(n))
        if (near.length) {
          hf[iz][ix] = near.reduce((a, b) => a + b, 0) / near.length
        } else filled = false
      }
    }
    if (filled) break
  }
  for (let iz = 0; iz < gridN; iz++) {
    for (let ix = 0; ix < gridN; ix++) {
      if (Number.isNaN(hf[iz][ix])) hf[iz][ix] = 0
    }
  }
  // One 3x3 smoothing pass so organisms don't stair-step.
  const smooth = hf.map((row) => [...row])
  for (let iz = 0; iz < gridN; iz++) {
    for (let ix = 0; ix < gridN; ix++) {
      let sum = 0
      let n = 0
      for (let dz = -1; dz <= 1; dz++) {
        for (let dx = -1; dx <= 1; dx++) {
          const val = hf[iz + dz]?.[ix + dx]
          if (val !== undefined) { sum += val; n++ }
        }
      }
      smooth[iz][ix] = sum / n
    }
  }

  // Obstacle mask from vertical spread, scaled to the scene: a cell
  // whose geometry rises > ~4% of terrain size (≥3 m) above ground
  // is a prop/structure, not walkable ground.
  const obstacleMask = new Uint8Array(gridN * gridN)
  const spreadThreshold = Math.max(3, sizeM * 0.04)
  for (let i = 0; i < gridN * gridN; i++) {
    if (spread[i] > spreadThreshold) obstacleMask[i] = 1
  }
  const navMesh = navMeshFromHeightfield(
    smooth, sizeM, -Infinity, [], 'client-glb', obstacleMask)
  navMesh.interactionPoints = deriveInteractionPoints(
    navMesh, spread, top, spreadThreshold)
  return { heightfield: smooth, navMesh }
}

/** Heuristic interaction points over the derived grid (labelled
 *  client-derived): spaced, deterministic scan. */
function deriveInteractionPoints(
  mesh: NavMeshData, spread: Float32Array, top: Float32Array,
  spreadThreshold: number,
): InteractionPoint[] {
  const points: InteractionPoint[] = []
  const cell = mesh.cellSize
  const minSpacing = Math.max(18, cell * 6)
  const farEnough = (x: number, z: number, type: string) =>
    points.every((p) => p.type !== type
      || Math.hypot(p.position[0] - x, p.position[2] - z) >= minSpacing)
  const add = (type: string, cx: number, cz: number, y: number) => {
    const x = mesh.originX + cx * cell
    const z = mesh.originZ + cz * cell
    if (!farEnough(x, z, type)) return
    points.push({
      id: `glb-${type}-${points.length}`, type, position: [x, y, z],
    })
  }
  for (let cz = 2; cz < mesh.rows - 2; cz++) {
    for (let cx = 2; cx < mesh.cols - 2; cx++) {
      const i = cz * mesh.cols + cx
      const groundY = mesh.heights[i]
      if (mesh.obstacle[i] && spread[i] > spreadThreshold * 1.6) {
        add('perch', cx, cz, top[i]) // high prop/structure top
      } else if (mesh.walkable[i] && mesh.slope[i] < 0.35) {
        const nearObstacle = mesh.obstacle[i - 1] || mesh.obstacle[i + 1]
          || mesh.obstacle[i - mesh.cols] || mesh.obstacle[i + mesh.cols]
        if (nearObstacle) add('shelter', cx, cz, groundY)
        else if (spread[i] > spreadThreshold * 0.35) {
          add('forage', cx, cz, groundY) // gentle, vegetated
        } else if (mesh.slope[i] < 0.15) {
          add('gathering', cx, cz, groundY) // flat open ground
        }
      }
    }
  }
  return points.slice(0, 64)
}

/**
 * Synthetic WorldData for AutonomousOrganisms inside the generated
 * scene: ground from the sampled heightfield, resource zones carried
 * over from the simulation world (same metre coordinates), no
 * obstacle entities (generated-mesh obstacles are not segmented —
 * organisms may clip props; documented limit).
 */
export function buildTandemWorld(
  simWorld: WorldData | null, heightfield: number[][], sizeM: number,
): WorldData {
  return {
    id: 'generated-tandem',
    name: 'Generated world (tandem)',
    biome: simWorld?.biome ?? 'generated',
    size_m: sizeM,
    drought_factor: simWorld?.drought_factor ?? 0,
    weather: simWorld?.weather ?? {},
    render_geometry: { meshes: [] },
    sim_geometry: {
      terrain_resolution: heightfield.length,
      terrain_size_m: sizeM,
      heightfield,
      water_level_m: simWorld?.sim_geometry.water_level_m ?? -2,
      resource_zones: simWorld?.sim_geometry.resource_zones ?? [],
      collision_volumes: [],
      nav_surfaces: [],
    },
    entities: [],
    zones: simWorld?.zones ?? [],
  }
}
