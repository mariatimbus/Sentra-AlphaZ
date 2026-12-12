import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import { ChevronUp } from 'lucide-react'
import { alertsOf, guestMay, initialState, isOpen, reducer, Store, type Action } from './store'
import { VenueMap } from './map/VenueMap'
import { closePanels, TopBar } from './ui/Chrome'
import { AlertCenter, Detail, Queue } from './ui/IncidentPanel'
import { Chat } from './ui/Chat'
import { Admin } from './ui/Admin'
import { Wristbands } from './ui/Wristbands'
import { useAuth } from './auth/AuthGate'
import { API, useLive } from './live'
import { Emergency } from './emergency/Emergency'
import { useOutbox } from './emergency/outbox'
import { ZoneCodes } from './emergency/ZoneCodes'
import { RedCardScreen } from './redcard/RedCard'
import { RedAlarm } from './redcard/Alarm'
import { Rail, type AdminTab, type Place } from './ui/Rail'

export type View = 'map' | 'chat' | 'admin' | 'nfc'

export default function App() {
  const { profile, guest } = useAuth()
  const [s, local] = useReducer(reducer, undefined, () => ({ ...initialState(Date.now(), !!API && !guest, guest ? undefined : profile.display_name), selectedIncident: null }))
  const act = useLive(s, local, !guest) // a guest never talks to the hub: they look at the simulation
  const d = useCallback((a: Action) => { if (!guest || guestMay(a)) act(a) }, [guest, act])
  const [sheet, setSheet] = useState(false) // phones: incident sheet pulled up
  const [view, setView] = useState<View>('map')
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
  // here, so a queued SOS still leaves after emergency mode is closed. A guest's reports go to the local
  // simulation only (`act` is the local reducer for a guest), never to a hub; the rest of the console stays read-only
  const outbox = useOutbox(s, act, profile.id, !!API && !guest)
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
        <main className="stage"><VenueMap active={view === 'map' && !emergency && hash !== '#red-card'} /><Chat active={view === 'chat'} />{(admin || guest) && <Admin active={view === 'admin'} tab={adminTab} onTab={setAdminTab} onShowOnMap={() => setView('map')} />}{!guest && <Wristbands active={view === 'nfc'} />}</main>
        <aside className={`panel${sheet ? ' is-up' : ''}${s.selectedIncident ? ' has-sel' : ''}`} aria-label="Incidents">
          <button className="sheet-handle" onClick={() => setSheet((v) => !v)} aria-expanded={sheet}>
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
