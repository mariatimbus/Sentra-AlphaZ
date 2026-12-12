import { describe, expect, it } from 'vitest'
import { encodeWristband, parseWristband } from './wristband'

describe('wristband token', () => {
  const token = 'aB3_-xYz0123456789abcdefghijklmn'
  it('round-trips through the tag text', () => {
    expect(parseWristband(encodeWristband(token))).toBe(token)
    expect(parseWristband(`  ${token}\n`)).toBe(token) // typed by a keyboard-style reader
  })
  it('rejects anything that is not a SENTRA token', () => {
    expect(parseWristband('04:A2:3B:11:22:33:44')).toBeNull() // a chip UID is not a credential
    expect(parseWristband('sentra:wb:short')).toBeNull()
    expect(parseWristband(`sentra:wb:${token}x`)).toBeNull()
    expect(parseWristband('https://example.com')).toBeNull()
  })
})
