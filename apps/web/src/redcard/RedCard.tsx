import { useState } from 'react'
import { Bell, Check, X } from 'lucide-react'
import { useStore } from '../store'
import { ME } from '../data/chat'
import { zoneById, ZONES } from '../data/venue'
import { ROLE_LABEL } from '../theme'
import { uuid } from '../uuid'
import { HoldButton } from '../ui/HoldButton'
import type { RedCard } from '../types'
import { canStandDown, openRole, QUORUM, votingRole } from './model'
import '../emergency/emergency.css'
import './redcard.css'

const STAGES = ZONES.filter((z) => z.kind === 'stage')
const clock = (iso: string) => new Date(iso).toLocaleTimeString('en-GB')
const TITLE: Record<RedCard['status'], string> = { raised: 'Red card open', stopped: 'Show stopped', stood_down: 'Stood down' }

export function RedCardScreen({ onClose }: { onClose: () => void }) {
  const { s, d } = useStore()
  const [stage, setStage] = useState(() => s.redCards.find((c) => c.status === 'raised')?.zone_id ?? STAGES[0].id)
  const [reason, setReason] = useState('')
  const [standReason, setStandReason] = useState('')
  const [permission, setPermission] = useState(() => ('Notification' in window ? Notification.permission : 'unsupported'))
  const meId = s.live ? ME : s.redAs
  const me = s.staff.find((p) => p.id === meId)
  const card = s.redCards.filter((c) => c.zone_id === stage).sort((a, b) => b.raised_at.localeCompare(a.raised_at))[0]
  const open = card?.status === 'raised' ? card : undefined
  const person = (id: string) => s.staff.find((p) => p.id === id)
  const name = (id: string) => person(id)?.display_name.split(' · ')[0] ?? 'Unknown' // the role is written next to it

  return (
    <div className="em rc" role="dialog" aria-modal="true" aria-label="Red card">
      <header>
        <b className="em-brand">SENTRA</b>
        <button type="button" className="em-close" onClick={onClose}><X size={20} />Exit</button>
      </header>
      <main>
        <h1>Red card</h1>
        {!s.live && (
          <div className="em-note">
            <b>Demo. Nobody is alerted.</b>
            <label className="rc-field">Acting as
              <select value={s.redAs} onChange={(e) => d({ type: 'red_as', staffId: e.target.value })}>
                {s.staff.filter((p) => votingRole(p) || s.redCards.some((c) => c.recipient_ids.includes(p.id)) || p.roles.includes('sound_engineer'))
                  .map((p) => <option key={p.id} value={p.id}>{name(p.id)} · {ROLE_LABEL[p.roles[0]]}</option>)}
              </select>
            </label>
          </div>
        )}
        {s.error && <p className="rc-error" role="alert">{s.error}</p>}

        <div className="rc-stages" role="group" aria-label="Stage">
          {STAGES.map((z) => (
            <button key={z.id} type="button" aria-pressed={stage === z.id} onClick={() => setStage(z.id)}>
              {z.name.replace(' Stage', '')}
              {s.redCards.some((c) => c.zone_id === z.id && c.status === 'raised') && <i aria-label="red card open" />}
            </button>
          ))}
        </div>

        {card && (
          <section className={`rc-card is-${card.status}`} aria-live="polite">
            <h2>{TITLE[card.status]}</h2>
            <p className="rc-count"><b>{card.votes.length} of {QUORUM}</b> votes to stop</p>
            <ul className="rc-votes">
              {card.votes.map((v) => <li key={v.staff_id}><Check size={16} /><span>{ROLE_LABEL[v.role]} · {name(v.staff_id)}</span><time>{clock(v.at)}</time></li>)}
            </ul>
            <p>Raised by {name(card.raised_by)} at <time>{clock(card.raised_at)}</time>{card.reason && <> · {card.reason}</>}</p>
            {card.decided_at && <p><b>{TITLE[card.status]} at <time>{clock(card.decided_at)}</time></b>{card.stand_down_reason && <> · {card.stand_down_reason}</>}</p>}

            {openRole(card, me) && (
              <button type="button" className="rc-vote" onClick={() => d({ type: 'red_vote', cardId: card.id, at: Date.now() })}>Vote to stop the show</button>
            )}
            {canStandDown(card, me) && (
              <details>
                <summary>Stand down</summary>
                <form onSubmit={(e) => { e.preventDefault(); if (standReason.trim()) { d({ type: 'red_stand_down', cardId: card.id, reason: standReason, at: Date.now() }); setStandReason('') } }}>
                  <label className="rc-field">Why is it safe to continue?<input required maxLength={300} value={standReason} onChange={(e) => setStandReason(e.target.value)} /></label>
                  <button type="submit" className="em-btn">Stand down</button>
                </form>
              </details>
            )}

            <h3>Received {card.receipts.length} of {card.recipient_ids.length}</h3>
            <ul>
              {card.recipient_ids.map((id) => {
                const r = card.receipts.find((x) => x.staff_id === id)
                return <li key={id} className={r ? 'is-in' : undefined}>{r && <Check size={16} />}<span>{person(id) ? `${ROLE_LABEL[person(id)!.roles[0]]} · ${name(id)}` : name(id)}</span>{r ? <time>{clock(r.at)}</time> : <em>Not yet</em>}</li>
              })}
            </ul>
          </section>
        )}

        {!open && (votingRole(me) ? (
          <>
            <label className="rc-field">Reason (optional)
              <input value={reason} maxLength={300} onChange={(e) => setReason(e.target.value)} placeholder="What do you see?" />
            </label>
            <HoldButton className="rc-raise" ask={`Raise a red card on ${zoneById(stage)!.name}?`} hint="Hold for 2 seconds"
              onHeld={() => { navigator.vibrate?.([200, 80, 200]); d({ type: 'red_raise', id: uuid(), zoneId: stage, reason, at: Date.now() }); setReason('') }}>
              <b>Red card</b>
            </HoldButton>
            <p className="rc-hint">Alerts stage manager, sound, lights, screens and area security at once. The show stops when {QUORUM} roles vote.</p>
          </>
        ) : <p className="rc-hint">Only the commander, safety officer, stage manager or security chief can raise a red card.</p>)}

        {permission === 'default' && <button type="button" className="em-btn" onClick={() => void Notification.requestPermission().then(setPermission)}><Bell size={18} />Turn on notifications</button>}
        <p className="rc-hint">Alarms reach phones that have SENTRA open or in the background. Keep the radio and the written stop plan.</p>
      </main>
    </div>
  )
}
