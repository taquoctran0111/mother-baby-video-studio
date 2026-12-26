import type {
  BrandProfile, Category, Channel, ChannelInput, ChannelSettings, Member, SocialAccount,
  User, VideoTemplate, VoiceProfile,
} from '@mother-baby/shared-types'
import { apiClient, setAccessToken } from './client'

export async function login(email: string, password: string): Promise<void> {
  const { data } = await apiClient.post<{ accessToken: string }>('/api/v1/auth/login', { email, password })
  setAccessToken(data.accessToken)
}

export async function getMe(): Promise<User> {
  return (await apiClient.get<User>('/api/v1/me')).data
}

export async function listChannels(): Promise<Channel[]> {
  return (await apiClient.get<Channel[]>('/api/v1/channels')).data
}

export async function getChannel(id: string): Promise<Channel> {
  return (await apiClient.get<Channel>(`/api/v1/channels/${id}`)).data
}

export async function createChannel(input: ChannelInput): Promise<Channel> {
  return (await apiClient.post<Channel>('/api/v1/channels', input)).data
}

export async function updateChannel(id: string, input: Partial<ChannelInput>): Promise<Channel> {
  return (await apiClient.patch<Channel>(`/api/v1/channels/${id}`, input)).data
}

export async function deleteChannel(id: string): Promise<void> {
  await apiClient.delete(`/api/v1/channels/${id}`)
}

export async function getBrand(id: string): Promise<BrandProfile> {
  return (await apiClient.get<BrandProfile>(`/api/v1/channels/${id}/brand`)).data
}

export async function putBrand(id: string, value: BrandProfile): Promise<void> {
  await apiClient.put(`/api/v1/channels/${id}/brand`, value)
}

export async function getSettings(id: string): Promise<ChannelSettings> {
  return (await apiClient.get<ChannelSettings>(`/api/v1/channels/${id}/settings`)).data
}

export async function putSettings(id: string, value: ChannelSettings): Promise<void> {
  await apiClient.put(`/api/v1/channels/${id}/settings`, value)
}

export type ResourceMap = {
  categories: Category
  'voice-profiles': VoiceProfile
  templates: VideoTemplate
  'social-accounts': SocialAccount
}
export type ResourceKind = keyof ResourceMap
export type ResourceInput<T extends ResourceKind> = Omit<ResourceMap[T], 'id' | 'channelId' | 'createdAt' | 'updatedAt'>

export async function listResources<T extends ResourceKind>(id: string, kind: T): Promise<ResourceMap[T][]> {
  return (await apiClient.get<ResourceMap[T][]>(`/api/v1/channels/${id}/${kind}`)).data
}

export async function saveResource<T extends ResourceKind>(
  id: string, kind: T, value: ResourceInput<T>, itemId?: string,
): Promise<void> {
  if (itemId) {
    await apiClient.patch(`/api/v1/channels/${id}/${kind}/${itemId}`, value)
  } else {
    await apiClient.post(`/api/v1/channels/${id}/${kind}`, value)
  }
}

export async function deleteResource(id: string, kind: ResourceKind, itemId: string): Promise<void> {
  await apiClient.delete(`/api/v1/channels/${id}/${kind}/${itemId}`)
}

export async function listMembers(id: string): Promise<Member[]> {
  return (await apiClient.get<Member[]>(`/api/v1/channels/${id}/members`)).data
}
