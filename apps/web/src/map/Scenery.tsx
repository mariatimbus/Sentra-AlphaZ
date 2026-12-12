// The official Beach, Please! map as 3D geometry. Positions come from data/layout.ts; this file knows how each thing is built.
import { useEffect, useMemo, useRef, useState } from 'react'
import { useFrame } from '@react-three/fiber'
import * as THREE from 'three'
import { S, iso } from '../data/venue'
import * as L from '../data/layout'
import { POIS } from '../data/pois'
import { walkCost } from '../data/nav'
import { Builder, PX, hm, type P } from './geo'
import { loadFonts, symbolAtlas, textTexture, wordmark } from './textures'

/** Flat shape on the ground from [x, z] metres. */
export const shapeOf = (pts: P[]) => new THREE.Shape(pts.map(([x, z]) => new THREE.Vector2(x, -z)))

// deterministic random, so the scene is identical on every load
function rng(seed: number) {
  return () => { seed = (seed + 0x6d2b79f5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296 }
}
const inside = ([x, y]: P, poly: P[]) => {
  let c = false
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i], [xj, yj] = poly[j]
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) c = !c
  }
  return c
}
/** Move a map point along the ground axes: a px along x (down-right), b px along z (down-left). */
const go = ([x, y]: P, a: number, b: number): P => [x + 0.87 * a - 0.884 * b, y + 0.493 * a + 0.467 * b]
/** Lattice of map points inside a polygon, a px apart along x and b px along z. */
function lattice(poly: P[], a: number, b: number, stagger = 0): P[] {
  const out: P[] = [], o = poly[0]
  for (let i = -80; i < 80; i++) for (let j = -80; j < 80; j++) { const p = go(o, i * a + (j % 2 ? stagger : 0), j * b); if (inside(p, poly)) out.push(p) }
  return out
}

// ---------- props ----------
const TENT = ['#f0952c', '#1ea5c4', '#f0952c', '#8df04a', '#c99a52', '#f0952c', '#f58a78', '#1ea5c4']

function tent(b: Builder, p: P, color: string) {
  const c = (a: number, z: number, h: number): [number, number, number] => [...go(p, a, z), h]
  b.poly([c(-4.8, 4.6, 0), c(4.8, 4.6, 0), c(4.8, 0, 10.5), c(-4.8, 0, 10.5)], color, 1)
  b.poly([c(-4.8, -4.6, 0), c(4.8, -4.6, 0), c(4.8, 0, 10.5), c(-4.8, 0, 10.5)], color, 0.8)
  b.poly([c(4.8, 4.6, 0), c(4.8, -4.6, 0), c(4.8, 0, 10.5)], '#fbe9d8', 1)
  b.poly([c(5.1, 1.8, 0), c(5.1, -1.8, 0), c(5.1, 0, 6.5)], color, 0.45)
}
function truck(b: Builder, [x, y]: P, axis: 'x' | 'z', color: string) {
  const s = axis === 'x' ? 1 : 0
  const part = (off: number, len: number, w: number, h: number, c: string, y0 = 0, top?: string) => { const q = s ? go([x, y], off, 0) : go([x, y], 0, off); b.block(q[0], q[1], s ? len : w, s ? w : len, h, c, y0, top) }
  part(0, 19, 8, 3, '#2b2433')
  part(-2, 15, 9, 9, color, 2)
  part(8, 5, 8.6, 6, color, 2)
  part(8.6, 4.2, 9, 2.4, '#d6eef2', 5)
  for (const o of [-7, -2, 3]) part(o, 2.4, 9.4, 0.8, '#fff', 11)
  part(-2, 9, 9.5, 3, '#fdf4e8', 6)
}
function car(b: Builder, p: P, axis: 'x' | 'z', color: string) {
  const s = axis === 'x'
  b.block(p[0], p[1], s ? 12 : 7, s ? 7 : 12, 3.4, color, 0.8)
  b.block(p[0], p[1], s ? 6 : 6, s ? 6 : 6, 2.6, '#1c4a78', 4.2, color)
}
function canopy(b: Builder, [x, y, w, roof, floor]: (typeof L.CANOPIES)[number]) {
  const k = w / 0.877, h = w * 1.2 + 3 // k: side length in px along the axes
  b.block(x, y, k, k, 0.8, floor)
  const c = (i: number, j: number, hh: number): [number, number, number] => [...go([x, y], (i * k) / 2, (j * k) / 2), hh]
  for (const [i, j] of [[1, 1], [1, -1], [-1, 1], [-1, -1]]) b.block(...go([x, y], (i * k) / 2.1, (j * k) / 2.1), 0.8, 0.8, h, '#3b2a55')
  b.poly([c(-1, 1, h), c(1, 1, h), c(0, 0, h + w * 0.34)], roof, 1)
  b.poly([c(1, 1, h), c(1, -1, h), c(0, 0, h + w * 0.34)], floor, 0.96)
  b.poly([c(1, -1, h), c(-1, -1, h), c(0, 0, h + w * 0.34)], floor, 1)
  b.poly([c(-1, -1, h), c(-1, 1, h), c(0, 0, h + w * 0.34)], roof, 0.8)
}
function martini(b: Builder, [x, y]: P, y0: number) {
  b.lathe([x, y], [[4, 0], [0.6, 1.4], [0.6, 10], [8, 18], [0, 18]], '#d31a9a', 9, y0)
  b.lathe([x, y], [[0, 18.2], [6, 18.2]], '#7d0f6b', 9, y0)
}
function bar(b: Builder, x: number, y: number, big: boolean) {
  const r = big ? 13 : 10
  b.box(x, y, r, r, 4, '#241a5e'); b.box(x, y, r, r, 6, '#f6f2fa', 4); b.box(x + 0.6, y + 0.4, r + 1, r + 1, 5, '#b3128e', 10, '#d629ab')
  martini(b, go([x, y], -r / 1.75, -r / 1.75), 15)
}
function booth(b: Builder, [x, y]: P, color: string) {
  b.box(x, y, 8, 15, 11, color); b.box(x + 0.4, y + 0.2, 1, 12, 5, '#26222e', 3); b.box(x + 1, y + 0.6, 10, 17, 1.6, '#fffdf5', 11)
}
function campervan(b: Builder, p: P, i: number) {
  b.block(p[0], p[1], i % 4 === 1 ? 18 : 10, i % 4 === 1 ? 10 : 18, 11, '#f4f2f6', 2)
  b.block(p[0], p[1], i % 4 === 1 ? 14 : 10.4, i % 4 === 1 ? 10.4 : 14, 3, '#3a3648', 6, '#f4f2f6')
  const cab = go(p, i % 4 === 1 ? 8 : 0, i % 4 === 1 ? 0 : 8)
  b.block(cab[0], cab[1], i % 4 === 1 ? 5 : 10.2, i % 4 === 1 ? 10.2 : 5, 6, ['#f4f2f6', '#7d2a22', '#f4f2f6', '#2c2f8c', '#2d7a3a'][i % 5], 0)
}
function parasol(b: Builder, [x, y, w]: [number, number, number]) {
  const [cx, cz] = iso([x, y]), n = 9, v = (i: number): [number, number, number] => { const a = (i / n) * Math.PI * 2, r = ((i % 1 ? 0.86 : 1) * w) / PX; return [cx + r * Math.cos(a), hm(i % 1 ? 7 : 5), cz + r * Math.sin(a)] }
  b.lathe([x, y], [[0.6, 0], [0.6, 10]], '#8a7a6a', 4)
  for (let i = 0; i < n; i++) for (const d of [0, 0.5]) b.face([[cx, hm(12), cz], v(i + d), v(i + d + 0.5)], '#fdf0e4', i % 2 ? 1 : 0.96)
}
const tableAt = (b: Builder, p: P) => { b.block(p[0], p[1], 8, 4.6, 1, '#fbf8ff', 4); b.block(p[0], p[1], 6, 1.2, 4, '#4b2266') }
const treeDrop = (b: Builder, p: P, i = 0) => b.lathe(p, [[0.6, 0], [0.8, 2], [3.9, 6], [3, 11], [0, 18]], i % 2 ? '#22b59b' : '#2cc4a9')
const treeCone = (b: Builder, p: P) => { b.lathe(p, [[5.6, 2], [3, 8]], '#1fae92'); b.lathe(p, [[4.6, 7], [2, 13]], '#27bd9f'); b.lathe(p, [[3.4, 12], [0, 20]], '#33cdae') }
const treeRound = (b: Builder, p: P) => b.lathe(p, [[2.5, 1], [5.4, 4], [5.4, 8], [2.6, 11], [0, 11.5]], '#23b79c', 9)

