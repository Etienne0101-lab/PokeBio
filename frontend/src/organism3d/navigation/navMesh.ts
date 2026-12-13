// navMesh — meshed-terrain navigation for the 3D habitat.
//
// One grid representation regardless of source, so organisms
// navigate/traverse/interact on the actual 3D environment mesh:
//   backend   GET /api/v1/navigation/mesh (concurrent navmesh agent)
//   client-glb derived once from the loaded GLB geometry
//              (generatedWorld.sampleNavMesh: vertex-height
//              percentiles + spread/slope obstacle mask)
//   client-heightfield derived from the world heightfield when no
//              GLB/backend mesh exists (procedural placeholder)
// The source is always labelled in the UI; organisms mesh-follow
// either way. Per-frame work is O(1) bilinear height/normal sampling
// — never raycasts against the multi-million-triangle scene. A*
// runs on goal assignment only, with a bounded path cache.
import type { LocomotionFamily, Vec3 } from '../bridge/contracts'

export type NavMeshSource = 'backend' | 'client-glb' | 'client-heightfield'

export interface InteractionPoint {
  id: string
  /** forage|food|water|shelter|rest|gathering|social|perch|… (raw) */
  type: string
  position: Vec3
  compartment?: string | null
}

export interface NavMeshData {
  source: NavMeshSource
  cols: number
  rows: number
  cellSize: number
  /** World x/z of cell (0,0)'s minimum corner, simulation metres. */
  originX: number
  originZ: number
  heights: Float32Array
  walkable: Uint8Array
  water: Uint8Array
  obstacle: Uint8Array
  /** Gradient magnitude |∇h| per cell (rise/run). */
  slope: Float32Array
  waterLevel: number
  interactionPoints: InteractionPoint[]
  components?: number | null
}

export const NAV_SOURCE_LABEL: Record<NavMeshSource, string> = {
  backend: 'backend navmesh',
  'client-glb': 'client-derived from GLB geometry',
  'client-heightfield': 'client-derived from heightfield',
}

/** Traversal profile per locomotion family. */
export interface TraversalProfile {
  mode: 'walk' | 'climb' | 'swim' | 'fly'
  /** Max gradient magnitude the family will traverse. */
  maxSlope: number
  /** May enter obstacle-mask cells (climbers). */
  throughObstacles: boolean
  /** May enter water cells. */
  throughWater: boolean
  /** May enter dry walkable cells (amphibious swimmers). */
  throughLand: boolean
}

export function traversalProfile(family: LocomotionFamily): TraversalProfile {
  switch (family) {
    case 'avian':
    case 'floating':
      return { mode: 'fly', maxSlope: Infinity, throughObstacles: true, throughWater: true, throughLand: true }
    case 'aquatic':
      return { mode: 'swim', maxSlope: 1.2, throughObstacles: false, throughWater: true, throughLand: true }
    case 'insectoid':
    case 'multi_limb':
      return { mode: 'climb', maxSlope: 2.2, throughObstacles: true, throughWater: false, throughLand: true }
    case 'serpentine':
      return { mode: 'climb', maxSlope: 1.4, throughObstacles: true, throughWater: true, throughLand: true }
    case 'quadrupedal':
      return { mode: 'walk', maxSlope: 1.1, throughObstacles: false, throughWater: false, throughLand: true }
    case 'plant':
      return { mode: 'walk', maxSlope: 0.65, throughObstacles: false, throughWater: false, throughLand: true }
    case 'amorphous':
      return { mode: 'walk', maxSlope: 0.8, throughObstacles: false, throughWater: true, throughLand: true }
    default: // bipedal
      return { mode: 'walk', maxSlope: 0.95, throughObstacles: false, throughWater: false, throughLand: true }
  }
}

