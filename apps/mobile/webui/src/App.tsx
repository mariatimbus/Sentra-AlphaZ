// The phone UI: the web command center's layout and components (apps/web/src), with a responder's sheet.
// Same top bar, same 3D venue map, same Discord-style chat, same incident sheet — data and radio come from the Android app.
import { useCallback, useEffect, useReducer, useState } from 'react'
import { AlertTriangle, ArrowLeft, Check, ChevronUp, Map as MapIcon, MessageCircle, Plus, Wifi, WifiOff, X } from 'lucide-react'
import { initialState, reducer, Store, type Action } from '@web/store'
import { VenueMap } from '@web/map/VenueMap'
import { Chat } from '@web/ui/Chat'
import { setChat } from '@web/data/chat'
import { ZONES, zoneById } from '@web/data/venue'
import { CATEGORY_LABEL, PRIORITY_COLOR, STATUS_LABEL } from '@web/theme'
import type { Category, Priority } from '@web/types'
import { api, readState, type Link, type NativeState, type PhoneIncident } from './bridge'

type View = 'map' | 'chat'
const NET: Record<Link, { cls: string; label: string }> = {
  hub_online: { cls: 'hub_online', label: 'Hub online' },
  stale: { cls: 'stale', label: 'Searching' },
  hub_lost: { cls: 'hub_lost', label: 'No link' },
  unconfigured: { cls: 'stale', label: 'Not set up' },
}
const ago = (iso: string, now: number) => {
  const s = Math.max(0, Math.round((now - Date.parse(iso)) / 1000))
  return s < 60 ? `${s}s ago` : s < 3600 ? `${Math.floor(s / 60)} min ago` : `${Math.floor(s / 3600)} h ago`
}
const isOpenStatus = (i: PhoneIncident) => i.still_assigned && !['resolved', 'cancelled'].includes(i.status)

export default function App() {
  const [s, local] = useReducer(reducer, undefined, () => initialState(Date.now(), true))
  const [native, setNative] = useState<NativeState>(() => readState())
  const [view, setView] = useState<View>('map')
  const [sheet, setSheet] = useState(false)
  const [reporting, setReporting] = useState(false)
  const [sos, setSos] = useState(false)

  // pull the app's state (on start, on every change the app announces, and once a few seconds as a safety net)
  const refresh = useCallback(() => {
    const n = readState()
    setChat(n.me.id, n.channels)
    setNative(n)
    local({ type: 'sync', incidents: n.incidents, staff: n.staff, crowd: [], messages: n.messages })
    local({ type: 'set_network', value: n.link === 'unconfigured' ? 'stale' : n.link })
  }, [])
  useEffect(() => {
    window.__sentraRefresh = refresh
    refresh()
    const t = setInterval(() => { local({ type: 'tick', now: Date.now(), rand: Math.random() }) }, 1000)
    const r = setInterval(refresh, 5000)
    return () => { clearInterval(t); clearInterval(r); window.__sentraRefresh = undefined }
  }, [refresh])

  // sending goes through the app's queue (BLE gateway or Wi-Fi, signed), never straight to a web API
  const d = useCallback((a: Action) => {
    if (a.type === 'send_message') api.sendMessage(a.to, a.body, a.priority)
    local(a)
  }, [])

  const mine = native.incidents
  const open = mine.filter(isOpenStatus)
  const toDecide = open.filter((i) => i.can_decide).length
  const sel = mine.find((i) => i.id === s.selectedIncident) ?? null
  const net = NET[native.link]

  return (
    <Store.Provider value={{ s, d }}>
      <div className={`app phone net-${net.cls} view-${view}`}>
        <header className="topbar">
          <div className="brand"><span className="brand-mark">SENTRA</span></div>
          <button className={`net net--${net.cls}`} role="status" title={`${net.label} · ${native.linkText}`} aria-label={`${net.label}. Connection settings`} onClick={api.openSettings}>
            {native.link === 'hub_lost' ? <WifiOff size={15} /> : <Wifi size={15} />}<b>{net.label}</b>
          </button>
          <div className="views" role="tablist" aria-label="View">
            <button role="tab" aria-label="Map" aria-selected={view === 'map'} onClick={() => setView('map')}><MapIcon size={17} /><span>Map</span></button>
            <button role="tab" aria-label="Chat" aria-selected={view === 'chat'} onClick={() => setView('chat')}><MessageCircle size={17} /><span>Chat</span></button>
          </div>
          <button className="btn btn--sos" onClick={() => { setReporting(false); setSos(true) }} aria-label="SOS">SOS</button>
          <button className="btn btn--primary btn--report" onClick={() => { setSos(false); setReporting((v) => !v) }} aria-expanded={reporting} aria-label="Report incident"><Plus size={18} /><span>Report incident</span></button>
        </header>

        <main className="stage">
          <VenueMap active={view === 'map'} />
          <Chat active={view === 'chat'} />
        </main>

        <aside className={`panel${sheet ? ' is-up' : ''}${sel ? ' has-sel' : ''}`} aria-label="My incidents">
          <button className="sheet-handle" onClick={() => setSheet((v) => !v)} aria-expanded={sheet}>
            <i />
            <span><b>{open.length} open</b>{toDecide > 0 && <em>{toDecide} to accept</em>}</span>
            <ChevronUp size={18} />
          </button>
          <MyQueue incidents={mine} onPick={(id) => { local({ type: 'select_incident', id }); setSheet(true) }} selected={s.selectedIncident} now={s.now} />
          {sel && <MyDetail inc={sel} now={s.now} onBack={() => local({ type: 'select_incident', id: null })} onMap={() => { setView('map'); setSheet(false) }} />}
        </aside>

        {reporting && <ReportForm onDone={() => setReporting(false)} />}
        {sos && <SosForm onDone={() => setSos(false)} />}
      </div>
    </Store.Provider>
  )
}