function mainStage(b: Builder) {
  const M = '#ee1fb4', M2 = '#d313a0', NAVY = '#33119c', LED = '#aef7ef'
  const base: P = [1208, 602] // front edge of the stage at its far (left) end; x runs along the front
  const q = (a: number, back = 0): P => go(base, a, -back)
  const part = (a: number, w: number, back: number, depth: number, h: number, c: string, y0 = 0, top?: string) => { const p = q(a + w / 2, back + depth / 2); b.block(p[0], p[1], w, depth, h, c, y0, top) }
  part(-4, 278, 0, 30, 7, M2, 0, M)
  for (const [a, w] of [[2, 34], [44, 76], [126, 14], [158, 50], [218, 44]]) part(a, w, -3, 4, 5, NAVY, 3, NAVY)
  const tower = (a: number, w: number, h: number, led = true) => {
    part(a, w, 6, 18, h * 0.62, M, 7); part(a + w * 0.12, w * 0.76, 8, 14, h * 0.2, M2, 7 + h * 0.62, M); part(a + w * 0.26, w * 0.48, 10, 10, h * 0.18, M, 7 + h * 0.82)
    b.lathe(q(a + w / 2, 15), [[w * 0.16, 0], [0, h * 0.3]], M, 6, 7 + h)
    if (!led) return
    part(a + w * 0.22, w * 0.56, 4, 2, h * 0.44, LED, 12, LED)
    for (const [f, y] of [[0.02, 0.6], [0.1, 0.78]]) part(a + w * f, w * (1 - 2 * f), 5, 2.4, 3.4, '#d9fffa', 7 + h * y, '#fff')
    part(a + w * 0.04, w * 0.92, 3.4, 2.4, 3, '#d9fffa', 9, '#fff')
  }
  tower(2, 34, 44); tower(44, 20, 34, false); tower(62, 46, 66); tower(100, 24, 56); tower(146, 24, 58); tower(170, 46, 66); tower(204, 22, 46, false); tower(232, 32, 46)
  for (const a of [-12, 266]) { part(a, 16, 4, 20, 34, M2, 0, M); part(a + 3, 10, 22, 12, 40, M, 0) }
  // triangle over the centre gap, catwalk
  const t = q(133, 4); b.poly([[t[0] - 9, t[1] - 4, 40], [t[0] + 8, t[1] + 4, 40], [t[0], t[1], 22]], '#e8f06a', 1)
  b.poly([[t[0] - 5, t[1] - 2, 37.5], [t[0] + 4.5, t[1] + 2.5, 37.5], [t[0], t[1] + 0.4, 26]], '#1c1a2c', 1)
  b.slab([[1246, 702], [1266, 702], [1306, 678], [1290, 662], [1320, 645], [1352, 664], [1350, 678], [1322, 672], [1273, 703], [1273, 715], [1246, 715]], 6, '#34109a')
  b.slab([[1243, 704], [1266, 704], [1312, 676], [1354, 678], [1324, 675], [1276, 704], [1276, 719], [1243, 719]], 1.5, M)
}
function vip(b: Builder) {
  const T = '#3fafb9', N = '#35179a', LINE = '#16206e', o: P = [1238, 883]
  b.box(1238, 883, 60, 172, 13, N, 0, T)
  // stands: three rising rows along the far long side, stairs, control tower
  ;[[34, 22, 4], [25, 14, 8], [16, 6, 12]].forEach(([w, , h]) => { const p = go(o, -69 + w / 2, -97); b.block(p[0], p[1], w, 180, h, LINE, 13, T) })
  for (const z of [-22, -52, -82]) { const p = go(o, -56, -110 + z); b.block(p[0], p[1], 26, 3, 14, LINE, 13) }
  b.box(1199, 862, 25, 10, 34, N, 0, T); b.box(1192, 859.5, 14, 0.5, 16, '#181320', 11)
  for (const [x, y] of [[1222, 888], [1262, 884], [1330, 846]] as P[]) { b.poly([[x - 8, y - 22, 13], [x + 4, y - 28, 13], [x + 2, y - 4, 0], [x - 8, y + 1, 0]], '#4fc0c8', 1) }
  for (let i = 0; i < 8; i++) { const x = 1300 + i * 14.7; b.box(x, 893 - i * 8.3, 3.5, 9, 6, '#1a6f9e', 0, '#2586b4') }
}
function essence(b: Builder) {
  const N = '#1d2468', D = '#12184a', o: P = [775, 600]
  const part = (a: number, z: number, lx: number, lz: number, h: number, c: string, y0 = 0, top?: string) => { const p = go(o, a, z); b.block(p[0], p[1], lx, lz, h, c, y0, top) }
  part(0, 0, 40, 46, 5, D, 0, '#2a46c8')
  for (const a of [-17, 17]) for (const z of [-20, 0, 20]) part(a, z, 2, 2, 28, N)
  part(0, 0, 42, 48, 7, '#1668cf', 28, '#1f95f2')
  for (const z of [-14, 0, 14]) part(21.4, z, 0.6, 9, 4, '#bfe6ff', 29.5)
  for (const z of [-44, 44]) { part(4, z, 24, 20, 4, N, 22, '#17358f'); for (const [a, c] of [[-5, -7], [12, -7], [-5, 7], [12, 7]]) part(a, z + c, 2.4, 2.4, 22, N); part(4, z, 22, 17, 8, D, 26, '#1b4fae') }
  // lattice wall behind the stage
  for (let k = 0; k < 9; k++) part(-30, -44 + k * 11, 1.2, 1.2, 46, N)
  for (const h of [10, 20, 30, 40, 46]) part(-30, 0, 1, 90, 1.4, N, h)
}
function train(b: Builder) {
  const a: P = [1000, 1120], len = 222
  for (let k = 0; k < 3; k++) {
    const p = go(a, 0, 37 + k * 74), nose = k === 2
    b.block(p[0], p[1], 14, 72, 20, '#9fe0dc', 3, '#b9f0ee')
    for (let i = 0; i < 3; i++) { const w = go(p, 7.9, -24 + i * 23); b.block(w[0], w[1], 0.6, 15, 10, '#f09a2e', 5); for (const d of [-4.6, 0, 4.6]) { const g = go(w, 0.9, d); b.block(g[0], g[1], 0.6, 3.4, 4, '#16606c', 9) } }
    const t = go(p, -7.5, 0); b.block(t[0], t[1], 2, 72, 1.6, '#10222e', 22.4)
    if (nose) {
      const f = go(a, 0, len), c = (x: number, z: number, h: number): [number, number, number] => [...go(f, x, z), h]
      b.poly([c(-7, 0, 23), c(7, 0, 23), c(6, 15, 12), c(-6, 15, 12)], '#b9f0ee', 1); b.poly([c(-5, 3, 22), c(5, 3, 22), c(4.4, 14, 13.5), c(-4.4, 14, 13.5)], '#0f6f70', 1)
      b.poly([c(-6, 15, 12), c(6, 15, 12), c(6, 17, 3), c(-6, 17, 3)], '#f3c64a', 1); b.poly([c(7, 0, 23), c(6, 15, 12), c(6, 17, 3), c(7, 0, 3)], '#f09a2e', 0.95)
    }
  }
}
function bus(b: Builder, p: P) {
  b.block(p[0], p[1], 48, 12, 16, '#f5a623', 2)
  for (let i = 0; i < 5; i++) { const w = go(p, -18 + i * 9, 6.6); b.block(w[0], w[1], 7.2, 0.6, 9, '#1c8f96', 7) }
  const f = go(p, 24.6, 0); b.block(f[0], f[1], 0.6, 10, 10, '#1c8f96', 7)
  const r = go(p, -10, 0); b.block(r[0], r[1], 12, 7, 2, '#49a7a4', 18)
  for (const a of [-16, 16]) { const w = go(p, a, 6.9); b.block(w[0], w[1], 5, 0.4, 4.5, '#1d1a24') }
}

