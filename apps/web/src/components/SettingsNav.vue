<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'

const route = useRoute()
const channelId = computed(() => String(route.params.channelId ?? ''))
const tabs = [
  { label: 'Brand Settings', path: 'brand' },
  { label: 'Content & Categories', path: 'content' },
  { label: 'Voice Profiles', path: 'voice' },
  { label: 'Video Templates', path: 'templates' },
  { label: 'Platforms', path: 'platforms' },
]
</script>

<template>
  <nav
    class="settings-tabs"
    aria-label="Cài đặt kênh"
  >
    <RouterLink
      v-for="tab in tabs"
      :key="tab.path"
      :to="`/c/${channelId}/${tab.path}`"
      active-class="settings-tab-active"
    >
      {{ tab.label }}
    </RouterLink>
  </nav>
</template>