function MyQueue({ incidents, selected, onPick, now }: { incidents: PhoneIncident[]; selected: string | null; onPick: (id: string) => void; now: number }) {
  const list = [...incidents].sort((a, b) => Number(isOpenStatus(b)) - Number(isOpenStatus(a)) || b.updated_at.localeCompare(a.updated_at))
  return (
    <section className="queue" aria-label="My incidents">
      <h2>My incidents <span className="count">{list.filter(isOpenStatus).length} open</span></h2>
      {list.length === 0 && <p className="empty">Nothing assigned to you. When the command center assigns an incident, it appears here and the phone alerts you.</p>}
      <ol>
        {list.map((i) => (
          <li key={i.id} className={`q-item${selected === i.id ? ' is-sel' : ''}${isOpenStatus(i) ? '' : ' is-closed'}${i.can_decide ? ' is-alert' : ''}`}>
            <button className="q-row" onClick={() => onPick(i.id)}>
              <span className="q-main">
                <b>{CATEGORY_LABEL[i.category] ?? 'Incident'} · {zoneById(i.location.zone_id)?.name ?? 'Unknown zone'}</b>
                <span className="q-sub">
                  <span className="sev-word"><i className="sev-dot" style={{ background: PRIORITY_COLOR[i.priority] }} />{i.priority}</span>
                  <span className={`status status--${i.status}`}>{i.still_assigned ? STATUS_LABEL[i.status] : 'Released'}</span>
                  <time>{ago(i.updated_at, now)}</time>
                </span>
              </span>
            </button>
          </li>
        ))}
      </ol>
    </section>
  )
}

const DECLINE_REASONS = ['On another call', 'Too far away', 'Not qualified for this', 'Off duty']

function MyDetail({ inc, now, onBack, onMap }: { inc: PhoneIncident; now: number; onBack: () => void; onMap: () => void }) {
  const [declining, setDeclining] = useState(false)
  const [reason, setReason] = useState('')
  const zone = zoneById(inc.location.zone_id)
  const dec = inc.decision
  return (
    <section className="detail" aria-label="Incident detail">
      <button className="back" onClick={onBack}><ArrowLeft size={16} />My incidents</button>
      <header className="detail-head">
        <span className="sev-pill" style={{ ['--c' as string]: PRIORITY_COLOR[inc.priority] }}>{inc.priority}</span>
        <span className={`status status--${inc.status}`}>{inc.still_assigned ? STATUS_LABEL[inc.status] : 'Released'}</span>
        <span className="v">v{inc.version}</span>
      </header>
      <h3 className="detail-title">{CATEGORY_LABEL[inc.category] ?? 'Incident'} <span>· {zone?.name ?? 'Unknown zone'}</span></h3>
      <p className="detail-desc">{inc.description}</p>
      <dl className="facts">
        <div><dt>Updated</dt><dd>{ago(inc.updated_at, now)}</dd></div>
        <div><dt>Position</dt><dd>{inc.location.coordinates ? 'Pinned' : 'Zone only'}</dd></div>
        <div><dt>Assigned</dt><dd>{inc.still_assigned ? 'To you' : 'No longer you'}</dd></div>
      </dl>
      {dec && (
        <p className={`decision decision--${dec.state === 'failed' || dec.state === 'expired' ? 'bad' : dec.hub ? 'ok' : 'wait'}`} role="status">
          {dec.state === 'failed' || dec.state === 'expired' ? <AlertTriangle size={14} /> : <Check size={14} />}{dec.label}
        </p>
      )}
      {inc.can_decide && !declining && (
        <div className="actions">
          <button className="btn btn--primary" onClick={() => api.decide(inc.id, true)}><Check size={14} />Accept</button>
          <button className="btn btn--warn" onClick={() => setDeclining(true)}><X size={14} />Decline</button>
          <button className="btn" onClick={onMap}><MapIcon size={14} />Show on map</button>
        </div>
      )}
      {inc.can_decide && declining && (
        <form className="resolve-confirm" onSubmit={(e) => { e.preventDefault(); if (reason.trim()) { api.decide(inc.id, false, reason.trim()); setDeclining(false) } }} aria-label="Decline">
          <h4><X size={14} />Decline this incident</h4>
          <div className="chips" role="group" aria-label="Common reasons">
            {DECLINE_REASONS.map((r) => <button type="button" key={r} className={`chip${reason === r ? ' is-on' : ''}`} onClick={() => setReason(r)}>{r}</button>)}
          </div>
          <label>Why<input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="The command center sees this" maxLength={300} /></label>
          <div className="resolve-actions">
            <button type="button" className="btn" onClick={() => setDeclining(false)}>Back</button>
            <button className="btn btn--warn" disabled={!reason.trim()}>Send decline</button>
          </div>
        </form>
      )}
      {!inc.can_decide && <div className="actions"><button className="btn" onClick={onMap}><MapIcon size={14} />Show on map</button></div>}
    </section>
  )
}

