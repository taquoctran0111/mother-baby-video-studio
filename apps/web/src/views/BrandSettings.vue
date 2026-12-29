<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import type { BrandProfile } from '@mother-baby/shared-types'
import { getBrand, putBrand } from '../api/channels'
import { errorMessage } from '../api/errors'
import { parseJsonObject } from '../api/json'
import SettingsNav from '../components/SettingsNav.vue'

const id = String(useRoute().params.channelId)
const form = reactive<BrandProfile>({ colors: {}, fonts: {}, tone: '', audience: '', disclaimerText: '' })
const colors = ref('{}')
const fonts = ref('{}')
const loading = ref(true)
const loadFailed = ref(false)
const saving = ref(false)
const error = ref('')
const saved = ref(false)

function stringRecord(text: string): Record<string, string> {
  const parsed = parseJsonObject(text)
  if (!Object.values(parsed).every((value) => typeof value === 'string')) {
    throw new Error('Màu sắc và phông chữ phải có giá trị dạng chuỗi.')
  }
  return Object.fromEntries(Object.entries(parsed).map(([key, value]) => [key, String(value)]))
}

onMounted(async () => {
  try {
    const data = await getBrand(id)
    Object.assign(form, data)
    colors.value = JSON.stringify(data.colors, null, 2)
    fonts.value = JSON.stringify(data.fonts, null, 2)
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
    await putBrand(id, { ...form, colors: stringRecord(colors.value), fonts: stringRecord(fonts.value) })
    saved.value = true
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <section class="page narrow">
    <div class="settings-heading">
      <p class="eyebrow">
        Mother &amp; Baby Health / Settings
      </p>
      <h1>Channel Settings</h1>
    </div>
    <SettingsNav />
    <p v-if="loading">
      Đang tải…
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
        <div><h2>Nhận diện &amp; Giọng điệu thương hiệu</h2><p>Thông tin này được truyền vào prompt tạo kịch bản và template video của kênh.</p></div>
        <button :disabled="saving">
          {{ saving ? 'Đang lưu…' : 'Lưu Brand Settings' }}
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
        Đã lưu hồ sơ.
      </p>
      <label>Brand Tone <textarea
        v-model="form.tone"
        rows="2"
      /></label>
      <label>Target Audience <textarea
        v-model="form.audience"
        rows="2"
      /></label>
      <label>Disclaimer Content <textarea
        v-model="form.disclaimerText"
        rows="2"
      /></label>
      <div class="form-grid">
        <label>Brand Colors (JSON) <textarea
          v-model="colors"
          rows="4"
          spellcheck="false"
        /></label>
        <label>Typography (JSON) <textarea
          v-model="fonts"
          rows="4"
          spellcheck="false"
        /></label>
      </div>
    </form>
  </section>
</template>
