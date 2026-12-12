import { ZONES, zoneById } from '../data/venue'

// Living QR: a printed code per zone. It holds only the zone's short name, so it is readable with no network.
const PREFIX = 'SENTRA:Z:'
export const zoneCode = (short: string) => PREFIX + short
/** Accepts the scanned code or the short name typed by hand (the fallback when the camera cannot read in the dark). */
export function parseZoneCode(text: string) {
  const t = text.trim().toUpperCase()
  const short = t.startsWith(PREFIX) ? t.slice(PREFIX.length) : t
  return ZONES.find((z) => z.short.toUpperCase() === short) ?? null
}

export interface LastZone { zoneId: string; at: string }
const KEY = 'sentra:lastZone'
export function loadLastZone(): LastZone | null {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? 'null') as LastZone | null
    return v && zoneById(v.zoneId) && !Number.isNaN(Date.parse(v.at)) ? v : null
  } catch { return null }
}
export const saveLastZone = (v: LastZone) => localStorage.setItem(KEY, JSON.stringify(v))
