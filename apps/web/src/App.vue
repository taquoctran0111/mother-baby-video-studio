<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { errorMessage } from './api/errors'
import { useAuthStore } from './stores/authStore'
import { useChannelStore } from './stores/channelStore'

const auth = useAuthStore()
const channels = useChannelStore()
const route = useRoute()
const router = useRouter()
const email = ref('')
const password = ref('')
const busy = ref(false)
const error = ref('')
const activeChannel = computed(() => typeof route.params.channelId === 'string' ? route.params.channelId : '')

onMounted(async () => {
  await auth.initialize()
  if (auth.user) await channels.load()
})

async function signIn(): Promise<void> {
  busy.value = true
  error.value = ''
  try {
    await auth.signIn(email.value, password.value)
    password.value = ''
    await channels.load()
  } catch (reason) {
    error.value = errorMessage(reason)
  } finally {
    busy.value = false
  }
}

async function signOut(): Promise<void> {
  error.value = ''
  try {
    await auth.signOut()
  } catch (reason) {
    error.value = `Không thể thu hồi phiên trên máy chủ: ${errorMessage(reason)}`
  } finally {
    channels.reset()
    await router.push('/channels')
  }
}

async function selectChannel(event: Event): Promise<void> {
  const target = event.target
  if (target instanceof HTMLSelectElement && target.value) {
    await router.push(`/c/${target.value}`)
  }
}

function sessionExpired(): void {
  auth.clear()
  channels.reset()
  error.value = 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.'
}
window.addEventListener('session-expired', sessionExpired)
onUnmounted(() => window.removeEventListener('session-expired', sessionExpired))
</script>

<template>
  <div
    v-if="auth.initializing"
    class="login-shell"
  >
    Đang kiểm tra phiên đăng nhập…
  </div>
  <main
    v-else-if="!auth.user"
    class="login-shell"
  >
    <form
      class="card login form"
      @submit.prevent="signIn"
    >
      <p class="eyebrow">
        Video Studio
      </p>
      <h1>Đăng nhập</h1>
      <p>Truy cập không gian quản lý kênh của bạn.</p>
      <p
        v-if="error || auth.initializationError"
        class="error"
        role="alert"
      >
        {{ error || auth.initializationError }}
      </p>
      <label>Email <input
        v-model="email"
        type="email"
        required
        autocomplete="username"
      ></label>
      <label>Mật khẩu <input
        v-model="password"
        type="password"
        required
        autocomplete="current-password"
      ></label>
      <button :disabled="busy">
        {{ busy ? 'Đang đăng nhập…' : 'Đăng nhập' }}
      </button>
    </form>
  </main>
  <div
    v-else
    class="app"
  >
    <header class="topbar">
      <RouterLink
        class="logo"
        to="/channels"
      >Video Studio <span>Workspace</span></RouterLink>
      <label class="selector">Kênh
        <select
          :value="activeChannel"
          :disabled="channels.loading"
          @change="selectChannel"
        >
          <option
            value=""
            disabled
          >Chọn kênh</option>
          <option
            v-for="channel in channels.channels"
            :key="channel.id"
            :value="channel.id"
          >{{ channel.name }}</option>
        </select>
      </label>
      <div class="top-actions">
        <span>{{ auth.user.displayName }}</span>
        <button
          class="secondary small"
          @click="signOut"
        >
          Đăng xuất
        </button>
      </div>
    </header>
    <div class="layout">
      <nav
        class="sidebar"
        aria-label="Điều hướng"
      >
        <RouterLink to="/channels">Tất cả kênh</RouterLink>
        <template v-if="activeChannel">
          <span class="nav-title">Kênh hiện tại</span>
          <RouterLink :to="`/c/${activeChannel}`">Tổng quan</RouterLink>
          <RouterLink :to="`/c/${activeChannel}/content-studio`">Content Studio</RouterLink>
          <RouterLink :to="`/c/${activeChannel}/assets`">Assets & Voice</RouterLink>
          <RouterLink :to="`/c/${activeChannel}/video`">Video Studio</RouterLink>
          <RouterLink :to="`/c/${activeChannel}/brand`">Thương hiệu</RouterLink>
          <RouterLink :to="`/c/${activeChannel}/content`">Nội dung</RouterLink>
          <RouterLink :to="`/c/${activeChannel}/voice`">Giọng đọc</RouterLink>
          <RouterLink :to="`/c/${activeChannel}/templates`">Mẫu video</RouterLink>
          <RouterLink :to="`/c/${activeChannel}/platforms`">Nền tảng</RouterLink>
        </template>
      </nav>
      <main class="content">
        <p
          v-if="channels.error"
          role="alert"
          class="error"
        >
          {{ channels.error }} <button
            class="small secondary"
            @click="channels.load"
          >
            Thử lại
          </button>
        </p>
        <RouterView v-slot="{ Component }">
          <component
            :is="Component"
            :key="route.fullPath"
          />
        </RouterView>
      </main>
    </div>
  </div>
</template>
