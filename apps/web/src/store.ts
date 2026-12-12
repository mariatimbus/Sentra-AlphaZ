import { createContext, useContext } from 'react'
import * as red from './redcard/model'
import type { RedCard, Category, CrowdForecast, Incident, IncidentStatus, Message, Priority, Role, Staff, TimelineEntry } from './types'
import { CHANNEL_FOR, CHATTER, keyOf, ME, message, seedMessages } from './data/chat'
import { seed } from './data/seed'
import { EVENT_ID, toLatLon, toXZ, zoneById, ZONES } from './data/venue'
import { uuid } from './uuid'

/** Where a new report happened: a GPS fix or a point pinned on the map (ground metres). */
export interface ReportAt { x: number; z: number; accuracy: number | null; source: 'gps' | 'manual' }

/** Actions that only change what is on screen; a guest may run these and nothing else. */
const VIEW_ACTIONS: Action['type'][] = ['select_incident', 'select_zone', 'toggle_category', 'toggle_priority', 'toggle_layer', 'read', 'clear_error', 'tick']
// a guest runs on the local simulation, so trying the red card there reaches nobody
const DEMO_ACTIONS: Action['type'][] = ['red_as', 'red_raise', 'red_receipt', 'red_vote', 'red_stand_down']
export const guestMay = (a: Action) => VIEW_ACTIONS.includes(a.type) || DEMO_ACTIONS.includes(a.type)

export type NetworkState = 'hub_online' | 'hub_lost' | 'stale'
export type Layer = 'crowd' | 'staff' | 'mesh' | 'incidents'

export interface State {
  now: number
  staff: Staff[]
  incidents: Incident[]
  analyses: ReturnType<typeof seed>['analyses']
  crowd: CrowdForecast[]
  timeline: TimelineEntry[]
  selectedIncident: string | null
  selectedZone: string | null
  acked: string[] // alert acknowledgements by the supervisor (incident ids)
  categories: Category[] // visible categories; empty = all
  priorities: Priority[]
  layers: Layer[]
  network: NetworkState
  lastSync: number
  simRunning: boolean
  error: string | null
  spawned: number
  messages: Message[]
  readAt: Record<string, number> // conversation key → last time the supervisor looked at it
  chatted: number
  redCards: RedCard[]
  redAs: string // simulation only: whose phone this screen is playing for the red card
  live: boolean // backed by the SENTRA backend (live.ts); the simulation is off
  pinning?: boolean // the next map click places the report pin
  pin?: [number, number] | null // ground point picked on the map for a new report
}

export const SUPERVISOR = 'Ana Z.'
export const ESCALATE_AFTER_MS = 3 * 60_000
export const STALE_AFTER_MS = 5 * 60_000

export const locationOf = (zoneId: string | null, at: ReportAt | undefined, observedAt: string): Incident['location'] => ({
  zone_id: zoneId, coordinates: at ? toLatLon(at.x, at.z) : null, observed_at: observedAt, accuracy_m: at?.accuracy ?? null, source: at?.source ?? 'manual',
})

/** `name`: the signed-in account, shown as the author of its messages instead of the demo supervisor */
export function initialState(now = Date.now(), live = false, name?: string): State {
  if (live) return {
    now, staff: [], incidents: [], analyses: [], crowd: [], timeline: [], selectedIncident: null, selectedZone: null, acked: [],
    categories: [], priorities: [], layers: ['staff', 'incidents'], network: 'stale', lastSync: now, simRunning: false, error: null,
    spawned: 0, messages: [], readAt: {}, chatted: 0, redCards: [], redAs: '', live,
  }
  const s = seed(now)
  return {
    now, ...s,
    staff: name ? s.staff.map((p) => (p.id === ME ? { ...p, display_name: `${name} · Sup` } : p)) : s.staff,
    selectedIncident: s.incidents[0].id, selectedZone: null, acked: [],
    categories: [], priorities: [], layers: ['staff', 'incidents'],
    network: 'hub_online', lastSync: now, simRunning: true, error: null, spawned: 0,
    messages: seedMessages(now), chatted: 0, redCards: [],
    redAs: s.staff.find((p) => p.roles.includes('commander'))!.id,
    readAt: Object.fromEntries(seedMessages(now).map((m) => [keyOf(m), now - 5 * 60_000])), // older chatter counts as read
    live,
  }
}

