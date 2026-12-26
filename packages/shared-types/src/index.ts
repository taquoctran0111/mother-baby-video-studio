export interface HealthResponse {
  status: 'ok'
  database: 'ok' | 'unavailable'
  redis: 'ok' | 'unavailable'
}

export type JsonValue = null | boolean | number | string | JsonValue[] | { [key: string]: JsonValue }
export type ChannelRole = 'owner' | 'editor' | 'reviewer' | 'viewer'

export interface Channel {
  id: string
  name: string
  slug: string
  description: string
  language: string
  timezone: string
  defaultCurrency: string
  status: 'active' | 'archived'
  role: ChannelRole
}

export type ChannelInput = Omit<Channel, 'id' | 'role'> & { sourceChannelId?: string }

export interface BrandProfile {
  colors: Record<string, string>
  fonts: Record<string, string>
  tone: string
  audience: string
  disclaimerText: string
}

export interface ChannelSettings {
  content: Record<string, JsonValue>
  video: Record<string, JsonValue>
  publishing: Record<string, JsonValue>
  ai: Record<string, JsonValue>
}

export interface ResourceBase {
  id: string
  channelId: string
  createdAt: string
  updatedAt: string
}

export interface Category extends ResourceBase {
  name: string
  slug: string
  description: string
  parentId: string | null
  isActive: boolean
}

export interface VoiceProfile extends ResourceBase {
  name: string
  provider: string
  providerVoiceId: string
  language: string
  gender: 'female' | 'male' | 'unspecified'
  accent: 'northern' | 'central' | 'southern' | 'unspecified'
  settings: Record<string, JsonValue>
  isDefault: boolean
}

export interface SocialAccount extends ResourceBase {
  platform: 'tiktok' | 'facebook' | 'youtube'
  handle: string
  externalId: string | null
  status: 'manual'
}

export interface VideoTemplate extends ResourceBase {
  name: string
  engineTemplateKey: string
  version: string
  defaultSpec: Record<string, JsonValue>
  isActive: boolean
}

export interface Member {
  userId: string
  displayName: string
  email: string
  role: ChannelRole
}

export interface User {
  id: string
  email: string
  displayName: string
}
