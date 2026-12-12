// SIMULATION: every record here is synthetic demo data shaped by shared/contracts. Nothing is measured.
import type { AiAnalysis, Category, CrowdForecast, Incident, Priority, Role, Staff, TimelineEntry } from '../types'
import { EVENT_ID, ZONES, toLatLon } from './venue'

// deterministic scatter inside a zone (x, z ignored when a zone is given)
const place = (short: string, i: number): [number, number] => {
  const z = ZONES.find((q) => q.short === short)!
  const a = i * 2.39996, k = 0.35 + ((i * 37) % 10) / 16
  return [z.x + Math.cos(a) * z.r * k, z.z + Math.sin(a) * z.r * k]
}

const iso = (msAgo: number, now: number) => new Date(now - msAgo).toISOString()
const MIN = 60_000
const sid = (n: number) => `00000000-0000-0000-0000-0000000003${String(n).padStart(2, '0')}`
const iid = (n: number) => `00000000-0000-0000-0000-0000000004${String(n).padStart(2, '0')}`
const mid = (n: number) => `00000000-0000-0000-0000-0000000005${String(n).padStart(2, '0')}`
const zone = (short: string) => ZONES.find((z) => z.short === short)!.id

type StaffSeed = [string, Role, string[], Staff['status'], number, number, string, number]
// name, role, qualifications, status, x, z, zone short, minutes since last position
const STAFF: StaffSeed[] = [
  ['Ioana P. · M1', 'medical_responder', ['first_aid', 'paramedic'], 'available', -40, -60, 'MAIN', 0.4],
  ['Radu C. · M2', 'medical_responder', ['first_aid'], 'available', 20, -30, 'MAIN', 0.8],
  ['Elena V. · M3', 'medical_responder', ['first_aid', 'nurse'], 'busy', 92, 70, 'ESSENCE', 1.2],
  ['Mihai D. · M4', 'medical_responder', ['first_aid'], 'available', -122, -96, 'MED', 0.2],
  ['Andrei S. · S1', 'security_responder', ['crowd_control'], 'busy', 40, -120, 'VIP', 0.5],
  ['Vlad T. · S2', 'security_responder', ['crowd_control'], 'available', -180, -30, 'CHECK-IN', 0.3],
  ['Cristi N. · S3', 'security_responder', ['crowd_control', 'first_aid'], 'available', -60, -140, 'CAMP IN', 1.6],
  ['Dana M. · S4', 'security_responder', ['crowd_control'], 'offline_unknown', 60, 0, 'MAIN', 14],
  ['Paul R. · S5', 'security_responder', ['crowd_control'], 'available', 80, 40, 'ESSENCE', 0.9],
  ['Sorin B. · F1', 'fire_safety', ['fire_extinguisher', 'first_aid'], 'busy', -70, 130, 'CAMP', 0.7],
  ['Alex G. · F2', 'fire_safety', ['fire_extinguisher'], 'available', -150, 60, 'FOOD', 2.1],
  ['Bianca L. · L1', 'logistics', ['electrical'], 'busy', -110, 50, 'FOOD', 0.6],
  ['Tudor F. · L2', 'logistics', ['water', 'forklift'], 'available', -30, 120, 'CAMP', 3.4],
  ['Irina H. · L3', 'logistics', ['electrical'], 'off_duty', -170, 92, 'HQ', 22],
  ['Ana Z. · Sup', 'supervisor', ['incident_command'], 'available', -175, 88, 'HQ', 0.1],
  ['George K. · S6', 'security_responder', ['crowd_control'], 'offline_unknown', -40, 160, 'CAMP', 9],
  // the people a red card reaches
  ['Matei P. · Stage', 'stage_manager', ['technical'], 'available', 0, 0, 'MAIN', 0.3],
  ['Sara L. · Sound', 'sound_engineer', ['technical'], 'available', 0, 0, 'MAIN', 0.5],
  ['Victor M. · Lights', 'lighting_operator', ['technical'], 'available', 0, 0, 'MAIN', 0.6],
  ['Oana D. · Screens', 'screen_operator', ['technical'], 'available', 0, 0, 'MAIN', 0.4],
  ['Ilinca R. · Safety', 'safety_officer', ['fire_safety'], 'available', 0, 0, 'HQ', 0.2],
  ['Dragos N. · Sec chief', 'security_chief', ['security'], 'available', 0, 0, 'HQ', 0.2],
  ['Carmen S. · Commander', 'commander', ['security'], 'available', 0, 0, 'HQ', 0.1],
]

