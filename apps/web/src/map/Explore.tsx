// Venue exploration: points of interest, walking routes, first-person walk, cinematic tour and a minimap.
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useFrame, useThree } from '@react-three/fiber'
import { Html, Line, PointerLockControls } from '@react-three/drei'
import type { CameraControls } from '@react-three/drei'
import * as THREE from 'three'
import { X } from 'lucide-react'
import { CATEGORY, POIS, type Poi, type PoiCategory } from '../data/pois'
import { blocked } from '../data/solids'
import type { Route } from '../data/nav'
import { ZONES, iso } from '../data/venue'
import { flyTo } from './camera'

type P = [number, number]
export type CamMode = 'drone' | 'map' | 'walk' | 'tour'
/** Live camera pose, written every frame inside the canvas and read by the minimap outside it. */
export const probe = { x: 0, z: 0, dx: 0, dz: -1 }

export function CamProbe() {
  const v = useMemo(() => new THREE.Vector3(), [])
  useFrame(({ camera }) => {
    camera.getWorldDirection(v)
    const len = Math.hypot(v.x, v.z) || 1
    probe.x = camera.position.x; probe.z = camera.position.z; probe.dx = v.x / len; probe.dz = v.z / len
  })
  return null
}

/** Above the map's number badge, which hovers 14 px over a ground point 14 px below its pixel (see Scenery). */
const lift = (p: Poi): [number, number, number] => { const [x, z] = iso([p.px[0], p.px[1] + 14]); return [x, 17, z] }

/** Click targets on the map's own symbols; `marked` also shows them as coloured pins (search results). */
export function PoiPins({ pois, marked, selected, onSelect }: { pois: Poi[]; marked: boolean; selected: Poi | undefined; onSelect: (id: string) => void }) {
  const ref = useRef<THREE.InstancedMesh>(null)
  const [hover, setHover] = useState<number | null>(null)
  const geo = useMemo(() => { const g = new THREE.SphereGeometry(5, 12, 8); g.translate(0, 7.4, 0); return g }, [])
  useLayoutEffect(() => {
    const m = ref.current!, o = new THREE.Object3D(), c = new THREE.Color()
    pois.forEach((p, i) => {
      const [x, , z] = lift(p); o.position.set(x, 0, z); o.scale.setScalar(p.id === selected?.id ? 1.6 : 1); o.updateMatrix()
      m.setMatrixAt(i, o.matrix); m.setColorAt(i, c.set(CATEGORY[p.category].color))
    })
    m.instanceMatrix.needsUpdate = true
    if (m.instanceColor) m.instanceColor.needsUpdate = true
  }, [pois, selected])
  const tip = hover !== null ? pois[hover] : undefined
  return (
    <group>
      <instancedMesh key={pois.length} ref={ref} args={[geo, undefined, pois.length]}
        onClick={(e) => { e.stopPropagation(); if (e.instanceId !== undefined) onSelect(pois[e.instanceId].id) }}
        onPointerMove={(e) => { e.stopPropagation(); setHover(e.instanceId ?? null); document.body.style.cursor = 'pointer' }}
        onPointerOut={() => { setHover(null); document.body.style.cursor = '' }}>
        <meshBasicMaterial transparent opacity={marked ? 0.55 : 0} depthWrite={false} />
      </instancedMesh>
      {[selected, tip].filter((p): p is Poi => !!p).map((p, i) => (
        <Html key={`${p.id}-${i}`} position={lift(p)} center zIndexRange={[6, 0]} style={{ pointerEvents: 'none' }}>
          <span className="poi-tag" style={{ '--c': CATEGORY[p.category].color } as React.CSSProperties}>
            {p.num !== undefined && <b>{p.num}</b>}{p.name}
          </span>
        </Html>
      ))}
    </group>
  )
}

export const RouteLine = ({ r }: { r: Route }) => (
  <Line points={r.points.map(([x, z]) => [x, 1.4, z] as [number, number, number])} color="#00ff00" lineWidth={4} raycast={() => null} />
)

