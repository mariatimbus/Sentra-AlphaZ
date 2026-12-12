// Reports from emergency mode are kept on the phone until the hub takes them.
import { useCallback, useEffect, useState } from 'react'
import { transmissions } from '../delivery'
import type { Action, State } from '../store'
import type { Category, Incident, Priority } from '../types'
import { uuid } from '../uuid'
import type { LastZone } from './zone'

export interface Pending {
  id: string; owner: string; category: Category; priority: Priority; description: string
  location: Incident['location']; createdAt: string
  sendAfter: number // until then the sender may still undo
  state: 'waiting' | 'sent' | 'failed' | 'expired'
  error?: string
}
export const UNDO_MS = 3000
const SOS_TTL = 3600_000, REPORT_TTL = 2 * 3600_000 // as on Android: an old alert is not an alert any more

export function makeReport(kind: Category | 'sos', zone: LastZone | null, owner: string, now: number): Pending {
  const sos = kind === 'sos'
  const createdAt = new Date(now).toISOString()
  return {
    id: uuid(), owner, createdAt, state: 'waiting',
    category: sos ? 'other' : kind, priority: sos ? 'critical' : 'urgent',
    description: sos ? 'SOS' : 'Quick report from emergency mode, no details yet.',
    // observed_at is the moment of the scan, not of the report: the command centre sees how old the position is
    location: { zone_id: zone?.zoneId ?? null, coordinates: null, observed_at: zone?.at ?? createdAt, accuracy_m: null, source: zone ? 'qr' : 'unknown' },
    sendAfter: sos ? now : now + UNDO_MS,
  }
}

export const isExpired = (p: Pending, now: number) => now - Date.parse(p.createdAt) > (p.priority === 'critical' ? SOS_TTL : REPORT_TTL)

/** What the sender is told. "Confirmed" only once somebody at the command centre has acted on the incident. */
export function statusOf(p: Pending, incidents: Incident[]) {
  const i = incidents.find((x) => x.id === p.id)
  if (i && i.status !== 'reported' && i.status !== 'cancelled') return 'Confirmed'
  if (i?.status === 'cancelled') return 'Cancelled'
  return p.state === 'waiting' ? 'Waiting' : p.state === 'sent' ? 'Sent' : p.state === 'expired' ? 'Expired' : 'Refused'
}

const load = (key: string): Pending[] => { try { return JSON.parse(localStorage.getItem(key) ?? '[]') as Pending[] } catch { return [] } }

/** `hub` false: simulation (no hub configured, or a guest), where a report never leaves this browser. */
export function useOutbox(s: State, d: (a: Action) => void, owner: string, hub: boolean) {
  const key = `sentra:outbox:${hub ? 'live' : 'sim'}`
  const [items, setItems] = useState(() => load(key))
  const save = useCallback((change: (l: Pending[]) => Pending[]) => setItems((l) => {
    const next = change(l).slice(-20)
    localStorage.setItem(key, JSON.stringify(next))
    return next
  }), [key])
  const set = useCallback((id: string, patch: Partial<Pending>) => save((l) => l.map((p) => (p.id === id ? { ...p, ...patch } : p))), [save])

  // runs on every store tick (1 s), so a queued report leaves as soon as the hub is back
  useEffect(() => {
    const now = Date.now()
    if (hub) {
      const queue = transmissions(owner)
      for (const item of items.filter(x => x.owner === owner)) {
        const receipt = queue.find(item.id)
        if (receipt) {
          const state = receipt.state === 'queued' ? 'waiting' : receipt.state
          if (state !== item.state) { set(item.id, { state, error: receipt.error }); return }
        }
      }
    }
    const p = items.find((x) => x.owner === owner && x.state === 'waiting' && now >= x.sendAfter)
    if (!p) return
    if (isExpired(p, now)) return set(p.id, { state: 'expired' })
    if (!hub) {
      if (s.network !== 'hub_online') return
      d({ type: 'create_incident', id: p.id, category: p.category, priority: p.priority, description: p.description, zoneId: p.location.zone_id, location: p.location, createdAt: p.createdAt })
      return set(p.id, { state: 'sent' })
    }
    const queue = transmissions(owner)
    const receipt = queue.find(p.id)
    if (receipt?.state === 'sent') return set(p.id, { state: 'sent' })
    if (receipt?.state === 'failed') return set(p.id, { state: 'failed', error: receipt.error })
    if (receipt?.state === 'expired') return set(p.id, { state: 'expired' })
    if (!receipt) d({ type: 'create_incident', id: p.id, category: p.category, priority: p.priority, description: p.description, zoneId: p.location.zone_id, location: p.location, createdAt: p.createdAt })
  }, [items, s.now, s.network, owner, hub, d, set])

  return {
    items: items.filter((p) => p.owner === owner),
    add: useCallback((p: Pending) => save((l) => [...l, p]), [save]),
    undo: useCallback((id: string) => save((l) => l.filter((p) => p.id !== id || Date.now() >= p.sendAfter)), [save]),
  }
}
export type Outbox = ReturnType<typeof useOutbox>
