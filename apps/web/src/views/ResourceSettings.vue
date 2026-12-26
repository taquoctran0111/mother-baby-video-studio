<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import type { Category, SocialAccount, VideoTemplate, VoiceProfile } from '@mother-baby/shared-types'
import { deleteResource, listResources, saveResource, type ResourceKind } from '../api/channels'
import { errorMessage } from '../api/errors'
import { parseJsonObject } from '../api/json'

const props = defineProps<{ kind: ResourceKind, embedded?: boolean }>()
const id = String(useRoute().params.channelId)
type Item = Category | SocialAccount | VideoTemplate | VoiceProfile
const items = ref<Item[]>([])
const loading = ref(true)
const loadFailed = ref(false)
const saving = ref(false)
const error = ref('')
const editing = ref('')
const form = reactive({
  name: '', slug: '', description: '', parentId: '', isActive: true,
  provider: '', providerVoiceId: '', language: 'vi', isDefault: false,
  gender: 'unspecified' as VoiceProfile['gender'], accent: 'unspecified' as VoiceProfile['accent'],
  platform: 'youtube' as SocialAccount['platform'], handle: '', externalId: '',
  engineTemplateKey: '', version: '1', json: '{}',
})
const titles: Record<ResourceKind, string> = {
  categories: 'Danh mục nội dung', 'voice-profiles': 'Giọng đọc',
  'social-accounts': 'Tài khoản nền tảng', templates: 'Mẫu video',
}

function reset(): void {
  editing.value = ''
  Object.assign(form, {
    name: '', slug: '', description: '', parentId: '', isActive: true,
    provider: '', providerVoiceId: '', language: 'vi', isDefault: false,
    gender: 'unspecified', accent: 'unspecified',
    platform: 'youtube', handle: '', externalId: '', engineTemplateKey: '', version: '1', json: '{}',
  })
}

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    items.value = await listResources(id, props.kind)
    loadFailed.value = false
  } catch (reason) {
    items.value = []
    error.value = errorMessage(reason)
    loadFailed.value = true
  } finally {
    loading.value = false
  }
}

function edit(item: Item): void {
  reset()
  editing.value = item.id
  if ('slug' in item) {
    Object.assign(form, {
      name: item.name, slug: item.slug, description: item.description,
      parentId: item.parentId ?? '', isActive: item.isActive,
    })
  } else if ('providerVoiceId' in item) {
    Object.assign(form, {
      name: item.name, provider: item.provider, providerVoiceId: item.providerVoiceId,
      language: item.language, gender: item.gender, accent: item.accent,
      isDefault: item.isDefault, json: JSON.stringify(item.settings, null, 2),
    })
  } else if ('platform' in item) {
    Object.assign(form, { platform: item.platform, handle: item.handle, externalId: item.externalId ?? '' })
  } else {
    Object.assign(form, {
      name: item.name, engineTemplateKey: item.engineTemplateKey, version: item.version,
      isActive: item.isActive, json: JSON.stringify(item.defaultSpec, null, 2),
    })
  }
}

async function save(): Promise<void> {
  saving.value = true
  error.value = ''
  try {
    const itemId = editing.value || undefined
    if (props.kind === 'categories') {
      await saveResource(id, 'categories', {
        name: form.name, slug: form.slug, description: form.description,
        parentId: form.parentId || null, isActive: form.isActive,
      }, itemId)
    } else if (props.kind === 'voice-profiles') {
      await saveResource(id, 'voice-profiles', {
        name: form.name, provider: form.provider, providerVoiceId: form.providerVoiceId,
        language: form.language, gender: form.gender, accent: form.accent,
        isDefault: form.isDefault, settings: parseJsonObject(form.json),
      }, itemId)
    } else if (props.kind === 'social-accounts') {
      await saveResource(id, 'social-accounts', {
        platform: form.platform, handle: form.handle, externalId: form.externalId || null, status: 'manual',
      }, itemId)
    } else {
      await saveResource(id, 'templates', {
        name: form.name, engineTemplateKey: form.engineTemplateKey, version: form.version,
        defaultSpec: parseJsonObject(form.json), isActive: form.isActive,
      }, itemId)
    }
    reset()
    await load()
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    saving.value = false
  }
}

async function remove(item: Item): Promise<void> {
  if (!window.confirm('Xóa mục này?')) return
  try {
    await deleteResource(id, props.kind, item.id)
    if (editing.value === item.id) reset()
    await load()
  } catch (reason) {
    error.value = errorMessage(reason)
  }
}

onMounted(load)
</script>