/** Everything solid, as one mesh. */
function buildStructures() {
  const b = new Builder(), r = rng(7)
  L.BOXES.forEach(([x, y, l, rr, h, c, y0]) => b.box(x, y, l, rr, h, c, y0))
  L.HALLS.forEach((h) => {
    b.hall(h.at, h.wall, h.ridge, h.axis, h.colors)
    if (!h.cross) return
    const [x, y, l, rr] = h.at, c = h.axis === 'z' ? go([x, y], -l / 1.74, 0.6) : go([x, y], 0.6, -rr / 1.77) // red cross on the gable
    for (const [w, hh, y0] of [[11, 4, 9], [4, 11, 5.5]]) b.block(c[0], c[1], h.axis === 'z' ? w : 0.5, h.axis === 'z' ? 0.5 : w, hh, '#c8202a', y0)
  })
  L.CASH.forEach((p) => booth(b, p, '#e3c544')); L.BOOTHS.forEach((p) => booth(b, [p[0] + 4, p[1]], '#f1efe8'))
  L.BARS.forEach(([x, y, big]) => bar(b, x, y, big))
  L.CANOPIES.forEach((c) => canopy(b, c))
  L.TRUCKS.forEach(([x, y, a, c]) => truck(b, [x, y], a, c))
  L.PARASOLS.forEach((p) => parasol(b, p))
  L.TENTS.forEach(({ at, n, rows, pink }, k) => { for (let j = 0; j < rows; j++) for (let i = 0; i < n; i++) tent(b, go(at, i * 18 + j * 2, -j * 16), pink ? '#e83be0' : TENT[(i * 3 + j * 5 + k) % TENT.length]) })
  for (let i = 0; i < 5; i++) tent(b, go([226, 745], i * 13.5, 0), '#1ea5c4')
  L.TEEPEES.forEach((p) => {
    b.lathe(p, [[9, 0], [0.8, 23]], '#fdf0e2', 9); b.lathe(p, [[9.3, 0], [8.6, 2]], '#c99a6a', 9)
    b.lathe(p, [[0.4, 22], [2.4, 28]], '#8a6a4a', 4); const d = go(p, 5, 5); b.poly([[d[0] - 2.6, d[1], 0.6], [d[0] + 2.6, d[1], 0.6], [d[0], d[1] - 1, 9]], '#17141a', 1)
  })
  L.CAMPERS.forEach((p, i) => campervan(b, p, i))
  L.ISLANDS.forEach((i) => { if (i.tables) lattice(i.pts, 13, 17, 5).forEach((p) => { if (i.pts.every((q) => Math.hypot(q[0] - p[0], q[1] - p[1]) > 5)) tableAt(b, p) }) })
  L.CAMP_TABLES.forEach((t) => lattice(t, 16, 14).forEach((p) => tableAt(b, p)))
  L.TREES.drop.forEach((p, i) => treeDrop(b, p, i)); L.TREES.cone.forEach((p) => treeCone(b, p))
  lattice(L.GROVE, 25, 16.5, 7).forEach((p, i) => [treeDrop, treeCone, treeDrop, treeRound][i % 4](b, p, i))
  // camping: changing cabins and the toilet block
  for (const [x, y] of [[92, 752], [160, 792]] as P[]) for (let i = 0; i < 5; i++) b.box(x + i * 7, y - i * 3.9, 4, 7, 14, '#ef5a6c', 0, i % 2 ? '#fff' : '#ef5a6c')
  for (let i = 0; i < 6; i++) b.box(115 + i * 8.2, 769 + i * 4.6, 7.6, 2.5, 24, '#16719e', 0, '#2a93c0')
  // music truck, race car, punching machines, skate park, go-karts
  b.block(492, 722, 8, 30, 4, '#f0a53a', 2); b.block(492, 722, 18, 5, 2, '#1d1a24', 2); b.block(503, 716, 20, 4, 6, '#1d1a24'); b.block(482, 728, 18, 4, 6, '#1d1a24')
  b.block(545, 475, 16, 18, 9, '#9a2630'); b.block(540, 476, 5, 18, 16, '#2b2c3c')
  for (const p of [[741, 928], [751, 923], [761, 918], [986, 628], [997, 622], [1006, 617], [1016, 612], [1026, 607]] as P[]) { b.lathe(p, [[5, 0], [5, 2.5], [2.4, 3], [2.4, 17]], '#e0303a', 8); b.lathe(p, [[2.9, 10], [2.9, 13]], '#1d1a24', 8); b.lathe(p, [[3.6, 16], [3.6, 19], [0, 20]], '#1d1a24', 8) }
  for (let i = 0; i < 12; i++) {
    const f = (t: number) => 3 + 23 * (2 * t - 1) ** 2, t0 = i / 12, t1 = (i + 1) / 12, o: P = [784, 768], A = (t: number, z: number, h: number): [number, number, number] => [...go(o, t * 56, -z), h]
    b.poly([A(t0, 0, f(t0)), A(t1, 0, f(t1)), A(t1, 22, f(t1)), A(t0, 22, f(t0))], '#ffe000', 0.8 + 0.2 * Math.abs(2 * t0 - 1)); b.poly([A(t0, 0, 0), A(t1, 0, 0), A(t1, 0, f(t1)), A(t0, 0, f(t0))], '#9a8a10', 1)
  }
  { const e = go([784, 768], 56, 0); b.poly([[...e, 0], [...go(e, 0, -22), 0], [...go(e, 0, -22), 26], [...e, 26]], '#8a7c12', 1) }
  b.block(802, 780, 18, 12, 4, '#f2cf2a'); b.block(778, 766, 16, 14, 1, '#f5f3a8')
  b.slab([[1053, 918], [1058, 914], [1094, 893], [1101, 892], [1129, 909], [1130, 914], [1090, 938], [1082, 939]], 3, '#f09a2e'); b.slab([[1057, 918], [1098, 895], [1127, 911], [1086, 935]], 3.4, '#51606e')
  ;([[1069, 917, '#f0952c'], [1089, 914, '#e0303a'], [1101, 917, '#f0952c'], [1102, 906, '#4aa84e'], [1114, 910, '#2f7fd0'], [1083, 927, '#7d3fc0']] as const).forEach(([x, y, c]) => b.block(x, y, 5, 9, 2.6, c, 3.4))
  for (const [x, y] of [[829, 781], [877, 795]] as P[]) { b.block(x, y, 1, 1, 14, '#f4f2f6'); b.block(x, y, 5, 1, 5, '#f4f2f6', 12) }
  // entrance pillars
  for (const [x, y] of [[797, 345], [847, 363], [993, 1071], [1026, 1053]] as P[]) { b.box(x, y, 6, 6, 10, '#1a62b8'); b.box(x, y, 6, 6, 10, '#151a30', 10); b.box(x, y, 6, 6, 8, '#f0b35a', 20) }
  mainStage(b); vip(b); essence(b); train(b)
  // Elite lounge: a run of platforms, every other one with a sunshade
  for (let i = 0; i < 12; i++) {
    const p: P = [924 + i * 15.6, 722 - i * 8.6], shade = i % 2 === 1
    b.block(p[0], p[1], 13, 17, shade ? 8 : 5, shade ? '#2c9a94' : '#1f9aa4', 0, shade ? '#56d3a4' : '#2bb0b4')
    const s = go(p, -8, 0); if (shade) { b.block(s[0], s[1], 7, 13, 1, '#a8249a', 17); for (const o of [-5, 5]) { const q = go(s, 0, o); b.block(q[0], q[1], 0.8, 0.8, 17, '#6a2a80') } }
  }
  b.strip([[930, 730], [1112, 630]], 2, '#a5ee4a', 2)
  // tram, standing across both map axes
  for (let i = 0; i < 12; i++) { const y = 575 + i * 5.2, c = [0, 5, 11].includes(i) ? '#f1f5f2' : '#2bb3a4'; b.poly([[322, y, 14], [334, y, 14], [334, y + 5.2, 14], [322, y + 5.2, 14]], c, 1) }
  b.poly([[322, 637.4, 0], [334, 637.4, 0], [334, 637.4, 14], [322, 637.4, 14]], '#1c7f78', 1); b.poly([[323.5, 637.8, 6], [332.5, 637.8, 6], [332.5, 637.8, 12], [323.5, 637.8, 12]], '#17333c', 1)
  // railway
  { const [a, z] = L.RAIL, n = 210; for (let i = 0; i < n; i++) { const t = i / n; b.block(a[0] + (z[0] - a[0]) * t, a[1] + (z[1] - a[1]) * t, 17, 2.2, 0.6, '#e9e4ee', 0.6) } }
  // level crossing
  for (const [x, y] of [[1010, 1096], [1044, 1116]] as P[]) { b.box(x, y, 5, 5, 20, '#f5b81c'); b.block(x, y - 3, 1.6, 1.6, 22, '#8d8a96', 20); b.lathe([x, y - 3], [[0, 42], [4, 42.5], [4, 46], [0, 46.5]], '#d88a92', 8); for (let i = 0; i < 10; i++) { const p = go([x + 4, y - 4], 0, -2 - i * 4.4); b.block(p[0], p[1], 1.2, 4.4, 2.4, i % 2 ? '#c8202a' : '#fff', 14) } }
  // bus station
  L.BUSES.forEach((p) => bus(b, p)); L.TAXIS.forEach((p) => { b.block(p[0], p[1], 21, 9, 5, '#f09a20', 1.4); b.block(p[0] - 1, p[1] - 0.5, 11, 8, 4, '#1c6f78', 6.4, '#f5a623') })
  for (const [x, y] of [[1094, 1243], [1134, 1221]] as P[]) { b.box(x + 4, y + 2, 12, 34, 3, '#f5a623', 17); for (const o of [0, -15, -30]) { const p = go([x, y], 0, o); b.block(p[0], p[1], 1, 1, 17, '#cfd6e6') } const w = go([x, y], -11, -16); b.block(w[0], w[1], 0.5, 32, 13, '#8fa6d8', 2) }
  // cars
  L.CARS.forEach(([x, y, a, c]) => car(b, [x, y], a, c))
  const paint = () => ['#34c0b6', '#34c0b6', '#cfe09a'][Math.floor(r() * 3)]
  L.PARKING.forEach((poly) => lattice(poly, 47, 30).forEach((p) => { if (r() < 0.8) car(b, go(p, -9, 0), 'x', paint()); if (r() < 0.75) car(b, go(p, 9, 8), 'x', paint()) }))
  lattice(L.VIP_PARKING, 14, 15).forEach((p) => car(b, p, 'x', paint()))
  // street closures
  L.BARRIERS.forEach(([x, y, a]) => { for (const o of [-14, 14]) { const p = go([x, y], a === 'x' ? o : 0, a === 'z' ? o : 0); b.block(p[0], p[1], 3, 3, 33, '#e9e4ee') } for (const h of [8, 18, 28]) for (let i = 0; i < 9; i++) { const o = -24 + i * 6, p = go([x, y], a === 'x' ? o : 0, a === 'z' ? o : 0); b.block(p[0], p[1], a === 'x' ? 6 : 1.5, a === 'z' ? 6 : 1.5, 6, (i + h / 2) % 2 ? '#fff' : '#f04a2c', h) } })
  // road sign poles
  L.SIGNS.forEach(([, x, y]) => { b.lathe([x, y], [[9, 0], [9, 2], [0, 3]], '#f4f2f6', 9); b.lathe([x, y], [[0.8, 2], [0.8, 30]], '#c9c6d2', 5) })
  // shipwreck
  { const o: P = [254, 72], d = (a: number, w: number): P => [o[0] + a * 0.9 + w * 0.3, o[1] + a * 0.5 - w * 0.75]
    b.slab([d(-68, 0), d(-52, 9), d(30, 11), d(66, 2), d(30, -9), d(-52, -8)], 9, '#75665f'); b.slab([d(-40, 5), d(22, 6), d(22, -4), d(-40, -4)], 15, '#85756c')
    for (const [a, h] of [[-32, 24], [-14, 30], [4, 26]]) { const p = d(a, 0); b.lathe(p, [[4, 12], [3.4, h]], '#6a5c56', 7); b.lathe(p, [[0.7, h], [0.7, h + 14]], '#5a4d48', 4) } }
  // helicopter body
  { const o: P = [1318, 1312]; b.lathe(o, [[0, 12], [9, 15], [12, 21], [9, 28], [0, 31]], '#cfdc4a', 10); b.lathe([1309, 1316], [[0, 15], [7, 17], [8, 21], [5, 26], [0, 27]], '#b07ad0', 9); b.poly([[1322, 1310, 26], [1364, 1288, 26], [1364, 1288, 22], [1322, 1310, 17]], '#cfdc4a', 0.95); b.poly([[1360, 1290, 24], [1368, 1286, 24], [1366, 1287, 40]], '#b8c63c', 1); b.lathe(o, [[0.8, 31], [0.8, 37]], '#8d8a96', 5); for (const s of [-5, 6]) b.block(1318 + s, 1314 + s * 0.4, 2, 24, 1.4, '#a8b43a', 10) }
  return b.geometry()
}

