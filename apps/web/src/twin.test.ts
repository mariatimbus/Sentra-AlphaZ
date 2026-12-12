import { describe, expect, it } from 'vitest'
import { initialState, reducer } from './store'
import { apply, outcome, snapshot } from './twin'
import { ZONES } from './data/venue'

describe('digital twin', () => {
  const now = Date.now()
  const real = initialState(now)

  it('works on a copy: the live state is untouched', () => {
    const t = snapshot(real, now)
    const change = apply(t, { kind: 'lose', role: 'medical_responder', count: 2 })
    reducer(t, { type: 'upsert', staff: change.staff })
    expect(change.staff).toHaveLength(2)
    expect(real.staff.filter((p) => p.roles.includes('medical_responder') && p.status === 'available')).toHaveLength(3)
    expect(t.live).toBe(false)
  })

  it('losing every medic leaves a new medical incident uncovered', () => {
    let t: ReturnType<typeof snapshot> = snapshot(real, now)
    for (const sc of [{ kind: 'lose', role: 'medical_responder', count: 10 }, { kind: 'incident', zoneId: ZONES[0].id, category: 'medical', priority: 'critical' }] as const) {
      const ch = apply(t, sc)
      t = { ...reducer(t, { type: 'upsert', staff: ch.staff, incidents: ch.incidents }), syntheticCrowd: t.syntheticCrowd }
    }
    expect(outcome(t).uncovered.some((i) => i.category === 'medical' && i.priority === 'critical')).toBe(true)
  })

  it('a surge pushes the zone over capacity', () => {
    const t = snapshot(real, now)
    const zone = t.crowd.find((c) => c.estimated_count !== null)!
    const crowd = apply(t, { kind: 'surge', zoneId: zone.zone_id, percent: 300 }).crowd!
    expect(outcome({ ...t, crowd }).crowded.map((c) => c.zoneId)).toContain(zone.zone_id)
  })
})
