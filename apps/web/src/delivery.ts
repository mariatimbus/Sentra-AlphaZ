export interface NewTransmission {
  id: string
  kind: 'incident' | 'message'
  priority: 'critical' | 'urgent' | 'normal' | 'low'
  createdAt: string
  expiresAt: string
  body: Record<string, unknown>
}
export interface Transmission extends NewTransmission {
  state: 'queued' | 'sent' | 'failed' | 'expired'
  attempts: number
  nextAttemptAt: number
  error?: string
}
type PhoneStorage = Pick<Storage, 'getItem' | 'setItem'>
const priorities = { critical: 0, urgent: 1, normal: 2, low: 3 }
const messageOf = (e: unknown) => e instanceof Error ? e.message : 'Transmission failed.'
const statusOf = (e: unknown) => typeof e === 'object' && e !== null && 'status' in e ? Number(e.status) : 0
const valid = (item: unknown): item is Transmission => {
  if (!item || typeof item !== 'object') return false
  const p = item as Transmission
  return typeof p.id === 'string' && ['incident', 'message'].includes(p.kind) && p.priority in priorities
    && Number.isFinite(Date.parse(p.createdAt)) && Number.isFinite(Date.parse(p.expiresAt))
    && !!p.body && typeof p.body === 'object' && !Array.isArray(p.body)
    && ['queued', 'sent', 'failed', 'expired'].includes(p.state)
    && Number.isInteger(p.attempts) && p.attempts >= 0 && Number.isFinite(p.nextAttemptAt)
}

/** Durable before sending. A server response, never a successful local write, means Sent. */
export class TransmissionQueue {
  private readonly key: string
  private items: Transmission[] = []
  private running = false
  private listeners = new Set<() => void>()
  readonly problem?: string

  private readonly storage: PhoneStorage
  private readonly clock: () => number

  constructor(storage: PhoneStorage, owner: string, clock: () => number = Date.now) {
    this.storage = storage
    this.clock = clock
    this.key = `sentra:transmissions:v1:${encodeURIComponent(owner)}`
    try {
      const saved = storage.getItem(this.key)
      const entries: unknown = saved ? JSON.parse(saved) : []
      if (!Array.isArray(entries) || !entries.every(valid)) throw Error('Unreadable pending transmissions')
      this.items = entries
    } catch {
      this.problem = 'Phone storage could not be read. Pending transmissions were preserved; no new transmission can be saved.'
    }
  }

  getSnapshot = (): readonly Transmission[] => this.items
  subscribe = (listener: () => void) => { this.listeners.add(listener); return () => { this.listeners.delete(listener) } }
  find = (id: string) => this.items.find(p => p.id === id)

  private save(items: Transmission[]) {
    if (this.problem) throw Error(this.problem)
    // Keep every unsent item. Only old receipts are removed, never pending traffic.
    const receipts = new Set(items.filter(p => p.state === 'sent' || p.state === 'expired').slice(-50).map(p => p.id))
    const next = items.filter(p => p.state === 'queued' || p.state === 'failed' || receipts.has(p.id))
    this.storage.setItem(this.key, JSON.stringify(next))
    this.items = next
    this.listeners.forEach(listener => listener())
  }

  enqueue(input: NewTransmission) {
    if (this.problem) throw Error(this.problem)
    if (this.find(input.id)) return
    if (this.items.filter(p => p.state === 'queued' || p.state === 'failed').length >= 200) {
      throw Error('The phone transmission queue is full. Send or resolve pending items before adding another.')
    }
    const item: Transmission = { ...input, state: 'queued', attempts: 0, nextAttemptAt: this.clock() }
    if (!valid(item)) throw Error('The transmission is incomplete and could not be saved.')
    this.save([...this.items, item])
  }

  retry(id: string) {
    this.save(this.items.map(p => p.id === id && p.state === 'failed'
      ? { ...p, state: 'queued', error: undefined, nextAttemptAt: this.clock() } : p))
  }

  private patch(id: string, patch: Partial<Transmission>) {
    this.save(this.items.map(p => p.id === id ? { ...p, ...patch } : p))
  }

  expire() {
    if (this.problem) return
    const now = this.clock()
    const expired = this.items.map(p => p.state === 'queued' && Date.parse(p.expiresAt) <= now
      ? { ...p, state: 'expired' as const, error: 'Expired before the hub accepted it.' } : p)
    if (expired.some((p, index) => p !== this.items[index])) this.save(expired)
  }

  async flush(send: (item: Transmission) => Promise<void>) {
    if (this.running || this.problem) return
    this.running = true
    try {
      while (true) {
        const now = this.clock()
        this.expire()
        const next = this.items.filter(p => p.state === 'queued' && p.nextAttemptAt <= now)
          .sort((a, b) => priorities[a.priority] - priorities[b.priority] || Date.parse(a.createdAt) - Date.parse(b.createdAt))[0]
        if (!next) return
        const attempts = next.attempts + 1
        this.patch(next.id, { attempts, nextAttemptAt: now + Math.min(60_000, 2000 * 2 ** Math.min(attempts - 1, 5)) })
        try {
          await send(next)
          this.patch(next.id, { state: 'sent', error: undefined })
        } catch (e) {
          const status = statusOf(e)
          const refused = status >= 400 && status < 500 && ![401, 408, 429].includes(status)
          this.patch(next.id, { state: refused ? 'failed' : 'queued', error: messageOf(e) })
          // A lost network or expired session is shared by the batch. Back off instead of hammering the radio.
          if (!refused) return
        }
      }
    } finally { this.running = false }
  }
}

const queues = new Map<string, TransmissionQueue>()
export function transmissions(owner: string) {
  let queue = queues.get(owner)
  if (!queue) { queue = new TransmissionQueue(localStorage, owner); queues.set(owner, queue) }
  return queue
}