function computeSlope(
  heights: Float32Array, cols: number, rows: number, cellSize: number,
): Float32Array {
  const slope = new Float32Array(cols * rows)
  for (let iz = 0; iz < rows; iz++) {
    for (let ix = 0; ix < cols; ix++) {
      const xm = heights[iz * cols + Math.max(0, ix - 1)]
      const xp = heights[iz * cols + Math.min(cols - 1, ix + 1)]
      const zm = heights[Math.max(0, iz - 1) * cols + ix]
      const zp = heights[Math.min(rows - 1, iz + 1) * cols + ix]
      const gx = (xp - xm) / (2 * cellSize)
      const gz = (zp - zm) / (2 * cellSize)
      slope[iz * cols + ix] = Math.hypot(gx, gz)
    }
  }
  return slope
}

/**
 * Derive a navmesh from a heightfield (hf[iz][ix] over a square of
 * `sizeM` centred on the origin). Water = below water level;
 * obstacle = gradient too steep for any walker (climbers may still
 * enter); walkable = the rest. Circle obstacles (props) stamp in.
 */
export function navMeshFromHeightfield(
  hf: number[][], sizeM: number, waterLevel: number,
  obstacles: { x: number; z: number; radius: number }[] = [],
  source: NavMeshSource = 'client-heightfield',
  obstacleMask?: Uint8Array,
  interactionPoints: InteractionPoint[] = [],
): NavMeshData {
  const rows = Math.max(2, hf.length)
  const cols = Math.max(2, hf[0]?.length ?? rows)
  const cellSize = sizeM / (cols - 1)
  const heights = new Float32Array(cols * rows)
  for (let iz = 0; iz < rows; iz++) {
    for (let ix = 0; ix < cols; ix++) {
      heights[iz * cols + ix] = hf[iz]?.[ix] ?? 0
    }
  }
  const slope = computeSlope(heights, cols, rows, cellSize)
  const walkable = new Uint8Array(cols * rows)
  const water = new Uint8Array(cols * rows)
  const obstacle = new Uint8Array(cols * rows)
  for (let i = 0; i < cols * rows; i++) {
    if (Number.isFinite(waterLevel) && heights[i] < waterLevel) water[i] = 1
    if (slope[i] > 1.4 || obstacleMask?.[i]) obstacle[i] = 1
    walkable[i] = !water[i] && !obstacle[i] ? 1 : 0
  }
  const originX = -sizeM / 2
  const originZ = -sizeM / 2
  for (const o of obstacles) {
    const r = o.radius + 0.6
    const minCx = Math.max(0, Math.floor((o.x - r - originX) / cellSize))
    const maxCx = Math.min(cols - 1, Math.floor((o.x + r - originX) / cellSize))
    const minCz = Math.max(0, Math.floor((o.z - r - originZ) / cellSize))
    const maxCz = Math.min(rows - 1, Math.floor((o.z + r - originZ) / cellSize))
    for (let cz = minCz; cz <= maxCz; cz++) {
      for (let cx = minCx; cx <= maxCx; cx++) {
        const wx = originX + cx * cellSize
        const wz = originZ + cz * cellSize
        if ((wx - o.x) ** 2 + (wz - o.z) ** 2 < r * r) {
          const i = cz * cols + cx
          obstacle[i] = 1
          walkable[i] = 0
        }
      }
    }
  }
  return {
    source, cols, rows, cellSize, originX, originZ, heights,
    walkable, water, obstacle, slope,
    waterLevel: Number.isFinite(waterLevel) ? waterLevel : -Infinity,
    interactionPoints,
  }
}

function flattenNumbers(v: unknown): number[] {
  if (!Array.isArray(v)) return []
  const out: number[] = []
  for (const item of v) {
    if (Array.isArray(item)) out.push(...flattenNumbers(item))
    else if (typeof item === 'boolean') out.push(item ? 1 : 0)
    else {
      const n = Number(item)
      out.push(Number.isFinite(n) ? n : 0)
    }
  }
  return out
}

function num(v: unknown, fallback: number): number {
  const n = typeof v === 'number' ? v : Number(v)
  return Number.isFinite(n) ? n : fallback
}

