import { useEffect, useMemo, useState, useSyncExternalStore } from 'react'
import { Check, Clock, RotateCw, Send, TriangleAlert } from 'lucide-react'
import { useAuth } from '../auth/AuthGate'
import { transmissions } from '../delivery'
import { API } from '../live'
import { useStore } from '../store'
import { bluetoothGateway, isIosApp } from '../iosGateway'

const labels = { queued: 'Waiting on this phone', sent: 'Accepted by hub', failed: 'Refused by hub', expired: 'Expired before acceptance' }
export function TransmissionPanel({ active }: { active: boolean }) {
  const { profile } = useAuth()
  const { s } = useStore()
  const queue = useMemo(() => transmissions(profile.id), [profile.id])
  const items = useSyncExternalStore(queue.subscribe, queue.getSnapshot)
  const waiting = items.filter(p => p.state === 'queued').length
  const reconnect = () => window.dispatchEvent(new Event('sentra:retry-transmission'))
  const [keyId, setKeyId] = useState('pi1')
  const [keyBase64, setKeyBase64] = useState('')
  const [gatewayState, setGatewayState] = useState('')
  useEffect(() => {
    if (!isIosApp()) return
    bluetoothGateway.status().then(value => {
      setKeyId(value.keyId || 'pi1')
      setGatewayState(value.configured ? 'Gateway key saved securely on this iPhone.' : 'Add the gateway key to enable Bluetooth sending.')
    }).catch(() => setGatewayState('Bluetooth gateway is unavailable in this iOS build.'))
  }, [])
  return (
    <section className="wristbands transmission" aria-label="Transmission" hidden={!active}>
      <header className="admin-head"><h1>Transmission</h1><button type="button" className="btn" onClick={reconnect}><RotateCw size={16} />Try connection</button></header>
      <div className="admin-body">
        {isIosApp() && <form className="gateway-setup" onSubmit={async e => {
          e.preventDefault()
          try {
            const result = await bluetoothGateway.configure({ keyId: keyId.trim(), keyBase64: keyBase64.trim() })
            setKeyBase64('')
            setGatewayState(`Gateway ${result.keyId} is ready. Messages send over Bluetooth.`)
            reconnect()
          } catch (error) { setGatewayState(error instanceof Error ? error.message : 'Could not save gateway key.') }
        }}>
          <strong>Bluetooth gateway</strong>
          <label>Key ID<input value={keyId} onChange={e => setKeyId(e.target.value)} autoCapitalize="none" autoCorrect="off" /></label>
          <label>Gateway key (base64)<input type="password" value={keyBase64} onChange={e => setKeyBase64(e.target.value)} autoComplete="off" autoCapitalize="none" autoCorrect="off" /></label>
          <button type="submit" className="btn" disabled={!keyId.trim() || !keyBase64.trim()}>Save key securely</button>
          {gatewayState && <p role="status">{gatewayState}</p>}
        </form>}
        <p role="status">{isIosApp() ? gatewayState || 'Checking Bluetooth key setup…' : API ? s.network === 'hub_online' ? 'Connected to the event hub.' : 'The hub is not connected. Pending items stay on this phone.' : 'Simulation: nothing is sent to a hub.'} {waiting > 0 && `${waiting} waiting.`}</p>
        {queue.problem && <p className="form-err" role="alert">{queue.problem}</p>}
        {s.error && <p className="form-err" role="alert">{s.error}</p>}
        <p className="hint">Reports, SOS and messages are saved before sending. Accepted means the hub has received the item; it does not mean someone has acted on it. Keep SENTRA open to send. Transmission resumes when you return to the app.</p>
        {items.length === 0 ? <p className="empty">No saved transmissions yet.</p> : <ol className="transmission-list">
          {[...items].reverse().map(item => (
            <li key={item.id} data-state={item.state}>
              {item.state === 'sent' ? <Check size={20} /> : item.state === 'queued' ? <Clock size={20} /> : <TriangleAlert size={20} />}
              <div><b>{item.kind === 'message' ? 'Message' : item.priority === 'critical' ? 'SOS / critical report' : 'Incident report'} · {labels[item.state]}</b>
                <p>{String(item.body.description ?? item.body.body ?? '')}</p>
                <small>{new Date(item.createdAt).toLocaleString()} · {item.priority}{item.attempts > 0 && ` · ${item.attempts} attempt${item.attempts === 1 ? '' : 's'}`}</small>
                {item.error && <p className="form-err">{item.error}</p>}
              </div>
              {item.state === 'failed' && <button type="button" className="btn" onClick={() => { queue.retry(item.id); reconnect() }}><Send size={16} />Retry</button>}
            </li>
          ))}
        </ol>}
      </div>
    </section>
  )
}
