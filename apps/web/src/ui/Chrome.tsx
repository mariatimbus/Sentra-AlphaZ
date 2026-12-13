import { useCallback, useEffect, useState } from 'react'
import { PhotoReport } from './PhotoReport'
import type { Suggestion } from '../photo/policy'
import { LayoutList, LogOut, Map as MapIcon, MessageCircle, Nfc, Pause, Play, Wifi, WifiOff, X } from 'lucide-react'
import { alertsOf, isOpen, unread, useStore, type Layer, type NetworkState, type ReportAt } from '../store'
import { keyOf } from '../data/chat'
import type { View } from '../App'
import { useAuth } from '../auth/AuthGate'
import { API } from '../live'
import { toXZ, zoneAt, ZONES } from '../data/venue'
import { CATEGORY_LABEL, PRIORITY_COLOR } from '../theme'
import type { Category, Priority } from '../types'

export const ago = (ms: number) => {
  const s = Math.max(0, Math.round(ms / 1000))
  if (s < 60) return `${s}s ago`
  const m = Math.floor(s / 60)
  return m < 60 ? `${m} min ago` : `${Math.floor(m / 60)} h ago`
}
export const hhmm = (iso: string) => new Date(iso).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', second: '2-digit' })

const NET: Record<NetworkState, { label: string; detail: string }> = {
  hub_online: { label: 'Hub online', detail: 'Local network, no internet (expected)' },
  stale: { label: 'Data stale', detail: 'Hub reachable, no updates' },
  hub_lost: { label: 'Hub offline', detail: 'Showing last known state' },
}

/** closes the map's floating panels so a new sheet never opens on top of another */
export const closePanels = () => window.dispatchEvent(new Event('sentra:close-panels'))

export function TopBar({ view, onView }: { view: View; onView: (v: View) => void }) {
  const { s } = useStore()
  const { profile, signOut, guest } = useAuth()
  const newMsgs = [...new Set(s.messages.map(keyOf))].reduce((n, k) => n + unread(s, k).length, 0)
  const open = s.incidents.filter(isOpen)
  const unacked = alertsOf(s).length
  const available = s.staff.filter((p) => p.status === 'available').length
  return (
    <header className="topbar">
      <div className="brand">
        <span className="brand-mark">SENTRA</span>
        <span className="brand-event">Beach, Please!</span>
      </div>
      <div className={`net net--${s.network}`} role="status" aria-live="polite" title={`${NET[s.network].detail} · last sync ${ago(s.now - s.lastSync)}`}>
        {s.network === 'hub_lost' ? <WifiOff size={15} /> : <Wifi size={15} />}<b>{NET[s.network].label}</b>
      </div>
      <dl className="kpis">
        <div><dt>Open</dt><dd>{open.length}</dd></div>
        <div className={unacked ? 'kpi--alert' : ''}><dt>To acknowledge</dt><dd>{unacked}</dd></div>
        <div><dt>Staff free</dt><dd>{available}<small>/{s.staff.filter((p) => p.status !== 'off_duty').length}</small></dd></div>
      </dl>
      <div className="views" role="tablist" aria-label="View">
        <button role="tab" aria-label="Map" aria-selected={view === 'map'} onClick={() => onView('map')}><MapIcon size={17} /><span>Map</span></button>
        <button role="tab" aria-label={`Chat${newMsgs ? `, ${newMsgs} unread` : ''}`} aria-selected={view === 'chat'} onClick={() => { closePanels(); onView('chat') }}><MessageCircle size={17} /><span>Chat</span>
          {view !== 'chat' && newMsgs > 0 && <i className="badge">{newMsgs > 99 ? '99+' : newMsgs}</i>}</button>
        {profile.role === 'admin' && <button role="tab" aria-label="Admin" aria-selected={view === 'admin'} onClick={() => { closePanels(); onView('admin') }}><LayoutList size={17} /><span>Admin</span></button>}
        {!guest && <button role="tab" aria-label="Wristbands" aria-selected={view === 'nfc'} onClick={() => { closePanels(); onView('nfc') }}><Nfc size={17} /><span>Wristbands</span></button>}
      </div>
      {guest ? <button className="user-chip" onClick={() => void signOut()} title="Leave guest mode and sign in" aria-label={API ? 'Guest, read-only. Sign in' : 'Guest, simulation only. Sign in'}><span><b>Guest</b><small>{API ? 'read-only' : 'simulation'} · sign in</small></span><LogOut size={15} /></button>
      : <button className="user-chip" onClick={() => { if (confirm(`Sign out ${profile.email}?`)) void signOut() }} title={`${profile.email} · sign out`} aria-label={`Signed in as ${profile.display_name}, ${profile.role}. Sign out`}>
        <span><b>{profile.display_name}</b><small>{profile.role}</small></span><LogOut size={15} />
      </button>}
    </header>
  )
}

