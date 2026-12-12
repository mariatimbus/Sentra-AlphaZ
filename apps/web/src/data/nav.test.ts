import { describe, expect, it } from 'vitest'
import { route, walkCost, type Route } from './nav'
import { iso } from './venue'
import { POIS, searchPois } from './pois'

describe('walking routes', () => {
  const byName = (n: string) => POIS.find((p) => p.name === n)!
  const onWalkway = (r: Route) => r.points.slice(1).every((b, i) => {
    const a = r.points[i], n = Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]))
    return Array.from({ length: n - 1 }, (_, k) => walkCost(a[0] + ((b[0] - a[0]) * (k + 1)) / n, a[1] + ((b[1] - a[1]) * (k + 1)) / n)).every((c) => c > 0)
  })
  it('reaches every place from the entrance without crossing islands, lawns or buildings', () => {
    const ent = byName('Beach Please entrance')
    for (const p of POIS) {
      const r = route([ent.x, ent.z], [p.x, p.z])
      expect(r.points.length, p.name).toBeGreaterThan(1)
      expect(onWalkway(r), p.name).toBe(true)
    }
  })
  it('keeps to the paved walkway inside the plaza', () => {
    const r = route(iso([800, 330]), iso([470, 600]))
    expect(r.points.every((p) => walkCost(...p) === 1)).toBe(true)
  })
  it('is never shorter than the straight line, nor a wild detour', () => {
    const main = byName('Main Stage'), tram = byName('Tram Stage')
    const r = route([tram.x, tram.z], [main.x, main.z])
    const straight = Math.hypot(main.x - tram.x, main.z - tram.z)
    expect(r.metres).toBeGreaterThanOrEqual(straight * 0.95)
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
