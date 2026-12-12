// M4-18 digital twin: what-if scenarios on a private copy of the situation. Nothing here reaches the store the team uses or the backend.
import type { Category, CrowdForecast, Incident, Priority, Role, Staff } from './types'
import { isOpen, isStale, rankCandidates, type State } from './store'
import { seed } from './data/seed'
import { EVENT_ID, zoneById } from './data/venue'

export const WALK_M_PER_S = 1.2 // brisk walk through a crowd; straight-line distance, so real routes take longer
export const CROWDED = 0.9 // share of capacity at which a zone counts as overcrowded

/** The twin starts as a copy of the live situation. Without forecasts from the AI service the crowd baseline is synthetic and says so. */
export function snapshot(s: State, now = Date.now()): State & { syntheticCrowd: boolean } {
  const syntheticCrowd = s.crowd.length === 0
  return {
    ...s, now, live: false, simRunning: false, network: 'hub_online', error: null, selectedIncident: null, selectedZone: null,
    layers: ['crowd', 'staff', 'incidents'], crowd: syntheticCrowd ? seed(now).crowd : s.crowd, syntheticCrowd,
  }
}

export type Scenario =
  | { kind: 'surge'; zoneId: string; percent: number }
  | { kind: 'lose'; role: Role; count: number }
  | { kind: 'incident'; zoneId: string; category: Category; priority: Priority }

/** What a scenario changes, as data the twin's own reducer can apply. */
export function apply(t: State, sc: Scenario): { crowd?: CrowdForecast[]; staff?: Staff[]; incidents?: Incident[] } {
  if (sc.kind === 'surge') return {
    crowd: t.crowd.map((c) => c.zone_id === sc.zoneId && c.estimated_count !== null
      ? { ...c, estimated_count: Math.round(c.estimated_count * (1 + sc.percent / 100)), quality: 'known' as const } : c),
  }
  if (sc.kind === 'lose') {
    const gone = t.staff.filter((p) => p.roles.includes(sc.role) && p.status === 'available').slice(0, sc.count)
    return { staff: gone.map((p) => ({ ...p, status: 'offline_unknown' as const, version: p.version + 1 })) }
  }
  const z = zoneById(sc.zoneId)
  const at = new Date(t.now).toISOString()
  return { incidents: [{
    id: crypto.randomUUID(), event_id: EVENT_ID, category: sc.category, priority: sc.priority, description: `What-if: ${sc.priority} ${sc.category.replace('_', ' ')} at ${z?.name ?? 'unknown zone'}.`,
    location: { zone_id: sc.zoneId, coordinates: null, observed_at: at, accuracy_m: null, source: 'manual' },
    status: 'reported', reporter_id: '', assignee_id: null, source_message_id: null, created_at: at, updated_at: at, version: 1,
  }] }
}

export interface Outcome {
  crowded: { zoneId: string; share: number }[]
  uncovered: Incident[] // open, unassigned, and nobody eligible can take it
  etaMin: number | null // median minutes for the nearest eligible responder to reach an open unassigned incident
  available: number
}

export function outcome(t: State): Outcome {
  const crowded = t.crowd
    .filter((c) => c.estimated_count !== null && c.estimated_count / c.capacity >= CROWDED)
    .map((c) => ({ zoneId: c.zone_id, share: c.estimated_count! / c.capacity }))
    .sort((a, b) => b.share - a.share)
  const waiting = t.incidents.filter((i) => isOpen(i) && !i.assignee_id)
  const uncovered: Incident[] = []
  const etas: number[] = []
  for (const i of waiting) {
    const best = rankCandidates(i, t.staff, t.now).candidates[0]
    if (best) etas.push(best.distance / WALK_M_PER_S / 60)
    else uncovered.push(i)
  }
  etas.sort((a, b) => a - b)
  return {
    crowded, uncovered,
    etaMin: etas.length ? etas[Math.floor((etas.length - 1) / 2)] : null,
    available: t.staff.filter((p) => p.status === 'available' && !isStale(p, t.now)).length,
  }
}