/** Decode a base64 little-endian Float32 array (backend heights). */
function decodeF32B64(v: unknown, count: number): Float32Array | null {
  if (typeof v !== 'string' || !v) return null
  try {
    const bin = atob(v)
    if (bin.length < count * 4) return null
    const bytes = new Uint8Array(count * 4)
    for (let i = 0; i < bytes.length; i++) bytes[i] = bin.charCodeAt(i)
    return new Float32Array(bytes.buffer)
  } catch {
    return null
  }
}

/** Decode a base64 Uint8 array (backend bitmask). */
function decodeU8B64(v: unknown, count: number): Uint8Array | null {
  if (typeof v !== 'string' || !v) return null
  try {
    const bin = atob(v)
    if (bin.length < count) return null
    const out = new Uint8Array(count)
    for (let i = 0; i < count; i++) out[i] = bin.charCodeAt(i)
    return out
  } catch {
    return null
  }
}

/**
 * Defensive normalization of GET /api/v1/navigation/mesh. Live
 * backend shape: {grid{nx,nz,cell_m,origin_x,origin_z}, bounds,
 * arrays{heights_f32_b64, mask_u8_b64 (bits walkable1 water2
 * obstacle4 steep8 vegetation16 has_ground32), slope_u8_b64},
 * stats{components,...}, interaction_points[{kind,x,y,z}]}.
 * Also accepts the earlier plain-array shape {grid{cols,rows,
 * cell_size,origin}, heights[], masks{walkable,water,obstacle}}.
 * Mesh is assumed already in simulation metres (transform is
 * informational); returns null on any shape mismatch so the caller
 * falls back to the client-derived mesh, labelled.
 */
