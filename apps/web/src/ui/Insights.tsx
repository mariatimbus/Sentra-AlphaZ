// M4-19 post-event analytics and M4-20 black box: both read the backend's audit trail, never the simulation.
import { useEffect, useState } from 'react'
import { Download, FileCheck, History, RefreshCw } from 'lucide-react'
import { useStore } from '../store'
import { API, call, type AuditDto } from '../live'
import { useAuth } from '../auth/AuthGate'
import { EVENT_ID, zoneById } from '../data/venue'
import { CATEGORY_LABEL, STATUS_LABEL } from '../theme'
import type { Incident } from '../types'
import { buildReport, verifyReport, type Verdict } from '../report'

interface Durations { samples: number; median_seconds: number | null; p90_seconds: number | null }
interface Report {
  generated_at: string; incidents: number; escalations: number; overrides: number
  by_status: Record<string, number>; by_category: Record<string, number>; by_priority: Record<string, number>
  reported_to_assigned: Durations; assigned_to_acknowledged: Durations; reported_to_resolved: Durations; missing: string[]
}

const secs = (v: number | null) => (v === null ? '—' : v < 90 ? `${Math.round(v)} s` : `${(v / 60).toFixed(1)} min`)
const time = (iso: string) => new Date(iso).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', second: '2-digit' })
const errorOf = (e: unknown) => (e instanceof Error ? e.message : String(e))

export function Insights() {
  if (!API) return <div className="admin-body"><Export /><p className="empty">Analytics and the black box read the backend's audit log. Set VITE_API_URL and start the backend to use them; the simulation has no audit trail.</p></div>
  return <div className="admin-body"><Export /><Summary /><Analytics /><BlackBox /></div>
}

const save = (name: string, text: string, type: string) => {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([text], { type })); a.download = name; a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}

/** M4-22: download a report that carries its own SHA-256, and check one later. */
function Export() {
  const { s } = useStore()
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [check, setCheck] = useState<(Verdict & { files: string }) | null>(null)
  const exportNow = async () => {
    setBusy(true); setErr(null)
    try {
      const analytics = API ? await call<Report>(`/api/analytics?event_id=${EVENT_ID}`) : null
      const at = new Date()
      const { json, csv, report } = buildReport({ event_id: EVENT_ID, generated_at: at.toISOString(), data_source: s.live ? 'live' : 'simulation', analytics, incidents: s.incidents, timeline: s.timeline })
      const stamp = at.toISOString().slice(0, 16).replace(/[-:]/g, '').replace('T', '-') + 'Z' // UTC, like generated_at
      save(`sentra-report-${stamp}.json`, json, 'application/json')
      save(`sentra-incidents-${stamp}.csv`, csv, 'text/csv')
      setDone(report.sha256)
    } catch (e) { setErr(errorOf(e)) } finally { setBusy(false) }
  }
  const verify = async (files: FileList | null) => {
    if (!files?.length) return
    const list = [...files], json = list.find((f) => f.name.endsWith('.json')), csv = list.find((f) => f.name.endsWith('.csv'))
    const names = list.map((f) => f.name).join(', ')
    if (!json) return setCheck({ ok: false, reason: 'Choose the .json report (and its .csv, if you have it).', files: names })
    setCheck({ ...verifyReport(await json.text(), csv && (await csv.text())), files: names })
  }
  return (
    <>
      <h2>Export <span className="count">{s.live ? 'live data' : 'simulation data, labelled as such in the file'}</span></h2>
      <div className="export-row">
        <button className="btn btn--primary btn--sm" onClick={() => void exportNow()} disabled={busy}><Download size={13} />{busy ? 'Exporting…' : 'Export report'}</button>
        <label className="btn btn--sm file-btn"><FileCheck size={13} />Verify a report<input type="file" accept=".json,.csv" multiple onChange={(e) => { void verify(e.target.files); e.target.value = '' }} /></label>
      </div>
      <p className="hint">Downloads a JSON report and an incidents CSV. The report carries the SHA-256 of its own contents and of the CSV, so a changed file fails verification.</p>
      {err && <p className="error" role="alert">{err}</p>}
      {done && <p className="hint">Exported · SHA-256 <code className="hash">{done}</code></p>}
      {check && (
        <p className={check.ok ? 'verdict is-ok' : 'verdict is-bad'} role="status">
          {check.ok
            ? <>Verified: unchanged since {new Date(check.report.generated_at).toLocaleString('en-GB')}, {check.report.data_source} data, {check.report.incidents.length} incidents{check.files.includes('.csv') ? ', CSV matches' : ''}.</>
            : <>Not verified: {check.reason}</>}
          <span>{check.files}</span>
        </p>
      )}
    </>
  )
}

