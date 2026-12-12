// Pedestrian navigation graph traced along the walkways of the official map (pixels → metres).
// Kept apart from rendering so a crowd or evacuation simulation can reuse it later.
import { iso } from './venue'

type P = [number, number]
const WALK_MPS = 1.3 // typical walking speed; crowds are slower

const px: Record<string, P> = {
  beachCI: [880, 70], beachPath: [860, 200], ent: [835, 330], fastN: [768, 357], c: [740, 410], d: [650, 450], e: [560, 520],
  f: [470, 560], g: [430, 620], h: [520, 640], i: [600, 600], j: [700, 560], k: [800, 500], l: [900, 560], m: [1000, 610],
  n: [1080, 660], o: [1180, 740], p: [870, 640], q: [820, 720], r: [880, 790], s: [920, 880], t: [900, 960], gateS: [965, 1030],
  v: [700, 800], w: [560, 720], x: [1100, 900], y: [1000, 800], vip: [1240, 860], vipAccess: [1560, 700],
  campIn: [40, 600], camp1: [120, 650], camp2: [500, 880], camp3: [900, 1080], park1: [1060, 1130], bus: [1110, 1225], park: [1220, 1350],
}
const edges: [string, string][] = [
  ['beachCI', 'beachPath'], ['beachPath', 'ent'], ['ent', 'fastN'], ['fastN', 'c'], ['c', 'd'], ['d', 'e'], ['e', 'f'], ['f', 'g'], ['g', 'h'],
  ['h', 'i'], ['i', 'd'], ['i', 'j'], ['j', 'k'], ['k', 'c'], ['k', 'l'], ['l', 'm'], ['m', 'n'], ['n', 'o'], ['o', 'vip'], ['j', 'p'],
  ['l', 'p'], ['p', 'q'], ['q', 'i'], ['q', 'v'], ['v', 'w'], ['w', 'h'], ['q', 'r'], ['r', 's'], ['s', 't'], ['t', 'gateS'], ['r', 'y'],
  ['y', 'x'], ['x', 'o'], ['y', 'n'], ['s', 'x'], ['p', 'm'], ['vip', 'vipAccess'],
  ['campIn', 'camp1'], ['camp1', 'camp2'], ['camp2', 'camp3'], ['camp3', 'gateS'], ['gateS', 'park1'], ['park1', 'bus'], ['bus', 'park'],
]

export const NAV_NODES: Record<string, P> = Object.fromEntries(Object.entries(px).map(([k, v]) => [k, iso(v)]))
export const NAV_EDGES = edges

const dist = (a: P, b: P) => Math.hypot(a[0] - b[0], a[1] - b[1])
const adj = new Map<string, { to: string; w: number }[]>()
for (const [a, b] of edges) {
  const w = dist(NAV_NODES[a], NAV_NODES[b])
  adj.set(a, [...(adj.get(a) ?? []), { to: b, w }])
  adj.set(b, [...(adj.get(b) ?? []), { to: a, w }])
}
const nearest = (p: P) => Object.keys(NAV_NODES).reduce((best, k) => (dist(NAV_NODES[k], p) < dist(NAV_NODES[best], p) ? k : best))

export interface Route { points: P[]; metres: number; minutes: number }

/** Shortest walk between two ground points: straight to the nearest walkway node, along the graph, straight off it. */
export function route(from: P, to: P): Route {
  const a = nearest(from), b = nearest(to)
  const d = new Map<string, number>([[a, 0]]), prev = new Map<string, string>(), done = new Set<string>()
  while (true) {
    let u: string | undefined
    for (const [k, v] of d) if (!done.has(k) && (u === undefined || v < d.get(u)!)) u = k
    if (u === undefined || u === b) break
    done.add(u)
    for (const { to: n, w } of adj.get(u) ?? []) if (d.get(u)! + w < (d.get(n) ?? Infinity)) { d.set(n, d.get(u)! + w); prev.set(n, u) }
  }
  const path: string[] = [b]
  while (path[0] !== a) { const p = prev.get(path[0]); if (!p) break; path.unshift(p) }
  const points: P[] = [from, ...path.map((k) => NAV_NODES[k]), to]
  const metres = points.slice(1).reduce((s, p, i) => s + dist(points[i], p), 0)
  return { points, metres, minutes: metres / WALK_MPS / 60 }
}
