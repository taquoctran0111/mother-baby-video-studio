import type { VideoSpec } from '@mother-baby/video-contracts'
import { apiClient, authenticatedFetch } from './client'

export interface RenderJob {
  id: string
  status: 'queued' | 'running' | 'cancelling' | 'cancelled' | 'succeeded' | 'failed'
  progressPct: number
  attempt: number
  maxAttempts: number
  engineVersion: string
  engineDigest: string
  errorCode: number | null
  errorMessage: string | null
  output: { durationMs: number; sizeBytes: number; checksumSha256: string } | null
  renderSeconds: string | null
  costAmount: string | null
  costRatePerMinute: string | null
  currency: string
  reviewedBy: string | null
  reviewedAt: string | null
  createdAt: string
}

export interface VideoStatus {
  state: 'not_rendered' | 'queued' | 'running' | 'cancelling' | 'cancelled' | 'failed' | 'in_review' | 'approved' | 'stale'
  jobId: string | null
  publishable: boolean
}

const base = (channel: string, project: string) => `/api/v1/channels/${channel}/projects/${project}`

export async function videoSpec(channel: string, project: string): Promise<VideoSpec> {
  return (await apiClient.get<VideoSpec>(`${base(channel, project)}/video-spec`)).data
}

export async function renderJobs(channel: string, project: string): Promise<RenderJob[]> {
  return (await apiClient.get<RenderJob[]>(`${base(channel, project)}/render-jobs`)).data
}

export async function videoStatus(channel: string, project: string): Promise<VideoStatus> {
  return (await apiClient.get<VideoStatus>(`${base(channel, project)}/video-status`)).data
}

export async function startRender(channel: string, project: string): Promise<void> {
  await apiClient.post(`${base(channel, project)}/render-jobs`, null, {
    headers: { 'Idempotency-Key': crypto.randomUUID() },
  })
}

export async function renderAction(
  channel: string, project: string, jobId: string, action: 'retry' | 'rerender' | 'approve' | 'cancel',
): Promise<void> {
  await apiClient.post(`${base(channel, project)}/render-jobs/${jobId}/${action}`, null, {
    headers: { 'Idempotency-Key': crypto.randomUUID() },
  })
}

export async function watchRenderJob(
  channel: string, project: string, jobId: string, signal: AbortSignal,
  onUpdate: (job: RenderJob) => void,
): Promise<void> {
  const response = await authenticatedFetch(
    `${base(channel, project)}/render-jobs/${jobId}/events`, signal,
  )
  if (!response.ok || !response.body) {
    throw new Error(`Không thể theo dõi render (HTTP ${response.status}).`)
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += value
      if (buffer.length > 65536) throw new Error('Dữ liệu theo dõi render quá lớn.')
      const events = buffer.split(/\r?\n\r?\n/)
      buffer = events.pop() ?? ''
      for (const event of events) {
        const lines = event.split(/\r?\n/)
        const name = lines.find((line) => line.startsWith('event:'))?.slice(6).trim()
        const data = lines.filter((line) => line.startsWith('data:')).map((line) => line.slice(5).trimStart()).join('\n')
        if (name === 'error') throw new Error('Quyền theo dõi render đã bị thu hồi.')
        if (name === 'job.updated') onUpdate(JSON.parse(data) as RenderJob)
      }
    }
  } finally {
    try {
      await reader.cancel()
    } finally {
      reader.releaseLock()
    }
  }
}

export async function renderedVideo(channel: string, project: string, jobId: string): Promise<string> {
  const { data } = await apiClient.get<Blob>(
    `${base(channel, project)}/render-jobs/${jobId}/file`, { responseType: 'blob' },
  )
  return URL.createObjectURL(data)
}
