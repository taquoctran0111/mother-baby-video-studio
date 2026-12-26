import type { VoiceProfile } from '@mother-baby/shared-types'
import { apiClient } from './client'

export interface Asset {
  id: string
  channelId: string
  projectId: string
  sceneId: string | null
  type: 'image' | 'audio'
  mime: string
  sizeBytes: number
  width: number | null
  height: number | null
  checksumSha256: string
  durationMs: number | null
  provider: string
  prompt: string
  status: 'generated' | 'approved' | 'rejected'
  reusable: boolean
  licenseNote: string
  createdAt: string
}

export interface AssetJob {
  id: string
  type: 'image' | 'tts'
  status: 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled'
  attempt: number
  maxAttempts: number
  input: Record<string, unknown>
  output: Record<string, unknown> | null
  errorMessage: string | null
  createdAt: string
}

export interface QueuedAssetJob {
  jobId: string
  status: string
}

export interface SubtitleCue {
  startMs: number
  endMs: number
  text: string
}

export interface SubtitleTrack {
  id: string
  audioAssetId: string
  language: string
  cues: SubtitleCue[]
  source: 'tts_alignment' | 'manual'
  updatedAt: string
}

export interface ProviderUsage {
  id: string
  provider: string
  model: string
  kind: 'image' | 'tts'
  status: 'started' | 'completed' | 'failed' | 'unknown'
  units: Record<string, unknown>
  costAmount: string | null
  currency: string
  pricingSnapshot: Record<string, unknown>
  requestId: string | null
  errorMessage: string | null
  createdAt: string
  finishedAt: string | null
}

const assetBase = (channelId: string, projectId: string): string =>
  `/api/v1/channels/${channelId}/projects/${projectId}/assets`

export async function listAssets(channelId: string, projectId: string): Promise<Asset[]> {
  return (await apiClient.get<Asset[]>(assetBase(channelId, projectId))).data
}

export async function listAssetJobs(channelId: string, projectId: string): Promise<AssetJob[]> {
  return (await apiClient.get<AssetJob[]>(`${assetBase(channelId, projectId)}/jobs`)).data
}

export async function listProviderUsage(
  channelId: string, projectId: string,
): Promise<ProviderUsage[]> {
  return (await apiClient.get<ProviderUsage[]>(`${assetBase(channelId, projectId)}/usage`)).data
}

export async function listSubtitleTracks(
  channelId: string, projectId: string,
): Promise<SubtitleTrack[]> {
  return (await apiClient.get<SubtitleTrack[]>(`${assetBase(channelId, projectId)}/subtitles`)).data
}

export async function generateSceneImage(
  channelId: string, projectId: string, sceneId: string, visualBrief: string,
): Promise<QueuedAssetJob> {
  return (await apiClient.post<QueuedAssetJob>(
    `${assetBase(channelId, projectId)}/jobs/image`,
    { sceneId, visualBrief },
    { headers: { 'Idempotency-Key': crypto.randomUUID() } },
  )).data
}

export async function generateSceneVoice(
  channelId: string, projectId: string, sceneId: string, voiceProfileId: string,
): Promise<QueuedAssetJob> {
  return (await apiClient.post<QueuedAssetJob>(
    `${assetBase(channelId, projectId)}/jobs/voice`,
    { sceneId, voiceProfileId },
    { headers: { 'Idempotency-Key': crypto.randomUUID() } },
  )).data
}

export async function retryAssetJob(
  channelId: string, projectId: string, jobId: string,
): Promise<void> {
  await apiClient.post(`${assetBase(channelId, projectId)}/jobs/${jobId}/retry`)
}

export async function reviewAsset(
  channelId: string, projectId: string, assetId: string, status: 'approved' | 'rejected',
): Promise<void> {
  await apiClient.patch(`${assetBase(channelId, projectId)}/${assetId}/review`, { status })
}

export async function saveSubtitleTrack(
  channelId: string, projectId: string, audioAssetId: string, cues: SubtitleCue[],
): Promise<SubtitleTrack> {
  return (await apiClient.put<SubtitleTrack>(
    `${assetBase(channelId, projectId)}/audio/${audioAssetId}/subtitles`,
    { cues },
  )).data
}

export async function getAssetPreview(
  channelId: string, projectId: string, assetId: string,
): Promise<string> {
  const { data } = await apiClient.get<Blob>(
    `${assetBase(channelId, projectId)}/${assetId}/file`,
    { responseType: 'blob' },
  )
  return URL.createObjectURL(data)
}

export async function uploadAsset(
  channelId: string,
  projectId: string,
  file: File,
  licenseNote: string,
  sceneId?: string,
): Promise<Asset> {
  const params = new URLSearchParams()
  if (sceneId) params.set('scene_id', sceneId)
  return (await apiClient.post<Asset>(
    `${assetBase(channelId, projectId)}/upload?${params.toString()}`,
    file,
    { headers: { 'Content-Type': file.type, 'X-Asset-License': licenseNote } },
  )).data
}

export type { VoiceProfile }
