import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import type { Channel } from '@mother-baby/shared-types'
import { listChannels } from '../api/channels'
import { errorMessage } from '../api/errors'

export const useChannelStore = defineStore('channels', () => {
  const channels = ref<Channel[]>([])
  const loading = ref(false)
  const error = ref('')
  let generation = 0

  const hasChannels = computed(() => channels.value.length > 0)

  async function load(): Promise<void> {
    const request = ++generation
    loading.value = true
    error.value = ''
    try {
      const result = await listChannels()
      if (request === generation) channels.value = result
    } catch (reason) {
      if (request === generation) {
        channels.value = []
        error.value = errorMessage(reason)
      }
    } finally {
      if (request === generation) loading.value = false
    }
  }

  function reset(): void {
    generation++
    channels.value = []
    loading.value = false
    error.value = ''
  }

  return { channels, hasChannels, loading, error, load, reset }
})
