import { useEffect, useState } from 'react'
import { useStore } from '../store'
import { ME } from '../data/chat'
import { zoneById } from '../data/venue'
import { alarmFor, type Alarm } from './model'
import './redcard.css'

const TEXT: Record<Alarm['kind'], [string, string, string]> = {
  raised: ['Red card', 'Stand by to stop.', 'I got it'],
  stopped: ['Stop the show', 'Three roles voted to stop.', 'Done'],
  stood_down: ['Stand down', 'The red card was withdrawn.', 'OK'],
}

// browsers only allow sound after a tap, so the audio context is opened on the first one anywhere in the console
let audio: AudioContext | null = null
const unlock = () => { audio ??= 'AudioContext' in window ? new AudioContext() : null; void audio?.resume() }

function beep(urgent: boolean) {
  navigator.vibrate?.(urgent ? [400, 100, 400] : 200)
  if (!audio || audio.state !== 'running') return
  for (const [at, hz] of urgent ? [[0, 988], [0.22, 740], [0.44, 988]] : [[0, 523]]) {
    const o = audio.createOscillator(), g = audio.createGain()
    o.type = 'square'; o.frequency.value = hz; g.gain.value = 0.25
    o.connect(g).connect(audio.destination)
    o.start(audio.currentTime + at); o.stop(audio.currentTime + at + 0.18)
  }
}

async function notify(title: string, options: NotificationOptions) {
  if (!('Notification' in window) || Notification.permission !== 'granted') return
  await navigator.serviceWorker.register(`${import.meta.env.BASE_URL}sw.js`)
  const worker = await navigator.serviceWorker.ready
  await worker.showNotification(title, options)
  return async () => (await worker.getNotifications({ tag: options.tag })).forEach((n) => n.close())
}

/** Takes over the screen of everybody a red card concerns, wherever they are in the console. */
export function RedAlarm() {
  const { s, d } = useStore()
  const [dismissed, setDismissed] = useState<string[]>([])
  const meId = s.live ? ME : s.redAs
  const alarm = alarmFor(s.redCards, meId, s.now, dismissed)
  const key = alarm ? `${alarm.card.id}:${alarm.kind}:${meId}` : ''

  useEffect(() => {
    addEventListener('pointerdown', unlock)
    return () => removeEventListener('pointerdown', unlock)
  }, [])

  useEffect(() => {
    if (!alarm) return
    const urgent = alarm.kind !== 'stood_down'
    beep(urgent)
    const loop = urgent ? setInterval(() => beep(true), 1500) : 0
    // shortcut: reaches a phone only while SENTRA is open or in the background; a closed app needs web push from the hub
    const note = notify(`${TEXT[alarm.kind][0]}: ${zoneById(alarm.card.zone_id)?.name}`, { body: alarm.card.reason ?? TEXT[alarm.kind][1], tag: `${alarm.card.id}:${alarm.kind}`, requireInteraction: urgent })
      .catch(() => undefined) // the full-screen alarm and sound still fire
    return () => { clearInterval(loop); void note.then((close) => close?.()); navigator.vibrate?.(0) }
  }, [key]) // eslint-disable-line react-hooks/exhaustive-deps -- one alarm per card, state and person, not per tick

  if (!alarm) return null
  const [title, line, action] = TEXT[alarm.kind]
  const at = alarm.card.decided_at ?? alarm.card.raised_at
  return (
    <dialog key={key} ref={(el) => { if (el && !el.open) el.showModal() }} className={`rc-alarm is-${alarm.kind}`} role="alertdialog" aria-label={title} onCancel={(e) => e.preventDefault()}>
      <b>{title}</b>
      <strong>{zoneById(alarm.card.zone_id)?.name}</strong>
      <p>{alarm.card.stand_down_reason ?? alarm.card.reason ?? line}</p>
      <time>{new Date(at).toLocaleTimeString('en-GB')}</time>
      <button type="button" autoFocus onClick={() => {
        if (alarm.kind === 'raised') { d({ type: 'red_receipt', cardId: alarm.card.id, at: Date.now() }); location.hash = 'red-card' }
        else setDismissed((x) => [...x, alarm.card.id])
      }}>{action}</button>
      {alarm.kind === 'raised' && s.error && <p role="alert">{s.error}</p>}
    </dialog>
  )
}