export type Action =
  | { type: 'select_incident'; id: string | null }
  | { type: 'select_zone'; id: string | null }
  | { type: 'toggle_category'; value: Category }
  | { type: 'toggle_priority'; value: Priority }
  | { type: 'toggle_layer'; value: Layer }
  | { type: 'dispatch'; incidentId: string; staffId: string; override: boolean }
  | { type: 'set_status'; incidentId: string; status: IncidentStatus; reason?: string }
  | { type: 'ack_alert'; incidentId: string }
  | { type: 'create_incident'; category: Category; priority: Priority; zoneId: string | null; description: string; at?: ReportAt; id?: string; location?: Incident['location'] }
  | { type: 'pin'; active: boolean; at?: [number, number] | null }
  | { type: 'set_network'; value: NetworkState }
  | { type: 'toggle_sim' }
  | { type: 'clear_error' }
  | { type: 'tick'; now: number; rand: number }
  | { type: 'send_message'; to: { channel: string } | { recipient: string }; body: string; priority: Priority }
  | { type: 'read'; key: string }
  | { type: 'red_as'; staffId: string }
  | { type: 'red_raise'; id: string; zoneId: string; reason: string; at: number }
  | { type: 'red_receipt'; cardId: string; at: number }
  | { type: 'red_vote'; cardId: string; at: number }
  | { type: 'red_stand_down'; cardId: string; reason: string; at: number }
  // live mode (live.ts): server state in, server errors out
  | { type: 'sync'; incidents: Incident[]; staff: Staff[]; crowd: CrowdForecast[]; messages: Message[]; redCards?: RedCard[] }
  | { type: 'upsert'; incidents?: Incident[]; staff?: Staff[]; messages?: Message[]; analyses?: State['analyses']; crowd?: CrowdForecast[]; redCards?: RedCard[] }
  | { type: 'timeline'; incidentId: string; entries: TimelineEntry[] }
  | { type: 'fail'; error: string }

const ROLE_FOR: Record<Category, Role[]> = {
  medical: ['medical_responder'],
  security: ['security_responder'],
  crowd: ['security_responder'],
  fire_safety: ['fire_safety'],
  infrastructure: ['logistics'],
  logistics: ['logistics'],
  other: ['security_responder', 'logistics'],
}

export const PRIORITY_RANK: Record<Priority, number> = { critical: 0, urgent: 1, normal: 2, low: 3 }
export const OPEN: IncidentStatus[] = ['reported', 'reviewed', 'assigned', 'acknowledged', 'in_progress', 'escalated']
export const isOpen = (i: Incident) => OPEN.includes(i.status)
export const posOf = (l: Staff['location'] | Incident['location']): [number, number] => {
  if (l.coordinates) return toXZ(l.coordinates)
  const z = zoneById(l.zone_id)
  return z ? [z.x, z.z] : [0, 0]
}
const dist = (a: [number, number], b: [number, number]) => Math.hypot(a[0] - b[0], a[1] - b[1])
export const isStale = (s: Staff, now: number) => now - Date.parse(s.location.observed_at) > STALE_AFTER_MS

export interface Candidate { staff: Staff; distance: number; reasons: string[] }
export interface Excluded { staff: Staff; reason: string }

