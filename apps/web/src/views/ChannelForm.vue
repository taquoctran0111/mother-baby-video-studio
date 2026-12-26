<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import type { ChannelInput } from '@mother-baby/shared-types'
import { createChannel, getChannel, updateChannel } from '../api/channels'
import { errorMessage } from '../api/errors'
import { useChannelStore } from '../stores/channelStore'

const route = useRoute()
const router = useRouter()
const store = useChannelStore()
const id = typeof route.params.channelId === 'string' ? route.params.channelId : ''
const loading = ref(Boolean(id))
const loadFailed = ref(false)
const saving = ref(false)
const error = ref('')
const form = reactive<ChannelInput>({
  name: '', slug: '', description: '', language: 'vi', timezone: 'Asia/Ho_Chi_Minh',
  defaultCurrency: 'VND', status: 'active',
})
const source = ref('')

onMounted(async () => {
  if (!id) return
  try {
    const channel = await getChannel(id)
    Object.assign(form, {
      name: channel.name, slug: channel.slug, description: channel.description,
      language: channel.language, timezone: channel.timezone,
      defaultCurrency: channel.defaultCurrency, status: channel.status,
    })
  } catch (reason) {
    error.value = errorMessage(reason)
    loadFailed.value = true
  } finally {
    loading.value = false
  }
})

async function submit(): Promise<void> {
  saving.value = true
  error.value = ''
  try {
    const saved = id ? await updateChannel(id, form) : await createChannel({
      ...form, ...(source.value ? { sourceChannelId: source.value } : {}),
    })
    await store.load()
    await router.push(`/c/${saved.id}`)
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
      Quản lý kênh
    </p>
    <h1>{{ id ? 'Chỉnh sửa kênh' : 'Tạo kênh mới' }}</h1>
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
      @submit.prevent="submit"
    >
      <p
        v-if="error"
        class="error"
        role="alert"
      >
        {{ error }}
      </p>
      <label>Tên kênh <input
        v-model="form.name"
        required
        maxlength="200"
      ></label>
      <label>Slug <input
        v-model="form.slug"
        required
        pattern="[a-z0-9]+(-[a-z0-9]+)*"
        maxlength="120"
      ></label>
      <label>Mô tả <textarea
        v-model="form.description"
        rows="3"
      /></label>
      <div class="form-grid">
        <label>Ngôn ngữ <input
          v-model="form.language"
          required
        ></label>
        <label>Múi giờ <input
          v-model="form.timezone"
          required
        ></label>
        <label>Tiền tệ <input
          v-model="form.defaultCurrency"
          required
          pattern="[A-Z]{3}"
        ></label>
        <label>Trạng thái
          <select v-model="form.status"><option value="active">Hoạt động</option><option value="archived">Lưu trữ</option></select>
        </label>
      </div>
      <label v-if="!id">Cấu hình ban đầu
        <select v-model="source">
          <option value="">Mặc định</option>
          <option
            v-for="channel in store.channels"
            :key="channel.id"
            :value="channel.id"
          >Sao chép {{ channel.name }}</option>
        </select>
        <small>Không sao chép thành viên hoặc tài khoản mạng xã hội.</small>
      </label>
      <button :disabled="saving">
        {{ saving ? 'Đang lưu…' : 'Lưu kênh' }}
      </button>
    </form>
  </section>
</template>
