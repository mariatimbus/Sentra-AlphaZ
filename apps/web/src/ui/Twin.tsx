// M4-18: what-if planning on a private copy of the situation, drawn on its own map. Visually marked and never sent anywhere.
import { useMemo, useReducer, useState } from 'react'
import { FlaskConical, Plus, RotateCcw } from 'lucide-react'
import { reducer, Store, useStore, type State } from '../store'
import { apply, CROWDED, outcome, snapshot, WALK_M_PER_S, type Outcome, type Scenario } from '../twin'
import { VenueMap } from '../map/VenueMap'
import { ZONES, zoneById } from '../data/venue'
import { CATEGORY_LABEL, ROLE_LABEL } from '../theme'
import type { Category, Priority, Role } from '../types'

const ROLES: Role[] = ['medical_responder', 'security_responder', 'fire_safety', 'logistics']
const PRIORITIES: Priority[] = ['critical', 'urgent', 'normal', 'low']
const clock = (ms: number) => new Date(ms).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })

/** Reset = a fresh copy of the live situation, so the inner component is remounted with a new key. */
export function Twin({ active }: { active: boolean }) {
  const { s } = useStore()
  const [base, setBase] = useState(() => snapshot(s))
  return <Sandbox key={base.now} base={base} active={active} onReset={() => setBase(snapshot(s))} />
}

function Sandbox({ base, active, onReset }: { base: ReturnType<typeof snapshot>; active: boolean; onReset: () => void }) {
  const [t, td] = useReducer(reducer, base as State)
  const [log, setLog] = useState<string[]>([])
  const before = useMemo(() => outcome(base), [base])
  const after = outcome(t)
  const run = (sc: Scenario, label: string) => { td({ type: 'upsert', ...apply(t, sc) }); setLog((l) => [...l, label]) }
  return (
    <div className="admin-body twin">
      <p className="twin-banner" role="note"><FlaskConical size={16} />
        <span><b>What-if.</b> A private copy of the situation at {clock(base.now)}. Nothing here reaches the team, the map they see, or the server.
          {base.syntheticCrowd && ' No crowd forecasts from the AI service yet, so the crowd baseline is synthetic.'}</span>
        <button className="btn btn--ghost btn--sm" onClick={onReset}><RotateCcw size={13} />Start over from now</button>
      </p>
      <div className="twin-layout">
        <div className="twin-side">
          <Controls onRun={run} />
          {log.length > 0 && <ol className="twin-log" aria-label="Applied scenarios">{log.map((l, i) => <li key={i}>{l}</li>)}</ol>}
          <Compare before={before} after={after} />
        </div>
        <div className="twin-map">
          <Store.Provider value={{ s: t, d: td }}><VenueMap active={active} badge="WHAT-IF" /></Store.Provider>
        </div>
      </div>
    </div>
  )
}

function Controls({ onRun }: { onRun: (sc: Scenario, label: string) => void }) {
  const [zone, setZone] = useState(ZONES[0].id)
  const [percent, setPercent] = useState(40)
  const [role, setRole] = useState<Role>('medical_responder')
  const [count, setCount] = useState(2)
  const [cat, setCat] = useState<Category>('medical')
  const [prio, setPrio] = useState<Priority>('critical')
  const zoneName = zoneById(zone)?.name ?? 'zone'
  const zones = ZONES.map((z) => <option key={z.id} value={z.id}>{z.name}</option>)
  return (
    <div className="twin-controls">
      <form onSubmit={(e) => { e.preventDefault(); onRun({ kind: 'surge', zoneId: zone, percent }, `Crowd +${percent}% at ${zoneName}`) }}>
        <h3>Crowd surge</h3>
        <label className="field">Zone<select value={zone} onChange={(e) => setZone(e.target.value)}>{zones}</select></label>
        <label className="field">More people<select value={percent} onChange={(e) => setPercent(+e.target.value)}>{[20, 40, 60, 100].map((p) => <option key={p} value={p}>+{p}%</option>)}</select></label>
        <button className="btn"><Plus size={14} />Apply</button>
      </form>
      <form onSubmit={(e) => { e.preventDefault(); onRun({ kind: 'lose', role, count }, `${count} ${ROLE_LABEL[role].toLowerCase()} unreachable`) }}>
        <h3>Responders unreachable</h3>
        <label className="field">Role<select value={role} onChange={(e) => setRole(e.target.value as Role)}>{ROLES.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}</select></label>
        <label className="field">How many<select value={count} onChange={(e) => setCount(+e.target.value)}>{[1, 2, 3, 5].map((n) => <option key={n} value={n}>{n}</option>)}</select></label>
        <button className="btn"><Plus size={14} />Apply</button>
      </form>
      <form onSubmit={(e) => { e.preventDefault(); onRun({ kind: 'incident', zoneId: zone, category: cat, priority: prio }, `${prio} ${CATEGORY_LABEL[cat].toLowerCase()} incident at ${zoneName}`) }}>
        <h3>New incident</h3>
        <label className="field">Zone<select value={zone} onChange={(e) => setZone(e.target.value)}>{zones}</select></label>
        <label className="field">Department<select value={cat} onChange={(e) => setCat(e.target.value as Category)}>{Object.entries(CATEGORY_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        <label className="field">Priority<select value={prio} onChange={(e) => setPrio(e.target.value as Priority)}>{PRIORITIES.map((p) => <option key={p} value={p}>{p}</option>)}</select></label>
        <button className="btn"><Plus size={14} />Apply</button>
      </form>
    </div>
  )
}

function Compare({ before, after }: { before: Outcome; after: Outcome }) {
  const min = (v: number | null) => (v === null ? '—' : `${v.toFixed(1)} min`)
  const rows: [string, string, string, boolean][] = [
    [`Zones over ${CROWDED * 100}% capacity`, String(before.crowded.length), String(after.crowded.length), after.crowded.length > before.crowded.length],
    ['Incidents nobody can take', String(before.uncovered.length), String(after.uncovered.length), after.uncovered.length > before.uncovered.length],
    ['Median time to reach (incidents someone can take)', min(before.etaMin), min(after.etaMin), (after.etaMin ?? 0) > (before.etaMin ?? 0)],
    ['Responders available', String(before.available), String(after.available), after.available < before.available],
  ]
  return (
    <section className="twin-result" aria-live="polite">
      <table className="data-table">
        <thead><tr><th>Outcome</th><th>Now</th><th>What-if</th></tr></thead>
        <tbody>{rows.map(([k, a, b, worse]) => <tr key={k}><td>{k}</td><td className="num">{a}</td><td className={`num${worse ? ' is-worse' : ''}`}>{b}</td></tr>)}</tbody>
      </table>
      {after.uncovered.length > 0 && <ul className="notes">{after.uncovered.map((i) => <li key={i.id}>No eligible responder for {i.priority} {CATEGORY_LABEL[i.category].toLowerCase()} at {zoneById(i.location.zone_id)?.name ?? 'unknown zone'}.</li>)}</ul>}
      {after.crowded.length > 0 && <ul className="notes">{after.crowded.map((c) => <li key={c.zoneId}>{zoneById(c.zoneId)?.name ?? 'Zone'} at {Math.round(c.share * 100)}% of capacity.</li>)}</ul>}
      <p className="hint">Times assume walking at {WALK_M_PER_S} m/s in a straight line, so real routes take longer. Eligibility uses the same rules as dispatch: right role, available, position under 5 min old.</p>
    </section>
  )
}