/** Pieces of a paving line that lie on the walkway, so it never runs across islands, lawns or stalls. */
function paved([a, z]: [P, P]): P[][] {
  const n = Math.ceil(Math.hypot(z[0] - a[0], z[1] - a[1]) / 2), runs: P[][] = []
  let run: P[] = []
  for (let k = 0; k <= n; k++) {
    const p: P = [a[0] + ((z[0] - a[0]) * k) / n, a[1] + ((z[1] - a[1]) * k) / n]
    if (walkCost(...iso(p)) === 1) run.push(p)
    else { if (run.length > 1) runs.push([run[0], run[run.length - 1]]); run = [] }
  }
  if (run.length > 1) runs.push([run[0], run[run.length - 1]])
  return runs
}
/** Everything painted flat on the ground. Layers are 12 cm apart so none of them flicker. */
function buildGround() {
  const b = new Builder()
  L.ASPHALT.forEach((p) => b.flat(p, '#858488', 0.24))
  L.ROADS.forEach((r) => b.strip(r.pts, r.w, '#ffffff', 0.36))
  b.flat(L.PLAZA, '#ececec', 0.36)
  L.GREY.forEach((p) => b.flat(p, '#c3c2c4', 0.48))
  L.LANES.forEach(([a, z, w, c]) => b.strip([a, z], w, c, 0.6))
  L.PAVING.forEach((p) => paved(p).forEach((run) => b.strip(run, 1, '#f4f4f4', 0.6)))
  L.ISLANDS.forEach((i) => b.flat(i.pts, '#73236f', 0.72))
  L.LAWNS.forEach((p) => b.flat(p, '#1f8663', 0.84))
  L.PATCHES.forEach(([p, c]) => b.flat(p, c, 0.84))
  L.EXITS.forEach((p) => b.flat(p, '#a3315f', 0.84))
  b.strip(L.GOLDEN_GATE, 5, '#f7a23b', 0.96)
  b.strip([...L.HELIPAD, L.HELIPAD[0]], 3, '#f1eaf6', 0.36)
  { const [cx, cz] = iso([1368, 1352]), R = 24; for (let i = 0; i < 40; i++) { const a = (i / 40) * Math.PI * 2, e = ((i + 1) / 40) * Math.PI * 2, v = (q: number, r: number): [number, number, number] => [cx + Math.cos(q) * r, 0.36, cz + Math.sin(q) * r]; b.face([v(a, R), v(e, R), v(e, R - 1.4), v(a, R - 1.4)], '#f1eaf6', 1) }
    for (const s of [-11, 11]) b.strip([go([1368, 1352], s, 15), go([1368, 1352], s, -15)], 7, '#f1eaf6', 0.36)
    b.strip([go([1368, 1352], -11, 0), go([1368, 1352], 11, 0)], 7, '#f1eaf6', 0.36) }
  { const [a, z] = L.RAIL; for (const o of [-6, 6]) b.strip([go(a, o, 0), go(z, o, 0)], 2, '#bdb8c8', 0.9) }
  L.PARKING.forEach((poly) => lattice(poly, 47, 30).forEach((p) => { b.strip([go(p, 0, -15), go(p, 0, 15)], 1.4, '#d08fe0', 0.24); for (const o of [-15, 0]) b.strip([go(p, -17, o), go(p, 17, o)], 1.4, '#d08fe0', 0.24) }))
  L.ARROWS.forEach((a) => { if (a.white) b.flat(a.pts, '#fff', 0.48); else b.slab(a.pts, 3, '#ffd000') })
  return b.geometry()
}

