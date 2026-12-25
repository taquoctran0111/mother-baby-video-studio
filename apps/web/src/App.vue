<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { getHealth } from './api/health'

const apiStatus = ref<'loading' | 'ok' | 'error'>('loading')

onMounted(async () => {
  try {
    await getHealth()
    apiStatus.value = 'ok'
  } catch {
    apiStatus.value = 'error'
  }
})
</script>

<template>
  <main class="shell">
    <section class="card">
      <p class="eyebrow">
        Mother &amp; Baby Health
      </p>
      <h1>Video Production Studio</h1>
      <p>
        Môi trường phát triển P0 đã khởi tạo.
      </p>
      <p
        class="status"
        :class="apiStatus"
      >
        API: {{ apiStatus === 'ok' ? 'đang hoạt động' : apiStatus === 'loading' ? 'đang kiểm tra' : 'không kết nối được' }}
      </p>
    </section>
  </main>
</template>