/** Rule-based dispatch ranking (simulation of the AI dispatch service). */
export function rankCandidates(incident: Incident, staff: Staff[], now: number) {
  const roles = ROLE_FOR[incident.category]
  const at = posOf(incident.location)
  const candidates: Candidate[] = []
  const excluded: Excluded[] = []
  for (const s of staff) {
    if (!s.roles.some((r) => roles.includes(r))) continue
    if (s.status === 'off_duty') { excluded.push({ staff: s, reason: 'Off duty' }); continue }
    if (s.status === 'offline_unknown' || isStale(s, now)) {
      excluded.push({ staff: s, reason: `No position for ${Math.round((now - Date.parse(s.location.observed_at)) / 60_000)} min` }); continue
    }
    if (s.status === 'busy') { excluded.push({ staff: s, reason: 'Busy on another incident' }); continue }
    const d = dist(posOf(s.location), at)
    const reasons = [`${Math.round(d)} m away (±${s.location.accuracy_m ?? '?'} m)`, `Role: ${s.roles[0].replace('_', ' ')}`]
    if (s.qualifications.length) reasons.push(s.qualifications.join(', ').replaceAll('_', ' '))
    candidates.push({ staff: s, distance: d, reasons })
  }
  candidates.sort((a, b) => a.distance - b.distance)
  return { candidates, excluded }
}

/** Alerts stay until the supervisor acknowledges them; filters never hide them. */
export const alertsOf = (s: State) =>
  s.incidents
    .filter((i) => (i.priority === 'critical' || i.priority === 'urgent' || i.status === 'escalated') && isOpen(i) && !s.acked.includes(i.id))
    .sort((a, b) => PRIORITY_RANK[a.priority] - PRIORITY_RANK[b.priority] || a.created_at.localeCompare(b.created_at))

export const visibleIncidents = (s: State) =>
  s.incidents.filter((i) => (!s.categories.length || s.categories.includes(i.category)) && (!s.priorities.length || s.priorities.includes(i.priority)))

const toggle = <T,>(list: T[], v: T) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v])
const isoAt = (ms: number) => new Date(ms).toISOString()

function updateIncident(s: State, id: string, patch: Partial<Incident>, entry?: [TimelineEntry['kind'], string]): State {
  const incidents = s.incidents.map((i) => (i.id === id ? { ...i, ...patch, updated_at: isoAt(s.now), version: i.version + 1 } : i))
  const timeline = entry ? [...s.timeline, { id: `${id}-${s.timeline.length}`, incident_id: id, at: isoAt(s.now), kind: entry[0], label: entry[1] }] : s.timeline
  return { ...s, incidents, timeline, error: null }
}