// ---------- land and sea ----------
const toPx = /* glsl */ `vec2 toPx(vec2 g){ return vec2(882.0,868.0) + (g.x*vec2(0.87,0.493) + g.y*vec2(-0.884,0.467)) / ${S.toFixed(2)}; }`
const worldVert = 'varying vec2 vP; ' + toPx + ' void main(){ vec4 w = modelMatrix*vec4(position,1.0); vP = toPx(w.xz); gl_Position = projectionMatrix*viewMatrix*w; }'
const landFrag = /* glsl */ `varying vec2 vP; void main(){ float t = smoothstep(0.0, 1.25, length((vP-vec2(1010.0,760.0))/vec2(1000.0,1500.0))); gl_FragColor = vec4(mix(vec3(0.515,0.14,0.478), vec3(0.345,0.225,0.55), t), 1.0); }`
const seaFrag = /* glsl */ `uniform float uTime; varying vec2 vP;
  float line(float v, float w){ float f = abs(fract(v)-0.5); return smoothstep(w, 0.0, f); }
  void main(){
    float d = vP.x*0.49 + vP.y*0.87; // distance from the open sea towards the shore
    vec3 c = mix(vec3(0.20,0.27,0.93), vec3(0.45,0.55,0.95), smoothstep(40.0, 430.0, d + 24.0*sin(vP.x*0.012)));
    float w = d + 20.0*sin(vP.x*0.014 - vP.y*0.006 + uTime*0.25) + 9.0*sin(vP.x*0.037 + uTime*0.4);
    float gate = smoothstep(0.1, 0.7, sin(vP.x*0.016 - vP.y*0.021 + floor(w/46.0)*2.1));
    c = mix(c, vec3(0.62,0.72,1.0), line(w/46.0, 0.035)*gate*0.75);
    gl_FragColor = vec4(c, 1.0);
  }`

