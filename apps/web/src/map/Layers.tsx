import { useMemo, useRef, useState } from 'react'
import { useFrame } from '@react-three/fiber'
import { Edges, Html, Line } from '@react-three/drei'
import * as THREE from 'three'
import { MESH_LINKS, MESH_NODES, ZONES } from '../data/venue'
import { shapeOf } from './Scenery'
import { C, PRIORITY_COLOR, STAFF_COLOR } from '../theme'
import { isOpen, isStale, posOf, rankCandidates, useStore, visibleIncidents } from '../store'
import type { Incident, Priority } from '../types'

/** While a report is being pinned, the next click on the ground places the pin; the pin stays visible until the form closes. */
export function ReportPin() {
  const { s, d } = useStore()
  return (
    <>
      {s.pinning && (
        <mesh rotation-x={-Math.PI / 2} position-y={8}
          onClick={(e) => { e.stopPropagation(); document.body.style.cursor = ''; d({ type: 'pin', active: false, at: [e.point.x, e.point.z] }) }}
          onPointerMove={() => { document.body.style.cursor = 'crosshair' }} onPointerOut={() => { document.body.style.cursor = '' }}>
          <planeGeometry args={[6000, 6000]} />
          <meshBasicMaterial transparent opacity={0} depthWrite={false} />
        </mesh>
      )}
      {s.pin && <Html position={[s.pin[0], 0, s.pin[1]]} zIndexRange={[12, 0]} style={{ pointerEvents: 'none' }}><span className="report-pin" aria-label="Reported location" /></Html>}
    </>
  )
}

// One slab per zone: height and colour step with forecast occupancy (free / moderate / high). Unknown stays grey.
const levelColor = (r: number) => (r > 0.8 ? C.red : r > 0.5 ? C.gold : C.green)

function ZoneSlab({ zone: z }: { zone: (typeof ZONES)[number] }) {
  const { s, d } = useStore()
  const [hover, setHover] = useState(false)
  const f = s.crowd.find((c) => c.zone_id === z.id)
  const unknown = !f || f.estimated_count === null || f.quality !== 'known'
  const ratio = unknown ? 0 : f.estimated_count! / f.capacity
  const showCrowd = s.layers.includes('crowd')
  const h = showCrowd && !unknown ? 0.5 + ratio * 5 : 0.5
  const geo = useMemo(() => new THREE.ExtrudeGeometry(shapeOf(z.poly), { depth: 1, bevelEnabled: false }), [z.poly])
  const sel = s.selectedZone === z.id
  const hot = hover || sel
  const color = !showCrowd ? '#3a2a50' : unknown ? C.unknown : levelColor(ratio)
  return (
    <group>
      <mesh geometry={geo} rotation-x={-Math.PI / 2} scale={[1, 1, h]} position-y={1}
        onPointerOver={(e) => { e.stopPropagation(); setHover(true); document.body.style.cursor = 'pointer' }}
        onPointerOut={() => { setHover(false); document.body.style.cursor = '' }}
        onClick={(e) => { e.stopPropagation(); d({ type: 'select_zone', id: sel ? null : z.id }) }}
      >
        <meshBasicMaterial color={color} transparent opacity={hot ? 0.35 : showCrowd ? 0.16 : 0} depthWrite={false} />
        <Edges color={hot ? C.white : color} transparent opacity={hot ? 1 : showCrowd ? 0.85 : 0} />
      </mesh>
      <Html position={[z.x, h + 4, z.z]} center zIndexRange={[10, 0]} style={{ pointerEvents: 'none' }}>
        <div hidden={!showCrowd && !hot} className={`zone-tag${hot ? ' is-hot' : ''}${unknown ? ' is-unknown' : ratio > 0.8 ? ' is-high' : ''}`}>
          <b>{z.short}</b>
          {showCrowd && <span>{unknown ? '?' : `${Math.round(ratio * 100)}%`}</span>}
        </div>
      </Html>
    </group>
  )
}

export function CrowdZones() {
  return <group>{ZONES.map((z) => <ZoneSlab key={z.id} zone={z} />)}</group>
}

const SIZE: Record<Priority, number> = { critical: 1.6, urgent: 1.25, normal: 1, low: 0.8 }