interface SummaryDto {
  as_of: string; summary_version: string; requires_human_review: true; unavailable_sections: string[]
  provenance: { basis: string; note: string }; derived: { briefing: string }; experimental: { label: string; predictions: unknown[] | null }
}

/** Situation summary computed by the AI service from the hub's own incident and staff records. Advisory; says what it did not see; absent means unavailable, never "all clear". */
function Summary() {
  const [r, setR] = useState<SummaryDto | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const load = () => { setBusy(true); call<SummaryDto>(`/api/ai/summary?event_id=${EVENT_ID}&language=en`, {}).then((x) => { setR(x); setErr(null) }, (e) => { setR(null); setErr(errorOf(e)) }).finally(() => setBusy(false)) }
  return (
    <>
      <h2>Situation summary <span className="count">AI · advisory · {r ? `as of ${time(r.as_of)}` : 'not generated'}</span>
        <button className="btn btn--ghost btn--sm" onClick={load} disabled={busy}><RefreshCw size={13} />{r ? 'Refresh' : 'Generate'}</button></h2>
      {err && <p className="error" role="alert">Summary unavailable: {err}</p>}
      {r && (
        <>
          <pre className="briefing" style={{ whiteSpace: 'pre-wrap' }}>{r.derived.briefing}</pre>
          <p className="empty">{r.provenance.note} Requires human review.</p>
          {r.unavailable_sections.length > 0 && <p className="empty">Not available in this summary: {r.unavailable_sections.map((x) => x.replaceAll('_', ' ')).join(', ')}. Predictions and crowd data are not included here.</p>}
        </>
      )}
    </>
  )
}

function Analytics() {
  const [r, setR] = useState<Report | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const fetchReport = () => call<Report>(`/api/analytics?event_id=${EVENT_ID}`).then((x) => { setR(x); setErr(null) }, (e) => setErr(errorOf(e)))
  const load = () => { setBusy(true); void fetchReport().finally(() => setBusy(false)) }
  useEffect(() => { void fetchReport() }, [])
  const rows: [string, Durations | undefined][] = [
    ['Reported → assigned', r?.reported_to_assigned], ['Assigned → acknowledged', r?.assigned_to_acknowledged], ['Reported → resolved', r?.reported_to_resolved],
  ]
  return (
    <>
      <h2>Analytics <span className="count">{r ? `from the audit log · ${time(r.generated_at)}` : 'loading'}</span>
        <button className="btn btn--ghost btn--sm" onClick={load} disabled={busy}><RefreshCw size={13} />Refresh</button></h2>
      {err && <p className="error" role="alert">{err}</p>}
      {r && <>
        <dl className="admin-stats">
          <div><dt>Incidents</dt><dd>{r.incidents}</dd></div>
          <div><dt>Resolved</dt><dd>{r.by_status.resolved ?? 0}</dd></div>
          <div className={r.escalations ? 'is-red' : ''}><dt>Escalations</dt><dd>{r.escalations}</dd></div>
          <div><dt>Dispatch overrides</dt><dd>{r.overrides}</dd></div>
        </dl>
        <div className="insight-grid">
          <table className="data-table">
            <thead><tr><th>Response time</th><th>Median</th><th>P90</th><th>Incidents</th></tr></thead>
            <tbody>{rows.map(([label, v]) => <tr key={label}><td>{label}</td><td className="num">{secs(v?.median_seconds ?? null)}</td><td className="num">{secs(v?.p90_seconds ?? null)}</td><td className="num">{v?.samples ?? 0}</td></tr>)}</tbody>
          </table>
          <Breakdown title="By department" data={r.by_category} label={(k) => CATEGORY_LABEL[k as Incident['category']] ?? k} />
          <Breakdown title="By priority" data={r.by_priority} label={(k) => k[0].toUpperCase() + k.slice(1)} />
        </div>
        {r.missing.length > 0 && <ul className="notes">{r.missing.map((m) => <li key={m}>{m}</li>)}</ul>}
      </>}
    </>
  )
}

function Breakdown({ title, data, label }: { title: string; data: Record<string, number>; label: (k: string) => string }) {
  const rows = Object.entries(data).sort((a, b) => b[1] - a[1])
  return (
    <table className="data-table">
      <thead><tr><th>{title}</th><th>Incidents</th></tr></thead>
      <tbody>
        {rows.map(([k, n]) => <tr key={k}><td>{label(k)}</td><td className="num">{n}</td></tr>)}
        {!rows.length && <tr><td colSpan={2} className="empty">No incidents yet.</td></tr>}
      </tbody>
    </table>
  )
}

