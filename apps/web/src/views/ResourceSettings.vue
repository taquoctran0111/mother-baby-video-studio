<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import type { Category, SocialAccount, VideoTemplate, VoiceProfile } from '@mother-baby/shared-types'
import { deleteResource, listResources, saveResource, type ResourceKind } from '../api/channels'
import { errorMessage } from '../api/errors'
import { parseJsonObject } from '../api/json'
import SettingsNav from '../components/SettingsNav.vue'

const props = defineProps<{ kind: ResourceKind, embedded?: boolean }>()
const id = String(useRoute().params.channelId)
type Item = Category | SocialAccount | VideoTemplate | VoiceProfile
const items = ref<Item[]>([])
const loading = ref(true)
const loadFailed = ref(false)
const saving = ref(false)
const error = ref('')
const editing = ref('')
const formOpen = ref(false)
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
  formOpen.value = false
  error.value = ''
  Object.assign(form, {
    name: '', slug: '', description: '', parentId: '', isActive: true,
    provider: '', providerVoiceId: '', language: 'vi', isDefault: false,
    gender: 'unspecified', accent: 'unspecified',
    platform: 'youtube', handle: '', externalId: '', engineTemplateKey: '', version: '1', json: '{}',
  })
}

function startNew(): void {
  reset()
  formOpen.value = true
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
  formOpen.value = true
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
    <div
      v-if="!embedded"
      class="settings-heading"
    >
      <p class="eyebrow">
        Mother &amp; Baby Health / Settings
      </p>
      <h1>Channel Settings</h1>
    </div>
    <SettingsNav v-if="!embedded" />
    <div
      v-if="!embedded"
      class="resource-page-title"
    >
      <h2>{{ titles[kind] }}</h2>
      <p v-if="kind === 'social-accounts'">
        Chỉ lưu metadata định danh tài khoản; chưa hỗ trợ OAuth hoặc tự động đăng tải.
      </p>
      <p v-else-if="kind === 'voice-profiles'">
        Chỉ Voice Profile Active và đủ Provider + Voice ID mới xuất hiện trong Asset &amp; Voice Studio.
      </p>
      <p v-else-if="kind === 'templates'">
        Quản lý metadata cấu hình mẫu video; thực hiện dựng và xuất MP4 tại Video Studio.
      </p>
      <p v-else>
        Phân loại chủ đề cho các dự án trong kênh.
      </p>
    </div>
    <p
      v-if="error && !formOpen"
      role="alert"
      class="error"
    >
      {{ error }}
    </p>
    <section class="card resource-list-panel">
      <header class="resource-table-heading">
        <div>
          <h2>{{ titles[kind] }}</h2>
          <p>{{ items.length }} mục đã khai báo</p>
        </div>
        <button
          type="button"
          :disabled="loading || loadFailed"
          @click="startNew"
        >
          + {{ kind === 'voice-profiles' ? 'Thêm Voice Profile' : kind === 'social-accounts' ? 'Khai báo tài khoản' : kind === 'templates' ? 'Thêm Video Template' : 'Thêm danh mục' }}
        </button>
      </header>
      <div class="resource-table">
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
    </section>
    <div
      v-if="formOpen"
      class="modal-backdrop"
      @click.self="reset"
    >
      <form
        class="card form resource-modal"
        @submit.prevent="save"
      >
        <header class="section-heading">
          <h2>{{ editing ? 'Chỉnh sửa' : 'Thêm mới' }} {{ titles[kind] }}</h2>
          <button
            type="button"
            class="icon-button"
            aria-label="Đóng"
            @click="reset"
          >
            ×
          </button>
        </header>
        <p
          v-if="error"
          role="alert"
          class="error"
        >
          {{ error }}
        </p>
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
        <div class="modal-actions">
          <button
            type="button"
            class="secondary"
            @click="reset"
          >
            Hủy
          </button>
          <button :disabled="saving || loading || loadFailed">
            {{ saving ? 'Đang lưu…' : 'Lưu' }}
          </button>
        </div>
      </form>
    </div>
  </section>
</template>
