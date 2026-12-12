import jsQR from 'jsqr'
import qrcode from 'qrcode-generator'
import { expect, test } from 'vitest'
import { ZONES } from '../data/venue'
import { initialState, reducer } from '../store'
import { isExpired, makeReport, statusOf, UNDO_MS } from './outbox'
import { parseZoneCode, zoneCode } from './zone'

test('every zone code reads back to its own zone, scanned or typed; anything else is refused', () => {
  for (const z of ZONES) {
    expect(parseZoneCode(zoneCode(z.short))?.id).toBe(z.id)
    expect(parseZoneCode(` ${z.short.toLowerCase()} `)?.id).toBe(z.id)
  }
  expect(new Set(ZONES.map((z) => z.short.toUpperCase())).size).toBe(ZONES.length)
  expect(parseZoneCode('https://example.com')).toBeNull()
})

test('SOS leaves at once with the scanned position; quick reports can be undone; old ones expire', () => {
  const now = Date.parse('2026-07-10T22:00:00Z'), scan = { zoneId: ZONES[1].id, at: '2026-07-10T21:59:36.000Z' }
  const sos = makeReport('sos', scan, 'me', now)
  expect(sos).toMatchObject({ category: 'other', priority: 'critical', sendAfter: now, location: { zone_id: ZONES[1].id, source: 'qr', observed_at: scan.at } })
  expect(makeReport('medical', null, 'me', now)).toMatchObject({ sendAfter: now + UNDO_MS, location: { zone_id: null, source: 'unknown' } })
  expect(isExpired(sos, now + 3600_001)).toBe(true)
  expect(statusOf(sos, [])).toBe('Waiting')
})

test('a report without a zone is accepted once, and is only Confirmed after somebody acts on it', () => {
  const sos = makeReport('sos', null, 'me', Date.now())
  const action = { type: 'create_incident' as const, id: sos.id, category: sos.category, priority: sos.priority, description: sos.description, zoneId: null, location: sos.location }
  let s = reducer(initialState(Date.now()), action)
  s = reducer(s, action)
  expect(s.incidents.filter((i) => i.id === sos.id)).toHaveLength(1)
  const sent = { ...sos, state: 'sent' as const }
  expect(statusOf(sent, s.incidents)).toBe('Sent')
  expect(statusOf(sent, s.incidents.map((i) => ({ ...i, status: 'acknowledged' as const })))).toBe('Confirmed')
})

test('the printed code is readable by the scanner', () => {
  for (const z of ZONES) {
    const q = qrcode(0, 'H'); q.addData(zoneCode(z.short)); q.make()
    const cell = 4, quiet = 16, size = q.getModuleCount() * cell + 2 * quiet
    const px = new Uint8ClampedArray(size * size * 4).fill(255)
    for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
      const r = Math.floor((y - quiet) / cell), c = Math.floor((x - quiet) / cell)
      if (r >= 0 && c >= 0 && r < q.getModuleCount() && c < q.getModuleCount() && q.isDark(r, c)) px.set([0, 0, 0], (y * size + x) * 4)
    }
    expect(parseZoneCode(jsQR(px, size, size)!.data)?.id).toBe(z.id)
  }
})