/** Pick an incident, step through its audit trail, and see the incident exactly as it was after each step (backend /replay). */
function BlackBox() {
  const { s } = useStore()
  const me = useAuth().profile.id
  const [id, setId] = useState(s.selectedIncident ?? s.incidents[0]?.id ?? '')
  const [log, setLog] = useState<AuditDto[]>([])
  const [at, setAt] = useState<number | null>(null) // audit entry id being inspected
  const [replay, setReplay] = useState<{ step: number; inc: Incident } | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const name = (staffId: string | null) => s.staff.find((p) => p.id === staffId)?.display_name ?? (staffId ? 'Unknown person' : 'Unassigned')
  const inc = s.incidents.find((i) => i.id === id)

  useEffect(() => {
    if (!id) return
    let live = true
    call<AuditDto[]>(`/api/incidents/${id}/timeline`).then((rows) => { if (live) { setLog(rows); setAt(rows.at(-1)?.id ?? null); setErr(null) } }, (e) => live && setErr(errorOf(e)))
    return () => { live = false }
  }, [id, inc?.version])

  const entry = log.find((a) => a.id === at)
  const snap = entry && replay?.step === entry.id ? replay.inc : null
  useEffect(() => {
    if (!entry) return
    let live = true
    call<Incident>(`/api/incidents/${id}/replay?at=${encodeURIComponent(entry.at)}`).then((inc) => live && setReplay({ step: entry.id, inc }), (e) => live && setErr(errorOf(e)))
    return () => { live = false }
  }, [id, entry])

  const actor = (a: AuditDto) => a.actor_kind === 'human' ? (a.actor_id === me ? 'You' : `Account ${a.actor_id?.slice(0, 8) ?? '?'}`) : a.actor_kind === 'gateway' ? `Gateway · ${a.actor_id ?? '?'}` : a.actor_kind === 'ai' ? 'AI service' : 'System rule'
  return (
    <>
      <h2>Black box <span className="count">every change, who made it, and the incident as it was</span></h2>
      <label className="field blackbox-pick">Incident
        <select value={id} onChange={(e) => setId(e.target.value)}>
          {!s.incidents.length && <option value="">No incidents yet</option>}
          {s.incidents.map((i) => <option key={i.id} value={i.id}>{CATEGORY_LABEL[i.category]} · {zoneById(i.location.zone_id)?.name ?? 'Unknown zone'} · {time(i.created_at)}</option>)}
        </select>
      </label>
      {err && <p className="error" role="alert">{err}</p>}
      {id && (
        <div className="blackbox">
          <ol className="blackbox-log" aria-label="Audit trail">
            {log.map((a) => (
              <li key={a.id}>
                <button className={a.id === at ? 'is-sel' : ''} aria-current={a.id === at} onClick={() => setAt(a.id)}>
                  <time dateTime={a.at}>{time(a.at)}</time>
                  <b>{a.action.replaceAll('_', ' ')}{a.to_status && a.to_status !== a.from_status && a.to_status !== a.action ? ` → ${STATUS_LABEL[a.to_status as Incident['status']] ?? a.to_status}` : ''}</b>
                  <small>{actor(a)}{a.reason ? ` · ${a.reason}` : ''}</small>
                </button>
              </li>
            ))}
            {!log.length && !err && <li className="empty">No audit entries for this incident.</li>}
          </ol>
          <section className="blackbox-snap" aria-live="polite">
            <h3><History size={15} />{entry ? `As of ${time(entry.at)}` : 'State'}</h3>
            {snap ? (
              <dl>
                <dt>Status</dt><dd><span className={`status status--${snap.status}`}>{STATUS_LABEL[snap.status]}</span></dd>
                <dt>Priority</dt><dd>{snap.priority}</dd>
                <dt>Assignee</dt><dd>{name(snap.assignee_id)}</dd>
                <dt>Zone</dt><dd>{zoneById(snap.location.zone_id)?.name ?? 'Unknown zone'}</dd>
                <dt>Version</dt><dd>v{snap.version}</dd>
                <dt>Description</dt><dd>{snap.description}</dd>
              </dl>
            ) : <p className="empty">Pick a step on the left.</p>}
          </section>
        </div>
      )}
    </>
  )
}
