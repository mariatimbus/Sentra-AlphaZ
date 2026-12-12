import { describe, expect, it } from 'vitest'
import { TransmissionQueue, type NewTransmission } from './delivery'

const draft = (id = 'report-1', priority: NewTransmission['priority'] = 'normal'): NewTransmission => ({
  id, kind: 'incident', priority, createdAt: '2026-12-12T10:00:00.000Z',
  expiresAt: '2026-12-12T12:00:00.000Z', body: { id, description: 'Inspection needed near the gate.' },
})
const storage = () => {
  const values = new Map<string, string>()
  return { getItem: (key: string) => values.get(key) ?? null, setItem: (key: string, value: string) => { values.set(key, value) } }
}
const start = Date.parse('2026-12-12T10:00:00.000Z')

describe('phone transmission queue', () => {
  it('survives an app restart, keeps the same id and waits for a real acknowledgement', async () => {
    const disk = storage()
    const first = new TransmissionQueue(disk, 'owner-a', () => start)
    first.enqueue(draft())
    const reopened = new TransmissionQueue(disk, 'owner-a', () => start)
    expect(reopened.getSnapshot()).toMatchObject([{ id: 'report-1', state: 'queued', attempts: 0 }])
    let acknowledge!: () => void
    const sending = reopened.flush(async item => {
      expect(item.body.id).toBe('report-1')
      await new Promise<void>(resolve => { acknowledge = resolve })
    })
    expect(reopened.getSnapshot()[0].state).toBe('queued')
    acknowledge()
    await sending
    expect(new TransmissionQueue(disk, 'owner-a', () => start).getSnapshot()[0].state).toBe('sent')
  })

  it('backs off after network failure and retries the original payload without duplication', async () => {
    let now = start
    const queue = new TransmissionQueue(storage(), 'a', () => now)
    queue.enqueue(draft())
    const ids: string[] = []
    await queue.flush(async item => { ids.push(item.id); throw new TypeError('Network unavailable') })
    expect(queue.getSnapshot()[0]).toMatchObject({ state: 'queued', attempts: 1 })
    await queue.flush(async () => { throw Error('Must not retry before the backoff') })
    expect(queue.getSnapshot()[0].attempts).toBe(1)
    now += 60_000
    await queue.flush(async item => { ids.push(item.id) })
    expect(ids).toEqual(['report-1', 'report-1'])
    expect(queue.getSnapshot()).toHaveLength(1)
    expect(queue.getSnapshot()[0].state).toBe('sent')
  })

  it('sends an SOS before ordinary traffic, and never sends an expired alert', async () => {
    const queue = new TransmissionQueue(storage(), 'a', () => start)
    queue.enqueue(draft('ordinary'))
    queue.enqueue({ ...draft('old', 'critical'), expiresAt: '2026-12-12T09:59:00.000Z' })
    queue.enqueue(draft('sos', 'critical'))
    const sent: string[] = []
    await queue.flush(async item => { sent.push(item.id) })
    expect(sent).toEqual(['sos', 'ordinary'])
    expect(queue.getSnapshot().find(item => item.id === 'old')?.state).toBe('expired')
  })

  it('keeps a forbidden report visibly refused and permits retry after staff access is fixed', async () => {
    const queue = new TransmissionQueue(storage(), 'a', () => start)
    queue.enqueue(draft())
    await queue.flush(async () => { throw Object.assign(new Error('Account is not on the staff list'), { status: 403 }) })
    expect(queue.getSnapshot()[0]).toMatchObject({ state: 'failed', error: 'Account is not on the staff list' })
    queue.retry('report-1')
    await queue.flush(async () => {})
    expect(queue.getSnapshot()[0].state).toBe('sent')
  })

  it('keeps each account separate and does not silently discard unsent traffic', () => {
    const disk = storage()
    const alice = new TransmissionQueue(disk, 'alice', () => start)
    alice.enqueue(draft())
    expect(new TransmissionQueue(disk, 'bob', () => start).getSnapshot()).toEqual([])
    for (let i = 1; i < 200; i++) alice.enqueue(draft(`report-${i + 1}`))
    expect(() => alice.enqueue(draft('overflow'))).toThrow(/full/i)
    expect(new TransmissionQueue(disk, 'alice', () => start).getSnapshot().filter(item => item.state === 'queued')).toHaveLength(200)
  })

  it('never sends when the write to phone storage failed', async () => {
    const queue = new TransmissionQueue({ getItem: () => null, setItem: () => { throw Error('Storage full') } }, 'a', () => start)
    expect(() => queue.enqueue(draft())).toThrow('Storage full')
    const sent: string[] = []
    await queue.flush(async item => { sent.push(item.id) })
    expect(sent).toEqual([])
  })

  it('serializes overlapping flushes and does not replay a successful transmission', async () => {
    const queue = new TransmissionQueue(storage(), 'a', () => start)
    queue.enqueue(draft())
    let release!: () => void
    let requests = 0
    const pending = queue.flush(async () => { requests++; await new Promise<void>(r => { release = r }) })
    await queue.flush(async () => { requests++ })
    release()
    await pending
    queue.enqueue(draft())
    await queue.flush(async () => { requests++ })
    expect(requests).toBe(1)
  })
  it('expires traffic while the phone has no verified path, without attempting a send', () => {
    let now = start
    const queue = new TransmissionQueue(storage(), 'a', () => now)
    queue.enqueue(draft('offline'))
    now += 3 * 3600_000
    expect(typeof queue.expire).toBe('function')
    queue.expire()
    expect(queue.getSnapshot()[0]).toMatchObject({ state: 'expired', attempts: 0 })
  })

})
