import { beforeEach, describe, expect, it, vi } from 'vitest'
import { authenticatedFetch } from './client'
import { watchRenderJob } from './video'

vi.mock('./client', () => ({ apiClient: {}, authenticatedFetch: vi.fn() }))

function eventStream(chunks: string[]): Response {
  const encoder = new TextEncoder()
  return new Response(new ReadableStream({
    start(controller) {
      chunks.forEach((chunk) => controller.enqueue(encoder.encode(chunk)))
      controller.close()
    },
  }))
}

describe('render progress stream', () => {
  beforeEach(() => vi.resetAllMocks())

  it('handles split SSE events and heartbeats', async () => {
    vi.mocked(authenticatedFetch).mockResolvedValue(eventStream([
      ': heartbeat\r\n\r\nevent: job.up',
      'dated\r\ndata: {"id":"job-1","progressPct":',
      '42}\r\n\r\n',
    ]))
    const updates = vi.fn()
    await watchRenderJob('channel', 'project', 'job-1', new AbortController().signal, updates)
    expect(updates).toHaveBeenCalledOnce()
    expect(updates).toHaveBeenCalledWith({ id: 'job-1', progressPct: 42 })
  })

  it('surfaces revoked access', async () => {
    vi.mocked(authenticatedFetch).mockResolvedValue(eventStream([
      'event: error\ndata: {"message":"Access revoked"}\n\n',
    ]))
    await expect(watchRenderJob('channel', 'project', 'job-1', new AbortController().signal, vi.fn()))
      .rejects.toThrow('thu hồi')
  })
})
