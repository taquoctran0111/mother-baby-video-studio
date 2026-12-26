<script setup lang="ts">
import { useChannelStore } from '../stores/channelStore'

const store = useChannelStore()
</script>

<template>
  <section class="page">
    <div class="page-heading">
      <div>
        <p class="eyebrow">
          Không gian làm việc
        </p>
        <h1>Danh sách kênh</h1>
      </div>
      <RouterLink
        class="button"
        to="/channels/new"
      >+ Tạo kênh</RouterLink>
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
        <span class="badge">{{ channel.role }}</span>
        <h2>{{ channel.name }}</h2>
        <p>{{ channel.description || 'Chưa có mô tả' }}</p>
        <small>{{ channel.slug }} · {{ channel.language }}</small>
      </RouterLink>
    </div>
  </section>
</template>
