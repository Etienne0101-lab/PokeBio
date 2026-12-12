// Spatial hash grid — O(1)-ish neighbour queries for separation,
// sensing, and obstacle checks. Cell size ≈ interaction radius so a
// 3×3 cell scan covers the query disc. Zero allocation per query when
// the caller reuses the output array.
import type { Vec3 } from '../bridge/contracts'

export interface HashEntry<T> { id: string; x: number; z: number; value: T }

export class SpatialHash<T> {
  private cells = new Map<string, HashEntry<T>[]>()
  constructor(private cellSize = 8) {}

  clear(): void { this.cells.clear() }

  private key(cx: number, cz: number): string { return `${cx},${cz}` }

  insert(id: string, pos: Vec3, value: T): void {
    const cx = Math.floor(pos[0] / this.cellSize)
    const cz = Math.floor(pos[2] / this.cellSize)
    const k = this.key(cx, cz)
    let bucket = this.cells.get(k)
    if (!bucket) { bucket = []; this.cells.set(k, bucket) }
    bucket.push({ id, x: pos[0], z: pos[2], value })
  }

  /** Entries within radiusM of pos (XZ plane). Reuses `out` if given. */
  query(pos: Vec3, radiusM: number, out: HashEntry<T>[] = []): HashEntry<T>[] {
    out.length = 0
    const r2 = radiusM * radiusM
    const minCx = Math.floor((pos[0] - radiusM) / this.cellSize)
    const maxCx = Math.floor((pos[0] + radiusM) / this.cellSize)
    const minCz = Math.floor((pos[2] - radiusM) / this.cellSize)
    const maxCz = Math.floor((pos[2] + radiusM) / this.cellSize)
    for (let cx = minCx; cx <= maxCx; cx++) {
      for (let cz = minCz; cz <= maxCz; cz++) {
        const bucket = this.cells.get(this.key(cx, cz))
        if (!bucket) continue
        for (const e of bucket) {
          const dx = e.x - pos[0]; const dz = e.z - pos[2]
          if (dx * dx + dz * dz <= r2) out.push(e)
        }
      }
    }
    return out
  }
}
