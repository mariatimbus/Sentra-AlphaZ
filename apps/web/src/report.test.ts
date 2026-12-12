import { describe, expect, it } from 'vitest'
import { buildReport, incidentsCsv, sha256, verifyReport } from './report'
import { initialState } from './store'

const s = initialState(Date.parse('2026-12-09T20:00:00Z'))
const make = () => buildReport({ event_id: 'e', generated_at: '2026-12-09T20:00:00.000Z', data_source: 'simulation', analytics: null, incidents: s.incidents, timeline: s.timeline })

describe('verifiable report export', () => {
  it('hashes like the standard SHA-256 (FIPS 180-2 vectors, UTF-8, block edges)', () => {
    const v: [string, string][] = [
      ['', 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'],
      ['abc', 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'],
      ['abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq', '248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1'],
      ['Ș'.repeat(100), '9bedc1024bc8b149c41150015327fca7d590b5b8095ef71427ef8e201c8e29f0'],
      ['x'.repeat(64), '7ce100971f64e7001e8fe5a51973ecdfe1ced42befe7ee8d5fd6219506b5393c'],
    ]
    for (const [t, h] of v) expect(sha256(t)).toBe(h)
  })
  it('a fresh report and its CSV verify', () => {
    const { json, csv } = make()
    expect(verifyReport(json, csv)).toMatchObject({ ok: true })
  })
  it('any change to the report or the CSV is caught', () => {
    const { json, csv } = make()
    expect(verifyReport(json.replace('"critical"', '"low"'), csv)).toMatchObject({ ok: false })
    expect(verifyReport(json, csv.replace('medical', 'security'))).toMatchObject({ ok: false })
    expect(verifyReport('{}')).toMatchObject({ ok: false, reason: 'This is not a SENTRA report.' })
  })
  it('quotes text a spreadsheet would run as a formula', () => {
    const inc = { ...s.incidents[0], description: '=HYPERLINK("x")' }
    expect(incidentsCsv([inc])).toContain(`"'=HYPERLINK(""x"")"`)
  })
})
