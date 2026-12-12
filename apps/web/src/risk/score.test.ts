import { expect, test } from 'vitest'
import { genreOf, TIMETABLE } from './lineup'
import { peaks, riskSlots, sets, STAGE_SIZE, toMin } from './score'

test('timetable parses into ordered, positive sets on known stages', () => {
  expect(sets.length).toBeGreaterThan(130)
  for (const s of sets) {
    expect(STAGE_SIZE[s.stage], s.stage).toBeDefined()
    expect(s.end, `${s.day} ${s.artist}`).toBeGreaterThan(s.start)
  }
  expect(TIMETABLE).toHaveLength(13) // 8 Jul had only Essence; the rest had three stages
  expect(toMin('01:20')).toBe(25 * 60 + 20)
})

test('a heavy late main-stage set needs more staff than an early one; no half hour is counted twice', () => {
  const slots = riskSlots()
  const keys = slots.map((s) => `${s.day} ${s.stage} ${s.start}`)
  expect(new Set(keys).size).toBe(keys.length)
  const at = (artist: string) => slots.find((s) => s.artist === artist && s.stage === 'Main Stage')!
  expect(at('Yeat').medical).toBeGreaterThan(at('Calinacho').medical)
  expect(at('Yeat').medics).toBeGreaterThan(at('Calinacho').medics)
  expect(at('Yeat').level).toBe('Very high')
  expect(genreOf('Somebody New', 'Main Stage')).toBe('unknown')
  expect(peaks(slots.filter((s) => s.day === 10))[0].stage).toBe('Main Stage')
})
