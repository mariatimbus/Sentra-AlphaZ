import { describe, expect, it } from 'vitest'
import { alertsOf, ESCALATE_AFTER_MS, initialState, rankCandidates, reducer, guestMay, type Action } from './store'

const NOW = Date.parse('2026-12-09T20:00:00Z')

describe('command center store', () => {
  it('ranks only reachable, matching responders and explains exclusions', () => {
    const s = initialState(NOW)
    const medical = s.incidents[0]
    const { candidates, excluded } = rankCandidates(medical, s.staff, NOW)
    expect(candidates.length).toBeGreaterThan(0)
    expect(candidates.every((c) => c.staff.roles.includes('medical_responder') && c.staff.status === 'available')).toBe(true)
    expect(candidates[0].distance).toBeLessThanOrEqual(candidates.at(-1)!.distance)
    expect(excluded.some((e) => e.reason === 'Busy on another incident')).toBe(true)
  })

  it('filters never hide critical alerts; only acknowledgement does', () => {
    let s = initialState(NOW)
    const critical = s.incidents.find((i) => i.priority === 'critical')!
    s = reducer(s, { type: 'toggle_category', value: 'logistics' })
    expect(alertsOf(s).map((i) => i.id)).toContain(critical.id)
    s = reducer(s, { type: 'ack_alert', incidentId: critical.id })
    expect(alertsOf(s).map((i) => i.id)).not.toContain(critical.id)
  })

  it('refuses to assign a stale responder and keeps the incident unchanged', () => {
    const s = initialState(NOW)
    const stale = s.staff.find((p) => p.status === 'offline_unknown')!
    const next = reducer(s, { type: 'dispatch', incidentId: s.incidents[1].id, staffId: stale.id, override: true })
    expect(next.error).toMatch(/unreachable/)
    expect(next.incidents[1]).toBe(s.incidents[1])
  })

  it('assigns, marks the responder busy and records the human decision', () => {
    const s = initialState(NOW)
    const inc = s.incidents[0]
    const pick = rankCandidates(inc, s.staff, NOW).candidates[0].staff
    const next = reducer(s, { type: 'dispatch', incidentId: inc.id, staffId: pick.id, override: false })
    expect(next.incidents[0]).toMatchObject({ status: 'assigned', assignee_id: pick.id, version: 2 })
    expect(next.staff.find((p) => p.id === pick.id)!.status).toBe('busy')
    expect(next.timeline.at(-1)!.label).toMatch(/Accepted proposal/)
  })

  it('blocks assignment while the hub is lost', () => {
    let s = reducer(initialState(NOW), { type: 'set_network', value: 'hub_lost' })
    s = reducer(s, { type: 'dispatch', incidentId: s.incidents[0].id, staffId: s.staff[0].id, override: false })
    expect(s.error).toMatch(/Hub unreachable/)
  })

  it('auto-escalates an unacknowledged critical incident after the timer', () => {
    const s = initialState(NOW)
    const next = reducer(s, { type: 'tick', now: NOW + ESCALATE_AFTER_MS, rand: 0.9 })
    expect(next.incidents[0].status).toBe('escalated')
  })
})

describe('chat delivery', () => {
  it('keeps messages queued while the hub is offline and delivers them once it is back', async () => {
    const { ME } = await import('./data/chat')
    let s = reducer(initialState(NOW), { type: 'set_network', value: 'hub_lost' })
    s = reducer(s, { type: 'send_message', to: { channel: 'general' }, body: '  On my way ', priority: 'normal' })
    const mine = () => s.messages.filter((m) => m.sender_id === ME && m.channel_id === 'general').at(-1)!
    expect(mine().body).toBe('On my way')
    s = reducer(s, { type: 'tick', now: NOW + 1000, rand: 0.5 })
    expect(mine().delivery_state).toBe('queued')
    s = reducer(s, { type: 'set_network', value: 'hub_online' })
    s = reducer(s, { type: 'tick', now: NOW + 2000, rand: 0.5 })
    s = reducer(s, { type: 'tick', now: NOW + 3000, rand: 0.5 })
    expect(mine().delivery_state).toBe('delivered')
    expect(reducer(s, { type: 'send_message', to: { channel: 'general' }, body: '   ', priority: 'normal' }).messages).toBe(s.messages)
  })
  it('expires a message that never found a path', async () => {
    let s = reducer(initialState(NOW), { type: 'set_network', value: 'hub_lost' })
    s = reducer(s, { type: 'send_message', to: { recipient: s.staff[0].id }, body: 'Where are you?', priority: 'urgent' })
    s = reducer(s, { type: 'tick', now: NOW + 16 * 60_000, rand: 0.5 })
    expect(s.messages.at(-1)!.delivery_state).toBe('expired')
  })
})

describe('report location', () => {
  it('a pinned or GPS report keeps its point and lands in the zone around it', async () => {
    const { ZONES, zoneAt, toXZ } = await import('./data/venue')
    const main = ZONES.find((z) => z.short === 'MAIN')!
    expect(zoneAt(main.x, main.z).id).toBe(main.id)
    let s = initialState(NOW)
    s = reducer(s, { type: 'pin', active: true })
    s = reducer(s, { type: 'pin', active: false, at: [main.x, main.z] })
    expect(s.pinning).toBe(false)
    s = reducer(s, { type: 'create_incident', category: 'medical', priority: 'urgent', zoneId: main.id, description: 'Person down', at: { x: main.x, z: main.z, accuracy: 8, source: 'gps' } })
    const loc = s.incidents[0].location
    expect(loc).toMatchObject({ zone_id: main.id, accuracy_m: 8, source: 'gps' })
    const [x, z] = toXZ(loc.coordinates!)
    expect(Math.hypot(x - main.x, z - main.z)).toBeLessThan(0.5)
  })
})

describe('author name', () => {
  it('writes messages under the signed-in account, not the demo supervisor', () => {
    let s = initialState(NOW, false, 'Maria T.')
    s = reducer(s, { type: 'send_message', to: { channel: 'general' }, body: 'hi', priority: 'normal' })
    expect(s.staff.find((p) => p.id === s.messages.at(-1)!.sender_id)!.display_name).toBe('Maria T. · Sup')
  })
})

describe('guest mode', () => {
  it('lets a guest look around but never change anything or write a message', () => {
    for (const t of ['select_incident', 'select_zone', 'toggle_layer', 'read', 'tick'] as const) expect(guestMay({ type: t } as Action)).toBe(true)
    for (const t of ['send_message', 'create_incident', 'dispatch', 'set_status', 'ack_alert', 'pin', 'upsert', 'sync'] as const) expect(guestMay({ type: t } as Action)).toBe(false)
    expect(guestMay({ type: 'red_vote' } as Action)).toBe(true) // runs on the guest's own simulation
  })
})
