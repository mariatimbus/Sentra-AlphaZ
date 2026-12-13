import { beforeEach, expect, it, vi } from 'vitest'

beforeEach(() => vi.resetModules())

it('rebuilds General and department channels after a cold-start cache miss', async () => {
  const chat = await import('./chat')
  chat.setChat('', [])
  chat.setChat('medic', [
    { id: 'general-id', name: 'general', department: null, admin_only: false },
    { id: 'medical-id', name: 'medical', department: 'medical', admin_only: false },
  ])
  expect(chat.SERVERS.map(s => s.id)).toEqual(['hq', 'medical'])
  expect(chat.channelById('general-id')?.name).toBe('general')
  expect(chat.channelById('medical-id')?.name).toBe('medical')
})

it('restores a different department after reconnecting with another account', async () => {
  const chat = await import('./chat')
  chat.setChat('medic', [{ id: 'medical-id', name: 'medical', department: 'medical', admin_only: false }])
  chat.setChat('security', [
    { id: 'general-id', name: 'general', department: null, admin_only: false },
    { id: 'security-id', name: 'security', department: 'security', admin_only: false },
  ])
  expect(chat.ME).toBe('security')
  expect(chat.SERVERS.map(s => s.id)).toEqual(['hq', 'security'])
  expect(chat.channelById('medical-id')).toBeUndefined()
})
