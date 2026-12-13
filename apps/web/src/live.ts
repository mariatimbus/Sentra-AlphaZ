// Live mode: when VITE_API_URL is set the console reads and writes the SENTRA backend (backend/) instead of the simulation.
import { useCallback, useEffect, useMemo, useRef, type Dispatch } from 'react'
import { HubConnectionBuilder, LogLevel } from '@microsoft/signalr'
import { devToken, supabase } from './auth/supabase'
import { uuid } from './uuid'
import { transmissions, type Transmission } from './delivery'
import { Capacitor } from '@capacitor/core'
import { bluetoothGateway, isIosApp, sendByBluetooth } from './iosGateway'
import { setChat, type ApiChannel } from './data/chat'
import { EVENT_ID, zoneById } from './data/venue'
import { locationOf, type Action, type State } from './store'
import type { AiAnalysis, CrowdForecast, Incident, Message, RedCard, Staff, TimelineEntry } from './types'

// A phone reaches the hub over the LAN; its localhost is not the developer's Mac.
const iosApi = (import.meta.env.VITE_IOS_API_URL as string | undefined)?.trim()
const apiSetting = (Capacitor.getPlatform() === 'ios' && iosApi ? iosApi : (import.meta.env.VITE_API_URL as string | undefined))?.trim()
/** "auto": the hub on port 5080 of whatever host served this page, so phones and laptops on the LAN need no fixed IP */
export const API = apiSetting === 'auto' ? `${location.protocol}//${location.hostname}:5080` : apiSetting?.replace(/\/$/, '') || null

/** Guest view: the hub hands out a short read-only token (Sentra:GuestView); same key as auth/AuthGate.tsx. */
export const isGuest = () => sessionStorage.getItem('sentra:guest') === '1'
let guestSession: { token: string; until: number } | null = null
async function guestToken(): Promise<string> {
  if (guestSession && guestSession.until > Date.now() + 60_000) return guestSession.token
  const r = await fetch(`${API}/api/guest/session`, { method: 'POST', signal: AbortSignal.timeout(20_000) })
  if (!r.ok) throw new ApiError(r.status === 404 ? 'Guest view is off on this hub. Sign in to see the event.' : `Server error ${r.status}`, null, r.status)
  const j = (await r.json()) as { access_token: string; expires_at: string }
  guestSession = { token: j.access_token, until: Date.parse(j.expires_at) }
  return j.access_token
}

const token = async () => devToken ?? (isGuest() ? await guestToken() : (await supabase?.auth.getSession())?.data.session?.access_token ?? '')

/** A refusal from the hub, with its machine-readable code (e.g. version_conflict). */
export class ApiError extends Error {
  readonly code: string | null
  readonly status: number
  constructor(message: string, code: string | null, status: number) { super(message); this.code = code; this.status = status }
}

/** Authenticated call to the backend; `type` sends `body` as-is (e.g. text/csv) instead of JSON. */
export async function call<T>(path: string, body?: unknown, type?: string): Promise<T> {
  const r = await fetch(API + path, {
    method: body === undefined ? 'GET' : 'POST',
    signal: AbortSignal.timeout(20_000),
    headers: { Authorization: `Bearer ${await token()}`, ...(body !== undefined && { 'Content-Type': type ?? 'application/json' }) },
    body: body === undefined ? undefined : type ? (body as string) : JSON.stringify(body),
  })
  if (r.status === 401 && isGuest()) guestSession = null // the hub restarted: its guest tokens are gone, fetch a new one next time
  if (!r.ok) {
    const e = (await r.json().catch(() => null)) as { code?: string; message?: string } | null
    throw new ApiError(r.status === 403 && path.startsWith('/api/me') ? 'Your account is not on the staff list of this event. Ask an admin to add your email.' : e?.message ?? `Server error ${r.status}`,
      e?.code ?? null, r.status)
  }
  return r.json() as Promise<T>
}