const EYE = 1.7
/** First-person walk at eye height. WASD/arrows move, Shift runs, the mouse looks around while the pointer is locked. */
export function Walker({ start }: { start: P }) {
  const { camera } = useThree()
  const keys = useRef(new Set<string>())
  const tmp = useMemo(() => ({ f: new THREE.Vector3() }), [])
  useEffect(() => {
    const cam = camera as THREE.PerspectiveCamera
    const near = cam.near
    // step off any structure the start point sits in
    let [x, z] = start
    for (let i = 0; blocked(x, z) && i < 200; i++) z += 1
    const fov = cam.fov
    cam.position.set(x, EYE, z); cam.near = 0.1; cam.fov = 65; cam.updateProjectionMatrix()
    cam.lookAt(x + 10, EYE, z - 10)
    const typing = (e: KeyboardEvent) => e.target instanceof HTMLInputElement || e.target instanceof HTMLSelectElement
    const down = (e: KeyboardEvent) => { if (!typing(e)) keys.current.add(e.code) }
    const up = (e: KeyboardEvent) => keys.current.delete(e.code)
    window.addEventListener('keydown', down); window.addEventListener('keyup', up)
    return () => { window.removeEventListener('keydown', down); window.removeEventListener('keyup', up); cam.near = near; cam.fov = fov; cam.updateProjectionMatrix() }
  }, [camera, start])
  useFrame((_, dt) => {
    const k = keys.current
    const fwd = (k.has('KeyW') || k.has('ArrowUp') ? 1 : 0) - (k.has('KeyS') || k.has('ArrowDown') ? 1 : 0)
    const side = (k.has('KeyD') || k.has('ArrowRight') ? 1 : 0) - (k.has('KeyA') || k.has('ArrowLeft') ? 1 : 0)
    if (!fwd && !side) return
    const step = (k.has('ShiftLeft') || k.has('ShiftRight') ? 7 : 1.6) * Math.min(dt, 0.1)
    camera.getWorldDirection(tmp.f); tmp.f.y = 0; tmp.f.normalize()
    const mx = (tmp.f.x * fwd - tmp.f.z * side) * step, mz = (tmp.f.z * fwd + tmp.f.x * side) * step
    const p = camera.position
    // axis by axis, so walls let you slide along them
    if (!blocked(p.x + mx, p.z) && p.x + mx > -495) p.x += mx
    if (!blocked(p.x, p.z + mz)) p.z += mz
    p.y = EYE
  })
  return <PointerLockControls />
}

const TOUR = ['Main Stage', 'VIP platform', 'Essence Stage', 'Tram Stage', 'Ferris wheel', 'Check-in · beach', 'Camping', 'Bus station']
  .map((n) => POIS.find((p) => p.name === n)!)
/** Flies between the major places until the mode changes. */
export function Tour({ controls }: { controls: React.RefObject<CameraControls | null> }) {
  useEffect(() => {
    let i = 0
    const go = () => { const p = TOUR[i++ % TOUR.length]; flyTo(controls.current, p.x, p.z, 190, i * 0.5) }
    const t0 = setTimeout(go, 50), t = setInterval(go, 7000)
    return () => { clearTimeout(t0); clearInterval(t) }
  }, [controls])
  return null
}

// minimap frame in ground metres
const B = (() => {
  const xs = [...POIS.map((p) => p.x), ...ZONES.flatMap((z) => z.poly.map((q) => q[0])), -520]
  const zs = [...POIS.map((p) => p.z), ...ZONES.flatMap((z) => z.poly.map((q) => q[1]))]
  return { x: Math.min(...xs) - 30, z: Math.min(...zs) - 30, w: Math.max(...xs) - Math.min(...xs) + 60, h: Math.max(...zs) - Math.min(...zs) + 60 }
})()

export function Minimap({ r, selected, onPick }: { r: Route | null; selected: Poi | undefined; onPick: (x: number, z: number) => void }) {
  const me = useRef<SVGGElement>(null)
  useEffect(() => {
    let raf = 0
    const tick = () => {
      const a = (Math.atan2(probe.dz, probe.dx) * 180) / Math.PI
      me.current?.setAttribute('transform', `translate(${probe.x} ${probe.z}) rotate(${a})`)
      raf = requestAnimationFrame(tick)
    }
    tick()
    return () => cancelAnimationFrame(raf)
  }, [])
  const s = B.w / 170 // one screen pixel in metres
  return (
    <svg className="minimap" viewBox={`${B.x} ${B.z} ${B.w} ${B.h}`} role="img" aria-label="Minimap. Click to move the camera there."
      onClick={(e) => { const b = e.currentTarget.getBoundingClientRect(); onPick(B.x + ((e.clientX - b.left) / b.width) * B.w, B.z + ((e.clientY - b.top) / b.height) * B.h) }}>
      <rect x={B.x} y={B.z} width={-500 - B.x} height={B.h} fill="#3d5bd9" />
      <rect x={-500} y={B.z} width={60} height={B.h} fill="#e2b86c" />
      {ZONES.map((z) => <polygon key={z.id} points={z.poly.map((q) => q.join(',')).join(' ')} fill="#ffffff22" stroke="#ffffff55" strokeWidth={s} />)}
      {POIS.map((p) => <circle key={p.id} cx={p.x} cy={p.z} r={s * 1.4} fill={CATEGORY[p.category].color} opacity={0.7} />)}
      {r && <polyline points={r.points.map((q) => q.join(',')).join(' ')} fill="none" stroke="#00ff00" strokeWidth={s * 2.5} />}
      {selected && <circle cx={selected.x} cy={selected.z} r={s * 4} fill="none" stroke="#fff" strokeWidth={s * 1.5} />}
      <g ref={me}><path d={`M ${s * 9} 0 L ${-s * 4} ${s * 5} L ${-s * 4} ${-s * 5} Z`} fill="#00ff00" stroke="#000" strokeWidth={s} /></g>
    </svg>
  )
}

