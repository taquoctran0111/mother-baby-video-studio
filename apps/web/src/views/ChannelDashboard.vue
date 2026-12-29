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
          <div class="heading-with-status">
            <h1>{{ channel.name }}</h1>
            <span class="badge badge-success">Active</span>
            <span class="badge badge-role">{{ channel.role }}</span>
          </div>
          <p>{{ channel.description || 'Chưa có mô tả' }}</p>
        </div>
        <div class="actions">
          <RouterLink
            class="button secondary"
            :to="`/c/${id}/edit`"
          >Chỉnh sửa kênh</RouterLink>
          <button
            v-if="channel.role === 'owner'"
            class="danger-outline"
            @click="remove"
          >
            Xóa kênh
          </button>
        </div>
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
          class="card dashboard-stat"
          :to="`/c/${id}/content`"
        ><span class="dashboard-stat-title">Content Categories</span><strong>{{ counts.categories }}</strong><span>Quản lý danh mục →</span></RouterLink>
        <RouterLink
          class="card dashboard-stat"
          :to="`/c/${id}/voice`"
        ><span class="dashboard-stat-title">Voice Profiles</span><strong>{{ counts.voices }}</strong><span>Cấu hình giọng đọc →</span></RouterLink>
        <RouterLink
          class="card dashboard-stat"
          :to="`/c/${id}/platforms`"
        ><span class="dashboard-stat-title">Platform Accounts</span><strong>{{ counts.accounts }}</strong><span>Quản lý nền tảng →</span></RouterLink>
        <RouterLink
          class="card dashboard-stat"
          :to="`/c/${id}/templates`"
        ><span class="dashboard-stat-title">Video Templates</span><strong>{{ counts.templates }}</strong><span>Xem mẫu video →</span></RouterLink>
      </div>
      <div class="dashboard-columns">
        <section class="card details">
          <div class="section-heading">
            <h2>Thông tin kênh</h2>
            <code>ID: {{ channel.id.slice(0, 12) }}</code>
          </div>
          <dl class="channel-details">
            <div><dt>Slug</dt><dd>{{ channel.slug }}</dd></div>
            <div><dt>Ngôn ngữ &amp; khu vực</dt><dd>{{ channel.language }} · {{ channel.timezone }} · {{ channel.defaultCurrency }}</dd></div>
            <div><dt>Mô tả</dt><dd>{{ channel.description || 'Chưa có mô tả' }}</dd></div>
          </dl>
        </section>
        <section class="card">
          <div class="section-heading">
            <div>
              <h2>Không gian sản xuất</h2>
              <p class="muted">
                Truy cập nhanh các khu vực vận hành quy trình của kênh.
              </p>
            </div>
          </div>
          <div class="workspace-shortcuts">
            <RouterLink :to="`/c/${id}/content-studio`"><span class="shortcut-icon">⌘</span><span><strong>Content Workflow</strong><small>Nghiên cứu nguồn, kiểm chứng claim và duyệt kịch bản</small></span><span>›</span></RouterLink>
            <RouterLink :to="`/c/${id}/assets`"><span class="shortcut-icon shortcut-blue">▧</span><span><strong>Asset &amp; Voice Studio</strong><small>Tạo hình ảnh, giọng đọc AI và phụ đề theo scene</small></span><span>›</span></RouterLink>
            <RouterLink :to="`/c/${id}/video`"><span class="shortcut-icon shortcut-green">▣</span><span><strong>Video Studio</strong><small>Xem trước, render MP4 và duyệt thành phẩm</small></span><span>›</span></RouterLink>
          </div>
        </section>
      </div>
    </template>
  </section>
</template>