<template>
  <section :class="embedded ? 'resource-section' : 'page'">
    <p
      v-if="!embedded"
      class="eyebrow"
    >
      Cài đặt kênh
    </p>
    <h2 v-if="embedded">
      {{ titles[kind] }}
    </h2>
    <h1 v-else>
      {{ titles[kind] }}
    </h1>
    <p v-if="kind === 'social-accounts'">
      Chỉ lưu thông tin tài khoản; chưa kết nối hoặc tự động đăng bài.
    </p>
    <p
      v-if="error"
      role="alert"
      class="error"
    >
      {{ error }}
    </p>
    <div class="resource-layout">
      <div class="card">
        <p v-if="loading">
          Đang tải…
        </p>
        <p
          v-else-if="!items.length"
          class="empty"
        >
          Chưa có mục nào.
        </p>
        <ul
          v-else
          class="item-list"
        >
          <li
            v-for="item in items"
            :key="item.id"
          >
            <span>{{ 'handle' in item ? `${item.platform}: ${item.handle}` : item.name }}</span>
            <div class="actions">
              <button
                type="button"
                class="secondary small"
                @click="edit(item)"
              >
                Sửa
              </button>
              <button
                type="button"
                class="danger small"
                @click="remove(item)"
              >
                Xóa
              </button>
            </div>
          </li>
        </ul>
      </div>
      <form
        class="card form"
        @submit.prevent="save"
      >
        <h2>{{ editing ? 'Chỉnh sửa' : 'Thêm mới' }}</h2>
        <label v-if="kind !== 'social-accounts'">Tên <input
          v-model="form.name"
          required
          maxlength="200"
        ></label>
        <template v-if="kind === 'categories'">
          <label>Slug <input
            v-model="form.slug"
            required
            pattern="[a-z0-9]+(-[a-z0-9]+)*"
          ></label>
          <label>Danh mục cha
            <select v-model="form.parentId">
              <option value="">Không có</option>
              <option
                v-for="item in items.filter((entry) => entry.id !== editing)"
                :key="item.id"
                :value="item.id"
              >{{ 'name' in item ? item.name : '' }}</option>
            </select>
          </label>
          <label>Mô tả <textarea
            v-model="form.description"
            rows="2"
          /></label>
          <label class="check"><input
            v-model="form.isActive"
            type="checkbox"
          > Đang hoạt động</label>
        </template>
        <template v-else-if="kind === 'voice-profiles'">
          <label>Nhà cung cấp <input
            v-model="form.provider"
            required
          ></label>
          <small>Đối với TTS, nhập chính xác elevenlabs và chọn hồ sơ giọng tiếng Việt miền Bắc.</small>
          <label>Mã giọng đọc <input
            v-model="form.providerVoiceId"
            required
          ></label>
          <label>Ngôn ngữ <input
            v-model="form.language"
            required
          ></label>
          <label>Giới tính giọng
            <select v-model="form.gender">
              <option value="unspecified">Chưa xác định</option>
              <option value="female">Nữ</option>
              <option value="male">Nam</option>
            </select>
          </label>
          <label>Vùng giọng
            <select v-model="form.accent">
              <option value="unspecified">Chưa xác định</option>
              <option value="northern">Miền Bắc</option>
              <option value="central">Miền Trung</option>
              <option value="southern">Miền Nam</option>
            </select>
          </label>
          <label>Cấu hình (JSON) <textarea
            v-model="form.json"
            rows="4"
          /></label>
          <label class="check"><input
            v-model="form.isDefault"
            type="checkbox"
          > Giọng mặc định</label>
        </template>
        <template v-else-if="kind === 'social-accounts'">
          <label>Nền tảng <select v-model="form.platform"><option value="youtube">YouTube</option><option value="facebook">Facebook</option><option value="tiktok">TikTok</option></select></label>
          <label>Tên tài khoản <input
            v-model="form.handle"
            required
          ></label>
          <label>ID bên ngoài <input v-model="form.externalId"></label>
        </template>
        <template v-else>
          <label>Mã mẫu engine <input
            v-model="form.engineTemplateKey"
            required
          ></label>
          <label>Phiên bản <input
            v-model="form.version"
            required
          ></label>
          <label>Cấu hình mẫu (JSON) <textarea
            v-model="form.json"
            rows="4"
          /></label>
          <label class="check"><input
            v-model="form.isActive"
            type="checkbox"
          > Đang hoạt động</label>
        </template>
        <div class="actions">
          <button :disabled="saving || loading || loadFailed">
            {{ saving ? 'Đang lưu…' : 'Lưu' }}
          </button>
          <button
            v-if="editing"
            type="button"
            class="secondary"
            @click="reset"
          >
            Hủy sửa
          </button>
        </div>
      </form>
    </div>
  </section>
</template>
