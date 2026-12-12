import { describe, expect, it } from 'vitest'
import { ratio, simulatedCrowd } from './crowdModel'
import { ZONES } from './data/venue'

const main = ZONES.find((z) => z.short === 'MAIN')!, camp = ZONES.find((z) => z.short === 'CAMP')!
describe('simulatedCrowd', () => {
  it('fills the stages at night and the camp by day', () => {
    expect(ratio(main, 23.5)).toBeGreaterThan(ratio(main, 12) * 4)
    expect(ratio(camp, 11)).toBeGreaterThan(ratio(camp, 23.5))
  })
  it('gives every zone three horizons, never above capacity', () => {
    const f = simulatedCrowd(new Date(2026, 6, 9, 22, 0).getTime())
    expect(f).toHaveLength(ZONES.length * 3)
    expect(f.every((c) => c.estimated_count! <= c.capacity)).toBe(true)
    const at = (h: number) => f.find((c) => c.zone_id === main.id && c.horizon_minutes === h)!.estimated_count!
    expect(at(15)).toBeGreaterThan(at(5)) // still filling before the night peak
  })
})