export function normalizeBackendNavMesh(raw: unknown): NavMeshData | null {
  if (!raw || typeof raw !== 'object') return null
  const o = raw as Record<string, any>
  const grid = (o.grid && typeof o.grid === 'object' ? o.grid : {}) as Record<string, any>
  const cols = Math.floor(num(grid.cols ?? grid.nx ?? o.cols, 0))
  const rows = Math.floor(num(grid.rows ?? grid.nz ?? o.rows, 0))
  const cellSize = num(
    grid.cell_size ?? grid.cellSize ?? grid.cell_m ?? o.cell_size, 0)
  if (cols < 2 || rows < 2 || cols > 1024 || rows > 1024 || cellSize <= 0) return null
  const arrays = (o.arrays && typeof o.arrays === 'object'
    ? o.arrays : {}) as Record<string, any>
  let heights = decodeF32B64(arrays.heights_f32_b64, cols * rows)
  if (!heights) {
    const heightsRaw = flattenNumbers(o.heights)
    if (heightsRaw.length < cols * rows) return null
    heights = Float32Array.from(heightsRaw.slice(0, cols * rows))
  }
  const bitmask = decodeU8B64(arrays.mask_u8_b64, cols * rows)

  let originX = -(cols * cellSize) / 2
  let originZ = -(rows * cellSize) / 2
  const origin = grid.origin ?? o.origin
  if (Array.isArray(origin) && origin.length >= 2) {
    originX = num(origin[0], originX)
    originZ = num(origin[origin.length >= 3 ? 2 : 1], originZ)
  } else if (origin && typeof origin === 'object') {
    originX = num(origin.x, originX)
    originZ = num(origin.z, originZ)
  } else if (grid.origin_x != null || grid.origin_z != null) {
    // Backend origin is the centre of cell (0,0) in sim metres.
    originX = num(grid.origin_x, originX)
    originZ = num(grid.origin_z, originZ)
  } else if (o.bounds && typeof o.bounds === 'object') {
    originX = num(o.bounds.min_x ?? o.bounds.minX, originX)
    originZ = num(o.bounds.min_z ?? o.bounds.minZ, originZ)
  }

  const masks = (o.masks && typeof o.masks === 'object' ? o.masks : {}) as Record<string, any>
  const mask = (v: unknown): Uint8Array | null => {
    const flat = flattenNumbers(v)
    if (flat.length < cols * rows) return null
    const out = new Uint8Array(cols * rows)
    for (let i = 0; i < cols * rows; i++) out[i] = flat[i] ? 1 : 0
    return out
  }
  const waterLevel = num(o.water_level ?? o.water_level_m, -Infinity)
  const slope = computeSlope(heights, cols, rows, cellSize)
  const bitLayer = (bit: number): Uint8Array | null => {
    if (!bitmask) return null
    const out = new Uint8Array(cols * rows)
    for (let i = 0; i < cols * rows; i++) out[i] = bitmask[i] & bit ? 1 : 0
    return out
  }
  // Backend mask bits: walkable 1, water 2, obstacle 4, steep 8.
  // Steep cells count as obstacles for walkers (climbers may enter).
  const water = mask(masks.water) ?? bitLayer(2) ?? new Uint8Array(cols * rows)
  let obstacle = mask(masks.obstacle) ?? bitLayer(4)
  if (obstacle && bitmask) {
    const steep = bitLayer(8)!
    for (let i = 0; i < cols * rows; i++) if (steep[i]) obstacle[i] = 1
  }
  obstacle = obstacle ?? new Uint8Array(cols * rows)
  let walkable = mask(masks.walkable) ?? bitLayer(1)
  if (!walkable) {
    walkable = new Uint8Array(cols * rows)
    for (let i = 0; i < cols * rows; i++) {
      if (!water[i] && !obstacle[i] && slope[i] <= 1.4) walkable[i] = 1
    }
  }
  if (!masks.water && Number.isFinite(waterLevel)) {
    for (let i = 0; i < cols * rows; i++) {
      if (heights[i] < waterLevel) { water[i] = 1; walkable[i] = 0 }
    }
  }

  const points: InteractionPoint[] = []
  const rawPoints = o.interaction_points ?? o.interactionPoints
  if (Array.isArray(rawPoints)) {
    rawPoints.forEach((p: any, idx: number) => {
      if (!p || typeof p !== 'object') return
      const pos = p.position
      let position: Vec3 | null = null
      if (Array.isArray(pos) && pos.length >= 2) {
        position = pos.length >= 3
          ? [num(pos[0], 0), num(pos[1], 0), num(pos[2], 0)]
          : [num(pos[0], 0), 0, num(pos[1], 0)]
      } else if (pos && typeof pos === 'object') {
        position = [num(pos.x, 0), num(pos.y, 0), num(pos.z, 0)]
      } else if (p.x != null && p.z != null) {
        position = [num(p.x, 0), num(p.y, 0), num(p.z, 0)]
      }
      if (!position) return
      points.push({
        id: String(p.id ?? `nav-point-${idx}`),
        type: String(p.type ?? p.kind ?? 'gathering'),
        position,
        compartment: p.compartment != null ? String(p.compartment) : null,
      })
    })
  }
  // Points without a real height sit on the mesh surface.
  const mesh: NavMeshData = {
    source: 'backend', cols, rows, cellSize, originX, originZ,
    heights, walkable, water, obstacle, slope,
    waterLevel, interactionPoints: points,
    components: o.components != null
      ? num(o.components, 0)
      : o.stats?.components != null ? num(o.stats.components, 0) : null,
  }
  for (const p of points) {
    if (!p.position[1]) p.position[1] = sampleHeight(mesh, p.position[0], p.position[2])
  }
  return mesh
}

const API_BASE = import.meta.env.VITE_API_BASE || '/api/v1'

/** Fetch the backend navmesh; null when absent/mismatched (caller
 *  falls back to client derivation, labelled). Never throws. */
export async function fetchBackendNavMesh(): Promise<NavMeshData | null> {
  try {
    const r = await fetch(`${API_BASE}/navigation/mesh`)
    if (!r.ok) return null
    return normalizeBackendNavMesh(await r.json())
  } catch {
    return null
  }
}

/** Grid coordinates (fractional) for a world position. */
export function gridCoords(mesh: NavMeshData, x: number, z: number): [number, number] {
  return [(x - mesh.originX) / mesh.cellSize, (z - mesh.originZ) / mesh.cellSize]
}

