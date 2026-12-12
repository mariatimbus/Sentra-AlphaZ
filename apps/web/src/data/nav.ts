// Pedestrian routing on a 2 m cost grid painted from the same traced shapes the scenery draws, so a route only
// uses what is drawn as walkway: the plaza, its grey paths, lanes and roads. Open festival ground is allowed but
// avoided; islands, lawns and structures are never crossed.
import { ASPHALT, GREY, ISLANDS, LANES, LAWNS, LIGHT_AREAS, PLAZA, ROADS } from './layout'
import { blocked } from './solids'
import { S, iso } from './venue'

type P = [number, number]
const WALK_MPS = 1.3 // typical walking speed; crowds are slower
const CELL = 2 // metres
const PATH = 1, GROUND = 3 // cost per metre; 0 = no way through
// walkways the official map shows only as an arrow: [from, to, width px]
const LINKS: [P, P, number][] = [[[885, 1118], [983, 1080], 14]] // access from camping to the south gate

const bounds = [[0, 0], [1768, 0], [0, 1768], [1768, 1768]].map((p) => iso(p as P))
const X0 = Math.min(...bounds.map((p) => p[0])), Z0 = Math.min(...bounds.map((p) => p[1]))
const W = Math.ceil((Math.max(...bounds.map((p) => p[0])) - X0) / CELL), H = Math.ceil((Math.max(...bounds.map((p) => p[1])) - Z0) / CELL)
const cx = (i: number) => X0 + ((i % W) + 0.5) * CELL, cz = (i: number) => Z0 + (Math.floor(i / W) + 0.5) * CELL

let grid: Uint8Array | undefined
function build() {
  const g = new Uint8Array(W * H)
  const fill = (px: P[], v: number) => { // scanline fill of a pixel polygon, in metres
    const m = px.map(iso)
    for (let r = 0; r < H; r++) {
      const z = Z0 + (r + 0.5) * CELL, xs: number[] = []
      m.forEach((a, k) => { const b = m[(k + 1) % m.length]; if ((a[1] <= z) !== (b[1] <= z)) xs.push(a[0] + ((z - a[1]) / (b[1] - a[1])) * (b[0] - a[0])) })
      xs.sort((a, b) => a - b)
      for (let k = 0; k + 1 < xs.length; k += 2)
        for (let c = Math.max(0, Math.ceil((xs[k] - X0) / CELL - 0.5)); c < W && X0 + (c + 0.5) * CELL <= xs[k + 1]; c++) g[r * W + c] = v
    }
  }
  const stroke = (px: P[], w: number) => { // thick polyline, widened a little so narrow lanes stay connected
    const m = px.map(iso), hw = (w * S) / 2 / 0.95 + CELL * 0.5
    for (let k = 0; k + 1 < m.length; k++) {
      const [a, b] = [m[k], m[k + 1]], dx = b[0] - a[0], dz = b[1] - a[1], l2 = dx * dx + dz * dz
      const c0 = Math.max(0, Math.floor((Math.min(a[0], b[0]) - hw - X0) / CELL)), c1 = Math.min(W - 1, Math.ceil((Math.max(a[0], b[0]) + hw - X0) / CELL))
      const r0 = Math.max(0, Math.floor((Math.min(a[1], b[1]) - hw - Z0) / CELL)), r1 = Math.min(H - 1, Math.ceil((Math.max(a[1], b[1]) + hw - Z0) / CELL))
      for (let r = r0; r <= r1; r++) for (let c = c0; c <= c1; c++) {
        const x = X0 + (c + 0.5) * CELL, z = Z0 + (r + 0.5) * CELL, t = Math.max(0, Math.min(1, ((x - a[0]) * dx + (z - a[1]) * dz) / l2))
        if (Math.hypot(x - a[0] - t * dx, z - a[1] - t * dz) <= hw) g[r * W + c] = PATH
      }
    }
  }
  LIGHT_AREAS.forEach((p) => fill(p, GROUND))
  ;[PLAZA, ...GREY, ...ASPHALT].forEach((p) => fill(p, PATH))
  ROADS.forEach((r) => stroke(r.pts, r.w))
  ;[...LANES, ...LINKS].forEach(([a, b, w]) => stroke([a, b], w))
  ;[...ISLANDS.map((i) => i.pts), ...LAWNS].forEach((p) => fill(p, 0))
  for (let i = 0; i < g.length; i++) if (g[i] && blocked(cx(i), cz(i), 0.6)) g[i] = 0
  return g
}
const cells = () => (grid ??= build())
const cellAt = (x: number, z: number) => {
  const c = Math.floor((x - X0) / CELL), r = Math.floor((z - Z0) / CELL)
  return c < 0 || r < 0 || c >= W || r >= H ? -1 : r * W + c
}
/** Cost per metre of walking through ground point (x, z): 1 on a walkway, 3 on open ground, 0 where nobody can walk. */
export const walkCost = (x: number, z: number) => { const i = cellAt(x, z); return i < 0 ? 0 : cells()[i] }

