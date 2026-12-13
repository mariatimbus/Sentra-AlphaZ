// Stalls and bars: where the people are right now and in 15 minutes, so restocking goes to the right place first.
import { useMemo } from 'react'
import { ArrowDown, ArrowRight, ArrowUp } from 'lucide-react'
import { simulatedCrowd } from '../crowdModel'
import { useStore } from '../store'
import { POIS } from '../data/pois'
import { ZONES } from '../data/venue'
import { refillRows, type Level } from '../refill'

const WORD: Record<Level, string> = { now: 'Refill now', soon: 'Soon', quiet: 'Quiet' }
const TREND = { rising: [ArrowUp, 'filling up'], steady: [ArrowRight, 'steady'], falling: [ArrowDown, 'emptying'] } as const
const VENDORS = POIS.filter((p) => p.category === 'restaurant' || p.category === 'experience')

export function Refill() {
  const { s } = useStore()
  // no forecasts from the AI service yet: show the simulated crowd, and say so (as the what-if does)
  const synthetic = s.crowd.length === 0
  const crowd = useMemo(() => (synthetic ? simulatedCrowd(s.now) : s.crowd), [synthetic, s.crowd, Math.floor(s.now / 300_000)])
  const rows = useMemo(() => refillRows(crowd, VENDORS), [crowd])
  const zones = ZONES.map((z) => ({ z, c: crowd.filter((c) => c.zone_id === z.id && c.estimated_count !== null).sort((a, b) => b.observed_at.localeCompare(a.observed_at))[0] }))
    .filter((x) => x.c).sort((a, b) => b.c!.estimated_count! / b.z.capacity - a.c!.estimated_count! / a.z.capacity).slice(0, 6)
  if (!zones.length) return <div className="admin-body refill"><p className="hint">No crowd estimate yet. This fills in as soon as the first forecast arrives.</p></div>
  return (
    <div className="admin-body refill">
      <p className="risk-warn" role="note"><b>Estimate.</b>{synthetic && ' No forecasts from the AI service yet, so the crowd below is simulated from a typical festival-day pattern (stages fill at night, food at mealtimes, camping by day).'} Crowd forecasts spread to the stalls around them. It shows where people are, not what is left on the shelf.</p>
      <h3>Busiest areas</h3>
      <ul className="refill-zones">{zones.map(({ z, c }) => {
        const share = c!.estimated_count! / z.capacity
        return <li key={z.id}><span>{z.name}</span><i style={{ '--w': `${Math.min(100, Math.round(share * 100))}%` } as React.CSSProperties} /><b>{Math.round(share * 100)}%</b></li>
      })}</ul>
      <h3>Stalls and bars, busiest first</h3>
      <table className="data-table">
        <thead><tr><th>Stall</th><th>People nearby</th><th>In 15 min</th><th>Do</th></tr></thead>
        <tbody>{rows.slice(0, 25).map(({ poi, people, trend, level }) => {
          const [Icon, word] = TREND[trend]
          return <tr key={poi.id}><td>{poi.num !== undefined ? `#${poi.num} ` : ''}{poi.name}</td><td className="num">~{people.toLocaleString('en-GB')}</td>
            <td><Icon size={14} /> {word}</td><td><span className={`refill-tag is-${level}`}>{WORD[level]}</span></td></tr>
        })}</tbody>
      </table>
    </div>
  )
}