export function reducer(s: State, a: Action): State {
  switch (a.type) {
    case 'select_incident': return { ...s, selectedIncident: a.id, error: null }
    case 'select_zone': return { ...s, selectedZone: a.id }
    case 'pin': return { ...s, pinning: a.active, pin: a.at === undefined ? s.pin : a.at }
    case 'toggle_category': return { ...s, categories: toggle(s.categories, a.value) }
    case 'toggle_priority': return { ...s, priorities: toggle(s.priorities, a.value) }
    case 'toggle_layer': return { ...s, layers: toggle(s.layers, a.value) }
    case 'clear_error': return { ...s, error: null }
    case 'red_as': return { ...s, redAs: a.staffId }
    case 'red_raise': case 'red_receipt': case 'red_vote': case 'red_stand_down': {
      const me = s.staff.find((p) => p.id === s.redAs)
      return me ? { ...s, redCards: red.apply(s.redCards, a, me, s.staff, EVENT_ID), error: null } : s
    }
    case 'toggle_sim': return { ...s, simRunning: !s.simRunning }
    case 'set_network': return { ...s, network: a.value, lastSync: a.value === 'hub_online' ? s.now : s.lastSync }
    case 'ack_alert': {
      const next = { ...s, acked: [...s.acked, a.incidentId] }
      return updateIncident(next, a.incidentId, {}, ['human', `Alert acknowledged by ${SUPERVISOR}`])
    }
    case 'dispatch': {
      if (s.network === 'hub_lost') return { ...s, error: 'Hub unreachable: assignment not sent. Use radio and retry when the hub is back.' }
      const inc = s.incidents.find((i) => i.id === a.incidentId)
      const person = s.staff.find((p) => p.id === a.staffId)
      if (!inc || !person) return { ...s, error: 'Incident or responder no longer exists. Reload the list.' }
      if (!isOpen(inc)) return { ...s, error: 'Incident is closed; reopen it before assigning.' }
      if (person.status === 'offline_unknown' || person.status === 'off_duty' || isStale(person, s.now))
        return { ...s, error: `${person.display_name} is unreachable (last position stale). Pick someone with a live position or use radio.` }
      const staff = s.staff.map((p) => {
        if (p.id === person.id) return { ...p, status: 'busy' as const, version: p.version + 1 }
        if (p.id === inc.assignee_id) return { ...p, status: 'available' as const, version: p.version + 1 } // freed by reassignment
        return p
      })
      return updateIncident({ ...s, staff }, inc.id, { status: 'assigned', assignee_id: person.id },
        ['human', `${a.override ? 'Override · ' : 'Accepted proposal · '}assigned to ${person.display_name} by ${SUPERVISOR}`])
    }
    case 'set_status': {
      const inc = s.incidents.find((i) => i.id === a.incidentId)
      if (!inc) return s
      let staff = s.staff
      if ((a.status === 'resolved' || a.status === 'cancelled') && inc.assignee_id)
        staff = s.staff.map((p) => (p.id === inc.assignee_id ? { ...p, status: 'available' as const, version: p.version + 1 } : p))
      const label = { resolved: `Resolved · confirmed by ${SUPERVISOR}${a.reason ? ` · ${a.reason}` : ''}`, escalated: `Escalated by ${SUPERVISOR}`, cancelled: `Cancelled by ${SUPERVISOR}`, reviewed: `Classification reviewed by ${SUPERVISOR}` }[a.status as string] ?? `Status → ${a.status}`
      return updateIncident({ ...s, staff }, inc.id, { status: a.status }, ['human', label])
    }
    case 'create_incident': {
      const id = a.id ?? uuid()
      if (s.incidents.some((i) => i.id === id)) return s // a resend is not a second incident
      const inc: Incident = {
        id, event_id: EVENT_ID, category: a.category, priority: a.priority, description: a.description,
        location: a.location ?? locationOf(zoneById(a.zoneId)?.id ?? null, a.at, isoAt(s.now)),
        status: 'reported', reporter_id: s.staff.find((p) => p.roles.includes('supervisor'))!.id, assignee_id: null,
        source_message_id: null, created_at: isoAt(s.now), updated_at: isoAt(s.now), version: 1,
      }
      return {
        ...s, incidents: [inc, ...s.incidents], selectedIncident: id, error: null,
        timeline: [...s.timeline, { id: `${id}-0`, incident_id: id, at: isoAt(s.now), kind: 'human', label: `Created manually by ${SUPERVISOR}` }],
      }
    }
    case 'tick': return tick(s, a.now, a.rand)
    case 'send_message': {
      const body = a.body.trim().slice(0, 2000)
      if (!body) return s
      return { ...s, messages: [...s.messages, message(ME, a.to, body, a.priority, s.now, 'queued')] }
    }
    case 'read': return { ...s, readAt: { ...s.readAt, [a.key]: s.now } }
    case 'sync': {
      const now = Date.now()
      const readAt = { ...s.readAt }
      for (const m of a.messages) readAt[keyOf(m)] ??= now // history counts as read on first load
      // no auto-select: on phones a new selection pulls the incident sheet up
      const sel = a.incidents.some((i) => i.id === s.selectedIncident) ? s.selectedIncident : null
      return { ...s, incidents: a.incidents, staff: a.staff, crowd: a.crowd, messages: sortByTime(a.messages), readAt, selectedIncident: sel, redCards: a.redCards ?? s.redCards, network: 'hub_online', lastSync: now, error: null }
    }
    case 'upsert': return {
      ...s,
      incidents: a.incidents ? merge(s.incidents, a.incidents, true) : s.incidents,
      staff: a.staff ? merge(s.staff, a.staff) : s.staff,
      messages: a.messages ? sortByTime(merge(s.messages, a.messages)) : s.messages,
      analyses: a.analyses ? merge(s.analyses, a.analyses) : s.analyses,
      redCards: a.redCards ? red.mergeCards(s.redCards, a.redCards) : s.redCards,
      crowd: a.crowd ?? s.crowd, // whole set: forecasts have no id
      lastSync: Date.now(),
    }
    case 'timeline': return { ...s, timeline: [...s.timeline.filter((e) => e.incident_id !== a.incidentId), ...a.entries] }
    case 'fail': return { ...s, error: a.error }
  }
}

