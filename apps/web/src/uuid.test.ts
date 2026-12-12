import { afterEach, expect, it, vi } from 'vitest'
import { uuid } from './uuid'

afterEach(() => vi.unstubAllGlobals())

it('makes RFC 4122 v4 ids even where crypto.randomUUID is missing (plain http pages)', () => {
  const real = globalThis.crypto
  vi.stubGlobal('crypto', { getRandomValues: real.getRandomValues.bind(real) }) // what an http://<lan-ip> page gets
  const ids = new Set(Array.from({ length: 200 }, () => uuid()))
  expect(ids.size).toBe(200)
  for (const id of ids) expect(id).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/)
})
