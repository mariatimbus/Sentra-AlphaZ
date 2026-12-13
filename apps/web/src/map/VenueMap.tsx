import { Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { Canvas } from '@react-three/fiber'
import { CameraControls, OrthographicCamera } from '@react-three/drei'
import { Compass, Ellipsis, Minus, Plus, Search, SlidersHorizontal, X } from 'lucide-react'
import CC from 'camera-controls'
import { FilterPanel, filterCount } from '../ui/Chrome'
import { FestivalMap } from './Scenery'
import { FOV, flyTo, home } from './camera'
import { CamProbe, ExplorePanel, Minimap, PoiPins, RouteLine, Tour, Walker, type CamMode } from './Explore'
import { POIS, poiById, searchPois, type Poi, type PoiCategory } from '../data/pois'
import { route } from '../data/nav'
import { CrowdZones, DispatchArc, Incidents, Mesh, ReportPin, StaffMarkers } from './Layers'
import { posOf, useStore } from '../store'
import { zoneById } from '../data/venue'
import { C } from '../theme'

const ACTION = CC.ACTION

function CameraRig({ controls }: { controls: React.RefObject<CameraControls | null> }) {
  const { s } = useStore()
  const inc = s.incidents.find((i) => i.id === s.selectedIncident)
  const target = inc ? posOf(inc.location) : null
  const zone = zoneById(s.selectedZone)
  const key = inc ? `${inc.id}` : zone ? zone.id : ''
  const first = useRef(true)
  useEffect(() => {
    const c = controls.current
    if (!c || first.current) { first.current = false; return } // open on the overview, fly only on user selection
    const p = zone && !inc ? [zone.x, zone.z] : target
    if (!p) return
    flyTo(c, p[0], p[1], 170)
    // re-fly only when the selection changes, not when the responder moves
  }, [key]) // eslint-disable-line react-hooks/exhaustive-deps
  return null
}

export function VenueMap({ active = true, badge }: { active?: boolean; badge?: string }) {
  const controls = useRef<CameraControls>(null)
  const wrap = useRef<HTMLDivElement>(null)
  const { s, d } = useStore()
  const [legend, setLegend] = useState(false)
  const [panel, setPanel] = useState<'explore' | 'filters' | 'more' | null>(null)
  useEffect(() => { const f = () => { setPanel(null); setLegend(false) }; window.addEventListener('sentra:close-panels', f); return () => window.removeEventListener('sentra:close-panels', f) }, [])
  const touch = useMemo(() => matchMedia('(pointer: coarse)').matches, [])
  const [mode, setMode] = useState<CamMode>('drone')
  const [walkStart, setWalkStart] = useState<[number, number]>(() => { const e = POIS.find((p) => p.name === 'Beach Please entrance')!; return [e.x, e.z] })
  const [refMap, setRefMap] = useState(false)
  const [full, setFull] = useState(false)
  useEffect(() => { const f = () => setFull(!!document.fullscreenElement); document.addEventListener('fullscreenchange', f); return () => document.removeEventListener('fullscreenchange', f) }, [])
  const explore = panel === 'explore', setExplore = (v: boolean) => setPanel(v ? 'explore' : null)
  const [query, setQuery] = useState('')
  const [cats, setCats] = useState<Set<PoiCategory>>(new Set())
  const [poiId, setPoiId] = useState<string | null>(null)
  const [fromId, setFromId] = useState(() => POIS.find((p) => p.name === 'Beach Please entrance')!.id)
  const results = useMemo(() => searchPois(query, cats.size ? cats : undefined), [query, cats])
  const [hint, setHint] = useState(true) // how to move the map, until the first touch
  useEffect(() => { const t = setTimeout(() => setHint(false), 9000); return () => clearTimeout(t) }, [])
  const zoom = (k: number) => { const c = controls.current; if (!c) return; if (mode === 'map') void c.zoomTo(c.camera.zoom * k, true); else void c.dollyTo(c.distance / k, true) }
  const poi = poiById(poiId)
  const from = poiById(fromId)!
  const r = useMemo(() => (poi ? route([from.x, from.z], [poi.x, poi.z]) : null), [poi, from])
  const fly = (p: Poi) => { setMode('drone'); setTimeout(() => flyTo(controls.current, p.x, p.z, 150), 30) }
  const pick = (id: string | null) => { setPoiId(id); const p = poiById(id); if (p && mode !== 'walk') fly(p) }
  useEffect(() => {
    // wait a tick: in map mode the controls are rebuilt for the orthographic camera after this effect
    const t = setTimeout(() => {
      // a map's gestures: drag moves it (along the ground), the wheel/pinch zooms toward the pointer, right-drag or a two-finger twist turns it
      const c = controls.current
      if (c) {
        c.mouseButtons.left = ACTION.TRUCK; c.mouseButtons.right = ACTION.ROTATE; c.mouseButtons.wheel = ACTION.DOLLY
        c.touches.one = ACTION.TOUCH_TRUCK; c.touches.two = mode === 'map' ? ACTION.TOUCH_ZOOM_TRUCK : ACTION.TOUCH_DOLLY_ROTATE
      }
      if (mode === 'drone') home(controls.current, wrap.current, false)
      if (mode === 'map') { void controls.current?.setLookAt(-40, 1200, -19, -40, 0, -20, false); void controls.current?.zoomTo(0.75, false) }
    }, 0)
    return () => clearTimeout(t)
  }, [mode])
  return (
    <div className="map-wrap" ref={wrap} onPointerDown={() => setHint(false)}>
      <Canvas
        flat
        frameloop={active ? 'always' : 'never'}
        dpr={[1, 2]}
        camera={{ position: [4400, 4050, 4400], fov: FOV, near: 120, far: 32000 }}
        onPointerMissed={() => d({ type: 'select_zone', id: null })}
        aria-label="3D map of the Beach Please venue at Nibiru, Costinești"
      >
        <color attach="background" args={['#5a3a8c']} />
        <ambientLight intensity={0.9} />
        <hemisphereLight args={['#ffffff', '#5a2d7a', 0.6]} />
        <directionalLight position={[-300, 500, 200]} intensity={1.2} color="#ffffff" />
        <Suspense fallback={null}><FestivalMap walking={mode === 'walk'} title={full} /></Suspense>
        {mode === 'map' && <OrthographicCamera makeDefault position={[-80, 1200, -81]} zoom={0.4} near={1} far={4000} />}
        <CamProbe />
        {mode !== 'walk' && <PoiPins pois={results} marked={explore && (cats.size > 0 || !!query)} selected={poi} onSelect={(id) => { setExplore(true); pick(id) }} />}
        {r && <RouteLine r={r} />}
        <CrowdZones />
        <ReportPin />
        <Incidents />
        <StaffMarkers />
        <Mesh />
        <DispatchArc />
        {mode === 'walk' ? <Walker start={walkStart} /> : (
          <CameraControls key={mode} ref={controls} makeDefault minDistance={500} maxDistance={14000} minZoom={0.3} maxZoom={12}
            dollyToCursor verticalDragToForward dollySpeed={0.6} truckSpeed={1.4} draggingSmoothTime={0.08}
            smoothTime={mode === 'tour' ? 1.6 : 0.2} maxPolarAngle={mode === 'map' ? 0 : Math.PI / 2.15} />
        )}
        {mode === 'tour' && <Tour controls={controls} />}
        {mode !== 'walk' && <CameraRig controls={controls} />}
      </Canvas>

      {(badge || !s.live) && <div className="map-hud map-hud--tl"><span className="sim-badge" title={badge ? 'Hypothetical scenario, not the live situation' : 'Synthetic demo data'}>{badge ?? 'SIMULATION'}</span></div>}

      {mode !== 'drone' && (
        <button className="mode-pill" onClick={() => setMode('drone')}>
          {{ map: 'Top-down view', walk: 'Walking', tour: 'Guided tour', drone: '' }[mode]}<X size={14} />
        </button>
      )}
      {hint && mode !== 'walk' && mode !== 'tour' && <p className="map-hint">{touch ? 'Drag to move · pinch to zoom · twist with two fingers to turn' : 'Drag to move · scroll to zoom · right-drag to turn'}</p>}
      {mode === 'walk' && <p className="walk-hint">Click the map to look around · WASD to walk · Shift runs · Esc frees the mouse</p>}

      <div className="map-hud map-hud--tr" role="toolbar" aria-label="Map tools">
        <button className="icon-btn map-zoom" onClick={() => zoom(1.5)} title="Zoom in" aria-label="Zoom in"><Plus size={18} /></button>
        <button className="icon-btn map-zoom" onClick={() => zoom(1 / 1.5)} title="Zoom out" aria-label="Zoom out"><Minus size={18} /></button>
        <button className="icon-btn" aria-pressed={explore} onClick={() => setPanel(explore ? null : 'explore')} title="Find a place" aria-label="Find a place"><Search size={18} /></button>
        <button className="icon-btn" aria-pressed={panel === 'filters'} onClick={() => setPanel(panel === 'filters' ? null : 'filters')} title="Filters" aria-label="Filters">
          <SlidersHorizontal size={18} />{filterCount(s) > 0 && <b className="badge">{filterCount(s)}</b>}
        </button>
        <button className="icon-btn" onClick={() => { setMode('drone'); home(controls.current, wrap.current, true) }} title="Show the whole venue" aria-label="Show the whole venue"><Compass size={18} /></button>
        <button className="icon-btn" aria-pressed={panel === 'more'} onClick={() => setPanel(panel === 'more' ? null : 'more')} title="More" aria-label="More map options"><Ellipsis size={18} /></button>
      </div>
      {panel === 'more' && (
        <div className="menu" role="menu">
          <p className="menu-label">View</p>
          {([['drone', '3D map'], ['map', 'Top-down'], ...(touch ? [] : [['walk', 'Walk around']]), ['tour', 'Guided tour']] as [CamMode, string][]).map(([m, label]) => (
            <button key={m} role="menuitemradio" aria-checked={mode === m} onClick={() => { setMode(m); setPanel(null) }}>{label}</button>
          ))}
          <hr />
          {/* phones hide the round +/− buttons; pinch needs a one-finger alternative */}
          <button role="menuitem" className="menu-zoom" onClick={() => zoom(1.5)}>Zoom in</button>
          <button role="menuitem" className="menu-zoom" onClick={() => zoom(1 / 1.5)}>Zoom out</button>
          <button role="menuitemcheckbox" aria-checked={legend} onClick={() => setLegend((v) => !v)}>Legend</button>
          <button role="menuitem" onClick={() => { setRefMap(true); setPanel(null) }}>Official festival map</button>
          <button role="menuitem" onClick={() => { setPanel(null); if (document.fullscreenElement) void document.exitFullscreen(); else void wrap.current?.requestFullscreen?.() }}>Full screen</button>
        </div>
      )}
      {panel === 'filters' && <FilterPanel onClose={() => setPanel(null)} />}

      {explore && (
        <ExplorePanel query={query} setQuery={setQuery} cats={cats}
          toggleCat={(c) => setCats((s) => { const n = new Set(s); if (n.has(c)) n.delete(c); else n.add(c); return n })}
          results={results} selected={poi} onSelect={pick} fromId={fromId} setFromId={setFromId} r={r}
          onFly={fly} onWalk={(p) => { setWalkStart([p.x, p.z]); setMode('walk'); setExplore(false) }} canWalk={!touch} onClose={() => setExplore(false)} />
      )}
      {mode === 'walk' && <Minimap r={r} selected={poi} onPick={(x, z) => { if (mode !== 'walk') { setMode('drone'); setTimeout(() => flyTo(controls.current, x, z, 260), 30) } }} />}
      {refMap && (
        <div className="ref-map">
          <img src="/maps/official-map.jpg" alt="Official Beach, Please! festival map, the reference this 3D venue was rebuilt from" />
          <button className="icon-btn" onClick={() => setRefMap(false)} aria-label="Back to the 3D map" title="Back to 3D"><X size={16} /></button>
        </div>
      )}

      {legend && <div className="map-hud map-hud--bl legend" aria-label="Map legend">
        <span><i className="lg-diamond" style={{ background: C.red }} />Critical</span>
        <span><i className="lg-diamond" style={{ background: C.gold }} />Urgent</span>
        <span><i className="lg-diamond" style={{ background: '#e8ece8' }} />Normal</span>
        <span><i className="lg-tri" style={{ borderBottomColor: C.green }} />Responder available</span>
        <span><i className="lg-tri" style={{ borderBottomColor: '#fff' }} />Busy</span>
        <span><i className="lg-tri" style={{ borderBottomColor: C.unknown }} />Position stale</span>
        <span><i className="lg-dot" style={{ background: C.magenta }} />Mesh relay</span>
        <span><i className="lg-bands" />Crowd in 10 min: free → full</span>
        <button className="icon-btn" onClick={() => setLegend(false)} aria-label="Hide legend"><X size={14} /></button>
      </div>}
    </div>
  )
}