type IncSeed = [Category, Priority, Incident['status'], string, number, number, string, number, number | null]
// category, priority, status, description, x, z, zone, minutes ago, assignee staff index
const INCIDENTS: IncSeed[] = [
  ['medical', 'critical', 'reported', 'SIMULATION: person collapsed near barrier, front-left of pit. Conscious, not responding clearly.', -22, -78, 'MAIN', 1.5, null],
  ['crowd', 'urgent', 'reviewed', 'SIMULATION: queue compression at check-in turnstiles, staff report pushing.', 0, 0, 'CHECK-IN', 4, null],
  ['security', 'urgent', 'assigned', 'SIMULATION: verbal altercation escalating at VIP bar.', 50, -128, 'VIP', 7, 4],
  ['infrastructure', 'normal', 'in_progress', 'SIMULATION: power loss on food stalls row B, fridges down.', -108, 58, 'FOOD', 18, 11],
  ['fire_safety', 'urgent', 'acknowledged', 'SIMULATION: smoke from a gas stove in camping west, tent nearby.', -72, 128, 'CAMP', 9, 9],
  ['medical', 'normal', 'resolved', 'SIMULATION: heat exhaustion, treated on site and released.', 96, 66, 'ESSENCE', 34, 2],
  ['logistics', 'low', 'reported', 'SIMULATION: water station 3 empty.', -20, 112, 'CAMP', 6, null],
]