export function cellIndex(mesh: NavMeshData, x: number, z: number): number {
  const [fx, fz] = gridCoords(mesh, x, z)
  const cx = Math.max(0, Math.min(mesh.cols - 1, Math.round(fx)))
  const cz = Math.max(0, Math.min(mesh.rows - 1, Math.round(fz)))
  return cz * mesh.cols + cx
}

export function cellCenter(mesh: NavMeshData, cx: number, cz: number): Vec3 {
  const x = mesh.originX + cx * mesh.cellSize
  const z = mesh.originZ + cz * mesh.cellSize
  return [x, mesh.heights[cz * mesh.cols + cx], z]
}

/** Bilinear terrain height — O(1), the per-frame mesh-follow sample. */
export function sampleHeight(mesh: NavMeshData, x: number, z: number): number {
  const [fx, fz] = gridCoords(mesh, x, z)
  const cx = Math.max(0, Math.min(mesh.cols - 1, fx))
  const cz = Math.max(0, Math.min(mesh.rows - 1, fz))
  const ix = Math.floor(cx)
  const iz = Math.floor(cz)
  const jx = Math.min(mesh.cols - 1, ix + 1)
  const jz = Math.min(mesh.rows - 1, iz + 1)
  const tx = cx - ix
  const tz = cz - iz
  const top = mesh.heights[iz * mesh.cols + ix] * (1 - tx)
    + mesh.heights[iz * mesh.cols + jx] * tx
  const bottom = mesh.heights[jz * mesh.cols + ix] * (1 - tx)
    + mesh.heights[jz * mesh.cols + jx] * tx
  return top * (1 - tz) + bottom * tz
}

/** Surface normal from the height gradient (central differences of
 *  the bilinear sample). Tilt is clamped by the renderer. */
export function sampleNormal(
  mesh: NavMeshData, x: number, z: number,
): [number, number, number] {
  const e = mesh.cellSize * 0.5
  const gx = (sampleHeight(mesh, x + e, z) - sampleHeight(mesh, x - e, z)) / (2 * e)
  const gz = (sampleHeight(mesh, x, z + e) - sampleHeight(mesh, x, z - e)) / (2 * e)
  const inv = 1 / Math.hypot(gx, 1, gz)
  return [-gx * inv, inv, -gz * inv]
}

export function isTraversable(
  mesh: NavMeshData, x: number, z: number, profile: TraversalProfile,
): boolean {
  if (profile.mode === 'fly') return true
  const i = cellIndex(mesh, x, z)
  if (mesh.slope[i] > profile.maxSlope) return false
  if (mesh.water[i]) return profile.throughWater
  if (mesh.obstacle[i]) return profile.throughObstacles
  if (mesh.walkable[i]) return profile.throughLand
  // Unmasked cell (backend masks may be sparse): slope already gated.
  return profile.throughLand
}

/** Speed multiplier from slope along heading: uphill slower,
 *  downhill marginally faster, steep ground slower overall. */
export function slopeSpeedFactor(
  mesh: NavMeshData, x: number, z: number, dirX: number, dirZ: number,
): number {
  const e = mesh.cellSize
  const ahead = sampleHeight(mesh, x + dirX * e, z + dirZ * e)
  const here = sampleHeight(mesh, x, z)
  const grade = (ahead - here) / e // rise/run along heading
  const uphill = Math.max(0, grade)
  const downhill = Math.max(0, -grade)
  const factor = 1 / (1 + uphill * 1.6) + Math.min(0.15, downhill * 0.2)
  return Math.max(0.25, Math.min(1.15, factor))
}

/** Straight-line traversability (sampled every half cell). */
export function lineTraversable(
  mesh: NavMeshData, from: Vec3, to: Vec3, profile: TraversalProfile,
): boolean {
  if (profile.mode === 'fly') return true
  const dist = Math.hypot(to[0] - from[0], to[2] - from[2])
  const steps = Math.max(1, Math.ceil(dist / (mesh.cellSize * 0.5)))
  for (let s = 1; s < steps; s++) {
    const t = s / steps
    if (!isTraversable(
      mesh, from[0] + (to[0] - from[0]) * t,
      from[2] + (to[2] - from[2]) * t, profile)) return false
  }
  return true
}

