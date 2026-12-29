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
    <div class="channel-form-heading">
      <nav
        class="breadcrumb"
        aria-label="Breadcrumb"
      >
        <RouterLink to="/channels">Channels</RouterLink><span aria-hidden="true">/</span>
        <span>{{ id ? 'Chỉnh sửa kênh' : 'Tạo kênh mới' }}</span>
      </nav>
      <h1>{{ id ? 'Chỉnh sửa kênh' : 'Tạo kênh mới' }}</h1>
    </div>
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
      class="channel-form"
      @submit.prevent="submit"
    >
      <p
        v-if="error"
        class="error"
        role="alert"
      >
        {{ error }}
      </p>
      <section class="card channel-form-section">
        <header class="section-heading">
          <div><h2>Thông tin cơ bản</h2><p>Định danh và mô tả mục tiêu nội dung của kênh.</p></div>
        </header>
        <div class="form-grid">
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
          ><small>Chỉ dùng chữ thường, số và dấu gạch ngang (-).</small></label>
        </div>
        <label>Mô tả kênh <textarea
          v-model="form.description"
          rows="3"
        /></label>
      </section>
      <section class="card channel-form-section">
        <header class="section-heading">
          <div><h2>Khu vực &amp; trạng thái</h2><p>Thiết lập ngôn ngữ mặc định, múi giờ và trạng thái hoạt động.</p></div>
        </header>
        <div class="form-grid">
          <label>Ngôn ngữ <input
            v-model="form.language"
            required
          ></label>
          <label>Múi giờ <input
            v-model="form.timezone"
            required
          ></label>
          <label>Đơn vị tiền tệ <input
            v-model="form.defaultCurrency"
            required
            pattern="[A-Z]{3}"
          ></label>
          <label>Trạng thái
            <select v-model="form.status"><option value="active">Hoạt động</option><option value="archived">Lưu trữ</option></select>
          </label>
        </div>
      </section>
      <section
        v-if="!id"
        class="card channel-form-section"
      >
        <header class="section-heading">
          <div><h2>Nguồn cấu hình khởi tạo</h2><p>Chọn cấu hình mặc định hoặc sao chép cấu hình từ một kênh hiện có.</p></div>
        </header>
        <label>Cấu hình ban đầu
          <select v-model="source">
            <option value="">Dùng cấu hình mặc định</option>
            <option
              v-for="channel in store.channels"
              :key="channel.id"
              :value="channel.id"
            >Sao chép {{ channel.name }}</option>
          </select>
          <small>Không sao chép thành viên hoặc tài khoản mạng xã hội.</small>
        </label>
      </section>
      <div class="channel-form-actions">
        <RouterLink
          class="button secondary"
          to="/channels"
        >Hủy</RouterLink>
        <button :disabled="saving || loading">
          {{ saving ? 'Đang lưu…' : id ? 'Lưu thay đổi' : 'Tạo kênh' }}
        </button>
      </div>
    </form>
  </section>
</template>
