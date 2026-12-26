import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import type { Channel } from '@mother-baby/shared-types'
import { useChannelStore } from './channelStore'

const api = vi.hoisted(() => ({ listChannels: vi.fn() }))
vi.mock('../api/channels', () => api)

function channel(id: string): Channel {
  return {
    id, name: id, slug: id, description: '', language: 'vi', timezone: 'Asia/Ho_Chi_Minh',
    defaultCurrency: 'VND', status: 'active', role: 'owner',
  }
}

describe('channel store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    api.listChannels.mockReset()
  })

  it('does not restore old user data after reset', async () => {
    let resolve!: (value: Channel[]) => void
    api.listChannels.mockReturnValue(new Promise<Channel[]>((done) => { resolve = done }))
    const store = useChannelStore()
    const request = store.load()
    store.reset()
    resolve([channel('old')])
    await request
    expect(store.channels).toEqual([])
    expect(store.loading).toBe(false)
  })

  it('keeps the newest response when loads complete out of order', async () => {
    let resolveFirst!: (value: Channel[]) => void
    api.listChannels
      .mockReturnValueOnce(new Promise<Channel[]>((done) => { resolveFirst = done }))
      .mockResolvedValueOnce([channel('new')])
    const store = useChannelStore()
    const first = store.load()
    await store.load()
    resolveFirst([channel('old')])
    await first
    expect(store.channels.map((item) => item.id)).toEqual(['new'])
  })
})
