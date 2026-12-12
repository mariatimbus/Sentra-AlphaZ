// The Android app owns the data and the radio (BLE / Wi-Fi, signed envelopes, offline queue).
// This UI reads its state and asks it to act, through window.SentraNative (an @JavascriptInterface).
import type { Category, Incident, Message, Priority, Staff } from '@web/types'
import type { ApiChannel } from '@web/data/chat'

export type Link = 'hub_online' | 'stale' | 'hub_lost' | 'unconfigured'

export interface Decision {
  accepted: boolean
  reason: string | null
  state: 'queued' | 'relayed' | 'delivered' | 'read' | 'expired' | 'failed'
  hub: boolean
  error: string | null
  label: string
}
export type PhoneIncident = Incident & { still_assigned: boolean; decision: Decision | null; can_decide: boolean }

export interface PhoneReport {
  id: string; type: 'sos' | 'incident_report'; category: Category | null; priority: Priority
  description: string; zone_id: string | null; created_at: string; label: string; state: string; hub: boolean
}

export interface NativeState {
  me: { id: string; name: string }
  link: Link
  linkText: string
  staff: Staff[]
  channels: ApiChannel[]
  incidents: PhoneIncident[]
  messages: Message[]
  reports: PhoneReport[]
}

interface NativeApi {
  state(): string
  sendMessage(json: string): void
  decide(id: string, accepted: boolean, reason: string): void
  report(json: string): void
  sos(description: string): void
  openSettings(): void
}

declare global {
  interface Window { SentraNative?: NativeApi; __sentraRefresh?: () => void }
}

const native = () => window.SentraNative

/** Browser preview without the app: empty state, so the UI still renders. */
const EMPTY: NativeState = {
  me: { id: '00000000-0000-0000-0000-000000000301', name: 'Preview' }, link: 'unconfigured', linkText: 'Not inside the SENTRA app',
  staff: [], channels: [], incidents: [], messages: [], reports: [],
}

export const readState = (): NativeState => {
  const n = native()
  if (!n) return EMPTY
  try { return JSON.parse(n.state()) as NativeState } catch { return EMPTY }
}

export const api = {
  sendMessage: (to: { channel: string } | { recipient: string }, body: string, priority: Priority) =>
    native()?.sendMessage(JSON.stringify({ to, body, priority })),
  decide: (id: string, accepted: boolean, reason = '') => native()?.decide(id, accepted, reason),
  report: (r: { category: Category; priority: Priority; zoneId: string | null; description: string }) => native()?.report(JSON.stringify(r)),
  sos: (description: string) => native()?.sos(description),
  openSettings: () => native()?.openSettings(),
}