/** Nearest walkable cell to a point, searching outwards ring by ring (up to ~80 m). */
function snap(p: P) {
  const g = cells(), i = cellAt(p[0], p[1])
  if (i >= 0 && g[i]) return i
  const c0 = Math.floor((p[0] - X0) / CELL), r0 = Math.floor((p[1] - Z0) / CELL)
  for (let d = 1; d < 40; d++) {
    let best = -1, bd = Infinity
    for (let r = r0 - d; r <= r0 + d; r++) for (let c = c0 - d; c <= c0 + d; c++) {
      if (Math.max(Math.abs(r - r0), Math.abs(c - c0)) !== d || c < 0 || r < 0 || c >= W || r >= H || !g[r * W + c]) continue
      const k = r * W + c, dd = Math.hypot(cx(k) - p[0], cz(k) - p[1])
      if (dd < bd) { bd = dd; best = k }
    }
    if (best >= 0) return best
  }
  return -1
}

/** A* over the grid, 8 neighbours, binary heap. Returns cell indices from a to b, or [] if unreachable. */
function search(a: number, b: number): number[] {
  const g = cells(), dist = new Float64Array(g.length).fill(Infinity), prev = new Int32Array(g.length).fill(-1)
  const heap: number[] = [], key: number[] = []
  const push = (i: number, k: number) => {
    let n = heap.push(i) - 1; key.push(k)
    while (n > 0) { const p = (n - 1) >> 1; if (key[p] <= key[n]) break; [heap[p], heap[n], key[p], key[n]] = [heap[n], heap[p], key[n], key[p]]; n = p }
  }
  const pop = () => {
    const top = heap[0], li = heap.pop()!, lk = key.pop()!
    if (heap.length) {
      heap[0] = li; key[0] = lk
      for (let n = 0; ;) {
        const l = 2 * n + 1, r = l + 1; let m = n
        if (l < heap.length && key[l] < key[m]) m = l
        if (r < heap.length && key[r] < key[m]) m = r
        if (m === n) break
        ;[heap[m], heap[n], key[m], key[n]] = [heap[n], heap[m], key[n], key[m]]; n = m
      }
    }
    return top
  }
  const h = (i: number) => Math.hypot(cx(i) - cx(b), cz(i) - cz(b))
  dist[a] = 0; push(a, h(a))
  while (heap.length) {
    const u = pop()
    if (u === b) break
    const ur = Math.floor(u / W), uc = u % W
    for (let dr = -1; dr <= 1; dr++) for (let dc = -1; dc <= 1; dc++) {
      const r = ur + dr, c = uc + dc
      if ((!dr && !dc) || r < 0 || c < 0 || r >= H || c >= W) continue
      const n = r * W + c
      if (!g[n] || (dr && dc && (!g[ur * W + c] || !g[r * W + uc]))) continue // no squeezing between corners
      const d = dist[u] + (dr && dc ? Math.SQRT2 : 1) * CELL * (g[n] + g[u]) / 2
      if (d < dist[n]) { dist[n] = d; prev[n] = u; push(n, d + h(n)) }
    }
  }
  if (a !== b && prev[b] < 0) return []
  const path = [b]
  while (path[0] !== a) path.unshift(prev[path[0]])
  return path
}

/** True when the straight line a→b stays on cells no costlier than `max` (so a shortcut never leaves the walkway). */
function clear(a: P, b: P, max: number) {
  // visit every cell the segment touches (Amanatides–Woo), so it cannot slip past a corner
  const g = cells(), dx = b[0] - a[0], dz = b[1] - a[1]
  let c = Math.floor((a[0] - X0) / CELL), r = Math.floor((a[1] - Z0) / CELL)
  const ce = Math.floor((b[0] - X0) / CELL), re = Math.floor((b[1] - Z0) / CELL), sc = Math.sign(dx), sr = Math.sign(dz)
  const tdx = sc ? CELL / Math.abs(dx) : Infinity, tdz = sr ? CELL / Math.abs(dz) : Infinity
  let tx = sc ? ((X0 + (c + (sc > 0 ? 1 : 0)) * CELL - a[0]) / dx) : Infinity, tz = sr ? ((Z0 + (r + (sr > 0 ? 1 : 0)) * CELL - a[1]) / dz) : Infinity
  for (let n = 0; n < W + H; n++) {
    const v = c < 0 || r < 0 || c >= W || r >= H ? 0 : g[r * W + c]
    if (!v || v > max) return false
    if (c === ce && r === re) return true
    if (tx < tz) { tx += tdx; c += sc } else { tz += tdz; r += sr }
  }
  return true
}

export interface Route { points: P[]; metres: number; minutes: number }

/** Shortest walk between two ground points along walkways; ends at the nearest walkable spot to a point inside a structure. */
export function route(from: P, to: P): Route {
  const a = snap(from), b = snap(to)
  const g = cells()
  const path = a < 0 || b < 0 ? [] : search(a, b)
  const raw: P[] = path.map((i) => [cx(i), cz(i)])
  if (raw.length && walkCost(...from)) raw[0] = from
  if (raw.length && walkCost(...to)) raw[raw.length - 1] = to
  // pull the staircase of cells taut, one shortcut at a time
  const points: P[] = raw.slice(0, 1)
  for (let i = 0; i < raw.length - 1;) {
    let j = i + 1, worst = g[path[i]]
    for (let k = i + 1; k < raw.length; k++) { worst = Math.max(worst, g[path[k]]); if (clear(raw[i], raw[k], worst)) j = k; else if (k - i > 3) break }
    points.push(raw[j]); i = j
  }
  if (points.length < 2) points.splice(0, points.length, from, to) // same cell, or (never seen) unreachable: straight line
  const metres = points.slice(1).reduce((s, p, i) => s + Math.hypot(p[0] - points[i][0], p[1] - points[i][1]), 0)
  return { points, metres, minutes: metres / WALK_MPS / 60 }
}
