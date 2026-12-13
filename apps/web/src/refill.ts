// Where is the crowd, so a stall knows whether to restock now. Estimates only: zone forecasts spread to nearby stalls.
import { ZONES } from './data/venue'
import type { Poi } from './data/pois'
import type { CrowdForecast } from './types'

export type Level = 'now' | 'soon' | 'quiet'
export interface Row { poi: Poi; people: number; trend: 'rising' | 'steady' | 'falling'; level: Level }

const REACH_M = 120 // a zone's crowd counts for a stall with weight exp(-distance / REACH_M)

/** People per zone at one forecast horizon, newest forecast per zone; forecasts with no estimate are skipped. */
function counts(crowd: CrowdForecast[], horizon: number) {
  const m = new Map<string, CrowdForecast>()
  for (const c of crowd) {
    if (c.horizon_minutes !== horizon || c.estimated_count === null) continue
    const old = m.get(c.zone_id)
    if (!old || c.observed_at > old.observed_at) m.set(c.zone_id, c)
  }
  return m
}
const around = (p: Poi, m: Map<string, CrowdForecast>) =>
  ZONES.reduce((n, z) => n + (m.get(z.id)?.estimated_count ?? 0) * Math.exp(-Math.hypot(z.x - p.x, z.z - p.z) / REACH_M), 0)

/** Busiest first. Level is relative to the busiest stall (shortcut: no sales data, so "refill now" means "most people nearby"). */
export function refillRows(crowd: CrowdForecast[], pois: Poi[]): Row[] {
  // nearest horizon we have; the trend needs a 15 min one, otherwise it is steady
  const [h0] = [5, 10, 15].filter((h) => counts(crowd, h).size)
  const soon = counts(crowd, h0 ?? 10), later = counts(crowd, 15)
  const now = pois.map((poi) => ({ poi, people: around(poi, soon), ahead: later.size ? around(poi, later) : around(poi, soon) }))
  const top = Math.max(1, ...now.map((r) => r.people))
  return now.map(({ poi, people, ahead }): Row => ({
    poi, people: Math.round(people),
    trend: ahead > people * 1.1 ? 'rising' : ahead < people * 0.9 ? 'falling' : 'steady',
    level: people / top >= 0.66 ? 'now' : people / top >= 0.33 ? 'soon' : 'quiet',
  })).sort((a, b) => b.people - a.people)
}
