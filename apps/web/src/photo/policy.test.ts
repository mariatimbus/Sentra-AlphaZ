import { describe, expect, it } from 'vitest'
import { paddedRegion, SCENES, suggest } from './policy'

describe('photo suggestions remain reviewable and abstain on uncertainty', () => {
  it.each([
    [0, 'fire_safety', 'critical'], [1, 'security', 'urgent'],
    [2, 'medical', 'critical'], [3, 'infrastructure', 'urgent'],
  ] as const)('maps scene %s to %s with %s priority', (index, category, priority) => {
    expect(suggest([{ label: SCENES[index].label, score: 0.8 }, { label: SCENES[4].label, score: 0.2 }])).toMatchObject({ category, priority, reviewOnly: false })
  })
  it('does not confidently label a low-score or closely matched scene', () => {
    expect(suggest([{ label: SCENES[0].label, score: 0.35 }, { label: SCENES[1].label, score: 0.34 }])?.reviewOnly).toBe(true)
    expect(suggest([{ label: SCENES[0].label, score: 0.55 }, { label: SCENES[1].label, score: 0.45 }])?.reviewOnly).toBe(true)
  })
  it('never treats an ordinary image as proof there is no emergency', () => {
    expect(suggest([{ label: SCENES[4].label, score: 0.99 }])?.reviewOnly).toBe(true)
    expect(suggest([{ label: 'unknown', score: 1 }])).toBeNull()
    expect(suggest([{ label: SCENES[0].label, score: NaN }])).toBeNull()
  })
})

describe('face redaction regions', () => {
  it('covers beyond a face and clamps at image edges', () => {
    expect(paddedRegion({ x: 10, y: 10, width: 100, height: 100 }, 120, 120)).toEqual({ x: 0, y: 0, width: 120, height: 120 })
    const r = paddedRegion({ x: 200, y: 200, width: 100, height: 100 }, 1000, 1000)
    expect(r.x).toBeLessThan(200); expect(r.y).toBeLessThan(200)
    expect(r.x + r.width).toBeGreaterThan(300); expect(r.y + r.height).toBeGreaterThan(300)
  })
})