const ORDER = Object.keys(CATEGORY) as PoiCategory[]
const FROM = POIS.filter((p) => p.category === 'access')

export function ExplorePanel(props: {
  query: string; setQuery: (q: string) => void
  cats: Set<PoiCategory>; toggleCat: (c: PoiCategory) => void
  results: Poi[]; selected: Poi | undefined; onSelect: (id: string | null) => void
  fromId: string; setFromId: (id: string) => void; r: Route | null
  onFly: (p: Poi) => void; onWalk: (p: Poi) => void; canWalk: boolean; onClose: () => void
}) {
  const { query, setQuery, cats, toggleCat, results, selected, onSelect, fromId, setFromId, r, onFly, onWalk, canWalk, onClose } = props
  const [showCats, setShowCats] = useState(cats.size > 0)
  return (
    <div className="sheet explore" role="dialog" aria-label="Find a place">
      <header className="sheet-head"><h2>Find a place</h2><button className="icon-btn" onClick={onClose} aria-label="Close"><X size={16} /></button></header>
      <input className="explore-search" type="search" value={query} onChange={(e) => setQuery(e.target.value)}
        placeholder="Search stages, food, facilities, #number" aria-label="Search places" />
      <button className="link" onClick={() => setShowCats((v) => !v)} aria-expanded={showCats}>{showCats ? 'Hide categories' : `Categories${cats.size ? ` (${cats.size})` : ''}`}</button>
      {showCats && <div className="chips explore-cats" role="group" aria-label="Filter places by category">
        {ORDER.map((c) => (
          <button key={c} className={`chip${cats.has(c) ? ' is-on' : ''}`} aria-pressed={cats.has(c)} onClick={() => toggleCat(c)}>
            <i className="sev-dot" style={{ background: CATEGORY[c].color }} />{CATEGORY[c].label}
          </button>
        ))}
      </div>}
      {selected ? (
        <div className="poi-card">
          <button className="poi-back" onClick={() => onSelect(null)}>← {results.length} places</button>
          <h3>{selected.name}</h3>
          <p className="poi-meta">{selected.num !== undefined ? `#${selected.num} · ` : ''}{CATEGORY[selected.category].label}</p>
          <p>{CATEGORY[selected.category].about} <span className="hint">Position from the official map, ±10 m. Step-free routes not verified.</span></p>
          <label className="poi-from">Walk from
            <select value={fromId} onChange={(e) => setFromId(e.target.value)}>
              {FROM.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </label>
          {r && <p className="poi-route"><b>{Math.round(r.metres)} m</b> · about {Math.max(1, Math.round(r.minutes))} min on foot at 1.3 m/s, along the walkways</p>}
          <div className="poi-actions">
            <button className="btn" onClick={() => onFly(selected)}>Fly to</button>
            {canWalk && <button className="btn" onClick={() => onWalk(selected)}>Walk from here</button>}
          </div>
        </div>
      ) : (
        <ul className="explore-list" aria-label="Places">
          {results.slice(0, 60).map((p) => (
            <li key={p.id}><button onClick={() => onSelect(p.id)}>
              <i className="sev-dot" style={{ background: CATEGORY[p.category].color }} />
              <span>{p.name}</span>{p.num !== undefined && <em>#{p.num}</em>}
            </button></li>
          ))}
          {!results.length && <li className="hint">No place matches “{query}”.</li>}
        </ul>
      )}
    </div>
  )
}