/** Dispatch advice as the hub returned it: from the AI service (`ai`, possibly with no candidates) or from the hub's own rules because the AI could not answer (`fallback_rules`). */
export interface Advice {
  source: 'ai' | 'fallback_rules'
  aiState: string
  candidates: { staff_id: string; rank: number; reasons: string[] }[]
  excluded: { staff_id: string; reasons: string[] }[]
}

/** Asks the hub for advice on an incident. The source label travels in a header; nothing is assigned by asking. */
export async function fetchAdvice(incidentId: string): Promise<Advice> {
  const r = await fetch(`${API}/api/incidents/${incidentId}/dispatch-suggestion`, { method: 'POST', headers: { Authorization: `Bearer ${await token()}` } })
  if (!r.ok) throw new ApiError(`Advice unavailable (${r.status})`, null, r.status)
  const source = r.headers.get('X-Sentra-Dispatch-Source')
  if (source !== 'ai' && source !== 'fallback_rules') throw new ApiError('Advice has no source label', null, r.status)
  const body = (await r.json()) as { candidates: Advice['candidates']; excluded: Advice['excluded'] }
  return { source, aiState: r.headers.get('X-Sentra-Ai-State') ?? 'unknown', candidates: body.candidates, excluded: body.excluded }
}

export interface AuditDto { id: number; action: string; from_status: string | null; to_status: string | null; actor_kind: string; actor_id: string | null; reason: string | null; at: string }
const KIND: Record<string, TimelineEntry['kind']> = { human: 'human', system: 'system', gateway: 'delivery', ai: 'ai' }
export const toTimeline = (incidentId: string, rows: AuditDto[]): TimelineEntry[] => rows.map((a) => ({
  id: `a${a.id}`, incident_id: incidentId, at: a.at, kind: KIND[a.actor_kind] ?? 'system',
  label: [a.action.replaceAll('_', ' '), a.to_status && a.from_status !== a.to_status ? `→ ${a.to_status.replace('_', ' ')}` : '', a.reason ? `· ${a.reason}` : ''].filter(Boolean).join(' '),
}))

const errorOf = (e: unknown) => (e instanceof Error ? e.message : String(e))

