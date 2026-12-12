// Live mode: when VITE_API_URL is set the console reads and writes the SENTRA backend (backend/) instead of the simulation.
import { useCallback, useEffect, useRef, type Dispatch } from 'react'
import { HubConnectionBuilder, LogLevel } from '@microsoft/signalr'
import { devToken, supabase } from './auth/supabase'
import { uuid } from './uuid'
import { setChat, ME, type ApiChannel } from './data/chat'
import { EVENT_ID, zoneById } from './data/venue'
import { locationOf, type Action, type State } from './store'
import type { AiAnalysis, CrowdForecast, Incident, Message, RedCard, Staff, TimelineEntry } from './types'

const apiSetting = (import.meta.env.VITE_API_URL as string | undefined)?.trim()
/** "auto": the hub on port 5080 of whatever host served this page, so phones and laptops on the LAN need no fixed IP */
export const API = apiSetting === 'auto' ? `${location.protocol}//${location.hostname}:5080` : apiSetting?.replace(/\/$/, '') || null

const token = async () => devToken ?? (await supabase?.auth.getSession())?.data.session?.access_token ?? ''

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
    headers: { Authorization: `Bearer ${await token()}`, ...(body !== undefined && { 'Content-Type': type ?? 'application/json' }) },
    body: body === undefined ? undefined : type ? (body as string) : JSON.stringify(body),
  })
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
export function useLive(s: State, d: Dispatch<Action>, on = true): Dispatch<Action> {
  const ref = useRef(s)
  useEffect(() => { ref.current = s })

  const timeline = useCallback((id: string) => {
    call<AuditDto[]>(`/api/incidents/${id}/timeline`).then((rows) => d({ type: 'timeline', incidentId: id, entries: toTimeline(id, rows) })).catch(() => {})
  }, [d])

  const post = useCallback((m: Message) =>
    call<Message>('/api/messages', { id: m.id, event_id: m.event_id, channel_id: m.channel_id, recipient_id: m.recipient_id, body: m.body, priority: m.priority })
      .then((saved) => d({ type: 'upsert', messages: [saved] })), [d]) // a failure leaves it queued; it is resent on the next sync

  const selected = s.selectedIncident
  useEffect(() => { if (API && on && selected) timeline(selected) }, [on, selected, timeline])

  useEffect(() => {
    if (!API || !on) return
    let stopped = false
    const q = `event_id=${EVENT_ID}`
    const conn = new HubConnectionBuilder()
      .withUrl(`${API}/hubs/operations?${q}`, { accessTokenFactory: token })
      .withAutomaticReconnect({ nextRetryDelayInMilliseconds: () => 3000 }) // keep trying for as long as the console is open
      .configureLogging(LogLevel.Warning)
      .build()

    const load = async () => {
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
        setChat(me.staff?.id ?? '', ev.channels)
        const inChannels = (await Promise.all(ev.channels.map((c) => call<Message[]>(`/api/channels/${c.id}/messages`)))).flat()
        const queued = ref.current.messages.filter((m) => m.sender_id === ME && m.delivery_state === 'queued')
        d({ type: 'sync', incidents, staff, crowd, redCards, messages: [...inChannels, ...dms, ...queued] })
        d({ type: 'upsert', analyses })
        queued.forEach((m) => void post(m).catch(() => {}))
      } catch (e) {
        d({ type: 'fail', error: errorOf(e) })
      }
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
    void start()
    return () => { stopped = true; void conn.stop() }
  }, [on, d, post, timeline])

  return useCallback((a: Action) => {
    if (!API || !on) return d(a)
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
        if (!ME) return fail(new Error('Your account is not linked to a staff record, so it cannot file reports.'))
        const now = new Date().toISOString()
        call<Incident>('/api/incidents', {
          id: uuid(), event_id: EVENT_ID, category: a.category, priority: a.priority, description: a.description,
          location: a.location ?? { ...locationOf(a.zoneId, a.at, now), zone_id: zoneById(a.zoneId)?.id ?? null },
          reporter_id: ME, source_message_id: null, created_at: now,
        }).then((i) => { saved(i); d({ type: 'select_incident', id: i.id }) }, fail)
        return
      }
      case 'send_message': {
        const body = a.body.trim().slice(0, 2000)
        if (!body) return
        if (!ME) return fail(new Error('Your account is not linked to a staff record, so it cannot send messages.'))
        const now = Date.now()
        const m: Message = {
          id: uuid(), event_id: EVENT_ID, sender_id: ME, channel_id: 'channel' in a.to ? a.to.channel : null, recipient_id: 'recipient' in a.to ? a.to.recipient : null,
          body, priority: a.priority, created_at: new Date(now).toISOString(), expires_at: new Date(now + 15 * 60_000).toISOString(), delivery_state: 'queued',
        }
        d({ type: 'upsert', messages: [m] })
        void post(m).catch(() => {})
        return
      }
      default: d(a)
    }
  }, [on, d, post])
}