function Land() {
  const uniforms = useMemo(() => ({ uTime: { value: 0 } }), [])
  useFrame((_, dt) => { uniforms.uTime.value += dt })
  const [land, sand, light] = useMemo(() => {
    const far: P[] = [[6000, -2600], [6000, 6000], [-4000, 6000], [-4000, 2700]], a = new Builder(), b = new Builder(), c = new Builder()
    a.flat([...L.COAST, ...far], '#fff', 0); b.flat([...L.SHORE, [2700, -900], ...[...L.COAST].reverse()], '#d9b987', -0.2)
    L.LIGHT_AREAS.forEach((p) => c.flat(p, '#ffffff', 0.12))
    return [a.geometry(), b.geometry(), c.geometry()]
  }, [])
  return (
    <group>
      <mesh rotation-x={-Math.PI / 2} position={[-900, -0.8, -900]} raycast={() => null}><planeGeometry args={[7000, 7000]} /><shaderMaterial vertexShader={worldVert} fragmentShader={seaFrag} uniforms={uniforms} /></mesh>
      <mesh geometry={sand} raycast={() => null}><meshBasicMaterial vertexColors side={THREE.DoubleSide} /></mesh>
      <mesh geometry={land} raycast={() => null}><shaderMaterial vertexShader={worldVert} fragmentShader={landFrag} side={THREE.DoubleSide} /></mesh>
      <mesh geometry={light} raycast={() => null}><meshBasicMaterial color="#c9a2d6" transparent opacity={0.36} depthWrite={false} side={THREE.DoubleSide} /></mesh>
    </group>
  )
}

