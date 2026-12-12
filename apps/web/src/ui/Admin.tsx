import { useState } from 'react'
import { MapPin, Upload } from 'lucide-react'
import { isOpen, PRIORITY_RANK, unread, useStore } from '../store'
import { SERVERS } from '../data/chat'
import { zoneById } from '../data/venue'
import { CATEGORY_LABEL, PRIORITY_COLOR, ROLE_COLOR, ROLE_LABEL, STAFF_COLOR, STAFF_STATUS_LABEL, STATUS_LABEL } from '../theme'
import type { Category, Incident, Priority } from '../types'
import { ago } from './Chrome'
import { Avatar, SERVER_ICON as ICON } from './Chat'
import { Insights } from './Insights'
import { Refill } from './Refill'
import { Twin } from './Twin'
import { Risk } from './Risk'
import type { AdminTab } from './Rail'
import { API, call } from '../live'
import { EVENT_ID } from '../data/venue'
import type { Staff } from '../types'

type Show = 'open' | 'closed' | 'all'
const TITLE: Record<AdminTab, string> = { incidents: 'Incident log', people: 'Teams', insights: 'Reports', risk: 'Line-up risk', twin: 'What-if', refill: 'Stall refill' }

export function Admin({ active, tab, onTab, onShowOnMap }: { active: boolean; tab: AdminTab; onTab: (t: AdminTab) => void; onShowOnMap: () => void }) {
  const [twinOpened, setTwinOpened] = useState(false) // the what-if copy (and its second 3D map) only exists once asked for, then survives tab switches
  if (tab === 'twin' && !twinOpened) setTwinOpened(true)
  return (
    <section className="admin" aria-label="Admin" hidden={!active}>
      <header className="admin-head">
        <h1>{TITLE[tab]}</h1>
        <div className="views" role="tablist" aria-label="Admin section">
          <button role="tab" aria-selected={tab === 'incidents'} onClick={() => onTab('incidents')}>Incidents</button>
          <button role="tab" aria-selected={tab === 'people'} onClick={() => onTab('people')}>People &amp; servers</button>
          <button role="tab" aria-selected={tab === 'insights'} onClick={() => onTab('insights')}>Insights</button>
          <button role="tab" aria-selected={tab === 'risk'} onClick={() => onTab('risk')}>Line-up risk</button>
          <button role="tab" aria-selected={tab === 'refill'} onClick={() => onTab('refill')}>Refill</button>
          <button role="tab" aria-selected={tab === 'twin'} onClick={() => onTab('twin')}>What-if</button>
        </div>
      </header>
      {tab === 'incidents' ? <Incidents onShowOnMap={onShowOnMap} /> : tab === 'people' ? <People /> : tab === 'insights' ? <Insights /> : tab === 'risk' ? <Risk /> : tab === 'refill' ? <Refill /> : null}
      {twinOpened && <div hidden={tab !== 'twin'}><Twin active={active && tab === 'twin'} /></div>}
    </section>
  )
}

