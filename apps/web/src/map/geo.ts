// Turns map-pixel measurements into one flat-coloured mesh. Faces are shaded by direction, like the illustrated map,
// so the whole venue is a single unlit draw call.
import * as THREE from 'three'
import { S, iso } from '../data/venue'

export type P = [number, number]
type V3 = [number, number, number]
/** Screen pixels per metre of height when seen from the map's own angle (see VIEW_DIR). */
const H = 1.887
export const PX = 2.255 // map pixels per metre across the screen
export const hm = (px: number) => px / H
/** Direction from the ground to the camera that reproduces the official map's projection. */
export const VIEW_DIR = new THREE.Vector3(0.5918, 0.5473, 0.5918).normalize()
/** Screen reach (px) of one metre along an axis: 0.87 px / S. */
const RX = S / 0.87, RZ = S / 0.884

const at = (p: P, h = 0): V3 => { const [x, z] = iso(p); return [x, hm(h), z] }

export class Builder {
  private pos: number[] = []
  private col: number[] = []
  private c = new THREE.Color()

  /** Planar convex polygon. `shade` 1 = the colour as given; left out, it follows the face direction. */
  face(v: V3[], color: string, shade?: number) {
    if (shade === undefined) {
      const a = new THREE.Vector3(...v[0]), n = new THREE.Vector3(...v[1]).sub(a).cross(new THREE.Vector3(...v[2]).sub(a)).normalize()
      if (n.y < -0.01 || (Math.abs(n.y) <= 0.01 && n.x + n.z < 0)) n.negate()
      shade = Math.min(1, 0.64 + 0.36 * n.y + 0.17 * Math.max(0, n.z))
    }
    const { r, g, b } = this.c.set(color).convertLinearToSRGB()
    const l = new THREE.Color().setRGB(r * shade, g * shade, b * shade, THREE.SRGBColorSpace)
    for (let i = 1; i < v.length - 1; i++) for (const q of [v[0], v[i], v[i + 1]]) { this.pos.push(...q); this.col.push(l.r, l.g, l.b) }
  }
  /** Flat shape on the ground (any simple polygon), lifted by y metres. */
  flat(pts: P[], color: string, y: number) {
    const g = pts.map((p) => at(p))
    for (const t of THREE.ShapeUtils.triangulateShape(g.map(([x, , z]) => new THREE.Vector2(x, z)), [])) this.face(t.map((i): V3 => [g[i][0], y, g[i][2]]), color, 1)
  }
  /** Ground shape with thickness (px). */
  slab(pts: P[], h: number, color: string, y = 0) {
    this.flat(pts, color, y + hm(h))
    pts.forEach((p, i) => { const a = at(p), b = at(pts[(i + 1) % pts.length]), t = y + hm(h); this.face([[a[0], y, a[2]], [b[0], y, b[2]], [b[0], t, b[2]], [a[0], t, a[2]]], color) })
  }
  /** Strip along a polyline, w px wide. */
  strip(pts: P[], w: number, color: string, y: number) {
    const g = pts.map(iso), hw = (w * S) / 2 / 0.95
    const off = g.map((_, i) => {
      const a = g[Math.max(0, i - 1)], b = g[Math.min(g.length - 1, i + 1)], l = Math.hypot(b[0] - a[0], b[1] - a[1])
      return [(-(b[1] - a[1]) / l) * hw, ((b[0] - a[0]) / l) * hw]
    })
    for (let i = 0; i < g.length - 1; i++) this.face([[g[i][0] + off[i][0], y, g[i][1] + off[i][1]], [g[i + 1][0] + off[i + 1][0], y, g[i + 1][1] + off[i + 1][1]], [g[i + 1][0] - off[i + 1][0], y, g[i + 1][1] - off[i + 1][1]], [g[i][0] - off[i][0], y, g[i][1] - off[i][1]]], color, 1)
  }
  /** Block in metres. */
  cube(x0: number, y0: number, z0: number, x1: number, y1: number, z1: number, color: string, top = color) {
    this.face([[x0, y1, z0], [x1, y1, z0], [x1, y1, z1], [x0, y1, z1]], top)
    for (const z of [z0, z1]) this.face([[x0, y0, z], [x1, y0, z], [x1, y1, z], [x0, y1, z]], color)
    for (const x of [x0, x1]) this.face([[x, y0, z0], [x, y0, z1], [x, y1, z1], [x, y1, z0]], color)
  }
  /** Block from its nearest ground corner and its reach to the left and right on the map. */
  box(px: number, py: number, left: number, right: number, h: number, color: string, y0 = 0, top?: string) {
    const [x, z] = iso([px, py])
    this.cube(x - left * RX, hm(y0), z - right * RZ, x, hm(y0 + h), z, color, top)
  }
  /** Block centred on a ground point; sizes in px along x and z. */
  block(px: number, py: number, lx: number, lz: number, h: number, color: string, y0 = 0, top?: string) {
    const [x, z] = iso([px, py]), a = (lx * S) / 2, b = (lz * S) / 2
    this.cube(x - a, hm(y0), z - b, x + a, hm(y0 + h), z + b, color, top)
  }
  /** Hall with a pitched roof. */
  hall([px, py, left, right]: [number, number, number, number], wall: number, ridge: number, axis: 'x' | 'z', [roof, side, gable]: [string, string, string]) {
    const [x1, z1] = iso([px, py]), x0 = x1 - left * RX, z0 = z1 - right * RZ, w = hm(wall), r = hm(ridge)
    // q(along the ridge 0..1, across 0..1, height)
    const q = (u: number, v: number, y: number): V3 => (axis === 'x' ? [x0 + (x1 - x0) * u, y, z0 + (z1 - z0) * v] : [x0 + (x1 - x0) * v, y, z0 + (z1 - z0) * u])
    for (const v of [0, 1]) { this.face([q(0, v, 0), q(1, v, 0), q(1, v, w), q(0, v, w)], side, 1); this.face([q(0, v, w), q(1, v, w), q(1, 0.5, r), q(0, 0.5, r)], roof, v ? 1 : 0.88) }
    for (const u of [0, 1]) this.face([q(u, 0, 0), q(u, 1, 0), q(u, 1, w), q(u, 0.5, r), q(u, 0, w)], gable, 1)
  }
  /** Stack of rings [radius px, height px] around a ground point: cones, trees, glasses. */
  lathe(p: P, rings: [number, number][], color: string, n = 7, y0 = 0) {
    const [x, z] = iso(p)
    const v = (r: number, h: number, i: number): V3 => [x + (r / PX) * Math.cos((i / n) * Math.PI * 2), hm(y0 + h), z + (r / PX) * Math.sin((i / n) * Math.PI * 2)]
    for (let k = 0; k < rings.length - 1; k++) for (let i = 0; i < n; i++) {
      const [r0, h0] = rings[k], [r1, h1] = rings[k + 1], mid = ((i + 0.5) / n) * Math.PI * 2
      const s = 0.82 + 0.18 * Math.cos(mid - Math.PI * 0.62)
      const f = r0 < 0.01 ? [v(0, h0, 0), v(r1, h1, i), v(r1, h1, i + 1)] : r1 < 0.01 ? [v(r0, h0, i), v(r0, h0, i + 1), v(0, h1, 0)] : [v(r0, h0, i), v(r0, h0, i + 1), v(r1, h1, i + 1), v(r1, h1, i)]
      this.face(f, color, s)
    }
  }
  /** Raw face given as [map px, map py, height px] points. */
  poly(pts: [number, number, number][], color: string, shade?: number) { this.face(pts.map(([a, b, h]) => at([a, b], h)), color, shade) }

  geometry() {
    const g = new THREE.BufferGeometry()
    g.setAttribute('position', new THREE.Float32BufferAttribute(this.pos, 3))
    g.setAttribute('color', new THREE.Float32BufferAttribute(this.col, 3))
    return g
  }
}