function Beacon({ inc, selected }: { inc: Incident; selected: boolean }) {
  const { d } = useStore()
  const ring = useRef<THREE.Mesh>(null)
  const [x, z] = posOf(inc.location)
  const open = isOpen(inc)
  const color = open ? PRIORITY_COLOR[inc.priority] : C.unknown
  const k = 1.4 * SIZE[inc.priority] * (selected ? 1.25 : 1)
  const speed = inc.priority === 'critical' ? 1.4 : 0.7
  useFrame(({ clock }) => {
    const t = (clock.elapsedTime * speed) % 1
    const r = ring.current
    if (!r || !open) return
    r.scale.setScalar(1 + t * 3)
    ;(r.material as THREE.MeshBasicMaterial).opacity = (1 - t) * 0.7
  })
  return (
    <group position={[x, 0, z]} scale={k}
      onClick={(e) => { e.stopPropagation(); d({ type: 'select_incident', id: inc.id }) }}
      onPointerOver={() => (document.body.style.cursor = 'pointer')}
      onPointerOut={() => (document.body.style.cursor = '')}
    >
      {open && <>
        <mesh ref={ring} rotation-x={-Math.PI / 2} position-y={0.5} raycast={() => null}>
          <ringGeometry args={[3, 3.6, 48]} /><meshBasicMaterial color={color} transparent toneMapped={false} />
        </mesh>
        {(inc.priority === 'critical' || inc.priority === 'urgent') && (
          <mesh position-y={15} raycast={() => null}>
            <cylinderGeometry args={[0.3, 0.8, 30, 12, 1, true]} />
            <meshBasicMaterial color={color} transparent opacity={0.3} blending={THREE.AdditiveBlending} depthWrite={false} />
          </mesh>
        )}
      </>}
      {/* hit target + head: diamond reads differently from staff chevrons */}
      <mesh position-y={6} rotation-y={Math.PI / 4}>
        <octahedronGeometry args={[2.6]} />
        <meshStandardMaterial color={color} emissive={color} emissiveIntensity={open ? 1.2 : 0.2} toneMapped={false} wireframe={!open} />
      </mesh>
      {/* always mounted: conditionally unmounting drei Html races React 19's root unmount */}
      <Html position={[0, 16, 0]} center zIndexRange={[20, 10]} style={{ pointerEvents: 'none' }}>
        <div className="beacon-tag" hidden={!selected} style={{ ['--c' as string]: color }}>{inc.category.replace('_', ' ')} · {inc.priority}</div>
      </Html>
    </group>
  )
}

export function Incidents() {
  const { s } = useStore()
  if (!s.layers.includes('incidents')) return null
  return <>{visibleIncidents(s).filter((i) => i.status !== 'cancelled').map((i) => <Beacon key={i.id} inc={i} selected={s.selectedIncident === i.id} />)}</>
}

export function StaffMarkers() {
  const { s } = useStore()
  const [hover, setHover] = useState<string | null>(null)
  if (!s.layers.includes('staff')) return null
  return (
    <>
      {s.staff.filter((p) => p.status !== 'off_duty').map((p) => {
        const [x, z] = posOf(p.location)
        const stale = p.status === 'offline_unknown' || isStale(p, s.now)
        const color = stale ? C.unknown : STAFF_COLOR[p.status]
        const mins = Math.round((s.now - Date.parse(p.location.observed_at)) / 60_000)
        return (
          <group key={p.id} position={[x, 0, z]} scale={2.6}
            onPointerOver={(e) => { e.stopPropagation(); setHover(p.id) }} onPointerOut={() => setHover(null)}>
            <mesh position-y={3}>
              <coneGeometry args={[1.4, 4, 3]} />
              <meshStandardMaterial color={color} emissive={color} emissiveIntensity={stale ? 0 : 0.8} transparent opacity={stale ? 0.5 : 1} toneMapped={false} />
            </mesh>
            {stale && (
              <mesh rotation-x={-Math.PI / 2} position-y={0.4} raycast={() => null}>
                <ringGeometry args={[((p.location.accuracy_m ?? 20) * 0.9) / 2.6, (p.location.accuracy_m ?? 20) / 2.6, 40]} />
                <meshBasicMaterial color={C.unknown} transparent opacity={0.25} />
              </mesh>
            )}
            {(
              <Html position={[0, 9, 0]} center style={{ pointerEvents: 'none' }}>
                <div className="staff-tag" hidden={hover !== p.id}>
                  <b>{p.display_name}</b>
                  <span>{stale ? `last seen ${mins} min ago · ±${p.location.accuracy_m} m` : `${p.status} · ±${p.location.accuracy_m} m`}</span>
                </div>
              </Html>
            )}
          </group>
        )
      })}
    </>
  )
}

