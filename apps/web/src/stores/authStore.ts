import { defineStore } from 'pinia'
import { ref } from 'vue'
import type { User } from '@mother-baby/shared-types'
import { getMe, login } from '../api/channels'
import { logout, refreshAccess, setAccessToken } from '../api/client'
import { errorMessage } from '../api/errors'
import axios from 'axios'

export const useAuthStore = defineStore('auth', () => {
  const user = ref<User | null>(null)
  const initializing = ref(true)
  const initializationError = ref('')

  async function initialize(): Promise<void> {
    try {
      await refreshAccess()
      user.value = await getMe()
    } catch (reason) {
      setAccessToken(null)
      user.value = null
      if (!(reason instanceof Error && reason.message === 'Không có phiên đăng nhập')
        && !(axios.isAxiosError(reason) && [401, 403].includes(reason.response?.status ?? 0))) {
        initializationError.value = errorMessage(reason)
      }
    } finally {
      initializing.value = false
    }
  }

  async function signIn(email: string, password: string): Promise<void> {
    await login(email, password)
    user.value = await getMe()
    initializationError.value = ''
  }

  async function signOut(): Promise<void> {
    try {
      await logout()
    } finally {
      user.value = null
    }
  }

  function clear(): void {
    setAccessToken(null)
    user.value = null
  }

  return { user, initializing, initializationError, initialize, signIn, signOut, clear }
})
