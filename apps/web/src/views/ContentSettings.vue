<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { getSettings, putSettings } from '../api/channels'
import { errorMessage } from '../api/errors'
import { parseJsonObject } from '../api/json'
import ResourceSettings from './ResourceSettings.vue'
import SettingsNav from '../components/SettingsNav.vue'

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
    <div class="settings-heading">
      <p class="eyebrow">
        Mother &amp; Baby Health / Settings
      </p>
      <h1>Channel Settings</h1>
    </div>
    <SettingsNav />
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
      class="card form settings-panel"
      @submit.prevent="save"
    >
      <div class="section-heading">
        <div><h2>Cấu hình quy trình (JSON)</h2><p>4 nhóm tham số cho Content, Video, Publishing và AI. Không lưu khóa API hoặc token tại đây.</p></div>
        <button :disabled="saving">
          {{ saving ? 'Đang lưu…' : 'Lưu JSON Config' }}
        </button>
      </div>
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
      <div class="settings-json-groups">
        <label>Content <textarea
          v-model="content"
          rows="5"
          spellcheck="false"
        /></label>
        <label>Video <textarea
          v-model="video"
          rows="5"
          spellcheck="false"
        /></label>
        <label>Publishing <textarea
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
    </form>
    <ResourceSettings
      kind="categories"
      embedded
    />
  </section>
</template>
