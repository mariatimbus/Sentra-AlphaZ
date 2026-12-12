import { useMemo, useState } from 'react'
import { SOURCES } from '../risk/lineup'
import { clock, LEVELS, peaks, riskSlots, STAFFING, STAGE_SIZE, STAGES, type Slot } from '../risk/score'
import './risk.css'

const DAYS = [8, 9, 10, 11, 12]
const times = (x: number) => `${x.toFixed(1)}×`

export function Risk() {
  const [day, setDay] = useState(9)
  const all = useMemo(() => riskSlots(), [])
  const slots = all.filter((s) => s.day === day)
  const at = new Map(slots.map((s) => [`${s.stage} ${s.start}`, s]))
  const hours = [...new Set(slots.map((s) => s.start))].sort((a, b) => a - b)
  return (
    <div className="admin-body risk">
      <p className="risk-warn" role="note"><b>Uncalibrated estimate.</b> From the published line-up and our assumptions. A person decides the staffing.</p>
      <div className="admin-filters">
        <label>Festival day<select value={day} onChange={(e) => setDay(+e.target.value)}>{DAYS.map((d) => <option key={d} value={d}>{d} July 2026</option>)}</select></label>
      </div>
      <div className="risk-chart">
        {STAGES.map((st) => (
          <div key={st} className="risk-row">
            <b>{st}</b>
            <ol aria-label={`${st}, medical load by half hour`}>
              {hours.map((t) => {
                const x = at.get(`${st} ${t}`)
                const label = x ? `${clock(t)} ${x.artist}: ${x.level}, ${times(x.medical)}, ${x.medics} medics` : `${clock(t)}: no set`
                return <li key={t} data-level={x?.level} style={{ height: x ? `${Math.min(100, (x.medical / 2.5) * 100)}%` : 0 }} title={label}><span className="sr-only">{label}</span></li>
              })}
            </ol>
          </div>
        ))}
        <div className="risk-axis" aria-hidden><span>{hours.length ? clock(hours[0]) : ''}</span><span>{hours.length ? clock(hours[Math.floor(hours.length / 2)]) : ''}</span><span>{hours.length ? clock(hours.at(-1)! + 30) : ''}</span></div>
        <p className="risk-legend">{LEVELS.map((l) => <span key={l.level} data-level={l.level}><i />{l.level}</span>)}<small>Bar height: medical load against that stage’s usual half hour.</small></p>
      </div>
      <h2>Peaks</h2>
      <ul className="risk-peaks">
        {peaks(slots).map((p) => (
          <li key={p.stage + p.start} data-level={p.level}>
            <header><b>{clock(p.start)}–{clock(p.end)}</b><span>{p.stage}</span><em data-level={p.level}>{p.level}</em></header>
            <dl><div><dt>Medics</dt><dd>{p.medics}</dd></div><div><dt>Security</dt><dd>{p.guards}</dd></div></dl>
            <p>Up to {times(p.medical)} this stage’s usual medical load, {times(p.security)} security.</p>
            <small>{p.artists.join(', ')}</small>
          </li>
        ))}
        {!peaks(slots).length && <li>No half hour reaches High on this day.</li>}
      </ul>
      <details className="risk-more">
      <summary>Half-hour table, rules and sources</summary>
      <p className="hint">No real incident history, audience age or streaming figures are used.</p>
      <div className="table-wrap">
        <table className="admin-table risk-table">
          <thead><tr><th>Time</th>{STAGES.map((st) => <th key={st}>{st}</th>)}</tr></thead>
          <tbody>{hours.map((t) => <tr key={t}><th scope="row">{clock(t)}</th>{STAGES.map((st) => <Cell key={st} stage={st} s={at.get(`${st} ${t}`)} />)}</tr>)}</tbody>
        </table>
      </div>
      <h2>How it is worked out</h2>
      <p className="hint">Load = assumed stage size × how full it gets at that hour × late-night factor × the genre profile (energy, mosh pit, alcohol). Genres are assigned by the team and not verified.</p>
      <p className="hint">Assumed stage sizes: {STAGES.map((st) => `${st} ${STAGE_SIZE[st].toLocaleString('en-GB')}`).join(', ')}. One medic per {STAFFING.loadPerMedic.toLocaleString('en-GB')} load (at least {STAFFING.minMedics}), one security agent per {STAFFING.loadPerGuard.toLocaleString('en-GB')} (at least {STAFFING.minSecurity}).</p>
      <p className="hint">Level, against the same stage’s median half hour: {LEVELS.filter((l) => l.from).map((l) => `${l.level} from ${times(l.from)}`).join(', ')}.</p>
      <p className="hint">Timetable: <a href={SOURCES.primary} target="_blank" rel="noreferrer">festivawl.com</a>, compared with {SOURCES.crossCheck.map((u, i) => <span key={u}>{i > 0 && ' and '}<a href={u} target="_blank" rel="noreferrer">{new URL(u).hostname.replace('www.', '')}</a></span>)}. The sources differ on some slots.</p>
      </details>
    </div>
  )
}

function Cell({ s, stage }: { s?: Slot; stage: string }) {
  if (!s) return <td data-label={stage}>—</td>
  return (
    <td data-label={stage} data-level={s.level} title={s.note}>
      <b>{s.artist}{s.note && ' (disputed)'}</b>
      <span>{s.level} · medical {times(s.medical)} · {s.medics} med / {s.guards} sec</span>
    </td>
  )
}
