// Nav-grid A* over habitat bounds — goal routing around obstacle
// circles when straight-line steering would get stuck (concave prop
// clusters). Grid is built once per world (cells blocked by inflated
// obstacle circles); A* runs only on goal assignment / repath, never
// per frame. This is the M3 navigation answer; Recast/Detour WASM is
// the documented upgrade path if true 3D navmeshes are needed later
// (see report: @recast-navigation/core 180 KB + @recast-navigation/wasm
// ~2.0 MB unpacked, plus navmesh generation from world geometry).
import type { Vec3 } from '../bridge/contracts'
import type { CircleObstacle } from './steering'

export class NavGrid {
  private blocked: Uint8Array
  readonly cols: number
  readonly rows: number

  constructor(
    private minX: number, private minZ: number,
    private sizeM: number, private cellM = 4,
    obstacles: CircleObstacle[] = [], agentRadius = 0.6,
  ) {
    this.cols = Math.max(2, Math.ceil(sizeM / cellM))
    this.rows = this.cols
    this.blocked = new Uint8Array(this.cols * this.rows)
    for (const o of obstacles) {
      const r = o.radius + agentRadius
      const minCx = Math.max(0, Math.floor((o.x - r - minX) / cellM))
      const maxCx = Math.min(this.cols - 1, Math.floor((o.x + r - minX) / cellM))
      const minCz = Math.max(0, Math.floor((o.z - r - minZ) / cellM))
      const maxCz = Math.min(this.rows - 1, Math.floor((o.z + r - minZ) / cellM))
      for (let cz = minCz; cz <= maxCz; cz++) {
        for (let cx = minCx; cx <= maxCx; cx++) {
          const wx = minX + (cx + 0.5) * cellM
          const wz = minZ + (cz + 0.5) * cellM
          if ((wx - o.x) ** 2 + (wz - o.z) ** 2 < r * r) {
            this.blocked[cz * this.cols + cx] = 1
          }
        }
      }
    }
  }

  private cellOf(p: Vec3): [number, number] {
    const cx = Math.max(0, Math.min(this.cols - 1, Math.floor((p[0] - this.minX) / this.cellM)))
    const cz = Math.max(0, Math.min(this.rows - 1, Math.floor((p[2] - this.minZ) / this.cellM)))
    return [cx, cz]
  }

  private center(cx: number, cz: number): Vec3 {
    return [this.minX + (cx + 0.5) * this.cellM, 0, this.minZ + (cz + 0.5) * this.cellM]
  }

  private nearestFree(cx: number, cz: number): [number, number] | null {
    if (!this.blocked[cz * this.cols + cx]) return [cx, cz]
    for (let ring = 1; ring <= 4; ring++) {
      for (let dz = -ring; dz <= ring; dz++) {
        for (let dx = -ring; dx <= ring; dx++) {
          const x = cx + dx; const z = cz + dz
          if (x < 0 || z < 0 || x >= this.cols || z >= this.rows) continue
          if (!this.blocked[z * this.cols + x]) return [x, z]
        }
      }
    }
    return null
  }

  /** A* path as world-space waypoints (y=0; caller applies terrain).
   *  Returns [goal] when already close, null when unreachable. */
  findPath(from: Vec3, to: Vec3): Vec3[] | null {
    const start = this.nearestFree(...this.cellOf(from))
    const goal = this.nearestFree(...this.cellOf(to))
    if (!start || !goal) return null
    const [sx, sz] = start; const [gx, gz] = goal
    if (sx === gx && sz === gz) return [to]
    const W = this.cols
    const gScore = new Float32Array(W * this.rows).fill(Infinity)
    const came = new Int32Array(W * this.rows).fill(-1)
    const closed = new Uint8Array(W * this.rows)
    // Binary-heap-free open list: grid ≤ ~120×120 at 4 m cells over a
    // 480 m world; linear min-scan is fine at repath frequency and
    // keeps the code tiny. Swap for a heap if worlds grow.
    const open: number[] = [sz * W + sx]
    gScore[sz * W + sx] = 0
    const h = (x: number, z: number) => Math.hypot(x - gx, z - gz)
    const fScore = new Float32Array(W * this.rows).fill(Infinity)
    fScore[sz * W + sx] = h(sx, sz)
    const DIRS = [[1, 0, 1], [-1, 0, 1], [0, 1, 1], [0, -1, 1],
      [1, 1, Math.SQRT2], [1, -1, Math.SQRT2], [-1, 1, Math.SQRT2], [-1, -1, Math.SQRT2]] as const
    let found = -1
    while (open.length) {
      let bestI = 0
      for (let i = 1; i < open.length; i++) {
        if (fScore[open[i]] < fScore[open[bestI]]) bestI = i
      }
      const cur = open.splice(bestI, 1)[0]
      if (closed[cur]) continue
      closed[cur] = 1
      const cx = cur % W; const cz = (cur / W) | 0
      if (cx === gx && cz === gz) { found = cur; break }
      for (const [dx, dz, cost] of DIRS) {
        const nx = cx + dx; const nz = cz + dz
        if (nx < 0 || nz < 0 || nx >= W || nz >= this.rows) continue
        const ni = nz * W + nx
        if (this.blocked[ni] || closed[ni]) continue
        // No corner-cutting through blocked diagonals.
        if (dx !== 0 && dz !== 0 &&
          (this.blocked[cz * W + nx] || this.blocked[nz * W + cx])) continue
        const g = gScore[cur] + cost
        if (g < gScore[ni]) {
          gScore[ni] = g
          fScore[ni] = g + h(nx, nz)
          came[ni] = cur
          open.push(ni)
        }
      }
    }
    if (found < 0) return null
    const cells: number[] = []
    for (let c = found; c !== -1; c = came[c]) cells.push(c)
    cells.reverse()
    // Simplify collinear runs; final waypoint is the exact goal.
    const path: Vec3[] = []
    for (let i = 1; i < cells.length - 1; i++) {
      const prev = cells[i - 1]; const cur = cells[i]; const next = cells[i + 1]
      const d1x = (cur % W) - (prev % W); const d1z = ((cur / W) | 0) - ((prev / W) | 0)
      const d2x = (next % W) - (cur % W); const d2z = ((next / W) | 0) - ((cur / W) | 0)
      if (d1x !== d2x || d1z !== d2z) path.push(this.center(cur % W, (cur / W) | 0))
    }
    path.push(to)
    return path
  }
}
