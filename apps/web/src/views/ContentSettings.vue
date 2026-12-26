<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { getSettings, putSettings } from '../api/channels'
import { errorMessage } from '../api/errors'
import { parseJsonObject } from '../api/json'
import ResourceSettings from './ResourceSettings.vue'

const id = String(useRoute().params.channelId)
const content = ref('{}')
const video = ref('{}')
const publishing = ref('{}')
const ai = ref('{}')
const loading = ref(true)
const loadFailed = ref(false)
const saving = ref(false)
const error = ref('')
const saved = ref(false)

onMounted(async () => {
  try {
    const data = await getSettings(id)
    content.value = JSON.stringify(data.content, null, 2)
    video.value = JSON.stringify(data.video, null, 2)
    publishing.value = JSON.stringify(data.publishing, null, 2)
    ai.value = JSON.stringify(data.ai, null, 2)
  } catch (reason) {
    error.value = errorMessage(reason)
    loadFailed.value = true
  } finally {
    loading.value = false
  }
})

async function save(): Promise<void> {
  saving.value = true
  saved.value = false
  error.value = ''
  try {
    await putSettings(id, {
      content: parseJsonObject(content.value), video: parseJsonObject(video.value),
      publishing: parseJsonObject(publishing.value), ai: parseJsonObject(ai.value),
    })
    saved.value = true
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <section class="page">
    <p class="eyebrow">
      Cài đặt kênh
    </p><h1>Nội dung</h1>
    <p v-if="loading">
      Đang tải cấu hình…
    </p>
    <p
      v-else-if="loadFailed"
      role="alert"
      class="error"
    >
      {{ error }}
    </p>
    <form
      v-else
      class="card form"
      @submit.prevent="save"
    >
      <p
        v-if="error"
        role="alert"
        class="error"
      >
        {{ error }}
      </p>
      <p
        v-if="saved"
        role="status"
        class="success"
      >
        Đã lưu cấu hình.
      </p>
      <p>Chỉnh sửa các object JSON. Không lưu khóa API hoặc token tại đây.</p>
      <div class="form-grid">
        <label>Nội dung <textarea
          v-model="content"
          rows="5"
          spellcheck="false"
        /></label>
        <label>Video <textarea
          v-model="video"
          rows="5"
          spellcheck="false"
        /></label>
        <label>Xuất bản <textarea
          v-model="publishing"
          rows="5"
          spellcheck="false"
        /></label>
        <label>AI <textarea
          v-model="ai"
          rows="5"
          spellcheck="false"
        /></label>
      </div>
      <button :disabled="saving">
        {{ saving ? 'Đang lưu…' : 'Lưu cấu hình' }}
      </button>
    </form>
    <ResourceSettings
      kind="categories"
      embedded
    />
  </section>
</template>
