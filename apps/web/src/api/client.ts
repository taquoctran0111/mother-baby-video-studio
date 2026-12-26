import axios, { AxiosError, type InternalAxiosRequestConfig } from 'axios'

export const apiClient = axios.create({
  baseURL: import.meta.env.VITE_API_URL ?? 'http://localhost:8000',
  timeout: 10_000,
  withCredentials: true,
})

interface RetryConfig extends InternalAxiosRequestConfig {
  retried?: boolean
}

let accessToken: string | null = null
let refreshPromise: Promise<string> | null = null

export function setAccessToken(token: string | null): void {
  accessToken = token
}

function csrfToken(): string | undefined {
  return document.cookie.split('; ').find((value) => value.startsWith('csrf_token='))?.split('=')[1]
}

export async function refreshAccess(): Promise<string> {
  const csrf = csrfToken()
  if (!csrf) throw new Error('Không có phiên đăng nhập')
  const { data } = await apiClient.post<{ accessToken: string }>('/api/v1/auth/refresh', null, {
    headers: { 'X-CSRF-Token': csrf },
  })
  setAccessToken(data.accessToken)
  return data.accessToken
}

export async function authenticatedFetch(path: string, signal: AbortSignal): Promise<Response> {
  const base = new URL(apiClient.defaults.baseURL ?? '/', window.location.origin)
  const url = new URL(path, base)
  const request = () => fetch(url, {
    credentials: 'include',
    headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
    signal,
  })
  let response = await request()
  if (response.status === 401) {
    refreshPromise ??= refreshAccess().finally(() => { refreshPromise = null })
    try {
      await refreshPromise
    } catch (reason) {
      setAccessToken(null)
      window.dispatchEvent(new Event('session-expired'))
      throw reason
    }
    response = await request()
  }
  return response
}

export async function logout(): Promise<void> {
  const csrf = csrfToken()
  try {
    if (csrf) {
      await apiClient.post('/api/v1/auth/logout', null, { headers: { 'X-CSRF-Token': csrf } })
    }
  } finally {
    setAccessToken(null)
  }
}

apiClient.interceptors.request.use((config) => {
  if (accessToken) config.headers.Authorization = `Bearer ${accessToken}`
  return config
})

apiClient.interceptors.response.use(undefined, async (error: AxiosError) => {
  const config: RetryConfig | undefined = error.config
  if (error.response?.status !== 401 || !config || config.retried || config.url?.includes('/auth/')) {
    throw error
  }
  config.retried = true
  refreshPromise ??= refreshAccess().finally(() => { refreshPromise = null })
  try {
    const token = await refreshPromise
    config.headers.Authorization = `Bearer ${token}`
    return apiClient(config)
  } catch (reason) {
    setAccessToken(null)
    window.dispatchEvent(new Event('session-expired'))
    throw reason
  }
})