const CATS = Object.keys(CATEGORY_LABEL) as Category[]
const PRIOS: Priority[] = ['critical', 'urgent', 'normal', 'low']

/** The web's report form (same markup and classes); sent through the app's queue, so it works offline. */
function ReportForm({ onDone }: { onDone: () => void }) {
  const [category, setCategory] = useState<Category | ''>('')
  const [priority, setPriority] = useState<Priority | ''>('')
  const [zoneId, setZone] = useState<string>('')
  const [description, setDesc] = useState('')
  const [err, setErr] = useState('')
  return (
    <form className="report-form" noValidate onSubmit={(e) => {
      e.preventDefault()
      if (!category || !priority) return setErr('Choose a category and a priority.')
      if (description.trim().length < 5) return setErr('Describe what happened (at least 5 characters).')
      api.report({ category, priority, zoneId: zoneId || null, description: description.trim() })
      onDone()
    }}>
      <h3>New incident</h3>
      <label>Category<select required value={category} onChange={(e) => { setCategory(e.target.value as Category); setErr('') }}>
        <option value="" disabled>Choose…</option>
        {CATS.map((k) => <option key={k} value={k}>{CATEGORY_LABEL[k]}</option>)}
      </select></label>
      <label>Priority<select required value={priority} onChange={(e) => { setPriority(e.target.value as Priority); setErr('') }}>
        <option value="" disabled>Choose…</option>
        {PRIOS.map((p) => <option key={p} value={p}>{p[0].toUpperCase() + p.slice(1)}</option>)}
      </select></label>
      <label>Zone<select value={zoneId} onChange={(e) => setZone(e.target.value)}>
        <option value="">My last known position</option>
        {ZONES.map((z) => <option key={z.id} value={z.id}>{z.name}</option>)}
      </select></label>
      <label>What happened<textarea rows={3} value={description} onChange={(e) => { setDesc(e.target.value); setErr('') }} placeholder="e.g. Person fainted near the bar, breathing" /></label>
      {err && <p className="form-err" role="alert">{err}</p>}
      <p className="hint">Saved on the phone first, sent as soon as there is a path (Bluetooth gateway or Wi-Fi).</p>
      <div className="row"><button type="button" className="btn" onClick={onDone}>Cancel</button><button className="btn btn--primary">Create</button></div>
    </form>
  )
}

/** SOS: one confirmation so it is never sent by accident. Critical, with the last known position. */
function SosForm({ onDone }: { onDone: () => void }) {
  const [text, setText] = useState('')
  return (
    <form className="report-form sos-form" onSubmit={(e) => { e.preventDefault(); api.sos(text.trim()); onDone() }}>
      <h3><AlertTriangle size={20} />Send SOS?</h3>
      <p className="detail-desc">The command center gets a critical alert with your last known position. It is saved on the phone and sent as soon as there is a path.</p>
      <label>What is happening (optional)<textarea rows={2} value={text} onChange={(e) => setText(e.target.value.slice(0, 300))} /></label>
      <div className="row"><button type="button" className="btn" onClick={onDone}>Cancel</button><button className="btn btn--sos">Send SOS</button></div>
    </form>
  )
}