export function seed(now = Date.now()) {
  const staff: Staff[] = STAFF.map(([name, role, quals, status, , , zs, minAgo], i) => { const [x, z] = place(zs, i); return {
    id: sid(i + 1),
    event_id: EVENT_ID,
    display_name: name,
    roles: [role],
    qualifications: quals,
    status,
    location: {
      zone_id: zone(zs),
      coordinates: toLatLon(x, z),
      observed_at: iso(minAgo * MIN, now),
      accuracy_m: status === 'offline_unknown' ? 35 : 6 + (i % 4) * 3,
      source: 'gps',
    },
    version: 1,
  } })

  const incidents: Incident[] = INCIDENTS.map(([category, priority, status, description, , , zs, minAgo, who], i) => { const [x, z] = place(zs, i + 20); return {
    id: iid(i + 1),
    event_id: EVENT_ID,
    category,
    priority,
    description,
    location: { zone_id: zone(zs), coordinates: toLatLon(x, z), observed_at: iso(minAgo * MIN, now), accuracy_m: 12, source: 'gps' },
    status,
    reporter_id: staff[(i * 3) % staff.length].id,
    assignee_id: who === null ? null : staff[who].id,
    source_message_id: mid(i + 1),
    created_at: iso(minAgo * MIN, now),
    updated_at: iso(Math.max(0, minAgo - 1) * MIN, now),
    version: 1,
  } })

  const analyses: AiAnalysis[] = [
    {
      id: '00000000-0000-0000-0000-000000000701', event_id: EVENT_ID, source_message_id: mid(1), is_incident: true,
      category: 'medical', priority_suggestion: 'critical', reported_location: 'Main Stage / pit, front-left barrier',
      recommended_department: 'medical', missing_fields: ['breathing status', 'age estimate'],
      explanation: 'Keywords "collapsed" and "not responding clearly" match the critical medical rule. Location resolved from the reporter\'s GPS fix (12 m).',
      confidence: null, requires_human_review: true, model_version: 'rules-sim-0.1', created_at: iso(1.4 * MIN, now),
    },
    {
      id: '00000000-0000-0000-0000-000000000702', event_id: EVENT_ID, source_message_id: mid(2), is_incident: true,
      category: 'crowd', priority_suggestion: 'urgent', reported_location: 'Check-in turnstiles',
      recommended_department: 'security', missing_fields: ['injuries?'],
      explanation: '"Pushing" at a gate plus Check-in forecast above 85% of capacity in 10 min.',
      confidence: null, requires_human_review: true, model_version: 'rules-sim-0.1', created_at: iso(3.8 * MIN, now),
    },
    {
      id: '00000000-0000-0000-0000-000000000707', event_id: EVENT_ID, source_message_id: mid(7), is_incident: true,
      category: 'logistics', priority_suggestion: 'low', reported_location: 'Water station 3',
      recommended_department: 'logistics', missing_fields: [],
      explanation: 'Supply request, no risk words. Suggested low priority.',
      confidence: null, requires_human_review: true, model_version: 'rules-sim-0.1', created_at: iso(5.9 * MIN, now),
    },
  ]

  const base: Record<string, number> = { MAIN: 0.82, ESSENCE: 0.64, FOOD: 0.71, 'CHECK-IN': 0.88, VIP: 0.77, MED: 0.4, HQ: 0.3, CAMP: 0.52, 'CAMP IN': 0.3, FUN: 0.45, TRAM: 0.58, PARK: 0.66, ENTRY: 0.62 }
  const crowd: CrowdForecast[] = ZONES.map((z) => ({
    event_id: EVENT_ID, zone_id: z.id, observed_at: iso(0.5 * MIN, now), target_at: iso(-10 * MIN, now), horizon_minutes: 10,
    estimated_count: z.short === 'CAMP IN' ? null : Math.round(z.capacity * base[z.short]), capacity: z.capacity,
    uncertainty: z.short === 'CAMP IN' ? null : Math.round(z.capacity * 0.06), source: 'synthetic',
    quality: z.short === 'CAMP IN' ? 'unknown' : 'known', model_version: 'sim-0.1', simulation: true,
  }))

  const timeline: TimelineEntry[] = []
  const t = (incident: number, minAgo: number, kind: TimelineEntry['kind'], label: string) =>
    timeline.push({ id: `${iid(incident)}-${timeline.length}`, incident_id: iid(incident), at: iso(minAgo * MIN, now), kind, label })
  t(1, 1.6, 'delivery', 'Report relayed over mesh · 3 hops → hub')
  t(1, 1.4, 'ai', 'AI proposal: medical · critical (needs review)')
  t(2, 4.1, 'delivery', 'Report delivered · 1 hop')
  t(2, 3.8, 'ai', 'AI proposal: crowd · urgent')
  t(2, 3.2, 'human', 'Ana Z. reviewed classification')
  t(3, 7, 'delivery', 'Report delivered · direct')
  t(3, 6, 'human', 'Assigned to Andrei S. · S1')
  t(4, 18, 'delivery', 'Report delivered · 2 hops')
  t(4, 15, 'human', 'Assigned to Bianca L. · L1')
  t(4, 12, 'field', 'Bianca L. acknowledged · en route')
  t(4, 8, 'field', 'On site · generator swap started')
  t(5, 9, 'delivery', 'Report relayed · 2 hops')
  t(5, 8, 'human', 'Assigned to Sorin B. · F1')
  t(5, 7, 'field', 'Sorin B. acknowledged')
  t(6, 34, 'delivery', 'Report delivered')
  t(6, 30, 'field', 'Elena V. on site')
  t(6, 22, 'human', 'Resolved · confirmed by Ana Z.')
  t(7, 6, 'delivery', 'Report queued on phone · delivered after 40 s')

  return { staff, incidents, analyses, crowd, timeline }
}