const sortByTime = (ms: Message[]) => [...ms].sort((a, b) => a.created_at.localeCompare(b.created_at))
/** Replace by id (a stale version never overwrites a newer one), new ids first when `prepend`. */
function merge<T extends { id: string; version?: number }>(list: T[], items: T[], prepend = false): T[] {
  const out = [...list]
  for (const x of items) {
    const k = out.findIndex((y) => y.id === x.id)
    if (k < 0) { if (prepend) out.unshift(x); else out.push(x) }
    else if ((out[k].version ?? 0) <= (x.version ?? 0)) out[k] = x
  }
  return out
}

// SIMULATION engine: crowd drift, responders walking to their incident, field progress, escalation timers, occasional new report.
function tick(s: State, now: number, rand: number): State {
  if (s.live) return { ...s, now }
  let next: State = { ...s, now, lastSync: s.network === 'hub_online' ? now : s.lastSync, messages: deliver(s.messages, s.network, now) }
  if (!s.simRunning) return next
  const phase = now / 40_000
  next.crowd = s.crowd.map((c, i) => {
    if (c.estimated_count === null) return c
    const drift = Math.sin(phase + i * 1.7) * 0.004 + (rand - 0.5) * 0.01
    const count = Math.max(0, Math.min(c.capacity * 1.08, Math.round(c.estimated_count + c.capacity * drift)))
    return { ...c, estimated_count: count, observed_at: isoAt(now), target_at: isoAt(now + 10 * 60_000) }
  })
  next.staff = s.staff.map((p) => {
    if (p.status === 'offline_unknown' || p.status === 'off_duty') return p
    const inc = s.incidents.find((i) => i.assignee_id === p.id && isOpen(i))
    const [x, z] = posOf(p.location)
    let nx = x + Math.sin(phase * 3 + p.id.charCodeAt(35)) * 0.6
    let nz = z + Math.cos(phase * 2 + p.id.charCodeAt(34)) * 0.6
    if (inc) {
      const [tx, tz] = posOf(inc.location)
      const d = Math.hypot(tx - x, tz - z)
      if (d > 4) { nx = x + ((tx - x) / d) * Math.min(d, 6); nz = z + ((tz - z) / d) * Math.min(d, 6) }
    }
    return { ...p, location: { ...p.location, coordinates: toLatLon(nx, nz), observed_at: isoAt(now) } }
  })
  for (const inc of s.incidents) {
    if (!isOpen(inc)) continue
    const age = now - Date.parse(inc.updated_at)
    if (inc.priority === 'critical' && (inc.status === 'reported' || inc.status === 'reviewed') && !s.acked.includes(inc.id) && now - Date.parse(inc.created_at) > ESCALATE_AFTER_MS)
      next = updateIncident({ ...next, now }, inc.id, { status: 'escalated' }, ['system', 'Auto-escalated: critical alert not acknowledged in 3 min'])
    else if (inc.status === 'assigned' && inc.assignee_id && age > 20_000) {
      const who = s.staff.find((p) => p.id === inc.assignee_id)
      next = updateIncident(next, inc.id, { status: 'acknowledged' }, ['field', `${who?.display_name ?? 'Responder'} acknowledged on phone`])
    } else if (inc.status === 'acknowledged' && inc.assignee_id) {
      const who = next.staff.find((p) => p.id === inc.assignee_id)
      if (who && dist(posOf(who.location), posOf(inc.location)) < 6)
        next = updateIncident(next, inc.id, { status: 'in_progress' }, ['field', `${who.display_name} on site`])
    }
  }
  // roughly one new synthetic report per minute
  if (rand < 0.035 && s.spawned < 6) next = spawn(next, now, rand)
  else if (rand > 0.97 && s.network === 'hub_online') {
    const [n, channel, body, priority] = CHATTER[s.chatted % CHATTER.length]
    next = { ...next, chatted: s.chatted + 1, messages: [...next.messages, message(next.staff[n - 1].id, { channel }, body, priority, now)] }
  }
  return next
}

