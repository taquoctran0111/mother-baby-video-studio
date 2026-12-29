<script setup lang="ts">
import { useChannelStore } from '../stores/channelStore'

const store = useChannelStore()
</script>

<template>
  <section class="page">
    <div class="page-heading channel-list-heading">
      <div>
        <h1>Channels</h1>
        <p>Chọn kênh nội dung để mở không gian làm việc, hoặc khởi tạo kênh mới với cấu hình riêng.</p>
      </div>
      <RouterLink
        class="button"
        to="/channels/new"
      >+ Create Channel</RouterLink>
    </div>
    <p v-if="store.loading">
      Đang tải kênh…
    </p>
    <p
      v-else-if="store.error"
      role="alert"
      class="error"
    >
      {{ store.error }}
    </p>
    <p
      v-else-if="!store.hasChannels"
      class="empty"
    >
      Chưa có kênh nào. Hãy tạo kênh đầu tiên.
    </p>
    <div
      v-else
      class="grid"
    >
      <RouterLink
        v-for="channel in store.channels"
        :key="channel.id"
        class="card channel-card"
        :to="`/c/${channel.id}`"
      >
        <div class="channel-card-top">
          <span
            class="channel-mark"
            aria-hidden="true"
          >✦</span>
          <span class="channel-badges">
            <span class="badge badge-role">{{ channel.role }}</span>
            <span
              class="badge"
              :class="channel.status === 'active' ? 'badge-success' : 'badge-neutral'"
            >
              {{ channel.status === 'active' ? 'Active' : 'Archived' }}
            </span>
          </span>
        </div>
        <div class="channel-card-copy">
          <h2>{{ channel.name }}</h2>
          <p>{{ channel.description || 'Chưa có mô tả' }}</p>
        </div>
        <div class="channel-card-meta">
          <code>{{ channel.slug }}</code>
          <span class="badge badge-neutral">{{ channel.language }}</span>
        </div>
        <span class="button channel-open-button">Open Channel <span aria-hidden="true">→</span></span>
      </RouterLink>
    </div>
  </section>
</template>