// ---------- lettering and symbols ----------
function groundQuad([x, y]: P, len: number, h: number, axis: 'x' | 'z' | 'bus', lift: number) {
  // reading direction and "up" of the letters, in map px
  const d: P = axis === 'x' ? [0.87, 0.493] : axis === 'z' ? [0.884, -0.467] : [0.36, 0.93], u: P = axis === 'x' ? [0.884, -0.467] : axis === 'z' ? [-0.87, -0.493] : [0.93, -0.12]
  const c = (a: number, b: number) => { const [gx, gz] = iso([x + (d[0] * a * len + u[0] * b * h) / 2, y + (d[1] * a * len + u[1] * b * h) / 2]); return [gx, lift, gz] }
  const g = new THREE.BufferGeometry()
  g.setAttribute('position', new THREE.Float32BufferAttribute([...c(-1, -1), ...c(1, -1), ...c(1, 1), ...c(-1, 1)], 3))
  g.setAttribute('uv', new THREE.Float32BufferAttribute([0, 0, 1, 0, 1, 1, 0, 1], 2)); g.setIndex([0, 1, 2, 0, 2, 3])
  return g
}
function Lettering() {
  const items = useMemo(() => [
    ...L.TEXTS.map(([t, x, y, len, h, a, c]) => ({ geo: groundQuad([x, y], len, h, a, 1.1), map: textTexture(t, len / h, c ?? '#fff') })),
    ...L.FAST_LANE.map(([x, y, len, a]) => ({ geo: groundQuad([x, y], len, 14, a, 1.1), map: textTexture('FAST LANE ACCES', len / 14, '#d8232f', '#e6cf1f') })),
    { geo: groundQuad([1289, 822 + 13], 92, 13, 'z', hm(13) + 0.3), map: textTexture('VIP PLATFORM', 7, '#fff') },
  ], [])
  return <>{items.map((i, k) => <mesh key={k} geometry={i.geo} raycast={() => null}><meshBasicMaterial map={i.map} transparent depthWrite={false} side={THREE.DoubleSide} /></mesh>)}</>
}

const boardVert = 'attribute vec2 off; varying vec2 vUv; void main(){ vUv = uv; vec4 p = modelViewMatrix*vec4(position,1.0); p.xy += off; gl_Position = projectionMatrix*p; }'
const boardFrag = 'uniform sampler2D map; varying vec2 vUv; void main(){ vec4 c = texture2D(map, vUv); if (c.a < 0.04) discard; gl_FragColor = c; \n#include <colorspace_fragment>\n }'
/** Camera-facing sign: [ground x, y, height of the centre, width, height (px), atlas rectangle]. */
type Board = [number, number, number, number, number, number[]]
function Boards({ items, map, over }: { items: Board[]; map: THREE.Texture; over: boolean }) {
  const geo = useMemo(() => {
    const pos: number[] = [], off: number[] = [], uv: number[] = [], idx: number[] = []
    items.forEach(([x, y, h, w, t, [u0, v0, u1, v1]], i) => {
      const [gx, gz] = iso([x, y])
      for (const [a, b] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) { pos.push(gx, hm(h), gz); off.push((a * w) / 2 / PX, (b * t) / 2 / PX); uv.push(a < 0 ? u0 : u1, b < 0 ? v0 : v1) }
      idx.push(i * 4, i * 4 + 1, i * 4 + 2, i * 4, i * 4 + 2, i * 4 + 3)
    })
    const g = new THREE.BufferGeometry()
    g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute('off', new THREE.Float32BufferAttribute(off, 2)); g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2)); g.setIndex(idx)
    return g
  }, [items])
  const uniforms = useMemo(() => ({ map: { value: map } }), [map])
  return <mesh geometry={geo} renderOrder={over ? 5 : 2} frustumCulled={false} raycast={() => null}><shaderMaterial vertexShader={boardVert} fragmentShader={boardFrag} uniforms={uniforms} transparent depthTest={!over} depthWrite={false} /></mesh>
}
function Symbols({ title }: { title: boolean }) {
  const { map, badges, boards, gate, corner } = useMemo(() => {
    const numbered = POIS.filter((p) => p.num !== undefined)
    const keys = [...new Set([...numbered.map((p) => `${p.category}:${p.num}`), ...L.SYMBOLS.map((s) => s[0]), ...L.LOGOS.map((l) => l[0]), ...L.SIGNS.map((s) => s[0]), 'walker'])]
    const atlas = symbolAtlas(keys)
    // a symbol hovers over its spot; pushing the ground point down by the same amount keeps it on its map pixel
    const hover = (x: number, y: number, d: number, k: string): Board => [x, y + 14, 14, d, d, atlas.uv[k]]
    return {
      map: atlas.map,
      gate: [[833, 330, 30, 84, 63, [0, 0, 1, 1]]] as Board[], corner: [[1510, 440, 220, 420, 446, [0, 0, 1, 1]]] as Board[],
      boards: [...L.SIGNS.map(([k, x, y]): Board => [x, y, 34, 27, 27, atlas.uv[k]]), ...L.WALKERS.map(([x, y]): Board => [x, y + 21, 21, 44, 44, atlas.uv.walker])],
      badges: [...L.LOGOS.map(([k, x, y, d]) => hover(x, y, d, k)), ...L.SYMBOLS.map(([k, x, y]) => hover(x, y, 21, k)), ...numbered.map((p) => hover(p.px[0], p.px[1], 21, `${p.category}:${p.num}`))],
    }
  }, [])
  const [gateLogo, titleMap] = useMemo(() => [wordmark(false), wordmark(true)], [])
  return (
    <>
      <Boards items={boards} map={map} over={false} /><Boards items={badges} map={map} over />
      <Boards items={gate} map={gateLogo} over={false} />
      {title && <Boards items={corner} map={titleMap} over />}
    </>
  )
}