/** Connects the store to the backend; returns the dispatcher the UI uses (server-bound actions go to REST, the rest stays local). */
export function useLive(s: State, d: Dispatch<Action>, on = true, owner = '', viewer = false): Dispatch<Action> {
  const queue = useMemo(() => API && on && owner ? transmissions(owner) : null, [on, owner])
  const identity = useRef<string | null>(null)
  const createdHere = useRef(new Set<string>())
  const ref = useRef(s)
  useEffect(() => { ref.current = s })

  const timeline = useCallback((id: string) => {
    call<AuditDto[]>(`/api/incidents/${id}/timeline`).then((rows) => d({ type: 'timeline', incidentId: id, entries: toTimeline(id, rows) })).catch(() => {})
  }, [d])

  const selected = s.selectedIncident
  useEffect(() => { if (API && on && selected) timeline(selected) }, [on, selected, timeline])

  useEffect(() => {
    if (!API || !on) return
    let stopped = false
    let verified = false
    let bluetoothConfigured = false
    identity.current = null
    const cacheKey = `sentra:hub-identity:${owner}`
    try {
      const cached = JSON.parse(localStorage.getItem(cacheKey) ?? 'null') as { id: string; channels: ApiChannel[] } | null
      setChat(cached?.id ?? '', cached?.channels ?? [])
      identity.current = cached?.id ?? null
    } catch { setChat('', []) }
    const restore = () => {
      const messages = (queue?.getSnapshot() ?? []).filter(p => p.kind === 'message' && p.state !== 'sent').map(p => ({
        ...p.body, delivery_state: p.state === 'queued' ? 'queued' : p.state,
      } as unknown as Message))
      if (!stopped && messages.length) d({ type: 'upsert', messages })
    }
    restore()
    const unsubscribe = queue?.subscribe(restore)
    const send = async (item: Transmission) => {
      const staffId = identity.current
      if (stopped || (!verified && !(isIosApp() && bluetoothConfigured)) || !staffId) throw Error('Waiting for staff verification at the hub.')
      const session = (await supabase?.auth.getSession())?.data.session
      if (!devToken && session?.user.id !== owner) throw Error('Waiting for the account that saved this transmission.')
      // iPhone: the hub over Wi-Fi first, the BLE gateway only when the hub is out of reach.
      if (isIosApp() && !verified) return sendByBluetooth(item, staffId)
      try { await sendToHub(item) } catch (e) {
        if (!bluetoothConfigured || e instanceof ApiError) throw e // only iOS ever configures Bluetooth
        await sendByBluetooth(item, staffId)
      }
    }
    const sendToHub = async (item: Transmission) => {
      if (item.kind === 'incident') {
        const incident = await call<Incident>('/api/incidents', { ...item.body, id: item.id, reporter_id: identity.current })
        if (incident.id !== item.id) throw Error('The hub did not acknowledge this report. It remains saved on the phone.')
        if (!stopped) {
          d({ type: 'upsert', incidents: [incident] })
          if (createdHere.current.delete(item.id)) d({ type: 'select_incident', id: incident.id })
        }
      } else {
        const b = item.body
        const message = await call<Message>('/api/messages', { id: item.id, event_id: b.event_id, channel_id: b.channel_id, recipient_id: b.recipient_id, body: b.body, priority: item.priority })
        if (message.id !== item.id) throw Error('The hub did not acknowledge this message. It remains saved on the phone.')
        if (!stopped) d({ type: 'upsert', messages: [message] })
      }
    }
    const flush = () => {
      if (stopped) return
      try { queue?.expire() } catch (e) { d({ type: 'fail', error: errorOf(e) }); return }
      if (verified || (isIosApp() && bluetoothConfigured && !!identity.current)) void queue?.flush(send).catch(e => d({ type: 'fail', error: errorOf(e) }))
    }
    const probeBluetooth = () => {
      if (isIosApp()) bluetoothGateway.status().then(status => { bluetoothConfigured = status.configured; flush() }).catch(() => { bluetoothConfigured = false })
    }
    probeBluetooth()
    const timer = setInterval(flush, 1000)
    const q = `event_id=${EVENT_ID}`
    const conn = new HubConnectionBuilder()
      .withUrl(`${API}/hubs/operations?${q}`, { accessTokenFactory: token })
      .withAutomaticReconnect({ nextRetryDelayInMilliseconds: () => 3000 }) // keep trying for as long as the console is open
      .configureLogging(LogLevel.Warning)
      .build()

    let loading = false
    const load = async () => {
      if (stopped || loading) return
      loading = true
      try {
        const [me, ev, incidents, staff, dms, crowd, analyses, redCards] = await Promise.all([
          call<{ staff: Staff | null }>(`/api/me?${q}`),
          call<{ channels: ApiChannel[] }>(`/api/events/${EVENT_ID}`),
          call<Incident[]>(`/api/incidents?${q}`),
          call<Staff[]>(`/api/staff?${q}`),
          call<Message[]>(`/api/messages/direct?${q}`),
          call<CrowdForecast[]>(`/api/crowd/forecasts?${q}`),
          call<AiAnalysis[]>(`/api/analyses?${q}`).catch(() => [] as AiAnalysis[]), // stored analyses of messages this account may read
          call<RedCard[]>(`/api/red-cards?${q}`).catch(() => [] as RedCard[]), // an older hub has no red cards; the rest must still load
        ])
        if (stopped) return
        if (!me.staff && !viewer) throw new ApiError('Your account is not on the staff list of this event. Ask an admin to add your email.', 'staff_required', 403)
        identity.current = me.staff?.id ?? null
        setChat(me.staff?.id ?? '', ev.channels)
        if (me.staff) try { localStorage.setItem(cacheKey, JSON.stringify({ id: me.staff.id, channels: ev.channels })) } catch { /* Queue writes still fail explicitly if storage is full. */ }
        verified = true
        // Publish the newly loaded channel catalogue immediately. Waiting for every room's history
        // request here made the iPhone chat list look empty while those requests were still pending.
        d({ type: 'set_network', value: 'hub_online' })
        const inChannels = (await Promise.all(ev.channels.map((c) => call<Message[]>(`/api/channels/${c.id}/messages`)))).flat()
        if (stopped) return
        const pending = (queue?.getSnapshot() ?? []).filter(p => p.kind === 'message' && p.state !== 'sent').map(p => ({ ...p.body, delivery_state: p.state === 'queued' ? 'queued' : p.state } as unknown as Message))
        d({ type: 'sync', incidents, staff, crowd, redCards, messages: [...inChannels, ...dms, ...pending] })
        d({ type: 'upsert', analyses })
        flush()
      } catch (e) {
        if (stopped) return
        verified = false
        d({ type: 'fail', error: errorOf(e) })
      } finally { loading = false }
    }
    const onIncident = (i: Incident) => { d({ type: 'upsert', incidents: [i] }); if (i.id === ref.current.selectedIncident) timeline(i.id) }
    conn.on('IncidentCreated', onIncident)
    conn.on('IncidentUpdated', onIncident)
    conn.on('StaffUpdated', (p: Staff) => d({ type: 'upsert', staff: [p] }))
    conn.on('MessageReceived', (m: Message) => d({ type: 'upsert', messages: [m] }))
    conn.on('AiAnalysisSuggested', (a: AiAnalysis) => d({ type: 'upsert', analyses: [a] }))
    conn.on('RedCardUpdated', (c: RedCard) => d({ type: 'upsert', redCards: [c] }))
    conn.onreconnecting(() => d({ type: 'set_network', value: 'hub_lost' }))
    conn.onreconnected(() => void load())
    const start = async () => {
      try { await conn.start(); await load() } catch { d({ type: 'set_network', value: 'hub_lost' }); if (!stopped) setTimeout(start, 3000) }
    }
    conn.onclose(() => { if (!stopped) setTimeout(start, 3000) })
    const resume = () => { if (!stopped && document.visibilityState !== 'hidden') { void load(); probeBluetooth() } }
    window.addEventListener('online', resume)
    window.addEventListener('sentra:retry-transmission', resume)
    document.addEventListener('visibilitychange', resume)
    void load()
    void start()
    return () => {
      stopped = true; verified = false; identity.current = null
      clearInterval(timer); unsubscribe?.()
      window.removeEventListener('online', resume)
      window.removeEventListener('sentra:retry-transmission', resume)
      document.removeEventListener('visibilitychange', resume)
      void conn.stop()
    }
  }, [on, owner, viewer, queue, d, timeline])

  return useCallback((a: Action) => {
    if (!API || !on) { d(a); if (a.type === 'create_incident' || a.type === 'send_message') a.onStored?.(); return }
    if (viewer && WRITES.has(a.type)) { d({ type: 'fail', error: 'Guest view is read-only. Sign in to make changes.' }); return }
    const st = ref.current
    const fail = (e: unknown) => d({ type: 'fail', error: errorOf(e) })
    const saved = (i: Incident) => d({ type: 'upsert', incidents: [i] })
    const inc = 'incidentId' in a ? st.incidents.find((i) => i.id === a.incidentId) : undefined
    /**
     * Runs an incident action with the version the console holds. If the hub answers version_conflict (the escalation
     * engine or another console changed it a moment ago, or a second click left before the first answer), it reloads the
     * incident and runs the action once more on the fresh version; `run` returns null when there is nothing left to do.
     */
    const onIncident = (first: Incident, run: (i: Incident) => Promise<Incident> | null) => {
      const go = run(first)
      if (!go) return
      go.then(saved, async (e: unknown) => {
        if (!(e instanceof ApiError && e.code === 'version_conflict')) return fail(e)
        try {
          const fresh = await call<Incident>(`/api/incidents/${first.id}`)
          saved(fresh)
          const again = run(fresh)
          if (again) saved(await again)
        } catch (e2) { fail(e2) }
      })
    }
    const red = (path: string, body: object) => void call<RedCard>(`/api/red-cards${path}`, body).then((c) => d({ type: 'upsert', redCards: [c] }), fail)
    switch (a.type) {
      // the hub takes who and when from the account and its own clock
      case 'red_raise': return red('', { id: a.id, event_id: EVENT_ID, zone_id: a.zoneId, reason: a.reason.trim() || null })
      case 'red_receipt': return red(`/${a.cardId}/receipt`, {})
      case 'red_vote': return red(`/${a.cardId}/vote`, {})
      case 'red_stand_down': return red(`/${a.cardId}/stand-down`, { reason: a.reason })
      case 'dispatch':
        if (!inc) return
        onIncident(inc, (i) => i.assignee_id === a.staffId && i.status === 'assigned' ? null
          : call<Incident>(`/api/incidents/${i.id}/assign`, { request_id: uuid(), staff_id: a.staffId, expected_version: i.version }))
        return
      case 'set_status': {
        if (!inc) return
        const target = a.status === 'reported' ? 'reviewed' : a.status // reopening goes back to review
        onIncident(inc, (i) => i.status === target ? null : call<Incident>(`/api/incidents/${i.id}/status`, {
          request_id: uuid(), status: target, reason: a.reason?.trim() || 'Set from the command center', expected_version: i.version,
        }))
        return
      }
      case 'create_incident': {
        if (!queue) return fail(new Error('Sign in before saving a transmission.'))
        const id = a.id ?? uuid()
        if (queue.find(id)) { a.onStored?.(); return }
        const now = a.createdAt ?? new Date().toISOString()
        if (!a.id) createdHere.current.add(id)
        try {
          queue.enqueue({
            id, kind: 'incident', priority: a.priority, createdAt: now,
            expiresAt: new Date(Date.parse(now) + (a.priority === 'critical' ? 3600_000 : 2 * 3600_000)).toISOString(),
            body: { id, event_id: EVENT_ID, category: a.category, priority: a.priority, description: a.description,
              location: a.location ?? { ...locationOf(a.zoneId, a.at, now), zone_id: zoneById(a.zoneId)?.id ?? null },
              source_message_id: null, created_at: now },
          })
          a.onStored?.()
        } catch (e) { fail(e) }
        return
      }
      case 'send_message': {
        const body = a.body.trim().slice(0, 2000)
        if (!body) return
        if (!queue || !identity.current) return fail(new Error('Connect to the hub once to load your staff identity and channels before composing messages offline.'))
        const now = Date.now()
        const m: Message = {
          id: uuid(), event_id: EVENT_ID, sender_id: identity.current, channel_id: 'channel' in a.to ? a.to.channel : null, recipient_id: 'recipient' in a.to ? a.to.recipient : null,
          body, priority: a.priority, created_at: new Date(now).toISOString(), expires_at: new Date(now + 15 * 60_000).toISOString(), delivery_state: 'queued',
        }
        try {
          queue.enqueue({ id: m.id, kind: 'message', priority: m.priority, createdAt: m.created_at, expiresAt: m.expires_at, body: { ...m } })
          d({ type: 'upsert', messages: [m] })
          a.onStored?.()
        } catch (e) { fail(e) }
        return
      }
      default: d(a)
    }
  }, [on, viewer, d, queue])
}

/** Actions that change something at the hub; a guest (read-only view) may not run them. */
const WRITES = new Set<Action['type']>(['red_raise', 'red_receipt', 'red_vote', 'red_stand_down', 'dispatch', 'set_status', 'create_incident', 'send_message'])