// Own messages move queued → relayed → delivered only while the hub is reachable; never a false "sent".
export function deliver(ms: Message[], network: NetworkState, now: number): Message[] {
  let changed = false
  const out = ms.map((m) => {
    if (m.sender_id !== ME || (m.delivery_state !== 'queued' && m.delivery_state !== 'relayed')) return m
    if (now > Date.parse(m.expires_at)) { changed = true; return { ...m, delivery_state: 'expired' as const } }
    if (network !== 'hub_online') return m
    changed = true
    return { ...m, delivery_state: m.delivery_state === 'queued' ? 'relayed' as const : 'delivered' as const }
  })
  return changed ? out : ms
}

export const unread = (s: State, key: string) => s.messages.filter((m) => m.sender_id !== ME && keyOf(m) === key && Date.parse(m.created_at) > (s.readAt[key] ?? 0))

const SPAWNS: [Category, Priority, string, string][] = [
  ['medical', 'urgent', 'SIMULATION: fan fainted after crowd surf, being carried out.', 'ESSENCE'],
  ['security', 'normal', 'SIMULATION: lost child reported, 7 y/o, red cap.', 'FOOD'],
  ['crowd', 'critical', 'SIMULATION: barrier bending at front of house, crowd surging.', 'MAIN'],
  ['infrastructure', 'low', 'SIMULATION: lighting tower 4 flickering.', 'CAMP'],
  ['fire_safety', 'urgent', 'SIMULATION: flare lit in the crowd.', 'MAIN'],
  ['medical', 'normal', 'SIMULATION: cut foot on broken glass at shoreline.', 'ESSENCE'],
]
function spawn(s: State, now: number, rand: number): State {
  const [category, priority, description, short] = SPAWNS[s.spawned % SPAWNS.length]
  const z = ZONES.find((x) => x.short === short)!
  const a = rand * 977
  const x = z.x + Math.cos(a) * z.r * 0.6
  const zz = z.z + Math.sin(a) * z.r * 0.6
  const id = uuid()
  const inc: Incident = {
    id, event_id: EVENT_ID, category, priority, description,
    location: { zone_id: z.id, coordinates: toLatLon(x, zz), observed_at: isoAt(now), accuracy_m: 10, source: 'gps' },
    status: 'reported', reporter_id: s.staff[s.spawned % s.staff.length].id, assignee_id: null, source_message_id: uuid(),
    created_at: isoAt(now), updated_at: isoAt(now), version: 1,
  }
  const hops = 1 + (s.spawned % 3)
  const src = message(inc.reporter_id, { channel: CHANNEL_FOR[category] }, description.replace(/^SIMULATION: (.)/, (_, c: string) => c.toUpperCase()), priority, now, 'delivered', inc.source_message_id!)
  return {
    ...s, spawned: s.spawned + 1, incidents: [inc, ...s.incidents], messages: [...s.messages, src],
    timeline: [...s.timeline, { id: `${id}-0`, incident_id: id, at: isoAt(now), kind: 'delivery', label: `Report relayed over mesh · ${hops} hop${hops > 1 ? 's' : ''} → hub` }],
  }
}

export const Store = createContext<{ s: State; d: React.Dispatch<Action> } | null>(null)
export const useStore = () => useContext(Store)!