function cellTraversable(
  mesh: NavMeshData, cx: number, cz: number, profile: TraversalProfile,
): boolean {
  const i = cz * mesh.cols + cx
  if (mesh.slope[i] > profile.maxSlope) return false
  if (mesh.water[i]) return profile.throughWater
  if (mesh.obstacle[i]) return profile.throughObstacles
  if (mesh.walkable[i]) return profile.throughLand
  return profile.throughLand
}

function cellCost(
  mesh: NavMeshData, cx: number, cz: number, profile: TraversalProfile,
): number {
  const i = cz * mesh.cols + cx
  let cost = 1 + mesh.slope[i] * 1.8
  if (profile.mode === 'swim') cost *= mesh.water[i] ? 0.7 : 3.2
  if (mesh.obstacle[i]) cost *= 1.6 // climbers prefer open ground
  return cost
}

function nearestTraversable(
  mesh: NavMeshData, cx: number, cz: number, profile: TraversalProfile,
): [number, number] | null {
  if (cellTraversable(mesh, cx, cz, profile)) return [cx, cz]
  for (let ring = 1; ring <= 6; ring++) {
    let best: [number, number] | null = null
    let bestD = Infinity
    for (let dz = -ring; dz <= ring; dz++) {
      for (let dx = -ring; dx <= ring; dx++) {
        if (Math.max(Math.abs(dx), Math.abs(dz)) !== ring) continue
        const x = cx + dx
        const z = cz + dz
        if (x < 0 || z < 0 || x >= mesh.cols || z >= mesh.rows) continue
        if (!cellTraversable(mesh, x, z, profile)) continue
        const d = dx * dx + dz * dz
        if (d < bestD) { bestD = d; best = [x, z] }
      }
    }
    if (best) return best
  }
  return null
}

/**
 * A* over the navmesh masks for one locomotion profile, with slope
 * costs and line-of-sight shortcut smoothing. Waypoints carry mesh
 * heights. Returns [goal] when adjacent, null when unreachable
 * (caller keeps steering/wander — never teleports).
 */