const node = (id: string) => MESH_NODES.find((n) => n.id === id)!

export function Mesh() {
  const { s } = useStore()
  const packets = useRef<THREE.InstancedMesh>(null)
  const lost = s.network === 'hub_lost'
  const curves = useMemo(() => MESH_LINKS.map(([a, b]) => {
    const A = node(a), B = node(b)
    const mid = new THREE.Vector3((A.x + B.x) / 2, 22, (A.z + B.z) / 2)
    return new THREE.QuadraticBezierCurve3(new THREE.Vector3(A.x, 8, A.z), mid, new THREE.Vector3(B.x, 8, B.z))
  }), [])
  const dummy = useMemo(() => new THREE.Object3D(), [])
  useFrame(({ clock }) => {
    const m = packets.current
    if (!m) return
    curves.forEach((c, i) => {
      // packets flow towards the hub; when the hub is lost they freeze
      const t = lost ? 0.5 : (clock.elapsedTime * 0.25 + i * 0.37) % 1
      dummy.position.copy(c.getPoint(MESH_LINKS[i][0] === 'hub' ? 1 - t : t))
      dummy.updateMatrix()
      m.setMatrixAt(i, dummy.matrix)
    })
    m.instanceMatrix.needsUpdate = true
  })
  if (!s.layers.includes('mesh')) return null
  return (
    <group>
      {curves.map((c, i) => {
        const touchesHub = MESH_LINKS[i].includes('hub')
        return <Line key={i} points={c.getPoints(24)} color={lost && touchesHub ? C.red : C.magenta} lineWidth={1.2} transparent opacity={lost && touchesHub ? 0.8 : 0.45} dashed={lost && touchesHub} dashSize={3} gapSize={3} />
      })}
      <instancedMesh ref={packets} args={[undefined, undefined, curves.length]}>
        <sphereGeometry args={[1.1, 10, 10]} />
        <meshBasicMaterial color={lost ? C.unknown : C.magenta} toneMapped={false} />
      </instancedMesh>
      {MESH_NODES.map((n) => (
        <mesh key={n.id} position={[n.x, 8, n.z]}>
          {n.hub ? <boxGeometry args={[5, 5, 5]} /> : <sphereGeometry args={[1.6, 12, 12]} />}
          <meshStandardMaterial color={n.hub ? (lost ? C.red : C.green) : C.magenta} emissive={n.hub ? (lost ? C.red : C.green) : C.magenta} emissiveIntensity={1.5} toneMapped={false} />
        </mesh>
      ))}
    </group>
  )
}

/** Route from the responder (assigned, or the top proposal) to the selected incident. */
export function DispatchArc() {
  const { s } = useStore()
  const line = useRef<any>(null)
  const inc = s.incidents.find((i) => i.id === s.selectedIncident)
  useFrame((_, dt) => { if (line.current?.material) line.current.material.dashOffset -= dt * 8 })
  if (!inc || !isOpen(inc)) return null
  const assignee = s.staff.find((p) => p.id === inc.assignee_id)
  const who = assignee ?? rankCandidates(inc, s.staff, s.now).candidates[0]?.staff
  if (!who) return null
  const [ax, az] = posOf(who.location)
  const [bx, bz] = posOf(inc.location)
  const len = Math.hypot(bx - ax, bz - az)
  const curve = new THREE.QuadraticBezierCurve3(new THREE.Vector3(ax, 4, az), new THREE.Vector3((ax + bx) / 2, 8 + len * 0.25, (az + bz) / 2), new THREE.Vector3(bx, 6, bz))
  return <Line ref={line} points={curve.getPoints(40)} color={assignee ? C.green : C.magenta} lineWidth={3} dashed dashSize={4} gapSize={2.5} toneMapped={false} />
}
