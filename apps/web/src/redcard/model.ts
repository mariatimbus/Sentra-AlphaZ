// Red card rules. The hub enforces them (backend Services/RedCards.cs); this copy drives the simulation and the screens.
import type { RedCard, Role, Staff } from '../types'

export const QUORUM = 3
export const VOTING: Role[] = ['commander', 'safety_officer', 'stage_manager', 'security_chief']
const ALERTED: Role[] = [...VOTING, 'sound_engineer', 'lighting_operator', 'screen_operator']
/** a decision older than this no longer interrupts anybody */
export const RECENT_MS = 2 * 60_000

export type RedAction =
  | { type: 'red_raise'; id: string; zoneId: string; reason: string; at: number }
  | { type: 'red_receipt'; cardId: string; at: number }
  | { type: 'red_vote'; cardId: string; at: number }
  | { type: 'red_stand_down'; cardId: string; reason: string; at: number }

export const votingRole = (p: Staff | undefined) => VOTING.find((r) => p?.roles.includes(r))
/** The role this person's vote would count as, or undefined when their vote is not needed or already given. */
export const openRole = (c: RedCard, p: Staff | undefined) =>
  c.status !== 'raised' || !p || c.votes.some((v) => v.staff_id === p.id) ? undefined : VOTING.find((r) => p.roles.includes(r) && c.votes.every((v) => v.role !== r))
export const canStandDown = (c: RedCard, p: Staff | undefined) => c.status === 'raised' && !!p && (p.id === c.raised_by || p.roles.includes('commander'))

export function apply(cards: RedCard[], a: RedAction, me: Staff, staff: Staff[], eventId: string): RedCard[] {
  const at = new Date(a.at).toISOString()
  if (a.type === 'red_raise') {
    const role = votingRole(me)
    if (!role || cards.some((c) => c.zone_id === a.zoneId && c.status === 'raised')) return cards // one open card per stage
    const recipient_ids = staff.filter((p) => p.id !== me.id && p.status !== 'off_duty'
      && (p.roles.some((r) => ALERTED.includes(r)) || (p.roles.includes('security_responder') && p.location.zone_id === a.zoneId))).map((p) => p.id)
    return [{ id: a.id, event_id: eventId, zone_id: a.zoneId, reason: a.reason.trim() || null, raised_by: me.id, raised_at: at,
      status: 'raised', decided_at: null, stand_down_reason: null, recipient_ids, receipts: [], votes: [{ staff_id: me.id, role, at }] }, ...cards]
  }
  return cards.map((c) => {
    if (c.id !== a.cardId) return c
    if (a.type === 'red_receipt')
      return !c.recipient_ids.includes(me.id) || c.receipts.some((r) => r.staff_id === me.id) ? c : { ...c, receipts: [...c.receipts, { staff_id: me.id, at }] }
    if (a.type === 'red_vote') {
      const role = openRole(c, me)
      if (!role) return c
      const votes = [...c.votes, { staff_id: me.id, role, at }]
      return votes.length < QUORUM ? { ...c, votes } : { ...c, votes, status: 'stopped', decided_at: at }
    }
    return !canStandDown(c, me) || !a.reason.trim() ? c : { ...c, status: 'stood_down', decided_at: at, stand_down_reason: a.reason.trim() }
  })
}

/** Every step only adds to a card, so the longer record is the newer one (a late SignalR event never undoes a receipt). */
const steps = (c: RedCard) => c.receipts.length + c.votes.length + (c.status === 'raised' ? 0 : 1000)
export const mergeCards = (old: RedCard[], incoming: RedCard[]) => {
  const out = [...old]
  for (const c of incoming) {
    const i = out.findIndex((x) => x.id === c.id)
    if (i < 0) out.unshift(c)
    else if (steps(c) >= steps(out[i])) out[i] = c
  }
  return out
}

export interface Alarm { card: RedCard; kind: RedCard['status'] }
/** What must take over this person's screen right now, if anything. */
export function alarmFor(cards: RedCard[], me: string, now: number, dismissed: string[]): Alarm | null {
  const mine = (c: RedCard) => c.recipient_ids.includes(me) || c.raised_by === me
  const decided = cards.find((c) => c.status !== 'raised' && mine(c) && !dismissed.includes(c.id) && now - Date.parse(c.decided_at!) < RECENT_MS)
  const raised = cards.find((c) => c.status === 'raised' && c.recipient_ids.includes(me) && !c.receipts.some((r) => r.staff_id === me))
  const card = raised ?? decided
  return card ? { card, kind: card.status } : null
}