function Incidents({ onShowOnMap }: { onShowOnMap: () => void }) {
  const { s, d } = useStore()
  const [q, setQ] = useState('')
  const [show, setShow] = useState<Show>('all')
  const [prio, setPrio] = useState<Priority | ''>('')
  const [cat, setCat] = useState<Category | ''>('')
  const name = (id: string | null) => s.staff.find((p) => p.id === id)?.display_name ?? '—'
  const needle = q.trim().toLowerCase()
  const rows = s.incidents
    .filter((i) => show === 'all' || (show === 'open') === isOpen(i))
    .filter((i) => (!prio || i.priority === prio) && (!cat || i.category === cat))
    .filter((i) => !needle || [i.description, CATEGORY_LABEL[i.category], zoneById(i.location.zone_id)?.name ?? '', name(i.assignee_id)].join(' ').toLowerCase().includes(needle))
    .sort((a, b) => Number(isOpen(b)) - Number(isOpen(a)) || PRIORITY_RANK[a.priority] - PRIORITY_RANK[b.priority] || b.created_at.localeCompare(a.created_at))
  const open = s.incidents.filter(isOpen)
  return (
    <div className="admin-body">
      <dl className="admin-stats">
        <div><dt>Total</dt><dd>{s.incidents.length}</dd></div>
        <div><dt>Open</dt><dd>{open.length}</dd></div>
        <div className="is-red"><dt>Critical open</dt><dd>{open.filter((i) => i.priority === 'critical').length}</dd></div>
        <div><dt>Unassigned</dt><dd>{open.filter((i) => !i.assignee_id).length}</dd></div>
        <div><dt>Resolved</dt><dd>{s.incidents.filter((i) => i.status === 'resolved').length}</dd></div>
      </dl>
      <div className="admin-filters">
        <input type="search" className="explore-search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search description, zone, person" aria-label="Search incidents" />
        <select value={show} onChange={(e) => setShow(e.target.value as Show)} aria-label="Status">
          <option value="all">All statuses</option><option value="open">Open</option><option value="closed">Resolved / cancelled</option>
        </select>
        <select value={prio} onChange={(e) => setPrio(e.target.value as Priority | '')} aria-label="Priority">
          <option value="">All priorities</option>{(['critical', 'urgent', 'normal', 'low'] as Priority[]).map((p) => <option key={p} value={p}>{p[0].toUpperCase() + p.slice(1)}</option>)}
        </select>
        <select value={cat} onChange={(e) => setCat(e.target.value as Category | '')} aria-label="Department">
          <option value="">All departments</option>{Object.entries(CATEGORY_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <span className="hint">{rows.length} of {s.incidents.length}</span>
      </div>
      <div className="table-wrap">
        <table className="admin-table">
          <thead><tr><th>Priority</th><th>Incident</th><th>Status</th><th>Assignee</th><th>Reported</th><th>Updated</th><th><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>
            {rows.map((i: Incident) => (
              <tr key={i.id} className={`${s.selectedIncident === i.id ? 'is-sel' : ''}${isOpen(i) ? '' : ' is-closed'}`} onClick={() => d({ type: 'select_incident', id: i.id })}>
                <td data-label="Priority"><span className="prio-dot" style={{ background: PRIORITY_COLOR[i.priority] }} />{i.priority}</td>
                <td className="inc-cell"><b>{CATEGORY_LABEL[i.category]} · {zoneById(i.location.zone_id)?.name ?? 'Unknown zone'}</b><span>{i.description}</span></td>
                <td data-label="Status"><span className={`status status--${i.status}`}>{STATUS_LABEL[i.status]}</span></td>
                <td data-label="Assignee">{name(i.assignee_id)}</td>
                <td data-label="Reported"><time dateTime={i.created_at}>{ago(s.now - Date.parse(i.created_at))}</time></td>
                <td data-label="Updated"><time dateTime={i.updated_at}>{ago(s.now - Date.parse(i.updated_at))}</time></td>
                <td><button className="icon-btn" aria-label={`Show ${CATEGORY_LABEL[i.category]} incident on the map`} title="Show on map"
                  onClick={(e) => { e.stopPropagation(); d({ type: 'select_incident', id: i.id }); onShowOnMap() }}><MapPin size={16} /></button></td>
              </tr>
            ))}
          </tbody>
        </table>
        {!rows.length && <p className="empty">No incidents match these filters.</p>}
      </div>
    </div>
  )
}

function People() {
  const { s } = useStore()
  return (
    <div className="admin-body">
      <h2>Servers <span className="count">everyone is a member of all {SERVERS.length}</span></h2>
      <ul className="server-cards">
        {SERVERS.map((x) => { const I = ICON[x.id]; const n = x.channels.reduce((k, c) => k + unread(s, c.id).length, 0); return (
          <li key={x.id}><span className="server is-on" aria-hidden><I size={20} /></span>
            <span><b>{x.name}</b><small>{x.channels.length} channel{x.channels.length > 1 ? "s" : ""} · {s.staff.length} members{n ? ` · ${n} unread` : ''}</small><small className="chan-list">{x.channels.map((c) => `#${c.name}`).join('  ')}</small></span></li>
        ) })}
      </ul>
      <h2>Members <span className="count">{s.staff.length} people</span></h2>
      {API && <StaffImport />}
      <div className="table-wrap">
        <table className="admin-table">
          <thead><tr><th>Person</th><th>Role</th><th>Status</th><th>Zone</th><th>Last position</th><th>Qualifications</th><th>Servers</th></tr></thead>
          <tbody>
            {s.staff.map((p) => (
              <tr key={p.id} className="is-static">
                <td className="person-cell"><Avatar p={p} small status /><b>{p.display_name}</b></td>
                <td data-label="Role" style={{ color: ROLE_COLOR[p.roles[0]] }}>{ROLE_LABEL[p.roles[0]]}</td>
                <td data-label="Status"><span className="prio-dot" style={{ background: STAFF_COLOR[p.status] }} />{STAFF_STATUS_LABEL[p.status]}</td>
                <td data-label="Zone">{zoneById(p.location.zone_id)?.name ?? '—'}</td>
                <td data-label="Last position"><time dateTime={p.location.observed_at}>{ago(s.now - Date.parse(p.location.observed_at))}</time></td>
                <td data-label="Qualifications">{p.qualifications.map((q) => q.replace(/_/g, ' ')).join(', ')}</td>
                <td data-label="Servers"><span className="server-icons">{SERVERS.map((x) => { const I = ICON[x.id]; return <I key={x.id} size={14} aria-label={x.name} /> })}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

interface ImportReport { imported: number; updated: number; errors: { line: number; message: string }[] }

/** M4-21: add or update staff from a CSV; an email links the person's Supabase account at their first sign-in. */
function StaffImport() {
  const { d } = useStore()
  const [file, setFile] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)
  const [res, setRes] = useState<ImportReport | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const run = async () => {
    if (!file) return
    setBusy(true); setErr(null); setRes(null)
    try {
      setRes(await call<ImportReport>(`/api/staff/import?event_id=${EVENT_ID}`, await file.text(), 'text/csv'))
      d({ type: 'upsert', staff: await call<Staff[]>(`/api/staff?event_id=${EVENT_ID}`) })
    } catch (e) { setErr(e instanceof Error ? e.message : String(e)) } finally { setBusy(false) }
  }
  return (
    <form className="staff-import" onSubmit={(e) => { e.preventDefault(); void run() }}>
      <label className="field">Import staff from CSV
        <input type="file" accept=".csv,text/csv" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setRes(null) }} />
      </label>
      <button className="btn" disabled={!file || busy}><Upload size={14} />{busy ? 'Importing…' : 'Import'}</button>
      <p className="hint">First line: <code>display_name,email,roles,qualifications,department,status</code>. Lists inside a cell use <code>;</code>. The email links the person's account the first time they sign in, which gives them access to this event.</p>
      {err && <p className="error" role="alert">{err}</p>}
      {res && <div role="status">
        <p><b>{res.imported}</b> added, <b>{res.updated}</b> updated{res.errors.length ? `, ${res.errors.length} line${res.errors.length > 1 ? 's' : ''} skipped:` : '.'}</p>
        {res.errors.length > 0 && <ul className="notes">{res.errors.map((x) => <li key={x.line}>Line {x.line}: {x.message}</li>)}</ul>}
      </div>}
    </form>
  )
}
