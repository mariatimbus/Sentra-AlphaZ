// SIMULATION: synthetic conversations. Servers group the operational channels from the spec (§3.3).
import type { Category, Message, Priority } from '../types'
import { EVENT_ID } from './venue'
import { uuid } from '../uuid'

// shortcut: ME and SERVERS are module-level `let`s that live mode overwrites once (setChat); move them into the store if they ever change mid-session
export let ME = '00000000-0000-0000-0000-000000000315' // Ana Z. · Sup, the supervisor at this console
const sid = (n: number) => `00000000-0000-0000-0000-0000000003${String(n).padStart(2, '0')}`

export interface Channel { id: string; name: string; topic: string }
export interface Server { id: string; name: string; short: string; channels: Channel[] }

// Every staff member belongs to every server; channel access by role is not modelled yet.
export let SERVERS: Server[] = [
  { id: 'hq', name: 'Festival HQ', short: 'HQ', channels: [
    { id: 'announcements', name: 'announcements', topic: 'Official updates from the command center' },
    { id: 'general', name: 'general', topic: 'All staff on shift' },
    { id: 'supervisors', name: 'supervisors', topic: 'Shift leads only' },
  ] },
  { id: 'medical', name: 'Medical', short: 'MED', channels: [
    { id: 'med-dispatch', name: 'dispatch', topic: 'Medical calls and who takes them' },
    { id: 'med-posts', name: 'first-aid-posts', topic: 'Status of the first-aid posts and the hospital tent' },
  ] },
  { id: 'security', name: 'Security', short: 'SEC', channels: [
    { id: 'sec-main', name: 'main-stage', topic: 'Pit, barriers, front of house' },
    { id: 'sec-gates', name: 'gates', topic: 'Check-in, fast lane, exits' },
    { id: 'sec-camping', name: 'camping', topic: 'Camping and the beach access' },
  ] },
  { id: 'fire', name: 'Fire & Safety', short: 'FIRE', channels: [
    { id: 'fire-ops', name: 'fire-safety', topic: 'Fire risks, extinguishers, evacuation routes' },
  ] },
  { id: 'ops', name: 'Logistics & Tech', short: 'OPS', channels: [
    { id: 'logistics', name: 'logistics', topic: 'Water, supplies, transport' },
    { id: 'technical', name: 'technical', topic: 'Power, lighting, network' },
  ] },
]
// Rebuild from the complete catalogue, even after an empty cache or a different account.
const SERVER_CATALOGUE = SERVERS.map(({ channels: _channels, ...server }) => server)
export interface ApiChannel { id: string; name: string; department: string | null; admin_only: boolean }
const DEPT_SERVER: Record<string, string> = { medical: 'medical', security: 'security', fire_safety: 'fire', logistics: 'ops', technical: 'ops' }
const TOPIC: Record<string, string> = {
  ...Object.fromEntries(SERVERS.flatMap((s) => s.channels.map((c) => [c.name, c.topic]))),
  medical: 'Medical calls and who takes them', security: 'Pit, barriers, gates, camping', 'fire-safety': 'Fire risks, extinguishers, evacuation routes',
}
/** Live mode: my staff id ('' when the account has none) and the channels the backend lets me read, grouped like the simulation's servers. */
export function setChat(me: string, channels: ApiChannel[]) {
  ME = me
  const servers = SERVER_CATALOGUE.map((s) => ({ ...s, channels: [] as Channel[] }))
  for (const c of channels) servers.find((s) => s.id === (c.department ? DEPT_SERVER[c.department] : 'hq'))?.channels.push({ id: c.id, name: c.name, topic: TOPIC[c.name] ?? (c.admin_only ? 'Admins only' : '') })
  SERVERS = servers.filter((s) => s.channels.length)
}

export const channelById = (id: string | null) => SERVERS.flatMap((s) => s.channels).find((c) => c.id === id)
export const serverOf = (channelId: string) => SERVERS.find((s) => s.channels.some((c) => c.id === channelId))!

export const CHANNEL_FOR: Record<Category, string> = {
  medical: 'med-dispatch', security: 'sec-main', crowd: 'sec-gates', fire_safety: 'fire-ops',
  infrastructure: 'technical', logistics: 'logistics', other: 'general',
}

export const QUICK = ['On my way', 'On site', 'Need medical here', 'Need backup', 'All clear']

