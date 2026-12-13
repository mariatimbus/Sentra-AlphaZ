import { useEffect, useReducer, useRef, useState, type PointerEvent } from 'react'
import { ChevronUp } from 'lucide-react'
import { alertsOf, initialState, isOpen, reducer, Store } from './store'
import { VenueMap } from './map/VenueMap'
import { closePanels, TopBar } from './ui/Chrome'
import { AlertCenter, Detail, Queue } from './ui/IncidentPanel'
import { Chat } from './ui/Chat'
import { Admin } from './ui/Admin'
import { Wristbands } from './ui/Wristbands'
import { TransmissionPanel } from './ui/TransmissionPanel'
import { useAuth } from './auth/AuthGate'
import { API, useLive } from './live'
import { Emergency } from './emergency/Emergency'
import { useOutbox } from './emergency/outbox'
import { ZoneCodes } from './emergency/ZoneCodes'
import { RedCardScreen } from './redcard/RedCard'
import { RedAlarm } from './redcard/Alarm'
import { Rail, type AdminTab, type Place } from './ui/Rail'

export type View = 'map' | 'chat' | 'admin' | 'nfc' | 'transmit'

export default function App() {
  const { profile, guest } = useAuth()
  const [s, local] = useReducer(reducer, undefined, () => ({ ...initialState(Date.now(), !!API, guest ? undefined : profile.display_name), selectedIncident: null }))
  // a guest watches the live event read-only (the hub refuses them every change); without a hub, the simulation
  const d = useLive(s, local, true, guest ? '' : profile.id, !!guest)
  const [sheet, setSheet] = useState(false) // phones: incident sheet pulled up
  const [view, setView] = useState<View>('map')
  const panel = useRef<HTMLElement>(null)
  const drag = useRef<{ id: number; y: number; delta: number } | null>(null)
  const dragged = useRef(false)
  const startDrag = (event: PointerEvent<HTMLButtonElement>) => {
    if (!event.isPrimary || event.button !== 0) return
    dragged.current = false
    drag.current = { id: event.pointerId, y: event.clientY, delta: 0 }
    event.currentTarget.setPointerCapture(event.pointerId)
  }
  const moveDrag = (event: PointerEvent<HTMLButtonElement>) => {
    const current = drag.current
    if (!current || current.id !== event.pointerId) return
    current.delta = event.clientY - current.y
    if (Math.abs(current.delta) > 6) {
      dragged.current = true
      panel.current?.setAttribute('data-dragging', 'true')
      panel.current?.style.setProperty('--sheet-drag', `${current.delta}px`)
    }
  }
  const endDrag = (event: PointerEvent<HTMLButtonElement>) => {
    const current = drag.current
    if (!current || current.id !== event.pointerId) return
    if (event.type !== 'pointercancel' && Math.abs(current.delta) > 40) setSheet(current.delta < 0)
    drag.current = null
    panel.current?.removeAttribute('data-dragging')
    panel.current?.style.removeProperty('--sheet-drag')
  }

  const admin = profile.role === 'admin'
  const [adminTab, setAdminTab] = useState<AdminTab>('incidents')
  const go = (to: Place) => {
    closePanels()
    if (to.startsWith('admin:')) { setAdminTab(to.slice(6) as AdminTab); setView('admin') }
    else setView(to as View)
  }
  // emergency mode and the printable codes live in the address, so they can be bookmarked and Back leaves them
  const [hash, setHash] = useState(location.hash)
  useEffect(() => {
    const on = () => setHash(location.hash)
    addEventListener('hashchange', on)
    return () => removeEventListener('hashchange', on)
  }, [])
  const emergency = hash === '#emergency'
  // here, so a queued SOS still leaves after emergency mode is closed
  const outbox = useOutbox(s, d, profile.id, !!API && !guest)
  useEffect(() => {
    const t = setInterval(() => local({ type: 'tick', now: Date.now(), rand: Math.random() }), 1000)
    return () => clearInterval(t)
  }, [])
  const prevSel = useRef(s.selectedIncident) // the preselected incident must not pop the sheet open on load
  useEffect(() => { if (s.selectedIncident && s.selectedIncident !== prevSel.current) setSheet(true); prevSel.current = s.selectedIncident }, [s.selectedIncident])
  const open = s.incidents.filter(isOpen).length, alerts = alertsOf(s).length
  return (
    <Store.Provider value={{ s, d }}>
      <div className={`app net-${s.network} view-${view}`}>
        <TopBar view={view} onView={setView} />
        <Rail place={view === 'admin' ? `admin:${adminTab}` : view} onGo={go} admin={admin} guest={!!guest} redOpen={s.redCards.some((c) => c.status === 'raised')} />
        <main className="stage"><VenueMap active={view === 'map' && !emergency && hash !== '#red-card'} /><Chat active={view === 'chat'} />{(admin || guest) && <Admin active={view === 'admin'} tab={adminTab} onTab={setAdminTab} onShowOnMap={() => setView('map')} />}{!guest && <><Wristbands active={view === 'nfc'} /><TransmissionPanel active={view === 'transmit'} /></>}</main>
        <aside ref={panel} className={`panel${sheet ? ' is-up' : ''}${s.selectedIncident ? ' has-sel' : ''}`} aria-label="Incidents">
          <button className="sheet-handle" onPointerDown={startDrag} onPointerMove={moveDrag} onPointerUp={endDrag} onPointerCancel={endDrag}
            onClick={() => { if (!dragged.current) setSheet((v) => !v); dragged.current = false }} aria-expanded={sheet}>
            <i />
            <span><b>{open} open</b>{alerts > 0 && <em>{alerts} to acknowledge</em>}</span>
            <ChevronUp size={18} />
          </button>
          <AlertCenter />
          <Queue />
          <Detail key={s.selectedIncident ?? 'none'} />
        </aside>
        {emergency && <Emergency outbox={outbox} onClose={() => { location.hash = '' }} />}
        {hash === '#red-card' && <RedCardScreen onClose={() => { location.hash = '' }} />}
        <RedAlarm />
        {hash === '#zone-codes' && <ZoneCodes onClose={() => { location.hash = 'emergency' }} />}
      </div>
    </Store.Provider>
  )
}