export function ReportForm({ onDone, pinnable = true, optional = false }: { onDone: () => void; pinnable?: boolean; optional?: boolean }) {
  const { s, d } = useStore()
  const [where, setWhere] = useState<'gps' | 'pin' | 'zone'>('zone')
  const [gps, setGps] = useState<ReportAt | null>(null)
  const [locating, setLocating] = useState(false)
  const [category, setCategory] = useState<Category | ''>('')
  const [priority, setPriority] = useState<Priority | ''>('')
  const [zoneId, setZone] = useState(ZONES[0].id)
  const [description, setDesc] = useState('')
  const [photoBlocked, setPhotoBlocked] = useState(false)
  const photoSuggestion = useCallback((suggestion: Suggestion) => {
    setCategory(suggestion.category); setPriority(suggestion.priority)
    setDesc(`${suggestion.description}\nPhoto-assisted suggestion from an on-device model. Staff must verify the scene.`)
  }, [])
  const [err, setErr] = useState('')
  useEffect(() => () => d({ type: 'pin', active: false, at: null }), [d]) // drop the pin when the form closes
  const pin: ReportAt | null = s.pin ? { x: s.pin[0], z: s.pin[1], accuracy: null, source: 'manual' } : null
  const at = where === 'gps' ? gps : where === 'pin' ? pin : null
  const locate = () => {
    setWhere('gps'); setErr('')
    if (!navigator.geolocation) return setErr('This browser cannot share its location (it needs HTTPS). Pin the spot on the map instead.')
    setLocating(true)
    navigator.geolocation.getCurrentPosition((p) => {
      setLocating(false)
      const [x, z] = toXZ(p.coords)
      // shortcut: "on site" is a 1.5 km radius around the venue centre, not the fenced grounds
      if (Math.hypot(x, z) > 1500) return setErr(`Your location is ${(Math.hypot(x, z) / 1000).toFixed(1)} km from the venue. Pin the spot on the map instead.`)
      setGps({ x, z, accuracy: Math.round(p.coords.accuracy), source: 'gps' })
    }, (e) => { setLocating(false); setErr(e.code === e.PERMISSION_DENIED ? 'Location permission was denied. Pin the spot on the map instead.' : 'Could not get your location. Try again or pin the spot on the map.') },
    { enableHighAccuracy: true, timeout: 15_000, maximumAge: 30_000 })
  }
  const pick = () => { setWhere('pin'); setErr(''); d({ type: 'pin', active: true }) }
  if (s.pinning) return (
    <div className="report-form is-pinning" role="status">
      <p><b>Tap the map</b> where it happened.</p>
      <button type="button" className="btn btn--sm" onClick={() => d({ type: 'pin', active: false })}>Back to form</button>
    </div>
  )
  return (
    <form className="report-form" noValidate onSubmit={(e) => {
      e.preventDefault()
      if (photoBlocked) return setErr('Wait for photo analysis and review the protected photo, or remove it to report manually.')
      if (!optional && (!category || !priority)) return setErr('Choose a category and a priority; review any photo suggestion before sending.')
      if (where === 'gps' && !gps) return setErr(locating ? 'Still finding your location…' : 'No location yet. Try again or pin the spot on the map.')
      if (where === 'pin' && !pin) return setErr('Pin the spot on the map first.')
      if (!optional && description.trim().length < 5) return setErr('Describe what happened (at least 5 characters).')
      // emergency mode: every field is optional, so a bare tap still sends something responders can act on
      d({ type: 'create_incident', category: category || 'other', priority: priority || 'urgent', zoneId: at ? zoneAt(at.x, at.z).id : zoneId, description: description.trim() || 'Report from emergency mode, no details given.', at: at ?? undefined, onStored: onDone })
    }}>
      <h3>New incident</h3>
      <PhotoReport onSuggestion={photoSuggestion} onBlocked={setPhotoBlocked} />
      <label>Category{optional && ' (optional)'}<select aria-label="Category" required={!optional} value={category} onChange={(e) => { setCategory(e.target.value as Category); setErr('') }}>
        <option value="" disabled={!optional}>{optional ? 'Not sure' : 'Choose…'}</option>
        {Object.entries(CATEGORY_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </select></label>
      <label>Priority{optional && ' (optional)'}<select aria-label="Priority" required={!optional} value={priority} onChange={(e) => { setPriority(e.target.value as Priority); setErr('') }}>
        <option value="" disabled={!optional}>{optional ? 'Not sure' : 'Choose…'}</option>
        {(['critical', 'urgent', 'normal', 'low'] as Priority[]).map((p) => <option key={p} value={p}>{p[0].toUpperCase() + p.slice(1)}</option>)}
      </select></label>
      <fieldset className="where">
        <legend>Location</legend>
        <div className="chips" role="radiogroup" aria-label="Location">
          <button type="button" role="radio" aria-checked={where === 'gps'} className={`chip${where === 'gps' ? ' is-on' : ''}`} onClick={locate}>My location</button>
          {pinnable && <button type="button" role="radio" aria-checked={where === 'pin'} className={`chip${where === 'pin' ? ' is-on' : ''}`} onClick={pick}>{pin ? 'Move pin' : 'Pin on map'}</button>}
          <button type="button" role="radio" aria-checked={where === 'zone'} className={`chip${where === 'zone' ? ' is-on' : ''}`} onClick={() => { setWhere('zone'); setErr('') }}>Zone only</button>
        </div>
        {where === 'zone' ? (
          <select aria-label="Zone" value={zoneId} onChange={(e) => setZone(e.target.value)}>
            {ZONES.map((z) => <option key={z.id} value={z.id}>{z.name}</option>)}
          </select>
        ) : (
          <p className="hint" aria-live="polite">{at ? `${zoneAt(at.x, at.z).name} · ${at.source === 'gps' ? `GPS ±${at.accuracy} m` : 'pinned on the map'}` : where === 'gps' ? (locating ? 'Finding your location…' : 'No location yet.') : 'No pin yet.'}</p>
        )}
      </fieldset>
      <label>What happened{optional && ' (optional)'}<textarea aria-label="What happened" rows={3} value={description} onChange={(e) => { setDesc(e.target.value); setErr('') }} placeholder="e.g. Person fainted near the bar, breathing" /></label>
      {err && <p className="form-err" role="alert">{err}</p>}
      <div className="row"><button type="button" className="btn" onClick={onDone}>Cancel</button><button className="btn btn--primary" disabled={photoBlocked}>Create</button></div>
    </form>
  )
}

const LAYERS: [Layer, string][] = [['incidents', 'Incidents'], ['staff', 'Staff'], ['crowd', 'Crowd forecast'], ['mesh', 'Mesh network']]

/** Number of active map filters, for the badge on the Filters button. */
export const filterCount = (s: { categories: unknown[]; priorities: unknown[] }) => s.categories.length + s.priorities.length

/** What the map shows: layers, department and severity filters, crowd forecast, demo controls. */
export function FilterPanel({ onClose }: { onClose: () => void }) {
  const { s, d } = useStore()
  return (
    <div className="sheet filter-panel" role="dialog" aria-label="Map filters">
      <header className="sheet-head"><h2>Filters</h2>
        {filterCount(s) > 0 && <button className="btn btn--sm" onClick={() => { s.categories.forEach((v) => d({ type: 'toggle_category', value: v })); s.priorities.forEach((v) => d({ type: 'toggle_priority', value: v })) }}>Clear</button>}
        <button className="icon-btn" onClick={onClose} aria-label="Close filters"><X size={16} /></button>
      </header>
      <section>
        <h3>Show on map</h3>
        <div className="chips">
          {LAYERS.map(([k, label]) => <button key={k} className={`chip${s.layers.includes(k) ? ' is-on' : ''}`} aria-pressed={s.layers.includes(k)} onClick={() => d({ type: 'toggle_layer', value: k })}>{label}</button>)}
        </div>
      </section>
      <section>
        <h3>Severity</h3>
        <div className="chips">
          {(['critical', 'urgent', 'normal', 'low'] as Priority[]).map((p) => (
            <button key={p} className={`chip${s.priorities.includes(p) ? ' is-on' : ''}`} aria-pressed={s.priorities.includes(p)} onClick={() => d({ type: 'toggle_priority', value: p })}>
              <i className="sev-dot" style={{ background: PRIORITY_COLOR[p] }} />{p}
            </button>
          ))}
        </div>
      </section>
      <section>
        <h3>Department</h3>
        <div className="chips">
          {(Object.keys(CATEGORY_LABEL) as Category[]).map((c) => (
            <button key={c} className={`chip${s.categories.includes(c) ? ' is-on' : ''}`} aria-pressed={s.categories.includes(c)} onClick={() => d({ type: 'toggle_category', value: c })}>{CATEGORY_LABEL[c]}</button>
          ))}
        </div>
        <p className="hint">Critical alerts stay in the alert bar even when filtered out.</p>
      </section>
      {s.layers.includes('crowd') && <CrowdList />}
      {!s.live && <details className="demo">
        <summary>Demo controls</summary>
        <button className="btn btn--ghost" onClick={() => d({ type: 'toggle_sim' })}>{s.simRunning ? <Pause size={14} /> : <Play size={14} />}{s.simRunning ? 'Pause simulation' : 'Resume simulation'}</button>
        <label className="field">Network state
          <select value={s.network} onChange={(e) => d({ type: 'set_network', value: e.target.value as NetworkState })}>
            <option value="hub_online">Hub online</option><option value="stale">Data stale</option><option value="hub_lost">Hub disconnected</option>
          </select>
        </label>
      </details>}
    </div>
  )
}

function CrowdList() {
  const { s, d } = useStore()
  return (
    <section>
      <h3>Crowd in 10 min <span className="tag-sim">sim</span></h3>
      <ul className="crowd">
        {ZONES.map((z) => {
          const f = s.crowd.find((c) => c.zone_id === z.id)
          if (!f) return null
          const unknown = f.estimated_count === null || f.quality !== 'known'
          const r = unknown ? 0 : f.estimated_count! / f.capacity
          const lvl = unknown ? 'unknown' : r > 0.8 ? 'high' : r > 0.5 ? 'mod' : 'free'
          return (
            <li key={z.id}>
              <button className={`crowd-row${s.selectedZone === z.id ? ' is-sel' : ''}`} onClick={() => d({ type: 'select_zone', id: z.id })}>
                <span className="crowd-name">{z.name}</span>
                <span className={`crowd-val crowd-val--${lvl}`}>{unknown ? 'Unknown' : `${Math.round(r * 100)}%`}</span>
                <span className="crowd-bar"><i className={`crowd-fill--${lvl}`} style={{ width: `${Math.min(100, r * 100)}%` }} /></span>
              </button>
            </li>
          )
        })}
      </ul>
      {!s.crowd.length && <p className="hint">No crowd estimates yet. They come from the AI service.</p>}
    </section>
  )
}