export function message(sender: string, to: { channel: string } | { recipient: string }, body: string, priority: Priority, at: number, state: Message['delivery_state'] = 'delivered', id: string = uuid()): Message {
  return {
    id, event_id: EVENT_ID, sender_id: sender,
    channel_id: 'channel' in to ? to.channel : null, recipient_id: 'recipient' in to ? to.recipient : null,
    body, priority, created_at: new Date(at).toISOString(), expires_at: new Date(at + 15 * 60_000).toISOString(), delivery_state: state,
  }
}

const SEED: [number, string, string, Priority, number][] = [
  [15, 'announcements', 'Gates open 16:00. Headliner on Main Stage at 23:30, expect peak density in the pit from 23:00.', 'normal', 95],
  [15, 'announcements', 'Heat warning until 19:00: water stations 1–4 stay staffed, check on people queuing in the sun.', 'urgent', 60],
  [6, 'general', 'Check-in queue is long but moving, fast lane open.', 'normal', 22],
  [13, 'general', 'Anyone near camping west? Need a hand with a pallet of water.', 'low', 14],
  [11, 'general', 'Coming from food court, 5 min.', 'normal', 13],
  [15, 'supervisors', 'Reminder: every critical alert gets acknowledged here within 3 minutes or it escalates.', 'normal', 40],
  [1, 'med-dispatch', 'M1 at the front-left barrier, pit is dense. Ready to move.', 'normal', 6],
  [3, 'med-dispatch', 'M3 still with the heat exhaustion case at Essence, 10 more minutes.', 'normal', 5],
  [2, 'med-dispatch', 'Person down near barrier front-left, conscious, not responding clearly.', 'critical', 1.6],
  [4, 'med-posts', 'Hospital tent: 2 beds free, oxygen OK.', 'normal', 12],
  [5, 'sec-main', 'Pressure building at front of house during the last set, watching it.', 'urgent', 8],
  [9, 'sec-main', 'Essence side calm.', 'low', 7],
  [6, 'sec-gates', 'Turnstiles 3 and 4 jammed, people pushing. Opening the overflow lane.', 'urgent', 4.2],
  [7, 'sec-camping', 'Beach access gate closed for the night, only staff through.', 'normal', 30],
  [10, 'fire-ops', 'Smoke from a gas stove in camping west, tent next to it. On it with an extinguisher.', 'urgent', 9],
  [11, 'fire-ops', 'Extinguisher 12 at the food court used, need a replacement.', 'low', 25],
  [12, 'technical', 'Food stalls row B lost power, fridges down. Checking the breaker.', 'normal', 18],
  [13, 'logistics', 'Water station 3 empty, truck is 10 min out.', 'low', 6],
]
const DMS: [number, string, number, number][] = [ // staff no, body, minutes ago, from me?
  [1, 'Can you take the pit if it gets worse? I will send backup.', 3, 1],
  [1, 'Yes, staying at the front-left barrier.', 2.5, 0],
  [5, 'Need two more people at the VIP bar.', 7, 0],
]

export function seedMessages(now: number): Message[] {
  const ch = SEED.map(([n, c, body, p, min], i) => message(sid(n), { channel: c }, body, p, now - min * 60_000, 'delivered', `00000000-0000-0000-0000-0000000006${String(i).padStart(2, '0')}`))
  const dm = DMS.map(([n, body, min, mine], i) => mine
    ? message(ME, { recipient: sid(n) }, body, 'normal', now - min * 60_000, 'read', `00000000-0000-0000-0000-0000000007${String(i).padStart(2, '0')}`)
    : message(sid(n), { recipient: ME }, body, 'normal', now - min * 60_000, 'delivered', `00000000-0000-0000-0000-0000000007${String(i).padStart(2, '0')}`))
  return [...ch, ...dm].sort((a, b) => a.created_at.localeCompare(b.created_at))
}

// chatter the simulation posts now and then
export const CHATTER: [number, string, string, Priority][] = [
  [9, 'sec-main', 'Crowd surfers coming over at the right side, catching them.', 'normal'],
  [13, 'logistics', 'Water truck arrived at station 3.', 'low'],
  [2, 'med-posts', 'First-aid post 2 running low on bandages.', 'low'],
  [6, 'general', 'Lost phone handed in at check-in, black iPhone.', 'low'],
  [12, 'technical', 'Breaker reset, row B has power again.', 'normal'],
  [7, 'sec-camping', 'Noise complaint at camping east, going to talk to them.', 'low'],
  [11, 'fire-ops', 'All extinguishers at the food court checked.', 'low'],
]

/** key of a conversation: a channel id, or "dm:<staffId>" */
export const keyOf = (m: Message) => m.channel_id ?? `dm:${m.sender_id === ME ? m.recipient_id : m.sender_id}`