// ---------- moving parts ----------
function Ferris() {
  const wheel = useRef<THREE.Group>(null)
  useFrame((_, dt) => { if (wheel.current) wheel.current.rotation.z += dt * 0.12 })
  const [x, z] = iso([795, 978]), R = hm(33), mat = <meshBasicMaterial color="#e3d3f2" />
  return (
    <group position={[x, hm(44), z]}>
      <group ref={wheel}>
        {[-3, 3].map((o) => <mesh key={o} position-z={o}><torusGeometry args={[R, 0.4, 5, 40]} />{mat}</mesh>)}
        {Array.from({ length: 8 }, (_, i) => <mesh key={i} rotation-z={(i * Math.PI) / 8}><boxGeometry args={[R * 2, 0.25, 0.25]} />{mat}</mesh>)}
        {Array.from({ length: 10 }, (_, i) => <mesh key={i} position={[Math.cos((i * Math.PI) / 5) * R, Math.sin((i * Math.PI) / 5) * R, 0]}><boxGeometry args={[2.6, 2.6, 4]} />{mat}</mesh>)}
      </group>
      {[-4, 4].map((o) => [-1, 1].map((s) => <mesh key={`${o}${s}`} position={[s * 4, -hm(22), o]} rotation-z={s * 0.33}><boxGeometry args={[0.7, hm(47), 0.7]} /><meshBasicMaterial color="#7a3f96" /></mesh>))}
    </group>
  )
}
function Rotor() {
  const r = useRef<THREE.Mesh>(null)
  useFrame((_, dt) => { if (r.current) r.current.rotation.y += dt * 9 })
  const [x, z] = iso([1318, 1312])
  return <group position={[x, hm(37), z]}><mesh rotation-x={-Math.PI / 2}><circleGeometry args={[38 / PX, 36]} /><meshBasicMaterial color="#e6c6ee" transparent opacity={0.28} depthWrite={false} side={THREE.DoubleSide} /></mesh><mesh ref={r}><boxGeometry args={[72 / PX, 0.2, 0.8]} /><meshBasicMaterial color="#e9dff0" /></mesh></group>
}
const beamFrag = 'uniform vec3 c; varying vec2 vUv; void main(){ float s = 1.0-abs(vUv.x-0.5)*2.0; gl_FragColor = vec4(c, (1.0-vUv.y)*(1.0-vUv.y)*s*0.85); }'
/** Stage light: [ground px it starts from, start height px, lean on screen (rad), length px, width px, colour]. */
const BEAMS: [number, number, number, number, number, number, string][] = [
  [1216, 598, 44, -0.1, 170, 26, '#5a4bff'], [1229, 606, 46, 0.03, 190, 22, '#f02df0'], [1278, 636, 58, -0.12, 180, 26, '#f02df0'], [1290, 642, 58, 0.1, 190, 24, '#f02df0'], [1396, 690, 48, 0.02, 180, 24, '#f02df0'], [1404, 700, 46, 0.5, 190, 26, '#f02df0'], [1444, 722, 42, 0.95, 190, 24, '#f02df0'], [1448, 728, 40, 1.22, 220, 30, '#4a5cff'],
  [752, 586, 26, -1.35, 70, 46, '#7a5cff'], [826, 566, 34, 0.1, 70, 34, '#b44dff'], [748, 628, 14, -1.6, 70, 40, '#e24cf8'],
]
function Beams() {
  const refs = useRef<(THREE.Group | null)[]>([])
  useFrame(({ camera, clock }) => refs.current.forEach((g, i) => { if (!g) return; g.quaternion.copy(camera.quaternion); g.rotateZ(-BEAMS[i][3] - Math.sin(clock.elapsedTime * 0.5 + i * 1.7) * 0.05) }))
  return <>{BEAMS.map(([x, y, h, , len, w, c], i) => {
    const [gx, gz] = iso([x, y]), L0 = len / PX
    return <group key={i} ref={(g) => { refs.current[i] = g }} position={[gx, hm(h), gz]}><mesh position-y={L0 / 2} raycast={() => null} renderOrder={3}><planeGeometry args={[w / PX, L0]} /><shaderMaterial vertexShader="varying vec2 vUv; void main(){ vUv=uv; vec3 p=position; p.x*=0.35+uv.y*0.9; gl_Position=projectionMatrix*modelViewMatrix*vec4(p,1.0); }" fragmentShader={beamFrag} uniforms={{ c: { value: new THREE.Color(c).convertLinearToSRGB() } }} transparent depthWrite={false} blending={THREE.AdditiveBlending} side={THREE.DoubleSide} /></mesh></group>
  })}</>
}

/** Symbols show through buildings, as on the paper map; walking among them they are hidden. `title`: the map's corner wordmark. */
export function FestivalMap({ walking = false, title = false }: { walking?: boolean; title?: boolean }) {
  const [fonts, setFonts] = useState(false)
  useEffect(() => { void loadFonts().then(() => setFonts(true)) }, [])
  const [ground, structures] = useMemo(() => [buildGround(), buildStructures()], [])
  return (
    <group>
      <Land />
      <mesh geometry={ground} raycast={() => null}><meshBasicMaterial vertexColors side={THREE.DoubleSide} /></mesh>
      <mesh geometry={structures} raycast={() => null}><meshBasicMaterial vertexColors side={THREE.DoubleSide} /></mesh>
      <Ferris /><Rotor /><Beams />
      {fonts && <><Lettering />{!walking && <Symbols title={title} />}</>}
    </group>
  )
}
