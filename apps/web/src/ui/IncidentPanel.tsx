import { useEffect, useState } from 'react'
import { AlertTriangle, ArrowLeft, BellRing, Check, ChevronRight, CircleHelp, ShieldAlert, Sparkles, UserCheck, WifiOff, X } from 'lucide-react'
import { alertsOf, ESCALATE_AFTER_MS, isOpen, PRIORITY_RANK, rankCandidates, useStore, visibleIncidents, type Candidate } from '../store'
import { zoneById } from '../data/venue'
import { CATEGORY_LABEL, PRIORITY_COLOR, STATUS_LABEL } from '../theme'
import { API, fetchAdvice, type Advice } from '../live'
import type { Incident, Staff } from '../types'
import { ago, hhmm } from './Chrome'
import { useAuth } from '../auth/AuthGate'


export function AlertCenter() {
  const { s, d } = useStore()
  const { guest } = useAuth()
  const alerts = alertsOf(s)
  const top = alerts[0]
  const left = top ? ESCALATE_AFTER_MS - (s.now - Date.parse(top.created_at)) : 0
  return (
    <section className={`alert-strip${top ? ` alert-strip--${top.status === 'escalated' ? 'escalated' : top.priority}` : ''}`} aria-label="Alert Center" aria-live="assertive">
      <BellRing size={16} />
      {top ? (
        <>
          <button className="alert-body" onClick={() => d({ type: 'select_incident', id: top.id })}>
            <b>{alerts.length} alert{alerts.length > 1 ? 's' : ''} to acknowledge</b>
            <span>
              {top.status === 'escalated' ? 'Escalated: ' : 'Oldest: '}{CATEGORY_LABEL[top.category]} · {zoneById(top.location.zone_id)?.short ?? 'zone ?'}
              {top.priority === 'critical' && top.status !== 'escalated' && left > 0 && ` · escalates in ${Math.ceil(left / 1000)}s`}
            </span>
          </button>
          {!guest && <button className="btn btn--ack" onClick={() => d({ type: 'ack_alert', incidentId: top.id })} aria-label="Acknowledge oldest alert"><Check size={14} />Ack</button>}
        </>
      ) : <span className="alert-body"><b>All alerts acknowledged</b></span>}
    </section>
  )
}

export function Queue() {
  const { s, d } = useStore()
  const { guest } = useAuth()
  const alerted = new Set(alertsOf(s).map((i) => i.id))
  const list = visibleIncidents(s).sort((a, b) =>
    Number(isOpen(b)) - Number(isOpen(a)) || PRIORITY_RANK[a.priority] - PRIORITY_RANK[b.priority] || b.created_at.localeCompare(a.created_at))
  return (
    <section className="queue" aria-label="Incident queue">
      <h2>Incidents <span className="count">{list.filter(isOpen).length} open</span></h2>
      {list.length === 0 && <p className="empty">No incidents match these filters. Clear a department or severity filter to see more.</p>}
      <ol>
        {list.map((i) => (
          <li key={i.id} className={`q-item${s.selectedIncident === i.id ? ' is-sel' : ''}${isOpen(i) ? '' : ' is-closed'}${alerted.has(i.id) ? ' is-alert' : ''}`}>
            <button className="q-row" onClick={() => d({ type: 'select_incident', id: i.id })}>
              <span className="q-main">
                <b>{CATEGORY_LABEL[i.category]} · {zoneById(i.location.zone_id)?.name ?? 'Unknown zone'}</b>
                <span className="q-sub">
                  <span className="sev-word"><i className="sev-dot" style={{ background: PRIORITY_COLOR[i.priority] }} />{i.priority}</span>
                  <span className={`status status--${i.status}`}>{STATUS_LABEL[i.status]}</span>
                  <time>{ago(s.now - Date.parse(i.created_at))}</time>
                </span>
              </span>
            </button>
            {!guest && alerted.has(i.id) && <button className="btn btn--ack" onClick={() => d({ type: 'ack_alert', incidentId: i.id })} aria-label={`Acknowledge ${CATEGORY_LABEL[i.category]} alert`}><Check size={14} />Ack</button>}
          </li>
        ))}
      </ol>
    </section>
  )
}

