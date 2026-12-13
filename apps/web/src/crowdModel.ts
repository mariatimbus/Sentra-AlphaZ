// Stand-in for forecasts when the AI service has none: an assumed festival-day pattern by time of day, per kind of zone.
// shortcut: no real attendance counts from a past edition are in the repo, so this is a hand-set curve, not their data;
// replace `ratio` with last year's hourly counts per zone when they exist.
import { ZONES, EVENT_ID, type Zone } from './data/venue'
import type { CrowdForecast } from './types'

const bump = (h: number, at: number, width: number) => { const d = Math.min(Math.abs(h - at), 24 - Math.abs(h - at)); return Math.exp(-(d * d) / (2 * width * width)) }
const PEAK: Record<Zone['kind'], number> = { stage: 0.9, hospitality: 0.7, gate: 0.6, service: 0.35, camp: 0.6, parking: 0.65 }

/** Share of a zone's capacity that is full at local hour `h` (0–24). */
export function ratio(z: Zone, h: number): number {
  const night = 0.08 + 0.92 * bump(h, 23.5, 3)
  if (z.short === 'FOOD') return PEAK.hospitality * Math.max(0.2, 0.6 * bump(h, 13, 1.8) + 0.9 * bump(h, 20.5, 2.2), night * 0.6)
  if (z.kind === 'stage' || z.kind === 'hospitality') return PEAK[z.kind] * night
  if (z.kind === 'camp') return PEAK.camp * (1 - 0.6 * night)
  if (z.kind === 'gate' || z.kind === 'parking') return PEAK[z.kind] * Math.max(0.15, bump(h, 18, 2.5))
  return PEAK.service
}

/** Forecasts for the next 5, 10 and 15 minutes from `now`, shaped like the service's. */
export function simulatedCrowd(now: number): CrowdForecast[] {
  const hourAt = (ms: number) => { const d = new Date(ms); return d.getHours() + d.getMinutes() / 60 }
  return ZONES.flatMap((z) => ([5, 10, 15] as const).map((horizon_minutes): CrowdForecast => {
    const target = now + horizon_minutes * 60_000
    return {
      event_id: EVENT_ID, zone_id: z.id, observed_at: new Date(now).toISOString(), target_at: new Date(target).toISOString(), horizon_minutes,
      estimated_count: Math.round(z.capacity * ratio(z, hourAt(target))), capacity: z.capacity, uncertainty: Math.round(z.capacity * 0.08),
      source: 'synthetic', quality: 'known', model_version: 'sim-pattern-0.1', simulation: true,
    }
  }))
}