export function findNavPath(
  mesh: NavMeshData, from: Vec3, to: Vec3, profile: TraversalProfile,
): Vec3[] | null {
  if (profile.mode === 'fly') return [to]
  const [sfx, sfz] = gridCoords(mesh, from[0], from[2])
  const [gfx, gfz] = gridCoords(mesh, to[0], to[2])
  const start = nearestTraversable(
    mesh,
    Math.max(0, Math.min(mesh.cols - 1, Math.round(sfx))),
    Math.max(0, Math.min(mesh.rows - 1, Math.round(sfz))), profile)
  const goal = nearestTraversable(
    mesh,
    Math.max(0, Math.min(mesh.cols - 1, Math.round(gfx))),
    Math.max(0, Math.min(mesh.rows - 1, Math.round(gfz))), profile)
  if (!start || !goal) return null
  const [sx, sz] = start
  const [gx, gz] = goal
  if (sx === gx && sz === gz) return [to]
  const W = mesh.cols
  const N = W * mesh.rows
  const gScore = new Float32Array(N).fill(Infinity)
  const fScore = new Float32Array(N).fill(Infinity)
  const came = new Int32Array(N).fill(-1)
  const closed = new Uint8Array(N)
  // Binary heap keyed by fScore (grid can be 128×128+ from backend).
  const heap: number[] = []
  const push = (i: number) => {
    heap.push(i)
    let c = heap.length - 1
    while (c > 0) {
      const p = (c - 1) >> 1
      if (fScore[heap[p]] <= fScore[heap[c]]) break
      ;[heap[p], heap[c]] = [heap[c], heap[p]]
      c = p
    }
  }
  const pop = (): number => {
    const top = heap[0]
    const last = heap.pop() as number
    if (heap.length) {
      heap[0] = last
      let c = 0
      for (;;) {
        const l = c * 2 + 1
        const r = l + 1
        let m = c
        if (l < heap.length && fScore[heap[l]] < fScore[heap[m]]) m = l
        if (r < heap.length && fScore[heap[r]] < fScore[heap[m]]) m = r
        if (m === c) break
        ;[heap[m], heap[c]] = [heap[c], heap[m]]
        c = m
      }
    }
    return top
  }
  const h = (x: number, z: number) => Math.hypot(x - gx, z - gz)
  const startI = sz * W + sx
  gScore[startI] = 0
  fScore[startI] = h(sx, sz)
  push(startI)
  const DIRS = [[1, 0, 1], [-1, 0, 1], [0, 1, 1], [0, -1, 1],
    [1, 1, Math.SQRT2], [1, -1, Math.SQRT2],
    [-1, 1, Math.SQRT2], [-1, -1, Math.SQRT2]] as const
  let found = -1
  while (heap.length) {
    const cur = pop()
    if (closed[cur]) continue
    closed[cur] = 1
    const cx = cur % W
    const cz = (cur / W) | 0
    if (cx === gx && cz === gz) { found = cur; break }
    for (const [dx, dz, step] of DIRS) {
      const nx = cx + dx
      const nz = cz + dz
      if (nx < 0 || nz < 0 || nx >= W || nz >= mesh.rows) continue
      if (!cellTraversable(mesh, nx, nz, profile)) continue
      // No corner-cutting through blocked diagonals.
      if (dx !== 0 && dz !== 0
        && (!cellTraversable(mesh, cx + dx, cz, profile)
          || !cellTraversable(mesh, cx, cz + dz, profile))) continue
      const ni = nz * W + nx
      if (closed[ni]) continue
      const g = gScore[cur] + step * cellCost(mesh, nx, nz, profile)
      if (g < gScore[ni]) {
        gScore[ni] = g
        fScore[ni] = g + h(nx, nz)
        came[ni] = cur
        push(ni)
      }
    }
  }
  if (found < 0) return null
  const cells: number[] = []
  for (let c = found; c !== -1; c = came[c]) cells.push(c)
  cells.reverse()
  let points = cells.slice(1).map((c) => cellCenter(mesh, c % W, (c / W) | 0))
  points.push([to[0], sampleHeight(mesh, to[0], to[2]), to[2]])
  // Line-of-sight shortcut smoothing (keeps paths off the grid look).
  const smoothed: Vec3[] = []
  let anchor: Vec3 = from
  let i = 0
  while (i < points.length) {
    let furthest = i
    for (let j = points.length - 1; j > i; j--) {
      if (lineTraversable(mesh, anchor, points[j], profile)) {
        furthest = j
        break
      }
    }
    smoothed.push(points[furthest])
    anchor = points[furthest]
    i = furthest + 1
  }
  points = smoothed
  return points
}

/** Bounded path cache: quantized endpoints + profile mode. */
export class NavPathCache {
  private cache = new Map<string, Vec3[] | null>()
  constructor(private mesh: NavMeshData, private cap = 256) {}

  find(from: Vec3, to: Vec3, profile: TraversalProfile): Vec3[] | null {
    const q = (v: number) => Math.round(v / (this.mesh.cellSize * 2))
    const key = `${profile.mode}:${profile.maxSlope}:`
      + `${q(from[0])},${q(from[2])}->${q(to[0])},${q(to[2])}`
    const hit = this.cache.get(key)
    if (hit !== undefined) {
      // Refresh LRU order; copy so waypoint consumption is per-agent.
      this.cache.delete(key)
      this.cache.set(key, hit)
      return hit ? hit.map((p) => [...p] as Vec3) : null
    }
    const path = findNavPath(this.mesh, from, to, profile)
    this.cache.set(key, path)
    if (this.cache.size > this.cap) {
      const oldest = this.cache.keys().next().value
      if (oldest !== undefined) this.cache.delete(oldest)
    }
    return path ? path.map((p) => [...p] as Vec3) : null
  }
}