export function Detail() {
  const { s, d } = useStore()
  const { guest } = useAuth()
  const inc = s.incidents.find((i) => i.id === s.selectedIncident)
  const [override, setOverride] = useState('')
  const [resolving, setResolving] = useState(false)
  const [advice, setAdvice] = useState<Advice | 'loading' | 'unavailable' | null>(null)
  const incId = inc?.id, incVersion = inc?.version, incOpen = inc ? isOpen(inc) : false
  useEffect(() => {
    if (!API || !incId || !incOpen) return setAdvice(null)
    let stale = false
    setAdvice('loading')
    fetchAdvice(incId).then((a) => { if (!stale) setAdvice(a) }, () => { if (!stale) setAdvice('unavailable') })
    return () => { stale = true }
  }, [incId, incVersion, incOpen])
  if (!inc) return <section className="detail"><p className="empty">Select an incident on the map or in the queue.</p></section>
  const zone = zoneById(inc.location.zone_id)
  const ai = s.analyses.find((a) => a.source_message_id === inc.source_message_id)
  // live: only what the hub advised, with its source label; the local ranking is the simulation's stand-in and never passes for AI output
  const local = API ? { candidates: [] as Candidate[], excluded: [] as { staff: Staff; reason: string }[] } : rankCandidates(inc, s.staff, s.now)
  const adviceRows = typeof advice === 'object' && advice ? fromAdvice(advice, s.staff) : null
  const { candidates, excluded } = adviceRows ?? local
  const assignee = s.staff.find((p) => p.id === inc.assignee_id)
  const open = isOpen(inc)
  return (
    <section className="detail" aria-label="Incident detail">
      <button className="back" onClick={() => d({ type: 'select_incident', id: null })}><ArrowLeft size={16} />All incidents</button>
      <header className="detail-head">
        <span className="sev-pill" style={{ ['--c' as string]: PRIORITY_COLOR[inc.priority] }}>{inc.priority}</span>
        <span className={`status status--${inc.status}`}>{STATUS_LABEL[inc.status]}</span>
        <span className="v">v{inc.version}</span>
      </header>
      <h3 className="detail-title">{CATEGORY_LABEL[inc.category]} <span>· {zone?.name ?? 'Unknown zone'}</span></h3>
      <p className="detail-desc">{inc.description}</p>
      <dl className="facts">
        <div><dt>Reported</dt><dd>{ago(s.now - Date.parse(inc.created_at))}</dd></div>
        <div><dt>Position</dt><dd title={inc.location.coordinates ? `${inc.location.coordinates.latitude}, ${inc.location.coordinates.longitude}` : undefined}>{inc.location.source === 'qr' ? `Zone code scanned ${ago(s.now - Date.parse(inc.location.observed_at))}` : inc.location.source === 'unknown' && !inc.location.coordinates ? 'Not known' : !inc.location.coordinates ? 'Zone only (manual)' : inc.location.source === 'gps' ? `GPS ±${inc.location.accuracy_m ?? '?'} m` : 'Pinned on map'}</dd></div>
        <div><dt>Assignee</dt><dd>{assignee?.display_name ?? 'Unassigned'}</dd></div>
      </dl>

      {ai ? (
        <div className="ai">
          <h4><Sparkles size={14} />AI Commander <span className="tag-sim">{inc.assignee_id ? 'decided by supervisor' : 'proposal'}</span>
            {!guest && open && inc.status === 'reported' && <button className="btn btn--sm" onClick={() => d({ type: 'set_status', incidentId: inc.id, status: 'reviewed' })}><Check size={13} />Confirm</button>}</h4>
          <p className="ai-line">Suggests <b>{ai.category ? CATEGORY_LABEL[ai.category] : '—'}</b> · <b>{ai.priority_suggestion ?? '—'}</b> → {ai.recommended_department ?? 'no department'}</p>
          <p className="ai-why">{ai.explanation}</p>
          <p className="ai-conf"><CircleHelp size={13} />{ai.confidence === null ? 'No confidence given' : `Confidence ${Math.round(ai.confidence * 100)}%`} · needs your review</p>
          {ai.missing_fields.length > 0 && <p className="ai-missing"><AlertTriangle size={13} />Missing: {ai.missing_fields.join(', ')}. Ask the reporter.</p>}
        </div>
      ) : (
        <div className="ai ai--none"><h4><Sparkles size={14} />AI Commander</h4><p>No AI analysis available for this incident (not produced or the AI service is unavailable). Manual triage only.</p></div>
      )}

      {!guest && open && (
        <div className="dispatch">
          <h4><UserCheck size={14} />Dispatch</h4>
          {assignee && (
            <div className="assigned-row">
              <Check size={16} />
              <span className="cand-main"><b>{assignee.display_name}</b><span>{STATUS_LABEL[inc.status]} · ±{assignee.location.accuracy_m ?? '?'} m</span></span>
            </div>
          )}
          {s.network === 'hub_lost' && <p className="error" role="alert"><WifiOff size={14} />Hub offline: assignments can't be sent. Dispatch by radio, then record it here when the hub is back.</p>}
          {API && <p className="ai-source" role="status">{
            advice === 'loading' || advice === null ? 'Asking the hub for advice…'
            : advice === 'unavailable' ? 'Advice unavailable. Assign manually below, or use radio.'
            : advice.source === 'ai' ? 'Advice from the AI service · you confirm every assignment'
            : `Fallback rules, not AI output (AI service ${advice.aiState.replace('_', ' ')}) · you confirm every assignment`}</p>}
          {API && (advice === 'loading' || advice === 'unavailable' || advice === null) ? null : assignee ? (
            <details className="reassign"><summary>Add or change responder</summary><Candidates inc={inc} candidates={candidates} secondary /></details>
          ) : <Candidates inc={inc} candidates={candidates} />}
          {s.error && <p className="error" role="alert"><ShieldAlert size={14} />{s.error}<button className="icon-btn" onClick={() => d({ type: 'clear_error' })} aria-label="Dismiss error"><X size={14} /></button></p>}
          <details className="more"><summary>More options</summary>
          {excluded.length > 0 && <ul className="excluded">{excluded.map((e) => <li key={e.staff.id}><b>{e.staff.display_name}</b> · {e.reason}</li>)}</ul>}
          <form className="override" onSubmit={(e) => { e.preventDefault(); if (override) d({ type: 'dispatch', incidentId: inc.id, staffId: override, override: true }) }}>
            <label>Manual override
              <select value={override} onChange={(e) => setOverride(e.target.value)}>
                <option value="">Choose any responder…</option>
                {s.staff.filter((p) => p.status !== 'off_duty' && !p.roles.includes('supervisor')).map((p) => <option key={p.id} value={p.id}>{p.display_name} · {p.status.replace('_', ' ')}</option>)}
              </select>
            </label>
            <button className="btn" disabled={!override || s.network === 'hub_lost'}>Assign</button>
          </form>
          </details>
        </div>
      )}
      {!open && s.error && <p className="error" role="alert"><ShieldAlert size={14} />{s.error}</p>}

      {open && resolving && <ResolveConfirm key={inc.id} onCancel={() => setResolving(false)}
        onConfirm={(reason) => { d({ type: 'set_status', incidentId: inc.id, status: 'resolved', reason }); setResolving(false) }} />}
      {!guest && <div className="actions">
        {open && inc.status !== 'escalated' && <button className="btn btn--warn" onClick={() => d({ type: 'set_status', incidentId: inc.id, status: 'escalated' })}><ChevronRight size={14} />Escalate</button>}
        {open && !resolving && <button className="btn" onClick={() => setResolving(true)}><Check size={14} />Confirm resolved</button>}
        {!open && <button className="btn" onClick={() => d({ type: 'set_status', incidentId: inc.id, status: 'reported' })}>Reopen</button>}
      </div>}
      <Timeline />
    </section>
  )
}

const RESOLUTIONS = ['Handled on site', 'Patient handed to ambulance', 'False alarm', 'Area cleared', 'Fixed']

/** Resolution is a supervisor's confirmation with a note for the audit trail, not a single stray click. */
function ResolveConfirm({ onConfirm, onCancel }: { onConfirm: (reason: string) => void; onCancel: () => void }) {
  const [note, setNote] = useState('')
  return (
    <form className="resolve-confirm" onSubmit={(e) => { e.preventDefault(); if (note.trim()) onConfirm(note.trim()) }} aria-label="Confirm resolution">
      <h4><Check size={14} />Confirm the incident is resolved</h4>
      <div className="chips" role="group" aria-label="Common resolutions">
        {RESOLUTIONS.map((r) => <button type="button" key={r} className={`chip${note === r ? ' is-on' : ''}`} onClick={() => setNote(r)}>{r}</button>)}
      </div>
      <label>What was done<input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Short note for the log" maxLength={300} autoFocus /></label>
      <div className="resolve-actions">
        <button type="button" className="btn" onClick={onCancel}>Back</button>
        <button className="btn btn--primary" disabled={!note.trim()}><Check size={14} />Resolve</button>
      </div>
    </form>
  )
}

/** The hub's advice with the staff records the console holds; people the console does not know are left out of the list, not invented. */
function fromAdvice(a: Advice, staff: Staff[]) {
  const by = new Map(staff.map((p) => [p.id, p]))
  return {
    candidates: a.candidates.flatMap((c) => { const p = by.get(c.staff_id); return p ? [{ staff: p, distance: NaN, reasons: c.reasons }] : [] }),
    excluded: a.excluded.flatMap((x) => { const p = by.get(x.staff_id); return p ? [{ staff: p, reason: x.reasons.join(' · ') }] : [] }),
  }
}

function Candidates({ inc, candidates, secondary }: { inc: Incident; candidates: Candidate[]; secondary?: boolean }) {
  const { s, d } = useStore()
  const offline = s.network === 'hub_lost'
  if (candidates.length === 0) return <p className="empty">No eligible responder under the approved policy. Use radio or the manual override.</p>
  return (
    <ol className="cands">
      {candidates.slice(0, 3).map((c, idx) => {
        const primary = idx === 0 && !secondary
        return (
          <li key={c.staff.id}>
            <span className="rank">{idx + 1}</span>
            <span className="cand-main"><b>{c.staff.display_name}</b><span>{c.reasons.join(' · ')}</span></span>
            <button className={`btn${primary && !offline ? ' btn--primary' : ''}`} disabled={offline}
              onClick={() => d({ type: 'dispatch', incidentId: inc.id, staffId: c.staff.id, override: !primary })}>
              {offline ? 'Use radio' : primary ? 'Accept' : secondary ? 'Add' : 'Assign'}
            </button>
          </li>
        )
      })}
    </ol>
  )
}

function Timeline() {
  const { s } = useStore()
  const entries = s.timeline.filter((t) => t.incident_id === s.selectedIncident).sort((a, b) => a.at.localeCompare(b.at))
  return (
    <details className="timeline">
      <summary>Timeline · {entries.length} event{entries.length === 1 ? '' : 's'}</summary>
      {entries.length === 0 ? <p className="empty">No events yet.</p> : (
        <ol>
          {entries.map((t) => (
            <li key={t.id} className={`tl tl--${t.kind}`}>
              <time>{hhmm(t.at)}</time>
              <span className="tl-kind">{{ delivery: 'Delivery', ai: 'AI', human: 'Supervisor', field: 'Field', system: 'System' }[t.kind]}</span>
              <span className="tl-label">{t.label}</span>
            </li>
          ))}
        </ol>
      )}
    </details>
  )
}
