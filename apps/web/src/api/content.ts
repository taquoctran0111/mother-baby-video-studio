import { apiClient } from './client'

export type ProjectStatus = 'idea' | 'research' | 'script_draft' | 'in_review' | 'approved' | 'assets' | 'archived'
export interface Project {
  id: string
  channelId: string
  title: string
  topic: string
  idea: string
  creationMode: 'manual' | 'auto'
  status: ProjectStatus
  targetDurationSec: number
  currentScriptVersionId: string | null
  approvedBy: string | null
  approvedAt: string | null
  createdAt: string
  updatedAt: string
  deletedAt: string | null
}
export interface Source {
  id: string
  projectId: string
  url: string
  title: string
  publisher: string
  sourceType: string
  accessedAt: string
  excerpt: string
  credibility: string
  metadata: Record<string, unknown>
}
export interface ClaimSource {
  id: string
  title: string
  url: string
  quote: string
}
export interface Claim {
  id: string
  projectId: string
  text: string
  riskLevel: string
  status: 'supported' | 'unsupported' | 'needs_review'
  sources: ClaimSource[]
}
export interface Scene {
  id: string
  orderNo: number
  narrationText: string
  onScreenText: string
  visualBrief: string
  estDurationMs: number
  claimIds: string[]
}
export interface ScriptVersion {
  id: string
  projectId: string
  versionNo: number
  title: string
  narration: string
  status: 'draft' | 'in_review' | 'approved' | 'rejected'
  origin: 'ai' | 'human'
  notes: string
  createdAt: string
  scenes: Scene[]
}
export interface AiJob {
  id: string
  projectId: string
  type: 'research' | 'script' | 'pipeline'
  status: 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled'
  input: Record<string, unknown>
  output: Record<string, unknown> | null
  errorMessage: string | null
  createdAt: string
}
const base = (channelId: string, projectId?: string): string =>
  `/api/v1/channels/${channelId}/projects${projectId ? `/${projectId}` : ''}`

export async function listProjects(channelId: string): Promise<Project[]> {
  return (await apiClient.get<Project[]>(base(channelId))).data
}
export async function createProject(
  channelId: string,
  input: Pick<Project, 'title' | 'topic' | 'idea' | 'targetDurationSec'>,
): Promise<Project> {
  return (await apiClient.post<Project>(base(channelId), input)).data
}
export async function updateProject(
  channelId: string, projectId: string, input: Partial<Pick<Project, 'title' | 'topic' | 'idea' | 'targetDurationSec'>>,
): Promise<Project> {
  return (await apiClient.patch<Project>(base(channelId, projectId), input)).data
}
export async function researchProject(channelId: string, projectId: string, urls: string[]): Promise<{ jobId: string }> {
  return (await apiClient.post<{ jobId: string }>(`${base(channelId, projectId)}/research`, { urls })).data
}
export async function startAutoPipeline(
  channelId: string,
  input: { topic?: string; targetDurationSec: number },
): Promise<{ jobId: string; status: string; project: Project }> {
  return (await apiClient.post<{ jobId: string; status: string; project: Project }>(
    `${base(channelId)}/auto-pipeline`,
    input,
  )).data
}
export async function deleteProject(channelId: string, projectId: string): Promise<void> {
  await apiClient.delete(base(channelId, projectId))
}
export async function generateScript(channelId: string, projectId: string): Promise<{ jobId: string }> {
  return (await apiClient.post<{ jobId: string }>(`${base(channelId, projectId)}/script:generate`)).data
}
export async function getJob(channelId: string, projectId: string, jobId: string): Promise<AiJob> {
  return (await apiClient.get<AiJob>(`${base(channelId, projectId)}/jobs/${jobId}`)).data
}
export async function listJobs(channelId: string, projectId: string): Promise<AiJob[]> {
  return (await apiClient.get<AiJob[]>(`${base(channelId, projectId)}/jobs`)).data
}
export async function listSources(channelId: string, projectId: string): Promise<Source[]> {
  return (await apiClient.get<Source[]>(`${base(channelId, projectId)}/sources`)).data
}
export async function listClaims(channelId: string, projectId: string): Promise<Claim[]> {
  return (await apiClient.get<Claim[]>(`${base(channelId, projectId)}/claims`)).data
}
export async function createClaim(
  channelId: string, projectId: string, input: { text: string; sourceId: string; quote: string; riskLevel: string },
): Promise<Claim> {
  return (await apiClient.post<Claim>(`${base(channelId, projectId)}/claims`, input)).data
}
export async function reviewClaim(
  channelId: string, projectId: string, claimId: string, status: 'supported' | 'unsupported' | 'needs_review',
): Promise<Claim> {
  return (await apiClient.patch<Claim>(`${base(channelId, projectId)}/claims/${claimId}`, { status })).data
}
export async function listVersions(channelId: string, projectId: string): Promise<ScriptVersion[]> {
  return (await apiClient.get<ScriptVersion[]>(`${base(channelId, projectId)}/script-versions`)).data
}
export async function saveVersion(
  channelId: string, projectId: string, input: Pick<ScriptVersion, 'title' | 'scenes'>,
): Promise<ScriptVersion> {
  const scenes = input.scenes.map(({ narrationText, onScreenText, visualBrief, estDurationMs, claimIds }) => ({
    narrationText, onScreenText, visualBrief, estDurationMs, claimIds,
  }))
  return (await apiClient.post<ScriptVersion>(
    `${base(channelId, projectId)}/script-versions`, { title: input.title, scenes },
  )).data
}
export async function decideVersion(
  channelId: string, projectId: string, versionId: string, action: 'submit' | 'approve' | 'reject',
  comment = '',
): Promise<ScriptVersion> {
  const body = action === 'submit' ? undefined : { comment }
  return (await apiClient.post<ScriptVersion>(
    `${base(channelId, projectId)}/script-versions/${versionId}/${action}`, body,
  )).data
}
export async function moveToAssets(channelId: string, projectId: string): Promise<void> {
  await apiClient.post(`${base(channelId, projectId)}/assets:generate`)
}
