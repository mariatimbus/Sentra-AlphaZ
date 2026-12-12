import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import { ChevronUp } from 'lucide-react'
import { alertsOf, guestMay, initialState, isOpen, reducer, Store, type Action } from './store'
import { VenueMap } from './map/VenueMap'
import { TopBar } from './ui/Chrome'
import { AlertCenter, Detail, Queue } from './ui/IncidentPanel'
import { Chat } from './ui/Chat'
import { Admin } from './ui/Admin'
import { Wristbands } from './ui/Wristbands'
import { useAuth } from './auth/AuthGate'
import { API, useLive } from './live'

export type View = 'map' | 'chat' | 'admin' | 'nfc'

export default function App() {
  const { profile, guest } = useAuth()
  const [s, local] = useReducer(reducer, undefined, () => initialState(Date.now(), !!API && !guest))
  const act = useLive(s, local, !guest) // a guest never talks to the hub: they look at the simulation
  const d = useCallback((a: Action) => { if (!guest || guestMay(a)) act(a) }, [guest, act])
  const [sheet, setSheet] = useState(false) // phones: incident sheet pulled up
  const [view, setView] = useState<View>('map')
  const admin = profile.role === 'admin'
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
        <main className="stage"><VenueMap active={view === 'map'} /><Chat active={view === 'chat'} />{admin && <Admin active={view === 'admin'} onShowOnMap={() => setView('map')} />}{!guest && <Wristbands active={view === 'nfc'} />}</main>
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
      </div>
    </Store.Provider>
  )
}
