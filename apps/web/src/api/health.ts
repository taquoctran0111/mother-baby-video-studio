import type { HealthResponse } from '@mother-baby/shared-types'
import { apiClient } from './client'

export async function getHealth(): Promise<HealthResponse> {
  const response = await apiClient.get<HealthResponse>('/health/live')
  return response.data
}
