import { describe, expect, it } from 'vitest'
import { refillRows } from './refill'
import { POIS } from './data/pois'
import { ZONES } from './data/venue'
import type { CrowdForecast } from './types'

const f = (zone_id: string, n: number | null, h: 5 | 15 = 5): CrowdForecast => ({ event_id: 'e', zone_id, observed_at: '2026-07-09T10:00:00Z', target_at: '', horizon_minutes: h, estimated_count: n, capacity: 1000, uncertainty: null, source: 'synthetic', quality: 'known', model_version: 't', simulation: true })
const stalls = POIS.filter((p) => p.category === 'restaurant')

describe('refillRows', () => {
  it('puts the stalls beside the crowd first and marks them refill-now', () => {
    const main = ZONES[0]
    const rows = refillRows([f(main.id, 20000)], stalls)
    const d = (r: (typeof rows)[0]) => Math.hypot(r.poi.x - main.x, r.poi.z - main.z)
    expect(d(rows[0])).toBeLessThan(d(rows.at(-1)!))
    expect(rows[0].level).toBe('now')
  })
  it('ignores forecasts without an estimate and flags a growing crowd', () => {
    const z = ZONES[2].id
    expect(refillRows([f(z, null)], stalls).every((r) => r.people === 0)).toBe(true)
    expect(refillRows([f(z, 1000), f(z, 3000, 15)], stalls)[0].trend).toBe('rising')
  })
})
