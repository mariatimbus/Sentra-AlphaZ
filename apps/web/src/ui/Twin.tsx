// M4-18: what-if planning on a private copy of the situation, drawn on its own map. Visually marked and never sent anywhere.
import { useMemo, useReducer, useState } from 'react'
import { FlaskConical, Plus, RotateCcw, TriangleAlert, UserX, Users } from 'lucide-react'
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
        <span><b>Practice mode.</b> Try “what if…” on a copy of the situation at {clock(base.now)}. Nothing here reaches the team or the real map.
          {base.syntheticCrowd && ' Crowd numbers are estimated.'}</span>
        <button className="btn btn--ghost btn--sm" onClick={onReset}><RotateCcw size={13} />Start over</button>
      </p>
      <div className="twin-layout">
        <div className="twin-side">
          <Controls onRun={run} />
          <Verdict before={before} after={after} log={log} />
        </div>
        <div className="twin-map">
          <Store.Provider value={{ s: t, d: td }}><VenueMap active={active} badge="WHAT-IF" /></Store.Provider>
        </div>
      </div>
    </div>
  )
}

type Kind = Scenario['kind']
const KINDS: [Kind, typeof Users, string, string][] = [
  ['surge', Users, 'A crowd gathers', 'More people in one zone'],
  ['lose', UserX, 'Staff unavailable', 'Responders can’t be reached'],
  ['incident', TriangleAlert, 'Something happens', 'A new incident appears'],
]

/** Step 1 pick what happens, step 2 fill in one sentence. */
function Controls({ onRun }: { onRun: (sc: Scenario, label: string) => void }) {
  const [kind, setKind] = useState<Kind>('surge')
  const [zone, setZone] = useState(ZONES[0].id)
  const [percent, setPercent] = useState(40)
  const [role, setRole] = useState<Role>('medical_responder')
  const [count, setCount] = useState(2)
  const [cat, setCat] = useState<Category>('medical')
  const [prio, setPrio] = useState<Priority>('critical')
  const zoneName = zoneById(zone)?.name ?? 'zone'
  const zoneSel = <select aria-label="Zone" value={zone} onChange={(e) => setZone(e.target.value)}>{ZONES.map((z) => <option key={z.id} value={z.id}>{z.name}</option>)}</select>
  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    if (kind === 'surge') onRun({ kind, zoneId: zone, percent }, `${percent}% more people at ${zoneName}`)
    else if (kind === 'lose') onRun({ kind, role, count }, `${count} ${ROLE_LABEL[role].toLowerCase()} unreachable`)
    else onRun({ kind, zoneId: zone, category: cat, priority: prio }, `${prio} ${CATEGORY_LABEL[cat].toLowerCase()} incident at ${zoneName}`)
  }
  return (
    <section className="twin-controls" aria-label="Build a scenario">
      <h3><b>1</b> What could happen?</h3>
      <div className="twin-kinds" role="radiogroup">
        {KINDS.map(([k, Icon, title, sub]) => (
          <button key={k} type="button" role="radio" aria-checked={kind === k} onClick={() => setKind(k)}><Icon size={20} /><b>{title}</b><small>{sub}</small></button>
        ))}
      </div>
      <h3><b>2</b> Say how</h3>
      <form onSubmit={submit}>
        {kind === 'surge' && <p>Add <select aria-label="More people" value={percent} onChange={(e) => setPercent(+e.target.value)}>{[20, 40, 60, 100].map((p) => <option key={p} value={p}>{p}%</option>)}</select> more people at {zoneSel}</p>}
        {kind === 'lose' && <p><select aria-label="How many" value={count} onChange={(e) => setCount(+e.target.value)}>{[1, 2, 3, 5].map((n) => <option key={n} value={n}>{n}</option>)}</select> <select aria-label="Role" value={role} onChange={(e) => setRole(e.target.value as Role)}>{ROLES.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}</select> can’t be reached</p>}
        {kind === 'incident' && <p>A <select aria-label="Priority" value={prio} onChange={(e) => setPrio(e.target.value as Priority)}>{PRIORITIES.map((p) => <option key={p} value={p}>{p}</option>)}</select> <select aria-label="Department" value={cat} onChange={(e) => setCat(e.target.value as Category)}>{Object.entries(CATEGORY_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select> incident at {zoneSel}</p>}
        <button className="btn btn--primary"><Plus size={14} />Try it</button>
      </form>
    </section>
  )
}

/** Step 3: one plain sentence first, then the numbers that changed. */
function Verdict({ before, after, log }: { before: Outcome; after: Outcome; log: string[] }) {
  const min = (v: number | null) => (v === null ? '—' : `${v.toFixed(1)} min`)
  const rows: [string, string, string, boolean, boolean][] = [
    [`Zones over ${CROWDED * 100}% full`, String(before.crowded.length), String(after.crowded.length), after.crowded.length > before.crowded.length, after.crowded.length !== before.crowded.length],
    ['Incidents nobody can take', String(before.uncovered.length), String(after.uncovered.length), after.uncovered.length > before.uncovered.length, after.uncovered.length !== before.uncovered.length],
    ['Time for help to arrive (median)', min(before.etaMin), min(after.etaMin), (after.etaMin ?? 0) > (before.etaMin ?? 0), after.etaMin !== before.etaMin],
    ['Responders available', String(before.available), String(after.available), after.available < before.available, after.available !== before.available],
  ]
  const worse = rows.filter((r) => r[3])
  const tone = !log.length ? 'idle' : worse.length ? 'bad' : 'ok'
  return (
    <section className="twin-result" aria-live="polite">
      <h3><b>3</b> What changes</h3>
      <p className={`twin-verdict is-${tone}`}>
        {tone === 'idle' ? 'Nothing yet. Pick what could happen above and press “Try it”.'
          : tone === 'bad' ? `Worse than now: ${worse.map((r) => r[0].toLowerCase()).join(', ')}.`
          : 'No effect on coverage. Help can still reach everyone.'}
      </p>
      {log.length > 0 && <ol className="twin-log" aria-label="Applied scenarios">{log.map((l, i) => <li key={i}>{l}</li>)}</ol>}
      {log.length > 0 && <table className="data-table">
        <thead><tr><th>Measure</th><th>Now</th><th>What-if</th></tr></thead>
        <tbody>{rows.map(([k, a, b, bad, changed]) => <tr key={k} className={changed ? 'is-changed' : undefined}><td>{k}</td><td className="num">{a}</td><td className={`num${bad ? ' is-worse' : ''}`}>{b}</td></tr>)}</tbody>
      </table>}
      {after.uncovered.length > 0 && <ul className="notes">{after.uncovered.map((i) => <li key={i.id}>No one can take the {i.priority} {CATEGORY_LABEL[i.category].toLowerCase()} incident at {zoneById(i.location.zone_id)?.name ?? 'unknown zone'}.</li>)}</ul>}
      {after.crowded.length > 0 && <ul className="notes">{after.crowded.map((c) => <li key={c.zoneId}>{zoneById(c.zoneId)?.name ?? 'Zone'} is {Math.round(c.share * 100)}% full.</li>)}</ul>}
      <p className="hint">Times assume walking at {WALK_M_PER_S} m/s in a straight line, so real routes take longer.</p>
    </section>
  )
}
