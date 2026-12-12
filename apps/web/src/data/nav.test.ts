import { describe, expect, it } from 'vitest'
import { NAV_EDGES, NAV_NODES, route } from './nav'
import { POIS, searchPois } from './pois'

describe('navigation graph', () => {
  it('every node is reachable from the entrance', () => {
    const seen = new Set(['ent']), stack = ['ent']
    while (stack.length) { const u = stack.pop()!; for (const [a, b] of NAV_EDGES) { const n = a === u ? b : b === u ? a : null; if (n && !seen.has(n)) { seen.add(n); stack.push(n) } } }
    expect([...seen].sort()).toEqual(Object.keys(NAV_NODES).sort())
  })
  it('routes along walkways, never shorter than the straight line', () => {
    const main = POIS.find((p) => p.name === 'Main Stage')!, tram = POIS.find((p) => p.name === 'Tram Stage')!
    const r = route([tram.x, tram.z], [main.x, main.z])
    const straight = Math.hypot(main.x - tram.x, main.z - tram.z)
    expect(r.metres).toBeGreaterThanOrEqual(straight)
    expect(r.metres).toBeLessThan(straight * 1.8)
    expect(r.minutes).toBeCloseTo(r.metres / 1.3 / 60)
  })
})

describe('points of interest', () => {
  it('search ignores case and diacritics and matches legend numbers', () => {
    expect(searchPois('pescaria').map((p) => p.name)).toContain('Pescăria lui Matei')
    expect(searchPois('7', new Set(['restaurant'])).map((p) => p.name)).toEqual(['Burgr Factory'])
  })
})

describe('walk collision', () => {
  it('blocks the hospital and leaves the plaza open', async () => {
    const { blocked } = await import('./solids')
    const { iso } = await import('./venue')
    expect(blocked(...iso([1150, 935]))).toBe(true)
    expect(blocked(...iso([600, 600]))).toBe(false)
  })
})
