<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import type { BrandProfile } from '@mother-baby/shared-types'
import { getBrand, putBrand } from '../api/channels'
import { errorMessage } from '../api/errors'
import { parseJsonObject } from '../api/json'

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
    <p class="eyebrow">
      Cài đặt kênh
    </p><h1>Hồ sơ thương hiệu</h1>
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
        Đã lưu hồ sơ.
      </p>
      <label>Giọng điệu <textarea
        v-model="form.tone"
        rows="3"
      /></label>
      <label>Đối tượng <textarea
        v-model="form.audience"
        rows="3"
      /></label>
      <label>Thông tin miễn trừ <textarea
        v-model="form.disclaimerText"
        rows="4"
      /></label>
      <label>Màu thương hiệu (JSON) <textarea
        v-model="colors"
        rows="4"
        spellcheck="false"
      /></label>
      <label>Phông chữ (JSON) <textarea
        v-model="fonts"
        rows="4"
        spellcheck="false"
      /></label>
      <button :disabled="saving">
        {{ saving ? 'Đang lưu…' : 'Lưu thay đổi' }}
      </button>
    </form>
  </section>
</template>
