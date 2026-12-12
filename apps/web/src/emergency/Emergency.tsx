import { useEffect, useRef, useState } from 'react'
import { Flame, HeartPulse, QrCode, ShieldAlert, Siren, Users, Wifi, WifiOff, X } from 'lucide-react'
import { useAuth } from '../auth/AuthGate'
import { zoneById } from '../data/venue'
import { useStore } from '../store'
import { ReportForm } from '../ui/Chrome'
import type { Category } from '../types'
import { isExpired, makeReport, statusOf, type Outbox } from './outbox'
import { Scanner } from './Scanner'
import { loadLastZone, saveLastZone } from './zone'
import './emergency.css'

const QUICK: [Category, string, typeof Flame][] = [['medical', 'Medical', HeartPulse], ['security', 'Security', ShieldAlert], ['fire_safety', 'Fire', Flame], ['crowd', 'Crowd', Users]]
const NAME: Partial<Record<Category, string>> = { ...Object.fromEntries(QUICK.map(([k, n]) => [k, n])), other: 'SOS' }
const HOLD_MS = 2000
const age = (ms: number) => (ms < 60_000 ? `${Math.max(0, Math.floor(ms / 1000))} seconds ago` : ms < 3600_000 ? `${Math.floor(ms / 60_000)} min ago` : `${Math.floor(ms / 3600_000)} h ago`)

export function Emergency({ outbox, onClose }: { outbox: Outbox; onClose: () => void }) {
  const { s } = useStore()
  const { profile } = useAuth()
  const [reported, setReported] = useState(false)
  const [zone, setZone] = useState(loadLastZone)
  const [scanning, setScanning] = useState(false)
  const [holding, setHolding] = useState(false)
  const [now, setNow] = useState(Date.now)
  const timer = useRef(0)
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 500)
    return () => { clearInterval(t); clearTimeout(timer.current) }
  }, [])

  const send = (kind: Category | 'sos') => {
    navigator.vibrate?.(kind === 'sos' ? [200, 80, 200] : 80)
    outbox.add(makeReport(kind, zone, profile.id, Date.now()))
    setNow(Date.now())
  }
  const press = () => {
    if (holding) return
    setHolding(true)
    timer.current = window.setTimeout(() => { setHolding(false); send('sos') }, HOLD_MS)
  }
  const release = () => { clearTimeout(timer.current); setHolding(false) }

  const online = s.network === 'hub_online'
  const last = outbox.items.at(-1)
  const status = last && (isExpired(last, now) && last.state === 'waiting' ? 'Expired' : statusOf(last, s.incidents))
  const stale = zone && now - Date.parse(zone.at) > 15 * 60_000

  return (
    <div className="em" role="dialog" aria-modal="true" aria-label="Emergency mode">
      <header>
        <b className="em-brand">SENTRA</b>
        <button type="button" className="em-close" onClick={onClose}><X size={20} />Exit</button>
      </header>
      {scanning
        ? <Scanner onClose={() => setScanning(false)} onZone={(z) => { const v = { zoneId: z.id, at: new Date().toISOString() }; saveLastZone(v); setZone(v); setScanning(false) }} />
        : <main>
          <h1>Emergency mode</h1>
          {!s.live && <p className="em-note"><b>Demo. Nobody is alerted.</b> Reports stay in this browser. In a real emergency call 112.</p>}

          {last && (
            <div className={`em-status is-${status!.toLowerCase()}`} role="status">
              <span><b>{NAME[last.category]}: {status}</b>
                <small>{status === 'Waiting' ? (now < last.sendAfter ? `Sending in ${Math.ceil((last.sendAfter - now) / 1000)} s` : 'No hub yet. Kept on this phone, retrying. Use the radio too.')
                  : status === 'Sent' ? (s.live ? 'The hub has it. Nobody has confirmed yet.' : 'Added to the simulated console. Nobody was alerted.')
                  : status === 'Confirmed' ? 'The command centre is on it.'
                  : status === 'Expired' ? 'Too old to send. Use the radio.' : last.error ?? 'Use the radio.'}</small></span>
              {now < last.sendAfter && <button type="button" className="em-btn" onClick={() => outbox.undo(last.id)}>Undo</button>}
            </div>
          )}

          <button type="button" className={`em-sos${holding ? ' is-holding' : ''}`}
            onPointerDown={press} onPointerUp={release} onPointerLeave={release} onPointerCancel={release} onContextMenu={(e) => e.preventDefault()}
            onKeyDown={(e) => { if ((e.key === ' ' || e.key === 'Enter') && !e.repeat) { e.preventDefault(); press() } }} onKeyUp={release} onBlur={release}
            // a screen reader activates without press and release: ask instead of holding
            onClick={(e) => { if (e.detail === 0 && !holding && window.confirm('Send SOS now?')) send('sos') }}>
            <Siren size={36} /><b>SOS</b><small>{holding ? 'Keep holding…' : 'Hold for 2 seconds'}</small>
          </button>

          <div className="em-quick">
            {QUICK.map(([k, label, Icon]) => <button key={k} type="button" onClick={() => send(k)}><Icon size={28} />{label}</button>)}
          </div>

          <section className="em-zone" aria-label="Last known location">
            <small>Last known location</small>
            <b>{zone ? zoneById(zone.zoneId)!.name : 'Unknown'}</b>
            <small className={stale ? 'is-stale' : undefined}>{zone ? `Confirmed ${age(now - Date.parse(zone.at))}${stale ? '. You may have moved, scan again.' : ''}` : 'Scan a zone code so help knows where you are.'}</small>
            <button type="button" className="em-btn" onClick={() => setScanning(true)}><QrCode size={20} />Scan zone code</button>
          </section>

          <details className="em-inc">
            <summary>Add details <small>optional · category, priority, place, photo, text</small></summary>
            <ReportForm optional pinnable={false} onDone={() => setReported(true)} />
            {reported && <p className="em-note">Incident created.</p>}
          </details>

          <p className={`em-net${online ? '' : ' is-off'}`}>{online ? <Wifi size={18} /> : <WifiOff size={18} />}{s.live ? (online ? 'Hub connected' : 'Hub not reachable') : (online ? 'Simulated hub connected' : 'Simulated hub not reachable')}</p>
          <a className="em-link" href="#zone-codes">Print the zone codes</a>
        </main>}
    </div>
  )
}
