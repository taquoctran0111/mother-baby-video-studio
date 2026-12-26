<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import type { Channel } from '@mother-baby/shared-types'
import { deleteChannel, getChannel, listResources } from '../api/channels'
import { errorMessage } from '../api/errors'
import { useChannelStore } from '../stores/channelStore'

const route = useRoute()
const router = useRouter()
const store = useChannelStore()
const id = String(route.params.channelId)
const channel = ref<Channel | null>(null)
const loading = ref(true)
const error = ref('')
const counts = ref({ categories: 0, voices: 0, accounts: 0, templates: 0 })

onMounted(async () => {
  try {
    const [details, categories, voices, accounts, templates] = await Promise.all([
      getChannel(id), listResources(id, 'categories'), listResources(id, 'voice-profiles'),
      listResources(id, 'social-accounts'), listResources(id, 'templates'),
    ])
    channel.value = details
    counts.value = { categories: categories.length, voices: voices.length, accounts: accounts.length, templates: templates.length }
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    loading.value = false
  }
})

async function remove(): Promise<void> {
  if (!window.confirm('Xóa kênh và toàn bộ cấu hình của kênh này? Không thể hoàn tác.')) return
  error.value = ''
  try {
    await deleteChannel(id)
    await store.load()
    await router.push('/channels')
  } catch (reason) {
    error.value = errorMessage(reason)
  }
}
</script>

<template>
  <section class="page">
    <p v-if="loading">
      Đang tải kênh…
    </p>
    <p
      v-else-if="error && !channel"
      role="alert"
      class="error"
    >
      {{ error }}
    </p>
    <template v-else-if="channel">
      <div class="page-heading">
        <div>
          <p class="eyebrow">
            Tổng quan kênh
          </p>
          <h1>{{ channel.name }}</h1>
          <p>{{ channel.description || 'Chưa có mô tả' }}</p>
        </div>
        <RouterLink
          class="button secondary"
          :to="`/c/${id}/edit`"
        >Chỉnh sửa</RouterLink>
      </div>
      <p
        v-if="error"
        role="alert"
        class="error"
      >
        {{ error }}
      </p>
      <div class="grid stats">
        <RouterLink
          class="card"
          :to="`/c/${id}/content`"
        ><strong>{{ counts.categories }}</strong><span>Danh mục</span></RouterLink>
        <RouterLink
          class="card"
          :to="`/c/${id}/voice`"
        ><strong>{{ counts.voices }}</strong><span>Giọng đọc</span></RouterLink>
        <RouterLink
          class="card"
          :to="`/c/${id}/platforms`"
        ><strong>{{ counts.accounts }}</strong><span>Tài khoản</span></RouterLink>
        <RouterLink
          class="card"
          :to="`/c/${id}/templates`"
        ><strong>{{ counts.templates }}</strong><span>Mẫu video</span></RouterLink>
      </div>
      <div class="card details">
        <h2>Thông tin kênh</h2>
        <p>Ngôn ngữ: {{ channel.language }} · Múi giờ: {{ channel.timezone }} · Tiền tệ: {{ channel.defaultCurrency }}</p>
        <p>Vai trò: {{ channel.role }} · Trạng thái: {{ channel.status }}</p>
        <button
          v-if="channel.role === 'owner'"
          class="danger"
          @click="remove"
        >
          Xóa kênh
        </button>
      </div>
    </template>
  </section>
</template>
